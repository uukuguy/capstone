"""Tests for shared PostgreSQL gateway registry and lock-on-first-gateway-access."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from urllib.parse import urlsplit
import uuid

from fastapi.testclient import TestClient
import pytest

from capstone_agent.data_gateway_mcp import GatewayError
from capstone_agent.gateway_connections import GatewayConnectionRegistry
from capstone_agent.gateway_map_pg import PostgresGatewayMapStore
from capstone_agent.gateway_registry_pg import PostgresGatewayRegistryStore
from capstone_agent.host_api import create_host_app
from capstone_agent.pi_delegation import HOST_VERIFIED_GATEWAY_EVENT, PiHTTPFailure
from capstone_agent.thread_gateway import publication_binding
from capstone_agent.thread_protocol import ThreadProtocolError
from capstone_agent.thread_service import PostgresThreadService, ThreadCreator
from capstone_agent.workspace_scope import DEFAULT_WORKSPACE
from test_enterprise_normal_chat import native_executor
from test_thread_http_api import WorkerRegistry, _Ledger

POLICY = {
    'schema': 'capstone-data-gateway/2',
    'resource_id': 'data-gateway',
    'namespace': 'data_gateway_',
    'admission': 'trusted-service-safe-effects',
}
TOKEN = 'shared-pg-secret-token'


def _instance_identity(url: str) -> dict:
    host = urlsplit(url).hostname or 'unknown'
    instance_id = 'inst-' + host.split('.')[0]
    return {
        'schema_version': 1,
        'instance_id': instance_id,
        'instance_name': f'Instance {instance_id}',
        'environment': {'id': 'test', 'label': '测试环境'},
        'offline': False,
        'data_source': {'label': '测试数据源'},
    }


class _FakeSession:
    def __init__(self, url: str) -> None:
        identity = _instance_identity(url)
        self.server_info = {'name': f'gw-{identity["instance_id"]}', 'version': '1.0'}
        self.instance_identity = identity
        self._url = url


class _FakeClient:
    def __init__(self, path, policy) -> None:
        self.path = path
        self.config = json.loads(path.read_text())

    def public_identity(self):
        return {'display_address': urlsplit(self.config['url']).netloc}

    async def prepare(self):
        identity = _instance_identity(self.config['url'])
        return {
            'tools': {'data_gateway_read': {'description': 'Read station'}},
            'revision': 'rev-1',
            'server_info': {'name': f'gw-{identity["instance_id"]}', 'version': '1.0'},
            'instance': identity,
        }

    @asynccontextmanager
    async def connect(self):
        yield _FakeSession(self.config['url'])

    async def call_tool(self, name, arguments):
        raise AssertionError('unexpected direct call_tool in registry test')


class _RegistryExecutor:
    """In-process adapter mimicking GeneralPiExecutor's gateway HTTP contract."""

    def __init__(self, registry: GatewayConnectionRegistry) -> None:
        self.registry = registry

    def gateway_connections(self):
        return self.registry.snapshot()

    def control_gateway_connections(self, action, document):
        try:
            if action == 'select':
                return self.registry.select(document['id'])
            if action == 'add':
                return self.registry.add(document)
            if action == 'probe':
                return self.registry.probe(document)
            if action == 'refresh':
                self.registry.refresh()
                return self.registry.reload_contract()
            if action == 'reload':
                return self.registry.reload_contract()
            raise ValueError(f'unsupported action {action}')
        except GatewayError as error:
            raise PiHTTPFailure(400, str(error)) from None

    def export_gateway_registry(self):
        return self.registry.export_document()

    def sync_gateway_registry(self, document):
        return self.registry.sync_document(document)

    def thread_gateway_publication(self, binding=None, *, refresh=False, cached_only=False):
        try:
            return self.registry.publication_for(binding, refresh=refresh, cached_only=cached_only)
        except GatewayError as error:
            raise PiHTTPFailure(409, str(error)) from None


def _pg_dsn() -> str:
    dsn = os.environ.get('CAPSTONE_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('PostgreSQL gateway registry integration tests require CAPSTONE_TEST_DATABASE_URL')
    return dsn


def _seed(identifier: str, url: str, label: str) -> dict:
    return {
        'id': identifier,
        'label': label,
        'connection': {
            'transport': 'streamable-http',
            'url': url,
            'headers': {'Authorization': f'Bearer {TOKEN}'},
        },
    }


def _empty_thread(service: PostgresThreadService, *, workspace_name: str = DEFAULT_WORKSPACE) -> str:
    class _MemoryStore:
        def create_thread(self, snapshot):
            return snapshot

    snap = ThreadCreator(_MemoryStore(), None).create(model_free=True)
    tid = f'thr_gw_{uuid.uuid4().hex[:12]}'
    service.create_thread(replace(snap, thread_id=tid), workspace_name=workspace_name)
    return tid


def test_postgres_gateway_registry_store_crud_and_monotonic_revision() -> None:
    dsn = _pg_dsn()
    store = PostgresGatewayRegistryStore(dsn)
    store.initialize()
    with store._connect() as connection:
        connection.execute('TRUNCATE TABLE capstone_gateway_registry')

    assert store.read_document() is None
    doc_v0 = {
        'schema': 'capstone-gateway-registry/1',
        'revision': 0,
        'selected_id': 'one',
        'entries': [_seed('one', 'http://one.example/mcp', 'One')],
    }
    seeded = store.seed_if_empty(doc_v0)
    assert seeded['revision'] == 0 and seeded['selected_id'] == 'one'

    second_seed = store.seed_if_empty({
        'schema': 'capstone-gateway-registry/1',
        'revision': 9,
        'selected_id': 'other',
        'entries': [_seed('other', 'http://other.example/mcp', 'Other')],
    })
    assert second_seed == seeded

    updated = store.save_document({
        'schema': 'capstone-gateway-registry/1',
        'revision': 0,
        'selected_id': 'two',
        'entries': [
            _seed('one', 'http://one.example/mcp', 'One'),
            _seed('two', 'http://two.example/mcp', 'Two'),
        ],
    })
    assert updated['revision'] == 1
    assert updated['selected_id'] == 'two'
    assert len(updated['entries']) == 2
    assert store.read_document() == updated

    with pytest.raises(ValueError):
        store.save_document({'schema': 'wrong/1', 'revision': 2, 'entries': []})


def test_registry_export_and_sync_non_regression(tmp_path) -> None:
    reg = GatewayConnectionRegistry(
        tmp_path / 'reg',
        POLICY,
        seeds=[_seed('one', 'http://one.example/mcp', 'One')],
        client_factory=_FakeClient,
    )
    try:
        reg.select('one')
        exported = reg.export_document()
        assert exported['selected_id'] == 'one'
        assert exported['revision'] >= 1

        # Lower revision never regresses local state.
        stale = reg.sync_document({
            'schema': 'capstone-gateway-registry/1',
            'revision': exported['revision'] - 1,
            'entries': [],
        })
        assert stale['selected_id'] == 'one'
        assert len(stale['entries']) == 1

        # Higher revision adds new entry and moves selected_id cleanly.
        synced = reg.sync_document({
            'schema': 'capstone-gateway-registry/1',
            'revision': exported['revision'] + 1,
            'selected_id': 'two',
            'entries': [
                _seed('one', 'http://one.example/mcp', 'One'),
                _seed('two', 'http://two.example/mcp', 'Two'),
            ],
        })
        assert synced['selected_id'] == 'two'
        assert {item['id'] for item in synced['entries']} == {'one', 'two'}
    finally:
        reg.close()


def test_dual_lane_registry_sync_and_lock_on_first_gateway_access(tmp_path) -> None:
    dsn = _pg_dsn()
    registry_store = PostgresGatewayRegistryStore(dsn)
    registry_store.initialize()
    map_store = PostgresGatewayMapStore(dsn)
    map_store.initialize()
    thread_svc_a = PostgresThreadService(dsn, execution_lane='dky3-stable')
    thread_svc_b = PostgresThreadService(dsn, execution_lane='dky3-canary')
    thread_svc_a.initialize()
    thread_svc_b.initialize()
    thread_svc_a.set_native_executor(native_executor())
    thread_svc_b.set_native_executor(native_executor())
    with registry_store._connect() as connection:
        connection.execute('TRUNCATE TABLE capstone_gateway_registry')

    reg_a = GatewayConnectionRegistry(
        tmp_path / 'lane-a',
        POLICY,
        seeds=[_seed('g1', 'http://g1.example/mcp', 'Gateway One')],
        client_factory=_FakeClient,
    )
    reg_b = GatewayConnectionRegistry(
        tmp_path / 'lane-b',
        POLICY,
        seeds=[_seed('g1', 'http://g1.example/mcp', 'Gateway One')],
        client_factory=_FakeClient,
    )
    try:
        reg_a.select('g1')
        reg_b.select('g1')

        app_a = create_host_app(
            _Ledger(),
            WorkerRegistry(()),
            operator_token='operator-secret-12345',
            allowed_hosts={'testserver', 'localhost'},
            allowed_origins={'http://localhost:5173'},
            thread_open_access=True,
            thread_service=thread_svc_a,
            native_artifact_executor=_RegistryExecutor(reg_a),
            gateway_map_store=map_store,
            gateway_registry_store=registry_store,
            execution_lane='dky3-stable',
        )
        app_b = create_host_app(
            _Ledger(),
            WorkerRegistry(()),
            operator_token='operator-secret-12345',
            allowed_hosts={'testserver', 'localhost'},
            allowed_origins={'http://localhost:5175'},
            thread_open_access=True,
            thread_service=thread_svc_b,
            native_artifact_executor=_RegistryExecutor(reg_b),
            gateway_map_store=map_store,
            gateway_registry_store=registry_store,
            execution_lane='dky3-canary',
        )

        auth = {'Authorization': 'Bearer operator-secret-12345', 'Capstone-Thread-Version': '2'}
        with TestClient(app_a, headers=auth) as client_a, TestClient(app_b, headers=auth) as client_b:
            # 1. Lane A adds g2 and sets global default to g2; Lane B sees g2 and default_id=g2.
            added = client_a.post(
                '/api/v1/workspace/gateways/add',
                json={'url': 'http://g2.example/mcp', 'token': TOKEN, 'name': 'Gateway Two'},
            )
            assert added.status_code == 200
            g2_id = next(item['id'] for item in added.json()['entries'] if item['label'] == 'Gateway Two')
            assert client_a.post('/api/v1/workspace/gateways/select', json={'id': g2_id}).status_code == 200

            b_ws = client_b.get('/api/v1/workspace/gateways').json()
            assert b_ws['selected_id'] == g2_id
            assert any(item['id'] == g2_id for item in b_ws['entries'])

            # 2. The workspace offers g2 on demand. Reading a new thread must
            # leave it unbound, including when the default came from another lane.
            tid_a = _empty_thread(thread_svc_a)
            snap_a = client_a.get(f'/api/v1/threads/{tid_a}/gateways').json()
            assert 'selected_id' not in snap_a
            assert snap_a['default_id'] == g2_id
            assert snap_a['locked'] is False
            assert thread_svc_a.read_thread_gateway(tid_a) is None
            tid_default = _empty_thread(thread_svc_b)
            snap_default = client_b.get(f'/api/v1/threads/{tid_default}/gateways').json()
            assert snap_default['default_id'] == g2_id
            assert 'selected_id' not in snap_default
            assert thread_svc_b.read_thread_gateway(tid_default) is None

            # Switching thread to g1 keeps global default as g2.
            sel_g1 = client_a.post(f'/api/v1/threads/{tid_a}/gateways/select', json={'id': 'g1'})
            assert sel_g1.status_code == 200
            assert sel_g1.json()['selected_id'] == 'g1'
            assert sel_g1.json()['default_id'] == g2_id
            assert client_a.get('/api/v1/workspace/gateways').json()['selected_id'] == g2_id

            # 3. Ordinary instruction keeps thread unlocked; user can switch back to g2.
            g1_pub = reg_a.publication_for({'connection_id': 'g1', 'locked': False}, refresh=True)
            msg = {
                'schema': 'capstone-command/2',
                'command_id': f'cmd_{uuid.uuid4().hex[:8]}',
                'idempotency_key': f'key_{uuid.uuid4().hex[:8]}',
                'thread_id': tid_a,
                'kind': 'send_message',
                'target': {'kind': 'work', 'id': 'new', 'expected_revision': 0},
                'payload': {'text': 'hello without gateway'},
            }
            assert thread_svc_a.submit_gateway_command(msg, g1_pub).status == 'accepted'
            # Active attempt rejects switch with 409 gateway_connection_busy.
            busy_resp = client_a.post(f'/api/v1/threads/{tid_a}/gateways/select', json={'id': g2_id})
            assert busy_resp.status_code == 409 and busy_resp.json()['detail']['code'] == 'gateway_connection_busy'

            claim = thread_svc_a.claim_attempt('worker-a', lease_seconds=30)
            assert claim is not None
            thread_svc_a.append_runtime_event(claim, event_type='runtime_event', payload={'text': 'plain response'})
            thread_svc_a.finish_attempt(claim, phase='completed', payload={'answer': 'plain'})
            assert client_a.get(f'/api/v1/threads/{tid_a}/gateways').json()['locked'] is False

            # 4. Internal gateway observation locks tid_a immediately; subsequent select returns 409 locked.
            obs_resp = client_a.post(
                '/api/v1/internal/gateway-observations',
                json={
                    'schema': 'capstone-gateway-observation/1',
                    'workspace': DEFAULT_WORKSPACE,
                    'binding': {'connection_id': 'g1', 'instance_id': 'inst-g1'},
                    'thread_id': tid_a,
                    'attempt_id': claim.attempt.attempt_id,
                    'receipt': {'tool': 'data_gateway_read', 'observed_at': datetime.now(timezone.utc).isoformat()},
                    'content': {'data': {'source_id': 'src-1'}},
                },
            )
            assert obs_resp.status_code == 200
            locked_snap = client_a.get(f'/api/v1/threads/{tid_a}/gateways').json()
            assert locked_snap['locked'] is True and locked_snap['selected_id'] == 'g1'

            locked_err = client_a.post(f'/api/v1/threads/{tid_a}/gateways/select', json={'id': g2_id})
            assert locked_err.status_code == 409
            assert locked_err.json()['detail']['code'] == 'gateway_session_locked'

            # 5. Another thread locks via append_runtime_event with HOST_VERIFIED_GATEWAY_EVENT.
            tid_b = _empty_thread(thread_svc_b)
            assert thread_svc_b.submit_gateway_command(
                {**msg, 'command_id': f'cmd_{uuid.uuid4().hex[:8]}', 'idempotency_key': f'key_{uuid.uuid4().hex[:8]}', 'thread_id': tid_b},
                reg_b.publication_for({'connection_id': g2_id, 'locked': False}, refresh=True),
            ).status == 'accepted'
            claim_b = thread_svc_b.claim_attempt('worker-b', lease_seconds=30)
            assert claim_b is not None
            thread_svc_b.append_runtime_event(
                claim_b,
                event_type='runtime_event',
                payload={'type': 'tool_execution_end', 'tool_name': 'data_gateway_read', 'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT},
            )
            thread_svc_b.finish_attempt(claim_b, phase='completed', payload={'answer': 'used gateway'})
            assert client_b.get(f'/api/v1/threads/{tid_b}/gateways').json()['locked'] is True
            with pytest.raises(ThreadProtocolError, match='gateway_session_locked'):
                thread_svc_b.select_thread_gateway(tid_b, publication_binding(reg_b.publication_for({'connection_id': 'g1'})))
    finally:
        reg_a.close()
        reg_b.close()
