"""Tests for P1 and P2 domain-neutral capabilities: spillover, retrieval plans, action proposals, knowledge API, and data profiling."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import threading

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import httpx
import pytest

from capstone_agent.action_proposals import (
    SCHEMA as PROPOSAL_SCHEMA,
    checked_action_proposal,
    register_action_proposal_routes,
)
from capstone_agent.alignment_memory import SqliteAlignmentCardStore
from capstone_agent.data_gateway_mcp import GatewayError, encode, fingerprint
from capstone_agent.data_profiling import PROFILE_SCHEMA, extract_tabular_data, profile_table_data
from capstone_agent.gateway_connections_runtime import invoke_readonly_gateway_tool
from capstone_agent.gateway_discovery_map import GatewayMapStore
from capstone_agent.gateway_retrieval_plan import (
    DATA_HANDLE_SCHEMA,
    RETRIEVAL_RECEIPT_SCHEMA,
    ReadonlyArtifactStore,
    render_args_template,
)
from capstone_agent.general_pi_server import GeneralPiHost, make_server
from capstone_agent.grid_source_http import register_grid_source_routes
from capstone_agent.thread_protocol import EventEnvelope
from test_unscoped_research_intent import governed_executor, open_store


class _PlanMCPClient:
    def __init__(self, responder):
        self.calls: list[tuple[str, dict]] = []
        self._responder = responder

    async def call(self, name: str, arguments: dict, catalog: dict):
        self.calls.append((name, deepcopy(arguments)))
        return self._responder(name, arguments, catalog)


class _PlanAccess:
    def __init__(self, connection_id: str, tools: dict, responder):
        self.connection_id = connection_id
        self.client = _PlanMCPClient(responder)
        self.catalog = {
            'revision': 'cat-plan-1',
            'tools': deepcopy(tools),
            'tool_hashes': {k: fingerprint(v) for k, v in tools.items()},
        }

    def publication(self):
        return {
            'available': True,
            'catalog': self.catalog,
            'identity': {'instance_id': 'inst-plan-1', 'instance_name': self.connection_id},
        }


class _PlanRegistry:
    def __init__(self, accesses: dict[str, _PlanAccess]):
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
            'revision': 3,
            'checking': False,
            'selected_id': self.selected,
            'entries': [
                {'id': cid, 'label': cid, 'url': f'https://gw.internal/{cid}/mcp', 'status': 'connected'}
                for cid in self.accesses
            ],
        }


def _plan_tools():
    return {
        'gw_query_rows': {
            'name': 'query_rows',
            'annotations': {'readOnlyHint': True, 'destructiveHint': False},
            'progressive': {'tool_contract_revision': 'rev-rows-1'},
            'inputSchema': {'type': 'object'},
        },
        'gw_big_table': {
            'name': 'big_table',
            'annotations': {'readOnlyHint': True, 'destructiveHint': False},
            'progressive': {'tool_contract_revision': 'rev-big-1'},
            'inputSchema': {'type': 'object'},
        },
        'gw_blob': {
            'name': 'get_blob',
            'annotations': {'readOnlyHint': True, 'destructiveHint': False},
            'inputSchema': {'type': 'object'},
        },
        'gw_write': {
            'name': 'write_rows',
            'annotations': {'readOnlyHint': False, 'destructiveHint': True},
            'inputSchema': {'type': 'object'},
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
    return server, thread, f'http://127.0.0.1:{server.server_port}'


def test_p1_spillover_artifacts_and_retrieval_plan(tmp_path: Path):
    def _responder(name, arguments, _catalog):
        if name == 'gw_big_table':
            rows = [[f'id_{i}', i, f'2026-07-0{(i % 9) + 1}T00:00:00Z'] for i in range(60)]
            return {
                'isError': False,
                'structuredContent': {
                    'status': 'ok',
                    'columns': ['id', 'mw', 'ts'],
                    'rows': rows,
                },
            }
        if name == 'gw_query_rows':
            if arguments.get('empty'):
                return {'isError': False, 'structuredContent': {'status': 'ok', 'columns': ['id', 'val'], 'rows': []}}
            return {
                'isError': False,
                'structuredContent': {
                    'status': 'ok',
                    'columns': ['id', 'val'],
                    'rows': [['a', 10], ['b', 20]],
                },
            }
        return {'isError': False, 'structuredContent': {'status': 'ok', 'text': 'not-a-table'}}

    access = _PlanAccess('conn-main', _plan_tools(), _responder)
    registry = _PlanRegistry({'conn-main': access})

    # Direct unit test of spillover bound
    store = ReadonlyArtifactStore(tmp_path / 'rart')
    with pytest.raises(GatewayError, match='gateway_response_too_large'):
        invoke_readonly_gateway_tool(
            registry,
            {'connection_id': 'conn-main', 'tool_name': 'gw_big_table', 'arguments': {}},
            max_response_bytes=128,
            artifact_store=store,
        )
    spilled = invoke_readonly_gateway_tool(
        registry,
        {
            'connection_id': 'conn-main',
            'tool_name': 'gw_big_table',
            'arguments': {},
            'allow_artifact_spillover': True,
        },
        max_response_bytes=128,
        artifact_store=store,
    )
    assert spilled['spilled'] is True
    assert spilled['result'] is None
    assert spilled['artifact_ref']['artifact_id'].startswith('rart_')
    assert spilled['schema_summary']['row_count'] == 60
    assert spilled['schema_summary']['columns'] == ['id', 'mw', 'ts']

    # Template safety: exact placeholder works; partial interpolation fails closed
    rendered = render_args_template({'ids': '${station_ids}', 'nested': {'p': '${params.prov}'}}, {'station_ids': ['S1'], 'prov': 'AH'})
    assert rendered == {'ids': ['S1'], 'nested': {'p': 'AH'}}
    with pytest.raises(GatewayError, match='gateway_connection_input_invalid'):
        render_args_template({'sql': 'SELECT * WHERE id=${station_ids}'}, {'station_ids': '1'})

    server, thread, origin = _start_server(tmp_path / 'srv', registry=registry)
    headers = {'Authorization': 'Bearer ctrl-secret'}
    try:
        # Capability advertisement includes retrieval_plan_supported & data_profile_supported
        ready = httpx.get(origin + '/health/ready', headers=headers).json()
        assert ready['capability']['retrieval_plan_supported'] is True
        assert ready['capability']['data_profile_supported'] is True

        # Execute multi-step retrieval plan
        r_plan = httpx.post(
            origin + '/gateway-connections/run-retrieval-plan',
            headers=headers,
            json={
                'params': {'station': 'S1'},
                'steps': [
                    {
                        'step_id': 'step_meta',
                        'connection_id': 'conn-main',
                        'tool_name': 'query_rows',
                        'args_template': {'station': '${station}'},
                        'required_columns': ['id', 'val'],
                        'on_empty': 'fail_step',
                    },
                    {
                        'step_id': 'step_big',
                        'connection_id': 'conn-main',
                        'tool_name': 'gw_big_table',
                        'args_template': {},
                        'required_columns': ['id', 'mw', 'ts'],
                    },
                ],
            },
        )
        assert r_plan.status_code == 200
        body = r_plan.json()
        assert body['schema'] == RETRIEVAL_RECEIPT_SCHEMA
        assert body['ok'] is True and body['status'] == 'ok'
        assert body['data_handles']['step_meta']['schema'] == DATA_HANDLE_SCHEMA
        assert body['data_handles']['step_meta']['source_kind'] == 'gateway_readonly_inline'
        assert body['steps'][0]['schema_summary']['columns'] == ['id', 'val']

        # Missing required column triggers contract_drift
        r_drift = httpx.post(
            origin + '/gateway-connections/run-retrieval-plan',
            headers=headers,
            json={
                'steps': [
                    {
                        'step_id': 'step_col_check',
                        'connection_id': 'conn-main',
                        'tool_name': 'gw_query_rows',
                        'required_columns': ['id', 'MISSING_COL'],
                    }
                ],
            },
        )
        assert r_drift.status_code == 200
        d_body = r_drift.json()
        assert d_body['ok'] is False and d_body['status'] == 'drifted'
        assert d_body['steps'][0]['status'] == 'contract_drift'
        assert d_body['steps'][0]['drift_reason'] == 'missing_columns:MISSING_COL'

        # Read-only artifact endpoint auth & fetch via HTTP server store
        # Seed one artifact directly in server's readonly-artifacts dir by calling put via helper or testing missing/auth
        assert httpx.get(origin + '/gateway-connections/readonly-artifacts/rart_' + '0' * 24).status_code == 401
        assert httpx.get(origin + '/gateway-connections/readonly-artifacts/bad-id', headers=headers).status_code == 400
        assert httpx.get(origin + '/gateway-connections/readonly-artifacts/rart_' + '0' * 24, headers=headers).status_code == 404

        # P2-1 Data profiling endpoint
        r_prof = httpx.post(
            origin + '/gateway-connections/profile-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_big_table', 'arguments': {}},
        )
        assert r_prof.status_code == 200
        prof = r_prof.json()
        assert prof['schema'] == PROFILE_SCHEMA
        assert prof['profile']['row_count'] == 60
        assert prof['profile']['key_candidates'] == ['id', 'mw']
        assert prof['profile']['time_coverage']['column'] == 'ts'
        cols = {c['name']: c for c in prof['profile']['columns']}
        assert cols['mw']['numeric']['zero_count'] == 1
        assert cols['mw']['numeric']['min'] == 0.0
        assert cols['mw']['numeric']['max'] == 59.0

        # Non-readonly tool blocked (403); non-tabular output returns 422
        assert httpx.post(
            origin + '/gateway-connections/profile-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_write'},
        ).status_code == 403
        r_nontab = httpx.post(
            origin + '/gateway-connections/profile-readonly',
            headers=headers,
            json={'connection_id': 'conn-main', 'tool_name': 'gw_blob'},
        )
        assert r_nontab.status_code == 422
        assert r_nontab.json() == {'error': 'gateway_output_not_tabular'}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_p1_action_proposals_lifecycle_and_http_routes():
    prop = checked_action_proposal({
        'proposal_id': 'prop_scope_1',
        'action_type': 'update_draft_scope',
        'title': 'Update Scope S1',
        'summary': 'Selected S1 for July',
        'payload': {'station_ids': ['S1']},
        'provenance_refs': ['call_1'],
    })
    assert prop['schema'] == PROPOSAL_SCHEMA

    store = open_store(governed_executor())
    tid = 'thr_unscoped'
    store._events.append(
        EventEnvelope.from_document({
            'event_id': 'evt_prop_1',
            'event_seq': store._snapshot.last_event_seq + 1,
            'event_type': 'runtime_event',
            'event_version': 1,
            'thread_id': tid,
            'run_id': store._snapshot.run.run_id,
            'turn_id': 'turn_1',
            'attempt_id': 'att_1',
            'model_context_id': None,
            'selection_revision': None,
            'occurred_at': '2026-12-10T00:00:00Z',
            'visibility': 'public',
            'payload': {'task_id': 't-1', 'native_type': 'tool_execution_end', 'action_proposal': prop},
        })
    )
    store._snapshot = replace(store._snapshot, last_event_seq=store._snapshot.last_event_seq + 1)

    app = FastAPI()

    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer ok-token':
            raise HTTPException(403, 'forbidden')

    register_action_proposal_routes(app, service=store, authorize=authorize)
    with TestClient(app) as client:
        assert client.get(f'/api/v1/threads/{tid}/proposals').status_code == 403
        r_list = client.get(f'/api/v1/threads/{tid}/proposals', headers={'Authorization': 'Bearer ok-token'})
        assert r_list.status_code == 200
        assert len(r_list.json()['items']) == 1
        assert r_list.json()['items'][0]['status'] == 'pending'

        # Apply idempotently, then verify conflicting transition returns 409
        r_apply = client.post(
            f'/api/v1/threads/{tid}/proposals/prop_scope_1/resolve',
            headers={'Authorization': 'Bearer ok-token'},
            json={'status': 'applied', 'note': 'Confirmed by reviewer'},
        )
        assert r_apply.status_code == 200
        assert r_apply.json()['proposal']['status'] == 'applied'
        assert client.post(
            f'/api/v1/threads/{tid}/proposals/prop_scope_1/resolve',
            headers={'Authorization': 'Bearer ok-token'},
            json={'status': 'applied'},
        ).status_code == 200
        assert client.post(
            f'/api/v1/threads/{tid}/proposals/prop_scope_1/resolve',
            headers={'Authorization': 'Bearer ok-token'},
            json={'status': 'dismissed'},
        ).status_code == 409
        assert client.post(
            f'/api/v1/threads/{tid}/proposals/prop_missing/resolve',
            headers={'Authorization': 'Bearer ok-token'},
            json={'status': 'applied'},
        ).status_code == 404


def test_p1_external_gateway_knowledge_routes(tmp_path: Path):
    map_store = GatewayMapStore(tmp_path / 'map.sqlite3')
    card_store = SqliteAlignmentCardStore(tmp_path / 'cards.sqlite3')
    binding = {'connection_id': 'conn-bus', 'instance_id': 'inst-bus'}
    map_store.observe(
        'default',
        binding,
        {
            'status': 'ok',
            'data': {
                'objects': [
                    {
                        'object_ref': {
                            'source_instance': 'inst-bus',
                            'object_type': 'generator',
                            'object_id': 'gen_alpha',
                        },
                        'name': 'Alpha Hydro',
                        'object_type_label': 'Generator',
                    }
                ],
            },
        },
        {'tool': 'gateway_directory', 'tool_call_id': 'c1', 'observed_at': '2026-12-10T00:00:00Z', 'output_sha256': 'x' * 64},
    )
    card_store.save(
        'default',
        binding,
        {
            'schema': 'capstone-alignment-card/1',
            'intent_summary': 'Alpha Hydro rating table',
            'decisions': [{'title': 'Source', 'choice_labels': ['SG_DEV_GENERATOR_B']}],
            'anchors': [{'label': 'Station', 'value': 'Alpha Hydro'}],
            'source': {'thread_id': 'thr_1', 'attempt_id': 'att_1', 'checkpoint_id': 'acp_' + 'a' * 20},
        },
    )

    app = FastAPI()

    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer ok-token':
            raise HTTPException(403, 'forbidden')
        request.state.workspace_name = 'default'

    register_grid_source_routes(
        app,
        executor_provider=lambda: None,
        authorize=authorize,
        gateway_map_store=map_store,
        alignment_card_store=card_store,
    )
    headers = {'Authorization': 'Bearer ok-token'}
    with TestClient(app) as client:
        assert client.get('/api/v1/gateway-knowledge/map').status_code == 403
        r_map = client.get(
            '/api/v1/gateway-knowledge/map?connection_id=conn-bus&instance_id=inst-bus',
            headers=headers,
        )
        assert r_map.status_code == 200
        assert any(node.get('label') == 'Alpha Hydro' for node in r_map.json()['nodes'])

        r_cards = client.get(
            '/api/v1/gateway-knowledge/alignment-cards?connection_id=conn-bus&instance_id=inst-bus',
            headers=headers,
        )
        assert r_cards.status_code == 200
        assert len(r_cards.json()['cards']) == 1

        r_recall = client.get(
            '/api/v1/gateway-knowledge/recall?connection_id=conn-bus&instance_id=inst-bus&q=Alpha%20Hydro',
            headers=headers,
        )
        assert r_recall.status_code == 200
        rec = r_recall.json()
        assert rec['schema'] == 'capstone-gateway-knowledge-recall/1'
        assert 'Alpha Hydro' in rec['prior_text']
        assert len(rec['card_ids']) == 1

        assert client.get(
            '/api/v1/gateway-knowledge/map?connection_id=only-one',
            headers=headers,
        ).status_code == 400


def test_p2_tabular_profiling_helpers():
    cols, rows = extract_tabular_data({
        'records': [
            {'unit': 'U1', 'mw': 0, 'ok': True, 'dt': '2026-07-01'},
            {'unit': 'U2', 'mw': 10.5, 'ok': False, 'dt': '2026-07-02'},
            {'unit': 'U3', 'mw': None, 'ok': True, 'dt': ''},
        ]
    })
    assert cols == ['unit', 'mw', 'ok', 'dt']
    prof = profile_table_data(cols, rows)
    assert prof['key_candidates'] == ['unit']
    assert prof['time_coverage'] == {
        'column': 'dt',
        'min_timestamp': '2026-07-01',
        'max_timestamp': '2026-07-02',
        'distinct_timestamps': 2,
    }
    col_map = {c['name']: c for c in prof['columns']}
    assert col_map['mw']['null_count'] == 1
    assert col_map['mw']['numeric']['zero_count'] == 1
    assert col_map['ok']['inferred_type'] == 'boolean'
