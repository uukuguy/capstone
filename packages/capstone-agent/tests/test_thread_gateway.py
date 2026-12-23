from capstone_agent.thread_gateway import prepare_admission, historical_binding
from test_thread_postgres import postgres_thread_service


def publication(connection='one', instance='instance-one', revision='new'):
    return {'available': True, 'connection_id': connection, 'identity': {'instance_id': instance},
            'catalog': {'revision': revision}}


def test_lock_and_refresh_same_instance_without_rewriting_prior_binding():
    from capstone_agent.thread_gateway import publication_binding
    original = {'capability': {'data_gateway': publication(revision='old')}}
    # An unbound session (saved=None) keeps gateway_state=None until actual gateway access.
    bound, state, error = prepare_admission(original, None, publication())
    assert error is None and state is None
    assert bound['capability']['data_gateway']['session_bound'] is False
    assert bound['capability']['data_gateway']['catalog']['revision'] == 'new'
    assert original['capability']['data_gateway']['catalog']['revision'] == 'old'
    # Explicit or locked binding refreshes publication without losing lock state.
    explicit = publication_binding(publication(), locked=False)
    refreshed, explicit_state, explicit_error = prepare_admission(bound, explicit, publication(revision='next'))
    assert explicit_error is None and explicit_state['locked'] is False
    assert refreshed['capability']['data_gateway']['session_bound'] is True
    locked_bound, locked_state, locked_error = prepare_admission(bound, {**explicit_state, 'locked': True}, publication(revision='later'))
    assert locked_error is None and locked_state['locked'] is True
    assert locked_bound['capability']['data_gateway']['catalog']['revision'] == 'later'


def test_locked_thread_rejects_replaced_instance_and_another_connection():
    saved = {'connection_id': 'one', 'instance_id': 'instance-one', 'locked': True}
    for value in (publication(instance='replacement'), publication(connection='two')):
        assert prepare_admission(None, saved, value)[2] == 'gateway_instance_changed'


def test_locked_thread_with_no_gateway_does_not_gain_default_gateway():
    saved = historical_binding({})
    assert prepare_admission(None, saved, publication())[2] == 'gateway_instance_changed'


def test_public_display_address_stays_in_ledger_not_native_execution_context():
    from capstone_agent.pi_delegation import _json_document
    from capstone_agent.thread_gateway import publication_binding
    value = publication()
    value['identity']['display_address'] = 'registered.example:18001'
    saved = publication_binding(value, locked=False)
    bound, state, error = prepare_admission({'capability': {}}, saved, value)
    assert error is None
    assert state['identity']['endpoint'] == 'registered.example:18001'
    _json_document(bound['capability'])
    assert set(bound['capability']['data_gateway']['session_binding']) == {'connection_id','instance_id','locked'}


def empty_service():
    from capstone_agent.thread_service import InMemoryThreadService, ThreadCreator
    from test_enterprise_normal_chat import native_executor
    class Store:
        def create_thread(self, snapshot):
            return snapshot
    snapshot = ThreadCreator(Store(), None).create(model_free=True)
    service = InMemoryThreadService(snapshot)
    service.set_native_executor(native_executor())
    return service, snapshot.thread_id


def message(thread_id, name='one', expected=0, work_id='new'):
    return {'schema': 'capstone-command/2', 'command_id': 'cmd_'+name, 'idempotency_key': 'key_'+name,
            'thread_id': thread_id, 'kind': 'send_message',
            'target': {'kind': 'work', 'id': work_id, 'expected_revision': expected}, 'payload': {'text': 'Inspect materials'}}


def test_selection_stays_unlocked_after_ordinary_instruction_and_locks_on_gateway_access():
    import pytest
    from capstone_agent.pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
    from capstone_agent.thread_gateway import publication_binding
    from capstone_agent.thread_protocol import ThreadProtocolError
    service, thread = empty_service()
    service.select_thread_gateway(thread, publication_binding(publication()))
    assert not service.read_thread_gateway(thread)['locked']
    receipt = service.submit_gateway_command(message(thread), publication())
    assert receipt.status == 'accepted'
    assert service.read_thread_gateway(thread)['locked'] is False
    claim = service.claim_attempt('worker-ordinary', lease_seconds=30)
    assert claim is not None
    service.append_runtime_event(claim, event_type='runtime_event', payload={'text': 'ordinary turn'})
    service.finish_attempt(claim, phase='completed', payload={'answer': 'ordinary done'})
    assert service.read_thread_gateway(thread)['locked'] is False
    service.select_thread_gateway(thread, publication_binding(publication('two', 'instance-two')))
    assert service.read_thread_gateway(thread)['connection_id'] == 'two'
    work_id = receipt.target['id']
    expected_rev = service.snapshot(thread).works[0]['revision']
    assert service.submit_gateway_command(message(thread, 'two', expected=expected_rev, work_id=work_id), publication('two', 'instance-two')).status == 'accepted'
    gateway_claim = service.claim_attempt('worker-gateway', lease_seconds=30)
    assert gateway_claim is not None
    service.append_runtime_event(
        gateway_claim,
        event_type='runtime_event',
        payload={'type': 'tool_execution_end', 'tool_name': 'station_query', 'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT},
    )
    assert service.read_thread_gateway(thread)['locked'] is True
    with pytest.raises(ThreadProtocolError):
        service.select_thread_gateway(thread, publication_binding(publication()))


def test_rejected_instruction_and_selection_race_do_not_lock_an_empty_session():
    from capstone_agent.thread_gateway import publication_binding
    service, thread = empty_service()
    service.select_thread_gateway(thread, publication_binding(publication('two', 'instance-two')))
    assert service.submit_gateway_command(message(thread), publication()).rejection == 'gateway_instance_changed'
    assert not service.read_thread_gateway(thread)['locked']
    service.select_thread_gateway(thread, publication_binding(publication()))
    assert service.submit_gateway_command(message(thread, 'bad', expected=99), publication()).status == 'rejected'
    assert not service.read_thread_gateway(thread)['locked']


def test_postgres_selection_survives_restart_and_can_switch(postgres_thread_service):
    import pytest
    from dataclasses import replace
    from capstone_agent.thread_service import PostgresThreadService
    from capstone_agent.thread_protocol import ThreadProtocolError
    from capstone_agent.thread_gateway import publication_binding
    service, thread = postgres_thread_service
    empty, generated = empty_service()
    service.create_thread(replace(empty.snapshot(generated), thread_id=thread))
    from test_enterprise_normal_chat import native_executor
    service.set_native_executor(native_executor())
    service.select_thread_gateway(thread, publication_binding(publication()))
    assert service.submit_gateway_command(message(thread), publication()).status == 'accepted'
    claim = service.claim_attempt('worker-pg', lease_seconds=30)
    assert claim is not None
    service.finish_attempt(claim, phase='completed', payload={'answer': 'ordinary done'})
    with service._connect() as connection:
        frozen_before = connection.execute('SELECT submission_snapshot FROM capstone_thread_attempts WHERE thread_id=%s', (thread,)).fetchall()
    restarted = PostgresThreadService(service.dsn)
    assert restarted.read_thread_gateway(thread)['instance_id'] == 'instance-one'
    assert restarted.read_thread_gateway(thread)['locked'] is False
    restarted.select_thread_gateway(thread, publication_binding(publication('two', 'instance-two')))
    assert restarted.read_thread_gateway(thread)['connection_id'] == 'two'
    restarted.lock_thread_gateway(thread)
    assert restarted.read_thread_gateway(thread)['locked'] is True
    with pytest.raises(ThreadProtocolError):
        restarted.select_thread_gateway(thread, publication_binding(publication()))
    with service._connect() as connection:
        assert connection.execute('SELECT submission_snapshot FROM capstone_thread_attempts WHERE thread_id=%s', (thread,)).fetchall() == frozen_before


def test_postgres_switch_and_first_instruction_are_serialized(postgres_thread_service):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from capstone_agent.thread_gateway import publication_binding
    from capstone_agent.thread_protocol import ThreadProtocolError
    service, thread = postgres_thread_service
    empty, generated = empty_service()
    service.create_thread(replace(empty.snapshot(generated), thread_id=thread))
    from test_enterprise_normal_chat import native_executor
    service.set_native_executor(native_executor())
    service.select_thread_gateway(thread, publication_binding(publication()))
    barrier = threading.Barrier(2)
    def submit():
        barrier.wait()
        return service.submit_gateway_command(message(thread), publication())
    def select():
        barrier.wait()
        try:
            service.select_thread_gateway(thread, publication_binding(publication('two', 'instance-two')))
            return True
        except ThreadProtocolError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        sent, switched = pool.submit(submit), pool.submit(select)
        receipt, changed = sent.result(), switched.result()
    saved = service.read_thread_gateway(thread)
    assert changed != (receipt.status == 'accepted')
    assert saved['instance_id'] == ('instance-two' if changed else 'instance-one')
    assert saved['locked'] is False


def test_changing_gateway_preserves_already_accepted_task_snapshot():
    from copy import deepcopy
    from capstone_agent.thread_gateway import publication_binding
    service, thread = empty_service()
    service.select_thread_gateway(thread, publication_binding(publication()))
    assert service.submit_gateway_command(message(thread), publication()).status == 'accepted'
    before = deepcopy(service._attempts)
    claim = service.claim_attempt('worker-snap', lease_seconds=30)
    assert claim is not None
    service.finish_attempt(claim, phase='completed', payload={'answer': 'done'})
    service.select_thread_gateway(thread, publication_binding(publication('two', 'instance-two')))
    assert service.read_thread_gateway(thread)['connection_id'] == 'two'
    assert service.read_thread_gateway(thread)['locked'] is False
    with service._lock:
        assert service._attempts[claim.attempt.attempt_id]['submission'] == before[claim.attempt.attempt_id]['submission']


def test_offline_admission_has_no_stale_grant_and_can_recover_the_same_binding():
    from capstone_agent.thread_gateway import execution_publication, publication_binding

    class Gateway:
        def thread_gateway_publication(self, binding, *, cached_only):
            assert cached_only
            return {**publication(), 'available': False, 'reason': 'gateway_timeout'}

    selected = publication_binding(publication(), locked=True)
    stale = {'capability': {'data_gateway': publication(revision='expired')}}
    offline = execution_publication(Gateway(), selected)
    denied, saved, rejection = prepare_admission(stale, selected, offline)
    assert rejection is None and saved == selected
    assert denied['capability']['data_gateway']['available'] is False
    assert 'catalog' not in denied['capability']['data_gateway']
    assert prepare_admission(denied, saved, publication(instance='other'))[2] == 'gateway_instance_changed'
    admitted, restored, rejection = prepare_admission(denied, saved, publication(revision='current'))
    assert rejection is None and restored == selected
    assert admitted['capability']['data_gateway']['catalog'] == {'revision':'current'}
    assert 'catalog' not in denied['capability']['data_gateway']
