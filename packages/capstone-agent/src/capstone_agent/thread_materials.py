"""Immutable UTF-8 session materials over the existing ObjectStore and ledger."""
from dataclasses import replace
from hashlib import sha256
from pathlib import PurePosixPath
import re
import secrets

from fastapi import HTTPException, Request, Response

from .continuation_resources import TERMINAL_ARTIFACT_STATUSES as _TERMINAL_ARTIFACT_STATUSES
from .thread_protocol import EventEnvelope
from .thread_service import ThreadNotFound, _now
from .native_document_types import TEXT_DOCUMENT_TYPES

MAX_SELECTED_MATERIALS = 4
from .application_capacity import limits, require_capacity, observe_capacity, CapacityExceeded
TYPES = TEXT_DOCUMENT_TYPES
EVENTS = ['material_uploaded', 'material_removed']


def _key(thread_id, item):
    return 'thread-materials/' + sha256(thread_id.encode()).hexdigest() + '/' + item['material_id'] + '/' + item['sha256']


def _active(service, thread_id, connection=None):
    if connection is None:
        if hasattr(service, '_lock'):
            service._check_thread(thread_id)
            events = [event.to_document() for event in service._events if event.event_type in EVENTS]
        else:
            with service._connect() as opened:
                return _active(service, thread_id, opened)
    else:
        rows = connection.execute("SELECT * FROM capstone_thread_events WHERE thread_id=%s AND event_type=ANY(%s) ORDER BY event_seq",
                                  (thread_id, EVENTS)).fetchall()
        events = [service._event_from_row(row).to_document() for row in rows]
    active = {}
    for event in events:
        payload = event['payload']
        if event['event_type'] == 'material_uploaded':
            active[payload['material']['material_id']] = payload['material']
        else:
            active.pop(payload['material_id'], None)
    return active


def material_page(service, thread_id):
    service.snapshot(thread_id)
    return {'schema': 'capstone-thread-materials/1', 'thread_id': thread_id,
            'materials': list(_active(service, thread_id).values()),
            'limits': {'max_file_bytes': limits.inline_material_bytes, 'max_selected_bytes': limits.inline_material_bytes,
                       'max_selected_files': limits.inline_material_count, 'supported_extensions': list(TYPES)}}


def _write_event(service, snapshot, kind, payload, connection=None):
    if connection is None:
        event = service._append_control_event(event_type=kind, payload=payload)
        service._snapshot = replace(snapshot, last_event_seq=event.event_seq)
    else:
        event = EventEnvelope('evt_' + secrets.token_hex(8), snapshot.last_event_seq + 1, kind, 1,
            snapshot.thread_id, snapshot.run.run_id, None, None, None, None, _now(), 'public', payload)
        service._insert_event(connection, event)
        connection.execute('UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                           (event.event_seq, snapshot.thread_id))


def _mutate(service, thread_id, apply):
    if hasattr(service, '_lock'):
        with service._lock:
            service._check_thread(thread_id)
            if service._archived or service._snapshot.run.state != 'open':
                raise ValueError('session materials are not editable')
            return apply(service._snapshot, None)
    with service._connect() as connection:
        row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        snapshot = service._snapshot_from_row(row)
        if row['archived'] or snapshot.run.state != 'open':
            raise ValueError('session materials are not editable')
        return apply(snapshot, connection)


def upload_material(service, objects, thread_id, filename, data):
    if (not isinstance(filename, str) or not filename or len(filename.encode()) > 255
            or PurePosixPath(filename).name != filename or '\\' in filename
            or any(ord(c) < 32 or ord(c) == 127 for c in filename)
            or PurePosixPath(filename).suffix.lower() not in TYPES):
        raise ValueError('only UTF-8 txt/md/csv/html/htm/svg/json text documents are supported')
    if isinstance(data, bytes):
        require_capacity('inline_material_bytes', len(data), phase='material.upload')
    if not isinstance(data, bytes) or not data or len(data) > limits.inline_material_bytes:
        raise ValueError(f'material exceeds configured capacity: {limits.inline_material_bytes} bytes')
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError('material must be UTF-8 text; PDF and OCR are not supported') from None
    if '\0' in text:
        raise ValueError('binary material is not supported')
    digest = sha256(data).hexdigest()
    material_id = 'material_' + sha256((thread_id + '\0' + filename + '\0' + digest).encode()).hexdigest()[:32]
    def apply(snapshot, connection):
        active = _active(service, thread_id, connection)
        if material_id in active:
            return active[material_id]
        require_capacity('inline_material_count', len(active) + 1, 'upload_material')
        require_capacity('inline_material_bytes', sum(item['size_bytes'] for item in active.values()) + len(data), 'upload_material')
        item = {'schema': 'capstone-thread-material/1', 'thread_id': thread_id, 'material_id': material_id,
            'file_name': filename, 'display_name': filename, 'media_type': TYPES[PurePosixPath(filename).suffix.lower()],
            'sha256': digest, 'size_bytes': len(data), 'created_at': _now()}
        key = _key(thread_id, item)
        try:
            existing = objects.get(key, limits.inline_material_bytes)
        except Exception as error:
            import logging
            from .native_failure_origin import native_failure_origin
            logging.getLogger(__name__).warning('Material lookup failed before durable write; origin=%s',
                native_failure_origin(error))
            existing = None
        if existing is None:
            objects.put(key, data, item['media_type'])
        elif existing != data:
            raise ValueError('material integrity check failed')
        _write_event(service, snapshot, 'material_uploaded', {'material': item}, connection)
        return item
    return _mutate(service, thread_id, apply)


def remove_material(service, thread_id, material_id):
    if not isinstance(material_id, str) or not re.fullmatch(r'material_[a-f0-9]{32}', material_id):
        raise ValueError('invalid material identity')
    def apply(snapshot, connection):
        if material_id not in _active(service, thread_id, connection):
            return
        _write_event(service, snapshot, 'material_removed', {'material_id': material_id}, connection)
    _mutate(service, thread_id, apply)


def _process_files(service, snapshot, work_id, source_id, connection, *, goal_ref=None):
    """Hand off the latest terminal file of a finished instruction.

    A capture still marked running is not a result. The instruction close
    publishes that file again as incomplete before the attempt is released.
    """
    if not work_id or work_id == 'new':
        return []
    if connection is None:
        rows = [event.to_document() for event in reversed(service._events)
                if event.event_type == 'native_artifact_published'
                and event.thread_id == snapshot.thread_id
                and event.payload['artifact'].get('work_id') == work_id
                and (goal_ref is None or goal_ref in (event.payload['artifact'].get('artifact_id'),
                                                      event.payload['artifact'].get('file_name')))
                and event.payload['artifact'].get('source_status') in _TERMINAL_ARTIFACT_STATUSES
                and ((event.attempt_id == source_id) if source_id else
                     event.attempt_id in service._attempts and service._attempts[event.attempt_id]['attempt'].phase in {'completed', 'failed', 'cancelled', 'interrupted'})]
    else:
        selection = "DISTINCT ON (e.payload->'artifact'->>'file_name') e.*" if source_id is None else 'e.*'
        if goal_ref is not None:
            selection = "DISTINCT ON (e.payload->'artifact'->>'artifact_id') e.*"
        query = f"""SELECT {selection} FROM capstone_thread_events e
            JOIN capstone_thread_attempts a ON a.attempt_id=e.attempt_id AND a.thread_id=e.thread_id
            WHERE e.thread_id=%s AND e.event_type='native_artifact_published'
            AND e.payload->'artifact'->>'work_id'=%s
            AND e.payload->'artifact'->>'source_status' = ANY(%s)
            AND ((%s::text IS NOT NULL AND e.attempt_id=%s) OR (%s::text IS NULL AND a.phase IN ('completed','failed','cancelled','interrupted')))"""
        params = [snapshot.thread_id, work_id, sorted(_TERMINAL_ARTIFACT_STATUSES), source_id, source_id, source_id]
        if goal_ref is not None:
            query += " AND %s IN (e.payload->'artifact'->>'artifact_id', e.payload->'artifact'->>'file_name')"
            params.append(goal_ref)
        if source_id is None:
            # Keep the latest version of each path, including earlier saved
            # work that a failed continuation did not replace.
            query += " ORDER BY e.payload->'artifact'->>'file_name', e.event_seq DESC"
            query = 'SELECT * FROM (' + query + ') latest ORDER BY event_seq DESC LIMIT %s'
        elif goal_ref is not None:
            query += " ORDER BY e.payload->'artifact'->>'artifact_id', e.event_seq DESC"
            query = 'SELECT * FROM (' + query + ') versions ORDER BY event_seq DESC LIMIT %s'
        else:
            query += ' ORDER BY e.event_seq DESC LIMIT %s'
        values = connection.execute(query, (*params, limits.artifact_count+1)).fetchall()
        rows = [service._event_from_row(row).to_document() for row in values]
    if not rows:
        return []
    latest = {}
    for event in rows:
        source = event['payload']['artifact']
        key = source['artifact_id'] if goal_ref is not None else source['file_name']
        latest.setdefault(key, source)
        if len(latest) > limits.artifact_count:
            observe_capacity('artifact_count', len(latest), phase='material.continuation.files')
            latest.pop(key)
            break
    return list(reversed(list(latest.values())))


def _goal_product_files(service, snapshot, work, continuation, connection):
    def files(attempt_id, ref):
        return [source for source in _process_files(service, snapshot, work['work_id'], attempt_id, connection, goal_ref=ref)
                if source['source_status'] == 'completed']

    predecessor = continuation['predecessor_attempt_id']
    selected = {}
    notices = []
    plan = work.get('goal_plan', {})
    from .goal_receipts import reviewed_product_refs
    admitted = set(reviewed_product_refs(plan))
    for ref in continuation['product_refs']:
        matches = {item['artifact_id']: item for item in files(predecessor, ref)
                   if ref in (item['artifact_id'], item['file_name'])}
        if ref in admitted and ref not in matches:
            for attempt_id in plan.get('review_refs', ()):
                if attempt_id.startswith('attempt_') and attempt_id != predecessor:
                    matches.update((item['artifact_id'], item) for item in files(attempt_id, ref)
                                   if ref in (item['artifact_id'], item['file_name']))
        candidates = list(matches.values())
        fingerprints = {(item.get('sha256'), item.get('size_bytes')) for item in candidates}
        if len(candidates) == 1 or (candidates and len(fingerprints) == 1
                and all(value is not None for value in next(iter(fingerprints)))):
            source = candidates[-1]
            selected[source['artifact_id']] = source
        else:
            issue = ('同名成果有不同版本，请使用具体成果引用。' if candidates
                     else '无法读取该成果引用。请继续处理可用材料并说明缺项。')
            notices.append(f'{ref[:300]} · {issue}')
    return list(selected.values()), notices


def _adopted_file_bytes(service, snapshot, source, connection, *, objects=None):
    """Reuse an explicit durable adoption of these exact process bytes.

    This does not adopt or promote another process artifact. The immutable
    process descriptor still controls ownership and the expected content hash.
    """
    if connection is None and not hasattr(service, '_events'):
        with service._connect() as opened:
            return _adopted_file_bytes(service, snapshot, source, opened, objects=objects)
    if connection is None:
        deliveries = (event.payload['delivery'] for event in reversed(service._events)
                      if event.event_type == 'delivery_published')
    else:
        rows = connection.execute('''SELECT payload->'delivery' AS delivery
            FROM capstone_thread_events WHERE thread_id=%s AND event_type='delivery_published'
            AND payload->'delivery'->'source_artifact'->>'attempt_id'=%s
            AND payload->'delivery'->'source_artifact'->>'artifact_id'=%s
            ORDER BY event_seq DESC''', (snapshot.thread_id, source['attempt_id'], source['artifact_id']))
        deliveries = (row['delivery'] for row in rows)
    from .thread_deliveries import _key as delivery_key
    from .native_artifact_projection import _matches_frozen_descriptor
    objects = service._material_objects if objects is None else objects
    for delivery in deliveries:
        if (delivery.get('format') != 'native-file' or delivery.get('scope') != 'task'
                or delivery.get('thread_id') != snapshot.thread_id or delivery.get('work_id') != source['work_id']
                or not isinstance(delivery.get('source_artifact'), dict)
                or not _matches_frozen_descriptor(delivery['source_artifact'], source)
                or delivery.get('byte_size') != source['size_bytes']
                or delivery.get('content_digest') != source['sha256']):
            continue
        try:
            data = objects.get(delivery_key(snapshot.thread_id, delivery), limits.artifact_file_bytes)
            if len(data) == source['size_bytes'] and sha256(data).hexdigest() == source['sha256']:
                return data
        except Exception as error:
            import logging
            from .native_failure_origin import native_failure_origin
            logging.getLogger(__name__).warning('Adopted artifact read failed; artifact_id=%s; origin=%s',
                source['artifact_id'], native_failure_origin(error))
            continue
    raise OSError('no verified durable adoption is available')


def freeze_material_submission(service, snapshot, payload, submission, *, connection=None, work_id=None,
                               resume_goal_inputs=False):
    """Freeze trusted identities before command admission; missing refs reuse session objects."""
    selection = (submission or {}).get('work_selection')
    if selection is not None:
        from .work_selection import supported
        if snapshot.active_model_context is not None or not supported(service._native_binding, selection):
            return submission, 'invalid_work_selection'
    active = _active(service, snapshot.thread_id, connection)
    work = next((item for item in snapshot.works if item['work_id'] == work_id), None) if resume_goal_inputs else None
    continuation = (work or {}).get('goal_continuation', {})
    goal_refs = continuation.get('product_refs')
    if 'authority_refs' in continuation:
        submission = {**(submission or {}), '_goal_authority_selection': {
            'attempt_id': continuation['predecessor_attempt_id'], 'refs': continuation['authority_refs'],
            'model': continuation['authority_model']}}
    from .delegation_authority import frozen_authority_sources, resolve_authority_inputs, resolve_gateway_inputs
    grant = frozen_authority_sources(service, snapshot.thread_id, work_id, connection) if work_id else None
    if grant is not None:
        try:
            inputs = resolve_authority_inputs(service, grant['workspace'], grant['sources'])
            gateway_inputs = resolve_gateway_inputs(service, grant['workspace'], grant.get('gateway_sources', ()))
        except (ValueError, ThreadNotFound):
            return submission, 'authority_input_unavailable'
        submission = {**(submission or {}), **({'_authority_inputs': inputs} if inputs else {}),
            **({'_gateway_operation_inputs': gateway_inputs} if gateway_inputs else {}),
            **({'_application_catalog': grant['catalog']} if grant['catalog'] is not None else {})}
    refs = payload.get('material_refs', list(active))
    if (not isinstance(refs, list) or len(refs) > limits.inline_material_count
            or any(not isinstance(ref, str) or ref not in active for ref in refs) or len(set(refs)) != len(refs)):
        return submission, 'material_unavailable'
    if snapshot.active_model_context is not None:
        # The enterprise main chain reads published resource manifests. The
        # file stays in resource storage. Inline materials, and attachments on
        # a family-worker session, stay outside that chain.
        requested = payload.get('attachment_refs')
        if payload.get('material_refs') or ((requested or goal_refs) and snapshot.session_type != 'enterprise-research'):
            return submission, 'material_execution_unsupported'
        if not requested and not goal_refs:
            return submission, None
        refs = []
    frozen = [active[ref] for ref in refs]
    notices = []
    deferred = []
    if goal_refs is not None:
        if goal_refs:
            deferred, goal_notices = _goal_product_files(service, snapshot, work, continuation, connection)
            notices.extend(goal_notices)
    elif not payload.get('context_product_refs'):
        for source in _process_files(service, snapshot, work_id, payload.get('source_attempt_id'), connection):
            # History supplies exact immutable references, never implicit file bodies.
            if source['size_bytes'] > 0:
                deferred.append(source)
    from .thread_resources import ResourceUploads
    from .resource_manifest import checked_resource
    states = ResourceUploads(service, service._material_objects).resource_states(snapshot.thread_id, connection)
    available = {state['resource']['resource_id']: state for state in states if state['state'] == 'complete'}
    attachments = payload.get('attachment_refs', [])
    if (not isinstance(attachments, list) or len(attachments) > limits.context_references
            or any(not isinstance(ref, str) or ref not in available for ref in attachments)
            or len(set(attachments)) != len(attachments)):
        return submission, 'attachment_unavailable'
    resources = [checked_resource(dict(state['resource'])) for ref, state in available.items()
                 if not state.get('draft', False) or ref in attachments]
    from .continuation_resources import artifact_resource, material_resource
    resources.extend(material_resource(item) for item in frozen)
    resources.extend(artifact_resource(source) for source in deferred)
    from .delegation_resources import frozen_grants
    grants = frozen_grants(service, snapshot.thread_id, work_id, connection)
    resources.extend(grant['resource'] for grant in grants)
    uploads = frozen_grants(service, snapshot.thread_id, work_id, connection, mission_uploads=True)
    resources.extend(grant['resource'] for grant in uploads)
    if selection is not None:
        from .work_selection import checked_selection
        try:
            checked_selection(selection, instruction=payload['text'], resources=resources, attached=attachments)
        except ValueError:
            return submission, 'attachment_unavailable'
    return {**(submission or {}), 'material_refs': [item['material_id'] for item in frozen],
        '_materials': [], '_material_notices': notices,
        **({'_material_sources': frozen} if frozen else {}),
        'attachment_refs': attachments,
        **({'_continuation_artifacts': deferred} if deferred else {}),
        **({'_delegation_resources': grants} if grants else {}),
        **({'_mission_upload_grants': uploads} if uploads else {}),
        **({'_resource_manifests': resources} if resources else {})}, None


def read_material_content(service, objects, thread_id: str, material_id: str) -> tuple[bytes, dict]:
    if not isinstance(material_id, str) or not re.fullmatch(r'material_[a-f0-9]{32}', material_id):
        raise ValueError('invalid material identity')
    service.snapshot(thread_id)
    item = _active(service, thread_id).get(material_id)
    if item is None:
        raise KeyError('material not found')
    data = objects.get(_key(thread_id, item), limits.inline_material_bytes)
    if data is None:
        raise KeyError('material content unavailable')
    if sha256(data).hexdigest() != item['sha256']:
        raise RuntimeError('material integrity check failed')
    return data, item


def register_material_routes(app, *, service, objects, authorize):
    @app.get('/api/v1/threads/{thread_id}/materials')
    def list_materials(thread_id: str, request: Request):
        authorize(request)
        try:
            return material_page(service, thread_id)
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None

    @app.get('/api/v1/threads/{thread_id}/materials/{material_id}/content')
    async def read_content(thread_id: str, material_id: str, request: Request):
        authorize(request)
        if objects is None:
            raise HTTPException(503, 'material storage is unavailable')
        from starlette.concurrency import run_in_threadpool
        try:
            data, item = await run_in_threadpool(read_material_content, service, objects, thread_id, material_id)
        except (ThreadNotFound, KeyError):
            raise HTTPException(404, 'material not found') from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(500, str(error)) from None
        media_type = str(item.get('media_type') or 'text/plain')
        if 'charset=' not in media_type.lower():
            media_type = f'{media_type}; charset=utf-8'
        return Response(
            content=data,
            media_type=media_type,
            headers={
                'X-Capstone-SHA256': str(item['sha256']),
                'X-Capstone-Size-Bytes': str(len(data)),
                'Cache-Control': 'no-store',
            },
        )

    @app.post('/api/v1/threads/{thread_id}/materials', status_code=201)
    async def upload(thread_id: str, request: Request, filename: str):
        authorize(request)
        if objects is None:
            raise HTTPException(503, 'material storage is unavailable')
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            require_capacity('inline_material_bytes', len(content), phase='material.upload.request')
        from starlette.concurrency import run_in_threadpool
        try:
            return await run_in_threadpool(upload_material, service, objects, thread_id, filename, bytes(content))
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except CapacityExceeded:
            raise
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.delete('/api/v1/threads/{thread_id}/materials/{material_id}')
    def remove(thread_id: str, material_id: str, request: Request):
        authorize(request)
        try:
            remove_material(service, thread_id, material_id)
            return {'removed': material_id}
        except ThreadNotFound:
            raise HTTPException(404, 'thread not found') from None
        except CapacityExceeded:
            raise
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
