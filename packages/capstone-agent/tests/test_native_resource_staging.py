from hashlib import sha256
import base64
import pytest

from capstone_agent.native_resource_staging import NativeResourceStaging, CHUNK_BYTES


def manifest(data):
    return {'schema':'capstone-resource/1','thread_id':'thr_test','resource_id':'resource_'+'a'*32,
        'version':1,'file_name':'data.csv','size_bytes':len(data),'sha256':sha256(data).hexdigest()}


@pytest.mark.parametrize('bad_completion', [False, True])
def test_delivery_callback_requires_exact_completion(tmp_path, monkeypatch, bad_completion):
    import time
    from unittest.mock import Mock
    from capstone_agent import native_resource_staging
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.request_intent import NodeControl
    data = b'original bytes'
    resource = manifest(data)
    store = NativeResourceStaging(tmp_path)
    monkeypatch.setattr(native_resource_staging, 'limits', Mock(upload_chunk_bytes=5))
    executor = HttpGeneralPiExecutor('http://localhost:1', identity={'engine': 'fixture'}, capability={})
    delivered = []
    def reader(_):
        yield data
    reader.record_delivery = lambda task, value: delivered.append((task, value))
    def call(method, path, *, document, **kwargs):
        result = store.control(document)
        return {} if bad_completion and document['operation'] == 'complete' else result
    monkeypatch.setattr(executor, '_call', call)
    if bad_completion:
        with pytest.raises(ValueError, match='completion receipt mismatch'):
            executor.stage_resources('task', [resource], reader, NodeControl(lambda: None, time.monotonic()+2))
        assert delivered == []
    else:
        executor.stage_resources('task', [resource], reader, NodeControl(lambda: None, time.monotonic()+2))
        assert delivered == [('task', resource)]
        assert store.source('task', resource).read_bytes() == data


@pytest.mark.parametrize('indices', [[True], [-1], [2], [0, 0], ['1']])
def test_invalid_resume_indices_fail_before_resource_read(monkeypatch, indices):
    import time
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.request_intent import NodeControl

    resource = manifest(b'ab')
    executor = HttpGeneralPiExecutor('http://localhost:1', identity={'engine': 'fixture'}, capability={})
    receipt = {'resource_id': resource['resource_id'], 'chunk_bytes': 1, 'received_parts': indices}
    monkeypatch.setattr(executor, '_call', lambda *args, **kwargs: receipt)
    with pytest.raises(ValueError, match='staging parts are invalid'):
        executor.stage_resources('task', [resource], lambda _: pytest.fail('unexpected resource read'),
                                 NodeControl(lambda: None, time.monotonic() + 2))


def test_delivery_persistence_failure_is_fatal(tmp_path, monkeypatch):
    import time
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.request_intent import NodeControl
    resource = manifest(b'x')
    store = NativeResourceStaging(tmp_path)
    executor = HttpGeneralPiExecutor('http://localhost:1', identity={'engine': 'fixture'}, capability={})
    def reader(_):
        yield b'x'
    def reject(*_):
        raise OSError('ledger unavailable')
    reader.record_delivery = reject
    monkeypatch.setattr(executor, '_call', lambda method, path, *, document, **kw: store.control(document))
    with pytest.raises(RuntimeError, match='receipt persistence failed'):
        executor.stage_resources('task', [resource], reader, NodeControl(lambda: None, time.monotonic()+2))


def test_resource_stage_restart_exact_identity_and_readonly_source(tmp_path, monkeypatch):
    data = b'x' * CHUNK_BYTES + b'end'
    resource = manifest(data)
    request = {'task_id':'pi-test','resource':resource}
    store = NativeResourceStaging(tmp_path)
    assert store.control({**request,'operation':'status'})['received_parts'] == []
    store.control({**request,'operation':'part','index':0,'content_base64':base64.b64encode(data[:CHUNK_BYTES]).decode()})
    store = NativeResourceStaging(tmp_path)
    from unittest.mock import Mock
    from capstone_agent import native_resource_staging
    monkeypatch.setattr(native_resource_staging, 'limits', Mock(upload_chunk_bytes=1024))
    receipt = store.control({**request,'operation':'status'})
    assert receipt['received_parts'] == [0]
    assert receipt['chunk_bytes'] == CHUNK_BYTES
    with pytest.raises(ValueError, match='incomplete'):
        store.control({**request,'operation':'complete'})
    store.control({**request,'operation':'part','index':1,'content_base64':base64.b64encode(b'end').decode()})
    assert store.control({**request,'operation':'complete'})['sha256'] == resource['sha256']
    assert store.source('pi-test',resource).read_bytes() == data
    assert not list(tmp_path.rglob('*.part'))
    with pytest.raises(ValueError, match='identity changed'):
        store.control({**request,'resource':{**resource,'thread_id':'thr_other'},'operation':'status'})
    with pytest.raises(ValueError, match='unavailable'):
        store.source('pi-other',resource)


def test_staging_rejects_wrong_bytes_and_paths(tmp_path):
    resource = manifest(b'abcd')
    store=NativeResourceStaging(tmp_path)
    request={'task_id':'pi-test','resource':resource}
    with pytest.raises(ValueError):
        store.control({**request,'task_id':'../escape','operation':'status'})
    store.control({**request,'operation':'part','index':0,'content_base64':base64.b64encode(b'xxxx').decode()})
    with pytest.raises(ValueError,match='digest'):
        store.control({**request,'operation':'complete'})
    with pytest.raises(ValueError,match='changed'):
        store.control({**request,'operation':'part','index':0,'content_base64':base64.b64encode(b'abcd').decode()})


def test_capacity_reserves_incomplete_files_and_cleanup_releases_it(tmp_path):
    store = NativeResourceStaging(tmp_path, max_storage_bytes=12)
    request = {'task_id': 'first', 'resource': manifest(b'abcd'), 'operation': 'status'}
    store.control(request)
    with pytest.raises(ValueError, match='capacity'):
        store.control({**request, 'task_id': 'second'})
    store.remove('first')
    assert store.control({**request, 'task_id': 'second'})['received_parts'] == []


def test_expiry_keeps_active_task_and_recent_transfer(tmp_path):
    import os
    import time
    store = NativeResourceStaging(tmp_path, retention_seconds=10)
    for task in ('active', 'old', 'recent'):
        store.control({'task_id': task, 'resource': manifest(b'abcd'), 'operation': 'status'})
    for task in ('active', 'old'):
        os.utime(tmp_path / task, (time.time() - 20,) * 2)
    store.sweep({'active'})
    assert (tmp_path / 'active').is_dir()
    assert (tmp_path / 'recent').is_dir()
    assert not (tmp_path / 'old').exists()


def test_resource_bytes_do_not_consume_receipt_quota(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    host = GeneralPiHost(root=tmp_path, identity={}, run_task=lambda *_: None, max_storage_bytes=1024)
    data = b'a' * 2048
    request = {'task_id': 'task', 'resource': manifest(data)}
    host.resource_staging.control({**request, 'operation': 'part', 'index': 0,
                                  'content_base64': base64.b64encode(data).decode()})
    host.storage.save({'task_id': 'task'}, None)
    assert host.storage.load('task') is not None


def test_host_restart_removes_orphan_execution_copy_but_retains_upload(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    host = GeneralPiHost(root=tmp_path, identity={}, run_task=lambda *_: None)
    request = {'task_id': 'task', 'resource': manifest(b'abcd'), 'operation': 'status'}
    host.resource_staging.control(request)
    orphan = tmp_path / 'inputs' / 'task'
    orphan.mkdir()
    (orphan / 'source.csv').write_text('abandoned execution copy')
    restarted = GeneralPiHost(root=tmp_path, identity={}, run_task=lambda *_: None)
    assert not orphan.exists()
    assert (restarted.resource_staging.root / 'task').is_dir()


def test_default_receipt_capacity_supports_multiple_research_sessions(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost
    host = GeneralPiHost(root=tmp_path, identity={}, run_task=lambda *_: None)
    with (host.storage.root / 'observations' / 'prior.json').open('wb') as f:
        f.truncate(65 * 1024**2)
    host.storage.save({'task_id': 'next'}, None)
    assert host.storage.load('next') is not None


@pytest.mark.parametrize('interrupted_operation', ['status', 'part', 'complete'])
def test_staging_retries_same_request_after_confirmed_write_timeout(tmp_path, monkeypatch, interrupted_operation):
    import time
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor, PiTransportTimeout
    from capstone_agent.request_intent import NodeControl
    data = b'real saved bytes'; resource = manifest(data)
    store = NativeResourceStaging(tmp_path)
    executor = HttpGeneralPiExecutor('http://localhost:1', identity={'engine':'fixture'}, capability={})
    calls = []; events = []; interrupted = False
    def call(method, path, *, document, **kwargs):
        nonlocal interrupted
        calls.append(document.copy())
        result = store.control(document)
        if document['operation'] == interrupted_operation and not interrupted:
            interrupted = True
            error = PiTransportTimeout('Pi transport deadline expired; task state is unknown')
            error.transport_phase = 'ReadTimeout'
            raise error
        return result
    monkeypatch.setattr(executor, '_call', call)
    executor.stage_resources_with_events('task', [resource], lambda _: iter([data]),
        NodeControl(lambda: None, time.monotonic()+2), events.append)
    assert store.source('task', resource).read_bytes() == data
    repeated = [d for d in calls if d['operation'] == interrupted_operation]
    assert len(repeated) == 2 and repeated[0] == repeated[1]
    assert [e['type'] for e in events] == ['transport_interrupted', 'transport_restored']
    assert events[0]['operation'] == 'resource_' + interrupted_operation


def test_staging_permanent_rejection_is_not_retried_and_cancel_interrupts_wait(tmp_path, monkeypatch):
    import time
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor, PiTransportTimeout, PiHTTPFailure
    from capstone_agent.request_intent import NodeControl
    executor = HttpGeneralPiExecutor('http://localhost:1', identity={'engine':'fixture'}, capability={})
    calls = []
    def reject(*args, **kwargs):
        calls.append(1); raise PiHTTPFailure(400, 'invalid_task')
    monkeypatch.setattr(executor, '_call', reject)
    with pytest.raises(PiHTTPFailure):
        executor.stage_resources_with_events('task', [manifest(b'x')], lambda _: iter([b'x']),
            NodeControl(lambda: None, time.monotonic()+2), lambda _: None)
    assert len(calls) == 1
    def timeout(*args, **kwargs):
        raise PiTransportTimeout('Pi transport deadline expired; task state is unknown')
    monkeypatch.setattr(executor, '_call', timeout)
    stopped = False
    def event(_):
        nonlocal stopped
        stopped = True
    def check():
        if stopped: raise InterruptedError('user cancelled')
    with pytest.raises(InterruptedError):
        executor.stage_resources_with_events('task', [manifest(b'x')], lambda _: iter([b'x']),
            NodeControl(check, time.monotonic()+2), event)


def test_actual_http_slow_completed_write_recovers_without_starting_a_model(tmp_path, monkeypatch):
    import threading
    import time
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.request_intent import NodeControl
    host = GeneralPiHost(root=tmp_path / 'host', identity={'engine':'fixture'},
        run_task=lambda *_: pytest.fail('staging must not start a model'))
    original_control = host.resource_staging.control
    completed = 0
    def control(value):
        nonlocal completed
        result = original_control(value)
        if value['operation'] == 'complete':
            completed += 1
            if completed == 1: time.sleep(.12)
        return result
    monkeypatch.setattr(host.resource_staging, 'control', control)
    server = make_server(host, control_token='fixture-private', address=('127.0.0.1',0))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        executor = HttpGeneralPiExecutor(f'http://127.0.0.1:{server.server_port}',
            identity=host.identity, capability=host.capability, control_token='fixture-private')
        original_call = executor._call
        def short_window(*args, **kwargs):
            kwargs['timeout'] = .04 if kwargs['document']['operation'] == 'complete' else 2
            return original_call(*args, **kwargs)
        monkeypatch.setattr(executor, '_call', short_window)
        events = []; data=b'saved once, recovered after reply timeout'
        executor.stage_resources_with_events('task', [manifest(data)], lambda _: iter([data]),
            NodeControl(lambda:None,time.monotonic()+3),events.append)
        assert completed == 2
        assert host.resource_staging.source('task',manifest(data)).read_bytes() == data
        assert events[0]['transport_phase'] == 'ReadTimeout'
        assert events[-1]['type'] == 'transport_restored'
        assert host._tasks == {}
    finally:
        server.shutdown();server.server_close();thread.join(2)


def test_staging_hard_task_deadline_retains_safe_operation(tmp_path, monkeypatch):
    import time
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor, PiTransportTimeout
    from capstone_agent.request_intent import NodeControl
    executor = HttpGeneralPiExecutor('http://localhost:1',identity={'engine':'fixture'},capability={})
    def interrupted(*args,**kwargs):
        raise PiTransportTimeout('Pi transport deadline expired; task state is unknown')
    monkeypatch.setattr(executor,'_call',interrupted)
    with pytest.raises(PiTransportTimeout) as caught:
        executor.stage_resources_with_events('task',[manifest(b'x')],lambda _:iter([b'x']),
            NodeControl(lambda:None,time.monotonic()+.06),lambda _:None)
    assert caught.value.diagnostic == {'operation':'resource_status','transport_phase':'task_deadline'}


def test_debug_staging_soft_window_retries_until_hard_deadline(monkeypatch):
    from capstone_agent.application_capacity import initialize_capacity,current_capacity
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor,PiTransportTimeout
    from capstone_agent.request_intent import NodeControl
    original=current_capacity();clock=[0.];calls=[];events=[]
    executor=HttpGeneralPiExecutor('http://localhost:1',identity={'engine':'fixture'},capability={})
    def interrupted(*args,**kwargs):
        calls.append(1);clock[0]+=2.1
        raise PiTransportTimeout('Pi transport deadline expired; task state is unknown')
    try:
        initialize_capacity({'native_staging_wait_seconds':1},mode='debug')
        monkeypatch.setattr('capstone_agent.pi_delegation.time.monotonic',lambda:clock[0])
        monkeypatch.setattr('capstone_agent.pi_delegation.time.sleep',lambda seconds:clock.__setitem__(0,clock[0]+seconds))
        monkeypatch.setattr(executor,'_call',interrupted)
        with pytest.raises(PiTransportTimeout) as caught:
            executor.stage_resources_with_events('task',[manifest(b'x')],lambda _:iter([b'x']),
                NodeControl(lambda:None,10),events.append)
        assert len(calls)>1
        assert events[0]['type']=='transport_interrupted'
        assert caught.value.diagnostic == {'operation':'resource_status','transport_phase':'task_deadline'}
    finally:initialize_capacity(original)


def test_debug_server_request_inactivity_returns_timeout_without_model(tmp_path):
    import socket,threading,json
    from capstone_agent.application_capacity import initialize_capacity,current_capacity
    from capstone_agent.general_pi_server import GeneralPiHost,make_server
    previous=current_capacity()
    server=None
    try:
        initialize_capacity({'native_server_wait_seconds':1},mode='debug')
        host=GeneralPiHost(root=tmp_path/'host',identity={'engine':'fixture'},run_task=lambda *_:pytest.fail('No model'))
        server=make_server(host,control_token='fixture',address=('127.0.0.1',0))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        with socket.create_connection(server.server_address,timeout=3) as client:
            client.sendall(b'POST /tasks HTTP/1.0\r\nAuthorization: Bearer fixture\r\nContent-Length: 100\r\n\r\n{')
            data=b''
            while chunk:=client.recv(4096):data+=chunk
        headers,body=data.split(b'\r\n\r\n',1)
        assert b'408' in headers
        assert json.loads(body)=={'error':'request_timeout'}
        assert host._tasks=={}
    finally:
        if server:server.shutdown();server.server_close()
        initialize_capacity(previous)


@pytest.mark.parametrize('legacy_indices,expected_chunk,received', [
    ([0], 4, [0]), ([1, 2], 4, [1, 2]), ([2], 3, []),
])
def test_legacy_partial_resume(tmp_path, monkeypatch, legacy_indices, expected_chunk, received):
    from types import SimpleNamespace
    from capstone_agent import native_resource_staging

    data = b'0123456789'
    resource = manifest(data)
    store = NativeResourceStaging(tmp_path)
    request = {'task_id': 'legacy', 'resource': resource}
    monkeypatch.setattr(native_resource_staging, 'limits', SimpleNamespace(upload_chunk_bytes=4))
    for index in legacy_indices:
        part = data[index * 4:(index + 1) * 4]
        store.control({**request, 'operation': 'part', 'index': index,
                       'content_base64': base64.b64encode(part).decode()})
    directory = tmp_path / 'legacy' / resource['resource_id']
    (directory / 'chunk-bytes').unlink()
    monkeypatch.setattr(native_resource_staging, 'limits', SimpleNamespace(upload_chunk_bytes=3))
    receipt = store.control({**request, 'operation': 'status'})
    assert receipt['chunk_bytes'] == expected_chunk
    assert receipt['received_parts'] == received
    for index, start in enumerate(range(0, len(data), expected_chunk)):
        if index not in received:
            part = data[start:start + expected_chunk]
            store.control({**request, 'operation': 'part', 'index': index,
                           'content_base64': base64.b64encode(part).decode()})
    store.control({**request, 'operation': 'complete'})
    assert store.source('legacy', resource).read_bytes() == data
    assert not list(directory.glob('*.legacy'))


def test_part_receipt_checks_only_requested_part(tmp_path, monkeypatch):
    from pathlib import Path
    data = b'test'
    store = NativeResourceStaging(tmp_path)
    request = {'task_id': 'task', 'resource': manifest(data)}
    store.control({**request, 'operation': 'status'})
    original = Path.glob
    def reject_parts_scan(path, pattern):
        assert pattern != '*.part'
        return original(path, pattern)
    monkeypatch.setattr(Path, 'glob', reject_parts_scan)
    part = {**request, 'operation': 'part', 'index': 0,
            'content_base64': base64.b64encode(data).decode()}
    assert store.control(part)['size_bytes'] == len(data)
    assert store.control(part)['sha256'] == sha256(data).hexdigest()


def test_unrelated_task_can_stage_during_assembly(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from threading import Event

    store = NativeResourceStaging(tmp_path)
    resource = manifest(b'x')
    first = {'task_id': 'first', 'resource': resource}
    store.control({**first, 'operation': 'part', 'index': 0, 'content_base64': 'eA=='})
    assembling, release = Event(), Event()
    read = Path.read_bytes
    def wait_for_release(path):
        if path.suffix == '.part':
            assembling.set()
            assert release.wait(5)
        return read(path)
    monkeypatch.setattr(Path, 'read_bytes', wait_for_release)
    with ThreadPoolExecutor(max_workers=2) as pool:
        complete = pool.submit(store.control, {**first, 'operation': 'complete'})
        try:
            assert assembling.wait(2)
            other = pool.submit(store.control, {**first, 'task_id': 'second', 'operation': 'status'})
            assert other.result(timeout=2)['received_parts'] == []
        finally:
            release.set()
        assert complete.result()['sha256'] == resource['sha256']


def test_completion_retry_reuses_assembly_after_ready_publication_interruption(tmp_path, monkeypatch):
    from pathlib import Path

    store = NativeResourceStaging(tmp_path)
    resource = manifest(b'x')
    request = {'task_id': 'publication', 'resource': resource}
    store.control({**request, 'operation': 'part', 'index': 0, 'content_base64': 'eA=='})
    directory = tmp_path / 'publication' / resource['resource_id']
    replace = Path.replace
    def interrupt_marker(path, destination):
        if destination == directory / 'ready':
            raise OSError('publication interrupted')
        return replace(path, destination)
    with monkeypatch.context() as scoped:
        scoped.setattr(Path, 'replace', interrupt_marker)
        with pytest.raises(OSError, match='publication interrupted'):
            store.control({**request, 'operation': 'complete'})
    assert not (directory / 'ready').exists()
    inode = (directory / 'content').stat().st_ino
    resumed = NativeResourceStaging(tmp_path)
    assert resumed.control({**request, 'operation': 'complete'})['sha256'] == resource['sha256']
    assert resumed.source('publication', resource).stat().st_ino == inode
    assert resumed.source('publication', resource).read_bytes() == b'x'
    assert not list(directory.glob('*.part'))


def test_completion_retry_reclaims_parts_after_interrupted_cleanup(tmp_path, monkeypatch):
    from pathlib import Path

    store = NativeResourceStaging(tmp_path)
    resource = manifest(b'x')
    request = {'task_id': 'cleanup', 'resource': resource}
    store.control({**request, 'operation': 'part', 'index': 0, 'content_base64': 'eA=='})
    unlink = Path.unlink
    def interrupted(path, *args, **kwargs):
        if path.suffix == '.part':
            raise OSError('cleanup interrupted')
        return unlink(path, *args, **kwargs)
    with monkeypatch.context() as scoped:
        scoped.setattr(Path, 'unlink', interrupted)
        with pytest.raises(OSError, match='cleanup interrupted'):
            store.control({**request, 'operation': 'complete'})
    assert list(tmp_path.rglob('*.part'))
    resumed = NativeResourceStaging(tmp_path)
    assert resumed.control({**request, 'operation': 'complete'})['sha256'] == resource['sha256']
    assert resumed.source('cleanup', resource).read_bytes() == b'x'
    assert not list(tmp_path.rglob('*.part'))
