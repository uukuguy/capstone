"""Application-owned private gateway registry and bounded health observations."""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
import json
import os
from pathlib import Path
import re
import tempfile
from threading import Event, RLock, Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from .data_gateway_mcp import DataGatewayMcp, GatewayError, checked_instance_identity, identity_text, public_failure
from .data_gateway_relay import DataGatewayAccess

HEALTH_TIMEOUT_SECONDS = 3
ADMISSION_TIMEOUT_SECONDS = 5


def _url(value):
    try:
        if not isinstance(value, str) or len(value) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in value):
            raise ValueError()
        parsed = urlsplit(value)
        if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or '?' in value or '#' in value):
            raise ValueError()
        port = parsed.port
        if port is not None and not 0 < port <= 65535:
            raise ValueError()
        host = parsed.hostname.lower()
        host = f'[{host}]' if ':' in host else host
        if port is not None and port != (443 if parsed.scheme == 'https' else 80):
            host += f':{port}'
        return urlunsplit((parsed.scheme, host, parsed.path or '/', '', ''))
    except (ValueError, TypeError):
        raise GatewayError('gateway_connection_input_invalid') from None


def validate_registry_document(document):
    """Validate and return a normalized copy of a gateway registry document."""
    if (not isinstance(document, dict) or document.get('schema') != 'capstone-gateway-registry/1'
            or type(document.get('revision')) is not int or document['revision'] < 0
            or not isinstance(document.get('entries'), list) or len(document['entries']) > 128
            or set(document) - {'schema', 'revision', 'entries', 'selected_id'}):
        raise ValueError('invalid gateway registry document')
    ids, urls = set(), set()
    for item in document['entries']:
        GatewayConnectionRegistry._check_entry(item)
        if item['id'] in ids or item['connection']['url'] in urls:
            raise ValueError('duplicate gateway registry entry')
        ids.add(item['id'])
        urls.add(item['connection']['url'])
    selected_id = document.get('selected_id')
    if selected_id is not None and (not isinstance(selected_id, str) or selected_id not in ids):
        raise ValueError('invalid gateway registry selection')
    result = {
        'schema': 'capstone-gateway-registry/1',
        'revision': document['revision'],
        'entries': deepcopy(document['entries']),
    }
    if selected_id is not None:
        result['selected_id'] = selected_id
    return result


class GatewayConnectionRegistry:
    """Synchronous admission API; health refresh runs outside request execution.

    Host callers serialize routing changes against active tasks. Admission methods
    allow five seconds for a full catalog and belong in the HTTP thread pool.
    """

    def __init__(self, root: Path, policy: dict, *, seeds: list[dict] | None = None,
                 client_factory=None, transport_host: str | None = None):
        self.root = Path(root)
        self.policy = deepcopy(policy)
        self._factory = client_factory or DataGatewayMcp
        self._transport_host = transport_host
        if transport_host is not None and not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', transport_host):
            raise GatewayError('gateway_connection_input_invalid')
        self._lock, self._mutation = RLock(), RLock()
        self._stop = Event()
        self._closed = False
        self._access = None
        self._accesses = {}
        self._health = {}
        self._checks = {}
        self._periodic = None
        self._paths = set()
        self._client_paths = {}
        self._executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix='gateway-health')
        try:
            if self.root.is_symlink():
                raise ValueError()
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.root.chmod(0o700)
            path = self.root / 'registry.json'
            self._document = {'schema': 'capstone-gateway-registry/1', 'revision': 0, 'entries': []}
            had_persisted = path.exists()
            if had_persisted:
                if path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_size > 1024 * 1024:
                    raise ValueError()
                self._document = validate_registry_document(json.loads(path.read_text()))
            ids = {item['id'] for item in self._document['entries']}
            urls = {item['connection']['url'] for item in self._document['entries']}
            for seed in seeds or []:
                item = deepcopy(seed)
                item['connection']['url'] = _url(item['connection']['url'])
                self._check_entry(item)
                entries = self._document['entries']
                if any(existing['id'] != item['id'] and existing['connection']['url'] == item['connection']['url'] for existing in entries):
                    raise GatewayError('gateway_connection_duplicate')
                previous = next((index for index, existing in enumerate(entries) if existing['id'] == item['id']), None)
                if previous is not None:
                    urls.discard(entries[previous]['connection']['url'])
                    entries[previous] = item
                    urls.add(item['connection']['url'])
                elif not had_persisted:
                    self._document['entries'].append(item)
                    ids.add(item['id'])
                    urls.add(item['connection']['url'])
            if len(ids) > 128:
                raise ValueError()
            self._persist(self._document)
        except Exception as error:
            self._executor.shutdown(wait=False, cancel_futures=True)
            if isinstance(error, GatewayError) and str(error) == 'gateway_connection_duplicate':
                raise GatewayError('gateway_connection_duplicate') from None
            raise GatewayError('gateway_registry_unavailable') from None

    @staticmethod
    def _check_entry(item):
        if (not isinstance(item, dict) or set(item) != {'id', 'label', 'connection'}
                or not isinstance(item['id'], str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', item['id'])
                or not identity_text(item['label'])):
            raise ValueError()
        config = item['connection']
        if (not isinstance(config, dict) or set(config) - {'name', 'transport', 'url', 'headers'}
                or config.get('transport') != 'streamable-http' or _url(config.get('url')) != config['url']
                or not isinstance(config.get('headers'), dict) or set(config['headers']) != {'Authorization'}
                or ('name' in config and not identity_text(config['name']))):
            raise ValueError()
        auth = config['headers']['Authorization']
        if not isinstance(auth, str) or not auth.startswith('Bearer ') or len(auth) < 15 or any(ord(c) < 32 or ord(c) == 127 for c in auth):
            raise ValueError()

    def _persist(self, document):
        descriptor, name = tempfile.mkstemp(prefix='.registry-', dir=self.root)
        try:
            with os.fdopen(descriptor, 'w') as stream:
                json.dump(document, stream, ensure_ascii=False, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.root / 'registry.json')
            directory = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(name).unlink(missing_ok=True)

    @property
    def current_access(self):
        with self._lock:
            return self._access

    def access_for(self, connection_id=None, instance_id=None, *, refresh=False, cached_only=False):
        """Resolve a session source without changing the default connection."""
        with self._mutation:
            self._ensure_open()
            with self._lock:
                if connection_id is None and instance_id is not None:
                    connection_id = next((key for key, value in self._health.items()
                        if value.get('identity', {}).get('instance_id') == instance_id), None)
                    if connection_id is None:
                        raise GatewayError('gateway_bound_instance_unavailable')
                identifier = connection_id or self._document.get('selected_id')
                item = next((entry for entry in self._document['entries'] if entry['id'] == identifier), None)
                if item is None:
                    raise GatewayError('gateway_connection_not_found')
                access = (self._access if identifier == self._document.get('selected_id') else None) or self._accesses.get(identifier)
                if cached_only:
                    if access is None:
                        raise GatewayError('gateway_bound_instance_unavailable')
                    if instance_id is not None and access.publication()['identity'].get('instance_id') != instance_id:
                        raise GatewayError('gateway_instance_changed')
                    return identifier, access
                config = deepcopy(item['connection'])
            if access is None:
                access = self._prepare(config)
            elif refresh:
                asyncio.run(asyncio.wait_for(access.reload_contract(), ADMISSION_TIMEOUT_SECONDS))
            with self._lock:
                self._accesses[identifier] = access
                self._health[identifier] = self._connected(access.publication()['identity'])
            if instance_id is not None and access.publication()['identity'].get('instance_id') != instance_id:
                raise GatewayError('gateway_instance_changed')
            return identifier, access

    def publication_for(self, binding=None, *, refresh=False, cached_only=False):
        if binding is not None and binding.get('locked') and not binding.get('instance_id'):
            return {'available': False, 'reason': 'not_configured'}
        if (not (binding or {}).get('connection_id') and not (binding or {}).get('instance_id')
                and self._document.get('selected_id') is None):
            return {'available': False, 'reason': 'not_configured'}
        identifier, access = self.access_for((binding or {}).get('connection_id'),
            (binding or {}).get('instance_id') if (binding or {}).get('locked') else None,
            refresh=refresh, cached_only=cached_only)
        return {**access.publication(), 'connection_id': identifier}

    def snapshot(self):
        with self._lock:
            result = {'schema': 'capstone-gateway-connections/1', 'revision': self._document['revision'],
                      'entries': [{'id': item['id'], 'label': item['label'], 'url': item['connection']['url'],
                                   **deepcopy(self._health.get(item['id'], {'status': 'unknown'}))}
                                  for item in self._document['entries']],
                      'checking': bool(self._checks)}
            if self._document.get('selected_id') is not None:
                result['selected_id'] = self._document['selected_id']
                if self._access is not None:
                    selected = next(item for item in result['entries'] if item['id'] == result['selected_id'])
                    selected['contract'] = {'available': self._access.contract_error is None,
                        'revision': self._access.catalog['revision'],
                        'checked_at': self._access.contract_checked_at}
                    if self._access.contract_error:
                        selected['contract']['reason'] = self._access.contract_error
                        if self._access.contract_request_id:
                            selected['contract']['request_id'] = self._access.contract_request_id
            return result

    def _input(self, value):
        if not isinstance(value, dict) or set(value) - {'url', 'token', 'name'}:
            raise GatewayError('gateway_connection_input_invalid')
        url = _url(value.get('url'))
        name = value.get('name')
        if name is not None and not identity_text(name):
            raise GatewayError('gateway_connection_input_invalid')
        token = value.get('token')
        if token is None or token == '':
            with self._lock:
                known = next((item for item in self._document['entries'] if item['connection']['url'] == url), None)
                if known is None:
                    raise GatewayError('gateway_authentication_failed')
                config = deepcopy(known['connection'])
        else:
            if not isinstance(token, str):
                raise GatewayError('gateway_connection_input_invalid')
            token = token.strip()
            token = token[7:].strip() if token.lower().startswith('bearer ') else token
            if len(token) < 8 or len(token) > 8192 or any(ord(c) <= 32 or ord(c) == 127 for c in token):
                raise GatewayError('gateway_connection_input_invalid')
            config = {'transport': 'streamable-http', 'url': url, 'headers': {'Authorization': 'Bearer ' + token}}
        if name is not None:
            config['name'] = name
        return config

    def _client(self, config):
        config = deepcopy(config)
        address = urlsplit(config['url'])
        if self._transport_host and address.hostname in {'localhost', '127.0.0.1', '::1'}:
            config['origin_authority'] = address.netloc
            config['url'] = urlunsplit((address.scheme, self._transport_host + (f':{address.port}' if address.port else ''), address.path, '', ''))
        descriptor, name = tempfile.mkstemp(prefix='.connection-', suffix='.json', dir=self.root)
        path = Path(name)
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(config, stream)
        with self._lock:
            self._paths.add(path)
        try:
            client = self._factory(path, self.policy)
            with self._lock:
                self._client_paths[id(client)] = path
            return client
        except Exception:
            self._release(path)
            raise

    def _release(self, path):
        path.unlink(missing_ok=True)
        with self._lock:
            self._paths.discard(path)

    def _release_client(self, client):
        with self._lock:
            path = self._client_paths.pop(id(client), None)
        if path is not None:
            self._release(path)

    def _prepare(self, config):
        client = None
        try:
            client = self._client(config)
            async def prepare():
                return await asyncio.wait_for(client.prepare(), ADMISSION_TIMEOUT_SECONDS)
            return DataGatewayAccess(client, asyncio.run(prepare()))
        except Exception as error:
            if client is not None:
                self._release_client(client)
            raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None

    def probe(self, value):
        with self._mutation:
            self._ensure_open()
            config = self._input(value)
            access = self._prepare(config)
            try:
                return {'url': config['url'], 'identity': {**access.publication()['identity'], 'available': True}, 'available': True}
            finally:
                self._release_client(access.client)

    def add(self, value):
        with self._mutation:
            self._ensure_open()
            config = self._input(value)
            with self._lock:
                if any(item['connection']['url'] == config['url'] for item in self._document['entries']):
                    raise GatewayError('gateway_connection_duplicate')
                if len(self._document['entries']) >= 128:
                    raise GatewayError('gateway_registry_full')
            access = self._prepare(config)
            try:
                identity = access.publication()['identity']
                instance_id = identity.get('instance_id')
                with self._lock:
                    known = [state.get('identity', {}) for state in self._health.values()]
                    if self._access is not None:
                        known.append(self._access.publication()['identity'])
                    if identity_text(instance_id) and any(previous.get('instance_id') == instance_id for previous in known):
                        raise GatewayError('gateway_connection_duplicate')
                item = {'id': 'gateway-' + uuid4().hex, 'label': config.get('name', config['url'][:256]), 'connection': config}
                self._commit(lambda doc: doc['entries'].append(item))
                with self._lock:
                    self._health[item['id']] = self._connected(identity)
                return self.snapshot()
            finally:
                self._release_client(access.client)

    def _commit(self, change):
        with self._lock:
            document = deepcopy(self._document)
            change(document)
            document['revision'] += 1
            try:
                self._persist(document)
            except Exception:
                raise GatewayError('gateway_registry_unavailable') from None
            self._document = document

    def select(self, identifier, *, commit_guard=None):
        with self._mutation:
            self._ensure_open()
            if identifier is None:
                with commit_guard() if commit_guard is not None else nullcontext():
                    with self._lock:
                        if 'selected_id' in self._document:
                            self._commit(lambda doc: doc.pop('selected_id', None))
                        self._access = None
                return self.snapshot()
            with self._lock:
                item = next((item for item in self._document['entries'] if item['id'] == identifier), None)
                if item is None:
                    raise GatewayError('gateway_connection_not_found')
                config = deepcopy(item['connection'])
            access = self._prepare(config)
            try:
                with commit_guard() if commit_guard is not None else nullcontext():
                    with self._lock:
                        if self._document.get('selected_id') != identifier:
                            self._commit(lambda doc: doc.update(selected_id=identifier))
                        previous = self._access
                        self._access = access
                        self._accesses[identifier] = access
                        self._health[identifier] = self._connected(access.publication()['identity'])
                    # Earlier tasks and sessions retain their protected client.
            except Exception:
                self._release_client(access.client)
                raise
            return self.snapshot()

    def remove(self, identifier, *, commit_guard=None):
        with self._mutation:
            self._ensure_open()
            with self._lock:
                if not any(item['id'] == identifier for item in self._document['entries']):
                    raise GatewayError('gateway_connection_not_found')
            with commit_guard() if commit_guard is not None else nullcontext():
                with self._lock:
                    self._commit(lambda doc: (
                        doc.__setitem__('entries', [item for item in doc['entries'] if item['id'] != identifier]),
                        doc.pop('selected_id', None) if doc.get('selected_id') == identifier else None,
                    ))
                    self._retire_check(identifier)
                    removed_access = self._accesses.pop(identifier, None)
                    if self._access is not None and (removed_access is self._access or self._document.get('selected_id') is None):
                        self._access = None
            return self.snapshot()

    def prepare_selected(self):
        with self._lock:
            selected = self._document.get('selected_id')
        return self.select(selected) if selected is not None else self.snapshot()

    def reload_contract(self):
        """Reconnect the selected service without replacing active task grants."""
        with self._mutation:
            self._ensure_open()
            with self._lock:
                selected = self._document.get('selected_id')
                if selected is None:
                    return self.snapshot()
                access = self._access
                config = deepcopy(next(item['connection'] for item in self._document['entries'] if item['id'] == selected))
            try:
                if access is None:
                    access = self._prepare(config)
                    with self._lock:
                        self._access = access
                else:
                    asyncio.run(asyncio.wait_for(access.reload_contract(), ADMISSION_TIMEOUT_SECONDS))
                with self._lock:
                    self._health[selected] = self._connected(access.publication()['identity'])
            except Exception as error:
                raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None
            return self.snapshot()

    @staticmethod
    def _connected(identity):
        return {'status': 'connected', 'checked_at': datetime.now(timezone.utc).isoformat(),
                'identity': {**identity, 'available': True}}

    @staticmethod
    def _catalog_drifted(cached_catalog, cached_error, *, server_info, instance, progressive, contract_publication):
        if cached_error is not None:
            return True
        if not isinstance(cached_catalog, dict):
            return False
        cached_instance = cached_catalog.get('instance') or {}
        if (instance or {}).get('source_sha256') != cached_instance.get('source_sha256'):
            return True
        if instance is not None and instance.get('instance_id') != cached_instance.get('instance_id'):
            return True
        live_server = (
            {key: server_info[key] for key in ('name', 'version') if identity_text(server_info.get(key))}
            if isinstance(server_info, dict) else {}
        )
        cached_server = cached_catalog.get('server_info') or {}
        if cached_server and live_server and live_server != cached_server:
            return True
        if 'progressive' in cached_catalog:
            if progressive != cached_catalog['progressive']:
                return True
        elif progressive is not None:
            return True
        if 'contract_publication' in cached_catalog and contract_publication is not None:
            if contract_publication != cached_catalog['contract_publication']:
                return True
        return False

    def _owns_check(self, item, ticket):
        """Called under _lock. A replacement, even ABA, invalidates the old probe."""
        from .turn_policy import probe_current

        return probe_current(self._closed, item in self._document['entries'],
                             self._health.get(item['id']) is ticket)

    def _check(self, item, ticket):
        with self._lock:
            if not self._owns_check(item, ticket):
                return None
            existing_access = (
                self._access if self._document.get('selected_id') == item['id']
                else self._accesses.get(item['id'])
            )
            cached_catalog = None
            cached_error = None
            if existing_access is not None:
                with existing_access._lock:
                    cached_catalog = deepcopy(existing_access.catalog)
                    cached_error = existing_access.contract_error
        client = None
        try:
            client = self._client(item['connection'])
            async def initialize() -> tuple:
                async with client.connect() as session:
                    raw_server = getattr(session, 'server_info', {}) or {}
                    catalog = {'server_info': raw_server}
                    instance = checked_instance_identity(getattr(session, 'instance_identity', None))
                    if instance is not None:
                        catalog['instance'] = instance
                    progressive = None
                    if hasattr(client, '_progressive_declaration'):
                        try:
                            progressive = client._progressive_declaration(session)
                        except Exception:
                            progressive = None
                    publication = None
                    if (cached_catalog is not None and 'contract_publication' in cached_catalog
                            and hasattr(client, '_publication')):
                        try:
                            publication = await client._publication(session, 'check_gateway_contract')
                        except Exception:
                            publication = None
                    identity = DataGatewayAccess(client, catalog).publication()['identity']
                    return identity, raw_server, instance, progressive, publication
            identity, raw_server, instance, progressive, publication = asyncio.run(
                asyncio.wait_for(initialize(), HEALTH_TIMEOUT_SECONDS)
            )
            state = self._connected(identity)
            with self._lock:
                if not self._owns_check(item, ticket):
                    return None
                recover = self._document.get('selected_id') == item['id'] and self._access is None
                can_align = (
                    not recover
                    and existing_access is not None
                    and self._catalog_drifted(
                        cached_catalog,
                        cached_error,
                        server_info=raw_server,
                        instance=instance,
                        progressive=progressive,
                        contract_publication=publication,
                    )
                )
            if recover:
                recovered = self._prepare(item['connection'])
                retained = False
                try:
                    with self._lock:
                        if (self._owns_check(item, ticket) and self._document.get('selected_id') == item['id']
                                and self._access is None):
                            self._access = recovered
                            self._accesses[item['id']] = recovered
                            retained = True
                            state = self._connected(recovered.publication()['identity'])
                finally:
                    if not retained:
                        self._release_client(recovered.client)
            elif can_align and existing_access is not None:
                try:
                    asyncio.run(asyncio.wait_for(existing_access.reload_contract(), ADMISSION_TIMEOUT_SECONDS))
                    state = self._connected({**identity, **existing_access.publication()['identity']})
                except Exception:
                    # Retain the live health status and recorded contract_error;
                    # the next periodic check retries alignment automatically.
                    pass
        except Exception as error:
            state = {'status': 'disconnected', 'checked_at': datetime.now(timezone.utc).isoformat(),
                     'error': public_failure(error, 'gateway_connection_failed')}
        finally:
            if client is not None:
                self._release_client(client)
        return state

    def _ensure_open(self):
        if self._closed:
            raise GatewayError('gateway_registry_closed')

    def _retire_check(self, identifier):
        # A running I/O request cannot be revoked. Detach its write authority
        # before cancelling queued work so a late callback cannot replace it.
        self._health.pop(identifier, None)
        previous = self._checks.pop(identifier, None)
        if previous is not None:
            previous.cancel()

    def _finish_check(self, item, ticket, future):
        with self._lock:
            identifier = item['id']
            if self._checks.get(identifier) is not future:
                return
            self._checks.pop(identifier)
            if not self._owns_check(item, ticket):
                return
            try:
                state = future.result()
            except Exception:
                state = {'status': 'disconnected', 'error': 'gateway_connection_failed'}
            self._health[identifier] = state if state is not None else {'status': 'unknown'}

    def _schedule_check(self, item):
        # Both snapshot() and refresh() observe the same pending futures.
        # Register before releasing _lock, including for an immediate result.
        identifier = item['id']
        ticket = {**self._health.get(identifier, {}), 'status': 'checking'}
        self._health[identifier] = ticket
        future = self._executor.submit(self._check, deepcopy(item), ticket)
        self._checks[identifier] = future
        future.add_done_callback(partial(self._finish_check, item, ticket))

    def refresh(self):
        with self._lock:
            self._ensure_open()
            if not self._checks:
                for item in self._document['entries']:
                    self._schedule_check(item)
            return self.snapshot()

    def export_document(self):
        """Return a defensive copy of the raw persisted registry document."""
        with self._lock:
            self._ensure_open()
            return deepcopy(self._document)

    def sync_document(self, document):
        """Adopt an authoritative registry snapshot without failing on active tasks."""
        try:
            adopted = validate_registry_document(document)
        except ValueError:
            raise GatewayError('gateway_connection_input_invalid') from None
        added_ids = set()
        with self._mutation:
            with self._lock:
                self._ensure_open()
                if adopted['revision'] < self._document['revision']:
                    return self.snapshot()
                if (adopted['revision'] == self._document['revision']
                        and adopted['entries'] == self._document['entries']
                        and adopted.get('selected_id') == self._document.get('selected_id')):
                    return self.snapshot()
                self._persist(adopted)
                old_map = {item['id']: item for item in self._document['entries']}
                new_map = {item['id']: item for item in adopted['entries']}
                changed_or_removed = (set(old_map) - set(new_map)) | {
                    entry_id for entry_id, entry in old_map.items()
                    if entry_id in new_map and new_map[entry_id] != entry
                }
                for entry_id in changed_or_removed:
                    self._accesses.pop(entry_id, None)
                    self._retire_check(entry_id)
                old_selected = self._document.get('selected_id')
                new_selected = adopted.get('selected_id')
                self._document = adopted
                if new_selected != old_selected or new_selected in changed_or_removed:
                    self._access = self._accesses.get(new_selected) if new_selected is not None else None
                # Probe the new registration even when an obsolete probe is
                # still returning. Unchanged registrations keep their own work.
                for entry_id, item in new_map.items():
                    if entry_id not in old_map or entry_id in changed_or_removed:
                        self._schedule_check(item)
                return self.snapshot()

    def start(self):
        with self._lock:
            self._ensure_open()
            if self._periodic is not None:
                return
            def periodic():
                while not self._stop.is_set():
                    try:
                        self.refresh()
                    except GatewayError:
                        return
                    self._stop.wait(30)
            self._periodic = Thread(target=periodic, name='gateway-periodic', daemon=True)
            self._periodic.start()

    def close(self):
        with self._mutation:
            with self._lock:
                self._closed = True
                self._stop.set()
                periodic = self._periodic
            if periodic is not None:
                periodic.join()
            self._executor.shutdown(wait=True, cancel_futures=True)
            for path in tuple(self._paths):
                self._release(path)
