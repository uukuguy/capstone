from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest

from capstone_agent.gateway_retrieval_plan import ReadonlyArtifactStore
from test_p1_p2_capabilities import _PlanAccess, _PlanRegistry, _plan_tools, _start_server


def _write_process(args):
    root, value = args
    return ReadonlyArtifactStore(root, max_items=3, max_total_bytes=12).put(bytes([value]) * 4)


def test_restart_concurrent_quota_and_expiry(tmp_path):
    def write(i):
        store = ReadonlyArtifactStore(tmp_path, max_items=3, max_total_bytes=12)
        return store.put(bytes([i]) * 4)

    with ThreadPoolExecutor(max_workers=8) as workers:
        receipts = list(workers.map(write, range(8)))
    assert len(list(tmp_path.glob('*.blob'))) == 3
    assert sum(p.stat().st_size for p in tmp_path.glob('*.blob')) == 12
    active = next(r for r in receipts if (tmp_path / (r['artifact_id'] + '.blob')).exists())
    assert active['scope'] == 'temporary_gateway_result'
    assert active['expires_at'] > active['created_at']
    store = ReadonlyArtifactStore(tmp_path, max_items=3, max_total_bytes=12)
    assert len(store.get(active['artifact_id'])[0]) == 4
    metadata_path = tmp_path / (active['artifact_id'] + '.json')
    metadata = json.loads(metadata_path.read_text())
    metadata['expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    metadata_path.write_text(json.dumps(metadata))
    with pytest.raises(FileNotFoundError):
        store.get(active['artifact_id'])
    assert not (tmp_path / (active['artifact_id'] + '.blob')).exists()
    with ProcessPoolExecutor(max_workers=4) as workers:
        list(workers.map(_write_process, [(tmp_path, i) for i in range(8)]))
    assert len(list(tmp_path.glob('*.blob'))) == 3
    assert sum(p.stat().st_size for p in tmp_path.glob('*.blob')) == 12


def test_open_read_survives_eviction_without_blocking_writes(tmp_path):
    store = ReadonlyArtifactStore(tmp_path, max_items=1)
    first = store.put(b'first')
    with store.open_verified(first['artifact_id']) as (stream, *_):
        second = store.put(b'second')
        assert stream.read() == b'first'
    assert store.get(second['artifact_id'])[0] == b'second'
    with pytest.raises(FileNotFoundError):
        store.get(first['artifact_id'])


def test_integrity_and_stream_download(tmp_path):
    registry = _PlanRegistry({'demo': _PlanAccess('demo', _plan_tools(), lambda *_: {})})
    server, thread, origin = _start_server(tmp_path, registry=registry)
    try:
        store = ReadonlyArtifactStore(tmp_path / 'receipts' / 'readonly-artifacts')
        payload = b'a' * (1024 * 1024 + 17)
        receipt = store.put(payload)
        response = httpx.get(origin + receipt['download_path'],
                             headers={'Authorization': 'Bearer ctrl-secret'})
        assert response.status_code == 200
        assert response.content == payload
        assert response.headers['x-capstone-sha256'] == receipt['sha256']
        (store.root / (receipt['artifact_id'] + '.blob')).write_bytes(b'b' * len(payload))
        response = httpx.get(origin + receipt['download_path'],
                             headers={'Authorization': 'Bearer ctrl-secret'})
        assert response.status_code == 403
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
