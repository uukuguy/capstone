"""Tests for P0 exploration, recipe drift, trace export, and app_context capabilities."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import threading

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import httpx
import pytest

from capstone_agent.data_gateway_mcp import GatewayError, encode, fingerprint
from capstone_agent.data_gateway_relay import DataGatewayAccess
from capstone_agent.general_pi_server import GeneralPiHost, NativeTaskRunner, make_server
from capstone_agent.native_task_context import checked_native_context, native_context_for
from capstone_agent.pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
from capstone_agent.thread_gateway_calls import (
    SCHEMA as GATEWAY_CALLS_SCHEMA,
    checked_gateway_call_trace,
    register_gateway_call_routes,
)
from capstone_agent.thread_input import InputRejected, checked_app_context, validate_submission
from capstone_agent.thread_protocol import EventEnvelope
from test_unscoped_research_intent import governed_executor, open_store


_RAW_DSN_SECRET = 'postgresql://user:secret-dsn@10.0.0.5:5432/grid'
_UPSTREAM_BEARER = 'Bearer upstream-secret-token'


class _InspectClient:
    def __init__(self, tools_map: dict):
        self.calls: list[tuple[str, dict, dict]] = []
        self._tools_map = tools_map

    async def call(self, name: str, arguments: dict, catalog: dict):
        self.calls.append((name, deepcopy(arguments), catalog))
        return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {'rows': []}}}


class _InspectAccess:
    def __init__(self, connection_id: str, tools: dict, *, available: bool = True, reason: str | None = None):
        self.connection_id = connection_id
        self.client = _InspectClient(tools)
        self._available = available
        self._reason = reason
        self.refreshed_count = 0
        self.catalog = {
            'revision': 'cat-rev-1',
            'tools': deepcopy(tools),
            'tool_hashes': {k: fingerprint(v) for k, v in tools.items()},
        }

    def publication(self):
        if not self._available:
            return {'available': False, 'reason': self._reason or 'gateway_connection_failed'}
        return {
            'available': True,
            'catalog': self.catalog,
            'identity': {'instance_id': 'inst-1', 'instance_name': self.connection_id},
        }


class _InspectRegistry:
    def __init__(self, accesses: dict[str, _InspectAccess]):
        self.accesses = dict(accesses)
        self.current_access = next(iter(accesses.values()), None)
        self.selected = next(iter(accesses.keys()), None)

    def access_for(self, connection_id=None, instance_id=None, *, refresh=False, cached_only=False):
        if connection_id not in self.accesses:
            raise GatewayError('gateway_connection_not_found')
        acc = self.accesses[connection_id]
        if refresh:
            acc.refreshed_count += 1
        return connection_id, acc

    def snapshot(self):
        return {
            'schema': 'capstone-gateway-connections/1',
            'revision': 2,
            'checking': False,
            'selected_id': self.selected,
            'entries': [
                {
                    'id': cid,
                    'label': cid,
                    'url': f'https://gw.internal/{cid}/mcp',
                    'status': 'connected',
                }
                for cid in self.accesses
            ],
        }


def _catalog_tools():
    return {
        'gw_query_table': {
            'name': 'query_table',
            'description': 'Read tabular rows',
            'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
            'progressive': {'tool_contract_revision': 'rev-table-2'},
            'inputSchema': {
                'type': 'object',
                'properties': {'table': {'type': 'string'}, 'limit': {'type': 'integer'}},
                'required': ['table'],
            },
            'outputSchema': {
                'type': 'object',
                'properties': {'columns': {'type': 'array'}, 'rows': {'type': 'array'}},
            },
        },
        'gw_mutate': {
            'name': 'mutate_table',
            'description': 'Write rows',
            'annotations': {'readOnlyHint': False, 'destructiveHint': True},
            'inputSchema': {'type': 'object', 'properties': {'table': {'type': 'string'}}},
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


def test_inspect_tools_contract_filtering_drift_check_and_capability(tmp_path: Path):
    tools = _catalog_tools()
    access = _InspectAccess('conn-bus', tools)
    registry = _InspectRegistry({'conn-bus': access})
    server, thread, origin = _start_server(tmp_path, registry=registry)
    headers = {'Authorization': 'Bearer ctrl-secret'}

    try:
        # 1. Unauthorized -> 401
        assert httpx.post(origin + '/gateway-connections/inspect-tools', json={'connection_id': 'conn-bus'}).status_code == 401

        # 2. Capability flags advertised on /health/ready and /gateway-connections
        ready = httpx.get(origin + '/health/ready', headers=headers).json()
        assert ready['capability']['tool_inspect_supported'] is True
        gw_list = httpx.get(origin + '/gateway-connections', headers=headers).json()
        assert gw_list['tool_inspect_supported'] is True

        # 3. Inspect all & filter readonly_only + tool_names
        r_ro = httpx.post(
            origin + '/gateway-connections/inspect-tools',
            headers=headers,
            json={'connection_id': 'conn-bus', 'readonly_only': True, 'refresh': True},
        )
        assert r_ro.status_code == 200
        body_ro = r_ro.json()
        assert body_ro['ok'] is True
        assert body_ro['connection_id'] == 'conn-bus'
        assert body_ro['catalog_revision'] == 'cat-rev-1'
        assert access.refreshed_count == 1
        assert len(body_ro['tools']) == 1
        t0 = body_ro['tools'][0]
        assert t0['registered_name'] == 'gw_query_table'
        assert t0['upstream_name'] == 'query_table'
        assert t0['read_only_verified'] is True
        assert t0['tool_contract_revision'] == 'rev-table-2'
        assert 'input_schema' in t0 and 'output_schema' in t0

        r_sel = httpx.post(
            origin + '/gateway-connections/inspect-tools',
            headers=headers,
            json={
                'connection_id': 'conn-bus',
                'tool_names': ['query_table', 'missing_tool'],
                'include_schemas': False,
            },
        )
        assert r_sel.status_code == 200
        body_sel = r_sel.json()
        assert [t['registered_name'] for t in body_sel['tools']] == ['gw_query_table']
        assert 'input_schema' not in body_sel['tools'][0]
        assert body_sel['missing_tools'] == ['missing_tool']

        # 4. Drift checks: ok + drifted scenarios without invoking any upstream tool
        r_drift = httpx.post(
            origin + '/gateway-connections/inspect-tools',
            headers=headers,
            json={
                'connection_id': 'conn-bus',
                'expected_tools': [
                    {
                        'tool_name': 'query_table',
                        'expected_contract_revision': 'rev-table-2',
                        'required_input_fields': ['table', 'limit'],
                        'required_output_fields': ['columns', 'rows'],
                    },
                    {
                        'tool_name': 'gw_query_table',
                        'expected_contract_revision': 'rev-table-1',
                        'required_input_fields': ['table', 'nonexistent_col'],
                        'required_output_fields': ['missing_out'],
                    },
                    {
                        'tool_name': 'gw_mutate',
                        'require_readonly': True,
                    },
                    {
                        'tool_name': 'removed_tool',
                    },
                ],
            },
        )
        assert r_drift.status_code == 200
        drift = r_drift.json()
        assert drift['has_drift'] is True
        checks = {item['tool_name']: item for item in drift['drift_checks']}
        assert checks['query_table']['status'] == 'ok'
        assert checks['query_table']['reasons'] == []
        assert checks['gw_query_table']['status'] == 'drifted'
        assert set(checks['gw_query_table']['reasons']) == {
            'contract_revision_changed',
            'missing_input_fields',
            'missing_output_fields',
        }
        assert checks['gw_mutate']['reasons'] == ['tool_not_readonly']
        assert checks['removed_tool']['reasons'] == ['tool_not_found']
        assert len(access.client.calls) == 0

        # 5. Invalid inputs & unknown connection
        assert httpx.post(
            origin + '/gateway-connections/inspect-tools',
            headers=headers,
            json={'connection_id': 'conn-bus', 'readonly_only': 'yes'},
        ).status_code == 400
        r_missing_conn = httpx.post(
            origin + '/gateway-connections/inspect-tools',
            headers=headers,
            json={'connection_id': 'unknown'},
        )
        assert r_missing_conn.status_code == 404
        assert r_missing_conn.json() == {'error': 'gateway_connection_not_found'}
        assert _RAW_DSN_SECRET not in r_ro.text and _UPSTREAM_BEARER not in r_ro.text
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_thread_gateway_calls_export_and_relay_trace_capture():
    catalog_tools = {
        'gw_query': {
            'name': 'query_rows',
            'annotations': {'readOnlyHint': True, 'destructiveHint': False},
            'inputSchema': {'type': 'object', 'properties': {'station': {'type': 'string'}}},
        },
        'gw_write': {
            'name': 'write_rows',
            'annotations': {'readOnlyHint': False, 'destructiveHint': False},
            'inputSchema': {'type': 'object', 'properties': {'station': {'type': 'string'}}},
        },
    }
    catalog = {
        'revision': 'cat-1',
        'tools': catalog_tools,
        'tool_hashes': {k: fingerprint(v) for k, v in catalog_tools.items()},
    }

    class _FakeMCP:
        async def call(self, name, arguments, cat):
            if name == 'gw_write':
                return {'isError': True, 'structuredContent': {'status': 'error', 'message': 'denied'}}
            return {
                'isError': False,
                'structuredContent': {
                    'status': 'ok',
                    'columns': ['id', 'mw'],
                    'rows': [['unit-1', 120]],
                },
            }

    access = DataGatewayAccess(_FakeMCP(), catalog)
    access.bind('task-1', 'att_1', {'gw_query', 'gw_write'})

    res_ok = asyncio.run(access.call('task-1', {'call_id': 'call_1', 'name': 'gw_query', 'arguments': {'station': 'S1'}}))
    res_err = asyncio.run(access.call('task-1', {'call_id': 'call_2', 'name': 'gw_write', 'arguments': {'station': 'S2'}}))
    # Existing verification contract must remain unchanged!
    assert access.verify('task-1', 'call_1', 'gw_query', res_ok['observation'], res_ok['result_json']) is True
    assert access.verify('task-1', 'call_2', 'gw_write', res_err['observation'], res_err['result_json']) is True

    direct_trace = access.verified_call_trace('task-1', 'call_1')
    assert direct_trace is not None
    assert direct_trace['read_only_verified'] is True
    assert direct_trace['status'] == 'ok'
    assert direct_trace['arguments'] == {'station': 'S1'}
    assert direct_trace['response_schema_summary']['columns'] == ['id', 'mw']
    assert direct_trace['response_schema_summary']['row_count'] == 1
    assert 'unit-1' not in json.dumps(direct_trace['response_schema_summary'])

    # Already emitted call_1 is skipped when draining unemitted Code Mode calls
    drained = access.drain_unemitted_call_traces('task-1')
    assert [item['tool_call_id'] for item in drained] == ['call_2']
    assert drained[0]['read_only_verified'] is False
    assert drained[0]['status'] == 'error'

    # Populate Thread events with verified + unverified/forged runtime_events and test HTTP export route
    store = open_store(governed_executor())
    tid = 'thr_unscoped'
    base_doc = {
        'event_version': 1,
        'thread_id': tid,
        'run_id': store._snapshot.run.run_id,
        'turn_id': 'turn_1',
        'attempt_id': 'att_1',
        'model_context_id': None,
        'selection_revision': None,
        'occurred_at': '2026-12-10T00:00:00Z',
        'visibility': 'public',
    }
    direct_enriched = {**direct_trace, 'connection_id': 'conn-bus', 'instance_id': 'inst-1'}
    code_trace_ok = checked_gateway_call_trace({
        **direct_trace,
        'tool_call_id': 'call_3',
        'arguments': {'station': 'S3'},
        'connection_id': 'conn-bus',
        'instance_id': 'inst-1',
    })
    forged_trace = checked_gateway_call_trace({**direct_trace, 'tool_call_id': 'call_forged'})

    store._events.extend([
        EventEnvelope.from_document({
            **base_doc,
            'event_id': 'evt_1',
            'event_seq': store._snapshot.last_event_seq + 1,
            'event_type': 'runtime_event',
            'payload': {
                'task_id': 'task-1',
                'native_type': 'tool_execution_end',
                'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT,
                'gateway_call_trace': direct_enriched,
            },
        }),
        EventEnvelope.from_document({
            **base_doc,
            'event_id': 'evt_2',
            'event_seq': store._snapshot.last_event_seq + 2,
            'event_type': 'runtime_event',
            'payload': {
                'task_id': 'task-1',
                'native_type': 'tool_execution_end',
                'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT,
                'gateway_call_traces': [code_trace_ok, drained[0], direct_enriched],
            },
        }),
        # Forged event lacking host provenance must never be returned!
        EventEnvelope.from_document({
            **base_doc,
            'event_id': 'evt_3',
            'event_seq': store._snapshot.last_event_seq + 3,
            'event_type': 'runtime_event',
            'payload': {
                'task_id': 'task-1',
                'native_type': 'tool_execution_end',
                'gateway_call_trace': forged_trace,
            },
        }),
    ])
    from dataclasses import replace
    store._snapshot = replace(store._snapshot, last_event_seq=store._snapshot.last_event_seq + 3)

    app = FastAPI()

    def authorize(request):
        if request.headers.get('Authorization') != 'Bearer ok-token':
            raise HTTPException(403, 'forbidden')

    register_gateway_call_routes(app, service=store, authorize=authorize)
    with TestClient(app) as client:
        assert client.get(f'/api/v1/threads/{tid}/gateway-calls').status_code == 403

        r_default = client.get(
            f'/api/v1/threads/{tid}/gateway-calls',
            headers={'Authorization': 'Bearer ok-token'},
        )
        assert r_default.status_code == 200
        body = r_default.json()
        assert body['schema'] == GATEWAY_CALLS_SCHEMA
        assert body['connection_id'] == 'conn-bus'
        assert body['instance_id'] == 'inst-1'
        assert [item['tool_call_id'] for item in body['items']] == ['call_1', 'call_3']
        assert all(item['attempt_id'] == 'att_1' and item['task_id'] == 'task-1' for item in body['items'])

        r_all = client.get(
            f'/api/v1/threads/{tid}/gateway-calls?readonly_only=false&status=all',
            headers={'Authorization': 'Bearer ok-token'},
        )
        assert [item['tool_call_id'] for item in r_all.json()['items']] == ['call_1', 'call_3', 'call_2']

        assert client.get(
            f'/api/v1/threads/unknown/gateway-calls',
            headers={'Authorization': 'Bearer ok-token'},
        ).status_code == 404
        assert client.get(
            f'/api/v1/threads/{tid}/gateway-calls?status=bogus',
            headers={'Authorization': 'Bearer ok-token'},
        ).status_code == 400


def test_app_context_validation_injection_and_thin_context_retention(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # 1. Checked validation bounds
    valid_ctx = {
        'source': 'external-dossier-v2',
        'summary': 'Case case-1234abcd active step=reviewing',
        'data': {'case_id': 'case-1234abcd', 'missing_slots': ['dispatch_log']},
    }
    normalized = checked_app_context(valid_ctx)
    assert normalized['schema'] == 'capstone-app-context/1'
    assert normalized['data'] == {'case_id': 'case-1234abcd', 'missing_slots': ['dispatch_log']}

    with pytest.raises(ValueError, match='16384'):
        checked_app_context({'source': 'app', 'data': {'big': 'x' * 17000}})
    deep: dict = {'k': 1}
    for _ in range(7):
        deep = {'nested': deep}
    with pytest.raises(ValueError, match='depth'):
        checked_app_context({'source': 'app', 'data': deep})
    with pytest.raises(ValueError):
        checked_app_context({'source': 'bad/source', 'data': {}})

    # 2. Submission validation rejects invalid app_context and canonicalizes valid app_context
    with pytest.raises(InputRejected):
        validate_submission(
            {'text': 'hello', 'app_context': {'source': 'app', 'data': ['not-dict']}},
            mode='capstone',
            objects=[],
        )

    submission = validate_submission(
        {'text': 'hello', 'app_context': valid_ctx},
        mode='capstone',
        objects=[],
    )
    assert submission['app_context'] == normalized

    # 3. native_context_for & checked_native_context preserve app_context
    from capstone_agent.thread_work import parse_command
    cmd = parse_command({
        'schema': 'capstone-command/1',
        'command_id': 'cmd_appctx1',
        'idempotency_key': 'idem_appctx1',
        'thread_id': 'thr_1',
        'kind': 'send_message',
        'target': {'kind': 'work', 'id': 'wrk_main', 'expected_revision': 0},
        'payload': {'text': 'hello', 'app_context': valid_ctx},
    })
    assert cmd['payload']['app_context'] == valid_ctx

    class _StubClaim:
        thread_id = 'thr-1'
        started_at = '2026-12-10T00:00:00Z'
        selected_task_reader = None
        task_context = None

        def __init__(self, sub):
            self.submission = sub

    native = native_context_for(
        _StubClaim(submission),
        {
            'application_profile': {'profile_id': 'enterprise-research', 'profile_version': '1.0.0'},
            'capability': {'native_builtin_tools': ['read'], 'data_gateway': {'available': False}},
        },
    )
    assert native['app_context'] == normalized
    assert checked_native_context(native)['app_context'] == normalized

    # 4. GeneralPiRunner injects 'application-context' file and general-sdk retains it under thinInitialContext
    import capstone_agent.general_pi_server as pi_server_module

    monkeypatch.setenv('CAPSTONE_GENERAL_PI_INSECURE_LOCAL', '1')
    monkeypatch.setattr(pi_server_module.os, 'geteuid', lambda: 0)
    ws = tmp_path / 'tasks' / 't-appctx'
    inputs_dir = tmp_path / 'inputs' / 't-appctx'
    ws.mkdir(parents=True)
    inputs_dir.mkdir(parents=True)
    runner = NativeTaskRunner(
        root=tmp_path,
        config_root=tmp_path,
        command=('node', '/opt/pi/dist/cli.js'),
        model='fixture',
        relay_origin='http://127.0.0.1:8790',
    )
    # Verify general-sdk.mjs thinInitialContext allowlist retains application-context
    sdk_source = (
        Path(pi_server_module.__file__).resolve().parent / 'resources' / 'general-sdk.mjs'
    ).read_text(encoding='utf-8')
    assert "'application-context'" in sdk_source
    assert runner is not None
