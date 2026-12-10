from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import uvicorn

from capstone_agent.business_context import BusinessContext
from capstone_agent.catalog import build_catalog
from capstone_agent.general_pi_server import GeneralPiHost, NativeTaskRunner, make_server
from capstone_agent.host_api import create_host_app
from capstone_agent.native_hosted_worker import native_runtime_factory
from capstone_agent.native_task_context import POLICY_TEXT
from capstone_agent.pi_delegation import PiTaskRequest
from capstone_agent.session import WorkerRegistry
from capstone_agent.thread_service import PostgresThreadService, _published_application_catalog
from capstone_agent.thread_worker import run_pending_attempt
from capstone_agent.worker_wake import create_wake_app
from test_unscoped_research_intent import failed_detail, governed_executor, open_store, submit


def _make_external_catalog() -> dict[str, object]:
    return {
        'schema': 'capstone-thread-catalog/1',
        'models': [],
        'available_families': ['external_pack'],
        'profiles': [
            {
                'profile_id': 'ext-pack',
                'profile_version': '0.1.0',
                'display_name': 'External Pack',
                'implementation_families': ['external_pack'],
                'requires_model': False,
            }
        ],
    }


def test_build_catalog_empty_registry_skips_pypsa_file(tmp_path: Path) -> None:
    catalog = build_catalog(WorkerRegistry(()), tmp_path)
    assert catalog == {'schema': 'capstone-catalog/1.0', 'applications': []}


def test_thread_service_and_host_app_register_external_model_free_catalog(tmp_path: Path) -> None:
    assert hasattr(PostgresThreadService, 'set_application_catalog')

    executor = governed_executor()
    store = open_store(executor)
    catalog_doc = _make_external_catalog()
    app = create_host_app(
        object(),
        WorkerRegistry(()),
        operator_token='test-operator-token',
        allowed_hosts={'127.0.0.1', 'localhost', 'testserver'},
        allowed_origins={'http://localhost:5178'},
        thread_service=store,
        application_catalog=catalog_doc,
        repo_root=tmp_path,
    )
    assert app is not None
    assert _published_application_catalog(store) == catalog_doc

    submit(store)
    result = run_pending_attempt(
        store,
        native_runtime_factory(executor),
        worker_id='native',
        implementation_family='native',
    )
    assert result.status == 'completed', failed_detail(store)
    request = executor.requests[0]
    assert request.to_document()['schema'] == 'capstone-pi-task/2'
    assert request.to_document()['domain_tools'] == {
        'schema': 'capstone-domain-tool-grant/1',
        'profiles': [
            {
                'profile_id': 'ext-pack',
                'profile_version': '0.1.0',
                'implementation_family': 'external_pack',
            }
        ],
    }


def test_general_pi_server_loads_and_relays_external_domain_pack_with_thread_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    invoked: list[dict] = []
    tool_schema = {
        'description': 'Execute a deterministic external check',
        'inputSchema': {
            'type': 'object',
            'properties': {'dataset': {'type': 'string'}},
            'required': ['dataset'],
        },
    }
    tool_hash = hashlib.sha256(json.dumps(tool_schema, sort_keys=True).encode()).hexdigest()

    class ExternalPack:
        def catalog(self, profile_id: str, profile_version: str) -> dict:
            if (profile_id, profile_version) != ('ext-pack', '0.1.0'):
                raise KeyError(profile_id)
            return {
                'schema': 'capstone-domain-tool-catalog/1',
                'profile_id': 'ext-pack',
                'profile_version': '0.1.0',
                'implementation_family': 'external_pack',
                'tools': {'ext_analyze': tool_schema},
                'tool_hashes': {'ext_analyze': tool_hash},
            }

        def invoke(self, body: dict) -> dict:
            invoked.append(body)
            return {
                'ok': True,
                'result': {'checked': body['arguments']['dataset'], 'thread_context': body.get('thread_context')},
                'model_guidance': 'Quote the checked dataset field.',
            }

    wake_app = create_wake_app(
        threading.Event(),
        'hosted-secret',
        implementation_family='external_pack',
        domain_tools=ExternalPack(),
    )
    import socket

    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    pack_origin = f'http://127.0.0.1:{sock.getsockname()[1]}'
    pack_server = uvicorn.Server(uvicorn.Config(wake_app, log_level='error', access_log=False))
    pack_thread = threading.Thread(target=pack_server.run, kwargs={'sockets': [sock]}, daemon=True)
    pack_thread.start()

    import capstone_agent.general_pi_server as pi_server_module

    monkeypatch.setenv('CAPSTONE_OPERATOR_TOKEN', 'hosted-secret')
    monkeypatch.setenv('CAPSTONE_DOMAIN_TOOL_ORIGINS', f'external_pack={pack_origin}')
    monkeypatch.setenv('CAPSTONE_GENERAL_PI_INSECURE_LOCAL', '1')
    monkeypatch.setattr(pi_server_module.os, 'geteuid', lambda: 0)

    captured_sdk: list[dict] = []
    relay_responses: list[dict] = []
    spoof_statuses: list[int] = []

    class CapturedConfig(Exception):
        pass

    import capstone_agent.general_pi_server as pi_server_module

    monkeypatch.setenv('CAPSTONE_GENERAL_PI_INSECURE_LOCAL', '1')
    monkeypatch.setattr(pi_server_module.os, 'geteuid', lambda: 0)
    root = tmp_path / 'pi_root'
    (root / 'receipts').mkdir(parents=True)
    runner = NativeTaskRunner(
        root=root,
        config_root=tmp_path,
        command=('node', '/opt/pi/dist/cli.js'),
        model='fixture',
        relay_origin='http://127.0.0.1:8790',
    )
    settings_path = Path(__file__).resolve().parents[3] / 'configs/runtime/general-pi/settings.json'
    runner.resources = SimpleNamespace(
        profiles={'direct_pi': SimpleNamespace(revision='test')},
        task_config=lambda *args, **kwargs: {'settings': json.loads(settings_path.read_text()), 'mcp': None},
    )

    task_id = 'pi-ext-1'
    host = GeneralPiHost(root=root, identity={'engine': 'pi', 'model': 'fixture'}, run_task=runner)
    relay_server = make_server(host, control_token='ctrl-secret', address=('127.0.0.1', 0), runner=runner)
    relay_port = relay_server.server_address[1]
    runner.relay_origin = f'http://127.0.0.1:{relay_port}'
    relay_thread = threading.Thread(target=relay_server.serve_forever, daemon=True)
    relay_thread.start()

    def fake_native_pi_launch(*_args, **kwargs):
        sdk_config = kwargs['sdk_config']
        captured_sdk.append(sdk_config)
        relay_url = sdk_config['domainTools']['url']
        relay_token = kwargs['relay_token']
        req = Request(
            relay_url,
            data=json.dumps({'call_id': 'c1', 'name': 'ext_analyze', 'arguments': {'dataset': 'sample-1'}}).encode(),
            method='POST',
            headers={'Authorization': f'Bearer {relay_token}', 'Content-Type': 'application/json'},
        )
        with urlopen(req, timeout=5) as resp:
            relay_responses.append(json.loads(resp.read().decode()))
        spoof_req = Request(
            relay_url,
            data=json.dumps({
                'call_id': 'c2',
                'name': 'ext_analyze',
                'arguments': {'dataset': 'sample-1'},
                'thread_context': {'thread_id': 'spoofed'},
            }).encode(),
            method='POST',
            headers={'Authorization': f'Bearer {relay_token}', 'Content-Type': 'application/json'},
        )
        try:
            urlopen(spoof_req, timeout=5)
        except HTTPError as err:
            spoof_statuses.append(err.code)
        raise CapturedConfig()

    monkeypatch.setattr(pi_server_module, 'native_pi_launch', fake_native_pi_launch)

    try:
        for _ in range(100):
            if pack_server.started:
                break
            threading.Event().wait(0.01)
        assert pack_server.started

        request = PiTaskRequest(
            task_id,
            'att_ext_1',
            'direct',
            'Run external domain check',
            (),
            (),
            {'engine': 'pi'},
            60,
            business_context=BusinessContext.empty('thr_ext_99', 0),
            managed_workspace='enterprise',
            resource_profile={'profile_id': 'direct_pi', 'revision': 'test'},
            input={'kind': 'text', 'text': 'Run external domain check'},
            native_context={
                'policy': {
                    'schema': 'capstone-conversation-policy/1',
                    'system_policy': POLICY_TEXT,
                    'allowed_tools': ['bash'],
                    'external_lookup_enabled': False,
                },
                'selected_task_records': [],
                'selected_task_source': None,
                'records_truncated': False,
            },
            domain_tools={
                'schema': 'capstone-domain-tool-grant/1',
                'profiles': [{
                    'profile_id': 'ext-pack',
                    'profile_version': '0.1.0',
                    'implementation_family': 'external_pack',
                }],
            },
        )
        with pytest.raises(CapturedConfig):
            runner(request, lambda: False, lambda _: None)

        assert len(captured_sdk) == 1
        sdk_cfg = captured_sdk[0]
        assert 'ext_analyze' in sdk_cfg['domainTools']['catalog']['tools']
        published_ctx = next(f['content'] for f in sdk_cfg['contextFiles'] if f['path'] == 'published-domain-tools')
        assert 'voltages, losses' not in published_ctx
        assert 'authoritative domain metrics, compliance verdicts' in published_ctx

        assert len(relay_responses) == 1
        assert relay_responses[0]['is_error'] is False
        assert json.loads(relay_responses[0]['result_json']) == {
            'checked': 'sample-1',
            'thread_context': {'thread_id': 'thr_ext_99', 'workspace_name': 'enterprise'},
        }
        assert spoof_statuses == [400]
        assert invoked[-1]['thread_context'] == {'thread_id': 'thr_ext_99', 'workspace_name': 'enterprise'}

        # Cleaned up in finally block
        assert task_id not in runner.task_domain_routes
        assert task_id not in runner.task_thread_context
    finally:
        relay_server.shutdown()
        relay_server.server_close()
        relay_thread.join(2)
        pack_server.should_exit = True
        pack_thread.join(2)
        sock.close()


def test_domain_files_endpoint_reads_whitelisted_outputs_and_blocks_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import capstone_agent.general_pi_server as pi_server_module

    monkeypatch.setenv('CAPSTONE_GENERAL_PI_INSECURE_LOCAL', '1')
    monkeypatch.setattr(pi_server_module.os, 'geteuid', lambda: 0)
    root = tmp_path / 'pi_root'
    task_id = 'pi-domain-files-1'
    ws = root / 'tasks' / task_id
    out_dir = ws / 'out' / 'tbl-123'
    obs_dir = ws / '.observations'
    secret_dir = ws / 'scripts'
    outside = tmp_path / 'outside.txt'
    outside.write_text('OUTSIDE_SECRET', encoding='utf-8')
    out_dir.mkdir(parents=True)
    obs_dir.mkdir(parents=True)
    secret_dir.mkdir(parents=True)

    csv_bytes = b'col_a,col_b\n1,2\n'
    table_json_bytes = b'{"schema":"capstone-observation-table/1","rows":1}\n'
    obs_json_bytes = b'{"status":"ok"}\n'
    (out_dir / 'data.csv').write_bytes(csv_bytes)
    (out_dir / 'table.json').write_bytes(table_json_bytes)
    (obs_dir / 'deadbeef.json').write_bytes(obs_json_bytes)
    (secret_dir / 'secret.py').write_text('SECRET_KEY=1\n', encoding='utf-8')
    (out_dir / 'leaf_link.csv').symlink_to(outside)
    (ws / 'out' / 'dir_link').symlink_to(tmp_path)

    runner = NativeTaskRunner(
        root=root,
        config_root=tmp_path,
        command=('node', '/opt/pi/dist/cli.js'),
        model='fixture',
        relay_origin='http://127.0.0.1:8790',
    )
    host = GeneralPiHost(root=root, identity={'engine': 'pi', 'model': 'fixture'}, run_task=runner)
    finished_id = 'pi-domain-files-finished'
    unmounted_id = 'pi-domain-files-unmounted'
    cancel_evt = threading.Event()
    finished_evt = threading.Event()
    unmounted_evt = threading.Event()
    with host._lock:
        host._tasks[task_id] = {'status': 'running', 'cancel': cancel_evt}
        host._tasks[finished_id] = {'status': 'completed', 'cancel': finished_evt}
        host._tasks[unmounted_id] = {'status': 'running', 'cancel': unmounted_evt}
    runner.task_domain_routes[task_id] = {'ext_analyze': 'http://127.0.0.1:9999'}
    runner.task_domain_routes[finished_id] = {'ext_analyze': 'http://127.0.0.1:9999'}

    server = make_server(host, control_token='ctrl-secret', address=('127.0.0.1', 0), runner=runner)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def get(url_path: str, *, token: str | None = 'ctrl-secret'):
        headers = {} if token is None else {'Authorization': f'Bearer {token}'}
        req = Request(f'http://127.0.0.1:{port}{url_path}', headers=headers)
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except HTTPError as err:
            return err.code, dict(err.headers), err.read()

    try:
        from urllib.parse import quote

        # 1. Valid reads across out/ and .observations/
        for rel, expected_bytes, expected_ct in (
            ('out/tbl-123/data.csv', csv_bytes, 'text/csv; charset=utf-8'),
            ('out/tbl-123/table.json', table_json_bytes, 'application/json; charset=utf-8'),
            ('.observations/deadbeef.json', obs_json_bytes, 'application/json; charset=utf-8'),
        ):
            status, headers, body = get(f'/tasks/{task_id}/domain-files?path={quote(rel, safe="")}')
            assert status == 200
            assert body == expected_bytes
            assert headers.get('X-Capstone-SHA256') == hashlib.sha256(expected_bytes).hexdigest()
            assert headers.get('X-Capstone-Size-Bytes') == str(len(expected_bytes))
            assert headers.get('Content-Type') == expected_ct

        # 2. Auth and task lifecycle / mount guards
        status, _, _ = get(f'/tasks/{task_id}/domain-files?path=out/tbl-123/data.csv', token=None)
        assert status == 401
        status, _, _ = get('/tasks/unknown-task/domain-files?path=out/tbl-123/data.csv')
        assert status == 404
        status, _, _ = get(f'/tasks/{finished_id}/domain-files?path=out/tbl-123/data.csv')
        assert status == 409
        status, _, _ = get(f'/tasks/{unmounted_id}/domain-files?path=out/tbl-123/data.csv')
        assert status == 404
        cancel_evt.set()
        status, _, _ = get(f'/tasks/{task_id}/domain-files?path=out/tbl-123/data.csv')
        assert status == 409
        cancel_evt.clear()

        # 3. Path traversal, formatting errors, non-whitelisted directories, and symlinks
        for bad_path in (
            '',
            '/etc/passwd',
            '../outside.txt',
            'out/../scripts/secret.py',
            'out\\tbl-123\\data.csv',
            'out/tbl-123/\ndata.csv',
            'out',
        ):
            status, _, _ = get(f'/tasks/{task_id}/domain-files?path={quote(bad_path, safe="")}')
            assert status == 400, (bad_path, status)

        for forbidden_path in (
            'scripts/secret.py',
            'out/tbl-123/leaf_link.csv',
            'out/dir_link/outside.txt',
        ):
            status, _, body = get(f'/tasks/{task_id}/domain-files?path={quote(forbidden_path, safe="")}')
            assert status == 403, (forbidden_path, status)
            assert b'OUTSIDE_SECRET' not in body and b'SECRET_KEY' not in body

        status, _, _ = get(f'/tasks/{task_id}/domain-files?path=out/tbl-123/missing.csv')
        assert status == 404

        # 4. Size limit guard
        real_limits = pi_server_module.limits

        class SmallLimits:
            artifact_file_bytes = 8

            def __getattr__(self, name: str):
                return getattr(real_limits, name)

        monkeypatch.setattr(pi_server_module, 'limits', SmallLimits())
        status, _, _ = get(f'/tasks/{task_id}/domain-files?path=out/tbl-123/data.csv')
        assert status == 413
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_fetch_domain_catalog_accepts_workspace_files_flag_and_injects_guidance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from capstone_agent.domain_tool_client import fetch_domain_catalog

    class CatalogPack:
        def __init__(self, tool_schema: dict):
            self._schema = tool_schema

        def catalog(self, profile_id: str, profile_version: str) -> dict:
            return {
                'schema': 'capstone-domain-tool-catalog/1',
                'profile_id': profile_id,
                'profile_version': profile_version,
                'implementation_family': 'external_pack',
                'tools': {'ext_tool': self._schema},
                'tool_hashes': {
                    'ext_tool': hashlib.sha256(json.dumps(self._schema, sort_keys=True).encode()).hexdigest()
                },
            }

        def invoke(self, body: dict) -> dict:
            return {'ok': True, 'result': {}}

    def run_catalog(schema: dict):
        import socket

        app = create_wake_app(
            threading.Event(),
            'secret',
            implementation_family='external_pack',
            domain_tools=CatalogPack(schema),
        )
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        origin = f'http://127.0.0.1:{sock.getsockname()[1]}'
        server = uvicorn.Server(uvicorn.Config(app, log_level='error', access_log=False))
        t = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        t.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                threading.Event().wait(0.01)
            return fetch_domain_catalog(
                origin,
                'secret',
                {'profile_id': 'p1', 'profile_version': '1.0.0', 'implementation_family': 'external_pack'},
            ), origin
        finally:
            server.should_exit = True
            t.join(2)
            sock.close()

    cat_true, _ = run_catalog({
        'description': 'Zero copy tool',
        'inputSchema': {'type': 'object'},
        'accepts_workspace_files': True,
    })
    assert cat_true is not None and cat_true['tools']['ext_tool']['accepts_workspace_files'] is True

    cat_false, _ = run_catalog({
        'description': 'Inline tool',
        'inputSchema': {'type': 'object'},
        'accepts_workspace_files': False,
    })
    assert cat_false is not None and cat_false['tools']['ext_tool']['accepts_workspace_files'] is False

    cat_bad_bool, _ = run_catalog({
        'description': 'Bad bool',
        'inputSchema': {'type': 'object'},
        'accepts_workspace_files': 'yes',
    })
    assert cat_bad_bool is None

    cat_bad_extra, _ = run_catalog({
        'description': 'Unexpected key',
        'inputSchema': {'type': 'object'},
        'extra_field': 1,
    })
    assert cat_bad_extra is None

    # Verify _configure_domain_tools injects guidance only when accepts_workspace_files is True.
    import capstone_agent.general_pi_server as pi_server_module

    monkeypatch.setenv('CAPSTONE_GENERAL_PI_INSECURE_LOCAL', '1')
    monkeypatch.setattr(pi_server_module.os, 'geteuid', lambda: 0)
    runner = NativeTaskRunner(
        root=tmp_path, config_root=tmp_path, command=('node', '/opt/pi/dist/cli.js'),
        model='fixture', relay_origin='http://127.0.0.1:8790',
    )
    req = SimpleNamespace(
        task_id='t-zero-copy',
        business_context=None,
        managed_workspace=None,
        domain_tools={'schema': 'capstone-domain-tool-grant/1', 'profiles': [
            {'profile_id': 'p1', 'profile_version': '1.0.0', 'implementation_family': 'external_pack'}
        ]},
    )
    doc = {'native_context': {}}

    def configured_text(flag: bool | None) -> str:
        schema = {'description': 'd', 'inputSchema': {'type': 'object'}}
        if flag is not None:
            schema['accepts_workspace_files'] = flag
        monkeypatch.setattr(
            'capstone_agent.domain_tool_client.load_domain_tool_catalogs',
            lambda *_args, **_kwargs: (
                {'tools': {'ext_tool': schema}, 'tool_hashes': {'ext_tool': 'a' * 64}},
                {'ext_tool': 'http://127.0.0.1:9999'},
                ['p1@1.0.0'],
            ),
        )
        sdk_cfg = {'applicationPolicy': {'allowed_tools': ['bash']}, 'contextFiles': []}
        runner._configure_domain_tools(req, doc, 'grant-1', sdk_cfg)
        return next(f['content'] for f in sdk_cfg['contextFiles'] if f['path'] == 'published-domain-tools')

    assert 'workspace_path' in configured_text(True)
    assert 'out/<name>-<id>/data.csv' in configured_text(True)
    assert 'workspace_path' not in configured_text(False)
    assert 'workspace_path' not in configured_text(None)
    assert pi_server_module is not None


def test_thread_material_content_endpoint_returns_utf8_and_enforces_removal(tmp_path: Path) -> None:
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.thread_materials import register_material_routes, remove_material, upload_material

    store = open_store(governed_executor())
    objects = MemoryObjectStore()
    store.set_material_store(objects)
    tid = 'thr_unscoped'
    content = 'station,value\n站点A,12.5\n'.encode('utf-8')
    item = upload_material(store, objects, tid, 'stations.csv', content)
    mid = item['material_id']

    app = FastAPI()

    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer ok-token':
            raise HTTPException(403, 'forbidden')

    register_material_routes(app, service=store, objects=objects, authorize=authorize)
    with TestClient(app) as client:
        denied = client.get(f'/api/v1/threads/{tid}/materials/{mid}/content')
        assert denied.status_code == 403

        resp = client.get(
            f'/api/v1/threads/{tid}/materials/{mid}/content',
            headers={'Authorization': 'Bearer ok-token'},
        )
        assert resp.status_code == 200
        assert resp.content == content
        assert resp.headers['x-capstone-sha256'] == hashlib.sha256(content).hexdigest()
        assert resp.headers['x-capstone-size-bytes'] == str(len(content))
        assert 'text/csv' in resp.headers['content-type']

        remove_material(store, tid, mid)
        gone = client.get(
            f'/api/v1/threads/{tid}/materials/{mid}/content',
            headers={'Authorization': 'Bearer ok-token'},
        )
        assert gone.status_code == 404
        assert tmp_path.is_dir()
