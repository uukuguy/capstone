import pytest

from capstone_agent.data_gateway_mcp import GatewayError
from capstone_agent.gateway_retrieval_plan import run_readonly_retrieval_plan
from test_p1_p2_capabilities import _PlanAccess, _PlanRegistry, _plan_tools


def test_trace_reads_only_the_immutable_task_binding():
    from capstone_agent.pi_delegation import _freeze
    from capstone_agent.general_pi_server import _trace_source

    source = {'connection_id': 'c', 'instance_id': 'instance'}
    context = _freeze({'gateway_binding': {**source, 'catalog_revision': 'rev'}})
    assert _trace_source(context) == source
    assert _trace_source(None) == {}
    assert _trace_source({'gateway_binding': {'connection_id': 'c'}}) == {}


def test_inspect_resolves_only_selected_progressive_contracts():
    from capstone_agent.gateway_connections_runtime import inspect_gateway_tools

    access = _PlanAccess('demo', _plan_tools(), lambda *_: pytest.fail('no invocation'))
    access.catalog['progressive'] = {}
    calls = []

    async def exact(names, catalog):
        calls.append(names)
        return {name: {**catalog['tools'][name], 'inputSchema': {'properties': {'window': {}}}}
                for name in names}

    access.client.exact_contracts = exact
    registry = _PlanRegistry({'demo': access})
    inspect_gateway_tools(registry, {'connection_id': 'demo'})
    assert not calls
    result = inspect_gateway_tools(registry, {
        'connection_id': 'demo', 'tool_names': ['query_rows'],
        'expected_tools': [{'tool_name': 'query_rows', 'required_input_fields': ['window']}],
    })
    assert calls == [['gw_query_rows']]
    assert result['instance_id'] == 'inst-plan-1'
    assert 'window' in result['tools'][0]['input_schema']['properties']
    assert not result['has_drift']


def run(payload, **options):
    access = _PlanAccess('demo', _plan_tools(), lambda *_: {'structuredContent': payload})
    step = {'step_id': 's', 'connection_id': 'demo', 'tool_name': 'query_rows', **options}
    return run_readonly_retrieval_plan(_PlanRegistry({'demo': access}), {'steps': [step]})


def test_full_columns_are_checked_without_summary_truncation():
    columns = [f'c{i}' for i in range(65)]
    assert run({'columns': columns, 'rows': [list(range(65))]}, required_columns=['c64'])['ok']
    result = run({'columns': ['x' * 65], 'rows': [[1]]}, required_columns=['x' * 64])
    assert result['status'] == 'drifted'
    assert not result['data_handles']


def test_unknown_rows_do_not_pass_nonempty_check():
    result = run({'status': 'pending'}, on_empty='fail_step')
    assert result['steps'][0]['status'] == 'unverified'
    assert not result['data_handles']


def test_contract_revision_is_checked_before_execution():
    with pytest.raises(GatewayError, match='gateway_contract_changed'):
        run({'columns': ['id'], 'rows': [['a']]}, expected_contract_revision='old')


def test_instance_is_checked_before_execution():
    with pytest.raises(GatewayError, match='gateway_instance_changed'):
        run({'columns': ['id'], 'rows': [['a']]}, expected_instance_id='other')


def test_completeness_cannot_be_inferred_from_a_page():
    result = run({'columns': ['id'], 'rows': [['a']]}, require_complete=True)
    assert result['steps'][0]['status'] == 'unverified'
    assert result['steps'][0]['drift_reason'] == 'result_completeness_unknown'
    assert not result['data_handles']


@pytest.mark.parametrize(('marker', 'expected'), [(True, 'partial'), (False, 'complete')])
def test_coverage_requires_evidence_from_declared_output(marker, expected):
    tools = _plan_tools()
    tools['gw_query_rows']['outputSchema'] = {'properties': {
        'status': {'enum': ['ok', 'partial', 'unavailable', 'error']},
        'gaps': {}, 'provenance': {},
        'data': {'properties': {'has_more': {'type': 'boolean'}}},
    }}
    payload = {'status': 'ok', 'gaps': [], 'data': {'has_more': marker, 'rows': [{'id': 1}]}}
    access = _PlanAccess('demo', tools, lambda *_: {'structuredContent': payload})
    registry = _PlanRegistry({'demo': access})
    step = {'step_id': 's', 'connection_id': 'demo', 'tool_name': 'query_rows',
            'require_complete': True, 'expected_instance_id': 'inst-plan-1',
            'expected_contract_revision': 'rev-rows-1'}
    receipt = run_readonly_retrieval_plan(registry, {'steps': [step]})
    assert receipt['steps'][0]['coverage'] == expected
    assert ('s' in receipt['data_handles']) == (not marker)
    payload['gaps'] = [{'reason': 'partial'}]
    assert not run_readonly_retrieval_plan(registry, {'steps': [step]})['ok']


def test_heterogeneous_rows_and_short_arrays_are_not_verified():
    assert not run({'records': [{'id': 1}, {'other': 2}]}, required_columns=['id'])['ok']
    assert not run({'columns': ['id'], 'rows': [[]]}, required_columns=['id'])['ok']


def test_changed_instance_after_call_is_rejected():
    access = _PlanAccess('demo', _plan_tools(), lambda *_: {'structuredContent': {'rows': []}})
    registry = _PlanRegistry({'demo': access})
    original = registry.access_for
    def changed(connection_id=None, instance_id=None, *, refresh=False, cached_only=False):
        if refresh:
            access.publication = lambda: {'available': True, 'catalog': access.catalog,
                                          'identity': {'instance_id': 'replacement'}}
        return original(connection_id, instance_id, refresh=refresh, cached_only=cached_only)
    registry.access_for = changed
    with pytest.raises(GatewayError, match='gateway_instance_changed'):
        run_readonly_retrieval_plan(registry, {'steps': [{'step_id': 's', 'connection_id': 'demo',
                                    'tool_name': 'query_rows', 'expected_instance_id': 'inst-plan-1'}]})
