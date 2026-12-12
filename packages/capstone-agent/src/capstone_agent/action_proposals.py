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
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS capstone_action_proposals (
    thread_id text NOT NULL REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    proposal_id text NOT NULL,
    event_seq bigint NOT NULL,
    document jsonb NOT NULL,
    PRIMARY KEY (thread_id, proposal_id)
);
CREATE INDEX IF NOT EXISTS capstone_action_proposals_order_idx ON capstone_action_proposals(thread_id, event_seq);
CREATE TABLE IF NOT EXISTS capstone_action_proposal_cursors (
    thread_id text PRIMARY KEY REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    event_seq bigint NOT NULL DEFAULT 0
);
"""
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


def _project_events(events):
    proposals = {}
    for event in events:
        payload = event.payload if isinstance(event.payload, dict) else {}
        if event.event_type == 'runtime_event' and 'action_proposal' in payload:
            try:
                prop = checked_action_proposal(payload['action_proposal'])
            except ValueError:
                continue
            proposals.setdefault(prop['proposal_id'], (event.event_seq, {
                **prop, 'status': 'pending', 'attempt_id': event.attempt_id,
                'task_id': payload.get('task_id') if isinstance(payload.get('task_id'), str) else None,
                'created_at': event.occurred_at, 'resolved_at': None, 'resolution_note': None,
            }))
        elif (event.event_type == RESOLVE_EVENT and isinstance(payload.get('proposal_id'), str)
              and payload['proposal_id'] in proposals and payload.get('status') in {'applying', 'applied', 'dismissed'}):
            item = proposals[payload['proposal_id']][1]
            item.update(status=payload['status'], resolved_at=payload.get('resolved_at') or event.occurred_at,
                        resolution_note=payload.get('note'))
    return proposals


def _sync_postgres(service, thread_id, snapshot, connection):
    from psycopg.types.json import Jsonb
    connection.execute('INSERT INTO capstone_action_proposal_cursors (thread_id) VALUES (%s) ON CONFLICT DO NOTHING', (thread_id,))
    cursor = connection.execute('SELECT event_seq FROM capstone_action_proposal_cursors WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()['event_seq']
    while True:
        rows = connection.execute(
            """SELECT * FROM capstone_thread_events WHERE thread_id=%s AND event_seq>%s AND event_seq<=%s
               AND (event_type=%s OR (event_type='runtime_event' AND payload ? 'action_proposal'))
               ORDER BY event_seq LIMIT 256""", (thread_id, cursor, snapshot.last_event_seq, RESOLVE_EVENT),
        ).fetchall()
        if not rows:
            break
        for row in rows:
            event = service._event_from_row(row)
            payload = event.payload
            if event.event_type == 'runtime_event':
                for proposal_id, (seq, doc) in _project_events([event]).items():
                    connection.execute(
                        'INSERT INTO capstone_action_proposals (thread_id,proposal_id,event_seq,document) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                        (thread_id, proposal_id, seq, Jsonb(doc)))
            elif (isinstance(payload, dict) and isinstance(payload.get('proposal_id'), str)
                  and payload.get('status') in {'applying', 'applied', 'dismissed'}):
                connection.execute(
                    'UPDATE capstone_action_proposals SET document=document || %s WHERE thread_id=%s AND proposal_id=%s',
                    (Jsonb({'status': payload['status'], 'resolved_at': payload.get('resolved_at') or event.occurred_at,
                            'resolution_note': payload.get('note')}), thread_id, payload['proposal_id']))
        cursor = rows[-1]['event_seq']
    connection.execute('UPDATE capstone_action_proposal_cursors SET event_seq=%s WHERE thread_id=%s',
                       (snapshot.last_event_seq, thread_id))


def _page(thread_id, rows, limit):
    has_more = len(rows) > limit
    shown = rows[:limit]
    return {'schema': LIST_SCHEMA, 'thread_id': thread_id, 'items': [deepcopy(doc) for _, doc in shown],
            'has_more': has_more, 'next_cursor': shown[-1][0] if has_more else None}


def memory_list(service, thread_id, status, action_type, limit, after):
    with service._lock:
        service._check_thread(thread_id)
        projected = _project_events(service._events)
        rows = sorted((seq, doc) for seq, doc in projected.values() if seq > after
                      and (status == 'all' or doc['status'] == status)
                      and (action_type is None or doc['action_type'] == action_type))
        return _page(thread_id, rows[:limit + 1], limit)


def postgres_list(service, thread_id, status, action_type, limit, after):
    from .thread_service import ThreadNotFound
    with service._connect() as connection:
        row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        _sync_postgres(service, thread_id, service._snapshot_from_row(row), connection)
        rows = connection.execute(
            """SELECT event_seq, document FROM capstone_action_proposals
               WHERE thread_id=%s AND event_seq>%s AND (%s='all' OR document->>'status'=%s)
               AND (%s::text IS NULL OR document->>'action_type'=%s)
               ORDER BY event_seq LIMIT %s""",
            (thread_id, after, status, status, action_type, action_type, limit + 1)).fetchall()
        return _page(thread_id, [(item['event_seq'], item['document']) for item in rows], limit)


def list_thread_proposals(service, thread_id: str, *, status: str = 'all', action_type: str | None = None,
                          limit: int = 50, after: int = 0) -> dict[str, Any]:
    if status not in {'all', 'pending', 'applying', 'applied', 'dismissed'}:
        raise ValueError('invalid proposal status filter')
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError('invalid proposal limit')
    if type(after) is not int or after < 0:
        raise ValueError('invalid proposal cursor')
    if action_type is not None and not _ACTION_TYPE_RE.fullmatch(action_type):
        raise ValueError('invalid proposal action_type filter')
    return service.list_action_proposals(thread_id, status, action_type, limit, after)


def _resolved(target, status, note):
    from .thread_service import _now
    if target is None:
        raise KeyError('proposal not found')
    if target['status'] == status:
        return target, None
    if target['status'] != 'pending' and not (target['status'] == 'applying' and status == 'applied'):
        raise RuntimeError('proposal_already_resolved')
    resolved_at = _now()
    payload = {'proposal_id': target['proposal_id'], 'status': status, 'resolved_at': resolved_at,
               **({'note': note} if note is not None else {})}
    return {**target, 'status': status, 'resolved_at': resolved_at, 'resolution_note': note}, payload


def memory_resolve(service, thread_id, proposal_id, status, note):
    with service._lock:
        service._check_thread(thread_id)
        if service._archived or service._snapshot.run.state != 'open':
            raise ValueError('thread proposals are not editable')
        record = _project_events(service._events).get(proposal_id)
        target, payload = _resolved(record[1] if record else None, status, note)
        if payload is not None:
            event = service._append_control_event(event_type=RESOLVE_EVENT, payload=payload)
            service._snapshot = replace(service._snapshot, last_event_seq=event.event_seq)
        return target


def postgres_resolve(service, thread_id, proposal_id, status, note):
    from .thread_protocol import EventEnvelope
    from .thread_service import ThreadNotFound, _now
    from psycopg.types.json import Jsonb
    with service._connect() as connection:
        row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        snapshot = service._snapshot_from_row(row)
        if row['archived'] or snapshot.run.state != 'open':
            raise ValueError('thread proposals are not editable')
        _sync_postgres(service, thread_id, snapshot, connection)
        found = connection.execute('SELECT document FROM capstone_action_proposals WHERE thread_id=%s AND proposal_id=%s',
                                   (thread_id, proposal_id)).fetchone()
        target, payload = _resolved(found['document'] if found else None, status, note)
        if payload is not None:
            event = EventEnvelope('evt_' + secrets.token_hex(8), snapshot.last_event_seq + 1, RESOLVE_EVENT,
                                  1, thread_id, snapshot.run.run_id, None, None, None, None, _now(), 'public', payload)
            service._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s', (event.event_seq, thread_id))
            connection.execute('UPDATE capstone_action_proposals SET document=%s WHERE thread_id=%s AND proposal_id=%s',
                               (Jsonb(target), thread_id, proposal_id))
            connection.execute('UPDATE capstone_action_proposal_cursors SET event_seq=%s WHERE thread_id=%s', (event.event_seq, thread_id))
        return target


def resolve_thread_proposal(service, thread_id: str, proposal_id: str, *, status: str, note: str | None = None) -> dict[str, Any]:
    if status not in {'applying', 'applied', 'dismissed'}:
        raise ValueError('invalid proposal resolution status')
    if not isinstance(proposal_id, str) or not _PROPOSAL_ID_RE.fullmatch(proposal_id):
        raise ValueError('invalid proposal_id')
    return service.resolve_action_proposal(thread_id, proposal_id, status, _clean_text(note, limit=400) if note is not None else None)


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
        after: int = 0,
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
                after=after,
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
