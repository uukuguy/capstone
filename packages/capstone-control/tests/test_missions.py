from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from capstone_control.contracts import ContractError
from capstone_control.service import ControlService, Conflict, InvalidTransition
from capstone_control.store import MemoryStore


def service(**kwargs):
    return ControlService(MemoryStore(), now=lambda: datetime(2026, 11, 18, tzinfo=timezone.utc), **kwargs)


def create(control, **fields):
    return control.create_mission('team', dict(schema='capstone-control-mission-create/1',
        operation_id='create', objective='Investigate the reported issue', origin={'thread_id': 'thread_1'}, **fields))


def command(control, mission, kind, payload, operation='update'):
    return control.command_mission('team', dict(schema='capstone-control-mission-command/1', operation_id=operation,
        mission_id=mission['mission_id'], expected_revision=mission['revision'], kind=kind, payload=payload))['mission']


def task(identity='task_1', **fields):
    return dict(task_id=identity, objective='Inspect the saved inputs', delivery_requirements=['Saved findings'],
                depends_on=[], agent_id='capstone', mode='single', max_attempts=1, **fields)


@pytest.mark.parametrize('existing_summary', [None, 'goal_review_input_required', 'Which window should I use?'])
def test_child_goal_pause_hands_back_mission_until_explicit_resume(existing_summary):
    control = service()
    mission = create(control, acceptance_criteria=['Window is confirmed'])
    child = {**task(), 'mode': 'goal', 'max_attempts': 3}
    mission = command(control, mission, 'prepare_task', {'task': child})
    mission = command(control, mission, 'ready', {}, 'ready')
    mission = command(control, mission, 'delegate_next', {}, 'dispatch')
    mission_id = mission['mission_id']
    delegation_id = mission['tasks'][0]['delegation']['delegation_id']
    binding = {'thread_id': 'child_thread', 'work_id': 'child_work'}
    control.bind('team', mission_id, delegation_id, binding)
    observation = dict(sequence=2, state='paused', summary='Which window should I use?', delivery=None)
    if existing_summary is not None:
        def before_upgrade(goal):
            goal.update(state='waiting', reason='agent_paused')
            goal['tasks'][0].update(state='waiting', observation={**observation, 'summary': existing_summary})
            return goal, None
        control.store.transact('team', mission_id, before_upgrade)
    control.observe('team', mission_id, delegation_id, observation)
    mission = control.read_mission('team', mission_id)
    assert mission['state'] == mission['tasks'][0]['state'] == 'paused'
    assert mission['tasks'][0]['observation'] == observation
    assert not control.pending('team', goal_id=mission_id)
    mission = command(control, mission, 'resume', {}, 'resume')
    resumed = mission['tasks'][0]['delegation']
    assert resumed['delegation_id'] == delegation_id and resumed['binding'] == binding
    assert resumed['requested_control'] == 'resume'
    product = {**binding, 'artifact_id': 'file_notes', 'source_status': 'completed'}
    limited = dict(sequence=3, state='paused', summary='Instruction budget exhausted', delivery=None,
                   review_products=[product])
    with pytest.raises(ContractError):
        control.observe('team', mission_id, delegation_id,
                        {**limited, 'review_products': [{**product, 'work_id': 'other_work'}]})
    control.observe('team', mission_id, delegation_id, limited, resume_limited=True)
    mission = control.read_mission('team', mission_id)
    assert mission['state'] == 'waiting_review'
    assert mission['tasks'][0]['state'] == 'paused'
    revised = command(control, mission, 'prepare_task', {'task': {**child, 'max_attempts': 4}}, 'replan')
    assert revised['tasks'][0]['delegation_history'][-1]['binding'] == binding
    assert revised['acceptance_criteria'] == mission['acceptance_criteria']
    from capstone_control.mission_reviews import boundary
    assert boundary(control.store.read('team', mission_id))['review_products'] == [product]


def test_intent_only_mission_uses_same_identity_and_needs_explicit_readiness():
    control = service()
    mission = create(control)
    assert mission['state'] == 'planning' and mission['tasks'] == []
    assert mission['mission_id'] == mission['goal_id']
    assert control.read('team', mission['mission_id'])['schema'] == 'capstone-control-goal/1'
    assert control.read_mission('team', mission['mission_id']) == mission
    assert create(control) == mission
    partial = command(control, mission, 'update_plan', {'acceptance_criteria': [], 'tasks': []}, 'partial')
    assert partial['state'] == 'planning' and not partial['plan_complete']
    mission = partial
    with pytest.raises(KeyError):
        control.read_mission('other', mission['mission_id'])
    with pytest.raises(InvalidTransition):
        command(control, mission, 'ready', {})
    mission = command(control, mission, 'update_plan', {'acceptance_criteria': ['Finding saved'], 'tasks': [task()]})
    assert mission['state'] == 'planning'
    mission = command(control, mission, 'ready', {}, 'ready')
    assert mission['state'] == 'ready'


def test_organizer_cannot_suspend_released_work_before_worker_dispatch():
    control = service()
    mission = create(control, acceptance_criteria=['Saved findings'])
    mission = command(control, mission, 'prepare_task', {'task': task()})
    mission = command(control, mission, 'ready', {}, 'ready')
    with pytest.raises(InvalidTransition, match='dispatch'):
        command(control, mission, 'wait', {'until': 'user', 'reason': 'Child will ask for input'}, 'premature')
    mission = command(control, mission, 'wait', {'until': 'task_boundary', 'reason': 'Wait for child'}, 'wait')
    mission = command(control, mission, 'delegate_next', {}, 'dispatch')
    assert mission['tasks'][0]['generation'] == 1


def test_mission_origin_placement_is_forwarded_only_for_goal_tasks(monkeypatch):
    control = service()
    mission = create(control, acceptance_criteria=['Saved'])
    with pytest.raises(ContractError, match='requires Goal mode'):
        command(control, mission, 'update_plan', {'tasks': [task(placement='origin')]})
    goal_task = {**task(), 'mode': 'goal', 'max_attempts': 3, 'placement': 'origin'}
    mission = command(control, mission, 'update_plan', {'tasks': [goal_task]}, 'plan')
    mission = command(control, mission, 'ready', {}, 'ready')
    goal = command(control, mission, 'delegate_next', {}, 'dispatch')
    delegation = goal['tasks'][0]['delegation']
    read = Mock(wraps=control.store.read)
    monkeypatch.setattr(control.store, 'read', read)
    request = control.delegation_request('team', mission['mission_id'], delegation['delegation_id'])
    read.assert_called_once_with('team', mission['mission_id'])
    assert request['mission_origin'] == mission['origin']
    assert request['placement'] == 'origin'
    assert request['mode'] == 'goal'


def test_incremental_plan_keeps_saved_criteria_and_dependencies_omitted_from_update():
    control = service()
    mission = create(control, acceptance_criteria=['Saved'])
    first = task()
    first.pop('depends_on')
    second = {**task('task_2'), 'depends_on': ['task_1']}
    mission = command(control, mission, 'update_plan', {'tasks': [first, second]})
    assert mission['acceptance_criteria'] == ['Saved']
    assert [task['depends_on'] for task in mission['tasks']] == [[], ['task_1']]
    second.pop('depends_on')
    mission = command(control, mission, 'prepare_task', {'task': second}, 'amend_second')
    assert mission['tasks'][1]['depends_on'] == ['task_1']
    with pytest.raises(ContractError):
        command(control, mission, 'prepare_task',
                {'task': {**second, 'depends_on': ['missing']}}, 'unknown_dependency')


def test_prepare_task_does_not_revoke_unrelated_execution_and_revisions_are_fenced():
    control = service()
    mission = create(control, acceptance_criteria=['Saved'])
    mission = command(control, mission, 'prepare_task', {'task': task()})
    mission = command(control, mission, 'ready', {}, 'ready')
    receipt = control.command('team', dict(schema='capstone-control-command/1',operation_id='dispatch',
        goal_id=mission['mission_id'], expected_revision=mission['revision'],kind='delegate_next',payload={}))
    running = control.read_mission('team', mission['mission_id'])
    mission = command(control, running, 'prepare_task', {'task': task('task_2')}, 'second')
    assert mission['tasks'][0] == running['tasks'][0]
    assert mission['state'] == 'running'
    with pytest.raises(InvalidTransition):
        command(control, mission, 'prepare_task', {'task': task()}, 'active_edit')
    with pytest.raises(Conflict):
        command(control, running, 'prepare_task', {'task': task('task_3')}, 'stale')


def test_equipment_is_a_registered_reference_not_a_permission_claim():
    ref = dict(schema='capstone-mission-equipment-reference/1', kind='capability', id='read_inputs', revision='v1')
    control = service()
    mission = create(control)
    mission = command(control, mission, 'prepare_task', {'task': task(equipment=[ref])})
    assert mission['state'] == 'planning'
    mission = command(control, mission, 'update_plan', {'acceptance_criteria': ['Saved'], 'tasks': []}, 'criteria')
    blocked = command(control, mission, 'ready', {}, 'unavailable')
    assert blocked['tasks'][0]['failure_reason'] == 'equipment_admission_unavailable'
    assert blocked['tasks'][0]['delegation'] is None
    control = service(admit_mission_reference=lambda workspace, origin, reference: reference == ref)
    mission = create(control)
    mission = command(control, mission, 'prepare_task', {'task': task(equipment=[ref])})
    assert mission['tasks'][0]['equipment'] == [ref]
    with pytest.raises(ContractError):
        command(control, mission, 'prepare_task', {'task': task('other', equipment=[{**ref, 'permissions': ['shell']}])}, 'bad')
    with pytest.raises(ContractError):
        command(control, mission, 'prepare_task', {'task': task('other', equipment=[ref], restrictions=[ref])}, 'denied')


def test_planning_equipment_failure_preserves_independent_task():
    ref = dict(schema='capstone-mission-equipment-reference/1', kind='skill', id='excluded', revision='v1')
    control = service(admit_mission_reference=lambda *_: True, admit_mission_task=lambda *_: True)
    mission = create(control, acceptance_criteria=['Saved'])
    document = dict(schema='capstone-control-mission-command/1', operation_id='plan',
                    mission_id=mission['mission_id'], expected_revision=mission['revision'],
                    kind='update_plan', payload={'tasks': [task(equipment=[ref]), task('independent')]})
    mission = control.command_mission('team', document, validate_task_equipment=True,
                                      excluded_skills=['excluded'])['mission']
    assert mission['tasks'][0]['failure_reason'] == 'equipment_excluded_during_planning'
    mission = command(control, mission, 'ready', {}, 'ready')
    mission = command(control, mission, 'delegate_next', {}, 'dispatch')
    assert mission['tasks'][0]['delegation'] is None
    assert mission['tasks'][1]['delegation'] is not None


def test_existing_goal_projection_remains_unchanged_and_is_not_copied():
    control = service()
    original = control.create('team', dict(schema='capstone-control-goal-create/1',operation_id='legacy',
        objective='Legacy',acceptance_criteria=['Saved'], max_delegations=2,
        deadline_at='2026-11-20T00:00:00Z',tasks=[task()]))
    projected = control.read_mission('team', original['goal_id'])
    assert projected['mission_id'] == original['goal_id']
    assert control.read('team', original['goal_id']) == original
    assert len(control.store.list('team')) == 1


def test_pausing_a_plan_cannot_bypass_explicit_readiness():
    control = service()
    mission = create(control, acceptance_criteria=['Saved'])
    mission = command(control, mission, 'prepare_task', {'task': task()})
    mission = command(control, mission, 'pause', {}, 'pause')
    with pytest.raises(InvalidTransition):
        command(control, mission, 'ready', {}, 'premature_ready')
    for kind in ('prepare_task', 'ready', 'resume', 'delegate_next'):
        with pytest.raises(InvalidTransition, match='explicitly resumes'):
            control.command_mission('team', dict(schema='capstone-control-mission-command/1',
                operation_id='auto_' + kind, mission_id=mission['mission_id'], expected_revision=mission['revision'],
                kind=kind, payload={}), model_turn='instruction')
    with pytest.raises(InvalidTransition):
        control.command('team', dict(schema='capstone-control-command/1', operation_id='legacy_resume',
            goal_id=mission['mission_id'], expected_revision=mission['revision'], kind='resume', payload={}))
    resumed = command(control, mission, 'resume', {}, 'resume')
    assert resumed['state'] == 'waiting_review'
    assert resumed['tasks'][0]['state'] == 'pending'
    assert command(control, resumed, 'ready', {}, 'explicit_ready')['state'] == 'ready'


def test_reference_availability_is_rechecked_at_dispatch_and_restrictions_cannot_relax():
    ref = dict(schema='capstone-mission-equipment-reference/1', kind='capability', id='read_inputs', revision='v1')
    admitted = [True]
    control = service(admit_mission_reference=lambda *_: admitted[0])
    mission = create(control, acceptance_criteria=['Saved'])
    mission = command(control, mission, 'prepare_task', {'task': task(restrictions=[ref])})
    with pytest.raises(InvalidTransition):
        command(control, mission, 'prepare_task', {'task': task()}, 'relax')
    mission = command(control, mission, 'ready', {}, 'ready')
    admitted[0] = False
    blocked = command(control, mission, 'delegate_next', {}, 'dispatch')
    assert blocked['tasks'][0]['failure_reason'] == 'equipment_admission_unavailable'
    assert blocked['tasks'][0]['delegation'] is None


def test_mission_plan_dependencies_and_command_identities_are_exact():
    control = service()
    mission = create(control)
    receipt = command(control, mission, 'prepare_task', {'task': task()})
    assert command(control, mission, 'prepare_task', {'task': task()}) == receipt
    with pytest.raises(Conflict):
        command(control, mission, 'prepare_task', {'task': task('different')})
    invalid = task('task_2')
    invalid['depends_on'] = ['missing']
    with pytest.raises(ContractError):
        command(control, receipt, 'prepare_task', {'task': invalid}, 'missing_dependency')
    assert control.read_mission('team', mission['mission_id']) == receipt
    assert control.store.list('team', active_only=True)[0]['state'] == 'planning'


def test_registered_references_do_not_claim_an_unimplemented_execution_grant():
    control = service(admit_mission_reference=lambda *_: True)
    mission = create(control, acceptance_criteria=['Saved'])
    ref = dict(schema='capstone-mission-equipment-reference/1',kind='skill',id='analyze',revision='v1')
    mission = command(control, mission, 'prepare_task', {'task': task(equipment=[ref])})
    mission = command(control, mission, 'ready', {}, 'ready')
    with pytest.raises(InvalidTransition, match='execution adapter'):
        command(control, mission, 'delegate_next', {}, 'dispatch')
    assert control.pending('team') == []


def test_mission_postgres_recovery_preserves_origin_plan_and_receipts():
    import os
    from uuid import uuid4
    from concurrent.futures import ThreadPoolExecutor
    from capstone_control.store import PostgresStore
    dsn = os.environ.get('CAPSTONE_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('disposable PostgreSQL database required')
    store = PostgresStore(dsn)
    store.initialize()
    workspace = 'mission_test_' + uuid4().hex
    try:
        control = ControlService(store)
        request = dict(schema='capstone-control-mission-create/1',operation_id='create',objective='Investigate',
            origin={'thread_id': 'thread_1','work_id':'work_1'},acceptance_criteria=['Saved'])
        mission = control.create_mission(workspace, request)
        change = dict(schema='capstone-control-mission-command/1',operation_id='prepare',mission_id=mission['mission_id'],
            expected_revision=mission['revision'],kind='prepare_task',payload={'task':task()})
        def apply(_):
            return ControlService(PostgresStore(dsn)).command_mission(workspace, change)
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(apply, range(4)))
        assert all(receipt == receipts[0] for receipt in receipts)
        restarted = ControlService(PostgresStore(dsn))
        assert restarted.create_mission(workspace, request) == mission
        restored = restarted.read_mission(workspace, mission['mission_id'])
        assert restored['origin'] == request['origin']
        assert restored['plan_revision'] == 2 and restored['state'] == 'planning'
        assert len(restored['tasks']) == 1
        assert len(restarted.store.list(workspace)) == 1
    finally:
        with store.connect() as connection:
            connection.execute('DELETE FROM capstone_control_goals WHERE workspace=%s', (workspace,))


@pytest.mark.parametrize('operator_pause', [True, False])
def test_task_replanning_requires_confirmed_pause_and_preserves_prior_delegation(operator_pause):
    control = service()
    mission = create(control, acceptance_criteria=['Saved'])
    child = task() if operator_pause else {**task(), 'mode': 'goal', 'max_attempts': 3}
    mission = command(control, mission, 'prepare_task', {'task': child})
    mission = command(control, mission, 'ready', {}, 'ready')
    mission = command(control, mission, 'delegate_next', {}, 'dispatch')
    delegation = mission['tasks'][0]['delegation']
    control.bind('team',mission['mission_id'],delegation['delegation_id'],{'thread_id':'task_thread','work_id':'task_work'})
    mission = control.read_mission('team',mission['mission_id'])
    if operator_pause:
        mission = command(control,mission,'pause',{},'pause')
        assert mission['state'] == 'pausing'
    with pytest.raises(InvalidTransition):
        command(control,mission,'prepare_task',{'task':task()},'too_early')
    control.observe('team',mission['mission_id'],delegation['delegation_id'],
        dict(sequence=1,state='paused',summary='',delivery=None))
    mission = control.read_mission('team',mission['mission_id'])
    assert mission['state'] == 'paused'
    revised = task()
    revised['objective'] = 'Inspect only the saved inputs'
    mission = command(control,mission,'prepare_task',{'task':revised},'replan')
    assert mission['tasks'][0]['state'] == 'pending'
    assert mission['tasks'][0]['delegation'] is None
    assert mission['tasks'][0]['delegation_history'][0]['delegation_id'] == delegation['delegation_id']


def test_trusted_origin_binding_records_exact_attempt_without_child_dispatch():
    from capstone_control.service import InvalidTransition

    control = service()
    mission = create(control, acceptance_criteria=['Check the answer'])
    mission = command(control, mission, 'prepare_task', {'task': task()}, 'prepare_direct')
    payload = {'thread_id': mission['origin']['thread_id'], 'work_id': 'origin_work',
               'attempt_id': 'origin_attempt', 'task_id': 'task_1'}
    document = {'schema': 'capstone-control-mission-command/1', 'operation_id': 'bind_direct',
                'mission_id': mission['mission_id'], 'expected_revision': mission['revision'],
                'kind': 'bind_origin_execution', 'payload': payload}
    with pytest.raises(InvalidTransition):
        control.command_mission('team', document, actor='agent:origin_attempt')
    receipt = control.command_mission('team', document, actor='application:mission-origin')
    direct = receipt['mission']
    assert direct['state'] == 'running'
    assert direct['delegations_admitted'] == 0
    assert direct['tasks'][0]['origin_attempt_id'] == 'origin_attempt'
    assert direct['tasks'][0]['delegation']['binding'] == {
        'thread_id': payload['thread_id'], 'work_id': payload['work_id']}
    assert control.command_mission('team', document, actor='application:mission-origin') == receipt
    binding = direct['tasks'][0]['delegation']['binding']
    assert control.pending('team', goal_id=direct['mission_id']) == []
    delivered = control.deliver('team', direct['mission_id'], direct['tasks'][0]['delegation']['delegation_id'],
        binding, {'answer_ref': 'saved_origin_answer', 'products': [], 'status': 'completed'})
    assert delivered['tasks'][0]['delivery']['answer_ref'] == 'saved_origin_answer'


def test_unavailable_independent_task_does_not_prevent_valid_task_dispatch():
    availability = {'bad': False, 'good': True}
    control = service(admit_mission_task=lambda _workspace, _origin, task: availability[task['task_id']])
    mission = create(control, acceptance_criteria=['Saved'])
    mission = command(control, mission, 'update_plan', {'tasks': [task('bad'), task('good')]}, 'plan')
    mission = command(control, mission, 'ready', {}, 'ready_isolated')
    assert mission['tasks'][0]['failure_reason'] == 'task_admission_unavailable'
    mission = command(control, mission, 'delegate_next', {}, 'dispatch_isolated')
    assert mission['tasks'][0]['state'] == 'pending'
    assert mission['tasks'][1]['state'] == 'dispatching'
    assert mission['tasks'][0]['delegation'] is None


def test_all_unavailable_tasks_keep_diagnostics_and_recover_on_recheck():
    available = {'value': False}
    control = service(admit_mission_task=lambda *_: available['value'])
    mission = create(control, acceptance_criteria=['Saved'])
    mission = command(control, mission, 'update_plan', {'tasks': [task()]}, 'all_plan')
    mission = command(control, mission, 'ready', {}, 'all_ready')
    assert mission['reason'] == 'task_admission_unavailable'
    assert mission['tasks'][0]['failure_reason'] == 'task_admission_unavailable'
    mission = command(control, mission, 'delegate_next', {}, 'all_retry')
    assert mission['tasks'][0]['state'] == 'pending'
    assert mission['tasks'][0]['delegation'] is None
    available['value'] = True
    mission = command(control, mission, 'delegate_next', {}, 'recovered')
    assert mission['tasks'][0]['state'] == 'dispatching'
    assert 'failure_reason' not in mission['tasks'][0]


def test_store_list_missions_only_excludes_plain_goals():
    from test_contracts import request as goal_request
    control = service()
    goal = control.create('team', goal_request())
    mission = create(control)
    listed = control.store.list('team', missions_only=True)
    assert [item['goal_id'] for item in listed] == [mission['mission_id']]
    assert all(item['goal_id'] != goal['goal_id'] for item in listed)
