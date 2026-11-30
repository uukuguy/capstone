from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from capstone_agent.agent_delegation import AgentDelegations, DelegationConflict, DelegationRevoked
from capstone_agent.agent_delegation_store import MemoryDelegations, PostgresDelegations
from test_thread_postgres import postgres_thread_service


def delegation():
    token = uuid4().hex
    return dict(schema='capstone-agent-delegation/1', delegation_id='delegation_' + token,
        operation_id='delegation_' + token, goal_id='goal_test', goal_revision=1,
        task_id='draft', task_revision=1, generation=1, agent_id='capstone',
        binding=None, requested_control=None, objective='Save a draft',
        delivery_requirements=['draft.txt'], mode='single', max_attempts=1,
        deadline_at='2099-01-01T00:00:00Z', context_products=[])


def admit_delegated_goal_plan(threads, instruction, *, max_steps=2):
    from capstone_agent.session_goal_plan import drain_initial_goal_plans
    assert drain_initial_goal_plans(threads, planner=lambda _: {
        'schema': 'capstone-session-goal-plan/1', 'criteria': ['Draft verified'],
        'steps': [{'instruction': instruction + ' using the supplied source.', 'expected_result': 'Saved draft'},
                  {'instruction': 'Check the saved draft.', 'expected_result': 'Verified draft'}][:max_steps],
    }) == 1


def test_revocation_before_admission_is_persistent_and_does_not_create_thread():
    class NoThread:
        def create_thread(self, *args, **kwargs):
            pytest.fail('revoked delegation must not create a Thread')
    registry = MemoryDelegations()
    agent = AgentDelegations(NoThread(), registry)
    d = delegation()
    ack = agent.control('enterprise', d, 'cancel', 'cancel-1')
    assert ack['state'] == 'cancelled'
    restarted = AgentDelegations(NoThread(), registry)
    assert restarted.control('enterprise', d, 'cancel', 'cancel-1') == ack
    with pytest.raises(DelegationRevoked):
        restarted.delegate('enterprise', d)


def test_public_delegation_replays_after_restart_and_concurrent_calls(postgres_thread_service):
    threads, _ = postgres_thread_service
    registry = PostgresDelegations(threads.dsn)
    registry.initialize()
    agent = AgentDelegations(threads, registry)
    d = delegation()
    binding = None
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            bindings = list(pool.map(lambda _: agent.delegate('enterprise', d), range(8)))
        binding = bindings[0]
        assert all(b == binding for b in bindings)
        restarted = AgentDelegations(threads, PostgresDelegations(threads.dsn))
        assert restarted.delegate('enterprise', d) == binding
        works = threads.snapshot(binding['thread_id']).works
        assert len(works) == 1 and works[0]['work_id'] == binding['work_id']
        # No runtime configured: a public blocked Work remains observable.
        assert restarted.observe('enterprise', {**d, 'binding': binding})['state'] == 'waiting'
        with pytest.raises(DelegationConflict):
            restarted.delegate('enterprise', {**d, 'objective': 'Changed objective'})
        with pytest.raises(DelegationConflict):
            restarted.observe('enterprise', {**d, 'binding': {**binding, 'work_id': 'forged'}})
        from test_thread_work_execution import command
        work = threads.snapshot(binding['thread_id']).works[0]
        changed = threads.submit_command(command(threads, binding['thread_id'], 'revise_goal', 'external-change',
            work_id=binding['work_id'], revision=work['revision'], payload={'text': 'Changed outside Control'}))
        assert changed.status == 'accepted'
        assert restarted.observe('enterprise', {**d, 'binding': binding})['state'] == 'unknown'
        ack = restarted.control('enterprise', {**d, 'binding': binding}, 'cancel', 'cancel-1')
        assert ack['state'] == 'cancelled'
    finally:
        if binding:
            threads.delete_thread(binding['thread_id'])
        registry.delete('enterprise', d['operation_id'])


def test_cross_workspace_delegation_identity_has_separate_thread(postgres_thread_service):
    threads, _ = postgres_thread_service
    registry = PostgresDelegations(threads.dsn)
    registry.initialize()
    agent = AgentDelegations(threads, registry)
    d = delegation()
    bindings = []
    try:
        for workspace in ['enterprise', 'other']:
            bindings.append((workspace, agent.delegate(workspace, d)))
        assert bindings[0][1]['thread_id'] != bindings[1][1]['thread_id']
        with pytest.raises(DelegationConflict):
            agent.observe('other', {**d, 'binding': bindings[0][1]})
    finally:
        for workspace, binding in bindings:
            threads.delete_thread(binding['thread_id'])
            registry.delete(workspace, d['operation_id'])


@pytest.mark.parametrize('phase', ['completed', 'failed', 'needs_input'])
def test_mission_goal_starts_a_distinct_work_in_the_origin_thread(postgres_thread_service, phase):
    from dataclasses import replace
    from test_enterprise_normal_chat import native_executor
    from test_thread_postgres import _snapshot
    from test_thread_work_execution import command

    threads, origin = postgres_thread_service
    threads.create_thread(replace(_snapshot(origin), active_model_context=None,
                                  active_grid_page_id=None, minimum_protocol_version=2))
    threads.set_native_executor(native_executor())
    threads.attach_mission('enterprise', 'mission_test', {'thread_id': origin})
    receipt = threads.submit_command(command(threads, origin, 'send_message', 'organizer',
        payload={'text': 'Organize the Mission'}))
    assert receipt.status == 'accepted'
    running = threads.claim_attempt('organizer', 30)
    registry = MemoryDelegations()
    agent = AgentDelegations(threads, registry)
    request = {**delegation(), 'schema': 'capstone-agent-delegation/2', 'mode': 'goal',
               'max_attempts': 3, 'placement': 'origin', 'mission_origin': {'thread_id': origin},
               'equipment': [], 'restrictions': []}
    with pytest.raises(DelegationConflict, match='unavailable for Goal admission'):
        agent.delegate('enterprise', request)
    assert len(threads.snapshot(origin).works) == 1
    threads.finish_attempt(running, phase='completed', payload={'answer': 'Plan saved'})
    binding = agent.delegate('enterprise', request)
    original, goal = threads.snapshot(origin).works
    assert binding == {'thread_id': origin, 'work_id': goal['work_id']}
    assert original['work_id'] != binding['work_id']
    assert goal['goal_mode']['max_attempts'] == 3
    assert AgentDelegations(threads, registry).delegate('enterprise', request) == binding
    admit_delegated_goal_plan(threads, 'Save the draft')
    claim = threads.claim_attempt('goal-worker', 30)
    assert claim.task_context.binding.work_id == binding['work_id']
    assert '_mission' not in claim.submission
    assert claim.submission['_mission_equipment']['schema'] == 'capstone-mission-tool-selection/1'
    assert len(threads.snapshot(origin).works) == 2
    from capstone_agent.goal_continuation import drain_goal_continuations
    from capstone_agent.session_goal_plan import drain_goal_step_reviews

    threads.finish_attempt(claim, phase='completed', payload={'answer': 'Draft saved'})
    if phase == 'needs_input':
        question = 'Which time window should the saved draft use?'
        assert drain_goal_step_reviews(threads, reviewer=lambda *_: {
            'schema': 'capstone-work-goal-proposal/1', 'disposition': 'wait',
            'summary': 'Draft requires a confirmed window', 'next_instruction': None,
            'waiting_reason': question, 'product_refs': [],
        }) == 1
        observation = agent.observe('enterprise', {**request, 'binding': binding})
        assert observation['state'] == 'paused' and observation['delivery'] is None
        assert observation['summary'] == question
        return
    assert drain_goal_step_reviews(threads, reviewer=lambda *_: {
        'schema': 'capstone-work-goal-proposal/1', 'disposition': 'continue',
        'summary': 'Draft is available to check', 'next_instruction': 'Check the saved draft.',
        'waiting_reason': None, 'product_refs': [],
    }) == 1
    assert drain_goal_continuations(threads) == 1
    verify = threads.claim_attempt('goal-reviewer', 30)
    assert verify.task_context.binding.work_id == binding['work_id']
    assert verify.instruction == 'Check the saved draft.'
    threads.finish_attempt(verify, phase=phase, payload={'answer': 'Draft check ended'})
    assert drain_goal_step_reviews(threads, reviewer=lambda *_: {
        'schema': 'capstone-work-goal-proposal/1', 'disposition': 'complete' if phase == 'completed' else 'partial',
        'summary': 'Draft check ended', 'next_instruction': None, 'waiting_reason': None,
        'product_refs': [], 'criteria': [{'index': 0, 'verdict': 'met' if phase == 'completed' else 'unmet',
                                         'refs': [verify.attempt.attempt_id] if phase == 'completed' else []}],
    }) == 1
    observation = agent.observe('enterprise', {**request, 'binding': binding})
    assert observation['state'] == 'completed'
    assert observation['delivery']['answer_ref']
    assert observation['delivery'].get('outcome') == ('partial' if phase == 'failed' else None)
    if phase == 'failed':
        assert 'authority_source' not in observation['delivery']
        assert 'gateway_source' not in observation['delivery']


def test_mission_upload_grant_reads_frozen_version_after_replacement(postgres_thread_service):
    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.continuation_resources import resource_reader_for
    from capstone_agent.thread_resources import ResourceUploads
    from test_enterprise_normal_chat import native_executor
    from test_thread_postgres import _snapshot

    threads, origin = postgres_thread_service
    threads.create_thread(_snapshot(origin))
    threads.set_native_executor(native_executor())
    threads._material_objects = MemoryObjectStore()
    uploads = ResourceUploads(threads, threads._material_objects, chunk_bytes=4)
    uid = uploads.begin(origin, 'source.txt', 4, 'origin')['upload_id']
    uploads.part(origin, uid, 0, b'old!')
    source = uploads.complete(origin, uid)
    ref = dict(schema='capstone-mission-equipment-reference/1', kind='resource',
               id=source['resource_id'], revision='1')
    request = {**delegation(), 'schema': 'capstone-agent-delegation/2',
               'mission_origin': {'thread_id': origin}, 'equipment': [ref], 'restrictions': []}
    agent = AgentDelegations(threads, MemoryDelegations())
    with pytest.raises(KeyError):
        agent.delegate('other', request)
    binding = agent.delegate('enterprise', request)
    claim = None
    try:
        newer = uploads.begin(origin, 'source.txt', 4, 'new', resource_id=ref['id'],
                              expected_version=1)['upload_id']
        uploads.part(origin, newer, 0, b'new!')
        uploads.complete(origin, newer)
        claim = threads.claim_attempt('mission-version-test', 60)
        assert claim is not None and claim.thread_id == binding['thread_id']
        manifest, = claim.submission['_resource_manifests']
        assert manifest['resource_id'] == ref['id'] and manifest['version'] == 1
        assert b''.join(resource_reader_for(threads, claim)(manifest)) == b'old!'
        with pytest.raises(ValueError, match='not admitted'):
            list(resource_reader_for(threads, claim)({**manifest, 'version': 2}))
    finally:
        if claim is not None:
            threads.finish_attempt(claim, phase='cancelled', payload={})
        threads.delete_thread(binding['thread_id'])


def test_mission_child_freezes_exact_authority_source(postgres_thread_service):
    from dataclasses import replace
    from capstone_agent.delegation_authority import resolve_authority_inputs, resolve_gateway_inputs
    from capstone_agent.structural_context import management_for, management_note, structural_context_for
    from test_thread_postgres import _snapshot
    from test_thread_work_execution import command
    from test_unscoped_research_intent import governed_executor, publish_domain

    threads, origin = postgres_thread_service
    threads.create_thread(replace(_snapshot(origin), active_model_context=None, active_grid_page_id=None,
        minimum_protocol_version=2, session_type='enterprise-research'))
    threads.set_native_executor(governed_executor())
    publish_domain(threads, families=('pandapower',))
    threads.submit_command(command(threads, origin, 'send_message', 'produce', payload={'text': 'Calculate'}))
    producer = threads.claim_attempt('producer', 60)
    assert producer is not None and producer.thread_id == origin
    structural = structural_context_for(producer)
    threads.freeze_attempt_input(producer, {'resources': {'structural_context': structural}})
    result = 'result:sha256:' + 'a' * 64
    evidence = 'evidence:sha256:' + 'b' * 64
    receipt = {'authority_id': 'gridctl', 'capability_id': 'analysis.run',
               'result_refs': [result], 'evidence_refs': [evidence]}
    operation = {'binding': {'connection_id': 'conn_x', 'instance_id': 'instance_x', 'catalog_revision': 'revision_x'},
                 'operations': [{'kind': 'job_ref', 'ref': 'issued-job'}]}
    threads.append_runtime_event(producer, event_type='runtime_event', visibility='diagnostic',
                                 payload={'gateway_operations': operation})
    threads.finish_attempt(producer, phase='completed',
        payload={'answer': 'Saved', 'result_refs': [result], 'evidence_refs': [evidence],
                 'authority_references': [receipt]})
    terminal = next(event for event in threads.read_events(origin, 0).events
                    if event.event_type == 'attempt_completed')
    source = {'thread_id': origin, 'work_id': producer.task_context.binding.work_id,
              'attempt_id': producer.attempt.attempt_id, 'answer_ref': terminal.event_id}
    with pytest.raises(ValueError, match='unavailable'):
        resolve_authority_inputs(threads, 'enterprise', [{**source, 'answer_ref': 'evt_other'}])
    with pytest.raises(ValueError, match='unavailable'):
        resolve_authority_inputs(threads, 'enterprise', [{**source, 'work_id': 'work_other'}])
    with pytest.raises(ValueError, match='unavailable'):
        resolve_gateway_inputs(threads, 'enterprise', [{**source, 'work_id': 'work_other'}])
    threads._catalog_context = None
    from capstone_agent.mission_equipment import catalog
    pack = next(item for item in catalog(threads, 'enterprise', {'thread_id': origin})
                if item['id'] == 'pandapower-static-analysis')
    request = {**delegation(), 'schema': 'capstone-agent-delegation/2',
               'mission_origin': {'thread_id': origin}, 'equipment': [pack], 'restrictions': [],
               'context_authority_sources': [source], 'context_gateway_sources': [source]}
    agent = AgentDelegations(threads, MemoryDelegations())
    binding = agent.delegate('enterprise', request)
    try:
        child = threads.claim_attempt('consumer', 60)
        assert child is not None and child.thread_id == binding['thread_id']
        assert child.application_catalog == producer.application_catalog
        assert child.submission['_gateway_operation_inputs'] == [operation]
        assert child.submission['_mission_equipment']['domain_profiles'] == [
            pack['id'] + '@' + pack['revision']]
        context = structural_context_for(child)
        assert context['handles'] == [{'kind': 'result_ref', 'ref': result},
                                      {'kind': 'evidence_ref', 'ref': evidence}]
        assert management_for(context)['authority_inputs'] == [
            {'owner': {'work_scope': structural['work_scope']}, **receipt}]
        assert structural['work_scope'] not in management_note(context)
        assert child.task_context.binding.work_id != source['work_id']
        threads.finish_attempt(child, phase='completed', payload={'answer': 'Read'})
    finally:
        threads.delete_thread(binding['thread_id'])


def test_mission_skill_delegation_uses_typed_invocation(postgres_thread_service):
    from test_enterprise_normal_chat import native_executor
    from test_thread_postgres import _snapshot

    threads, origin = postgres_thread_service
    threads.create_thread(_snapshot(origin))
    executor = native_executor()
    profile = executor.capability['resource_profiles']['delegated_pi']
    profile['resources'] = [{'id': 'write-clear', 'kind': 'skill', 'version': '1.0.0',
        'source': 'registered-fixture', 'roles': ['delegated_pi'], 'enabled': True,
        'installed': True, 'ready': True, 'reason': None, 'required_tools': [], 'loaded_identity': 'c' * 64}]
    profile['load_receipt']['skills'] = {'write-clear': 'c' * 64}
    threads.set_native_executor(executor)
    ref = dict(schema='capstone-mission-equipment-reference/1', kind='skill', id='write-clear', revision='1.0.0')
    req = {**delegation(), 'schema': 'capstone-agent-delegation/2',
           'mission_origin': {'thread_id': origin}, 'equipment': [ref], 'restrictions': []}
    agent = AgentDelegations(threads, MemoryDelegations())
    binding = agent.delegate('enterprise', req)
    try:
        assert agent.delegate('enterprise', req) == binding
        from capstone_agent.intent_runtime import IntentRuntimeFactory
        from capstone_agent.thread_worker import run_pending_attempt

        outcome = run_pending_attempt(threads, IntentRuntimeFactory(None, None, None, general_executor=executor),
            worker_id='mission-skill-test', implementation_family='native')
        assert outcome.status == 'completed'
        native = executor.requests[0].to_document()
        assert native['input']['kind'] == 'skill_invocation'
        assert native['input']['skill_id'] == ref['id']
        assert native['input']['skill_version'] == ref['revision']
        assert native['resource_profile']['revision'] == profile['revision']
    finally:
        threads.delete_thread(binding['thread_id'])


@pytest.mark.parametrize(('budget', 'expired', 'equipment_change'),
                         [(1, False, None), (3, True, None), (3, False, None),
                          (3, False, 'executor'), (3, False, 'gateway'), (3, False, 'unchanged')])
def test_goal_pause_resume_retains_work_and_consumed_budget(
    postgres_thread_service, monkeypatch, budget, expired, equipment_change,
):
    from datetime import datetime
    from capstone_agent import agent_delegation
    from capstone_agent.mission_equipment import bind_work
    from test_enterprise_normal_chat import native_executor
    threads, _ = postgres_thread_service
    threads.set_native_executor(native_executor())
    registry = PostgresDelegations(threads.dsn)
    registry.initialize()
    agent = AgentDelegations(threads, registry)
    d = {**delegation(), 'mode': 'goal', 'max_attempts': budget}
    binding = agent.delegate('enterprise', d)
    d['binding'] = binding
    try:
        if equipment_change:
            bind_work(threads, 'enterprise', binding['thread_id'], binding['work_id'],
                      {'schema': 'capstone-mission-tool-selection/1', 'allowed_tools': None, 'denied_tools': []})
        admit_delegated_goal_plan(threads, d['objective'], max_steps=budget)
        first = threads.claim_attempt('pause-test', 60)
        assert first is not None
        assert agent.control('enterprise', d, 'pause', 'pause-1')['state'] == 'running'
        threads.finish_attempt(first, phase='cancelled', payload={})
        paused = agent.control('enterprise', d, 'pause', 'pause-1')
        assert paused['state'] == 'paused'
        if equipment_change == 'executor':
            threads._native_binding['identity']['executor_revision'] = 'next-version'
        publication_reads = []
        if equipment_change in {'gateway', 'unchanged'}:
            def read_publication(_binding, *, refresh):
                publication_reads.append(refresh)
                if refresh and equipment_change == 'gateway':
                    return {'available': False, 'reason': 'contract_publication_unavailable'}
                return {}
            threads._native_executor.thread_gateway_publication = read_publication
        if expired:
            class DeadlineClock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2099, 1, 1, tzinfo=tz)
            monkeypatch.setattr(agent_delegation, 'datetime', DeadlineClock)
        resumed = agent.control('enterprise', d, 'resume', 'resume-1')
        if equipment_change in {'executor', 'gateway'}:
            assert resumed['state'] == 'paused'
            assert resumed['resume_limited'] is True
            assert '工具注册版本已变化' in resumed['summary']
            assert threads.claim_attempt('resume-test', 60) is None
            assert agent.control('enterprise', d, 'resume', 'resume-1') == resumed
            if equipment_change == 'gateway':
                assert publication_reads == [True]
            return
        if expired or budget == 1:
            assert resumed['state'] == 'paused'
            assert ('执行期限已到' if expired else '已用完 1 次 Instruction 配额') in resumed['summary']
            assert resumed['resume_limited'] is True
            assert AgentDelegations(threads, registry).observe('enterprise', d) == {
                key: value for key, value in resumed.items() if key != 'resume_limited'}
            assert agent.control('enterprise', d, 'resume', 'resume-1') == resumed
            assert threads.claim_attempt('resume-test', 60) is None
            return
        assert resumed['state'] == 'running'
        assert agent.control('enterprise', d, 'resume', 'resume-1') == resumed
        if equipment_change == 'unchanged':
            assert publication_reads == [True]
        second = threads.claim_attempt('resume-test', 60)
        assert second is not None and second.attempt.attempt_id != first.attempt.attempt_id
        goal = threads.snapshot(binding['thread_id']).works[0]['goal_mode']
        assert goal['attempts_admitted'] == 2
        assert goal['max_attempts'] == 3
        assert second.task_context.binding.work_id == binding['work_id']
        agent.control('enterprise', d, 'cancel', 'cancel-1')
        threads.finish_attempt(second, phase='cancelled', payload={})
        assert agent.control('enterprise', d, 'cancel', 'cancel-1')['state'] == 'cancelled'
    finally:
        threads.delete_thread(binding['thread_id'])
        registry.delete('enterprise', d['operation_id'])


def test_goal_delivery_keeps_admitted_products_from_earlier_attempts(monkeypatch):
    from capstone_agent import agent_delegation

    early = {'file_name': 'draft.txt', 'artifact_id': 'file_old'}
    current = {'file_name': 'check.txt', 'artifact_id': 'file_check'}
    excluded = {'file_name': 'private.txt', 'artifact_id': 'file_unselected'}
    work = {'latest_attempt_id': 'attempt_final',
            'goal_mode': {'objective_revision': 2, 'generation': 1},
            'goal_plan': {'objective_revision': 2, 'generation': 1,
                          'review_refs': ['attempt_early', 'file_old']}}
    binding = {'thread_id': 'thr_child', 'work_id': 'work_child'}

    def read(_threads, source, attempt_id):
        assert source == binding and attempt_id == 'attempt_early'
        return 'answer_early', [early, excluded], 2, True, False, False, 'completed'

    monkeypatch.setattr(agent_delegation, 'read_saved_attempt_delivery', read)
    assert agent_delegation.goal_delivery_products(None, binding, work, [current]) == [early, current]
    work['latest_attempt_id'] = 'attempt_early'
    work['goal_plan']['review_refs'].append('private.txt')
    assert agent_delegation.goal_delivery_products(None, binding, work, [], paused_review=True) == [early]
    work['goal_mode']['generation'] = 2
    assert agent_delegation.goal_delivery_products(None, binding, work, [current]) == [current]


@pytest.mark.parametrize('state,reason,expected', [
    ('ready', None, 'running'),
    ('waiting', 'goal_review_pending', 'running'),
    ('waiting', 'missing_source', 'waiting'),
    ('paused', 'user_paused', 'paused'),
    ('paused', 'attempt_failed', 'failed'),
    ('paused', 'attempt_budget_exhausted', 'failed'),
    ('completed', None, 'completed'),
])
def test_delegation_state_distinguishes_autonomous_goal_progress(state, reason, expected):
    from capstone_agent.agent_delegation import delegation_state

    assert delegation_state({'goal_mode': {'state': state, 'reason': reason}}) == expected
