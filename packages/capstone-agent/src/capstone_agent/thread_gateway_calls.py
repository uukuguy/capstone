"""Read-only export of host-verified gateway tool call traces for a Thread."""
from __future__ import annotations

from copy import deepcopy
import json
from typing import Any

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
from .thread_service import ThreadNotFound


SCHEMA = 'capstone-thread-gateway-calls/1'
_TRACE_KEYS = frozenset({
    'tool_call_id',
    'registered_tool_name',
    'tool_name',
    'read_only_verified',
    'status',
    'reused',
    'catalog_revision',
    'tool_contract_revision',
    'arguments_sha256',
    'output_sha256',
    'observed_at',
    'connection_id',
    'instance_id',
    'arguments',
    'arguments_truncated',
    'response_schema_summary',
})
_REQUIRED_STR_KEYS = (
    'tool_call_id',
    'registered_tool_name',
    'tool_name',
    'catalog_revision',
    'tool_contract_revision',
    'arguments_sha256',
    'output_sha256',
    'observed_at',
)


def _trace_text(value: object, *, maximum: int = 256) -> str:
    if (not isinstance(value, str) or not 0 < len(value) <= maximum
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('gateway call trace field invalid')
    return value


def _bounded_json_dict(value: object, *, max_bytes: int, allow_none: bool = True) -> dict | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, dict):
        raise ValueError('gateway call trace json object invalid')
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded) > max_bytes:
        raise ValueError('gateway call trace object too large')
    return json.loads(encoded)


def checked_gateway_call_trace(value: object) -> dict[str, Any]:
    """Validate one host-verified gateway call trace record without passing upstream secrets."""
    if not isinstance(value, dict) or set(value) - _TRACE_KEYS:
        raise ValueError('gateway call trace schema invalid')
    result: dict[str, Any] = {}
    for key in _REQUIRED_STR_KEYS:
        result[key] = _trace_text(value.get(key))
    if type(value.get('read_only_verified')) is not bool:
        raise ValueError('gateway call trace read_only_verified invalid')
    result['read_only_verified'] = value['read_only_verified']
    status = value.get('status')
    if status not in {'ok', 'error'}:
        raise ValueError('gateway call trace status invalid')
    result['status'] = status
    reused = value.get('reused', False)
    if type(reused) is not bool:
        raise ValueError('gateway call trace reused invalid')
    result['reused'] = reused
    for opt_key in ('connection_id', 'instance_id'):
        if opt_key in value:
            opt_val = value[opt_key]
            result[opt_key] = None if opt_val is None else _trace_text(opt_val)
    if 'arguments_truncated' in value:
        if type(value['arguments_truncated']) is not bool:
            raise ValueError('gateway call trace arguments_truncated invalid')
        result['arguments_truncated'] = value['arguments_truncated']
    if 'arguments' in value:
        result['arguments'] = _bounded_json_dict(value['arguments'], max_bytes=16384)
    if 'response_schema_summary' in value:
        result['response_schema_summary'] = _bounded_json_dict(value['response_schema_summary'], max_bytes=4096)
    return result


def extract_thread_gateway_calls(
    service,
    thread_id: str,
    *,
    readonly_only: bool = True,
    status: str = 'ok',
    attempt_id: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Collect host-verified gateway call traces recorded across a Thread's events."""
    if type(readonly_only) is not bool or status not in {'ok', 'error', 'all'}:
        raise ValueError('invalid gateway call filter')
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid gateway call limit')
    if attempt_id is not None:
        _trace_text(attempt_id, maximum=128)

    snap = service.snapshot(thread_id)
    cursor = snap.base_event_seq
    items: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    last_connection_id: str | None = None
    last_instance_id: str | None = None

    for _ in range(64):
        page = service.read_events(thread_id, cursor)
        if not page.events:
            break
        for event in page.events:
            if event.event_type != 'runtime_event':
                continue
            payload = event.payload
            if not isinstance(payload, dict) or payload.get('gateway_event_provenance') != HOST_VERIFIED_GATEWAY_EVENT:
                continue
            raw_traces: list[object] = []
            if 'gateway_call_trace' in payload:
                raw_traces.append(payload['gateway_call_trace'])
            if isinstance(payload.get('gateway_call_traces'), list):
                raw_traces.extend(payload['gateway_call_traces'])
            if not raw_traces:
                continue
            event_attempt_id = getattr(event, 'attempt_id', None)
            if attempt_id is not None and event_attempt_id != attempt_id:
                continue
            task_id = payload.get('task_id')
            clean_task_id = task_id if isinstance(task_id, str) and task_id else None
            for raw_trace in raw_traces:
                try:
                    trace = checked_gateway_call_trace(raw_trace)
                except ValueError:
                    continue
                if trace.get('connection_id'):
                    last_connection_id = trace['connection_id']
                if trace.get('instance_id'):
                    last_instance_id = trace['instance_id']
                if readonly_only and trace['read_only_verified'] is not True:
                    continue
                if status != 'all' and trace['status'] != status:
                    continue
                dedupe_key = (event_attempt_id, trace['tool_call_id'])
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                items.append({
                    **deepcopy(trace),
                    'attempt_id': event_attempt_id,
                    'task_id': clean_task_id,
                })
                if len(items) >= limit:
                    break
            if len(items) >= limit:
                break
        if len(items) >= limit or not page.has_more or page.next_event_seq <= cursor:
            break
        cursor = page.next_event_seq

    connection_id = last_connection_id
    instance_id = last_instance_id
    read_binding = getattr(service, 'read_thread_gateway', None)
    if callable(read_binding):
        try:
            saved = read_binding(thread_id)
        except Exception:
            saved = None
        if isinstance(saved, dict):
            connection_id = saved.get('connection_id') or connection_id
            instance_id = saved.get('instance_id') or instance_id

    return {
        'schema': SCHEMA,
        'thread_id': thread_id,
        'connection_id': connection_id,
        'instance_id': instance_id,
        'items': items,
    }


def register_gateway_call_routes(app, *, service, authorize) -> None:
    @app.get('/api/v1/threads/{thread_id}/gateway-calls')
    async def list_thread_gateway_calls(
        thread_id: str,
        request: Request,
        readonly_only: bool = True,
        status: str = 'ok',
        attempt_id: str | None = None,
        limit: int = 100,
    ):
        authorize(request)
        try:
            return await run_in_threadpool(
                extract_thread_gateway_calls,
                service,
                thread_id,
                readonly_only=readonly_only,
                status=status,
                attempt_id=attempt_id,
                limit=limit,
            )
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
