from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
import zipfile

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from capstone_agent.thread_products import register_product_routes
from capstone_agent.thread_service import ThreadNotFound


class _FakeObjects:
    def __init__(self, blobs):
        self._blobs = blobs

    def get(self, key, limit):
        return self._blobs[key]


class _FakeEvent:
    def __init__(self, thread_id, seq, attempt_id, artifact_id, file_name, data, media='text/markdown'):
        self.thread_id = thread_id
        self.event_seq = seq
        self.attempt_id = attempt_id
        self.event_type = 'native_artifact_published'
        self.visibility = 'public'
        self.occurred_at = '2026-12-05T12:00:00Z'
        digest = sha256(data).hexdigest()
        self.payload = {
            'work_id': 'wrk_1',
            'artifact': {
                'thread_id': thread_id,
                'attempt_id': attempt_id,
                'producer_attempt_id': attempt_id,
                'work_id': 'wrk_1',
                'scope': 'instruction',
                'artifact_id': artifact_id,
                'file_name': file_name,
                'media_type': media,
                'size_bytes': len(data),
                'sha256': digest,
                'source_status': 'completed',
                'download_url': f'/api/v1/threads/{thread_id}/attempts/{attempt_id}/artifacts/{artifact_id}/content',
            },
        }


class _FakeService:
    def __init__(self, events, blobs):
        self._lock = True
        self._events = events
        self._blobs = blobs
        self._attempts = {}
        self._material_objects = None
        self._snapshot = SimpleNamespace(
            thread_id='thr_1',
            last_event_seq=len(events),
            active_model_context=None,
            deliveries=(),
        )

    def _check_thread(self, thread_id):
        if thread_id != 'thr_1':
            raise ThreadNotFound(thread_id)

    def snapshot(self, thread_id):
        self._check_thread(thread_id)
        return self._snapshot


def _client():
    data1 = b'# Report v2\n'
    data2 = b'col1,col2\n1,2\n'
    from capstone_agent.native_artifact_projection import artifact_object_key
    ev1 = _FakeEvent('thr_1', 1, 'att_1', 'art_1', '../evil/report.md', data1)
    ev2 = _FakeEvent('thr_1', 2, 'att_1', 'art_2', '../evil/report.md', data2, media='text/csv')
    blobs = {
        artifact_object_key(ev1.payload['artifact']): data1,
        artifact_object_key(ev2.payload['artifact']): data2,
    }
    svc = _FakeService([ev1, ev2], blobs)
    objs = _FakeObjects(blobs)
    app = FastAPI()

    def authorize(req):
        if req.headers.get('authorization') != 'Bearer ok':
            raise HTTPException(401, 'unauthorized')

    register_product_routes(app, service=svc, objects=objs, executor_provider=lambda: None, authorize=authorize)
    return TestClient(app), svc, blobs, artifact_object_key(ev1.payload['artifact'])


def test_bundle_auth_bounds_and_zip_sanitization(monkeypatch):
    client, svc, blobs, key1 = _client()
    from capstone_agent import native_artifact_projection, thread_products
    monkeypatch.setattr(
        native_artifact_projection,
        'read_native_artifact',
        lambda s, ex, tid, aid, art_id, objects=None: (
            None,
            svc._blobs[native_artifact_projection.artifact_object_key(
                next(e.payload['artifact'] for e in svc._events if e.payload['artifact']['artifact_id'] == art_id)
            )],
        ),
    )

    index_resp = client.get('/api/v1/threads/thr_1/product-index', headers={'authorization': 'Bearer ok'})
    assert index_resp.status_code == 200
    refs = [p['ref'] for p in index_resp.json()['products']]
    assert len(refs) == 2

    # Unauthenticated rejected
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        json={'schema': 'capstone-product-bundle-request/1', 'refs': refs},
    ).status_code == 401

    # Unknown thread rejected
    assert client.post(
        '/api/v1/threads/thr_unknown/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [{**refs[0], 'thread_id': 'thr_unknown'}]},
    ).status_code == 404

    # Valid bundle downloads clean deduplicated sanitized ZIP
    resp = client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'bundle_name': '../bad/name', 'refs': refs},
    )
    assert resp.status_code == 200
    assert resp.headers['content-type'] == 'application/zip'
    assert resp.headers['x-content-type-options'] == 'nosniff'
    with zipfile.ZipFile(BytesIO(resp.content)) as zf:
        names = sorted(zf.namelist())
        assert names == ['report (2).md', 'report.md']
        # product-index returns newest-first (ev2 first, ev1 second)
        assert zf.read('report.md') == b'col1,col2\n1,2\n'
        assert zf.read('report (2).md') == b'# Report v2\n'

    # Disallowed origin rejected
    bad_ref = {**refs[0], 'origin': 'process_record', 'scope': 'instruction'}
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [bad_ref]},
    ).status_code == 422

    # Cross-thread rejected
    foreign_ref = {**refs[0], 'thread_id': 'thr_other'}
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [foreign_ref]},
    ).status_code == 422

    # > 50 refs rejected
    too_many = [{**refs[0], 'product_id': f'product_{i:032d}'} for i in range(51)]
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': too_many},
    ).status_code == 422

    # > MAX_BUNDLE_BYTES rejected
    with monkeypatch.context() as mp:
        mp.setattr(thread_products, 'MAX_BUNDLE_BYTES', 10)
        assert client.post(
            '/api/v1/threads/thr_1/products/bundle',
            headers={'authorization': 'Bearer ok'},
            json={'schema': 'capstone-product-bundle-request/1', 'refs': refs},
        ).status_code == 422

    # SHA-256 tamper rejected (key1 backs ev1 == refs[1])
    blobs[key1] = b'# Tampered!\n'
    assert client.post(
        '/api/v1/threads/thr_1/products/bundle',
        headers={'authorization': 'Bearer ok'},
        json={'schema': 'capstone-product-bundle-request/1', 'refs': [refs[1]]},
    ).status_code == 422
