"""Resource uploads persist bounded parts and publish verified immutable versions."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Event

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.thread_resources import ResourceUploads
from test_enterprise_normal_chat import chat_store
from test_thread_postgres import postgres_thread_service


def test_deferred_completion_reuses_one_operation_without_reading_objects(chat_store):
    service, thread = chat_store

    class Store(MemoryObjectStore):
        def get(self, *args):
            pytest.fail('admission must not read object data')

    uploads = ResourceUploads(service, Store(), chunk_bytes=4)
    uid = uploads.begin(thread, 'data.csv', 8, 'deferred-completion')['upload_id']
    uploads.part(thread, uid, 0, b'1234')
    with pytest.raises(ValueError, match='incomplete'):
        uploads.request_completion(thread, uid)
    uploads.part(thread, uid, 1, b'5678')

    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(lambda _: uploads.request_completion(thread, uid), range(2))

    assert first == second
    assert first['upload_id'] == uid
    assert first['state'] == 'queued'
    reopened = ResourceUploads(service, Store(), chunk_bytes=4)
    assert reopened.request_completion(thread, uid) == first
    assert uploads.status(thread, uid)['resource'] is None


def test_verification_lease_takeover_rejects_stale_publication(postgres_thread_service):
    from capstone_agent.resource_projection import claim_verification, renew_verification
    from test_thread_postgres import _snapshot

    service, thread = postgres_thread_service
    service.create_thread(_snapshot(thread))
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    uid = uploads.begin(thread, 'data.csv', 8, 'verification-lease')['upload_id']
    uploads.part(thread, uid, 0, b'1234')
    uploads.part(thread, uid, 1, b'5678')
    uploads.request_completion(thread, uid)

    def claim(token):
        with service._connect() as connection:
            return claim_verification(connection, token, 60)

    with ThreadPoolExecutor(max_workers=2) as executor:
        leases = [item for item in executor.map(claim, ('first', 'second')) if item is not None]
    old, = leases
    with service._connect() as connection:
        assert renew_verification(connection, old, 60)
        connection.execute("""UPDATE capstone_resource_verifications
            SET available_at=clock_timestamp() - interval '1 second'
            WHERE thread_id=%s AND upload_id=%s""", (thread, uid))
    new = claim('replacement')
    assert new is not None
    with pytest.raises(InterruptedError, match='lease lost'):
        uploads.verify_claim(old, check=lambda: None)
    assert uploads.status(thread, uid)['resource'] is None
    resource = uploads.verify_claim(new, check=lambda: None)
    assert resource['sha256'] == sha256(b'12345678').hexdigest()
    assert uploads.request_completion(thread, uid) == resource
    assert claim('late') is None


@pytest.mark.parametrize('corrupt', [False, True])
def test_verification_worker_checks_bytes_outside_thread_lock(postgres_thread_service, corrupt):
    from capstone_agent.resource_verification_worker import verify_next
    from test_thread_postgres import _snapshot

    service, thread = postgres_thread_service
    service.create_thread(_snapshot(thread))
    reading, release = Event(), Event()

    class Store(MemoryObjectStore):
        def get(self, key, limit):
            reading.set()
            assert release.wait(5)
            data = super().get(key, limit)
            return b'xxxx' if corrupt else data

    uploads = ResourceUploads(service, Store(), chunk_bytes=4)
    uid = uploads.begin(thread, 'data.csv', 4, 'verification-worker')['upload_id']
    uploads.part(thread, uid, 0, b'1234')
    uploads.request_completion(thread, uid)
    stop = Event()
    with ThreadPoolExecutor(max_workers=2) as executor:
        running = executor.submit(verify_next, uploads, stop)
        try:
            assert reading.wait(5)
            observed = executor.submit(uploads.request_completion, thread, uid)
            assert observed.result(timeout=2)['state'] == 'running'
            assert uploads.status(thread, uid)['resource'] is None
        finally:
            release.set()
        if corrupt:
            with pytest.raises(ValueError, match='integrity'):
                running.result(timeout=5)
        else:
            assert running.result(timeout=5)
    result = uploads.request_completion(thread, uid)
    if corrupt:
        assert result['state'] == 'failed'
    else:
        assert result['sha256'] == sha256(b'1234').hexdigest()
    assert not verify_next(uploads, stop)


def test_deferred_http_publishes_after_worker_and_cancels_pending_upload(postgres_thread_service):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent.resource_verification_worker import verify_next
    from capstone_agent.thread_resource_http import register_resource_routes
    from test_thread_postgres import _snapshot

    service, thread = postgres_thread_service
    service.create_thread(_snapshot(thread))
    objects = MemoryObjectStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    app = FastAPI()
    register_resource_routes(app, service=service, objects=objects, authorize=lambda _: None, uploads=uploads)
    base = f'/api/v1/threads/{thread}/resource-uploads'
    with TestClient(app) as client:
        def queue(request_id):
            uid = uploads.begin(thread, 'data.csv', 4, request_id)['upload_id']
            uploads.part(thread, uid, 0, b'abcd')
            path = f'{base}/{uid}'
            response = client.post(f'{path}/complete?deferred=true')
            assert response.status_code == 202
            assert response.json()['state'] == 'queued'
            assert client.get(f'{path}/verification').json() == response.json()
            return path

        cancelled = queue('async-cancel')
        assert client.delete(cancelled).status_code == 200
        assert client.get(f'{cancelled}/verification').json()['state'] == 'cancelled'
        pending = queue('async-publish')
        assert verify_next(uploads, Event())
        result = client.get(f'{pending}/verification').json()
        assert result['sha256'] == sha256(b'abcd').hexdigest()
        assert client.post(f'{pending}/complete').json() == result
        assert not verify_next(uploads, Event())


def test_replacement_keeps_exact_versions_readable(chat_store):
    service, thread = chat_store
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    first = uploads.begin(thread, 'data.csv', 4, 'initial')['upload_id']
    uploads.part(thread, first, 0, b'old!')
    original = uploads.complete(thread, first)
    resource_id = original['resource_id']
    second = uploads.begin(thread, 'data.csv', 4, 'replacement',
                           resource_id=resource_id, expected_version=1)['upload_id']
    competing = uploads.begin(thread, 'data.csv', 4, 'competing',
                              resource_id=resource_id, expected_version=1)['upload_id']
    uploads.part(thread, second, 0, b'new!')
    uploads.part(thread, competing, 0, b'race')
    replacement = uploads.complete(thread, second)
    assert replacement['resource_id'] == resource_id
    assert replacement['version'] == 2
    assert uploads.complete(thread, second) == replacement
    assert uploads.published(thread, resource_id, version=1) == original
    assert b''.join(uploads.read(thread, resource_id, version=1)) == b'old!'
    assert b''.join(uploads.read(thread, resource_id, version=2)) == b'new!'
    assert uploads.resource_page(thread)['resources'] == [replacement]
    assert uploads.resources(thread) == [replacement]
    with pytest.raises(ValueError, match='version'):
        uploads.complete(thread, competing)
    with pytest.raises(ValueError, match='version'):
        uploads.begin(thread, 'data.csv', 4, 'stale',
                      resource_id=resource_id, expected_version=1)


def test_resource_pages_cover_published_files_and_reject_changed_scope(chat_store):
    service, thread = chat_store
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    ids=[]
    for index in range(3):
        uid=uploads.begin(thread, f'{index}.csv', 4, f'page{index}', True)['upload_id']
        uploads.part(thread, uid, 0, b'abcd')
        ids.append(uploads.complete(thread, uid)['resource_id'])
    first=uploads.resource_page(thread, draft=True, limit=2)
    assert [r['resource_id'] for r in first['resources']]==ids[:2]
    second=uploads.resource_page(thread, draft=True, limit=2, cursor=first['next_cursor'])
    assert [r['resource_id'] for r in second['resources']]==ids[2:]
    assert second['next_cursor'] is None
    with pytest.raises(ValueError, match='cursor'):
        uploads.resource_page(thread, draft=False, limit=2, cursor=first['next_cursor'])
    uploads.cancel(thread, ids[2].replace('resource_','upload_'))
    with pytest.raises(ValueError, match='changed'):
        uploads.resource_page(thread, draft=True, limit=2, cursor=first['next_cursor'])


def test_retry_recovers_create_only_object_written_before_ack(chat_store):
    service, thread = chat_store
    class CreateOnlyStore(MemoryObjectStore):
        def put(self, key, content, mime):
            if key in self.contents:
                raise FileExistsError('immutable object exists')
            super().put(key, content, mime)
            raise OSError('response lost after storage accepted bytes')
    objects = CreateOnlyStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'recover.csv', 4, 'immutable')['upload_id']
    # A retry must verify existing bytes and complete even when storage forbids overwrite.
    with pytest.raises(OSError, match='response lost'):
        uploads.part(thread, uid, 0, b'abcd')
    uploads.part(thread, uid, 0, b'abcd')
    resource = uploads.complete(thread, uid)
    assert b''.join(uploads.read(thread, resource['resource_id'])) == b'abcd'


def test_resource_projection_rebuilds_from_events_and_reads_one_part(postgres_thread_service):
    from dataclasses import replace
    from test_thread_postgres import _snapshot
    service, thread = postgres_thread_service
    service.create_thread(replace(_snapshot(thread), active_model_context=None, active_grid_page_id=None, minimum_protocol_version=2))
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    uid = uploads.begin(thread, 'data.csv', 8, 'projection')['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    uploads.part(thread, uid, 1, b'efgh')
    expected = uploads.status(thread, uid)
    assert set(uploads._state(thread, uid, part_index=1)['parts']) == {1}
    with service._connect() as connection:
        connection.execute('DELETE FROM capstone_resource_projection_cursors WHERE thread_id=%s', (thread,))
    assert ResourceUploads(service, uploads.objects).status(thread, uid) == expected


def test_resource_projection_skips_unrelated_payloads_but_advances_cursor(postgres_thread_service, monkeypatch):
    from capstone_agent import resource_projection
    from capstone_agent.thread_materials import _mutate, _write_event
    from test_thread_postgres import _snapshot
    service, thread = postgres_thread_service
    service.create_thread(_snapshot(thread))
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    uid = uploads.begin(thread, 'bounded.csv', 4, 'bounded')['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    uploads.complete(thread, uid)
    original_page = uploads.resource_page(thread)
    _mutate(service, thread, lambda snapshot, connection: _write_event(
        service, snapshot, 'runtime_event', {'text': 'x' * 4096}, connection))
    observed = []
    apply = resource_projection._apply
    def track(connection, thread_id, event):
        observed.append(event['event_type'])
        return apply(connection, thread_id, event)
    monkeypatch.setattr(resource_projection, '_apply', track)
    assert uploads.resource_page(thread) == original_page
    assert observed == []  # Unrelated payloads must not enter resource replay.
    with service._connect() as connection:
        cursor = connection.execute('SELECT event_seq FROM capstone_resource_projection_cursors WHERE thread_id=%s', (thread,)).fetchone()['event_seq']
    assert cursor == service.snapshot(thread).last_event_seq


def test_resource_projection_rolls_back_with_events(postgres_thread_service):
    from test_thread_postgres import _snapshot
    service, thread = postgres_thread_service
    service.create_thread(_snapshot(thread))
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    uid = uploads.begin(thread, 'rollback.csv', 4, 'rollback')['upload_id']
    original = uploads.status(thread, uid)
    from capstone_agent.thread_materials import _write_event
    with pytest.raises(RuntimeError, match='rollback'):
        with service._connect() as connection:
            connection.execute('SELECT thread_id FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread,))
            _write_event(service, service.snapshot(thread), 'resource_upload_cancelled', {'upload_id': uid, 'state': 'cancelled'}, connection)
            assert uploads._state(thread, uid, connection)['state'] == 'cancelled'
            raise RuntimeError('rollback')
    assert uploads.status(thread, uid) == original


def test_late_duplicate_part_acknowledges_already_published_bytes(chat_store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock
    service, thread = chat_store
    entered, release = Event(), Event()

    class DelayedDuplicate(MemoryObjectStore):
        calls = 0
        guard = Lock()

        def put(self, key, content, mime):
            with self.guard:
                self.calls += 1
                first = self.calls == 1
            if first:
                entered.set()
                assert release.wait(5)
            super().put(key, content, mime)

    objects = DelayedDuplicate()
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'duplicate.csv', 4, 'duplicate')['upload_id']
    with ThreadPoolExecutor(max_workers=1) as pool:
        delayed = pool.submit(uploads.part, thread, uid, 0, b'abcd')
        try:
            assert entered.wait(2)
            acknowledged = uploads.part(thread, uid, 0, b'abcd')
            resource = uploads.complete(thread, uid)
        finally:
            release.set()
        assert delayed.result(timeout=2) == acknowledged
    assert b''.join(uploads.read(thread, resource['resource_id'])) == b'abcd'
    assert len([e for e in uploads._events(thread) if e.event_type == 'resource_part_stored']) == 1


def test_cancel_does_not_wait_for_object_write_and_removes_late_bytes(chat_store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    service, thread = chat_store
    entered, release = Event(), Event()

    class SlowStore(MemoryObjectStore):
        def put(self, key, content, mime):
            entered.set()
            assert release.wait(5)
            super().put(key, content, mime)

    objects = SlowStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'slow.csv', 4, 'slow', True)['upload_id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(uploads.part, thread, uid, 0, b'abcd')
        try:
            assert entered.wait(2)
            cancelling = pool.submit(uploads.cancel, thread, uid)
            cancelling.result(timeout=1)
        finally:
            release.set()
        with pytest.raises(ValueError, match='closed|expired'):
            writing.result(timeout=2)
    assert uploads.status(thread, uid)['state'] == 'cancelled'
    assert not objects.contents


def test_draft_attachment_is_only_admitted_by_accepted_send(chat_store):
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command
    service, thread = chat_store
    objects = MemoryObjectStore()
    service._material_objects = objects
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'draft.csv', 4, 'draft', True)['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    resource = uploads.complete(thread, uid)
    assert uploads.resources(thread) == []
    assert uploads.resources(thread, True) == [resource]
    request = command(service, thread, 'send_message', 'unavailable', payload={
        'text': 'Inspect the attachment', 'attachment_refs': [resource['resource_id']]})
    assert service.submit_command(request).status == 'rejected'
    assert uploads.resources(thread) == []
    assert uploads.resources(thread, True) == [resource]
    service.set_native_executor(native_executor())
    request = command(service, thread, 'send_message', 'send', payload={
        'text': 'Inspect the attachment', 'attachment_refs': [resource['resource_id']]})
    receipt = service.submit_command(request)
    assert receipt.status == 'accepted'
    assert service.submit_command(request) == receipt
    assert uploads.resources(thread) == [resource]
    assert uploads.resources(thread, True) == []
    lease = service.claim_attempt('worker', 30, 'native')
    assert lease.submission['_resource_manifests'][0]['sha256'] == resource['sha256']
    assert lease.submission['_resource_manifests'][0]['resource_id'] == resource['resource_id']
    with pytest.raises(ValueError, match='cannot be cancelled'):
        uploads.cancel(thread, uid)


def test_draft_removal_excludes_context_and_preserves_other_uploads(chat_store):
    from capstone_agent.thread_materials import freeze_material_submission
    service, thread = chat_store
    objects = MemoryObjectStore()
    service._material_objects = objects
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'draft.csv', 4, 'draft', True)['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    resource = uploads.complete(thread, uid)
    submission, rejection = freeze_material_submission(service, service.snapshot(thread), {}, {})
    assert rejection is None
    assert not submission.get('_resource_manifests')
    uploads.cancel(thread, uid)
    assert uploads.resources(thread, True) == []
    assert not objects.contents
    _, rejection = freeze_material_submission(service, service.snapshot(thread), {'attachment_refs': [resource['resource_id']]}, {})
    assert rejection == 'attachment_unavailable'


def test_resume_retry_and_verified_publication(chat_store):
    service, thread = chat_store
    objects = MemoryObjectStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=100)
    upload = uploads.begin(thread, 'data.csv', 10, 'request-one')
    uid = upload['upload_id']
    assert uploads.begin(thread, 'data.csv', 10, 'request-one') == upload
    uploads.part(thread, uid, 0, b'abcd')
    uploads.part(thread, uid, 0, b'abcd')
    with pytest.raises(ValueError, match='conflict'):
        uploads.part(thread, uid, 0, b'xxxx')
    resumed = ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=100)
    assert resumed.status(thread, uid)['received_bytes'] == 4
    with pytest.raises(ValueError, match='incomplete'):
        resumed.complete(thread, uid)
    resumed.part(thread, uid, 1, b'efgh')
    resumed.part(thread, uid, 2, b'ij')
    resource = resumed.complete(thread, uid)
    assert resource['sha256'] == sha256(b'abcdefghij').hexdigest()
    assert resource['size_bytes'] == 10
    assert resumed.complete(thread, uid) == resource
    assert list(resumed.read(thread, resource['resource_id'], start=3, length=5)) == [b'd', b'efgh']
    assert 'object_key' not in str(resource)


def test_cancel_and_corruption_never_publish(chat_store):
    service, thread = chat_store
    objects = MemoryObjectStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=100)
    uid = uploads.begin(thread, 'data.csv', 4, 'cancel')['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    uploads.cancel(thread, uid)
    assert uploads.status(thread, uid)['state'] == 'cancelled'
    with pytest.raises(ValueError):
        uploads.complete(thread, uid)
    uid = uploads.begin(thread, 'data.csv', 4, 'corrupt')['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    for key in objects.contents:
        if uid in key:
            objects.contents[key] = b'xxxx'
    with pytest.raises(ValueError, match='integrity'):
        uploads.complete(thread, uid)


def test_rejects_invalid_metadata_and_part_sizes(chat_store):
    service, thread = chat_store
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4, max_file_bytes=100)
    for name, size in [('../escape', 4), ('data.csv', 101), ('data.csv', True)]:
        with pytest.raises(ValueError):
            uploads.begin(thread, name, size, 'bad')
    uid = uploads.begin(thread, 'data.csv', 6, 'valid')['upload_id']
    for index, data in [(0,b'abc'),(1,b'abcd'),(2,b'ab'),(-1,b'abcd')]:
        with pytest.raises(ValueError):
            uploads.part(thread, uid, index, data)


def test_http_chunk_bound_and_authorization(chat_store):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from capstone_agent.thread_resource_http import register_resource_routes
    service, thread = chat_store
    objects = MemoryObjectStore()
    app = FastAPI()
    def authorize(request):
        if request.headers.get('X-Test-Access') != 'allowed':
            raise HTTPException(403)
    register_resource_routes(app, service=service, objects=objects, authorize=authorize,
        uploads=ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=10**10))
    client = TestClient(app)
    base = f'/api/v1/threads/{thread}/resource-uploads'
    assert client.get(base).status_code == 403
    client.headers['X-Test-Access'] = 'allowed'
    assert client.get(base).json()['max_file_bytes'] > 1024**3
    uid = client.post(base, json={'file_name':'data.csv','size_bytes':4,'request_id':'http'}).json()['upload_id']
    assert client.put(f'{base}/{uid}/parts/0', content=b'abcde').status_code == 413
    assert client.put(f'{base}/{uid}/parts/0', content=b'abcd').status_code == 200
    original = client.post(f'{base}/{uid}/complete').json()
    assert original['sha256'] == sha256(b'abcd').hexdigest()
    replacement = client.post(base, json={
        'file_name': 'data.csv', 'size_bytes': 4, 'request_id': 'http-replacement',
        'resource_id': original['resource_id'], 'expected_version': 1,
    })
    assert replacement.status_code == 201
    uid = replacement.json()['upload_id']
    assert client.put(f'{base}/{uid}/parts/0', content=b'efgh').status_code == 200
    assert client.post(f'{base}/{uid}/complete').json()['version'] == 2
    path = f'/api/v1/threads/{thread}/resources/{original["resource_id"]}/content'
    assert client.get(path).content == b'abcd'
    assert client.get(path, params={'version': 2}).content == b'efgh'


def test_http_streams_complete_resource_bytes(chat_store):
    from urllib.parse import quote
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from capstone_agent.thread_resource_http import register_resource_routes
    service, thread = chat_store
    objects = MemoryObjectStore()
    app = FastAPI()

    def authorize(request):
        if request.headers.get('X-Test-Access') != 'allowed':
            raise HTTPException(403)

    uploads = ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=100)
    register_resource_routes(app, service=service, objects=objects, authorize=authorize, uploads=uploads)
    client = TestClient(app)
    name = '01-安装部署手册.pdf'
    data = '安装'.encode() + b'abcd'
    base = f'/api/v1/threads/{thread}/resource-uploads'
    client.headers['X-Test-Access'] = 'allowed'
    uid = client.post(base, json={'file_name': name, 'size_bytes': len(data), 'request_id': 'content', 'draft': True}).json()['upload_id']
    for index, start in enumerate(range(0, len(data), 4)):
        assert client.put(f'{base}/{uid}/parts/{index}', content=data[start:start+4]).status_code == 200
    resource = client.post(f'{base}/{uid}/complete').json()
    path = f'/api/v1/threads/{thread}/resources/{resource["resource_id"]}/content'
    denied = TestClient(app)
    assert denied.get(path).status_code == 403
    response = client.get(path)
    assert response.status_code == 200
    assert response.content == data
    assert response.headers['content-type'].startswith('application/octet-stream')
    assert response.headers['content-length'] == str(len(data))
    assert response.headers['content-disposition'] == "attachment; filename*=UTF-8''" + quote(name, safe='')
    assert client.get(f'/api/v1/threads/{thread}/resources/resource_{"ab"*16}/content').status_code == 409
    uploads.cancel(thread, uid)
    assert client.get(path).status_code == 409


def test_quota_expiry_and_storage_cleanup(chat_store, monkeypatch):
    service, thread = chat_store
    objects = MemoryObjectStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4, max_file_bytes=100,
        max_session_bytes=4, ttl_seconds=2)
    uid = uploads.begin(thread, 'a.csv', 4, 'first')['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    with pytest.raises(ValueError, match='quota'):
        uploads.begin(thread, 'b.csv', 1, 'second')
    expiry = uploads.status(thread, uid)['expires_at']
    monkeypatch.setattr('capstone_agent.thread_resources.time.time', lambda: expiry + 1)
    assert uploads.status(thread, uid)['state'] == 'expired'
    assert not objects.contents
    assert uploads.begin(thread, 'b.csv', 1, 'second')['state'] == 'uploading'


def test_write_before_ack_failure_remains_reclaimable(chat_store):
    service, thread = chat_store
    class FailingStore(MemoryObjectStore):
        def put(self, key, content, mime):
            super().put(key, content, mime)
            raise OSError('interrupted after writing bytes')
    objects = FailingStore()
    uploads = ResourceUploads(service, objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'a.csv', 4, 'interruption')['upload_id']
    with pytest.raises(OSError):
        uploads.part(thread, uid, 0, b'abcd')
    assert uploads.status(thread, uid)['received_bytes'] == 0
    assert objects.contents
    ResourceUploads(service, objects).cancel(thread, uid)
    assert not objects.contents


@pytest.mark.parametrize('bad_name', ['.', '..'])
def test_resource_upload_and_manifest_reject_dot_filenames(chat_store, bad_name):
    from hashlib import sha256
    from capstone_agent.resource_manifest import checked_resource
    service, thread = chat_store
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    with pytest.raises(ValueError, match='invalid upload metadata'):
        uploads.begin(thread, bad_name, 4, 'dot-upload')
    with pytest.raises(ValueError, match='invalid resource manifest'):
        checked_resource({
            'schema': 'capstone-resource/1',
            'resource_id': 'resource_' + 'a' * 32,
            'version': 1,
            'thread_id': 'thr_demo_39',
            'file_name': bad_name,
            'size_bytes': 4,
            'sha256': sha256(b'abcd').hexdigest(),
        })
