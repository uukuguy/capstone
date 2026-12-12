"""Load operator-owned gateway seeds; additions live in protected host storage."""
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import time

from .application_capacity import CapacityExceeded, limits
from .bounded_http_loop import run_http
from .data_gateway_mcp import GatewayError, encode, public_failure, readonly_coverage
from .gateway_connections import GatewayConnectionRegistry


DEFAULT_READONLY_TIMEOUT_MS = 15000
MIN_READONLY_TIMEOUT_MS = 1000
MAX_READONLY_TIMEOUT_MS = 60000
MAX_READONLY_RESPONSE_BYTES = 4 * 1024 * 1024
_READONLY_ALLOWED_KEYS = frozenset({
    'connection_id', 'tool_name', 'arguments', 'timeout_ms', 'allow_artifact_spillover',
})
_INSPECT_ALLOWED_KEYS = frozenset({
    'connection_id', 'tool_names', 'readonly_only', 'refresh', 'include_schemas', 'expected_tools',
})
_EXPECTED_TOOL_KEYS = frozenset({
    'tool_name', 'expected_contract_revision', 'require_readonly',
    'required_input_fields', 'required_output_fields',
})


def _valid_tool_token(value: object, *, maximum: int = 256) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= maximum
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
    )


def _is_readonly_annotations(annotations: object) -> bool:
    return (
        isinstance(annotations, dict)
        and annotations.get('readOnlyHint') is True
        and annotations.get('destructiveHint') is not True
    )


def _resolve_gateway_tool(tools: dict, tool_name: str):
    if tool_name in tools and isinstance(tools[tool_name], dict):
        return tool_name, tools[tool_name]
    matches = [
        (key, item)
        for key, item in tools.items()
        if isinstance(item, dict) and item.get('name') == tool_name
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def _resolve_available_catalog(registry, connection_id: str, *, refresh: bool = False):
    try:
        resolved_id, access = registry.access_for(connection_id, refresh=refresh)
    except GatewayError:
        raise
    except Exception as error:
        raise GatewayError(public_failure(error, 'gateway_connection_failed')) from None

    publication = access.publication()
    if not isinstance(publication, dict) or not publication.get('available'):
        reason = publication.get('reason') if isinstance(publication, dict) else None
        if isinstance(reason, str) and re.fullmatch(r'[a-z0-9_]{1,64}', reason):
            raise GatewayError(reason)
        raise GatewayError('gateway_connection_failed')
    catalog = publication.get('catalog')
    tools = catalog.get('tools') if isinstance(catalog, dict) else None
    if not isinstance(catalog, dict) or not isinstance(tools, dict):
        raise GatewayError('gateway_catalog_unavailable')
    return resolved_id, access, catalog, tools


def _contract_revision_for(reg_name: str, schema: dict, catalog: dict) -> str | None:
    progressive = schema.get('progressive')
    if isinstance(progressive, dict) and isinstance(progressive.get('tool_contract_revision'), str):
        return progressive['tool_contract_revision']
    tool_hashes = catalog.get('tool_hashes')
    if isinstance(tool_hashes, dict) and isinstance(tool_hashes.get(reg_name), str):
        return tool_hashes[reg_name]
    return None


def _extract_readonly_result(raw_value):
    """Extract normalized JSON result payload from an upstream MCP call response."""
    if isinstance(raw_value, dict) and raw_value.get('isError') is True:
        raise GatewayError('gateway_tool_error')
    if isinstance(raw_value, dict):
        if 'structuredContent' in raw_value and raw_value['structuredContent'] is not None:
            return raw_value['structuredContent']
        if 'content' in raw_value and isinstance(raw_value['content'], list):
            texts = [
                item['text']
                for item in raw_value['content']
                if isinstance(item, dict) and item.get('type') == 'text' and isinstance(item.get('text'), str)
            ]
            if len(texts) == 1:
                try:
                    parsed = json.loads(texts[0])
                except (ValueError, UnicodeDecodeError):
                    return {'payload': texts[0]}
                if isinstance(parsed, dict):
                    return parsed
                return {'payload': texts[0]}
            if texts:
                return {'payload': '\n'.join(texts)}
            return {'content': raw_value['content']}
        return raw_value
    return {'payload': raw_value}


def summarize_readonly_payload(result_payload: object) -> dict:
    """Return a bounded structural summary of a readonly payload without row cell values."""
    if not isinstance(result_payload, dict):
        return {'type': type(result_payload).__name__}
    summary: dict = {'top_keys': sorted(str(k)[:64] for k in result_payload.keys())[:24]}
    status = result_payload.get('status')
    if isinstance(status, str) and len(status) <= 32:
        summary['status'] = status
    data = result_payload.get('data') if isinstance(result_payload.get('data'), dict) else result_payload
    if isinstance(data, dict):
        columns = data.get('columns')
        rows = data.get('rows')
        if not isinstance(rows, list):
            for key in ('records', 'items'):
                if isinstance(data.get(key), list):
                    rows = data[key]
                    break
        if isinstance(columns, list):
            summary['columns'] = [str(col)[:64] for col in columns[:64]]
        if isinstance(rows, list):
            summary['row_count'] = len(rows)
            if 'columns' not in summary and rows and isinstance(rows[0], dict):
                summary['columns'] = [str(k)[:64] for k in list(rows[0].keys())[:64]]
    return summary


def invoke_readonly_gateway_tool(
    registry,
    document,
    *,
    max_response_bytes: int | None = None,
    artifact_store=None,
    required_columns=(),
    expected_contract_revision=None,
    expected_instance_id=None,
) -> dict:
    """Execute one fail-closed read-only gateway tool call without exposing credentials."""
    if (not isinstance(document, dict) or not {'connection_id', 'tool_name'} <= set(document)
            or set(document) - _READONLY_ALLOWED_KEYS):
        raise GatewayError('gateway_connection_input_invalid')
    connection_id = document.get('connection_id')
    if not isinstance(connection_id, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', connection_id):
        raise GatewayError('gateway_connection_input_invalid')
    tool_name = document.get('tool_name')
    if not _valid_tool_token(tool_name):
        raise GatewayError('gateway_connection_input_invalid')
    arguments = document.get('arguments', {})
    if not isinstance(arguments, dict):
        raise GatewayError('gateway_connection_input_invalid')
    try:
        encode(arguments)
    except (TypeError, ValueError):
        raise GatewayError('gateway_connection_input_invalid') from None
    raw_timeout_ms = document.get('timeout_ms', DEFAULT_READONLY_TIMEOUT_MS)
    if type(raw_timeout_ms) is not int or raw_timeout_ms <= 0:
        raise GatewayError('gateway_connection_input_invalid')
    allow_spillover = document.get('allow_artifact_spillover', False)
    if type(allow_spillover) is not bool:
        raise GatewayError('gateway_connection_input_invalid')
    timeout_ms = max(MIN_READONLY_TIMEOUT_MS, min(MAX_READONLY_TIMEOUT_MS, raw_timeout_ms))

    resolved_id, access, catalog, tools = _resolve_available_catalog(registry, connection_id)
    instance = (access.publication().get('identity') or {}).get('instance_id')
    if expected_instance_id is not None and instance != expected_instance_id:
        raise GatewayError('gateway_instance_changed')

    resolved_tool = _resolve_gateway_tool(tools, str(tool_name))
    if resolved_tool is None:
        raise GatewayError('gateway_tool_not_found')
    registered_name, schema = resolved_tool

    revision = _contract_revision_for(registered_name, schema, catalog)
    if expected_contract_revision is not None and revision != expected_contract_revision:
        raise GatewayError('gateway_contract_changed')

    if not _is_readonly_annotations(schema.get('annotations')):
        raise GatewayError('gateway_tool_not_readonly')

    inline_bound = (
        min(MAX_READONLY_RESPONSE_BYTES, limits.artifact_file_bytes)
        if max_response_bytes is None
        else max_response_bytes
    )
    spill_bound = limits.artifact_file_bytes
    started = time.monotonic()
    try:
        raw_value = run_http(
            asyncio.wait_for(
                access.client.call(registered_name, arguments, catalog),
                timeout=timeout_ms / 1000.0,
            )
        )
    except TimeoutError:
        raise GatewayError('gateway_timeout') from None
    except CapacityExceeded:
        raise GatewayError('gateway_response_too_large') from None
    except GatewayError:
        raise
    except Exception as error:
        raise GatewayError(public_failure(error, 'gateway_call_failed_no_retry')) from None

    result_payload = _extract_readonly_result(raw_value)
    exact = schema
    if 'progressive' in catalog:
        exact = access.client.cached_exact_contracts([registered_name], catalog).get(registered_name, schema)
    coverage = readonly_coverage(exact.get('outputSchema'), result_payload, arguments)
    if expected_contract_revision is not None or expected_instance_id is not None:
        _, new_access, new_catalog, new_tools = _resolve_available_catalog(registry, connection_id, refresh=True)
        current = _resolve_gateway_tool(new_tools, str(tool_name))
        if (new_access.publication().get('identity') or {}).get('instance_id') != instance:
            raise GatewayError('gateway_instance_changed')
        if (current is None or registered_name != current[0]
                or not _is_readonly_annotations(current[1].get('annotations'))
                or _contract_revision_for(current[0], current[1], new_catalog) != revision):
            raise GatewayError('gateway_contract_changed')
    try:
        encoded = encode(result_payload)
    except (TypeError, ValueError):
        raise GatewayError('gateway_output_invalid') from None

    summary = summarize_readonly_payload(result_payload)
    # The bounded summary is for display only. Contract checks use original data.
    data = result_payload.get('data') if isinstance(result_payload, dict) and isinstance(result_payload.get('data'), dict) else result_payload
    columns = data.get('columns') if isinstance(data, dict) else None
    rows = data.get('rows') if isinstance(data, dict) else None
    if not isinstance(rows, list) and isinstance(data, dict):
        rows = next((data[k] for k in ('records', 'items') if isinstance(data.get(k), list)), None)
    actual_columns = None
    if isinstance(columns, list) and all(isinstance(c, str) for c in columns):
        actual_columns = set(columns)
        if len(actual_columns) != len(columns):
            actual_columns = None
        elif isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    actual_columns.intersection_update(row)
                elif not isinstance(row, list) or len(row) != len(columns):
                    actual_columns = None
                    break
    elif columns is None and isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows):
        actual_columns = set(required_columns)
        for row in rows:
            actual_columns.intersection_update(row)
    missing = [col for col in required_columns if actual_columns is not None and col not in actual_columns]
    validation = {
        'coverage': coverage,
        'missing_columns': missing,
        'columns_known': actual_columns is not None,
        'row_count_known': isinstance(rows, list),
        'row_count': len(rows) if isinstance(rows, list) else None,
    }
    artifact_ref = None
    spilled = False
    if len(encoded) > inline_bound:
        if allow_spillover and artifact_store is not None and len(encoded) <= spill_bound:
            artifact_ref = artifact_store.put(encoded, media_type='application/json; charset=utf-8')
            spilled = True
        else:
            raise GatewayError('gateway_response_too_large')

    invoked_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return {
        'ok': True,
        'connection_id': resolved_id,
        'tool_name': tool_name,
        'read_only_verified': True,
        'duration_ms': max(0, int(round((time.monotonic() - started) * 1000))),
        'truncated': False,
        'spilled': spilled,
        'result': None if spilled else result_payload,
        **({'artifact_ref': artifact_ref} if artifact_ref is not None else {}),
        'schema_summary': summary,
        'contract_validation': validation,
        'result_sha256': sha256(encoded).hexdigest(),
        'provenance': {
            'connection_id': resolved_id,
            'tool_name': tool_name,
            'invoked_at_utc': invoked_at,
            'byte_length': len(encoded),
            'contract_revision': _contract_revision_for(registered_name, schema, catalog),
            'instance_id': instance,
        },
    }


def _checked_field_list(value: object, *, limit: int = 64) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit or any(not _valid_tool_token(item, maximum=128) for item in value):
        raise GatewayError('gateway_connection_input_invalid')
    return list(value)


def _describe_gateway_tool(reg_name: str, schema: dict, catalog: dict, *, include_schemas: bool) -> dict:
    raw_ann = schema.get('annotations')
    annotations = dict(raw_ann) if isinstance(raw_ann, dict) else {}
    descriptor = {
        'registered_name': reg_name,
        'upstream_name': schema.get('name', reg_name),
        'description': schema.get('description', '') if isinstance(schema.get('description'), str) else '',
        'annotations': annotations,
        'read_only_verified': _is_readonly_annotations(annotations),
        'tool_contract_revision': _contract_revision_for(reg_name, schema, catalog),
    }
    if include_schemas:
        if 'inputSchema' in schema and isinstance(schema['inputSchema'], dict):
            descriptor['input_schema'] = schema['inputSchema']
        if 'outputSchema' in schema and isinstance(schema['outputSchema'], dict):
            descriptor['output_schema'] = schema['outputSchema']
    return descriptor


def inspect_gateway_tools(registry, document) -> dict:
    """Inspect published gateway tool contracts and check expected-tool drift without executing tools."""
    if (not isinstance(document, dict) or 'connection_id' not in document
            or set(document) - _INSPECT_ALLOWED_KEYS):
        raise GatewayError('gateway_connection_input_invalid')
    connection_id = document.get('connection_id')
    if not isinstance(connection_id, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', connection_id):
        raise GatewayError('gateway_connection_input_invalid')
    readonly_only = document.get('readonly_only', False)
    refresh = document.get('refresh', False)
    include_schemas = document.get('include_schemas', True)
    if (type(readonly_only) is not bool or type(refresh) is not bool
            or type(include_schemas) is not bool):
        raise GatewayError('gateway_connection_input_invalid')

    raw_names = document.get('tool_names')
    if raw_names is not None:
        if (not isinstance(raw_names, list) or len(raw_names) > 128
                or any(not _valid_tool_token(item) for item in raw_names)):
            raise GatewayError('gateway_connection_input_invalid')
        tool_names: list[str] | None = list(raw_names)
    else:
        tool_names = None

    raw_expected = document.get('expected_tools')
    expected_tools: list[dict] = []
    if raw_expected is not None:
        if not isinstance(raw_expected, list) or len(raw_expected) > 128:
            raise GatewayError('gateway_connection_input_invalid')
        for item in raw_expected:
            if (not isinstance(item, dict) or 'tool_name' not in item
                    or set(item) - _EXPECTED_TOOL_KEYS or not _valid_tool_token(item.get('tool_name'))):
                raise GatewayError('gateway_connection_input_invalid')
            expected_rev = item.get('expected_contract_revision')
            if expected_rev is not None and not _valid_tool_token(expected_rev):
                raise GatewayError('gateway_connection_input_invalid')
            require_ro = item.get('require_readonly', True)
            if type(require_ro) is not bool:
                raise GatewayError('gateway_connection_input_invalid')
            expected_tools.append({
                'tool_name': item['tool_name'],
                'expected_contract_revision': expected_rev,
                'require_readonly': require_ro,
                'required_input_fields': _checked_field_list(item.get('required_input_fields')),
                'required_output_fields': _checked_field_list(item.get('required_output_fields')),
            })

    resolved_id, access, catalog, tools = _resolve_available_catalog(registry, connection_id, refresh=refresh)
    instance = (access.publication().get('identity') or {}).get('instance_id')
    # Listing the catalog must not expand all progressive contracts. Resolve
    # only explicitly named tools and contracts needed for field checks.
    if 'progressive' in catalog:
        requested = list(tool_names or []) if include_schemas else []
        requested.extend(e['tool_name'] for e in expected_tools
                         if e['required_input_fields'] or e['required_output_fields'])
        names = list(dict.fromkeys(pair[0] for name in requested
                                   if (pair := _resolve_gateway_tool(tools, name)) is not None))
        if names:
            tools = dict(tools)
            for start in range(0, len(names), limits.tool_active_count):
                batch = names[start:start + limits.tool_active_count]
                tools.update(run_http(access.client.exact_contracts(batch, catalog)))

    inspected: list[dict] = []
    missing_tools: list[str] = []
    if tool_names is None:
        selected = [(reg_name, schema) for reg_name, schema in tools.items() if isinstance(schema, dict)]
    else:
        selected = []
        seen_regs: set[str] = set()
        for requested in tool_names:
            found = _resolve_gateway_tool(tools, requested)
            if found is None:
                missing_tools.append(requested)
            elif found[0] not in seen_regs:
                seen_regs.add(found[0])
                selected.append(found)

    for reg_name, schema in selected:
        descriptor = _describe_gateway_tool(reg_name, schema, catalog, include_schemas=include_schemas)
        if readonly_only and not descriptor['read_only_verified']:
            continue
        inspected.append(descriptor)

    drift_checks: list[dict] = []
    for expectation in expected_tools:
        target = expectation['tool_name']
        found = _resolve_gateway_tool(tools, target)
        reasons: list[str] = []
        actual_revision: str | None = None
        read_only_verified = False
        registered_name: str | None = None
        if found is None:
            reasons.append('tool_not_found')
        else:
            registered_name, schema = found
            annotations = schema.get('annotations')
            read_only_verified = _is_readonly_annotations(annotations)
            actual_revision = _contract_revision_for(registered_name, schema, catalog)
            if expectation['require_readonly'] and not read_only_verified:
                reasons.append('tool_not_readonly')
            if (expectation['expected_contract_revision'] is not None
                    and actual_revision != expectation['expected_contract_revision']):
                reasons.append('contract_revision_changed')
            input_schema = schema.get('inputSchema')
            input_props = input_schema.get('properties') if isinstance(input_schema, dict) else None
            if expectation['required_input_fields'] and (
                not isinstance(input_props, dict)
                or any(field not in input_props for field in expectation['required_input_fields'])
            ):
                reasons.append('missing_input_fields')
            output_schema = schema.get('outputSchema')
            output_props = output_schema.get('properties') if isinstance(output_schema, dict) else None
            if expectation['required_output_fields'] and (
                not isinstance(output_props, dict)
                or any(field not in output_props for field in expectation['required_output_fields'])
            ):
                reasons.append('missing_output_fields')
        drift_checks.append({
            'tool_name': target,
            'registered_name': registered_name,
            'status': 'ok' if not reasons else 'drifted',
            'reasons': reasons,
            'read_only_verified': read_only_verified,
            'actual_contract_revision': actual_revision,
        })

    return {
        'ok': True,
        'connection_id': resolved_id,
        'instance_id': instance,
        'catalog_revision': catalog.get('revision'),
        'inspected_at_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'tools': inspected,
        'missing_tools': missing_tools,
        'drift_checks': drift_checks,
        'has_drift': any(item['status'] == 'drifted' for item in drift_checks),
    }


def load_gateway_connections(connection_file, policy_path, registry_root, *,
                             private_root=Path('/run/capstone-private'), owner_uid=0,
                             transport_host=None):
    registry = None
    try:
        seeds, selected = [], None
        if connection_file:
            private = Path(private_root)
            parent = private.lstat()
            path = Path(connection_file)
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != owner_uid
                    or stat.S_IMODE(parent.st_mode) != 0o700
                    or path != private / 'data-gateway/connection.json'):
                raise ValueError()

            def read(source):
                if source.is_symlink() or source.stat().st_mode & 0o077 or source.stat().st_size > 1024 * 1024:
                    raise ValueError()
                return json.loads(source.read_text())

            connection = read(path)
            seed_file = path.with_name('instances.json')
            if seed_file.exists():
                document = read(seed_file)
                if (not isinstance(document, dict) or document.get('schema') != 'capstone-gateway-seeds/1'
                        or set(document) - {'schema', 'entries', 'selected_id'}
                        or not isinstance(document.get('entries'), list)):
                    raise ValueError()
                seeds = document['entries']
                selected = document.get('selected_id')
            else:
                seeds = [{'id': 'configured', 'label': connection.get('name') or '已配置网关', 'connection': connection}]
                selected = 'configured'
            if selected is not None and selected not in {entry.get('id') for entry in seeds}:
                raise ValueError()
        registry = GatewayConnectionRegistry(Path(registry_root), json.loads(Path(policy_path).read_text()),
            seeds=seeds, transport_host=transport_host)
        failure = 'not_configured'
        try:
            if registry.snapshot().get('selected_id') is not None:
                registry.prepare_selected()
            elif selected is not None:
                registry.select(selected)
        except GatewayError as error:
            failure = str(error)
        registry.start()
        access = registry.current_access
        publication = access.publication() if access is not None else {'available': False, 'reason': failure}
        return registry, access, publication
    except (OSError, ValueError, TypeError, KeyError):
        if registry is not None:
            registry.close()
        return None, None, {'available': False, 'reason': 'gateway_registry_unavailable'}
