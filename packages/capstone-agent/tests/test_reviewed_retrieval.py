"""End-to-end from admitted history to immutable resource and reviewed claims."""
from copy import deepcopy
from hashlib import sha256
import json

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.data_gateway_mcp import fingerprint
from capstone_agent.gateway_retrieval_plan import ReadonlyArtifactStore, run_readonly_retrieval_plan
from capstone_agent.reviewed_retrieval import Grant, ReviewedRetrieval, Selection, _publish
import capstone_agent.reviewed_retrieval as reviewed_retrieval
from capstone_agent.reviewed_claims import Claim, compare_claims, review_claims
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
    state = {'grants': [Grant('scope', 'v1') for _ in range(3)], 'approved': {}, 'calls': [],
             'values': {'a': 10, 'b': 20, 'c': 20}}

    def read(_, args, catalog):
        assert args['text'] == '${literal}'
        state['calls'].append(args['index'])
        return {'structuredContent': {'complete': True, 'rows': [
            {'object': name, 'window': args['window'], 'unit': 'MW', 'value': value}
            for name, value in state['values'].items()]}}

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


def test_approved_claims_diffs_and_drafts(scenario):
    app, inputs, state = scenario
    run = app.replay(*inputs)
    specs = [Claim('m', 'one', 'a', 'old', 'MW', 'value'),
             Claim('equal', 'two', 'b', 'old', 'MW', 'value', 'above', '20'),
             Claim('rank', 'three', 'a', 'old', 'MW', 'value', 'rank_desc'),
             Claim('tie', 'three', 'b', 'old', 'MW', 'value', 'rank_desc')]

    def check(receipt, budget=2048):
        return review_claims(app.uploads, receipt, approved_claims=lambda _: specs, max_bytes=budget)

    report = check(run)
    assert report['status'] == 'ready'
    assert [v['result'] for v in report['claims'].values()] == ['10', False, 3, 1]
    assert report['claims']['tie']['row_index'] == 1
    assert not compare_claims(report, check(app.replay(*inputs, prior=run)))
    state['grants'][0] = Grant('v2', 'v2')
    revised = check(app.replay(*inputs, prior=run))
    assert set(compare_claims(report, revised)) == {'m', 'equal'}
    assert check(run, 2)['claims']['m']['reason'] == 'partition_required'
    bad = deepcopy(run)
    bad['steps']['one']['resource']['sha256'] = 'a' * 64
    bad['steps']['two']['observation_only'] = True
    bad['steps']['three']['coverage'] = 'partial'
    assert all(c['status'] == 'draft' for c in check(bad)['claims'].values())
    with pytest.raises(PermissionError):
        check({**run, 'approval': None})
    specs.append(Claim('unknown', 'three', 'a', 'old', 'MWh', 'value'))
    assert check(run)['claims']['unknown']['status'] == 'draft'


def test_draft_report_tracks_method_and_unknown_source(scenario):
    app, inputs, _ = scenario
    claim = Claim('m', 'one', 'a', 'old', 'MW', 'value')
    run = app.replay(*inputs)
    run['steps']['one'] = {'status': 'blocked'}
    first = review_claims(app.uploads, run, approved_claims=lambda _: [claim], max_bytes=2048)
    changed = review_claims(app.uploads, {**run, 'method_sha256': 'new-method'},
                            approved_claims=lambda _: [claim], max_bytes=2048)
    assert compare_claims(first, changed)['m']['reason'] == 'method_changed'
    assert compare_claims(first, first)['m']['reason'] == 'review_required'


def test_incremental_claims_match_full_recalculation(scenario):
    app, inputs, state = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value'),
              Claim('b', 'one', 'b', 'old', 'MW', 'value'),
              Claim('rank', 'one', 'a', 'old', 'MW', 'value', 'rank_desc')]
    approved = lambda _: claims
    first = app.replay(*inputs)
    previous = review_claims(app.uploads, first, approved_claims=approved, max_bytes=2048)
    state['values']['b'] = 30
    state['grants'][0] = Grant('scope', 'v2')
    run = app.replay(*inputs, prior=first)
    increment = review_claims(app.uploads, run, approved_claims=approved, max_bytes=2048, prior=previous)
    full = review_claims(app.uploads, run, approved_claims=approved, max_bytes=2048)
    assert increment['claims'] == full['claims']
    assert compare_claims(previous, increment) == compare_claims(previous, full)
    assert increment['evaluation']['reused'] == ['a']
    assert set(increment['evaluation']['checked']) == {'b', 'rank'}


@pytest.mark.parametrize('change', ['scope', 'arguments', 'dependency', 'method',
                                    'approval', 'unknown_dependency', 'unknown_coverage', 'prior_schema'])
def test_incremental_claims_recheck_changed_or_unknown_context(scenario, change):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    approved = lambda _: claims
    run = app.replay(*inputs)
    prior = review_claims(app.uploads, run, approved_claims=approved, max_bytes=2048)
    current = deepcopy(run)
    step = current['steps']['one']
    if change == 'scope':
        step['inputs']['scope_revision'] = 'new-scope'
    elif change == 'arguments':
        step['inputs']['arguments_sha256'] = 'a' * 64
    elif change == 'dependency':
        step['inputs']['dependencies'] = {'upstream': 'b' * 128}
    elif change == 'method':
        current['method_sha256'] = 'new-method'
    elif change == 'approval':
        current['approval'] = 'new-approval'
    elif change == 'unknown_dependency':
        del step['inputs']['dependencies']
    elif change == 'prior_schema':
        prior['schema'] = 'capstone-claim-review/2'
    else:
        step['coverage'] = 'unknown'
    step['input_sha256'] = fingerprint(step['inputs'])
    incremental = review_claims(app.uploads, current, approved_claims=approved, max_bytes=2048, prior=prior)
    full = review_claims(app.uploads, current, approved_claims=approved, max_bytes=2048)
    assert incremental['claims'] == full['claims']
    assert not incremental['evaluation']['reused']
    if change == 'unknown_coverage':
        assert incremental['claims']['a']['reason'] == 'coverage_unverified'
    else:
        assert incremental['evaluation']['checked'] == ['a']


def test_invalid_other_row_invalidates_cached_claims(scenario):
    app, inputs, state = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    approved = lambda _: claims
    first = app.replay(*inputs)
    prior = review_claims(app.uploads, first, approved_claims=approved, max_bytes=2048)
    saved = deepcopy(prior)
    state['values']['b'] = 'invalid'
    state['grants'][0] = Grant('scope', 'v2')
    current = app.replay(*inputs, prior=first)
    result = review_claims(app.uploads, current, approved_claims=approved, max_bytes=2048, prior=prior)
    assert result['claims']['a']['status'] == 'draft'
    assert not result['evaluation']['reused']
    assert prior == saved


@pytest.mark.parametrize('change', ['digest', 'identity'])
def test_changed_step_input_digest_cannot_certify_or_reuse(scenario, change):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    run = app.replay(*inputs)
    prior = review_claims(app.uploads, run, approved_claims=lambda _: claims, max_bytes=2048)
    altered = deepcopy(run)
    if change == 'digest':
        altered['steps']['one']['inputs']['scope_revision'] = 'changed'
    else:
        altered['steps']['one']['inputs']['step_id'] = 'other'
        altered['steps']['one']['input_sha256'] = fingerprint(altered['steps']['one']['inputs'])
    report = review_claims(app.uploads, altered, approved_claims=lambda _: claims, max_bytes=2048, prior=prior)
    assert report['claims']['a']['status'] == 'draft'
    assert report['claims']['a']['reason'] == 'source_unavailable'
    assert not report['evaluation']['reused']
    assert compare_claims(report, report)['a']['reason'] == 'review_required'


def test_claim_revocation_during_read_keeps_prior_unchanged(scenario):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    run = app.replay(*inputs)
    prior = review_claims(app.uploads, run, approved_claims=lambda _: claims, max_bytes=2048)
    saved = deepcopy(prior)
    calls = 0

    def revoked(_):
        nonlocal calls
        calls += 1
        if calls >= 3:
            raise PermissionError('revoked')
        return claims

    with pytest.raises(PermissionError):
        review_claims(app.uploads, run, approved_claims=revoked, max_bytes=2048, prior=prior)
    assert prior == saved


def test_claim_report_is_not_mutated_by_later_run_changes(scenario):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    run = app.replay(*inputs)
    report = review_claims(app.uploads, run, approved_claims=lambda _: claims, max_bytes=2048)
    saved = deepcopy(report)
    run['steps']['one']['resource']['sha256'] = 'a' * 64
    assert report == saved


@pytest.mark.parametrize('changed', ['result', 'method', 'thread', 'approval'])
def test_changed_saved_claim_is_recomputed(scenario, changed):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    run = app.replay(*inputs)
    prior = review_claims(app.uploads, run, approved_claims=lambda _: claims, max_bytes=2048)
    field = {'result': 'result', 'method': 'method_sha256',
             'thread': 'thread_id', 'approval': 'approval'}[changed]
    prior['claims']['a'][field] = 'wrong'
    result = review_claims(app.uploads, run, approved_claims=lambda _: claims, max_bytes=2048, prior=prior)
    assert result['claims']['a']['result'] == '10'
    assert result['evaluation']['checked'] == ['a']
    assert not result['evaluation']['reused']


def test_claim_definitions_are_frozen_during_review(scenario):
    app, inputs, _ = scenario
    claims = [Claim('a', 'one', 'a', 'old', 'MW', 'value')]
    run = app.replay(*inputs)
    calls = 0

    def changed(_):
        nonlocal calls
        calls += 1
        if calls == 3:
            claims.append(Claim('b', 'one', 'b', 'old', 'MW', 'value'))
        return claims

    with pytest.raises(PermissionError):
        review_claims(app.uploads, run, approved_claims=changed, max_bytes=2048)


def test_denied_thread_and_incomplete_trace_never_replay(scenario):
    app, inputs, state = scenario
    app.service.events[1].payload['gateway_trace_incomplete'] = True
    with pytest.raises(ValueError, match='incomplete selection'):
        app.replay(*inputs)
    app.authorize = lambda *_: False
    with pytest.raises(PermissionError):
        app.candidate(*inputs)
    assert state['calls'] == []


def test_changed_grant_during_retrieval_keeps_independent_work(scenario):
    app, inputs, state = scenario
    original = app.execute

    def changing(doc):
        answer = original(doc)
        state['grants'][0] = Grant('new-scope')
        return answer

    app.execute = changing
    run = app.replay(*inputs)
    assert [item['status'] for item in run['steps'].values()] == ['blocked', 'blocked', 'ok']
    assert state['calls'] == [0, 2]
    assert 'resource' not in run['steps']['one']


@pytest.mark.parametrize('revoked', ['thread', 'approval', 'approval_changed'])
def test_revocation_during_retrieval_does_not_return_an_approved_run(scenario, revoked):
    app, inputs, state = scenario
    execute = app.execute

    def revoke_after_read(doc):
        result = execute(doc)
        if revoked == 'thread':
            app.authorize = lambda *_: False
        elif revoked == 'approval':
            state['approved'].clear()
        else:
            state['approved'].update({key: 'new-review' for key in state['approved']})
        return result

    app.execute = revoke_after_read
    with pytest.raises(PermissionError):
        app.replay(*inputs)
    assert state['calls'] == [0]


def test_rehearsal_stops_if_thread_access_is_revoked(scenario):
    app, inputs, state = scenario
    execute = app.execute

    def revoke_after_read(doc):
        result = execute(doc)
        app.authorize = lambda *_: False
        return result

    app.execute = revoke_after_read
    with pytest.raises(PermissionError):
        app.replay(*inputs, rehearsal=True)
    assert state['calls'] == [0]


def test_revocation_while_checking_prior_resource_prevents_reuse(scenario):
    app, inputs, state = scenario
    first = app.replay(*inputs)
    state['calls'].clear()
    published = app.uploads.published

    def revoke_after_lookup(*args, **kwargs):
        result = published(*args, **kwargs)
        state['approved'].clear()
        return result

    app.uploads.published = revoke_after_lookup
    with pytest.raises(PermissionError):
        app.replay(*inputs, prior=first)
    assert not state['calls']


@pytest.mark.parametrize('changed', ['scope', 'snapshot'])
def test_source_grant_change_during_publication_blocks_step(scenario, monkeypatch, changed):
    app, inputs, state = scenario
    publish = reviewed_retrieval._publish

    def change_after_publish(*args):
        result = publish(*args)
        state['grants'][0] = (Grant('new-scope', 'v1') if changed == 'scope'
                              else Grant('scope', 'v2'))
        return result

    monkeypatch.setattr(reviewed_retrieval, '_publish', change_after_publish)
    run = app.replay(*inputs)
    assert [step['status'] for step in run['steps'].values()] == ['blocked', 'blocked', 'ok']
    assert 'resource' not in run['steps']['one']
    assert state['calls'] == [0, 2]


@pytest.mark.parametrize('changed', ['revoked', 'scope', 'snapshot'])
@pytest.mark.parametrize('reuse', [False, True])
def test_later_step_invalidates_earlier_source_and_its_dependents(scenario, changed, reuse):
    app, inputs, state = scenario
    previous = app.replay(*inputs) if reuse else None
    if reuse:
        state['calls'].clear()
        state['grants'][2] = Grant('scope', 'v2')
    execute = app.execute

    def change_during_independent_step(doc):
        result = execute(doc)
        if doc['steps'][0]['step_id'] == 'three':
            state['grants'][0] = {'revoked': None, 'scope': Grant('other', 'v1'),
                                  'snapshot': Grant('scope', 'v2')}[changed]
        return result

    app.execute = change_during_independent_step
    run = app.replay(*inputs, prior=previous)
    assert run['status'] == 'partial'
    assert [step['status'] for step in run['steps'].values()] == ['blocked', 'blocked', 'ok']
    assert 'resource' not in run['steps']['one']
    assert 'resource' not in run['steps']['two']
    assert run['steps']['three']['resource']
    assert state['calls'] == ([2] if reuse else [0, 1, 2])
