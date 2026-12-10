"""Structured action proposals emitted by Copilot domain tools for host canvas confirmation."""

from copy import deepcopy
from dataclasses import replace
import json
import re
import secrets
from typing import Any


SCHEMA = 'capstone-action-proposal/1'
LIST_SCHEMA = 'capstone-thread-proposals/1'
RESOLVE_EVENT = 'action_proposal_resolved'
_PROPOSAL_ID_RE = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
_ACTION_TYPE_RE = re.compile(r'^[a-z][a-z0-9_.:-]{1,63}$')
_PROPOSAL_KEYS = frozenset({
    'schema',
    'proposal_id',
    'action_type',
    'title',
    'summary',
    'payload',
    'provenance_refs',
    'requires_confirmation',
})


def _clean_text(value: object, *, limit: int) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > limit
            or any((ord(ch) < 32 and ch not in {'\n', '\t'}) or ord(ch) == 127 for ch in value)):
        raise ValueError('action proposal text field is invalid')
    return value.strip()


def _json_depth(value: object, *, current: int = 1) -> int:
    if isinstance(value, dict):
        return max((_json_depth(v, current=current + 1) for v in value.values()), default=current)
    if isinstance(value, list):
        return max((_json_depth(v, current=current + 1) for v in value), default=current)
    return current


def checked_action_proposal(value: object) -> dict[str, Any]:
    """Validate and canonicalize one structured action proposal."""
    if (not isinstance(value, dict) or not {'action_type', 'title', 'payload'} <= set(value)
            or set(value) - _PROPOSAL_KEYS):
        raise ValueError('action proposal fields are invalid')
    schema = value.get('schema', SCHEMA)
    if schema != SCHEMA:
        raise ValueError('action proposal schema is invalid')
    proposal_id = value.get('proposal_id')
    if proposal_id is None:
        proposal_id = 'prop_' + secrets.token_hex(8)
    elif not isinstance(proposal_id, str) or not _PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise ValueError('action proposal proposal_id is invalid')
    action_type = value.get('action_type')
    if not isinstance(action_type, str) or not _ACTION_TYPE_RE.fullmatch(action_type):
        raise ValueError('action proposal action_type is invalid')
    title = _clean_text(value.get('title'), limit=160)
    summary = _clean_text(value['summary'], limit=600) if value.get('summary') is not None else None
    raw_payload = value.get('payload')
    if not isinstance(raw_payload, dict):
        raise ValueError('action proposal payload must be an object')
    encoded_payload = json.dumps(raw_payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(encoded_payload) > 16384:
        raise ValueError('action proposal payload exceeds 16384 bytes')
    canonical_payload = json.loads(encoded_payload)
    if _json_depth(canonical_payload) > 6:
        raise ValueError('action proposal payload nesting exceeds max depth')
    raw_refs = value.get('provenance_refs', [])
    if not isinstance(raw_refs, list) or len(raw_refs) > 32:
        raise ValueError('action proposal provenance_refs is invalid')
    provenance_refs = [_clean_text(item, limit=256) for item in raw_refs]
    requires_confirmation = value.get('requires_confirmation', True)
    if type(requires_confirmation) is not bool:
        raise ValueError('action proposal requires_confirmation must be bool')

    return {
        'schema': SCHEMA,
        'proposal_id': proposal_id,
        'action_type': action_type,
        'title': title,
        **({'summary': summary} if summary is not None else {}),
        'payload': canonical_payload,
        'provenance_refs': provenance_refs,
        'requires_confirmation': requires_confirmation,
    }


def _collect_proposals(service, thread_id: str) -> list[dict[str, Any]]:
    snap = service.snapshot(thread_id)
    cursor = snap.base_event_seq
    proposals: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for _ in range(64):
        page = service.read_events(thread_id, cursor)
        if not page.events:
            break
        for event in page.events:
            payload = event.payload if isinstance(event.payload, dict) else {}
            if event.event_type == 'runtime_event' and 'action_proposal' in payload:
                try:
                    prop = checked_action_proposal(payload['action_proposal'])
                except ValueError:
                    continue
                pid = prop['proposal_id']
                if pid not in proposals:
                    order.append(pid)
                    proposals[pid] = {
                        **prop,
                        'status': 'pending',
                        'attempt_id': getattr(event, 'attempt_id', None),
                        'task_id': payload.get('task_id') if isinstance(payload.get('task_id'), str) else None,
                        'created_at': getattr(event, 'occurred_at', None),
                        'resolved_at': None,
                        'resolution_note': None,
                    }
            elif event.event_type == RESOLVE_EVENT:
                pid = payload.get('proposal_id')
                status = payload.get('status')
                if isinstance(pid, str) and pid in proposals and status in {'applied', 'dismissed'}:
                    proposals[pid]['status'] = status
                    proposals[pid]['resolved_at'] = payload.get('resolved_at') or getattr(event, 'occurred_at', None)
                    proposals[pid]['resolution_note'] = payload.get('note')
        if not page.has_more or page.next_event_seq <= cursor:
            break
        cursor = page.next_event_seq

    return [deepcopy(proposals[pid]) for pid in order]


def list_thread_proposals(
    service,
    thread_id: str,
    *,
    status: str = 'all',
    action_type: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    if status not in {'all', 'pending', 'applied', 'dismissed'}:
        raise ValueError('invalid proposal status filter')
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid proposal limit')
    if action_type is not None and not _ACTION_TYPE_RE.fullmatch(action_type):
        raise ValueError('invalid proposal action_type filter')

    all_items = _collect_proposals(service, thread_id)
    filtered = [
        item for item in all_items
        if (status == 'all' or item['status'] == status)
        and (action_type is None or item['action_type'] == action_type)
    ][:limit]
    return {
        'schema': LIST_SCHEMA,
        'thread_id': thread_id,
        'items': filtered,
    }


def _mutate_resolve(service, thread_id: str, proposal_id: str, *, status: str, note: str | None) -> dict[str, Any]:
    from .thread_protocol import EventEnvelope
    from .thread_service import ThreadNotFound, _now

    if status not in {'applied', 'dismissed'}:
        raise ValueError('invalid proposal resolution status')
    if not isinstance(proposal_id, str) or not _PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise ValueError('invalid proposal_id')
    clean_note = _clean_text(note, limit=400) if note is not None else None
    resolved_at = _now()

    def apply(snapshot, connection=None):
        existing = {item['proposal_id']: item for item in _collect_proposals(service, thread_id)}
        target = existing.get(proposal_id)
        if target is None:
            raise KeyError('proposal not found')
        if target['status'] == status:
            return target
        if target['status'] != 'pending':
            raise RuntimeError('proposal_already_resolved')
        event_payload = {
            'proposal_id': proposal_id,
            'status': status,
            'resolved_at': resolved_at,
            **({'note': clean_note} if clean_note is not None else {}),
        }
        if connection is None:
            event = service._append_control_event(event_type=RESOLVE_EVENT, payload=event_payload)
            service._snapshot = replace(snapshot, last_event_seq=event.event_seq)
        else:
            event = EventEnvelope(
                'evt_' + secrets.token_hex(8),
                snapshot.last_event_seq + 1,
                RESOLVE_EVENT,
                1,
                snapshot.thread_id,
                snapshot.run.run_id,
                None,
                None,
                None,
                None,
                _now(),
                'public',
                event_payload,
            )
            service._insert_event(connection, event)
            connection.execute(
                'UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                (event.event_seq, snapshot.thread_id),
            )
        return {
            **target,
            'status': status,
            'resolved_at': resolved_at,
            'resolution_note': clean_note,
        }

    if hasattr(service, '_lock'):
        with service._lock:
            service._check_thread(thread_id)
            if getattr(service, '_archived', False) or service._snapshot.run.state != 'open':
                raise ValueError('thread proposals are not editable')
            return apply(service._snapshot, None)
    with service._connect() as connection:
        row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        snapshot = service._snapshot_from_row(row)
        if row['archived'] or snapshot.run.state != 'open':
            raise ValueError('thread proposals are not editable')
        return apply(snapshot, connection)


def resolve_thread_proposal(
    service,
    thread_id: str,
    proposal_id: str,
    *,
    status: str,
    note: str | None = None,
) -> dict[str, Any]:
    return _mutate_resolve(service, thread_id, proposal_id, status=status, note=note)


def register_action_proposal_routes(app, *, service, authorize) -> None:
    from fastapi import HTTPException, Request
    from starlette.concurrency import run_in_threadpool

    from .thread_service import ThreadNotFound

    @app.get('/api/v1/threads/{thread_id}/proposals')
    async def list_proposals(
        thread_id: str,
        request: Request,
        status: str = 'all',
        action_type: str | None = None,
        limit: int = 50,
    ):
        authorize(request)
        try:
            return await run_in_threadpool(
                list_thread_proposals,
                service,
                thread_id,
                status=status,
                action_type=action_type,
                limit=limit,
            )
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None

    @app.post('/api/v1/threads/{thread_id}/proposals/{proposal_id}/resolve')
    async def resolve_proposal(thread_id: str, proposal_id: str, request: Request):
        authorize(request)
        raw = await request.body()
        if len(raw) > 4096:
            raise HTTPException(413, 'proposal resolution body too large')
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            raise HTTPException(400, 'invalid proposal resolution body') from None
        if not isinstance(body, dict) or set(body) - {'status', 'note'} or 'status' not in body:
            raise HTTPException(400, 'invalid proposal resolution body')
        try:
            proposal = await run_in_threadpool(
                resolve_thread_proposal,
                service,
                thread_id,
                proposal_id,
                status=body['status'],
                note=body.get('note'),
            )
            return {'proposal': proposal}
        except (ThreadNotFound, KeyError):
            raise HTTPException(404, 'proposal not found') from None
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
