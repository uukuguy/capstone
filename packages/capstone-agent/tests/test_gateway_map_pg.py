from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from capstone_agent.gateway_discovery_map import GatewayMapStore, build_catalog_schema
from capstone_agent.gateway_investigation import SessionCallJournal
from capstone_agent.gateway_map_pg import PostgresGatewayMapStore
from capstone_agent.host_api import create_host_app
from capstone_agent.session import WorkerRegistry
from capstone_agent.thread_protocol import ThreadSnapshot
from capstone_agent.thread_service import PostgresThreadService
from test_thread_http_api import _Ledger, _service


def _pg_dsn() -> str:
    dsn = os.environ.get('CAPSTONE_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('CAPSTONE_TEST_DATABASE_URL is required')
    return dsn


def _snapshot(thread_id: str) -> ThreadSnapshot:
    return ThreadSnapshot.from_document({
        'schema': 'capstone-thread-snapshot/1',
        'thread_id': thread_id,
        'run': {'run_id': 'run_' + thread_id, 'state': 'open'},
        'active_model_context': {
            'id': 'ctx_ieee39_7',
            'model_id': 'ieee39',
            'model_revision': '7',
            'implementation_family': 'pandapower',
            'selection_revision': 'sel_2',
        },
        'active_grid_page_id': 'page_ieee39',
        'current_attempt': None,
        'last_event_seq': 0,
        'base_event_seq': 0,
    })


def test_build_catalog_schema_extracts_types_relations_and_default_instance() -> None:
    schema = build_catalog_schema([
        ('nodes', {
            'id': 'type_sub',
            'kind': 'object_type',
            'identity': ['cat', 'substation'],
            'label': '变电站',
            'source_table': 'SG_DEV_SUBSTATION_B',
        }),
        ('nodes', {
            'id': 'type_grid',
            'kind': 'object_type',
            'identity': ['cat', 'power_grid'],
            'label': '电网',
            'source_table': 'SG_SYS_GRID',
        }),
        ('nodes', {
            'id': 'obj_grid_1',
            'kind': 'object',
            'identity': ['蒙东电网', 'power_grid', 'G1'],
            'label': '蒙东电网',
        }),
        ('edges', {
            'id': 'rel_1',
            'kind': 'type_relation',
            'source': 'type_sub',
            'target': 'type_grid',
            'field': 'GRID_ID',
            'relation': 'belongs_to_grid',
        }),
    ])
    assert schema['table_to_type']['SG_DEV_SUBSTATION_B']['object_type'] == 'substation'
    assert schema['existing_objects'][('power_grid', 'G1')] == 'obj_grid_1'
    assert schema['default_source_instance'] == '蒙东电网'
    assert schema['relations_by_type_field'][('substation', 'GRID_ID')][0]['target_type'] == 'power_grid'


def test_general_pi_posts_observations_to_api_without_db_credentials(monkeypatch, tmp_path) -> None:
    from capstone_agent import general_pi_server

    posted: list[tuple[str, dict, dict]] = []

    class _FakeResponse:
        is_success = True
        status_code = 200

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url, *, json=None, headers=None):
            posted.append((url, json, headers))
            return _FakeResponse()

    monkeypatch.setattr(general_pi_server.httpx, 'Client', _FakeClient)
    general_pi_server._post_gateway_observation(
        'http://api:8766',
        'secret-operator-token',
        {'schema': 'capstone-gateway-observation/1', 'workspace': 'enterprise'},
    )
    assert posted == [(
        'http://api:8766/api/v1/internal/gateway-observations',
        {'schema': 'capstone-gateway-observation/1', 'workspace': 'enterprise'},
        {'Authorization': 'Bearer secret-operator-token'},
    )]


def test_internal_gateway_observation_rejects_unauthenticated_and_public_demo() -> None:
    app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token='hosted-secret',
        allowed_hosts={'localhost'},
        allowed_origins={'http://localhost:5173'},
        thread_service=_service(),
        thread_open_access=True,
        public_demo=True,
    )
    with TestClient(app, base_url='http://localhost') as client:
        # Even when thread_open_access=True, internal endpoint rejects unauthenticated callers.
        assert client.post('/api/v1/internal/gateway-observations', json={}).status_code == 401
        assert client.post(
            '/api/v1/internal/gateway-observations',
            headers={'Authorization': 'Bearer hosted-secret'},
            json={'schema': 'wrong'},
        ).status_code == 503  # no PG map store wired for InMemoryThreadService


def test_postgres_gateway_map_shared_across_lanes_and_supports_slice_refs() -> None:
    dsn = _pg_dsn()
    stable_svc = PostgresThreadService(dsn, execution_lane='stable', executor_node_id='stable-1')
    canary_svc = PostgresThreadService(dsn, execution_lane='canary', executor_node_id='canary-1')
    stable_svc.initialize()
    pg_map = PostgresGatewayMapStore(dsn)
    pg_map.initialize()

    ws = 'ws_gwmap_' + uuid.uuid4().hex[:8]
    thread_id = 'thr_gwmap_' + uuid.uuid4().hex[:10]
    binding = {'connection_id': 'conn_' + uuid.uuid4().hex[:6], 'instance_id': 'inst_dky3'}
    try:
        stable_svc.create_thread(_snapshot(thread_id), workspace_name=ws)
        stable_svc.select_thread_gateway(thread_id, {**binding, 'locked': True})

        class _NoExecutor:
            def session_grid_source(self, *args, **kwargs):
                raise AssertionError('PG gateway-map read must not require general-pi round-trip')

            def thread_gateway_publication(self, *args, **kwargs):
                raise AssertionError('Saved binding must be used directly for PG gateway-map')

        stable_app = create_host_app(
            _Ledger(),
            WorkerRegistry(()),
            operator_token='hosted-secret',
            allowed_hosts={'localhost'},
            allowed_origins={'http://localhost:5173'},
            thread_service=stable_svc,
            native_artifact_executor=_NoExecutor(),
            execution_lane='stable',
        )
        canary_app = create_host_app(
            _Ledger(),
            WorkerRegistry(()),
            operator_token='hosted-secret',
            allowed_hosts={'localhost'},
            allowed_origins={'http://localhost:5173'},
            thread_service=canary_svc,
            native_artifact_executor=_NoExecutor(),
            execution_lane='canary',
        )
        auth = {'Authorization': 'Bearer hosted-secret', 'Capstone-Thread-Version': '2', 'Capstone-Workspace': ws}

        with TestClient(stable_app, base_url='http://localhost') as s_client, \
             TestClient(canary_app, base_url='http://localhost') as c_client:
            # 1. Stable posts catalog + grid object + substation candidate.
            catalog_payload = {
                'schema': 'capstone-gateway-observation/1',
                'workspace': ws,
                'binding': binding,
                'thread_id': thread_id,
                'attempt_id': 'attempt_s1',
                'receipt': {'tool': 'describe_catalog', 'tool_call_id': 'call_cat', 'observed_at': '2026-12-05T01:00:00Z', 'output_sha256': 'a' * 64},
                'content': {
                    'status': 'ok',
                    'data': {
                        'source_instance': '蒙东电网',
                        'object_types': [
                            {
                                'object_type': 'substation',
                                'label': '变电站',
                                'source_table': 'SG_DEV_SUBSTATION_B',
                                'relations': [{'relation': 'belongs_to_grid', 'source_field': 'GRID_ID', 'target_object_types': ['power_grid']}],
                            },
                            {'object_type': 'power_grid', 'label': '电网', 'source_table': 'SG_SYS_GRID'},
                        ],
                        'object': {
                            'object_ref': {'source_instance': '蒙东电网', 'object_type': 'power_grid', 'object_id': 'GRID_MD'},
                            'name': '蒙东电网',
                        },
                    },
                },
            }
            res1 = s_client.post('/api/v1/internal/gateway-observations', headers={'Authorization': 'Bearer hosted-secret'}, json=catalog_payload)
            assert res1.status_code == 200 and res1.json()['items'] >= 3

            # 2. Canary observes a slice-view with source_refs linking 青山500kV变电站 -> 蒙东电网.
            slice_payload = {
                'schema': 'capstone-gateway-observation/1',
                'workspace': ws,
                'binding': binding,
                'thread_id': thread_id,
                'attempt_id': 'attempt_c1',
                'receipt': {'tool': 'run_slice_view', 'tool_call_id': 'call_slice', 'observed_at': '2026-12-05T02:00:00Z', 'output_sha256': 'b' * 64},
                'content': {
                    'status': 'ok',
                    'data': {
                        'records': [
                            {'ID': 'SUB_QS', 'NAME': '青山500kV变电站', 'GRID_ID': 'GRID_MD', 'VOLTAGE_KV': 500},
                        ],
                        'source_refs': [
                            {'table': 'SG_DEV_SUBSTATION_B', 'primary_key': {'ID': 'SUB_QS'}},
                        ],
                    },
                },
            }
            res2 = c_client.post('/api/v1/internal/gateway-observations', headers={'Authorization': 'Bearer hosted-secret'}, json=slice_payload)
            assert res2.status_code == 200 and res2.json()['items'] >= 2

            # 3. Stable reads the map directly from PostgreSQL without hitting general-pi and sees 青山500kV变电站!
            page = s_client.get(f'/api/v1/threads/{thread_id}/gateway-map', headers=auth)
            assert page.status_code == 200
            body = page.json()
            labels = {node['label']: node for node in body['nodes']}
            assert '青山500kV变电站' in labels
            assert labels['青山500kV变电站'].get('candidate') is not True
            assert labels['青山500kV变电站']['source_receipt']['thread_id'] == thread_id
            assert any(edge['relation'] == 'belongs_to_grid' for edge in body['edges'])
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute('DELETE FROM capstone_threads WHERE thread_id = %s', (thread_id,))
            conn.execute('DELETE FROM capstone_gateway_map_items WHERE workspace = %s', (ws,))


def test_sqlite_to_pg_migration_tool_is_idempotent(tmp_path: Path) -> None:
    dsn = _pg_dsn()
    ws = 'ws_mig_' + uuid.uuid4().hex[:8]
    binding = {'connection_id': 'conn_' + uuid.uuid4().hex[:6], 'instance_id': 'inst_mig'}

    sqlite_map = tmp_path / 'gateway-map.sqlite3'
    store = GatewayMapStore(sqlite_map)
    store.observe(
        ws,
        binding,
        {'status': 'ok', 'data': {'objects': [
            {'object_ref': {'source_instance': '蒙东', 'object_type': 'substation', 'object_id': 'S1'}, 'name': '青山500kV变电站'},
        ]}},
        {'tool': 'find_business_objects', 'tool_call_id': 'call_1', 'observed_at': '2026-12-05T01:00:00Z', 'output_sha256': 'c' * 64},
        thread_id='thr_mig_1',
        attempt_id='att_mig_1',
    )

    sqlite_calls = tmp_path / 'gateway-session-calls.sqlite3'
    journal = SessionCallJournal(sqlite_calls)
    journal.reserve(
        workspace=ws,
        thread_id='thr_mig_1',
        attempt_id='att_mig_1',
        operation='task_1:call_1',
        binding={'connection_id': binding['connection_id'], 'instance_id': binding['instance_id'], 'workspace_id': 'w1', 'investigation_id': 'i1', 'binding_handle': 'bh1'},
        tool='find_business_objects',
        arguments={'q': '青山'},
        client_call_id='cc_1',
    )

    root = Path(__file__).resolve().parents[3]
    script = root / 'tools' / 'migrate_gateway_sqlite_to_pg.py'
    try:
        first = subprocess.run(
            [sys.executable, str(script), '--dsn', dsn, '--sqlite-map', str(sqlite_map), '--sqlite-calls', str(sqlite_calls)],
            capture_output=True, text=True, check=True,
        )
        receipt1 = json.loads(first.stdout)
        assert receipt1['gateway_map']['imported'] == 1
        assert receipt1['session_calls']['imported'] == 1

        # Second run must be completely idempotent.
        second = subprocess.run(
            [sys.executable, str(script), '--dsn', dsn, '--sqlite-map', str(sqlite_map), '--sqlite-calls', str(sqlite_calls)],
            capture_output=True, text=True, check=True,
        )
        receipt2 = json.loads(second.stdout)
        assert receipt2['gateway_map']['imported'] == 0
        assert receipt2['gateway_map']['updated'] == 0
        assert receipt2['gateway_map']['skipped'] == 1
        assert receipt2['session_calls']['imported'] == 0
        assert receipt2['session_calls']['skipped'] == 1

        pg_store = PostgresGatewayMapStore(dsn)
        page = pg_store.page(ws, binding)
        assert any(n['label'] == '青山500kV变电站' for n in page['nodes'])
        calls = pg_store.session_calls(ws, 'thr_mig_1', ['att_mig_1'])
        assert len(calls) == 1 and calls[0]['client_call_id'] == 'cc_1'
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute('DELETE FROM capstone_gateway_map_items WHERE workspace = %s', (ws,))
            conn.execute('DELETE FROM capstone_gateway_session_calls WHERE workspace = %s', (ws,))
