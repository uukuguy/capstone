"""Host-acknowledged delivery; never a claim of analysis or derivation."""
from hashlib import sha256
import json
import re

from .continuation_resources import artifact_resource
from .resource_manifest import checked_resource

EVENT = 'historical_input_delivered'


def delivery_receipt(claim, task_id, manifest):
    resource = checked_resource(dict(manifest))
    if (not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', task_id)
            or resource['thread_id'] != claim.thread_id
            or resource not in (claim.submission or {}).get('_resource_manifests', ())):
        raise ValueError('delivery is outside the frozen resource grant')
    sources = [source for source in (claim.submission or {}).get('_continuation_artifacts', ())
               if artifact_resource(source)['resource_id'] == resource['resource_id']]
    if not sources:
        return None
    if (len(sources) != 1 or artifact_resource(sources[0]) != resource or claim.task_context is None
            or sources[0]['work_id'] != claim.task_context.binding.work_id):
        raise ValueError('historical delivery source identity changed')
    source = {key: sources[0][key] for key in ('thread_id', 'attempt_id', 'artifact_id', 'work_id',
              'source_status', 'file_name', 'size_bytes', 'sha256')}
    receipt = dict(schema='capstone-historical-input-delivery/1', thread_id=claim.thread_id,
                   attempt_id=claim.attempt.attempt_id, task_id=task_id, resource=resource, source=source)
    receipt['receipt_id'] = sha256(json.dumps(receipt, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return receipt


def _checked_delivery(claim, payload):
    expected = delivery_receipt(claim, payload.get('task_id'), payload.get('resource', {}))
    if expected is None or dict(payload) != expected:
        raise ValueError('historical delivery receipt is invalid')
    return expected


def previous_delivery(service, claim, payload, connection=None):
    expected = _checked_delivery(claim, payload)
    if connection is None:
        matches = [event for event in service._events if event.thread_id == claim.thread_id
                   and event.event_type == EVENT and event.attempt_id == claim.attempt.attempt_id
                   and event.payload.get('receipt_id') == expected['receipt_id']]
    else:
        rows = connection.execute(
            "SELECT * FROM capstone_thread_events WHERE thread_id=%s AND attempt_id=%s "
            "AND event_type=%s AND payload->>'receipt_id'=%s LIMIT 2",
            (claim.thread_id, claim.attempt.attempt_id, EVENT, expected['receipt_id'])).fetchall()
        matches = [service._event_from_row(row) for row in rows]
    if len(matches) > 1 or matches and dict(matches[0].payload) != expected:
        raise ValueError('historical delivery receipt conflict')
    return matches[0] if matches else None


def ledger_events(service, thread_id, *, max_pages=128):
    """Fallback for services exposing only the public EventPage protocol."""
    from .thread_protocol import EventPage
    after = 0
    for _ in range(max_pages):
        page: EventPage = service.read_events(thread_id, after)
        if (page.thread_id != thread_id or page.after_event_seq != after
                or page.next_event_seq != after + len(page.events) or page.has_more and not page.events):
            raise ValueError('non-contiguous receipt history')
        for index, event in enumerate(page.events, after + 1):
            if event.thread_id != thread_id or event.event_seq != index:
                raise ValueError('receipt history changed')
            yield event
        if not page.has_more:
            return
        after = page.next_event_seq
    raise ValueError('incomplete receipt history')


def _current_events(service, claim):
    """Production stores filter before materializing events, even in long sessions."""
    from .thread_service import InMemoryThreadService, PostgresThreadService

    thread_id, attempt_id = claim.thread_id, claim.attempt.attempt_id
    if isinstance(service, PostgresThreadService):
        with service._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM capstone_thread_events WHERE thread_id=%s AND attempt_id=%s AND event_type=%s",
                (thread_id, attempt_id, EVENT)).fetchall()
            return [service._event_from_row(row) for row in rows]
    if isinstance(service, InMemoryThreadService):
        with service._lock:
            service._check_thread(thread_id)
            return [ev for ev in service._events if ev.event_type == EVENT and ev.attempt_id == attempt_id]
    return [ev for ev in ledger_events(service, thread_id) if ev.event_type == EVENT and ev.attempt_id == attempt_id]


def delivered_artifacts(service, claim) -> dict[str, str]:
    """Rebuild this attempt's host receipts against the frozen resource manifest."""
    delivered = {}
    seen = set()
    for event in _current_events(service, claim):
        if event.thread_id != claim.thread_id or event.attempt_id != claim.attempt.attempt_id:
            raise ValueError('delivery outside this attempt')
        receipt = _checked_delivery(claim, event.payload)
        source = receipt['source']
        if not isinstance(source, dict):
            raise ValueError('missing historical artifact source')
        key, digest = source['artifact_id'], source['sha256']
        if receipt['receipt_id'] in seen or delivered.get(key, digest) != digest:
            raise ValueError('duplicate or conflicting historical delivery')
        seen.add(receipt['receipt_id'])
        delivered[key] = digest.lower()
    return delivered


def primary_tables(service, claim) -> list[dict]:
    """Canonical identities from prior, public, completed primary table publications."""
    from pathlib import PurePosixPath
    from .product_delivery_gate import _normalize_sha256
    from .product_delivery_policy import TABLE_SUFFIXES
    from .thread_products import _entry, _native_artifact_events
    from .thread_service import InMemoryThreadService, PostgresThreadService

    events = (_native_artifact_events(service, claim.thread_id)
              if isinstance(service, (InMemoryThreadService, PostgresThreadService))
              else ledger_events(service, claim.thread_id))
    context = getattr(claim, 'task_context', None)
    tables = []
    for event in events:
        if (event.thread_id != claim.thread_id or event.event_type != 'native_artifact_published'
                or event.visibility != 'public' or not event.attempt_id
                or event.attempt_id == claim.attempt.attempt_id):
            continue
        item = event.payload['artifact']
        name = item.get('file_name')
        digest = _normalize_sha256(item.get('sha256'))
        if (item.get('thread_id') != claim.thread_id or item.get('attempt_id') != event.attempt_id
                or context is not None and item.get('work_id') != context.binding.work_id
                or item.get('scope') != 'instruction' or item.get('source_status') != 'completed'
                or item.get('presentation_role') != 'primary' or not digest
                or type(item.get('size_bytes')) is not int or item['size_bytes'] <= 0
                or not isinstance(name, str) or PurePosixPath(name).suffix.lower() not in TABLE_SUFFIXES):
            continue
        key = item['artifact_id']
        product = _entry(event, 'native_file', key, digest, title=name, source=item)
        tables.append(dict(thread_id=event.thread_id, attempt_id=event.attempt_id, product_id=product['ref']['product_id'],
                           artifact_id=key, sha256=digest, file_name=name, verified=True))
    return tables


def resolve_prior_table(request, tables) -> dict | None:
    """All supplied identities must resolve to the same ledger row. Never echo caller fields."""
    nested = request.get('ref', {})
    if not isinstance(nested, dict):
        return None
    supplied = (request, nested)
    if not any(ref.get('artifact_id') or ref.get('product_id') for ref in supplied):
        return None
    matches = [
        item for item in tables
        if all(all(ref[k] == item[k] for k in item.keys() & ref.keys())
               and ref.get('digest', item['sha256']) == item['sha256']
               and ref.get('origin', 'native_file') == 'native_file' for ref in supplied)
    ]
    return matches[0] if len(matches) == 1 else None
