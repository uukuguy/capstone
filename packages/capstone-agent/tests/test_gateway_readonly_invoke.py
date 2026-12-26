"""Acceptance tests for POST /gateway-connections/invoke-readonly."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import threading

import httpx

from capstone_agent.application_capacity import CapacityExceeded
from capstone_agent.data_gateway_mcp import GatewayError, encode
from capstone_agent.gateway_connections_http import _snapshot as sanitize_connections_snapshot
from capstone_agent.general_pi_server import GeneralPiHost, make_server


_RAW_DSN_SECRET = 'postgresql://operator:super-secret-dsn@10.0.0.99:5432/prod'
_UPSTREAM_BEARER = 'Bearer top-secret-upstream-token-xyz'


class _StubClient:
    def __init__(self, *, handler=None):
        self.calls: list[tuple[str, dict, dict, float | None]] = []
        self._handler = handler

    async def call(self, name: str, arguments: dict, catalog: dict):
        self.calls.append((name, deepcopy(arguments), catalog, None))
        if self._handler is not None:
            result = self._handler(name, arguments, catalog)
            if asyncio.iscoroutine(result):
                return await result
            return result
        return {
            'isError': False,
            'structuredContent': {
                'columns': ['id', 'value'],
                'rows': [['unit-1', 42]],
            },
        }


class _StubAccess:
    def __init__(self, connection_id: str, tools: dict, *, available: bool = True, reason: str | None = None, handler=None):
        self.connection_id = connection_id
        self.client = _StubClient(handler=handler)
        self._tools = deepcopy(tools)
        self._available = available
        self._reason = reason
        self.catalog = {
            'revision': 'rev-readonly-1',
            'tools': deepcopy(self._tools),
        }

    def publication(self):
        if not self._available:
            return {'available': False, 'reason': self._reason or 'gateway_connection_failed'}
        return {
            'available': True,
            'catalog': self.catalog,
            'identity': {'instance_id': 'inst-' + self.connection_id, 'instance_name': self.connection_id},
        }


class _StubRegistry:
    def __init__(self, accesses: dict[str, _StubAccess]):
        self.accesses = dict(accesses)
        self.current_access = next(iter(accesses.values()), None)
        self.selected = next(iter(accesses.keys()), None)

    def access_for(self, connection_id=None, instance_id=None, *, refresh=False, cached_only=False):
        if connection_id not in self.accesses:
            raise GatewayError('gateway_connection_not_found')
        return connection_id, self.accesses[connection_id]

    def snapshot(self):
        return {
            'schema': 'capstone-gateway-connections/1',
            'revision': 1,
            'checking': False,
            'selected_id': self.selected,
            'entries': [
                {
                    'id': cid,
                    'label': cid,
                    'url': f'https://gateway.internal/{cid}/mcp',
                    'status': 'connected',
                }
                for cid in self.accesses
            ],
        }


def _make_tools():
    return {
        'gw_read_records': {
            'name': 'read_records',
            'description': 'Read bounded table slice',
            'inputSchema': {'type': 'object', 'properties': {'limit': {'type': 'integer'}}},
            'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
        },
        'gw_text_json': {
            'name': 'text_json',
            'description': 'Read text JSON payload',
            'inputSchema': {'type': 'object'},
            'annotations': {'readOnlyHint': True, 'destructiveHint': False},
        },
        'gw_write_records': {
            'name': 'write_records',
            'description': 'Mutate state',
            'inputSchema': {'type': 'object'},
            'annotations': {'readOnlyHint': False, 'destructiveHint': False},
        },
        'gw_destructive_readonly': {
            'name': 'destructive_readonly',
            'description': 'Conflicting hints',
            'inputSchema': {'type': 'object'},
            'annotations': {'readOnlyHint': True, 'destructiveHint': True},
        },
        'gw_unannotated': {
            'name': 'unannotated',
            'description': 'Missing hints',
            'inputSchema': {'type': 'object'},
        },
        'gw_nonbool_hint': {
            'name': 'nonbool_hint',
            'description': 'String readOnlyHint must fail closed',
            'inputSchema': {'type': 'object'},
            'annotations': {'readOnlyHint': 'true', 'destructiveHint': False},
        },
    }


def _start_server(tmp_path: Path, *, registry):
    class _Runner:
        gateway_registry = registry
        gateway = registry.current_access if registry is not None else None

        def __call__(self, *_):
            return 'Answer', {}

    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi', 'config_revision': 'test'}, run_task=_Runner())
    server = make_server(host, control_token='ctrl-secret', address=('127.0.0.1', 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return host, server, thread, f'http://127.0.0.1:{server.server_port}'


def test_bad_profile_cannot_fall_back_to_legacy_memory_through_http(tmp_path: Path):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from capstone_agent.grid_source_http import register_grid_source_routes
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor

    access = _StubAccess('c', {})
    _, server, thread, origin = _start_server(tmp_path, registry=_StubRegistry({'c': access}))
    executor = HttpGeneralPiExecutor(origin, identity={'engine': 'pi'}, capability={}, control_token='ctrl-secret')
    reads = []

    @asynccontextmanager
    async def connect():
        yield SimpleNamespace(instance_identity={'instance_id': 'changed'})

    def app():
        routes = FastAPI()
        store = SimpleNamespace(all_items=lambda *args, **kwargs: reads.append(1) or ([], []))
        register_grid_source_routes(
            routes, executor_provider=lambda: executor, gateway_map_store=store,
            authorize=lambda request: setattr(request.state, 'workspace_name', 'one'),
        )
        return routes

    url = '/api/v1/gateway-knowledge/recall?connection_id=c&instance_id=inst-c&q=demo'
    try:
        access.client.connect = connect
        with TestClient(app()) as client:
            denied = client.get(url)
            assert denied.status_code == 503
            assert denied.json() == {'detail': 'gateway_knowledge_unavailable'}
            assert not reads
            # No optional metadata support on this older gateway. The conflict
            # must not have populated the cache or affected other workspaces.
            del access.client.connect
            assert client.get(url).status_code == 200
            assert reads == [1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_readonly_invoke_auth_validation_and_safety_guards(tmp_path: Path):
    tools = _make_tools()

    def _handle(name, arguments, _catalog):
        if name == 'gw_text_json':
            return {
                'isError': False,
                'content': [{'type': 'text', 'text': json.dumps({'columns': ['k'], 'rows': [['v']]})}],
            }
        return {
            'isError': False,
            'structuredContent': {
                'columns': ['id', 'count'],
                'rows': [['r1', 3]],
                'echo': arguments,
            },
        }

    access = _StubAccess('conn-main', tools, handler=_handle)
    registry = _StubRegistry({'conn-main': access})
    _, server, thread, origin = _start_server(tmp_path, registry=registry)
    headers = {'Authorization': 'Bearer ctrl-secret'}

    try:
        # 1. Unauthorized request -> 401
        unauth = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            json={'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'arguments': {}},
        )
        assert unauth.status_code == 401
        assert len(access.client.calls) == 0

        # 2. Oversized payload (> 16 KB) & malformed inputs -> 400 gateway_connection_input_invalid
        oversized = json.dumps({
            'connection_id': 'conn-main',
            'tool_name': 'gw_read_records',
            'arguments': {'pad': 'x' * 16500},
        }).encode()
        assert len(oversized) > 16384
        r_big = httpx.post(origin + '/gateway-connections/invoke-readonly', headers=headers, content=oversized)
        assert r_big.status_code == 400
        assert r_big.json() == {'error': 'gateway_connection_input_invalid'}

        r_bad_json = httpx.post(origin + '/gateway-connections/invoke-readonly', headers=headers, content=b'{not-json')
        assert r_bad_json.status_code == 400
        assert r_bad_json.json() == {'error': 'gateway_connection_input_invalid'}

        for bad_doc in (
            {'tool_name': 'gw_read_records'},
            {'connection_id': '', 'tool_name': 'gw_read_records'},
            {'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'arguments': ['not-dict']},
            {'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'timeout_ms': True},
            {'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'timeout_ms': 0},
            {'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'extra': 1},
        ):
            r_bad = httpx.post(origin + '/gateway-connections/invoke-readonly', headers=headers, json=bad_doc)
            assert r_bad.status_code == 400, bad_doc
            assert r_bad.json() == {'error': 'gateway_connection_input_invalid'}
        assert len(access.client.calls) == 0

        # 3. Non-readonly, destructive, unannotated, non-bool tools -> 403 gateway_tool_not_readonly
        for blocked_tool in (
            'gw_write_records',
            'write_records',
            'gw_destructive_readonly',
            'gw_unannotated',
            'gw_nonbool_hint',
        ):
            r_blocked = httpx.post(
                origin + '/gateway-connections/invoke-readonly',
                headers=headers,
                json={'connection_id': 'conn-main', 'tool_name': blocked_tool, 'arguments': {}},
            )
            assert r_blocked.status_code == 403, blocked_tool
            assert r_blocked.json() == {'error': 'gateway_tool_not_readonly'}
        assert len(access.client.calls) == 0

        # 4. Valid read-only invocation (namespaced key + raw name fallback + text JSON)
        r_ok = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={
                'connection_id': 'conn-main',
                'tool_name': 'gw_read_records',
                'arguments': {'limit': 5},
                'timeout_ms': 90000,
            },
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body['ok'] is True
        assert body['connection_id'] == 'conn-main'
        assert body['tool_name'] == 'gw_read_records'
        assert body['read_only_verified'] is True
        assert body['truncated'] is False
        assert isinstance(body['duration_ms'], int) and body['duration_ms'] >= 0
        expected_result = {'columns': ['id', 'count'], 'rows': [['r1', 3]], 'echo': {'limit': 5}}
        assert body['result'] == expected_result
        encoded = encode(expected_result)
        assert body['result_sha256'] == sha256(encoded).hexdigest()
        assert body['provenance']['connection_id'] == 'conn-main'
        assert body['provenance']['tool_name'] == 'gw_read_records'
        assert body['provenance']['byte_length'] == len(encoded)
        assert body['provenance']['invoked_at_utc'].endswith('Z')

        # Raw upstream tool name also resolves cleanly when unique
        r_raw = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'text_json'},
        )
        assert r_raw.status_code == 200
        assert r_raw.json()['result'] == {'columns': ['k'], 'rows': [['v']]}

        # 6. Unknown connection_id & unknown tool_name -> 404
        r_missing_conn = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-missing', 'tool_name': 'gw_read_records'},
        )
        assert r_missing_conn.status_code == 404
        assert r_missing_conn.json() == {'error': 'gateway_connection_not_found'}

        r_missing_tool = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'no_such_tool'},
        )
        assert r_missing_tool.status_code == 404
        assert r_missing_tool.json() == {'error': 'gateway_tool_not_found'}

        # 7. Capability advertisement on authorized /health/ready and GET /gateway-connections
        unauth_ready = httpx.get(origin + '/health/ready').json()
        assert unauth_ready == {'status': 'ready'}
        auth_ready = httpx.get(origin + '/health/ready', headers=headers).json()
        assert auth_ready['capability']['readonly_invoke_supported'] is True

        gw_list = httpx.get(origin + '/gateway-connections', headers=headers).json()
        assert gw_list['readonly_invoke_supported'] is True
        sanitized = sanitize_connections_snapshot(gw_list)
        assert sanitized['selected_id'] == 'conn-main'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_readonly_invoke_bounded_response_timeout_and_sanitized_errors(tmp_path: Path, monkeypatch):
    import capstone_agent.gateway_connections_runtime as runtime_mod

    tools = _make_tools()

    def _handle(name, arguments, _catalog):
        mode = arguments.get('mode')
        if mode == 'oversize_payload':
            return {'isError': False, 'structuredContent': {'payload': 'A' * 256}}
        if mode == 'capacity_exceeded':
            raise CapacityExceeded('mcp_frame_bytes', 999999, 1024, phase='gateway_result')
        if mode == 'secret_exception':
            raise RuntimeError(f'connect failed for {_RAW_DSN_SECRET} {_UPSTREAM_BEARER}')
        if mode == 'slow':
            async def _sleep():
                await asyncio.sleep(2.5)
                return {'isError': False, 'structuredContent': {'ok': True}}
            return _sleep()
        return {'isError': False, 'structuredContent': {'ok': True}}

    access = _StubAccess('conn-main', tools, handler=_handle)
    registry = _StubRegistry({'conn-main': access})
    _, server, thread, origin = _start_server(tmp_path, registry=registry)
    headers = {'Authorization': 'Bearer ctrl-secret'}

    try:
        # 5. Bounded response guard (artifact_file_bytes smaller than payload) -> 413
        real_limits = runtime_mod.limits

        class _SmallLimits:
            artifact_file_bytes = 64

            def __getattr__(self, name: str):
                return getattr(real_limits, name)

        monkeypatch.setattr(runtime_mod, 'limits', _SmallLimits())
        r_too_big = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'arguments': {'mode': 'oversize_payload'}},
        )
        assert r_too_big.status_code == 413
        assert r_too_big.json() == {'error': 'gateway_response_too_large'}

        r_cap = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'arguments': {'mode': 'capacity_exceeded'}},
        )
        assert r_cap.status_code == 413
        assert r_cap.json() == {'error': 'gateway_response_too_large'}

        # Zero secret exposure on upstream exception -> 503 sanitized error code
        r_secret = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_read_records', 'arguments': {'mode': 'secret_exception'}},
        )
        assert r_secret.status_code == 503
        assert r_secret.json() == {'error': 'gateway_call_failed_no_retry'}
        assert _RAW_DSN_SECRET not in r_secret.text
        assert _UPSTREAM_BEARER not in r_secret.text

        # Timeout enforcement (clamped to min 1000ms) -> 503 gateway_timeout
        r_timeout = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={
                'connection_id': 'conn-main',
                'tool_name': 'gw_read_records',
                'arguments': {'mode': 'slow'},
                'timeout_ms': 10,
            },
            timeout=5,
        )
        assert r_timeout.status_code == 503
        assert r_timeout.json() == {'error': 'gateway_timeout'}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_readonly_invoke_unavailable_registry_returns_503(tmp_path: Path):
    _, server, thread, origin = _start_server(tmp_path, registry=None)
    headers = {'Authorization': 'Bearer ctrl-secret'}
    try:
        r_health = httpx.get(origin + '/health/ready', headers=headers).json()
        assert 'readonly_invoke_supported' not in r_health['capability']

        r_unavail = httpx.post(
            origin + '/gateway-connections/invoke-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_read_records'},
        )
        assert r_unavail.status_code == 503
        assert r_unavail.json() == {'error': 'gateway_registry_unavailable'}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
