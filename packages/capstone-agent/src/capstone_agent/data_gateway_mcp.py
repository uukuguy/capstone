"""Host-owned remote MCP resource. Credentials never cross the task boundary."""
from __future__ import annotations

import asyncio
from base64 import urlsafe_b64encode
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import RLock
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.exceptions import NoSuchResource

from .application_capacity import limits, require_capacity, CapacityExceeded


_TOOL_NAME = re.compile(r'[A-Za-z0-9_.-]{1,128}')
_INSTRUCTIONS_BYTES = 16384
# Agreed service entry points. Business operations never belong in this list.
_GATEWAY_ENTRY_POINTS = ('discover_gateway', 'describe_gateway_contract')
_SLICE_VIEW_OPERATIONS = frozenset({'list_slice_views', 'describe_slice_view', 'run_slice_view'})
_PROGRESSIVE = 'data-gateway/progressive-discovery'

def identity_text(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and not any(ord(c) < 32 or ord(c) == 127 for c in value)


def _guidance_text(value, max_bytes=8192):
    return (isinstance(value, str) and 0 < len(value.encode('utf-8')) <= max_bytes
            and not any((ord(c) < 32 and c not in '\n\r\t') or ord(c) == 127 for c in value))


def checked_verified_view_summary(value):
    """Validate bounded gateway-published verified view coverage summary."""
    if (not isinstance(value, dict) or not set(value) <= {'version', 'total_verified', 'coverage_by_entity'}
            or 'total_verified' not in value
            or type(value['total_verified']) is not int or not 0 <= value['total_verified'] <= 100000):
        raise GatewayError('gateway_catalog_invalid')
    if 'version' in value and not identity_text(value['version']):
        raise GatewayError('gateway_catalog_invalid')
    coverage = value.get('coverage_by_entity', [])
    if not isinstance(coverage, list) or len(coverage) > 64:
        raise GatewayError('gateway_catalog_invalid')
    seen_entities = set()
    normalized_coverage: list[dict[str, Any]] = []
    for entry in coverage:
        if (not isinstance(entry, dict) or not set(entry) <= {'entity_type', 'count', 'capabilities'}
                or not identity_text(entry.get('entity_type'))
                or entry['entity_type'] in seen_entities
                or type(entry.get('count')) is not int or not 0 <= entry['count'] <= 100000):
            raise GatewayError('gateway_catalog_invalid')
        seen_entities.add(entry['entity_type'])
        item: dict[str, Any] = {'entity_type': entry['entity_type'], 'count': entry['count']}
        if 'capabilities' in entry:
            caps = entry['capabilities']
            if (not isinstance(caps, list) or len(caps) > 16
                    or any(not identity_text(cap) for cap in caps)):
                raise GatewayError('gateway_catalog_invalid')
            item['capabilities'] = list(caps)
        normalized_coverage.append(item)
    result: dict[str, Any] = {'total_verified': value['total_verified']}
    if 'version' in value:
        result['version'] = value['version']
    if 'coverage_by_entity' in value:
        result['coverage_by_entity'] = normalized_coverage
    if len(encode(result)) > 4096:
        raise GatewayError('gateway_catalog_invalid')
    return result


def checked_slice_views_declaration(value):
    """Validate bounded gateway-published slice view rules in progressive discovery."""
    if isinstance(value, str):
        if not _guidance_text(value, 8192):
            raise GatewayError('gateway_catalog_invalid')
        return value
    if (not isinstance(value, dict) or not value
            or not set(value) <= {'version', 'guidance', 'verified_view_summary'}):
        raise GatewayError('gateway_catalog_invalid')
    result: dict[str, Any] = {}
    if 'version' in value:
        if not identity_text(value['version']):
            raise GatewayError('gateway_catalog_invalid')
        result['version'] = value['version']
    if 'guidance' in value:
        if not _guidance_text(value['guidance'], 8192):
            raise GatewayError('gateway_catalog_invalid')
        result['guidance'] = value['guidance']
    if 'verified_view_summary' in value:
        result['verified_view_summary'] = checked_verified_view_summary(value['verified_view_summary'])
    if len(encode(result)) > 8192:
        raise GatewayError('gateway_catalog_invalid')
    return result


def admitted_provider_guidance(catalog, names):
    """Provider declarations are scoped by actual admitted tool identities."""
    identifiers = {tool.get('progressive', {}).get('provider_id') or
        tool.get('_meta', {}).get('data-gateway/capability', {}).get('provider_id')
        for name in names if isinstance(tool := catalog.get('tools', {}).get(name), dict)}
    return deepcopy([provider for provider in catalog.get('providers', [])
                     if provider.get('id') in identifiers])


def admitted_slice_view_metadata(catalog, names, *, published_names=None):
    """Strip slice-view guidance/coverage when published slice-view ops are withheld by grants."""
    tools = catalog.get('tools', {})
    catalog_ops = (set(published_names) if published_names is not None
                   else {tool.get('name') for tool in tools.values() if isinstance(tool, dict)})
    if catalog_ops & _SLICE_VIEW_OPERATIONS:
        admitted_ops = {
            tool.get('name') for name in names
            if isinstance(tool := tools.get(name), dict)
        }
        if not (admitted_ops & _SLICE_VIEW_OPERATIONS):
            return None, None
    return deepcopy(catalog.get('slice_views')), deepcopy(catalog.get('verified_view_summary'))



def checked_instance_identity(value):
    """Project only the published v1 handshake identity; malformed means unknown."""
    if not isinstance(value, dict) or type(value.get('schema_version')) is not int or value['schema_version'] != 1:
        return None
    environment, source = value.get('environment'), value.get('data_source')
    if (not all(identity_text(value.get(key)) for key in ('instance_id', 'instance_name'))
            or type(value.get('offline')) is not bool
            or not isinstance(environment, dict) or not isinstance(source, dict)
            or not all(identity_text(environment.get(key)) for key in ('id', 'label'))
            or not identity_text(source.get('label'))):
        return None
    return {'schema_version': 1, 'instance_id': value['instance_id'], 'instance_name': value['instance_name'],
            **({'source_sha256': value['source_sha256']} if isinstance(value.get('source_sha256'), str)
               and re.fullmatch('[0-9a-f]{64}', value['source_sha256']) else {}),
            'environment': {key: environment[key] for key in ('id', 'label')},
            'offline': value['offline'], 'data_source': {'label': source['label']}}


@dataclass(frozen=True)
class InitializedGatewaySession:
    """Connection-local initialization data; never shared between MCP sessions."""
    session: object
    instructions: str | None = None
    server_info: object = None
    instance_identity: object = None
    progressive: object = None
    investigation: object = None
    http_client: object = None
    investigation_logs: object = None
    debug_source: object = None
    investigation_evidence: object = None

# These failures stop further remote probes in the admitted task. A new user
# instruction gets its own task state and can check the resource again.
TASK_STOP_ERRORS = frozenset({'gateway_timeout', 'gateway_transport_failed',
    'gateway_result_body_unavailable',
    'gateway_authentication_failed', 'gateway_endpoint_rejected', 'gateway_connection_failed', 'gateway_call_failed_no_retry',
    'gateway_catalog_invalid', 'gateway_catalog_unavailable', 'contract_publication_unavailable'})
_PUBLIC_GATEWAY_ERRORS = TASK_STOP_ERRORS | {'gateway_arguments_invalid', 'gateway_output_invalid',
    'gateway_operation_retry_blocked',
    'gateway_tool_not_admitted', 'gateway_policy_invalid', 'gateway_connection_config_invalid',
    'gateway_publication_changed', 'contract_publication_unavailable'}


class GatewayError(ValueError):
    """A public error code, without upstream exception text."""
    def __init__(self, code, request_id=None, *, validation_errors=None, result_unknown=False,
                 gateway_observed_status=None, retryable=False, source_limit=None):
        super().__init__(code)
        self.request_id = request_id if identity_text(request_id) else None
        self.validation_errors = validation_errors or []
        self.result_unknown = result_unknown
        self.gateway_observed_status = gateway_observed_status
        self.retryable = bool(retryable)
        self.source_limit = source_limit


def declared_object_tables(content):
    """Use only structural declarations, never arbitrary values in result rows."""
    data = content.get('data')
    provenance = content.get('provenance')
    facts = provenance.get('directory_facts') if isinstance(provenance, dict) else None
    names = set()
    if isinstance(data, dict):
        batch = data.get('business_resolutions')
        for entry in [data.get('business_resolution'), *(batch[:64] if isinstance(batch, list) else [])]:
            obj = entry.get('object') if isinstance(entry, dict) else None
            if isinstance(obj, dict) and isinstance(obj.get('table'), str):
                names.add(obj['table'])
    if isinstance(facts, dict) and facts.get('schema') == 'gateway-directory-facts/1':
        for key in ('objects', 'object_types', 'metrics'):
            rows = facts.get(key)
            if isinstance(rows, list):
                names.update(row['source_table'] for row in rows[:200]
                             if isinstance(row, dict) and isinstance(row.get('source_table'), str))
    return {name.strip().casefold() for name in names if 0 < len(name.strip()) <= 256}


def declared_object_ids(content):
    """Collect declared object identifiers from structural receipts, excluding known measurement sources."""
    data = content.get('data')
    provenance = content.get('provenance')
    facts = provenance.get('directory_facts') if isinstance(provenance, dict) else None
    object_ids = set()
    declared_sources = set()

    def _add(target, value):
        if isinstance(value, str):
            text = value.strip()
            if 0 < len(text) <= 256:
                target.add(text.casefold())

    if isinstance(data, dict):
        _add(declared_sources, data.get('data_source_id'))
        batch = data.get('business_resolutions')
        for entry in [data.get('business_resolution'), *(batch[:64] if isinstance(batch, list) else [])]:
            if not isinstance(entry, dict):
                continue
            _add(declared_sources, entry.get('data_source_id'))
            obj = entry.get('object')
            if isinstance(obj, dict):
                for key in ('object_id', 'id', 'object_ref'):
                    _add(object_ids, obj.get(key))
    if isinstance(facts, dict) and facts.get('schema') == 'gateway-directory-facts/1':
        objects = facts.get('objects')
        if isinstance(objects, list):
            for row in objects[:200]:
                if isinstance(row, dict):
                    for key in ('object_id', 'id', 'object_ref'):
                        _add(object_ids, row.get(key))
                    _add(declared_sources, row.get('data_source_id'))
        sources = facts.get('data_sources')
        if isinstance(sources, list):
            for row in sources[:200]:
                if isinstance(row, dict):
                    _add(declared_sources, row.get('data_source_id'))
                    _add(declared_sources, row.get('id'))
    return object_ids - declared_sources


def measurement_source_error(arguments, tables, object_ids=()):
    metric_keys = {'metric_id', 'measurement_id', 'metric_ids', 'measurement_ids'}
    if not (metric_keys & set(arguments)):
        return None
    raw_sources = []
    if isinstance(arguments.get('data_source_id'), str):
        raw_sources.append(('/data_source_id', arguments['data_source_id']))
    if isinstance(arguments.get('data_source_ids'), list):
        for idx, item in enumerate(arguments['data_source_ids'][:16]):
            if isinstance(item, str):
                raw_sources.append((f'/data_source_ids/{idx}', item))
    if not raw_sources:
        return None
    arg_object_ids = {
        arguments[key].strip().casefold()
        for key in ('object_id', 'object_ref', 'device_id')
        if isinstance(arguments.get(key), str) and arguments[key].strip()
    }
    if isinstance(arguments.get('object_ids'), list):
        arg_object_ids.update(
            item.strip().casefold() for item in arguments['object_ids'][:32]
            if isinstance(item, str) and item.strip()
        )
    arg_metric_ids = {
        arguments[key].strip().casefold()
        for key in ('metric_id', 'measurement_id')
        if isinstance(arguments.get(key), str) and arguments[key].strip()
    }
    for key in ('metric_ids', 'measurement_ids'):
        if isinstance(arguments.get(key), list):
            arg_metric_ids.update(
                item.strip().casefold() for item in arguments[key][:32]
                if isinstance(item, str) and item.strip()
            )
    for path, value in raw_sources:
        normalized = value.strip().casefold()
        if not normalized:
            continue
        if normalized in tables:
            return {'path': path, 'rule': 'object_table_is_not_measurement_source', 'actual_type': 'string'}
        if normalized in arg_object_ids or normalized in object_ids:
            return {'path': path, 'rule': 'object_id_is_not_measurement_source', 'actual_type': 'string'}
        if normalized in arg_metric_ids:
            return {'path': path, 'rule': 'metric_id_is_not_measurement_source', 'actual_type': 'string'}
    return None


def argument_validation_details(error):
    """Expose bounded schema locations and types, never argument values."""
    pending, leaves = [error], []
    for _ in range(32):
        if not pending:
            break
        item = pending.pop()
        if item.context:
            pending.extend(item.context[:8])
        else:
            leaves.append(item)
    result = []
    for item in sorted(leaves, key=lambda item: len(item.absolute_path), reverse=True)[:8]:
        path = '/' + '/'.join(str(part).replace('~', '~0').replace('/', '~1') for part in item.absolute_path)
        value = item.instance
        if item.validator == 'required' and isinstance(value, dict) and isinstance(item.validator_value, list):
            for field in item.validator_value:
                if not isinstance(field, str) or field in value:
                    continue
                missing = path.rstrip('/') + '/' + field.replace('~', '~0').replace('/', '~1')
                detail = {'path': missing[:256], 'rule': 'required', 'actual_type': 'missing'}
                if detail not in result:
                    result.append(detail)
                if len(result) >= 8:
                    return result
            continue
        actual = ('null' if value is None else 'boolean' if isinstance(value, bool) else
                  'object' if isinstance(value, dict) else 'array' if isinstance(value, list) else
                  'string' if isinstance(value, str) else 'integer' if isinstance(value, int) else 'number')
        detail = {'path': path[:256], 'rule': str(item.validator)[:64], 'actual_type': actual}
        if item.validator == 'type':
            detail['expected'] = item.validator_value
        if item.validator == 'enum' and isinstance(item.validator_value, list):
            detail['allowed_values'] = [
                v for v in item.validator_value[:16]
                if isinstance(v, (str, int, float, bool)) or v is None
            ]
        if item.validator == 'pattern' and isinstance(item.validator_value, str):
            detail['pattern'] = item.validator_value[:128]
        if item.validator == 'additionalProperties' and isinstance(value, dict) and isinstance(item.schema, dict):
            props = item.schema.get('properties') if isinstance(item.schema.get('properties'), dict) else {}
            if props:
                unexpected = sorted(k for k in value.keys() if k not in props)[:8]
                if unexpected:
                    detail['unexpected_keys'] = unexpected
                detail['allowed_keys'] = sorted(props.keys())[:16]
        if item.validator in {'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'minItems', 'maxItems', 'minLength', 'maxLength'}:
            bound = item.validator_value
            try:
                if type(bound) in {int, float} and math.isfinite(bound):
                    detail['bound'] = bound
            except OverflowError:
                pass
        if detail not in result:
            result.append(detail)
        if len(result) >= 8:
            break
    return result


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False).encode()


def fingerprint(value):
    return sha256(encode(value)).hexdigest()


def gateway_http_timeout():
    """Keep connection setup short. A tool read may use the admitted tool budget.

    A fixed 30s client read expires before ``mcp_tool_seconds`` and is then
    recorded as ``gateway_timeout``, which stops every later gateway call in
    the same task.
    """
    import httpx
    setup = 30.0
    return httpx.Timeout(connect=setup, read=float(limits.mcp_tool_seconds), write=setup, pool=setup)


def _deny(uri):
    raise NoSuchResource(ref=uri)


def _exception_chain(error):
    """Traverse bounded connection teardown groups without exporting their messages."""
    pending, seen = [error], set()
    for _ in range(32):
        if not pending:
            break
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        pending.extend(getattr(current, 'exceptions', ()))
        if current.__cause__ is not None:
            pending.append(current.__cause__)


def unwrap_gateway_error(error):
    return next((exc for exc in _exception_chain(error) if isinstance(exc, GatewayError)), None)


def public_failure(error, fallback):
    import httpx
    transport_failure = None
    for current in _exception_chain(error):
        # MCP task groups may wrap a pre-call admission rejection during context
        # teardown. Preserve only fixed public codes, never exception messages.
        if isinstance(current, GatewayError) and str(current) in _PUBLIC_GATEWAY_ERRORS:
            return str(current)
        if getattr(getattr(current, 'response', None), 'status_code', None) in {401, 403}:
            return 'gateway_authentication_failed'
        if getattr(getattr(current, 'response', None), 'status_code', None) == 421:
            return 'gateway_endpoint_rejected'
        if isinstance(current, (TimeoutError, httpx.TimeoutException)):
            transport_failure = 'gateway_timeout'
        elif isinstance(current, httpx.TransportError) and transport_failure is None:
            transport_failure = 'gateway_transport_failed'
    return transport_failure or fallback


def _is_transient_connect_error(error):
    """True only when every unwrapped cause is a transient pre-handshake transport error."""
    import httpx
    pending, seen, leaves = [error], set(), []
    transient_types = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError,
                       httpx.RemoteProtocolError, httpx.WriteError, OSError)
    for _ in range(32):
        if not pending:
            break
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, (GatewayError, CapacityExceeded, asyncio.CancelledError, httpx.HTTPStatusError)):
            return False
        nested = list(getattr(current, 'exceptions', ()))
        if current.__cause__ is not None:
            nested.append(current.__cause__)
        if nested:
            pending.extend(nested)
        else:
            leaves.append(current)
    return bool(leaves) and all(isinstance(leaf, transient_types) for leaf in leaves)


def readonly_coverage(output_schema, result, arguments):
    """Check declared Result and pagination semantics, never arbitrary row cells.

    An empty continuation on a later page proves only that the page is last.
    A generic Result with opaque data alone does not certify full coverage.
    """
    if not isinstance(output_schema, dict) or not isinstance(result, dict):
        return 'unknown'
    props = output_schema.get('properties')
    if not isinstance(props, dict):
        return 'unknown'
    status = props.get('status')
    standard = (isinstance(status, dict)
                and isinstance(status.get('enum'), list)
                and sorted(v for v in status['enum'] if isinstance(v, str)) == ['error', 'ok', 'partial', 'unavailable']
                and {'data', 'gaps', 'provenance'} <= props.keys())
    if standard:
        if result.get('status') != 'ok' or result.get('gaps'):
            return 'partial'
        result = result.get('data')
        if not isinstance(result, dict):
            return 'unknown'
        if result.get('next_action'):
            return 'partial'
        schema = props['data']
        props = schema.get('properties') if isinstance(schema, dict) else None
        if not isinstance(props, dict):
            return 'unknown'
    markers = {'complete': True, 'has_more': False, 'truncated': False,
               'next_cursor': None, 'next_offset': None}
    declared = markers.keys() & props.keys()
    if not declared:
        return 'unknown'
    if any(arguments.get(key) not in (None, '', 0) for key in ('cursor', 'offset', 'page_token')):
        return 'partial'
    if any(result[key] is not markers[key] for key in declared if key in result):
        return 'partial'
    if not declared <= result.keys() or declared == {'truncated'}:
        return 'unknown'
    return 'complete'


def validate(schema, value):
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, registry=Registry(retrieve=_deny)).validate(value)


def slice_window_schema(data, arguments):
    """Select the exact view-bound schema from a current description."""
    if not isinstance(data, dict):
        raise GatewayError('gateway_output_invalid')
    if 'window_contract' not in data:
        return None  # Older publications expose only the operation schema.
    contract = data['window_contract']
    view = arguments['slice_view_id']
    if (not isinstance(contract, dict) or contract.get('version') != 'slice-view-window/1'
            or contract.get('operation') != 'run_slice_view'
            or contract.get('selector') != {'parameter': 'slice_view_id', 'value': view}
            or not isinstance((revision := contract.get('revision')), str)
            or not re.fullmatch(r'[a-f0-9]{64}', revision)):
        raise GatewayError('gateway_output_invalid')
    if 'page_ref' in arguments:
        schema = contract.get('continuation_schema')
        if schema is None:
            raise GatewayError('gateway_arguments_invalid')
    else:
        schema = data.get('call_schema')
    if (not isinstance(schema, dict) or not isinstance(schema.get('properties'), dict)
            or schema['properties'].get('slice_view_id') != {'const': view}):
        raise GatewayError('gateway_output_invalid')
    return schema


class DataGatewayMcp:
    def __init__(self, connection_path: Path, policy: dict, *, connect=None):
        self.connection_path = Path(connection_path)
        self.policy = deepcopy(policy)
        allowed = policy.get('allowed_tools', [])
        # v1 supports existing private configurations only. Production uses v2:
        # application authorization of safe effects on this fixed trusted service.
        legacy = (set(policy) == {'schema', 'resource_id', 'namespace', 'allowed_tools'}
            and policy.get('schema') == 'capstone-data-gateway/1'
            and isinstance(allowed, list) and bool(allowed)
            and all(isinstance(n, str) and _TOOL_NAME.fullmatch(n) for n in allowed)
            and len(set(allowed)) == len(allowed))
        dynamic = (set(policy) == {'schema', 'resource_id', 'namespace', 'admission'}
            and policy.get('schema') == 'capstone-data-gateway/2'
            and policy.get('admission') == 'trusted-service-safe-effects')
        if (not (legacy or dynamic) or policy.get('resource_id') != 'data-gateway'
                or policy.get('namespace') != 'data_gateway_'):
            raise GatewayError('gateway_policy_invalid')
        try:
            path = self.connection_path
            if path.is_symlink() or path.stat().st_mode & 0o077:
                raise ValueError()
            if path.stat().st_size > 16384:
                raise ValueError()
            connection = json.loads(path.read_text())
            address = urlsplit(connection['url'])
            if address.port is not None and not 0 < address.port <= 65535:
                raise ValueError()
            if 'origin_authority' in connection:
                origin = connection['origin_authority']
                if not isinstance(origin, str) or len(origin) > 256 or any(ord(c) <= 32 or ord(c) == 127 for c in origin):
                    raise ValueError()
                original = urlsplit(address.scheme + '://' + origin)
                default_port = 443 if address.scheme == 'https' else 80
                if (original.netloc != origin or original.hostname not in {'localhost', '127.0.0.1', '::1'}
                        or original.username is not None or original.password is not None
                        or original.path or original.query or original.fragment
                        or (original.port or default_port) != (address.port or default_port)):
                    raise ValueError()
            if (not {'transport', 'url', 'headers'} <= set(connection) or set(connection) - {'transport', 'url', 'headers', 'name', 'origin_authority'}
                    or ('name' in connection and not identity_text(connection['name']))
                    or connection['transport'] != 'streamable-http'
                    or address.scheme not in {'http', 'https'} or not address.hostname
                    or address.username or address.password or address.query or address.fragment
                    or not isinstance(connection['headers'], dict)
                    or set(connection['headers']) != {'Authorization'}
                    or not isinstance(connection['headers']['Authorization'], str)
                    or not connection['headers']['Authorization'].startswith('Bearer ')
                    or len(connection['headers']['Authorization']) < 15
                    or any(c in connection['headers']['Authorization'] for c in '\r\n')):
                raise ValueError()
        except Exception:
            raise GatewayError('gateway_connection_config_invalid') from None
        self._connection = connection
        self.connect = connect or self._connect
        self._accepted = {}
        self._protected = {}
        self._exact_sections = {}
        self._exact_lock = RLock()

    def public_identity(self):
        address = urlsplit(self._connection['url'])
        hostname = address.hostname
        host = f'[{hostname}]' if ':' in hostname else hostname
        result = {'display_address': f'{host}:{address.port or (443 if address.scheme == "https" else 80)}'}
        if self._connection.get('name'):
            result['connection_name'] = self._connection['name']
        return result

    @asynccontextmanager
    async def _connect(self):
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        headers = dict(self._connection['headers'])
        if 'origin_authority' in self._connection:
            headers['Host'] = self._connection['origin_authority']
        delays = getattr(self, '_connect_retry_delays', (0.5, 1.5, 3.0))
        for attempt in range(len(delays) + 1):
            entered = False
            try:
                async with httpx.AsyncClient(headers=headers, timeout=gateway_http_timeout(),
                                             trust_env=False, follow_redirects=False) as client:
                    async with streamable_http_client(self._connection['url'], http_client=client) as (reader, writer, _):
                        async with ClientSession(reader, writer) as session:
                            initialized = await session.initialize()
                            experimental = initialized.capabilities.experimental
                            instance = experimental.get('data-gateway/identity') if isinstance(experimental, dict) else None
                            declaration = experimental.get(_PROGRESSIVE) if isinstance(experimental, dict) else None
                            investigation = experimental.get('data-gateway/investigation') if isinstance(experimental, dict) else None
                            entered = True
                            yield InitializedGatewaySession(session, initialized.instructions, initialized.serverInfo.model_dump(),
                                                            instance, declaration, investigation, client,
                                                            experimental.get('data-gateway/investigation-logs') if isinstance(experimental, dict) else None,
                                                            experimental.get('data-gateway/debug-source') if isinstance(experimental, dict) else None,
                                                            experimental.get('data-gateway/investigation-evidence') if isinstance(experimental, dict) else None)
                            return
            except Exception as error:
                if not entered and attempt < len(delays) and _is_transient_connect_error(error):
                    await asyncio.sleep(delays[attempt])
                    continue
                raise

    @asynccontextmanager
    async def investigation_access(self):
        """Use on a dedicated backend connection. Never publish this object in the tool catalog."""
        from .gateway_investigation import GatewayInvestigation
        async with self.connect() as connection:
            yield await GatewayInvestigation.discover(getattr(connection, 'http_client', None),
                self._connection['url'], getattr(connection, 'investigation', None),
                getattr(connection, 'investigation_logs', None))

    def _progressive_declaration(self, connection):
        declaration = getattr(connection, 'progressive', None)
        if not isinstance(declaration, dict) or declaration.get('version') != '1':
            return None
        try:
            if (declaration['transport'] != 'resources/read'
                    or declaration['request_encoding'] != 'base64url-unpadded-utf8-json'
                    or declaration['fingerprint_version'] != 'canonical-json-sha256/1'
                    or checked_instance_identity(declaration['identity']) is None
                    or not all(identity_text(declaration[k]) for k in ('publication_revision', 'access_view_id'))):
                raise ValueError()
            for key in ('catalog_items', 'catalog_bytes', 'batch_items', 'batch_bytes', 'request_bytes'):
                if type(declaration['limits'][key]) is not int or declaration['limits'][key] <= 0:
                    raise ValueError()
            for operation in ('catalog', 'contracts', 'check'):
                entry = declaration['entries'][operation]
                # Only service-owned metadata resource URIs, never endpoints or files.
                uri = entry['uri_template']
                if (not isinstance(uri, str) or not uri.startswith('gateway://discovery/')
                        or uri.count('{request}') != 1 or len(uri) > 512):
                    raise ValueError()
                Draft202012Validator.check_schema(entry['input_schema'])
        except (KeyError, TypeError, ValueError):
            raise GatewayError('gateway_catalog_invalid') from None
        return deepcopy(declaration)

    async def _progressive_request(self, connection, declaration, operation, arguments):
        entry = declaration['entries'][operation]
        try:
            validate(entry['input_schema'], arguments)
            raw = encode(arguments)
            if len(raw) > min(declaration['limits']['request_bytes'], limits.mcp_frame_bytes):
                raise ValueError()
            uri = entry['uri_template'].replace('{request}', urlsafe_b64encode(raw).decode().rstrip('='))
            from pydantic import AnyUrl
            session: Any = getattr(connection, 'session', connection)
            result = await session.read_resource(AnyUrl(uri))
            if len(result.contents) != 1 or not isinstance(getattr(result.contents[0], 'text', None), str):
                raise ValueError()
            body = result.contents[0].text
            maximum = declaration['limits']['batch_bytes' if operation == 'contracts' else 'catalog_bytes']
            if len(body.encode()) > min(maximum, limits.mcp_frame_bytes):
                raise ValueError()
            packet = json.loads(body)
            if (not isinstance(packet, dict) or packet.get('protocol_version') != '1'
                    or packet.get('source_accessed') is not False):
                raise ValueError()
            if packet.get('access_view_id') != declaration['access_view_id']:
                raise GatewayError('gateway_publication_changed')
            if packet.get('status') == 'error':
                code = packet.get('error', {}).get('code')
                raise GatewayError('gateway_publication_changed' if code in {
                    'publication_changed', 'authorization_view_changed', 'tool_contract_changed'} else 'gateway_catalog_invalid')
            if packet.get('status') not in ('ok', 'partial'):
                raise ValueError()
            if operation != 'check' and packet.get('publication_revision') != declaration['publication_revision']:
                raise GatewayError('gateway_publication_changed')
            return packet
        except GatewayError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError):
            raise GatewayError('gateway_catalog_invalid') from None

    async def _prepare_progressive(self, connection, declaration):
        tools, published_names, cursors, cursor, providers = {}, set(), set(), None, None
        slice_views_seen, slice_views = False, None
        summary_seen, verified_view_summary = False, None
        entries_seen, declared_entry_tools = False, None
        aliases_seen, view_search_aliases = False, None
        for _ in range(128):
            arguments = {'view': 'tools', 'publication_revision': declaration['publication_revision']}
            if cursor:
                arguments['cursor'] = cursor
            packet = await self._progressive_request(connection, declaration, 'catalog', arguments)
            items = packet.get('items')
            if (packet.get('view') != 'tools' or not isinstance(items, list)
                    or len(items) > declaration['limits']['catalog_items']):
                raise GatewayError('gateway_catalog_invalid')
            current_providers = packet.get('providers', [])
            if (not isinstance(current_providers, list) or any(not isinstance(provider, dict)
                    or not identity_text(provider.get('id')) for provider in current_providers)
                    or len({provider['id'] for provider in current_providers}) != len(current_providers)):
                raise GatewayError('gateway_catalog_invalid')
            if providers is not None and providers != current_providers:
                raise GatewayError('gateway_publication_changed')
            providers = deepcopy(current_providers)
            current_slice_views = (checked_slice_views_declaration(packet['slice_views'])
                                   if 'slice_views' in packet else None)
            if slice_views_seen and current_slice_views != slice_views:
                raise GatewayError('gateway_publication_changed')
            slice_views_seen = True
            slice_views = deepcopy(current_slice_views)
            current_view_summary = (checked_verified_view_summary(packet['verified_view_summary'])
                                    if 'verified_view_summary' in packet else None)
            if summary_seen and current_view_summary != verified_view_summary:
                raise GatewayError('gateway_publication_changed')
            summary_seen = True
            verified_view_summary = deepcopy(current_view_summary)
            current_entries = None
            if 'entry_tools' in packet:
                raw_entries = packet['entry_tools']
                if (not isinstance(raw_entries, list) or len(raw_entries) > 16
                        or any(not isinstance(item, str) or not _TOOL_NAME.fullmatch(item) for item in raw_entries)):
                    raise GatewayError('gateway_catalog_invalid')
                current_entries = list(raw_entries)
            if entries_seen and current_entries != declared_entry_tools:
                raise GatewayError('gateway_publication_changed')
            entries_seen = True
            declared_entry_tools = deepcopy(current_entries)
            current_aliases = None
            if 'view_search_aliases' in packet:
                raw_aliases = packet['view_search_aliases']
                if (not isinstance(raw_aliases, list) or len(raw_aliases) > 64
                        or any(not isinstance(term, str) or not 0 < len(term) <= 100 or any(ord(c) < 32 for c in term)
                               for term in raw_aliases)):
                    raise GatewayError('gateway_catalog_invalid')
                current_aliases = list(raw_aliases)
            if aliases_seen and current_aliases != view_search_aliases:
                raise GatewayError('gateway_publication_changed')
            aliases_seen = True
            view_search_aliases = deepcopy(current_aliases)
            for item in items:
                if (not isinstance(item, dict) or not isinstance(item.get('name'), str)
                        or not _TOOL_NAME.fullmatch(item['name'])
                        or not all(identity_text(item.get(k)) for k in ('tool_key', 'tool_contract_revision', 'summary_revision'))
                        or item.get('output_schema_state') not in ('declared', 'absent')
                        or not isinstance(item.get('section_fingerprints'), dict)):
                    raise GatewayError('gateway_catalog_invalid')
                name = self.policy['namespace'] + item['name']
                if name in tools:
                    raise GatewayError('gateway_catalog_invalid')
                published_names.add(item['name'])
                effects = item.get('effects')
                if self.policy['schema'] == 'capstone-data-gateway/1':
                    admitted = item['name'] in self.policy['allowed_tools']
                else:
                    admitted = (isinstance(effects, dict) and type(effects.get('readOnlyHint')) is bool
                                and effects.get('destructiveHint') is False and effects.get('openWorldHint') is False)
                if admitted:
                    capability = item.get('capability') or {}
                    description = capability.get('semantics', {}).get('purpose', item['name'])
                    tools[name] = {'name': item['name'], 'description': description, 'annotations': effects,
                        '_meta': {'data-gateway/capability': capability,
                                  'data-gateway/toolset': item.get('toolset_id')}, 'progressive': deepcopy(item)}
            cursor = packet.get('next_cursor')
            if not cursor:
                if packet.get('truncated') is not False:
                    raise GatewayError('gateway_catalog_invalid')
                break
            if (not isinstance(cursor, str) or not 0 < len(cursor) <= 16384
                    or any(ord(c) < 32 for c in cursor) or cursor in cursors or not items):
                raise GatewayError('gateway_catalog_invalid')
            cursors.add(cursor)
        else:
            raise GatewayError('gateway_catalog_invalid')
        if not tools:
            raise GatewayError('gateway_catalog_unavailable')
        entry_tools = []
        for raw_name in (declared_entry_tools or ()):
            prefixed = self.policy['namespace'] + raw_name
            if prefixed in tools and prefixed not in entry_tools:
                entry_tools.append(prefixed)
            if len(entry_tools) >= 6:
                break
        value = {'resource_id': self.policy['resource_id'], 'tools': tools,
                 'tool_hashes': {name: item['progressive']['tool_contract_revision'] for name, item in tools.items()},
                 'entry_tools': entry_tools, 'instructions': getattr(connection, 'instructions', '') or '',
                 'instance': checked_instance_identity(declaration['identity']), 'progressive': declaration}
        # Source identity belongs to the current initialize response.
        value['instance'].pop('source_sha256', None)
        live = checked_instance_identity(getattr(connection, 'instance_identity', None))
        if live and live['instance_id'] == value['instance']['instance_id'] and live.get('source_sha256'):
            value['instance']['source_sha256'] = live['source_sha256']
        retained_providers = admitted_provider_guidance({**value, 'providers': providers or []}, tools)
        if retained_providers:
            value['providers'] = retained_providers
        admitted_slice_views, admitted_view_summary = admitted_slice_view_metadata(
            {'tools': tools, 'slice_views': slice_views, 'verified_view_summary': verified_view_summary},
            tools, published_names=published_names)
        if admitted_slice_views is not None:
            value['slice_views'] = admitted_slice_views
        if admitted_view_summary is not None:
            value['verified_view_summary'] = admitted_view_summary
        if view_search_aliases:
            value['view_search_aliases'] = view_search_aliases
        require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_catalog')
        return {**value, 'revision': fingerprint(value)}

    def cached_exact_contracts(self, names, catalog):
        """Return already-cached exact tool schemas without network I/O."""
        if 'progressive' not in catalog:
            return {name: deepcopy(catalog['tools'][name]) for name in names if name in catalog['tools']}
        declaration = catalog['progressive']
        result = {}
        for name in dict.fromkeys(names):
            if name not in catalog['tools']:
                continue
            item = catalog['tools'][name]['progressive']
            key = (declaration['identity']['instance_id'], declaration['access_view_id'],
                   declaration['publication_revision'], item['tool_key'], item['tool_contract_revision'])
            with self._exact_lock:
                sections = deepcopy(self._exact_sections.get(key))
            if not sections:
                continue
            needed = ('usage', 'input_schema', 'output_schema') if item['output_schema_state'] == 'declared' else ('usage', 'input_schema')
            if any(s not in sections for s in needed):
                continue
            entry = {**deepcopy(catalog['tools'][name]), 'inputSchema': deepcopy(sections['input_schema']),
                     'usage': deepcopy(sections['usage'])}
            if item['output_schema_state'] == 'declared':
                entry['outputSchema'] = deepcopy(sections['output_schema'])
            result[name] = entry
        return result

    async def exact_contracts(self, names, catalog, *, connection=None):
        """Resolve selected schemas without changing the admitted metadata snapshot."""
        if (self._accepted.get(catalog.get('revision')) != catalog or not isinstance(names, list)
                or any(name not in catalog['tools'] for name in names)):
            raise GatewayError('gateway_tool_not_admitted')
        if 'progressive' not in catalog:
            return {name: deepcopy(catalog['tools'][name]) for name in names}
        if connection is None:
            try:
                async with asyncio.timeout(limits.mcp_catalog_seconds):
                    async with self.connect() as connected:
                        return await self.exact_contracts(names, catalog, connection=connected)
            except GatewayError:
                raise
            except CapacityExceeded:
                raise
            except Exception as error:
                raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None
        declaration = catalog['progressive']
        current = self._progressive_declaration(connection)
        if current != declaration:
            raise GatewayError('gateway_publication_changed')
        pending, selected, resolved_sections = [], {}, {}
        for name in dict.fromkeys(names):
            item = catalog['tools'][name]['progressive']
            key = (declaration['identity']['instance_id'], declaration['access_view_id'],
                   declaration['publication_revision'], item['tool_key'], item['tool_contract_revision'])
            with self._exact_lock:
                sections = deepcopy(self._exact_sections.get(key, {}))
            resolved_sections[key] = sections
            needed = [s for s in ('usage', 'input_schema', 'output_schema')
                      if s not in sections and (s != 'output_schema' or item['output_schema_state'] == 'declared')]
            selected[name] = (item, key)
            if needed:
                pending.append({'tool_key': item['tool_key'], 'tool_contract_revision': item['tool_contract_revision'], 'sections': needed})
        batch_size = min(8, declaration['limits']['batch_items'])
        for start in range(0, len(pending), batch_size):
            requests = pending[start:start + batch_size]
            packet = await self._progressive_request(connection, declaration, 'contracts',
                {'publication_revision': declaration['publication_revision'], 'requests': requests})
            items = packet.get('items')
            if not isinstance(items, list) or len(items) != len(requests):
                raise GatewayError('gateway_catalog_invalid')
            staged = []
            for request, response in zip(requests, items):
                item, key = next((i, k) for i, k in selected.values() if i['tool_key'] == request['tool_key'])
                if (not isinstance(response, dict) or response.get('status') != 'ok'
                        or any(response.get(k) != item.get(k) for k in ('tool_key', 'name', 'id', 'registration_id',
                            'provider_id', 'toolset_id', 'tool_contract_revision', 'output_schema_state'))
                        or set(response.get('sections', {})) != set(request['sections'])):
                    raise GatewayError('gateway_catalog_invalid')
                sections = response['sections']
                for section, body in sections.items():
                    digest = fingerprint(body)
                    if (digest != item['section_fingerprints'].get(section)
                            or digest != response.get('section_fingerprints', {}).get(section)
                            or not isinstance(body, dict if section == 'usage' else (dict, bool))):
                        raise GatewayError('gateway_catalog_invalid')
                    if section != 'usage':
                        Draft202012Validator.check_schema(body)
                staged.append((key, sections))
            for key, sections in staged:
                resolved_sections[key].update(deepcopy(sections))
                with self._exact_lock:
                    self._exact_sections.pop(key, None)
                    self._exact_sections[key] = deepcopy(resolved_sections[key])
                    while sum(len(encode(value)) for value in self._exact_sections.values()) > limits.history_context_bytes:
                        self._exact_sections.pop(next(iter(self._exact_sections)))
        result = {}
        for name, (item, key) in selected.items():
            sections = resolved_sections[key]
            result[name] = {**deepcopy(catalog['tools'][name]), 'inputSchema': deepcopy(sections['input_schema']),
                            'usage': deepcopy(sections['usage'])}
            if item['output_schema_state'] == 'declared':
                result[name]['outputSchema'] = deepcopy(sections['output_schema'])
        return result

    async def _catalog(self, session, *, tool_name=None):
        instructions = getattr(session, 'instructions', None) if hasattr(session, 'session') else None
        server_info = getattr(session, 'server_info', None)
        instance = checked_instance_identity(getattr(session, 'instance_identity', None))
        session = getattr(session, 'session', session)
        if tool_name is None:
            if instructions is None:
                instructions = ''
            if not isinstance(instructions, str) or len(instructions.encode('utf-8')) > _INSTRUCTIONS_BYTES:
                raise GatewayError('gateway_catalog_invalid')
        schemas, cursor, seen_names, seen_cursors = {}, None, set(), set()
        for _ in range(16):
            page = await session.list_tools(**({'cursor': cursor} if cursor else {}))
            for tool in page.tools:
                if tool_name is not None and tool.name != tool_name.removeprefix(self.policy['namespace']):
                    continue
                if (not isinstance(tool.name, str) or not _TOOL_NAME.fullmatch(tool.name)
                        or tool.name in seen_names):
                    raise GatewayError('gateway_catalog_invalid')
                seen_names.add(tool.name)
                name = self.policy['namespace'] + tool.name
                document = tool.model_dump(mode='json', by_alias=True, exclude_none=True)
                if self.policy['schema'] == 'capstone-data-gateway/1':
                    if tool.name not in self.policy['allowed_tools']:
                        continue
                else:
                    effects = document.get('annotations')
                    if (not isinstance(effects, dict)
                            or type(effects.get('readOnlyHint')) is not bool
                            or effects.get('destructiveHint') is not False
                            or effects.get('openWorldHint') is not False):
                        continue
                try:
                    if document['name'] != tool.name:
                        raise ValueError()
                    # Admission validates schemas. At call time compare the full
                    # published contract first, so even an invalid changed schema
                    # remains a rejection of this tool rather than the whole task.
                    if tool_name is None:
                        Draft202012Validator.check_schema(document['inputSchema'])
                        if 'outputSchema' in document:
                            Draft202012Validator.check_schema(document['outputSchema'])
                except Exception:
                    raise GatewayError('gateway_catalog_invalid') from None
                schemas[name] = document
            next_cursor = page.nextCursor
            if not next_cursor:
                break
            if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
                raise GatewayError('gateway_catalog_invalid')
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        else:
            raise GatewayError('gateway_catalog_invalid')
        if tool_name is None and not schemas:
            raise GatewayError('gateway_catalog_unavailable')
        value = {'resource_id': self.policy['resource_id'], 'tools': schemas,
                 'tool_hashes': {n: fingerprint(s) for n, s in schemas.items()}}
        if tool_name is None:
            value['entry_tools'] = [self.policy['namespace'] + entry for entry in _GATEWAY_ENTRY_POINTS
                                    if self.policy['namespace'] + entry in schemas]
            value['instructions'] = instructions
            if instance is not None:
                value['instance'] = instance
            if isinstance(server_info, dict):
                value['server_info'] = {key: server_info[key] for key in ('name', 'version') if identity_text(server_info.get(key))}
        require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_catalog')
        return {**value, 'revision': fingerprint(value)}

    async def _publication(self, connection, tool):
        session = getattr(connection, 'session', connection)
        response = await session.call_tool(tool, arguments={})
        value = response.model_dump(mode='json', by_alias=True, exclude_none=True)
        require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_contract')
        body = value.get('structuredContent')
        if not isinstance(body, dict):
            try:
                body = json.loads(next(item['text'] for item in value.get('content', []) if item.get('type') == 'text'))
            except Exception:
                raise GatewayError('gateway_catalog_invalid') from None
        request_id = body.get('provenance', {}).get('request_id')
        if value.get('isError') or body.get('status') == 'error':
            raise GatewayError('contract_publication_unavailable', request_id)
        data = body.get('data', {})
        stamp = data.get('contract_updated_at')
        from datetime import datetime
        try:
            if not isinstance(stamp, str) or datetime.fromisoformat(stamp).utcoffset() is None:
                raise ValueError()
        except (ValueError, TypeError):
            raise GatewayError('gateway_catalog_invalid', request_id) from None
        if tool == 'check_gateway_contract':
            if not {'instance_id', 'contract_updated_at'} <= set(data) or not identity_text(data.get('instance_id')):
                raise GatewayError('gateway_catalog_invalid', request_id)
            return deepcopy(data)
        return stamp

    async def _accept_catalog(self, session, catalog):
        from .instance_access import discover
        protected = await discover(session, catalog)
        revision = catalog['revision']
        # Resource reads are optional on old gateways. Once observed, a
        # restriction is monotone for this authenticated publication. A failed
        # or narrower refresh must not open a parallel lane to a new task.
        with self._exact_lock:
            self._protected[revision] = self._protected.get(revision, frozenset()) | protected
            self._accepted[revision] = deepcopy(catalog)
            while len(self._accepted) > 64:
                oldest = next(iter(self._accepted))
                self._accepted.pop(oldest, None)
                self._protected.pop(oldest, None)
        return deepcopy(catalog)

    def protected_tools(self, catalog):
        revision = catalog.get('revision')
        with self._exact_lock:
            if self._accepted.get(revision) != catalog:
                return frozenset()
            return self._protected.get(revision, frozenset())

    async def _prepare_connected(self, session):
        declaration = self._progressive_declaration(session)
        if declaration is not None:
            catalog = await self._prepare_progressive(session, declaration)
            await self._accept_catalog(session, catalog)
            if catalog.get('entry_tools'):
                await self.exact_contracts(catalog['entry_tools'], catalog, connection=session)
            return catalog
        catalog = await self._catalog(session)
        if self.policy['namespace'] + 'check_gateway_contract' in catalog['tools']:
            before = await self._publication(session, 'check_gateway_contract')
            # The first list detects supported publication guards. Bracket the
            # admitted catalog with those guards; model discovery and complete
            # usage contracts are not prerequisites for host admission.
            catalog = await self._catalog(session)
            after = await self._publication(session, 'check_gateway_contract')
            if not isinstance(after, dict):
                raise GatewayError('gateway_catalog_invalid')
            instance = catalog.get('instance', {}).get('instance_id')
            if (before != after
                    or (instance and instance != after['instance_id'])):
                raise GatewayError('gateway_publication_changed')
            catalog.pop('revision')
            catalog['contract_publication'] = after
            catalog['revision'] = fingerprint(catalog)
        return await self._accept_catalog(session, catalog)

    async def refresh_catalog(self, catalog):
        if self._accepted.get(catalog.get('revision')) != catalog:
            raise GatewayError('gateway_tool_not_admitted')
        try:
            async with asyncio.timeout(limits.mcp_catalog_seconds):
                for attempt in range(2):
                    try:
                        async with self.connect() as session:
                            live = checked_instance_identity(getattr(session, 'instance_identity', None))
                            cached_instance = catalog.get('instance') or {}
                            raw_server = getattr(session, 'server_info', None)
                            live_server = (
                                {key: raw_server[key] for key in ('name', 'version') if identity_text(raw_server.get(key))}
                                if isinstance(raw_server, dict) else {}
                            )
                            cached_server = catalog.get('server_info') or {}
                            if ((live or {}).get('source_sha256') != cached_instance.get('source_sha256')
                                    or (live and live['instance_id'] != cached_instance.get('instance_id'))
                                    or (cached_server and live_server and live_server != cached_server)):
                                return await self._prepare_connected(session)
                            if 'progressive' in catalog:
                                declaration = self._progressive_declaration(session)
                                if declaration == catalog['progressive']:
                                    return await self._accept_catalog(session, catalog)
                                return await self._prepare_connected(session)
                            if 'contract_publication' in catalog:
                                current = await self._publication(session, 'check_gateway_contract')
                                if current == catalog['contract_publication']:
                                    return await self._accept_catalog(session, catalog)
                            return await self._prepare_connected(session)
                    except GatewayError as error:
                        if attempt == 0 and str(error) == 'gateway_publication_changed':
                            continue
                        raise
                    except CapacityExceeded:
                        raise
                    except Exception as error:
                        code = public_failure(error, 'gateway_connection_failed')
                        if attempt == 0 and code == 'gateway_publication_changed':
                            continue
                        raise GatewayError(code) from None
        except GatewayError:
            raise
        except Exception as error:
            raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None

    async def prepare(self):
        try:
            async with asyncio.timeout(min(60, limits.mcp_initialize_seconds + limits.mcp_catalog_seconds)):
                async with self.connect() as session:
                    catalog = await self._prepare_connected(session)
            return deepcopy(catalog)
        except GatewayError:
            raise
        except CapacityExceeded:
            raise
        except Exception as error:
            raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None

    def contract_context_entry(self, name, arguments, result, catalog):
        """Recognize only the registered gateway's exact contract-lookup protocol."""
        if (self._accepted.get(catalog.get('revision')) != catalog
                or catalog['tools'].get(name, {}).get('name') != _GATEWAY_ENTRY_POINTS[1]
                or set(arguments) - {'tool_name', 'section', 'expected_revision'}):
            return None
        targets = [(registered, schema) for registered, schema in catalog['tools'].items()
                   if arguments.get('tool_name') in (registered, schema.get('name'))]
        if len(targets) != 1:
            return None
        target, schema = targets[0]
        section = arguments.get('section', 'complete')
        body = result.get('structuredContent', {})
        data = body.get('data') if isinstance(body, dict) else None
        if (not isinstance(section, str) or section not in {'complete', 'usage', 'input_schema', 'output_schema'}
                or not isinstance(body, dict) or result.get('isError') is True
                or body.get('status') not in {'ok', 'success'}
                or not isinstance(data, dict) or data.get('name') != schema['name']
                or data.get('section', 'complete') != section
                or not identity_text(data.get('contract_revision'))
                or arguments.get('expected_revision') not in (None, data['contract_revision'])):
            return None
        return {'catalog_revision': catalog['revision'], 'lookup_tool': name, 'tool': target,
                'section': section, 'contract_revision': data['contract_revision'], 'data': deepcopy(data)}

    async def _progressive_call(self, connection, catalog, schema, arguments, metadata):
        from mcp import types
        declaration = catalog['progressive']
        item = schema['progressive']
        request_metadata = {**metadata, _PROGRESSIVE: {
            'version': '1', 'access_view_id': declaration['access_view_id'],
            'expected_publication_revision': declaration['publication_revision'],
            'expected_tool_contract_revision': item['tool_contract_revision'],
        }}
        active: Any = getattr(connection, 'session', connection)
        return await active.send_request(types.ClientRequest(types.CallToolRequest(
            params=types.CallToolRequestParams(name=schema['name'], arguments=arguments,
                _meta=types.RequestParams.Meta.model_validate(request_metadata)))), types.CallToolResult)

    async def _validate_slice_window(self, connection, catalog, arguments):
        if 'page_ref' in arguments:
            if (set(arguments) != {'slice_view_id', 'page_ref'} or
                    not all(isinstance(value, str) and value for value in arguments.values())):
                raise GatewayError('gateway_arguments_invalid')
            # The gateway checks the opaque cursor's view and source revision.
            return
        describe = self.policy['namespace'] + 'describe_slice_view'
        if describe not in catalog['tools']:
            return
        view_arguments = {'slice_view_id': arguments['slice_view_id']}
        schema = (await self.exact_contracts([describe], catalog, connection=connection))[describe]
        response = await self._progressive_call(connection, catalog, schema, view_arguments, {})
        value = response.model_dump(mode='json', by_alias=True, exclude_none=True)
        require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_view_description')
        body = value.get('structuredContent')
        if value.get('isError') or not isinstance(body, dict) or body.get('status') != 'ok':
            raise GatewayError('gateway_arguments_invalid')
        selected = slice_window_schema(body.get('data'), arguments)
        if selected is None:
            return
        try:
            validate(selected, arguments)
        except Exception as error:
            from jsonschema.exceptions import ValidationError
            if not isinstance(error, ValidationError):
                raise GatewayError('gateway_output_invalid') from None
            raise GatewayError('gateway_arguments_invalid',
                               validation_errors=argument_validation_details(error)) from None

    async def call(self, name, arguments, catalog, *, diagnostics=None, investigation=None):
        from .gateway_diagnostics import checked_diagnostics
        context = checked_diagnostics(diagnostics)
        metadata = {'gateway/diagnostics': context} if context is not None else {}
        if investigation is not None:
            if not context or not context.get('client_call_id'):
                raise GatewayError('investigation_request_invalid')
            metadata['gateway/investigation'] = investigation
        from .instance_access import SOURCE_GATE, is_protected
        awaiting_business_response = False
        source_id = None
        try:
            revision = catalog.get('revision')
            with self._exact_lock:
                accepted = self._accepted.get(revision) == catalog
                protected = self._protected.get(revision, frozenset())
            if not accepted or name not in catalog['tools'] or not isinstance(arguments, dict):
                raise GatewayError('gateway_tool_not_admitted')
            require_capacity('mcp_frame_bytes', len(encode(arguments)), 'gateway_arguments')
            source_id = (catalog['instance']['instance_id']
                         if is_protected(catalog, name, protected) else None)
            SOURCE_GATE.check(source_id)
            schema = catalog['tools'][name]
            # The adapter owns transport names. Contract lookup parameters use
            # source names from this connection, never a guessed prefix strip.
            if schema['name'] == 'describe_gateway_contract':
                target = arguments.get('tool_name')
                published = catalog['tools'].get(target) if isinstance(target, str) else None
                if published is not None:
                    if (target != published['name'] and any(
                            item['name'] == target for item in catalog['tools'].values())):
                        raise GatewayError('gateway_arguments_invalid')
                    arguments = {**arguments, 'tool_name': published['name']}
            if 'progressive' in catalog:
                async with asyncio.timeout(limits.mcp_tool_seconds):
                    async with self.connect() as connection:
                        if investigation is not None and (getattr(connection, 'investigation', None) or {}).get('version') != 'gateway-investigation/1':
                            raise GatewayError('investigation_contract_unavailable')
                        schemas = await self.exact_contracts([name], catalog, connection=connection)
                        schema = schemas[name]
                        try:
                            validate(schema['inputSchema'], arguments)
                        except Exception as error:
                            from jsonschema.exceptions import ValidationError
                            raise GatewayError('gateway_arguments_invalid', validation_errors=(
                                argument_validation_details(error) if isinstance(error, ValidationError) else [])) from None
                        if schema['name'] == 'run_slice_view' and isinstance(arguments.get('slice_view_id'), str):
                            await self._validate_slice_window(connection, catalog, arguments)
                        async def send_progressive():
                            response = await self._progressive_call(connection, catalog, schema, arguments, metadata)
                            return response.model_dump(mode='json', by_alias=True, exclude_none=True)
                        awaiting_business_response = True
                        value = await SOURCE_GATE.run(source_id, send_progressive)
                        awaiting_business_response = False
                        require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_result')
                        if not value.get('isError') and 'outputSchema' in schema:
                            try:
                                validate(schema['outputSchema'], value.get('structuredContent'))
                            except Exception:
                                raise GatewayError('gateway_output_invalid') from None
                        return value
            try:
                validate(schema['inputSchema'], arguments)
            except Exception as error:
                from jsonschema.exceptions import ValidationError
                details = argument_validation_details(error) if isinstance(error, ValidationError) else []
                raise GatewayError('gateway_arguments_invalid', validation_errors=details) from None
            async with asyncio.timeout(limits.mcp_tool_seconds):
                async with self.connect() as session:
                    if investigation is not None and (getattr(session, 'investigation', None) or {}).get('version') != 'gateway-investigation/1':
                        raise GatewayError('investigation_contract_unavailable')
                    expected_instance = catalog.get('instance', {}).get('instance_id')
                    actual_instance = checked_instance_identity(getattr(session, 'instance_identity', None))
                    if expected_instance and (not actual_instance or actual_instance['instance_id'] != expected_instance):
                        raise GatewayError('gateway_publication_changed')
                    current = await self._catalog(session, tool_name=name)
                    # The caller's whole grant was checked above. Publication
                    # drift matters only for the exact tool being invoked.
                    if current['tools'].get(name) != schema:
                        raise GatewayError('gateway_publication_changed')
                    active_session: Any = getattr(session, 'session', session)
                    async def send_classic():
                        response = await active_session.call_tool(schema['name'], arguments=arguments,
                            **({'meta': metadata} if metadata else {}))
                        return response.model_dump(mode='json', by_alias=True, exclude_none=True)
                    awaiting_business_response = True
                    value = await SOURCE_GATE.run(source_id, send_classic)
                    awaiting_business_response = False
            require_capacity('mcp_frame_bytes', len(encode(value)), 'gateway_result')
            if not value.get('isError') and 'outputSchema' in schema:
                try:
                    validate(schema['outputSchema'], value.get('structuredContent'))
                except Exception:
                    raise GatewayError('gateway_output_invalid') from None
            return value
        except GatewayError:
            raise
        except CapacityExceeded:
            raise
        except Exception as error:
            # anyio may wrap a local admission error while closing the MCP
            # stream. Preserve the trusted no-dispatch outcome and cooldown.
            wrapped = unwrap_gateway_error(error)
            if wrapped is not None and wrapped.source_limit and str(wrapped) in _PUBLIC_GATEWAY_ERRORS:
                raise wrapped from None
            code = public_failure(error, 'gateway_call_failed_no_retry')
            uncertain = (source_id is not None and awaiting_business_response and code in {
                'gateway_timeout', 'gateway_transport_failed', 'gateway_call_failed_no_retry'})
            raise GatewayError(code, result_unknown=awaiting_business_response,
                               source_limit={'reason': 'result_unknown', 'retry_after_seconds': 30}
                               if uncertain else None) from None
