"""Bounded application input catalog, prepared by the registered family worker."""
from __future__ import annotations

from .application_capacity import limits, observe_capacity, require_capacity, CapacityExceeded

from collections import OrderedDict
from collections.abc import Collection, Mapping
import json
import os
from pathlib import Path
from threading import RLock
from typing import cast
from urllib.request import Request, urlopen

from .runtime_resources import content_hash, resolve_resource_profile
from .thread_protocol import AttemptSnapshot


def _alignment_auto_continue_seconds() -> int:
    raw = os.environ.get('CAPSTONE_ALIGNMENT_AUTO_CONTINUE_SECONDS', '30').strip()
    try:
        value = int(raw, 10)
    except ValueError:
        return 30
    return value if 0 <= value <= 600 else 30


def input_catalog_document(snapshot, profiles: dict, historical: list[dict], *, family_available=False) -> dict:
    context = snapshot.active_model_context
    current = None if context is None else {'object_id': context.id, 'model_id': context.model_id,
               'model_revision': context.model_revision, 'implementation_family': context.implementation_family}
    candidates = historical if current is None else [current, *[item for item in historical if item['object_id'] != context.id]]
    observe_capacity('input_catalog_objects', len(candidates), phase='input.catalog')
    objects = candidates[:limits.input_catalog_objects]
    operations = []
    idle = snapshot.current_attempt is None and snapshot.run.state == 'open'
    for operation, scope, role, available, reason in (
        ('view_context', 'draft', 'application', True, None),
        ('view_topology', 'workspace', 'application', context is not None, 'model_context_unavailable'),
        ('open_model', 'workspace', 'application', idle and family_available, 'model_control_unavailable'),
        ('activate_model', 'workspace', 'application', idle and family_available, 'model_control_unavailable'),
        ('close_model', 'workspace', 'application', idle and family_available, 'model_control_unavailable'),
        ('start_case_execution', 'workspace', 'harness_engine', False, 'case_capability_unavailable'),
    ):
        operations.append({'operation_id': operation, 'scope': scope, 'role': role,
            'input_schema': {'type': 'object'}, 'available': available,
            'reason': None if available else reason, 'revision': '1'})
    public = {'schema': 'capstone-thread-input-catalog/1', 'thread_id': snapshot.thread_id,
        'runtime_mode': snapshot.runtime_mode, 'context_id': None if context is None else context.id,
        'implementation_family': None if context is None else context.implementation_family,
        'selection_revision': None if context is None else context.selection_revision, 'resource_profiles': profiles,
        'objects': objects, 'materials': [], 'operations': operations,
        'session_skills': dict(snapshot.session_skills or {'revision': 0, 'skills': []}),
        'alignment_mode': {
            'enabled': os.environ.get('CAPSTONE_ALIGNMENT_MODE', '1') != '0',
            'auto_continue_seconds': _alignment_auto_continue_seconds(),
        },
        'coverage': {'full_model_tables': False, 'history': 'bounded', 'material_status': 'unavailable'}}
    return {**public, 'revision': content_hash(public)}


def with_case_availability(document: dict, availability: dict) -> dict:
    """The host that owns Case dispatch supplies its registered availability."""
    public = {key: value for key, value in document.items() if key != 'revision'}
    public['operations'] = [{**item, **availability} if item['operation_id'] == 'start_case_execution' else item
                            for item in document['operations']]
    return {**public, 'revision': content_hash(public)}


def public_gateway_identity(gateway_publication) -> dict | None:
    """Read-only identity of the application-selected gateway, independent of a Thread."""
    public = {}
    if isinstance(gateway_publication, Mapping):
        from .data_gateway_mcp import identity_text
        identity = gateway_publication.get('identity', {})
        public['data_gateway'] = {'available': gateway_publication.get('available') is True}
        if isinstance(identity, Mapping):
            public['data_gateway'].update({key: identity[key] for key in ('connection_name', 'server_name', 'server_version', 'instance_id', 'instance_name', 'environment_label', 'data_source_label') if identity_text(identity.get(key))})
            if type(identity.get('offline')) is bool:
                public['data_gateway']['offline'] = identity['offline']
            if identity_text(identity.get('display_address')):
                public['data_gateway']['endpoint'] = identity['display_address']
    if 'data_gateway' in public and 'endpoint' in public['data_gateway']:
        endpoint = public['data_gateway']['endpoint']
        from urllib.parse import urlsplit
        try:
            if not isinstance(endpoint, str):
                raise ValueError()
            address = urlsplit('//'+endpoint)
            if not address.hostname or address.port is None or any(c in endpoint for c in '/@?#'):
                raise ValueError()
        except ValueError:
            public['data_gateway'].pop('endpoint')
    return public.get('data_gateway')


def public_input_catalog(document: dict, *, gateway_publication=None) -> dict:
    public = {**document, 'resource_profiles': {
        role: {key: value for key, value in profile.items() if key != '_professional_selection'}
        for role, profile in document['resource_profiles'].items()}}
    from .workbench_llm_profiles import ProfileRegistry
    public['llm_profiles'] = ProfileRegistry().catalog()
    public.pop('data_gateway', None)
    identity = public_gateway_identity(gateway_publication)
    if identity is not None:
        public['data_gateway'] = identity
    public.pop('revision', None)
    return {**public, 'revision': content_hash(public)}


def historical_objects(service, snapshot) -> list[dict]:
    page = service.read_history(snapshot.thread_id, limit=128)
    result = {}
    for event in page['events']:
        for key in ('previous_context', 'model_context', 'restored_context'):
            value = event['payload'].get(key)
            if isinstance(value, dict) and {'id', 'model_id', 'model_revision', 'implementation_family'} <= value.keys():
                result[value['id']] = {'object_id': value['id'], **{name: value[name] for name in
                    ('model_id', 'model_revision', 'implementation_family')}}
    return list(result.values())[-15:]


def catalog_provider(service, resource_profiles, *, family_available):
    def provide(snapshot):
        return input_catalog_document(snapshot, resource_profiles(snapshot), historical_objects(service, snapshot),
            family_available=False if snapshot.active_model_context is None else family_available(snapshot.active_model_context.implementation_family))
    return provide


def prepared_bindings(context) -> dict:
    bindings = {}
    for contribution in context.contributions:
        prepared = getattr(contribution, 'prepared', None)
        application = getattr(prepared, 'prepared_application', None)
        selected = getattr(application, 'bindings', {})
        if isinstance(selected, Mapping):
            bindings.update(selected)
    return bindings


class PreparedResourceCatalog:
    """Cache immutable profiles, never borrowed bindings. Preparation is serialized."""
    def __init__(self, owner, executor, config_root: Path):
        self.owner, self.executor, self.config_root = owner, executor, config_root
        self._lock = RLock()
        self._cache = OrderedDict()

    def __call__(self, snapshot):
        from .professional_resources import resolve_harness_resource_profile, backend_environment
        from .thread_service import AttemptClaim
        from .delegated_runtime import json_document
        native = {} if self.executor is None else cast(dict[str, object],
            json_document(self.executor.capability.get('resource_profiles', {})))
        if snapshot.active_model_context is None or snapshot.runtime_mode == 'pi_reference' or self.owner is None or not (self.config_root / 'agent-resources.json').is_file():
            return native
        base = resolve_resource_profile(self.config_root, 'harness_engine')
        key = content_hash({'context': snapshot.active_model_context.to_document(), 'run': snapshot.run.run_id,
            'thread': snapshot.thread_id, 'configuration': base.revision})
        with self._lock:
            if key not in self._cache:
                context = snapshot.active_model_context
                claim = AttemptClaim(snapshot.thread_id, snapshot.run.run_id,
                    AttemptSnapshot('catalog', 'catalog', 'accepted', context.id), 'catalog', 'Read resource availability',
                    context.id, context.selection_revision, 'catalog', context)
                if base.installation_id and base.prepared_descriptor_json:
                    from dataclasses import replace
                    claim = replace(claim, submission={'_professional_backend': backend_environment(
                        self.config_root, base.installation_id, content_hash(json.loads(base.prepared_descriptor_json)))})
                prepared = self.owner.acquire(claim)
                try:
                    profile = resolve_harness_resource_profile(self.config_root, prepared_bindings(prepared))
                    document = profile.to_document()
                    if profile.private_json is not None:
                        document['_professional_selection'] = profile.private_document()
                    self._cache[key] = json.dumps(document)
                finally:
                    self.owner.release(prepared)
                while len(self._cache) > 8:
                    self._cache.popitem(last=False)
            self._cache.move_to_end(key)
            return {**native, 'harness_engine': json.loads(self._cache[key])}


class RemoteResourceCatalog:
    """Use only configured family origins and the existing private worker token."""
    def __init__(self, origins: str, operator_token: str, *, allowed_families: Collection[str] | None = None):
        from .worker_wake import is_valid_implementation_family, wake_token

        if allowed_families is None:
            permitted = {'pandapower', 'pypsa', 'native'}
        else:
            permitted = set(allowed_families)
            if any(not is_valid_implementation_family(item) for item in permitted):
                raise ValueError('worker resource family configuration is invalid')
        self._origins = {}
        for entry in origins.split(','):
            if entry.strip():
                family, separator, origin = entry.partition('=')
                if not separator or not is_valid_implementation_family(family) or family not in permitted:
                    raise ValueError('worker resource family configuration is invalid')
                self._origins[family] = origin.rstrip('/')
        self._token = wake_token(operator_token)

    def __call__(self, snapshot):
        origin = self._origins.get(snapshot.active_model_context.implementation_family)
        if origin is None:
            return {}
        request = Request(origin + '/threads/' + snapshot.thread_id + '/input-resources',
                          headers={'Authorization': 'Bearer ' + self._token})
        try:
            with urlopen(request, timeout=limits.input_catalog_read_seconds) as response:
                raw = response.read(limits.control_document_bytes+1)
            require_capacity('control_document_bytes', len(raw), phase='input.catalog.worker-response')
            document = json.loads(raw)
            if document.get('implementation_family') != snapshot.active_model_context.implementation_family or document['context_id'] != snapshot.active_model_context.id or document['selection_revision'] != snapshot.active_model_context.selection_revision:
                raise ValueError('worker resource context changed')
            return document['resource_profiles']
        except CapacityExceeded:
            raise
        except Exception:
            return {}  # Bounded unavailable state; no private endpoint or token in errors.
