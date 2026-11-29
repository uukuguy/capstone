"""Project one selected user command from the Mission origin ledger."""
from hashlib import sha256
from itertools import islice
import json


def bind_task_instructions(threads, workspace, mission_id, origin, work_id, task):
    if 'origin_instruction_refs' not in task:
        return task
    task = dict(task)
    ids = task.pop('origin_instruction_refs')
    if not isinstance(ids, list) or len(ids) > 16 or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('Invalid Mission origin instruction selection')
    if ids:
        sources = origin_instructions(threads, workspace, mission_id, origin, work_id, event_ids=ids)
        indexed = {s['event_id']: s for s in sources}
        if set(ids) != set(indexed):
            raise ValueError('Selected Mission origin instruction is unavailable')
        task['objective'] += '\n\nSelected origin user instructions (ledger records):\n' + json.dumps(
            [indexed[i] for i in ids], ensure_ascii=False)
    return task


def origin_instructions(threads, workspace, mission_id, origin, work_id, *, event_ids=()):
    """Read recent references or resolve selected immutable events in the bound Work."""
    thread_id = origin['thread_id']
    threads.require_workspace(thread_id, workspace)
    if hasattr(threads, '_lock'):
        with threads._lock:
            candidates = ((e, threads._attempts[e.attempt_id].get('submission') or {})
                for e in reversed(threads._events) if e.thread_id == thread_id
                and e.event_type == 'command_accepted' and e.payload.get('work_id') == work_id
                and e.attempt_id in threads._attempts and (not event_ids or e.event_id in event_ids))
            pairs = list(islice(((e, s) for e, s in candidates
                if (s.get('_mission') or {}).get('mission_id') == mission_id and '_mission_review' not in s
                and e.visibility == 'public' and e.payload.get('kind') in {'send_auto', 'send_message'}), 16))
    else:
        with threads._connect() as connection:
            rows = connection.execute("""SELECT e.*, a.submission_snapshot FROM capstone_thread_events e
                JOIN capstone_thread_attempts a USING(thread_id, attempt_id)
                WHERE e.thread_id=%s AND e.event_type='command_accepted' AND e.visibility='public'
                AND e.payload->>'work_id'=%s AND e.payload->>'kind' IN ('send_auto','send_message')
                AND a.submission_snapshot->'_mission'->>'mission_id'=%s
                AND NOT (a.submission_snapshot ? '_mission_review')
                AND (%s::text[] IS NULL OR e.event_id=ANY(%s::text[]))
                ORDER BY e.event_seq DESC LIMIT 16""",
                (thread_id, work_id, mission_id, list(event_ids) or None, list(event_ids))).fetchall()
        pairs = [(threads._event_from_row(row), row['submission_snapshot']) for row in rows]
    sources = []
    for event, submission in pairs:
        try:
            source = decision_source(event, submission, mission_id=mission_id, origin=origin,
                                     work_id=work_id, attempt_id=event.attempt_id, event_id=event.event_id)
        except ValueError:
            if event_ids:
                raise
            continue
        sources.append(source)
    return sources


def decision_source(event, submission, *, mission_id, origin, work_id, attempt_id, event_id):
    """Bind the original text to a previously selected command and execution."""
    binding = submission.get('_mission') or {}
    if (binding.get('schema') != 'capstone-native-mission/1' or binding.get('mission_id') != mission_id
            or binding.get('origin') != origin or '_mission_review' in submission):
        raise ValueError('Mission decision source is outside the selected origin')
    thread_id = origin['thread_id']
    payload = event.payload
    if (event.event_type != 'command_accepted' or event.visibility != 'public'
            or event.thread_id != thread_id or event.event_id != event_id
            or not attempt_id or event.attempt_id != attempt_id
            or payload.get('work_id') != work_id or payload.get('kind') not in {'send_auto', 'send_message'}):
        raise ValueError('Mission decision source does not match the selected user command')
    command_id = payload.get('command_id')
    text = payload.get('payload', {}).get('text')
    if not isinstance(command_id, str) or not command_id or not isinstance(text, str) or not text.strip():
        raise ValueError('Mission decision source is missing its command identity or text')
    if submission.get('input', {}).get('text') != text:
        raise ValueError('Mission decision text differs from the accepted execution input')
    return {'mission_id': mission_id, 'thread_id': thread_id, 'work_id': work_id, 'attempt_id': attempt_id,
            'event_id': event_id, 'command_id': command_id, 'text': text,
            'sha256_utf8': sha256(text.encode('utf-8')).hexdigest()}
