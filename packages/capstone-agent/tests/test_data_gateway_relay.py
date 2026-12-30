import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from capstone_agent.data_gateway_mcp import GatewayError
from capstone_agent.data_gateway_relay import DataGatewayAccess


class Client:
    async def call(self, name, arguments, catalog):
        return {'isError': False, 'content': [{'type': 'text', 'text': 'source-data'}],
                'structuredContent': {'status': 'partial', 'gaps': ['missing'], 'provenance': {'id': 'actual'}}}


def test_all_access_instances_share_eight_rolling_dispatch_slots():
    async def run():
        resources = [access(), access()]
        for resource in resources:
            resource._tasks['task-1']['catalog']['tools'][request()['name']]['annotations'] = {'readOnlyHint': True}
        gates = [asyncio.Event() for _ in range(16)]
        entered = []
        filled, refilled = asyncio.Event(), asyncio.Event()
        async def upstream(name, arguments, catalog):
            i = arguments['i']
            entered.append(i)
            if len(entered) == 8: filled.set()
            if len(entered) == 9: refilled.set()
            await gates[i].wait()
            return {'isError': False, 'structuredContent': {'status': 'partial'}}
        for resource in resources: resource.client.call = upstream
        tasks = [asyncio.create_task(resources[i % 2].call('task-1', dict(request(), call_id=str(i), arguments={'i': i}))) for i in range(16)]
        try:
            await asyncio.wait_for(filled.wait(), 2)
            await asyncio.sleep(.02)
            assert len(entered) == 8
            gates[entered[0]].set()
            await asyncio.wait_for(refilled.wait(), 2)
        finally:
            for gate in gates: gate.set()
            results = await asyncio.gather(*tasks)
        receipts = [r['dispatch_receipt'] for r in results]
        assert len({r['owner_id'] for r in receipts}) == 1
        assert all(r['schema'] == 'capstone-tool-dispatch/1' for r in receipts)
        assert all(e['provenance'] == 'host_transport' for r in receipts for e in r['events'])
        assert all('execution_started' not in [e['phase'] for e in r['events']] for r in receipts)
    asyncio.run(run())


def test_pending_dispatch_cancel_does_not_start_transport_or_leak_lease():
    async def run():
        resource = access()
        resource._tasks['task-1']['catalog']['tools'][request()['name']]['annotations'] = {'readOnlyHint': True}
        filled, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def upstream(name, arguments, catalog):
            calls.append(arguments['i'])
            if len(calls) == 8: filled.set()
            await release.wait()
            return {'isError': False, 'structuredContent': {'status': 'partial'}}
        resource.client.call = upstream
        tasks = [asyncio.create_task(resource.call('task-1', dict(request(), call_id=str(i), arguments={'i': i}))) for i in range(8)]
        await asyncio.wait_for(filled.wait(), 2)
        pending = asyncio.create_task(resource.call('task-1', dict(request(), call_id='queued', arguments={'i': 8})))
        try:
            await asyncio.sleep(.01)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError): await pending
            assert len(calls) == 8
            span = resource.diagnostic_calls('task-1')[-1]
            phases = [e['phase'] for e in span['dispatch_receipt']['events']]
            assert phases == ['submitted', 'queued', 'cancellation_requested']
        finally:
            release.set()
            await asyncio.gather(*tasks)
        result = await resource.call('task-1', dict(request(), call_id='after', arguments={'i': 9}))
        assert result['is_error'] is False
    asyncio.run(run())


def test_declared_source_failure_blocks_replay_but_not_independent_metadata():
    resource = access(['data_gateway_other'])
    calls = []
    failure = {'isError': False, 'structuredContent': {'status': 'error',
        'provenance': {'request_id': 'source-request', 'execution_diagnostics': {
            'transport_phase': 'receive', 'request_sent': True, 'result_state': 'unknown',
            'remote_execution_possible': True, 'automatic_retry': False}}}}
    async def call(name, arguments, catalog):
        calls.append(name)
        return failure if name == request()['name'] else {'isError': False, 'structuredContent': {'status': 'ok', 'data': {}}}
    resource.client.call = call
    first = asyncio.run(resource.call('task-1', request()))
    assert first['is_error'] is True
    with pytest.raises(GatewayError, match='gateway_operation_retry_blocked'):
        asyncio.run(resource.call('task-1', dict(request(), call_id='new-call-id')))
    second = asyncio.run(resource.call('task-1', dict(request(), call_id='metadata', name='data_gateway_other')))
    assert second['is_error'] is False
    assert resource.publication()['available'] is True
    assert calls == [request()['name'], 'data_gateway_other']
    resource.bind('new-instruction', 'attempt-2', set(resource.catalog['tools']))
    asyncio.run(resource.call('new-instruction', request()))
    assert calls[-1] == request()['name']
    assert failure['isError'] is False


@pytest.mark.parametrize('nested', [False, True])
def test_partial_declared_unknown_execution_blocks_replay_without_losing_partial_results(nested):
    import json
    resource = access(['independent'])
    diagnostic = {'automatic_retry': False, 'request_sent': True,
                  'remote_execution_possible': True, 'result_state': 'unknown'}
    partial = {'status': 'partial', 'data': {'accepted': [1]},
               'provenance': {'execution_diagnostics': diagnostic}}
    if nested:
        partial = {'status': 'partial', 'data': [
            {'result': {'status': 'ok', 'data': [1]}},
            {'result': {'status': 'failed', 'provenance': {'execution_diagnostics': diagnostic}}}],
            'gaps': [{'reason': 'unrelated_gap'}, {'reason': 'child_failed', 'scope': {'query_index': 1}}]}
    result = {'isError': False, 'structuredContent': partial}
    calls = []
    async def call(name, arguments, catalog):
        calls.append((name, arguments))
        return deepcopy(result)
    resource.client.call = call
    first = asyncio.run(resource.call('task-1', request()))
    assert first['is_error'] is False
    assert json.loads(first['result_json'])['structuredContent'] == partial
    with pytest.raises(GatewayError, match='gateway_operation_retry_blocked'):
        asyncio.run(resource.call('task-1', dict(request(), call_id='replay')))
    asyncio.run(resource.call('task-1', dict(request(), call_id='changed', arguments={'different': True})))
    asyncio.run(resource.call('task-1', dict(request(), call_id='independent', name='independent')))
    assert len(calls) == 3


def test_contract_sections_survive_turns_without_reusing_business_results(tmp_path):
    from test_data_gateway_mcp import contract_context_gateway
    client, _, catalog, result = contract_context_gateway(tmp_path)
    calls = []
    async def call(name, arguments, catalog):
        calls.append(name)
        return (deepcopy(result) if name == 'data_gateway_describe_gateway_contract' else
                {'isError': True, 'structuredContent': {'status': 'error',
                    'gaps': [{'reason': 'source_unavailable'}]}})
    client.call = call
    resource = DataGatewayAccess(client, catalog)
    granted = set(catalog['tools'])
    resource.bind('first', 'attempt-1', granted)
    asyncio.run(resource.call('first', {'call_id': 'lookup', 'name': 'data_gateway_describe_gateway_contract',
        'arguments': {'tool_name': 'data_gateway_alpha', 'section': 'usage'}}))
    before = resource.contract_context('first')
    assert len(before['sections']) == 1
    resource.revoke('first')
    resource.bind('second', 'attempt-2', granted)
    assert resource.contract_context('second') == before
    failure = asyncio.run(resource.call('second', {'call_id': 'business', 'name': 'data_gateway_alpha', 'arguments': {}}))
    assert failure['is_error'] is True
    assert resource.contract_context('second') == before
    assert resource.publication()['available'] is True
    for allowed in [{'data_gateway_alpha'}, {'data_gateway_describe_gateway_contract'}]:
        task = 'restricted-' + str(len(allowed)) + next(iter(allowed))
        resource.bind(task, 'attempt', allowed)
        assert resource.contract_context(task)['sections'] == []
    other = DataGatewayAccess(client, catalog)
    other.bind('third', 'attempt-3', granted)
    assert other.contract_context('third')['sections'] == []
    before['sections'][0]['data']['usage']['purpose'] = 'modified'
    assert resource.contract_context('second')['sections'][0]['data']['usage']['purpose'] != 'modified'
    assert calls == ['data_gateway_describe_gateway_contract', 'data_gateway_alpha']


def test_publication_refresh_discards_metadata_and_late_old_task_results(tmp_path):
    from test_data_gateway_mcp import contract_context_gateway
    client, session, catalog, result = contract_context_gateway(tmp_path)
    async def call(*args, **kwargs):
        return deepcopy(result)
    client.call = call
    resource = DataGatewayAccess(client, catalog)
    resource.bind('old', 'attempt-1', set(catalog['tools']))
    document = {'call_id': 'first', 'name': 'data_gateway_describe_gateway_contract',
                'arguments': {'tool_name': 'alpha', 'section': 'usage'}}
    asyncio.run(resource.call('old', document))
    assert resource.contract_context('old')['sections']
    session.stamp = '2026-11-07T20:00:00+08:00'
    asyncio.run(resource.reload_contract())
    assert resource.catalog['revision'] != catalog['revision']
    asyncio.run(resource.call('old', dict(document, call_id='late')))
    resource.bind('new', 'attempt-2', set(resource.catalog['tools']))
    assert resource.contract_context('new')['sections'] == []
    asyncio.run(resource.call('new', dict(document, call_id='fresh')))
    assert resource.contract_context('new')['sections']


def test_contract_context_budget_and_conflicting_versions_are_safe(tmp_path):
    from test_data_gateway_mcp import contract_context_gateway
    from capstone_agent.data_gateway_mcp import encode
    client, _, catalog, result = contract_context_gateway(tmp_path)
    name = 'data_gateway_describe_gateway_contract'
    args = {'tool_name': 'alpha', 'section': 'usage'}
    other = deepcopy(result)
    other['structuredContent']['data'].update(section='input_schema')
    entries = [client.contract_context_entry(name, dict(args, section=section), value, catalog)
               for section, value in [('usage', result), ('input_schema', other)]]
    limit = max(len(encode(entry)) for entry in entries) + 8
    resource = DataGatewayAccess(client, catalog, contract_context_bytes=limit)
    resource.bind('task', 'attempt', set(catalog['tools']))
    response = [result]
    async def call(*args, **kwargs):
        return deepcopy(response[0])
    client.call = call
    def submit(call_id, section):
        return asyncio.run(resource.call('task', {'call_id': call_id, 'name': name,
            'arguments': dict(args, section=section)}))
    submit('one', 'usage')
    response[0] = other
    submit('two', 'input_schema')
    assert [entry['section'] for entry in resource.contract_context('task')['sections']] == ['input_schema']
    assert resource._contract_section_bytes <= limit
    response[0] = deepcopy(result)
    response[0]['structuredContent']['data']['usage']['purpose'] = 'x' * (limit * 2)
    assert submit('large', 'usage')['is_error'] is False
    assert [entry['section'] for entry in resource.contract_context('task')['sections']] == ['input_schema']
    response[0] = deepcopy(result)
    response[0]['structuredContent']['data']['contract_revision'] = 'contract-b'
    submit('conflict', 'usage')
    assert resource.contract_context('task')['sections'] == []
    response[0] = result
    submit('late', 'usage')
    assert resource.contract_context('task')['sections'] == []


def test_contract_snapshot_files_preserve_bytes_hashes_and_readonly_modes(tmp_path):
    import hashlib
    import json
    from pathlib import Path
    from capstone_agent.data_gateway_relay import stage_gateway_contract_context
    from capstone_agent.data_gateway_mcp import encode
    entry = {'tool': 'opaque', 'section': 'usage', 'contract_revision': 'revision',
             'data': {'purpose': 'Use admitted inputs'}}
    inputs = tmp_path / 'inputs'
    inputs.mkdir()
    manifest = stage_gateway_contract_context(inputs, {'catalog_revision': 'catalog',
        'instance_id': 'instance', 'sections': [entry]})
    document = json.loads(manifest.read_bytes())
    saved = document['sections'][0]
    body = Path(saved['path']).read_bytes()
    assert body == encode(entry)
    assert saved['sha256'] == hashlib.sha256(body).hexdigest()
    assert saved['size_bytes'] == len(body)
    assert Path(saved['path']).stat().st_mode & 0o222 == 0
    assert manifest.stat().st_mode & 0o222 == 0


def access(extra_tools=(), schemas=None, managed_job_wait_seconds=None):
    catalog = {'revision': 'a' * 64, 'tools': {'data_gateway_discover_data_capabilities': {}},
               'tool_hashes': {'data_gateway_discover_data_capabilities': 'b' * 64}}
    for tool in extra_tools:
        catalog['tools'][tool] = {}
        catalog['tool_hashes'][tool] = 'd' * 64
    catalog['tools'].update(schemas or {})
    resource = DataGatewayAccess(Client(), catalog, managed_job_wait_seconds=managed_job_wait_seconds)
    resource.bind('task-1', 'attempt-1', set(catalog['tools']))
    return resource


def test_task_grant_rejects_catalog_tool_outside_frozen_subset():
    resource = access(['data_gateway_other'])
    allowed = {request()['name']}
    resource.bind('restricted', 'attempt-2', allowed)
    allowed.add('data_gateway_other')
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append((name, catalog))
        return await Client().call(name, arguments, catalog)
    resource.client.call = upstream
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('restricted', dict(request(), name='data_gateway_other')))
    assert calls == []
    response = asyncio.run(resource.call('restricted', request()))
    assert calls == [(request()['name'], resource.catalog)]
    assert response['observation']['catalog_revision'] == resource.catalog['revision']


def test_batch_validation_uses_frozen_schema_without_calls_or_argument_changes():
    schema = {'type': 'object', 'properties': {'rows': {'type': 'array', 'items': {
        'type': 'object', 'properties': {'n': {'type': 'integer', 'minimum': 1}},
        'required': ['n'], 'additionalProperties': False}}}, 'required': ['rows'],
        'additionalProperties': False}
    resource = access(['dynamic_read'], {'dynamic_read': {'inputSchema': schema}})
    calls = [{'name': 'dynamic_read', 'arguments': {'rows': [{'n': 2}]}},
             {'name': 'dynamic_read', 'arguments': {'rows': [{'n': '2'}]}},
             {'name': 'dynamic_read', 'arguments': {'rows': [], 'extra': True}}]
    original = deepcopy(calls)
    result = resource.validate_batch('task-1', calls)
    assert result['valid'] is False
    assert [e['index'] for e in result['errors']] == [1, 2]
    assert result['errors'][0]['validation_errors'][0]['path'] == '/rows/0/n'
    assert calls == original
    assert resource._tasks['task-1']['started'] == set()
    resource.bind('restricted', 'attempt-2', [])
    assert resource.validate_batch('restricted', calls[:1])['errors'][0]['code'] == 'gateway_tool_not_admitted'
    resource.catalog['tools']['dynamic_read']['inputSchema'] = {'type': 'null'}
    assert resource.validate_batch('task-1', calls[:1])['valid'] is True
    with pytest.raises(GatewayError, match='gateway_task_not_admitted'):
        resource.validate_batch('absent', calls)


@pytest.mark.parametrize('allowed', [None, 'data_gateway_other', {'missing'}, {1}])
def test_task_binding_rejects_invalid_tool_grants(allowed):
    resource = access()
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        resource.bind('restricted', 'attempt-2', allowed)


def test_empty_task_grant_does_not_inherit_catalog():
    resource = access()
    resource.bind('restricted', 'attempt-2', set())
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('restricted', request()))


def request():
    return {'call_id': 'call-1', 'name': 'data_gateway_discover_data_capabilities', 'arguments': {}}


def test_observed_model_table_cannot_be_used_as_measurement_source():
    schema = {'inputSchema': {'type': 'object', 'properties': {
        'metric_id': {'type': 'string'}, 'data_source_id': {'type': 'string'}}}}
    resource = access(['series'], {'series': schema})
    seen = []

    async def upstream(name, arguments, catalog):
        seen.append(name)
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'business_resolution': {'object': {'table': 'MODEL_A', 'id': 'a'}}}}}

    resource.client.call = upstream
    bad = {'name': 'series', 'arguments': {'data_source_id': 'MODEL_A', 'metric_id': 'm'}}
    assert resource.validate_batch('task-1', [bad])['valid']
    asyncio.run(resource.call('task-1', request()))
    rejected = resource.validate_batch('task-1', [bad])
    assert not rejected['valid'] and rejected['errors'][0]['validation_errors'][0]['path'] == '/data_source_id'
    with pytest.raises(GatewayError, match='gateway_arguments_invalid'):
        asyncio.run(resource.call('task-1', dict(bad, call_id='wrong')))
    assert seen == [request()['name']]
    repaired = {'name': 'series', 'arguments': {'data_source_id': 'live-A', 'metric_id': 'm'}}
    assert resource.validate_batch('task-1', [repaired])['valid']
    asyncio.run(resource.call('task-1', dict(repaired, call_id='fixed')))
    resource.bind('other', 'attempt-2', {'series'})
    assert resource.validate_batch('other', [bad])['valid']


@pytest.mark.parametrize('budget', [0, 2])
def test_sequential_calls_retain_receipts_with_optional_total_budget(budget):
    from capstone_agent.application_capacity import CapacityExceeded, initialize_capacity
    initialize_capacity({'mcp_call_count': budget})
    try:
        resource = access()
        async def run():
            for index in range(4 if budget == 0 else 2):
                call_id = f'sequential-{index}'
                result = await resource.call('task-1', dict(request(), call_id=call_id))
                assert resource.verify('task-1', call_id, request()['name'], result['observation'], result['result_json'])
            if budget:
                with pytest.raises(CapacityExceeded):
                    await resource.call('task-1', dict(request(), call_id='over-budget'))
        asyncio.run(run())
    finally:
        initialize_capacity()


def test_batch_remains_bounded_when_total_call_budget_is_disabled():
    from capstone_agent.application_capacity import CapacityExceeded, initialize_capacity
    initialize_capacity({'mcp_call_count': 0, 'rpc_batch_requests': 2})
    try:
        with pytest.raises(CapacityExceeded) as caught:
            access().validate_batch('task-1', [dict(request(), call_id=f'batch-{i}') for i in range(3)])
        assert caught.value.dimension == 'rpc_batch_requests'
    finally:
        initialize_capacity()


def test_direct_and_composed_requests_share_task_read_reuse_with_verified_receipts():
    schema = {'inputSchema': {'type': 'object'}, 'annotations': {'readOnlyHint': True, 'idempotentHint': True}}
    resource = access(schemas={request()['name']: schema})
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append(arguments)
        await asyncio.sleep(.01)
        return {'structuredContent': {'status': 'ok', 'data': {'n': len(calls)}}}
    resource.client.call = upstream
    async def run():
        a, b = await asyncio.gather(resource.call('task-1', request()),
                                   resource.call('task-1', dict(request(), call_id='composed:1')))
        assert len(calls) == 1
        assert b['observation']['reused_from'] == a['observation']['tool_call_id']
        assert a['result_json'] == b['result_json']
        assert resource.verify('task-1', 'composed:1', request()['name'], b['observation'], b['result_json'])
        fresh = await resource.call('task-1', dict(request(), call_id='refresh',
            observation_policy={'refresh_reason': 'User requested current source'}))
        assert len(calls) == 2 and 'reused_from' not in fresh['observation']
        resource.bind('other', 'other-attempt', {request()['name']})
        await resource.call('other', request())
        assert len(calls) == 3
    asyncio.run(run())


def test_task_read_reuse_preserves_live_polling_failed_reads_and_refresh_recovery():
    schema = {'inputSchema': {'type': 'object'}, 'annotations': {'readOnlyHint': True, 'idempotentHint': True}}
    resource = access(schemas={request()['name']: schema})
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append(arguments)
        return {'structuredContent': {'status': 'error' if len(calls) == 2 else 'ok', 'data': {'job_ref': arguments.get('job_ref')}}}
    resource.client.call = upstream
    async def run():
        await resource.call('task-1', request())
        await resource.call('task-1', dict(request(), call_id='refresh', observation_policy={'refresh_reason':'Source changed'}))
        await resource.call('task-1', dict(request(), call_id='after-failure'))
        assert len(calls) == 3
        with pytest.raises(GatewayError, match='gateway_request_invalid'):
            await resource.call('task-1', dict(request(), call_id='bad', observation_policy={'refresh_reason':''}))
        with pytest.raises(GatewayError, match='gateway_call_already_started'):
            await resource.call('task-1', request())
        assert len(calls) == 3
        resource._tasks['task-1']['catalog']['tools'][request()['name']]['inputSchema']['properties'] = {'job_ref':{'type':'string'}}
        resource._tasks['task-1']['operation_refs'] = {'issued-job'}
        for i in range(2):
            await resource.call('task-1', dict(request(), call_id=f'poll-{i}', arguments={'job_ref':'issued-job'}))
        assert len(calls) == 5
    asyncio.run(run())


def test_contract_reload_updates_future_bindings_and_preserves_bound_catalog():
    resource = access()
    old = deepcopy(resource.catalog)
    new = deepcopy(old)
    new['revision'] = 'c' * 64
    new['tool_hashes'][request()['name']] = 'd' * 64
    seen = []

    async def prepare():
        return new

    async def upstream(name, arguments, catalog):
        seen.append(deepcopy(catalog))
        return await Client().call(name, arguments, catalog)

    resource.client.prepare = prepare
    resource.client.call = upstream
    asyncio.run(resource.reload_contract())
    resource.bind('new-task', 'new-attempt', {request()['name']})
    older = asyncio.run(resource.call('task-1', request()))
    newer = asyncio.run(resource.call('new-task', request()))
    assert seen == [old, new]
    assert older['observation']['catalog_revision'] == old['revision']
    assert newer['observation']['catalog_revision'] == new['revision']
    assert resource.verify('task-1', 'call-1', request()['name'], older['observation'], older['result_json'])


def test_failed_reload_does_not_offer_stale_contract_to_new_tasks():
    resource = access()
    async def prepare():
        raise GatewayError('gateway_connection_failed')
    resource.client.prepare = prepare
    with pytest.raises(GatewayError, match='gateway_connection_failed'):
        asyncio.run(resource.reload_contract())
    assert resource.publication()['available'] is False
    with pytest.raises(GatewayError):
        resource.bind('new-task', 'new-attempt', {request()['name']})
    assert asyncio.run(resource.call('task-1', request()))['observation']['catalog_revision'] == 'a' * 64


def test_only_admitted_successful_observations_reach_connection_bindings():
    resource = access()
    observed = []
    resource.view_bindings = SimpleNamespace(observe=lambda *args: observed.append(args))
    response = asyncio.run(resource.call('task-1', request()))
    assert len(observed) == 1
    name, arguments, result, catalog = observed[0]
    assert name == request()['name'] and arguments == {}
    assert result['structuredContent']['status'] == 'partial'
    assert catalog == resource.catalog
    assert response['observation']['tool'] == name
    with pytest.raises(GatewayError):
        asyncio.run(resource.call('task-1', dict(request(), call_id='bad', name='ungranted')))
    assert len(observed) == 1


def test_validated_failure_reaches_bindings_without_becoming_success():
    resource = access()
    observed = []
    resource.view_bindings = SimpleNamespace(observe=lambda *args: observed.append(args))
    async def upstream(name, arguments, catalog):
        return {'isError': False, 'structuredContent': {'status': 'error',
            'data': {'state': 'failed', 'error': {'reason': 'invalid_revision'}}}}
    resource.client.call = upstream
    response = asyncio.run(resource.call('task-1', request()))
    assert len(observed) == 1
    assert observed[0][2]['structuredContent']['data']['state'] == 'failed'
    assert response['observation']['tool'] == request()['name']


@pytest.mark.parametrize('failed_open', [False, True])
def test_preparation_jobs_require_an_issued_open_in_the_same_task(failed_open):
    resource = access(['data_gateway_open_network_model_view', 'data_gateway_get_network_model_job'],
        schemas={'data_gateway_get_network_model_job': {
        'inputSchema': {'type': 'object', 'properties': {'job_ref': {'type': 'string'}}, 'required': ['job_ref']}}})
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append(name)
        data = ({'schema': 'gateway-electrical-view/1', 'state': 'preparing',
                 'model_ref': 'grid:test', 'preparation_ref': 'prepare-one'}
                if name.endswith('open_network_model_view') else
                {'job_ref': arguments['job_ref'], 'task_type': 'view_preparation', 'state': 'running'})
        return {'isError': failed_open, 'structuredContent': {'status': 'error' if failed_open else 'ok', 'data': data}}
    resource.client.call = upstream
    def job(task, call, ref='prepare-one'):
        return asyncio.run(resource.call(task, {'call_id': call, 'name': 'data_gateway_get_network_model_job', 'arguments': {'job_ref': ref}}))
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        job('task-1', 'before')
    assert calls == []
    asyncio.run(resource.call('task-1', {'call_id': 'open', 'name': 'data_gateway_open_network_model_view', 'arguments': {'model_ref': 'grid:test'}}))
    if failed_open:
        with pytest.raises(GatewayError, match='gateway_tool_not_admitted'): job('task-1', 'after')
    else:
        assert job('task-1', 'after')['is_error'] is False
    resource.bind('task-2', 'attempt-2', set(resource.catalog['tools']))
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'): job('task-2', 'foreign')
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'): job('task-1', 'build', 'build-job')
    if not failed_open:
        async def wrong_kind(*_):
            return {'structuredContent': {'status':'ok','data':{'job_ref':'other-job','task_type':'build','state':'succeeded'}}}
        resource.client.call = wrong_kind
        with pytest.raises(GatewayError, match='gateway_output_invalid'): job('task-1', 'wrong-kind')
        assert not resource.verify('task-1', 'wrong-kind', 'data_gateway_get_network_model_job', {}, '{}')


@pytest.mark.parametrize('producer,reader', [
    ('data_gateway_build_network_model', 'data_gateway_get_network_model_job'),
    ('data_gateway_start_export', 'data_gateway_export_status')])
@pytest.mark.parametrize('field', ['job_ref', 'preparation_ref'])
def test_generic_operation_refs_are_task_owned(producer, reader, field):
    resource = access([producer, reader], schemas={reader: {'inputSchema': {
        'type': 'object', 'properties': {'job_ref': {'type': 'string'}}, 'required': ['job_ref']}}})
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append(name)
        data = {field: 'operation-one'} if name == producer else {'job_ref': arguments['job_ref'], 'task_type': 'build'}
        return {'structuredContent': {'status': 'ok', 'data': data}}
    resource.client.call = upstream
    value = {'call_id': 'poll', 'name': reader, 'arguments': {'job_ref': 'operation-one'}}
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('task-1', value))
    asyncio.run(resource.call('task-1', {'call_id': 'produce', 'name': producer, 'arguments': {}}))
    assert asyncio.run(resource.call('task-1', value))['is_error'] is False
    async def mismatch(*_):
        return {'structuredContent': {'status': 'ok', 'data': {'job_ref': 'foreign-operation'}}}
    resource.client.call = mismatch
    with pytest.raises(GatewayError, match='gateway_output_invalid'):
        asyncio.run(resource.call('task-1', {**value, 'call_id': 'wrong-reply'}))
    assert not resource.verify('task-1', 'wrong-reply', reader, {}, '{}')
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('task-1', {**value, 'call_id': 'foreign-reply',
            'arguments': {'job_ref': 'foreign-operation'}}))
    async def stopped(*_):
        raise GatewayError('gateway_timeout')
    resource.client.call = stopped
    with pytest.raises(GatewayError, match='gateway_timeout'):
        asyncio.run(resource.call('task-1', {**value, 'call_id': 'timeout'}))
    with pytest.raises(GatewayError, match='gateway_timeout'):
        asyncio.run(resource.call('task-1', {**value, 'call_id': 'after-stop'}))
    resource.bind('foreign', 'attempt-other', {reader})
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('foreign', value))
    resource.revoke('task-1')
    with pytest.raises(GatewayError, match='gateway_task_not_admitted'):
        asyncio.run(resource.call('task-1', {**value, 'call_id': 'after-revoke'}))
    assert calls == [producer, reader]


@pytest.mark.parametrize('parameter', ['job_ref', 'preparation_ref'])
def test_saved_operations_restore_after_adapter_restart_only_for_exact_owner(parameter):
    producer, reader = 'data_gateway_start_export', 'data_gateway_export_status'
    schemas = {reader: {'inputSchema': {'type': 'object', 'properties': {
        parameter: {'type': 'string'}}, 'required': [parameter]}}}
    first = access([producer, reader], schemas=schemas)

    async def upstream(name, arguments, catalog):
        data = {'preparation_ref': 'old-job'} if name == producer else {parameter: arguments[parameter]}
        return {'structuredContent': {'status': 'ok', 'data': data}}

    first.client.call = upstream
    asyncio.run(first.call('task-1', {'call_id': 'produce', 'name': producer, 'arguments': {}}))
    binding = {'connection_id': 'conn_a', 'instance_id': 'instance_a', 'catalog_revision': first.catalog['revision']}
    saved = {'binding': binding, 'operations': first.issued_operations('task-1')}
    assert saved['operations'] == [{'kind': 'preparation_ref', 'ref': 'old-job'}]
    first.revoke('task-1')

    after = access([producer, reader], schemas=schemas)
    after.client.call = upstream
    call = {'call_id': 'poll', 'name': reader, 'arguments': {parameter: 'old-job'}}
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(after.call('task-1', call))
    for swapped in ('connection_id', 'instance_id', 'catalog_revision'):
        with pytest.raises(GatewayError, match='gateway_task_not_admitted'):
            after.restore_operations('task-1', {**binding, swapped: 'changed'}, saved)
    after.restore_operations('task-1', binding, saved)
    assert asyncio.run(after.call('task-1', call))['is_error'] is False


@pytest.mark.parametrize('data,status,is_error', [
    ({'rows': [{'job_ref': 'operation-one'}]}, 'ok', False),
    ({'job_ref': 'operation-one'}, 'error', False),
    ({'job_ref': 'operation-one'}, 'ok', True)])
def test_nested_or_failed_results_do_not_issue_operation_refs(data, status, is_error):
    resource = access(['data_gateway_start_export', 'data_gateway_export_status'])
    resource.catalog['tools']['data_gateway_export_status'] = {'inputSchema': {
        'properties': {'job_ref': {'type': 'string'}}}}
    async def upstream(*_):
        return {'isError': is_error, 'structuredContent': {'status': status, 'data': data}}
    resource.client.call = upstream
    asyncio.run(resource.call('task-1', {'call_id': 'produce', 'name': 'data_gateway_start_export', 'arguments': {}}))
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('task-1', {'call_id': 'poll', 'name': 'data_gateway_export_status',
            'arguments': {'job_ref': 'operation-one'}}))


def test_undeclared_job_parameter_cannot_bypass_operation_ref_check():
    resource = access()
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('task-1', {**request(), 'arguments': {'job_ref': 'foreign'}}))


def test_issued_receipt_binds_exact_task_call_and_result():
    resource = access()
    result = asyncio.run(resource.call('task-1', request()))
    assert result['observation']['parent_attempt_id'] == 'attempt-1'
    assert resource.verify('task-1', 'call-1', request()['name'], result['observation'], result['result_json'])
    augmented = dict(result['observation'], native_research_source={'source_ref': 'host-wrapper'})
    assert resource.verify('task-1', 'call-1', request()['name'], augmented, result['result_json'])
    assert not resource.verify('task-2', 'call-1', request()['name'], result['observation'], result['result_json'])
    assert not resource.verify('task-1', 'call-other', request()['name'], result['observation'], result['result_json'])
    assert not resource.verify('task-1', 'call-1', request()['name'], result['observation'], '{}')


def test_unknown_task_duplicate_call_and_model_tool_are_refused():
    resource = access()
    for task, value in [('other-task', request()), ('task-1', dict(request(), name='data_gateway_build_network_model')),
                        ('task-1', dict(request(), url='http://untrusted'))]:
        with pytest.raises(GatewayError):
            asyncio.run(resource.call(task, value))
    asyncio.run(resource.call('task-1', request()))
    with pytest.raises(GatewayError, match='gateway_call_already_started'):
        asyncio.run(resource.call('task-1', request()))
    resource.revoke('task-1')
    with pytest.raises(GatewayError):
        asyncio.run(resource.call('task-1', request()))


def test_verified_arguments_are_host_owned_and_available_only_for_exact_receipt():
    resource=access()
    arguments={'scope_id':'north','level':'equipment','selected_object_id':'station:one','voltage_min_kv':None}
    result=asyncio.run(resource.call('task-1',{**request(),'arguments':arguments}))
    arguments['voltage_min_kv']=330
    saved=resource.verified_arguments('task-1','call-1',request()['name'],result['observation'],result['result_json'])
    assert saved['voltage_min_kv'] is None
    saved['level']='region'
    assert resource.verified_arguments('task-1','call-1',request()['name'],result['observation'],result['result_json'])['level']=='equipment'
    assert 'arguments' not in result and 'arguments' not in result['observation']
    with pytest.raises(GatewayError):
        resource.verified_arguments('task-1','call-1',request()['name'],result['observation'],'forged')
    resource.revoke('task-1')
    with pytest.raises(GatewayError):
        resource.verified_arguments('task-1','call-1',request()['name'],result['observation'],result['result_json'])


def test_failed_call_is_not_replayed_or_issued_as_source():
    resource = access()

    async def failed(*_):
        raise GatewayError('gateway_call_failed_no_retry')

    resource.client.call = failed
    with pytest.raises(GatewayError):
        asyncio.run(resource.call('task-1', request()))
    with pytest.raises(GatewayError, match='gateway_call_already_started'):
        asyncio.run(resource.call('task-1', request()))
    assert not resource.verify('task-1', 'call-1', request()['name'], {}, '{}')


def test_transport_failure_stops_other_probes_only_for_the_failed_task():
    other = 'data_gateway_discover_business_services'
    resource = access([other])
    calls = []

    async def failed(name, *_):
        calls.append(name)
        raise GatewayError('gateway_timeout')

    resource.client.call = failed
    for value in [request(), dict(request(), call_id='call-2', name=other)]:
        with pytest.raises(GatewayError, match='gateway_timeout'):
            asyncio.run(resource.call('task-1', value))
    assert calls == [request()['name']]
    assert not resource.verify('task-1', 'call-2', other, {}, '{}')
    resource.bind('task-2', 'attempt-2', set(resource.catalog['tools']))
    resource.client = Client()
    assert asyncio.run(resource.call('task-2', request()))['is_error'] is False


def test_argument_failure_does_not_stop_a_corrected_call():
    resource = access()

    async def failed(*_):
        raise GatewayError('gateway_arguments_invalid')

    resource.client.call = failed
    with pytest.raises(GatewayError, match='gateway_arguments_invalid'):
        asyncio.run(resource.call('task-1', request()))
    resource.client = Client()
    assert asyncio.run(resource.call('task-1', dict(request(), call_id='call-2')))['is_error'] is False


def test_changed_tool_publication_does_not_stop_another_granted_tool():
    other = 'data_gateway_other'
    resource = access([other])
    calls = []
    async def upstream(name, arguments, catalog):
        calls.append(name)
        if name == request()['name']:
            raise GatewayError('gateway_publication_changed')
        return await Client().call(name, arguments, catalog)
    resource.client.call = upstream
    with pytest.raises(GatewayError, match='gateway_publication_changed'):
        asyncio.run(resource.call('task-1', request()))
    with pytest.raises(GatewayError, match='gateway_call_already_started'):
        asyncio.run(resource.call('task-1', request()))
    assert not resource.verify('task-1', 'call-1', request()['name'], {}, '{}')
    response = asyncio.run(resource.call('task-1', dict(request(), call_id='call-2', name=other)))
    assert response['is_error'] is False
    assert calls == [request()['name'], other]


def test_http_route_requires_task_grant_and_revocation(tmp_path):
    import threading
    import time
    import httpx
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.general_pi_relay import ProviderRelay
    resource = access()
    relay = ProviderRelay()
    runner = SimpleNamespace(gateway=resource, relay=relay)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=lambda *_: ('', {}))
    server = make_server(host, control_token='host-secret', address=('127.0.0.1', 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f'http://127.0.0.1:{server.server_port}/data-gateway/task-1'
    try:
        with httpx.Client(trust_env=False) as client:
            # Start task lifetime after host/server/client initialization. Cold
            # runner startup must not consume the authorization under test.
            relay.register('task-1', 'task-grant', time.monotonic() + 10)
            assert client.post(url, json=request()).status_code == 401
            assert client.post(url, json=request(), headers={'Authorization': 'Bearer host-secret'}).status_code == 401
            response = client.post(url, json=request(), headers={'Authorization': 'Bearer task-grant'})
            assert response.status_code == 200
            assert response.json()['observation']['tool_call_id'] == 'call-1'
            relay.revoke('task-1')
            assert client.post(url, json=dict(request(), call_id='call-2'),
                               headers={'Authorization': 'Bearer task-grant'}).status_code == 401
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_host_publishes_gateway_only_for_explicit_enterprise_admission(tmp_path):
    from capstone_agent.data_gateway_relay import research_gateway_tools
    from capstone_agent.native_task_context import CURRENT_RESEARCH_POLICY_TEXT, GENERAL_CHAT_POLICY_TEXT
    from capstone_agent.general_pi_server import GeneralPiHost
    class Runner:
        gateway = access()
        def __call__(self, *_):
            return '', {}
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=Runner())
    publication = host.capability['data_gateway']
    assert publication['available']
    native = {'policy': {'system_policy': CURRENT_RESEARCH_POLICY_TEXT}}
    assert research_gateway_tools(native, publication) == {'data_gateway_discover_data_capabilities'}
    native['policy']['system_policy'] = GENERAL_CHAT_POLICY_TEXT
    assert research_gateway_tools(native, publication) == set()
    assert research_gateway_tools(None, publication) == set()
    assert research_gateway_tools({'policy': {'system_policy': CURRENT_RESEARCH_POLICY_TEXT}}, {'available': False}) == set()


def test_actual_sdk_child_calls_protected_http_relay_and_has_host_receipt(tmp_path):
    import json
    from pathlib import Path
    import subprocess
    import threading
    import time
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.general_pi_relay import ProviderRelay
    schema = {'name': 'discover_data_capabilities', 'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False}}
    resource = access(schemas={'data_gateway_discover_data_capabilities': schema})
    relay = ProviderRelay()
    runner = SimpleNamespace(gateway=resource, relay=relay)
    host = GeneralPiHost(root=tmp_path / 'host', identity={'engine': 'pi'}, run_task=lambda *_: ('', {}))
    server = make_server(host, control_token='host-control', address=('127.0.0.1', 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    try:
        fixture = Path(__file__).parent / 'fixtures/data-gateway-child-sdk.mjs'
        relay.register('task-1', 'task-grant', time.monotonic() + 20)
        config = {'workspace': str(workspace), 'gateway': {'url': f'http://127.0.0.1:{server.server_port}/data-gateway/task-1',
            'grant': 'task-grant', 'taskId': 'task-1', 'catalog': resource.catalog}}
        process = subprocess.run(['node', str(fixture)], cwd=Path(__file__).resolve().parents[3],
            input=json.dumps(config), text=True, capture_output=True, timeout=20)
        assert process.returncode == 0, process.stderr
        frames = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
        assert all(frame.get('type') == 'tool_dispatch' for frame in frames[:-1])
        assert all(frame['dispatch_receipt']['schema'] == 'capstone-tool-dispatch/1' for frame in frames[:-1])
        value = frames[-1]
        event = value['event']
        assert value['turns'] == 2
        assert len(resource._tasks['task-1']['started']) == 1
        assert resource.verify('task-1', event['tool_call_id'], event['tool_name'],
                               event['result']['details'], event['result']['content'][0]['text'])
        assert value['receipt']['ref'] == event['result']['details']['native_research_source']['source_ref']
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_revocation_cancels_inflight_gateway_and_issues_no_receipt(tmp_path):
    import concurrent.futures
    import threading
    import time
    import httpx
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.general_pi_relay import ProviderRelay
    resource = access()
    started, stopped, released = threading.Event(), threading.Event(), threading.Event()

    async def waiting(*_):
        started.set()
        try:
            await asyncio.sleep(20)
        finally:
            stopped.set()

    resource.client.call = waiting
    relay = ProviderRelay()
    release = relay.release
    def release_and_signal(lease):
        release(lease)
        released.set()
    relay.release = release_and_signal
    runner = SimpleNamespace(gateway=resource, relay=relay)
    host = GeneralPiHost(root=tmp_path, identity={'engine': 'pi'}, run_task=lambda *_: ('', {}))
    server = make_server(host, control_token='host-control', address=('127.0.0.1', 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            relay.register('task-1', 'task-grant', time.monotonic() + 5)
            future = pool.submit(httpx.post, f'http://127.0.0.1:{server.server_port}/data-gateway/task-1',
                json=request(), headers={'Authorization': 'Bearer task-grant'}, trust_env=False, timeout=3)
            assert started.wait(2)
            relay.revoke('task-1')
            assert stopped.wait(2)
            with pytest.raises(httpx.HTTPError):
                future.result(timeout=2)
        assert not resource.verify('task-1', 'call-1', request()['name'], {}, '{}')
        # The cancelled coroutine and socket finish before the handler's finally
        # block. Wait for actual lease release, not merely client disconnection.
        assert released.wait(2)
        assert not relay.active
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_container_gateway_refuses_unprotected_mount_parent(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    from capstone_agent import data_gateway_mcp
    from capstone_agent.data_gateway_relay import load_container_gateway
    root = tmp_path / 'private'
    root.mkdir(mode=0o700)
    selected = root / 'data-gateway/connection.json'
    calls = []
    class Prepared:
        def __init__(self, *_):
            calls.append('constructed')
        async def prepare(self):
            return access().catalog
    policy = tmp_path / 'policy.json'
    policy.write_text('{}')
    monkeypatch.setattr(data_gateway_mcp, 'DataGatewayMcp', Prepared)
    resource, publication = load_container_gateway(str(selected), policy, private_root=root, owner_uid=os.getuid())
    assert resource and publication['available']
    root.chmod(0o755)
    resource, publication = load_container_gateway(str(selected), policy, private_root=root, owner_uid=os.getuid())
    assert resource is None and publication['reason'] == 'gateway_private_mount_invalid'
    root.chmod(0o700)
    resource, publication = load_container_gateway(str(tmp_path / 'public/connection.json'), policy,
        private_root=root, owner_uid=os.getuid())
    assert resource is None and publication['reason'] == 'gateway_private_mount_invalid'
    assert len(calls) == 1


def test_unavailable_gateway_retains_only_configured_identity(tmp_path, monkeypatch):
    import os
    import json
    from capstone_agent.data_gateway_mcp import DataGatewayMcp, GatewayError
    from capstone_agent.data_gateway_relay import load_container_gateway
    root = tmp_path / 'private'
    root.mkdir(mode=0o700)
    directory = root / 'data-gateway'
    directory.mkdir()
    connection = directory / 'connection.json'
    connection.write_text(json.dumps({'name': 'Configured gateway', 'transport': 'streamable-http',
        'url': 'https://gateway.test/mcp', 'headers': {'Authorization': 'Bearer secret-canary'}}))
    connection.chmod(0o600)
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'schema': 'capstone-data-gateway/2', 'resource_id': 'data-gateway',
        'namespace': 'data_gateway_', 'admission': 'trusted-service-safe-effects'}))
    async def unavailable(self):
        raise GatewayError('gateway_timeout')
    monkeypatch.setattr(DataGatewayMcp, 'prepare', unavailable)
    resource, publication = load_container_gateway(str(connection), policy, private_root=root, owner_uid=os.getuid())
    assert resource is None
    assert publication['identity'] == {'connection_name': 'Configured gateway', 'display_address': 'gateway.test:443'}
    assert publication['available'] is False
    assert 'secret-canary' not in json.dumps(publication)


def test_saved_view_requires_registered_manifest_and_survives_restart():
    import json
    from test_grid_electrical_view import manifest, page

    producer, reader = 'data_gateway_open_network_model_view', 'data_gateway_read_network_model_view'
    schemas = {reader: {'inputSchema': {'type': 'object', 'properties': {
        'view_ref': {'type': 'string'}, 'stream': {'type': 'string'}},
        'required': ['view_ref', 'stream']}}}
    first = access([producer, reader], schemas=schemas)

    async def upstream(name, arguments, catalog):
        data = manifest() if name == producer else page(arguments['stream'])
        return {'structuredContent': {'status': 'ok', 'data': data}}

    first.client.call = upstream
    asyncio.run(first.call('task-1', {'call_id': 'produce', 'name': producer, 'arguments': {}}))
    binding = {'connection_id': 'conn_a', 'instance_id': 'instance_a', 'catalog_revision': first.catalog['revision']}
    saved = {'binding': binding, 'operations': first.issued_operations('task-1')}
    from capstone_agent.structural_context import VIEW_IDENTITY_FIELDS
    assert saved['operations'] == [{'kind': 'view_ref', 'ref': 'view-one',
                                    'view_identity': {key: manifest()[key] for key in VIEW_IDENTITY_FIELDS}}]
    first.revoke('task-1')

    after = access([producer, reader], schemas=schemas)
    after.client.call = upstream
    call = {'call_id': 'read', 'name': reader, 'arguments': {'view_ref': 'view-one', 'stream': 'devices'}}
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(after.call('task-1', call))
    after.restore_operations('task-1', binding, saved)
    assert asyncio.run(after.call('task-1', call))['is_error'] is False
    assert after.issued_operations('task-1') == saved['operations']

    expiry_calls = []
    expired = {'structuredContent': {'status': 'error', 'data': {}, 'gaps': [{
        'reason': 'view_expired', 'message': 'Frozen view expired; open the model again',
    }], 'provenance': {'request_id': 'expired-source'}}}

    async def expire(name, arguments, catalog):
        expiry_calls.append((name, arguments))
        return expired

    after.client.call = expire
    expired_result = asyncio.run(after.call('task-1', {**call, 'call_id': 'expired'}))
    assert expired_result['is_error'] is True
    assert json.loads(expired_result['result_json']) == expired
    assert after.verify('task-1', 'expired', reader, expired_result['observation'], expired_result['result_json'])
    assert expiry_calls == [(reader, call['arguments'])]
    assert after.issued_operations('task-1') == saved['operations']

    async def changed(*_):
        return {'structuredContent': {'status': 'ok', 'data': page(model_revision='other')}}
    after.client.call = changed
    with pytest.raises(GatewayError, match='gateway_output_invalid'):
        asyncio.run(after.call('task-1', {**call, 'call_id': 'changed'}))


def test_untyped_view_field_does_not_grant_view_access():
    producer, reader = 'data_gateway_start_export', 'data_gateway_custom_reader'
    resource = access([producer, reader], schemas={reader: {'inputSchema': {
        'type': 'object', 'properties': {'view_ref': {'type': 'string'}},
        'required': ['view_ref']}}})

    async def upstream(*_):
        return {'structuredContent': {'status': 'ok', 'data': {'view_ref': 'untyped'}}}

    resource.client.call = upstream
    asyncio.run(resource.call('task-1', {'call_id': 'produce', 'name': producer, 'arguments': {}}))
    assert resource.issued_operations('task-1') == []
    with pytest.raises(GatewayError, match='gateway_tool_not_admitted'):
        asyncio.run(resource.call('task-1', {'call_id': 'read', 'name': reader,
                                             'arguments': {'view_ref': 'untyped'}}))


def test_completed_view_job_grants_its_published_read_continuation():
    from test_grid_electrical_view import page

    producer, poll, reader = ('data_gateway_open_network_model_view',
        'data_gateway_get_network_model_job', 'data_gateway_read_network_model_view')
    resource = access([producer, poll, reader], schemas={
        poll: {'inputSchema': {'type': 'object', 'properties': {'job_ref': {'type': 'string'}}}},
        reader: {'inputSchema': {'type': 'object', 'properties': {
            'view_ref': {'type': 'string'}, 'stream': {'type': 'string'}},
            'required': ['view_ref', 'stream']}}})
    read_args = {'view_ref': 'view-one', 'stream': 'devices'}

    async def upstream(name, arguments, catalog):
        data = {
            producer: {'state': 'preparing', 'preparation_ref': 'prepare-one'},
            poll: {'job_ref': 'prepare-one', 'task_type': 'view_preparation', 'state': 'succeeded',
                'model_ref': 'model:one', 'model_revision': 'revision-one', 'view_ref': 'view-one',
                'next_action': {'tool': 'read_network_model_view', 'arguments': read_args}},
            reader: page(),
        }[name]
        return {'structuredContent': {'status': 'ok', 'data': data}}

    resource.client.call = upstream
    asyncio.run(resource.call('task-1', {'call_id': 'open', 'name': producer, 'arguments': {}}))
    asyncio.run(resource.call('task-1', {'call_id': 'poll', 'name': poll,
                                         'arguments': {'job_ref': 'prepare-one'}}))
    assert any(o['kind'] == 'view_ref' for o in resource.issued_operations('task-1'))
    assert asyncio.run(resource.call('task-1', {
        'call_id': 'read', 'name': reader, 'arguments': read_args}))['is_error'] is False


def test_published_locator_preserves_versioned_local_view_read():
    from test_grid_electrical_view import manifest, page

    producer, locator, reader = ('data_gateway_open_network_model_view',
        'data_gateway_locate_network_model_objects', 'data_gateway_read_network_model_view')
    schemas = {
        locator: {'inputSchema': {'type': 'object', 'properties': {
            'view_ref': {'type': 'string'}, 'objects': {'type': 'array'},
            'expected_model_revision': {'type': 'string'}}}},
        reader: {'inputSchema': {'type': 'object', 'properties': {
            'view_ref': {'type': 'string'}, 'stream': {'type': 'string'}}}}}
    resource = access([producer, locator, reader], schemas=schemas)
    read_args = {'view_ref': 'local-view', 'stream': 'devices'}

    async def upstream(name, arguments, catalog):
        data = {
            producer: manifest(),
            locator: {'view_ref': 'view-one', 'model_revision': 'revision-one',
                'source_snapshot_ref': 'snapshot-one', 'selection_ref': 'selection-one',
                'results': [{'matches': [{'local_view_ref': 'local-view',
                    'read_action': {'tool': 'read_network_model_view', 'arguments': read_args}}]}]},
            reader: page(view_ref='local-view'),
        }[name]
        return {'structuredContent': {'status': 'ok', 'data': data}}

    resource.client.call = upstream
    asyncio.run(resource.call('task-1', {'call_id': 'open', 'name': producer, 'arguments': {}}))
    asyncio.run(resource.call('task-1', {'call_id': 'locate', 'name': locator,
        'arguments': {'view_ref': 'view-one', 'expected_model_revision': 'revision-one', 'objects': []}}))
    assert asyncio.run(resource.call('task-1', {
        'call_id': 'read', 'name': reader, 'arguments': read_args}))['is_error'] is False


def test_response_loss_diagnostic_is_scoped_to_original_call():
    async def run():
        resource = access()

        async def lose_response(*args, **kwargs):
            raise GatewayError('gateway_result_body_unavailable', result_unknown=True,
                               gateway_observed_status='ok')

        resource.client.call = lose_response
        document = request()
        with pytest.raises(GatewayError, match='gateway_result_body_unavailable'):
            await resource.call('task-1', document)
        diagnostic = resource.response_loss('task-1', document['call_id'], document['name'])
        assert diagnostic['gateway_observed_status'] == 'ok'
        assert diagnostic['business_response'] == 'unavailable'
        assert diagnostic['automatic_retry'] is False
        assert resource.response_loss('different-task', document['call_id'], document['name']) is None
        assert resource.response_loss('task-1', document['call_id'], 'different-tool') is None

    asyncio.run(run())


def test_transient_pre_call_transport_error_on_idempotent_read_does_not_poison_task():
    resource = access()
    tool_name = request()['name']
    resource._tasks['task-1']['catalog']['tools'][tool_name]['annotations'] = {
        'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False,
    }
    calls = 0

    async def upstream(name, arguments, catalog):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise GatewayError('gateway_transport_failed', result_unknown=False)
        return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {'recovered': True}}}

    resource.client.call = upstream
    with pytest.raises(GatewayError) as first_err:
        asyncio.run(resource.call('task-1', request()))
    assert str(first_err.value) == 'gateway_transport_failed'
    assert first_err.value.retryable is True
    assert resource._tasks['task-1'].get('failure') is None

    recovered = asyncio.run(resource.call('task-1', {**request(), 'call_id': 'call-2'}))
    assert recovered['is_error'] is False and calls == 2

    # result_unknown=True or non-idempotent tools still stop further gateway calls in the task.
    async def unknown_fail(*_args):
        raise GatewayError('gateway_transport_failed', result_unknown=True)

    resource.client.call = unknown_fail
    with pytest.raises(GatewayError) as unknown_err:
        asyncio.run(resource.call('task-1', {**request(), 'call_id': 'call-3', 'arguments': {'probe': 2}}))
    assert unknown_err.value.retryable is False
    assert resource._tasks['task-1'].get('failure') == 'gateway_transport_failed'

    non_idempotent = access()
    non_idempotent._tasks['task-1']['catalog']['tools'][tool_name]['annotations'] = {
        'readOnlyHint': False, 'idempotentHint': False, 'destructiveHint': False,
    }
    async def pre_call_fail(*_args):
        raise GatewayError('gateway_transport_failed', result_unknown=False)
    non_idempotent.client.call = pre_call_fail
    with pytest.raises(GatewayError) as non_idem_err:
        asyncio.run(non_idempotent.call('task-1', request()))
    assert non_idem_err.value.retryable is False
    assert non_idempotent._tasks['task-1'].get('failure') == 'gateway_transport_failed'


def test_mjs_gateway_client_allows_retry_only_on_transient_non_executed_503():
    import json
    import subprocess
    from pathlib import Path

    module_url = (Path(__file__).resolve().parents[1] / 'src/capstone_agent/resources/general-data-gateway.mjs').as_uri()
    script = f"""
    import assert from 'node:assert/strict';
    import {{ createDataGatewayTools }} from {json.dumps(module_url)};

    const cfg = (taskId) => ({{
      deadlineAt: Date.now() + 30000,
      dataGateway: {{
        url: 'http://127.0.0.1:8790/data-gateway/' + taskId,
        grant: 'grant',
        taskId,
        catalog: {{
          revision: 'a'.repeat(64),
          tool_hashes: {{ data_gateway_search: 'b'.repeat(64) }},
          tools: {{
            data_gateway_search: {{
              name: 'search',
              description: 'Search',
              inputSchema: {{ type: 'object', properties: {{}} }},
            }},
          }},
        }},
      }},
    }});

    let attempt = 0;
    const [retryableTool] = createDataGatewayTools(cfg('task-retry'), {{
      fetchImpl: async () => {{
        attempt += 1;
        if (attempt === 1) {{
          return {{
            ok: false, status: 503,
            json: async () => ({{ error: 'gateway_transport_failed', executed: false, retryable: true }}),
          }};
        }}
        return {{
          ok: true, status: 200,
          json: async () => ({{
            result_json: JSON.stringify({{ structuredContent: {{ status: 'ok', data: {{ ok: true }} }} }}),
            observation: {{
              kind: 'external_gateway_observation', task_id: 'task-retry',
              tool_call_id: 'c2', tool: 'data_gateway_search',
              catalog_revision: 'a'.repeat(64), tool_schema_sha256: 'b'.repeat(64),
            }},
          }}),
        }};
      }},
    }});
    await assert.rejects(retryableTool.execute('c1', {{}}), /not executed.*retry/);
    const okRes = await retryableTool.execute('c2', {{}});
    assert.equal(okRes.isError, false);
    assert.equal(attempt, 2);

    let poisonCalls = 0;
    const [poisonTool] = createDataGatewayTools(cfg('task-poison'), {{
      fetchImpl: async () => {{
        poisonCalls += 1;
        return {{
          ok: false, status: 503,
          json: async () => ({{ error: 'gateway_transport_failed' }}),
        }};
      }},
    }});
    await assert.rejects(poisonTool.execute('p1', {{}}), /do not retry/);
    await assert.rejects(poisonTool.execute('p2', {{}}), /do not retry/);
    assert.equal(poisonCalls, 1);
    """
    proc = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


@pytest.mark.parametrize('decision,choices,actions,offer,explicit', [
    ('stop', True, 0, False, False), ('clarify', True, 0, False, False),
    ('done', False, 0, False, False), ('review', True, 1, False, True),
    ('review', False, 1, False, True), ('ready', False, 1, True, True),
    ('ready', True, 1, False, False), ('ready', False, True, False, False),
    ('stop', False, 1, False, False), ('unknown', False, 1, False, False),
])
def test_admitted_navigation_bounds_explicit_and_automatic_follow(decision, choices, actions, offer, explicit):
    resource = access()
    name = request()['name']
    step = {'tool': name, 'arguments': {'cursor': 'next'}}
    source = {'status': 'ok', 'data': {'has_more': True, 'next': step},
              'provenance': {'navigation': {'schema': 'gateway-navigation/1', 'decision': decision,
                    'repeat_same_input': False, 'requires_choice': choices, 'action_count': actions},
                    'next_actions': [step] if actions else []}}
    sent = []
    async def read(*_):
        sent.append(1)
        return {'structuredContent': deepcopy(source)}
    resource.client.call = read
    asyncio.run(resource.call('task-1', request()))
    choice = resource._issued_choice('task-1', 'call-1', '/data/next')
    assert bool(choice) is explicit
    if choice:
        assert choice[1].repeatable is offer
    with pytest.raises(GatewayError, match='gateway_operation_retry_blocked'):
        asyncio.run(resource.call('task-1', dict(request(), call_id='again', observation_policy={'refresh_reason': 'why'})))
    assert len(sent) == 1


@pytest.mark.parametrize('patch', [
    {'provenance': {'navigation': None}},
    {'provenance': {'navigation': {'schema': 'gateway-navigation/2'}}},
    {'provenance': {'source_access_policy': {'retryable': False}}},
    {'provenance': {'agent_guidance': {'retry_same_request': False}}},
    {'data': {'window_check': {'state': 'ambiguous'}}},
    {'data': {'business_resolution': {'state': 'needs_component_selection'}}},
    {'data': {'retry_same_request': False}},
    {'data': {'replan_required': True}},
])
def test_no_repeat_on_typed_stops_but_row_payload_cannot_take_control(patch):
    resource = access()
    bodies = []
    async def read(name, arguments, catalog):
        bodies.append(arguments)
        header = patch if not arguments else {'data': {'rows': [patch]}}
        return {'structuredContent': {'status': 'partial', **header}}
    resource.client.call = read
    asyncio.run(resource.call('task-1', request()))
    with pytest.raises(GatewayError, match='gateway_operation_retry_blocked'):
        asyncio.run(resource.call('task-1', dict(request(), call_id='again')))
    for call_id in ('a', 'b'):
        asyncio.run(resource.call('task-1', dict(request(), call_id=call_id, arguments={'q': 2})))
    assert len(bodies) == 3


def test_exact_progressive_read_grant_coalesces_before_dispatch_and_keeps_status_live():
    resource = access()
    sent = []
    name = request()['name']
    record = resource._tasks['task-1']
    record['catalog']['progressive'] = {}
    record['exact_tools'] = {name: {'inputSchema': {'type': 'object'},
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}}
    async def read(name, arguments, catalog):
        sent.append(dict(arguments))
        await asyncio.sleep(0)
        return {'structuredContent': {'status': 'ok', 'data': {'rows': []}}}
    resource.client.call = read
    async def parallel():
        return await asyncio.gather(*(resource.call('task-1', dict(request(), call_id=str(i))) for i in range(5)))
    answers = asyncio.run(parallel())
    assert sent == [{}]
    assert [a['observation'].get('reused_from') for a in answers] == [None, '0', '0', '0', '0']
    for i in (1, 2):
        asyncio.run(resource.call('task-1', dict(request(), call_id=f'status-{i}', arguments={'job_id': 'job'})))
    assert sent == [{}, {'job_id': 'job'}, {'job_id': 'job'}]


def test_discovery_cannot_bypass_stop_with_defaults_or_singleton_batch():
    name = request()['name']
    resource = access(schemas={name: {'name': 'discover_national_bus',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}})
    sent = []
    async def read(name, arguments, catalog):
        sent.append(arguments)
        await asyncio.sleep(0)
        return {'structuredContent': {'status': 'partial', 'data': {'retry_same_request': False}}}
    resource.client.call = read
    def ask(i, **arguments):
        return resource.call('task-1', dict(request(), call_id=str(i), arguments=arguments))
    async def parallel():
        return await asyncio.gather(ask(1, business_goal='负荷'),
             ask(2, business_goals=['负荷'], choice_page=1, object_type='电网', sample_minutes=1),
             return_exceptions=True)
    first, duplicate = asyncio.run(parallel())
    assert first['is_error'] is False
    assert isinstance(duplicate, GatewayError) and str(duplicate) == 'gateway_operation_retry_blocked'
    asyncio.run(ask(3, business_goal='负荷', business_scope='调度口径'))
    asyncio.run(ask(4, business_goal='负荷', choice_page=2))
    assert len(sent) == 3


def test_managed_job_wait_polls_until_terminal_and_emits_progress():
    name = request()['name']
    resource = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    progress_events = []
    resource._tasks['task-1']['progress_observer'] = progress_events.append
    replies = [
        {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-42', 'state': 'running', 'completed_shards': 20, 'total_shards': 120,
            'point_count': 7200, 'committed_evidence_pages': 20, 'source_calls': 21, 'poll_after_seconds': 0}}},
        {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-42', 'state': 'running', 'completed_shards': 60, 'total_shards': 120,
            'point_count': 21600, 'committed_evidence_pages': 60, 'source_calls': 61, 'poll_after_seconds': 0}}},
        {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
            'job_id': 'job-42', 'state': 'succeeded', 'completed_shards': 120, 'total_shards': 120,
            'point_count': 43200, 'committed_evidence_pages': 120, 'source_calls': 120}}},
    ]
    calls = []
    async def poll(tool_name, arguments, catalog):
        calls.append(dict(arguments))
        return replies[len(calls) - 1]
    resource.client.call = poll
    response = asyncio.run(resource.call('task-1', dict(request(), call_id='poll-1',
        arguments={'job_id': 'job-42', 'wait_seconds': 15})))
    assert len(calls) == 3
    assert all(c == {'job_id': 'job-42', 'wait_seconds': 15} for c in calls)
    parsed = __import__('json').loads(response['result_json'])
    assert parsed['structuredContent']['status'] == 'ok'
    assert parsed['structuredContent']['data']['state'] == 'succeeded'
    assert parsed['structuredContent']['data']['completed_shards'] == 120
    assert [e['completed_shards'] for e in progress_events] == [20, 60]
    assert resource._tasks['task-1']['diagnostic_calls'][-1]['managed_poll_count'] == 3


def test_managed_job_wait_stops_on_stall_and_transient_vs_permanent_pause():
    name = request()['name']
    # Stall circuit breaker: 2 non-advancing polls stop immediately.
    resource = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    calls = 0
    async def stalled(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-stall', 'state': 'running', 'completed_shards': 50, 'total_shards': 120,
            'point_count': 18000, 'committed_evidence_pages': 50, 'source_calls': 50, 'poll_after_seconds': 0}}}
    resource.client.call = stalled
    res = asyncio.run(resource.call('task-1', dict(request(), call_id='stall-1',
        arguments={'job_id': 'job-stall', 'wait_seconds': 15})))
    assert calls == 3  # initial + 2 stalled checks
    assert __import__('json').loads(res['result_json'])['structuredContent']['data']['state'] == 'running'

    # Errored paused state stops immediately without extra retry.
    resource2 = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    pause_calls = 0
    async def paused_err(tool_name, arguments, catalog):
        nonlocal pause_calls
        pause_calls += 1
        if pause_calls == 1:
            return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
                'job_id': 'job-p', 'state': 'running', 'completed_shards': 50, 'total_shards': 120,
                'poll_after_seconds': 0}}}
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-p', 'state': 'paused', 'completed_shards': 50, 'total_shards': 120,
            'error': 'rate_limited'}}}
    resource2.client.call = paused_err
    res2 = asyncio.run(resource2.call('task-1', dict(request(), call_id='pause-err-1',
        arguments={'job_id': 'job-p', 'wait_seconds': 15})))
    assert pause_calls == 2
    assert __import__('json').loads(res2['result_json'])['structuredContent']['data']['state'] == 'paused'


def test_managed_job_wait_skipped_without_wait_seconds_or_cancelled():
    name = request()['name']
    resource = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    seen = 0
    async def running(tool_name, arguments, catalog):
        nonlocal seen
        seen += 1
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-nowait', 'state': 'running', 'completed_shards': seen, 'total_shards': 120,
            'poll_after_seconds': 1}}}
    resource.client.call = running
    asyncio.run(resource.call('task-1', dict(request(), call_id='nw-1', arguments={'job_id': 'job-nowait', 'wait_seconds': 0})))
    assert seen == 1
    asyncio.run(resource.call('task-1', dict(request(), call_id='nw-2', arguments={'job_id': 'job-nowait'})))
    assert seen == 2

    # Cancellation during managed sleep propagates cleanly.
    async def run_cancel():
        task = asyncio.create_task(resource.call('task-1', dict(request(), call_id='cancel-1',
            arguments={'job_id': 'job-nowait', 'wait_seconds': 15})))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run_cancel())
    assert resource._tasks['task-1']['diagnostic_calls'][-1]['status'] == 'cancelled'


def test_managed_job_wait_preserves_partial_on_poll_error_and_rechecks_transient_pause():
    import json as _json
    name = request()['name']

    # Poll error on subsequent check keeps previously verified partial receipt.
    resource = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    calls = 0
    async def fail_on_second(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
                'job_id': 'job-err', 'state': 'running', 'completed_shards': 30, 'total_shards': 120,
                'point_count': 10800, 'poll_after_seconds': 0}}}
        raise GatewayError('gateway_transport_failed')
    resource.client.call = fail_on_second
    res = asyncio.run(resource.call('task-1', dict(request(), call_id='err-keep-1',
        arguments={'job_id': 'job-err', 'wait_seconds': 15})))
    assert calls == 2
    saved = _json.loads(res['result_json'])['structuredContent']['data']
    assert saved['state'] == 'running' and saved['completed_shards'] == 30
    assert resource._tasks['task-1']['diagnostic_calls'][-1]['managed_poll_error'] == 'gateway_transport_failed'

    # Error-free transient pause rechecks once after 2s and resumes to succeeded.
    resource2 = access(schemas={name: {'name': 'get_national_measurement_query',
        'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}}},
        managed_job_wait_seconds=10.0)
    seq = [
        {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-tp', 'state': 'running', 'completed_shards': 50, 'total_shards': 120,
            'poll_after_seconds': 0}}},
        {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-tp', 'state': 'paused', 'completed_shards': 50, 'total_shards': 120,
            'error': None, 'failure': None}}},
        {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-tp', 'state': 'running', 'completed_shards': 80, 'total_shards': 120,
            'poll_after_seconds': 0}}},
        {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
            'job_id': 'job-tp', 'state': 'succeeded', 'completed_shards': 120, 'total_shards': 120}}},
    ]
    idx = 0
    async def transient_pause(tool_name, arguments, catalog):
        nonlocal idx
        out = seq[idx]
        idx += 1
        return out
    resource2.client.call = transient_pause
    res2 = asyncio.run(resource2.call('task-1', dict(request(), call_id='tp-1',
        arguments={'job_id': 'job-tp', 'wait_seconds': 15})))
    assert idx == 4
    final = _json.loads(res2['result_json'])['structuredContent']
    assert final['status'] == 'ok' and final['data']['state'] == 'succeeded'


def test_sync_prepare_staggers_behind_active_managed_job_wait():
    poll_tool = 'data_gateway_get_national_measurement_query'
    prep_tool = 'data_gateway_prepare_national_measurement_query'
    resource = access(schemas={
        poll_tool: {'name': 'get_national_measurement_query',
                    'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}},
        prep_tool: {'name': 'prepare_national_measurement_query',
                    'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}},
    }, managed_job_wait_seconds=10.0)
    resource._tasks['task-1']['catalog']['tool_hashes'][poll_tool] = 'e' * 64
    resource._tasks['task-1']['catalog']['tool_hashes'][prep_tool] = 'f' * 64
    timeline = []
    poll_calls = 0

    async def upstream(tool_name, arguments, catalog):
        nonlocal poll_calls
        if tool_name == poll_tool:
            poll_calls += 1
            timeline.append(f'poll-{poll_calls}')
            if poll_calls == 1:
                await asyncio.sleep(0.05)
                return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
                    'job_id': 'job-1', 'state': 'running', 'completed_shards': 20, 'total_shards': 120,
                    'poll_after_seconds': 0.1}}}
            return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
                'job_id': 'job-1', 'state': 'succeeded', 'completed_shards': 120, 'total_shards': 120}}}
        timeline.append('prepare')
        return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {'job_id': 'job-2', 'state': 'succeeded'}}}

    resource.client.call = upstream

    async def run_both():
        t1 = asyncio.create_task(resource.call('task-1', dict(request(), name=poll_tool, call_id='poll-1',
            arguments={'job_id': 'job-1', 'wait_seconds': 15})))
        await asyncio.sleep(0.08)
        t2 = asyncio.create_task(resource.call('task-1', dict(request(), name=prep_tool, call_id='prep-1',
            arguments={'start_time': '2026-11-01T00:00:00+08:00', 'end_time': '2026-12-01T00:00:00+08:00',
                       'max_initial_calls': 10, 'wait_seconds': 15})))
        await asyncio.gather(t1, t2)

    asyncio.run(run_both())
    assert timeline == ['poll-1', 'poll-2', 'prepare']


def test_managed_wait_enters_on_paused_when_background_running():
    poll_tool = 'data_gateway_get_national_measurement_query'
    resource = access(schemas={
        poll_tool: {'name': 'get_national_measurement_query',
                    'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}},
    }, managed_job_wait_seconds=10.0)
    resource._tasks['task-1']['catalog']['tool_hashes'][poll_tool] = '1' * 64
    calls = 0

    async def upstream(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
                'job_id': 'job-paused', 'state': 'paused', 'background_running': True,
                'completed_shards': 10, 'total_shards': 120, 'poll_after_seconds': 0.05}}}
        return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
            'job_id': 'job-paused', 'state': 'succeeded', 'completed_shards': 120, 'total_shards': 120}}}

    resource.client.call = upstream
    result = asyncio.run(resource.call('task-1', dict(request(), name=poll_tool, call_id='poll-p1',
        arguments={'job_id': 'job-paused', 'wait_seconds': 15})))
    assert calls == 2
    assert json.loads(result['result_json'])['structuredContent']['data']['state'] == 'succeeded'


def test_explicit_fetch_retry_failed_bypasses_blocked_requests():
    fetch_tool = 'data_gateway_fetch_national_measurements'
    resource = access(schemas={
        fetch_tool: {'name': 'fetch_national_measurements',
                     'annotations': {'readOnlyHint': False, 'idempotentHint': False, 'destructiveHint': False}},
    }, managed_job_wait_seconds=0.0)
    resource._tasks['task-1']['catalog']['tool_hashes'][fetch_tool] = '2' * 64
    calls = 0

    async def upstream(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {'isError': False, 'structuredContent': {
                'status': 'error',
                'data': {'job_id': 'job-r1', 'state': 'failed', 'error': 'BridgeError',
                         'failure': {'explicit_retry_required': True, 'shard_index': 7}},
                'provenance': {'request_id': 'req-1', 'source_access_policy': {
                    'schema': 'gateway-source-access/1', 'automatic_retry': False, 'result_state': 'unknown',
                    'request_sent': True, 'remote_execution_possible': True}},
            }}
        return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
            'job_id': 'job-r1', 'state': 'succeeded', 'completed_shards': 120, 'total_shards': 120}}}

    resource.client.call = upstream
    args = {'job_id': 'job-r1', 'retry_failed': True, 'background': True}
    first = asyncio.run(resource.call('task-1', dict(request(), name=fetch_tool, call_id='f-1', arguments=args)))
    assert json.loads(first['result_json'])['structuredContent']['data']['state'] == 'failed'
    second = asyncio.run(resource.call('task-1', dict(request(), name=fetch_tool, call_id='f-2', arguments=args)))
    assert json.loads(second['result_json'])['structuredContent']['data']['state'] == 'succeeded'
    assert calls == 2


def test_four_background_measurement_fetches_gated_to_two_workers(monkeypatch):
    fetch_tool = 'data_gateway_fetch_national_measurements'
    poll_tool = 'data_gateway_get_national_measurement_query'
    resource = access(schemas={
        fetch_tool: {'name': 'fetch_national_measurements',
                     'annotations': {'readOnlyHint': False, 'idempotentHint': False, 'destructiveHint': False}},
        poll_tool: {'name': 'get_national_measurement_query',
                    'annotations': {'readOnlyHint': True, 'idempotentHint': True, 'destructiveHint': False}},
    }, managed_job_wait_seconds=30.0)
    resource._tasks['task-1']['catalog']['tool_hashes'][fetch_tool] = '3' * 64
    resource._tasks['task-1']['catalog']['tool_hashes'][poll_tool] = '4' * 64
    resource._tasks['task-1']['allowed_tools'] = {fetch_tool, poll_tool}

    active = set()
    max_active = 0
    poll_counts = {}
    started = []

    async def fast_sleep(_delay):
        return None

    monkeypatch.setattr(asyncio, 'sleep', fast_sleep)

    async def upstream(tool_name, arguments, catalog):
        nonlocal max_active
        jid = arguments['job_id']
        if tool_name == fetch_tool:
            if len(active) >= 2:
                return {'isError': True, 'structuredContent': {
                    'status': 'error', 'data': None,
                    'gaps': [{'reason': 'invalid_query', 'message': 'busy'}],
                    'provenance': {'source_access_attempted': False, 'source_requests': 0},
                }}
            active.add(jid)
            max_active = max(max_active, len(active))
            started.append(jid)
            return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
                'job_id': jid, 'state': 'running', 'background_running': True,
                'completed_shards': 1, 'total_shards': 120}}}
        # poll_tool finishes a job on the 2nd check
        poll_counts[jid] = poll_counts.get(jid, 0) + 1
        if poll_counts[jid] >= 2:
            active.discard(jid)
            return {'isError': False, 'structuredContent': {'status': 'ok', 'data': {
                'job_id': jid, 'state': 'succeeded', 'background_running': False,
                'completed_shards': 120, 'total_shards': 120}}}
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': jid, 'state': 'running', 'background_running': True,
            'completed_shards': 60, 'total_shards': 120}}}

    resource.client.call = upstream

    async def run_four():
        return await asyncio.gather(*[
            resource.call('task-1', dict(request(), name=fetch_tool, call_id=f'bg-{i}',
                                         arguments={'job_id': f'job-{i}', 'background': True}))
            for i in range(4)
        ])

    results = asyncio.run(run_four())
    assert max_active == 2
    assert len(started) == 4
    for r in results:
        assert r['is_error'] is False
        assert json.loads(r['result_json'])['structuredContent']['data']['state'] == 'running'


def test_bg_worker_limit_error_retries_and_does_not_block_requests(monkeypatch):
    fetch_tool = 'data_gateway_fetch_national_measurements'
    resource = access(schemas={
        fetch_tool: {'name': 'fetch_national_measurements',
                     'annotations': {'readOnlyHint': False, 'idempotentHint': False, 'destructiveHint': False}},
    }, managed_job_wait_seconds=30.0)
    resource._tasks['task-1']['catalog']['tool_hashes'][fetch_tool] = '5' * 64
    calls = 0

    async def fast_sleep(_delay):
        return None

    monkeypatch.setattr(asyncio, 'sleep', fast_sleep)

    async def upstream(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        if calls <= 2:
            return {'isError': True, 'structuredContent': {
                'status': 'error', 'data': None,
                'gaps': [{'reason': 'invalid_query', 'message': 'Two background jobs active'}],
                'provenance': {'request_id': f'req-{calls}', 'source_access_attempted': False, 'source_requests': 0,
                               'source_access_policy': {'schema': 'gateway-source-access/1', 'automatic_retry': False,
                                                        'result_state': 'unknown', 'request_sent': False,
                                                        'remote_execution_possible': False}},
            }}
        return {'isError': False, 'structuredContent': {'status': 'partial', 'data': {
            'job_id': 'job-ext', 'state': 'running', 'background_running': True,
            'completed_shards': 0, 'total_shards': 120}}}

    resource.client.call = upstream
    res = asyncio.run(resource.call('task-1', dict(request(), name=fetch_tool, call_id='ext-1',
                                                   arguments={'job_id': 'job-ext', 'background': True})))
    assert calls == 3
    assert res['is_error'] is False
    assert not resource._tasks['task-1'].get('blocked_requests')

    # Also verify exhausted retries never poison blocked_requests.
    calls = 0

    async def always_busy(tool_name, arguments, catalog):
        nonlocal calls
        calls += 1
        return {'isError': True, 'structuredContent': {
            'status': 'error', 'data': None,
            'gaps': [{'reason': 'invalid_query', 'message': 'Two background jobs active'}],
            'provenance': {'request_id': f'busy-{calls}', 'source_access_attempted': False, 'source_requests': 0,
                           'retry_policy': 'explicit_only'},
        }}

    resource.client.call = always_busy
    exhausted = asyncio.run(resource.call('task-1', dict(request(), name=fetch_tool, call_id='ext-2',
                                                         arguments={'job_id': 'job-ext-2', 'background': True})))
    assert calls == 4  # 1 initial + 3 retries
    assert exhausted['is_error'] is True
    assert not resource._tasks['task-1'].get('blocked_requests')
