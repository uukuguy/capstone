"""Read-only export of host-verified gateway tool call traces for a Thread."""
from __future__ import annotations

from hashlib import sha256
import json
from typing import Any

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
from .thread_service import ThreadNotFound, ThreadResyncRequired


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


def recent_gateway_reads(events, attempt_id, binding):
    """Index observed calls, never infer that the answer used or verified their values.

    Both stores supply newest-first public gateway events under the attempt
    lease. The full traces stay in the event ledger, including their arguments.
    """
    if not binding or not all(binding.get(k) for k in ('connection_id', 'instance_id')):
        return None
    reads = []
    seen = set()
    for event in events:
        p = event['payload']
        if (event['attempt_id'] != attempt_id or event['event_type'] != 'runtime_event'
                or event['visibility'] != 'public' or p.get('gateway_event_provenance') != HOST_VERIFIED_GATEWAY_EVENT
                or p.get('native_type') not in ('tool_execution_end', 'enterprise_graph_child_tool')
                or not isinstance(p.get('task_id'), str) or not 0 < len(p['task_id']) <= 256):
            continue
        traces = [p['gateway_call_trace']] if 'gateway_call_trace' in p else []
        if isinstance(p.get('gateway_call_traces'), list):
            traces.extend(p['gateway_call_traces'][:64])
        for index in reversed(range(len(traces))):
            try:
                trace = checked_gateway_call_trace(traces[index])
            except (ValueError, TypeError, RecursionError):
                continue
            # The relay's status describes the RPC. An HTTP 200 with no
            # source data must never be indexed as a successful observation.
            schema = trace.get('response_schema_summary')
            source_status = schema.get('status') if isinstance(schema, dict) else None
            if (trace['status'] != 'ok' or source_status not in ('ok', 'partial') or not trace['read_only_verified']
                    or any(trace.get(k) != binding[k] for k in ('connection_id', 'instance_id'))):
                continue
            if 'gateway_call_trace' in p and index == 0 and (
                    p.get('tool_call_id') != trace['tool_call_id']
                    or p.get('tool_name') != trace['registered_tool_name'] or p.get('is_error')):
                continue
            key = (p['task_id'], trace['tool_call_id'])
            if key in seen:
                continue
            seen.add(key)
            reads.append({'event_seq': event['event_seq'], 'trace_index': index, 'task_id': p['task_id'],
                          'source_status': source_status,
                          **{k: trace[k] for k in ('tool_call_id', 'registered_tool_name', 'catalog_revision',
                             'tool_contract_revision', 'output_sha256', 'observed_at', 'reused')}})
            if len(reads) == 8:
                break
        if len(reads) == 8:
            break
    if reads:
        return {'scope': 'recent_attempt_reads', 'attempt_id': attempt_id, 'connection_id': binding['connection_id'],
                'instance_id': binding['instance_id'], 'reads': reads[::-1]}
    return None


def extract_thread_gateway_calls(
    service,
    thread_id: str,
    *,
    readonly_only: bool = True,
    status: str = 'ok',
    attempt_id: str | None = None,
    limit: int = 100,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Collect host-verified gateway call traces recorded across a Thread's events."""
    if type(readonly_only) is not bool or status not in {'ok', 'error', 'all'}:
        raise ValueError('invalid gateway call filter')
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid gateway call limit')
    if attempt_id is not None:
        _trace_text(attempt_id, maximum=128)

    snap = service.snapshot(thread_id)
    # A cursor is a position in an authorized read, never a grant or a proof of
    # coverage. Consumers that publish a method must re-read from the first page.
    binding = [thread_id, attempt_id, readonly_only, status, snap.run.run_id]
    after, offset, through = snap.base_event_seq, 0, snap.last_event_seq
    gaps: set[str] = set()
    started = finished = False

    def token() -> str:
        fields = [after, offset, through, started, finished, sorted(gaps)]
        checksum = sha256(json.dumps([binding, fields]).encode()).hexdigest()
        return json.dumps([*fields, checksum], separators=(',', ':'))

    if cursor is not None:
        if not 1 <= len(cursor) <= 1024:
            raise ValueError('invalid gateway call cursor')
        try:
            after, offset, through, started, finished, reasons, _ = json.loads(cursor)
            if (not all(type(v) is int for v in (after, offset, through))
                    or not 0 <= after < through <= snap.last_event_seq or offset < 0
                    or type(started) is not bool or type(finished) is not bool
                    or not isinstance(reasons, list) or not all(isinstance(v, str) for v in reasons)):
                raise ValueError
            gaps = set(reasons)
            if token() != cursor:
                raise ValueError
        except (ValueError, TypeError, RecursionError):
            raise ValueError('invalid gateway call cursor') from None
        if after < snap.base_event_seq:
            raise ThreadResyncRequired(snap)

    items: list[dict[str, Any]] = []
    seen: set[tuple[str | None, str]] = set()
    last_connection_id: str | None = None
    last_instance_id: str | None = None
    more = False
    for _ in range(8):
        if after >= through:
            break
        page = service.read_events(thread_id, after)
        if not page.events:
            gaps.add('event_gap')
            break
        for event in page.events:
            if event.event_seq > through:
                gaps.add('event_gap')
                break
            if event.event_seq != after + 1:
                gaps.add('event_gap')
            event_attempt_id = event.attempt_id
            matched = attempt_id is None or event_attempt_id == attempt_id
            if matched and attempt_id is not None:
                started |= event.event_type == 'attempt_started'
                finished |= event.event_type == 'attempt_completed'
            payload = event.payload
            if (matched and event.event_type == 'runtime_event' and isinstance(payload, dict)
                    and payload.get('gateway_event_provenance') == HOST_VERIFIED_GATEWAY_EVENT):
                raw_traces = []
                if 'gateway_call_trace' in payload:
                    raw_traces.append(payload['gateway_call_trace'])
                if isinstance(payload.get('gateway_call_traces'), list):
                    raw_traces.extend(payload['gateway_call_traces'])
                if payload.get('gateway_trace_incomplete') or not raw_traces:
                    gaps.add('source_incomplete')
                task_id = payload.get('task_id')
                for index in range(offset, len(raw_traces)):
                    try:
                        trace = checked_gateway_call_trace(raw_traces[index])
                    except ValueError:
                        gaps.add('invalid_trace')
                        continue
                    if readonly_only and not trace['read_only_verified']:
                        continue
                    if status != 'all' and trace['status'] != status:
                        continue
                    key = (event_attempt_id, trace['tool_call_id'])
                    if key in seen:
                        continue
                    if len(items) == limit:
                        offset = index
                        more = True
                        break
                    seen.add(key)
                    if trace.get('arguments_truncated') or trace.get('arguments') is None:
                        gaps.add('arguments_missing')
                    if not trace.get('connection_id') or not trace.get('instance_id'):
                        gaps.add('source_identity_missing')
                    last_connection_id = trace.get('connection_id') or last_connection_id
                    last_instance_id = trace.get('instance_id') or last_instance_id
                    items.append({
                        **trace, 'attempt_id': event_attempt_id,
                        'task_id': task_id if isinstance(task_id, str) and task_id else None,
                        'event_seq': event.event_seq, 'trace_index': index,
                    })
            if more:
                break
            after, offset = event.event_seq, 0
            if after == through:
                break
        if more or 'event_gap' in gaps:
            break
    else:
        more = after < through
    if not more:
        if snap.base_event_seq and not started:
            gaps.add('history_compacted')
        if attempt_id is not None and not finished:
            gaps.add('attempt_not_completed')
        if attempt_id is None:
            gaps.add('attempt_not_selected')
    next_cursor = token() if more else None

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
        'through_event_seq': through,
        'next_cursor': next_cursor,
        'has_more': more,
        'complete': not more and not gaps,
        'limitations': sorted(gaps),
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
        cursor: str | None = None,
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
                cursor=cursor,
            )
        except ThreadResyncRequired:
            raise HTTPException(409, 'gateway history changed; restart from first page') from None
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
