"""End-to-end from admitted history to immutable resource and reviewed claims."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.data_gateway_mcp import fingerprint
from capstone_agent.gateway_retrieval_plan import ReadonlyArtifactStore, run_readonly_retrieval_plan
from capstone_agent.reviewed_retrieval import Grant, ReviewedRetrieval, Selection, _publish
from capstone_agent.thread_resources import ResourceUploads
from test_enterprise_normal_chat import chat_store
from capstone_agent.thread_service import PostgresThreadService
from test_action_proposal_postgres import postgres
from test_gateway_trace_pages import Events, trace
from test_p1_p2_capabilities import _PlanAccess, _PlanRegistry, _plan_tools


@pytest.fixture
def postgres_thread_service(postgres):
    service = PostgresThreadService(postgres)
    service.initialize()
    return service, 'thr_test_review'


@pytest.fixture
def scenario(chat_store):
    service, thread = chat_store
    events = Events()
    events.append('attempt_started')
    for index in range(3):
        args = {'window': 'old', 'index': index, 'text': '${literal}'}
        events.append(gateway_call_trace={**trace(index), 'instance_id': 'inst-plan-1',
            'registered_tool_name': 'gw_query_rows', 'tool_contract_revision': 'rev-rows-1',
            'arguments': args, 'arguments_sha256': fingerprint(args)})
    events.append('attempt_completed')
    tools = _plan_tools()
    tools['gw_query_rows']['outputSchema'] = {'properties': {'complete': {'type': 'boolean'}}}
    state = {'grants': [Grant('scope', 'v1') for _ in range(3)], 'approved': {}, 'calls': []}

    def read(_, args, catalog):
        assert args['text'] == '${literal}'
        state['calls'].append(args['index'])
        return {'structuredContent': {'complete': True, 'rows': [
            {'object': name, 'window': args['window'], 'unit': 'MW', 'value': value}
            for name, value in [('a', 10), ('b', 20), ('c', 20)]]}}

    access = _PlanAccess('demo', tools, read)
    registry = _PlanRegistry({'demo': access})
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=100)
    selections = (Selection('one', '0', ('window',), ('value',)),
                  Selection('two', '1', depends_on=('one',)), Selection('three', '2'))
    inputs = (thread, 'latest', selections, 'pack-v1')
    app = ReviewedRetrieval(service=events, uploads=uploads, authorize=lambda *_: True,
        resolve_grant=lambda trace, args: state['grants'][args['index']],
        review=lambda version, parameters: state['approved'].get(version),
        execute=lambda doc: run_readonly_retrieval_plan(registry, doc),
        open_artifact=lambda _: pytest.fail('inline'))
    method = app.candidate(*inputs)
    assert 'literal' not in json.dumps(method)
    state['approved'][method['method_sha256']] = 'review-1'
    return app, inputs, state


def test_select_replay_and_compare_to_full(scenario):
    app, inputs, state = scenario
    first = app.replay(*inputs)
    assert first['status'] == 'ready', first
    assert state['calls'] == [0, 1, 2]
    state['calls'].clear()
    assert app.replay(*inputs, prior=first)['steps']['one']['reused']
    assert not state['calls']
    params = {'one': {'window': 'new'}}
    changed = app.replay(*inputs, parameters=params, prior=first)
    assert state['calls'] == [0, 1]
    full = app.replay(*inputs, parameters=params)
    assert [s['resource'] for s in full['steps'].values()] == [
        s['resource'] for s in changed['steps'].values()]
    assert first['steps']['one']['resource'] != changed['steps']['one']['resource']


def test_reauthorization_and_partial_resume(scenario):
    app, inputs, state = scenario
    first = app.replay(*inputs)
    state['grants'][0] = None
    blocked = app.replay(*inputs, prior=first)
    assert blocked['status'] == 'partial'
    assert [s['status'] for s in blocked['steps'].values()] == ['blocked', 'blocked', 'ok']
    state['grants'][0] = Grant('other', None)
    state['calls'].clear()
    assert app.replay(*inputs, prior=blocked)['status'] == 'ready'
    assert state['calls'] == [0, 1]
    state['approved'].clear()
    with pytest.raises(PermissionError):
        app.replay(*inputs, prior=first)
    assert app.replay(*inputs, rehearsal=True)['approval'] is None


def test_method_rejects_changed_source_and_parameters(scenario):
    app, inputs, state = scenario
    with pytest.raises(ValueError, match='unapproved parameter'):
        app.replay(*inputs, parameters={'one': {'index': 1}})
    with pytest.raises(PermissionError):
        app.replay(*inputs[:-1], 'pack-v2')
    app.service.events[1].payload['gateway_call_trace']['arguments']['index'] = 8
    with pytest.raises(ValueError, match='changed trace'):
        app.replay(*inputs)
    assert not state['calls']


def test_verified_spill_promotes_once_and_survives_eviction(tmp_path, chat_store):
    service, thread = chat_store
    store = ReadonlyArtifactStore(tmp_path, max_items=1)
    uploads = ResourceUploads(service, MemoryObjectStore(), chunk_bytes=4)
    data = b'{"key":123456}'
    ref = store.put(data)
    entry = {'spilled': True, 'artifact_ref': ref, 'result_sha256': sha256(data).hexdigest(),
             'provenance': {'byte_length': len(data)}}
    bad = deepcopy(entry)
    bad['result_sha256'] = 'e' * 64
    with pytest.raises(ValueError):
        _publish(uploads, thread, bad, store.open_verified)
    saved = _publish(uploads, thread, entry, store.open_verified)
    store.put(b'evict')
    assert _publish(uploads, thread, entry, store.open_verified) == saved
    assert b''.join(uploads.read(thread, saved['resource_id'], version=saved['version'])) == data
