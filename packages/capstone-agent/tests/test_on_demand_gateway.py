"""Tests for on-demand data gateway binding, clearable default config, and lazy prior loading.

Covers the two formal invariants:
- G1 (Lazy session binding): Ordinary instructions never write `gateway_binding` on an
  unbound thread; only verified data-gateway access locks the thread to the active gateway.
- G2 (On-demand task gateway context & prior): Work-mode turns start with silent gateway
  discovery, zero Turn-0 gateway guidance files, and zero `prior_loaded` events until a
  `data_gateway_*` tool is loaded or invoked.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from capstone_agent.gateway_connections import GatewayConnectionRegistry
from capstone_agent.gateway_connections_http import register_gateway_connection_routes
from capstone_agent.native_work import configure_work
from capstone_agent.pi_delegation import HOST_VERIFIED_GATEWAY_EVENT, PiTaskRequest
from capstone_agent.thread_gateway import historical_binding, prepare_admission
from test_thread_gateway import empty_service, message, publication


def test_g1_ordinary_turns_leave_thread_gateway_free_until_gateway_access():
    """G1: Ordinary instructions leave gateway_binding=None; real gateway call locks it."""
    service, thread = empty_service()
    pub = publication(connection='local-default', instance='inst-default', revision='r1')

    # Turn 1: ordinary instruction with workspace default gateway available.
    receipt = service.submit_gateway_command(message(thread, 't1'), pub)
    assert receipt.status == 'accepted'
    assert service.read_thread_gateway(thread) is None
    listed = next(row for row in service.list_threads()['threads'] if row['thread_id'] == thread)
    assert 'gateway_summary' not in listed

    claim1 = service.claim_attempt('worker-1', lease_seconds=30)
    assert claim1 is not None
    service.append_runtime_event(claim1, event_type='runtime_event', payload={'text': 'local analysis'})
    service.finish_attempt(claim1, phase='completed', payload={'answer': 'Done locally'})

    # Still completely gateway-free after completion.
    assert service.read_thread_gateway(thread) is None
    assert historical_binding(service._attempts[claim1.attempt.attempt_id]['submission']) is None

    # Turn 2: dynamic data gateway access locks the thread to the default gateway.
    work_id = receipt.target['id']
    expected_rev = service.snapshot(thread).works[0]['revision']
    receipt2 = service.submit_gateway_command(
        message(thread, 't2', expected=expected_rev, work_id=work_id), pub
    )
    assert receipt2.status == 'accepted'
    assert service.read_thread_gateway(thread) is None

    claim2 = service.claim_attempt('worker-2', lease_seconds=30)
    assert claim2 is not None
    service.append_runtime_event(
        claim2,
        event_type='runtime_event',
        payload={
            'type': 'tool_execution_end',
            'tool_name': 'data_gateway_discover_data_capabilities',
            'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT,
        },
    )
    locked = service.read_thread_gateway(thread)
    assert locked is not None
    assert locked['locked'] is True
    assert locked['connection_id'] == 'local-default'
    assert locked['instance_id'] == 'inst-default'
    listed_after = next(row for row in service.list_threads()['threads'] if row['thread_id'] == thread)
    assert listed_after['gateway_summary']['locked'] is True
    assert listed_after['gateway_summary']['connection_id'] == 'local-default'


def test_default_gateway_can_be_cleared_to_none(tmp_path: Path):
    """Workspace default data gateway is a configuration item that can be cleared to None."""
    from test_gateway_connections import Client, POLICY, TOKEN

    Client.active = Client.peak = Client.prepares = 0
    Client.gate = None
    Client.fail_prepare = False
    Client.urls = []
    registry = GatewayConnectionRegistry(tmp_path / 'private', POLICY, client_factory=Client)
    try:
        added = registry.add({'url': 'http://127.0.0.1:18001/mcp', 'name': '本机联调', 'token': TOKEN})
        conn_id = added['entries'][0]['id']
        snap = registry.select(conn_id)
        assert snap['selected_id'] == conn_id
        assert registry.current_access is not None

        cleared = registry.select(None)
        assert 'selected_id' not in cleared
        assert registry.current_access is None
        assert registry.export_document().get('selected_id') is None

        # Removing a selected gateway removes it from entries and clears selected_id.
        registry.select(conn_id)
        after_remove = registry.remove(conn_id)
        assert after_remove['entries'] == []
        assert 'selected_id' not in after_remove
        assert registry.current_access is None
    finally:
        registry.close()


def test_removed_seed_does_not_resurrect_on_restart_and_prepare_selected_keeps_revision(tmp_path: Path):
    """Deleted seeded gateways stay deleted across restarts and boot prepare_selected does not drift revision."""
    from test_gateway_connections import Client, POLICY, TOKEN

    Client.active = Client.peak = Client.prepares = 0
    Client.gate = None
    Client.fail_prepare = False
    Client.urls = []
    seeds = [
        {'id': 'keep', 'label': '保留网关', 'connection': {'transport': 'streamable-http', 'url': 'http://127.0.0.1:18001/mcp', 'headers': {'Authorization': 'Bearer ' + TOKEN}}},
        {'id': 'drop', 'label': '删除网关', 'connection': {'transport': 'streamable-http', 'url': 'http://127.0.0.1:18003/mcp', 'headers': {'Authorization': 'Bearer ' + TOKEN}}},
    ]
    reg1 = GatewayConnectionRegistry(tmp_path / 'private', POLICY, seeds=seeds, client_factory=Client)
    try:
        reg1.select('keep')
        snap_after_remove = reg1.remove('drop')
        assert [e['id'] for e in snap_after_remove['entries']] == ['keep']
        saved_rev = snap_after_remove['revision']
    finally:
        reg1.close()

    reg2 = GatewayConnectionRegistry(tmp_path / 'private', POLICY, seeds=seeds, client_factory=Client)
    try:
        snap_restarted = reg2.prepare_selected()
        assert [e['id'] for e in snap_restarted['entries']] == ['keep']
        assert snap_restarted['revision'] == saved_rev
    finally:
        reg2.close()


def test_http_default_gateway_clear_and_unbound_thread_snapshot():
    """HTTP adapter accepts id=null to clear default and omits selected_id for unbound threads."""
    state = {
        'schema': 'capstone-gateway-connections/1',
        'revision': 1,
        'checking': False,
        'selected_id': 'conn-1',
        'entries': [{
            'id': 'conn-1',
            'label': '本机联调',
            'url': 'http://127.0.0.1:18001/mcp',
            'status': 'connected',
            'identity': {'available': True, 'instance_id': 'inst-1', 'instance_name': '本机联调'},
        }],
    }

    class _Executor:
        def gateway_connections(self):
            return dict(state)
        def control_gateway_connections(self, action, document):
            if action == 'select':
                if document['id'] is None:
                    state.pop('selected_id', None)
                else:
                    state['selected_id'] = document['id']
                state['revision'] += 1
            return dict(state)
        def thread_gateway_publication(self, saved, refresh=False):
            return {'available': True, 'connection_id': 'conn-1', 'identity': {'available': True, 'instance_id': 'inst-1'}}

    service, thread = empty_service()
    app = FastAPI()
    register_gateway_connection_routes(
        app,
        executor_provider=lambda: _Executor(),
        authorize=lambda _req: None,
        can_manage_registry=lambda _req: True,
        thread_service=service,
    )
    client = TestClient(app)

    # Unbound thread reports default_id (config) but NO selected_id (session binding).
    r_thread = client.get(f'/api/v1/threads/{thread}/gateways')
    assert r_thread.status_code == 200
    body = r_thread.json()
    assert body.get('default_id') == 'conn-1'
    assert 'selected_id' not in body
    assert body['locked'] is False

    # Clearing workspace default gateway via id=null succeeds cleanly.
    r_clear = client.post('/api/v1/workspace/gateways/select', json={'id': None})
    assert r_clear.status_code == 200
    assert 'selected_id' not in r_clear.json()
    assert 'default_id' not in r_clear.json()


def test_g2_work_port_emits_prior_loaded_only_when_gateway_tool_activated(tmp_path: Path):
    """G2: WorkPort emits zero prior_loaded on startup/local tools and exactly one on gateway activation."""
    req = PiTaskRequest(
        'task_g2',
        'att_g2',
        'direct',
        'Calculate local CSV ranking',
        (),
        (),
        {'engine': 'pi'},
        30,
    )
    cfg = {
        'input': {'kind': 'text', 'text': req.instruction},
        'alignment': {'enabled': True},
        'researchRuntime': {'deepResearch': False},
        'applicationPolicy': {'allowed_tools': ['bash', 'read', 'agent_tool_search', 'agent_tool_load', 'data_gateway_query']},
        'dataGateway': {
            'onDemandTools': True,
            'silentDiscovery': True,
            'catalog': {'tools': {'data_gateway_query': {'description': 'Query gateway'}}, 'tool_hashes': {'data_gateway_query': 'h1'}},
        },
        'gatewayKnowledge': {
            'gateway_label': '本机联调',
            'catalog_revision': 'r1',
            'prior': 'verified recipe summary',
            'hits': {
                'counts': {'recipes': 1, 'cards': 0, 'quirks': 0, 'atlas': 0},
                'experience': [{'kind': 'recipe', 'title': '厂站查询配方', 'detail': '使用标准对象查询'}],
                'atlas': [],
            },
        },
        'context': {'business_context': {'workspace_id': 'thr_g2'}},
    }
    fake_gateway = SimpleNamespace(
        work_grants=lambda *_a, **_kw: {},
        work_options=lambda *_a, **_kw: {'tools': ['data_gateway_query']},
    )
    port = configure_work(tmp_path, req, cfg, gateway=fake_gateway, cancelled=lambda: False)
    assert port is not None

    # Startup: zero prior_loaded updates, gateway not activated.
    assert port._gateway_activated is False
    assert port.updates.drain() == []

    # Local bash tool execution: still zero prior_loaded updates.
    port.event({'type': 'tool_execution_start', 'toolCallId': 'c1', 'toolName': 'bash', 'args': {'command': 'python3 a.py'}})
    assert port._gateway_activated is False
    assert port.updates.drain() == []

    # Loading an unrelated domain tool: still zero prior_loaded updates.
    port.event({'type': 'tool_execution_start', 'toolCallId': 'c2', 'toolName': 'agent_tool_load', 'args': {'names': ['grid_model_list']}})
    assert port._gateway_activated is False
    assert port.updates.drain() == []

    # Loading a data_gateway_* tool: activates gateway and emits prior_loaded ONCE.
    port.event({'type': 'tool_execution_start', 'toolCallId': 'c3', 'toolName': 'agent_tool_load', 'args': {'names': ['data_gateway_query']}})
    assert port._gateway_activated is True
    updates = port.updates.drain()
    assert len(updates) == 1
    assert updates[0]['reader_update']['kind'] == 'prior'
    assert updates[0]['reader_update']['prior']['gateway'] == '本机联调'

    # Subsequent gateway tool invocation does NOT emit a duplicate prior_loaded.
    port.event({'type': 'tool_execution_start', 'toolCallId': 'c4', 'toolName': 'data_gateway_query', 'args': {}})
    assert port.updates.drain() == []
