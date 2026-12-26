"""Work commands use the existing Attempt ledger and professional runtime."""
from dataclasses import replace

import pytest

from capstone_agent.enterprise_context import TaskContext
from capstone_agent.thread_service import InMemoryThreadService
from test_thread_postgres import _snapshot, postgres_thread_service


@pytest.fixture(params=['memory', 'postgres'])
def execution_store(request):
    if request.param == 'memory':
        return InMemoryThreadService(professional_snapshot()), 'thr_work_exec'
    store, thread_id = request.getfixturevalue('postgres_thread_service')
    store.create_thread(professional_snapshot(thread_id))
    return store, thread_id


@pytest.fixture(params=['memory', 'postgres'])
def queue_store(request):
    from test_enterprise_normal_chat import native_executor
    if request.param == 'memory':
        thread_id = 'thr_native_queue'
        store = InMemoryThreadService(replace(_snapshot(thread_id), active_model_context=None,
            active_grid_page_id=None, minimum_protocol_version=2))
    else:
        store, thread_id = request.getfixturevalue('postgres_thread_service')
        store.create_thread(replace(_snapshot(thread_id), active_model_context=None,
            active_grid_page_id=None, minimum_protocol_version=2))
    executor = native_executor()
    executor.capability['instruction_schemas'] = ['capstone-native-instruction/1']
    executor.capability['execution_authority_schemas'] = ['capstone-execution-authority/1']
    executor.capability['instruction_limit'] = 128
    store.set_native_executor(executor)
    return store, thread_id


def professional_snapshot(thread_id='thr_work_exec'):
    snapshot = _snapshot(thread_id)
    return replace(snapshot, active_model_context=replace(snapshot.professional_context,
                   model_revision='revision:sha256:' + 'a' * 64,
                   enabled_profiles=(('pandapower-static-analysis', '1.0.1'),)))


def command(store, thread_id, kind, name, *, work_id='new', revision=0, payload=None):
    return {'schema': 'capstone-command/2', 'command_id': 'cmd_' + name, 'idempotency_key': 'key_' + name,
            'thread_id': thread_id, 'kind': kind, 'target': {'kind': 'work', 'id': work_id,
            'expected_revision': revision}, 'payload': {} if payload is None else payload}


def save_work(store, thread_id, name='save'):
    receipt = store.submit_command(command(store, thread_id, 'work_message', name, payload={'text': 'Inspect the model'}))
    assert receipt.status == 'accepted'
    return store.snapshot(thread_id).to_document()['works'][-1]


def test_failed_claim_construction_never_publishes_a_lease_or_start_event(queue_store, monkeypatch):
    from capstone_agent.thread_service import AttemptClaim

    store, thread_id = queue_store
    message = command(store, thread_id, 'send_message', 'stage', payload={'text': 'Hello'})
    assert store.submit_command(message).status == 'accepted'
    accepted = store.snapshot(thread_id)
    before = store.read_events(thread_id, 0)
    validate = AttemptClaim.__post_init__

    def fail_after_validation(claim):
        validate(claim)
        raise RuntimeError('claim construction failed')

    with monkeypatch.context() as scoped:
        scoped.setattr(AttemptClaim, '__post_init__', fail_after_validation)
        with pytest.raises(RuntimeError, match='claim construction failed'):
            store.claim_attempt('worker', 30)
    assert store.snapshot(thread_id) == accepted
    assert store.read_events(thread_id, 0) == before
    claim = store.claim_attempt('other', 30)
    assert claim.attempt.attempt_id == accepted.current_attempt.attempt_id
    started, = [event for event in store.read_events(thread_id, 0).events if event.event_type == 'attempt_started']
    assert claim.started_at == started.occurred_at
    assert store.claim_attempt('third', 30) is None
    store.finish_attempt(claim, phase='completed', payload={'answer': 'Ready'})


@pytest.mark.parametrize('phase', ['completed', 'cancelled', 'interrupted'])
def test_failure_during_successor_preparation_keeps_the_owner_and_journal(queue_store, monkeypatch, phase):
    from capstone_agent import instruction_queue

    store, thread_id = queue_store
    message = command(store, thread_id, 'send_message', 'finish', payload={'text': 'Hello'})
    assert store.submit_command(message).status == 'accepted'
    claim = store.claim_attempt('worker', 30)
    if phase == 'cancelled':
        work, = store.snapshot(thread_id).works
        queued = command(store, thread_id, 'queue_instruction', 'next',
                         work_id=work['work_id'], revision=work['revision'],
                         payload={'text': 'New instruction', 'mode': 'interrupt'})
        assert store.submit_command(queued).status == 'accepted'
        assert store.cancel_requested(claim)
    before = store.snapshot(thread_id)
    if phase == 'interrupted':
        store.append_runtime_event(claim, event_type='attempt_worker_diagnostic',
                                   payload={'stage': 'worker_execution'}, visibility='diagnostic')
    history = store.read_events(thread_id, 0)
    prepare = instruction_queue.prepare_replacement

    def finish():
        if phase == 'interrupted':
            return store.interrupt_expired_attempts()
        return store.finish_attempt(claim, phase=phase, payload={'answer': 'Ready'} if phase == 'completed' else {})

    def reject_successor(*args, **kwargs):
        assert (prepare(*args, **kwargs) is not None) == (phase == 'cancelled')
        raise RuntimeError('cannot prepare successor')

    with monkeypatch.context() as scoped:
        scoped.setattr(instruction_queue, 'prepare_replacement', reject_successor)
        with pytest.raises(RuntimeError, match='cannot prepare successor'):
            finish()
    # Reading a snapshot actively recovers a confirmed worker exit. Observe
    # the unmodified ledger and lease first so the retry stays explicit.
    if phase != 'interrupted':
        assert store.snapshot(thread_id) == before
    assert store.read_events(thread_id, 0) == history
    assert store.renew_attempt(claim, 30)
    if phase == 'cancelled':
        assert store.cancel_requested(claim)
    finished = finish()
    if phase == 'interrupted':
        assert finished == 1 and finish() == 0
    else:
        assert finish() == finished
    assert sum(event.event_type == 'attempt_' + phase for event in store.read_events(thread_id, 0).events) == 1
    if phase == 'cancelled':
        successor = store.claim_attempt('next_worker', 30)
        assert successor.instruction == 'New instruction'
        assert store.claim_attempt('other', 30) is None
        store.finish_attempt(successor, phase='completed', payload={'answer': 'Done'})


def test_contended_claim_handoff_fences_previous_owner_even_on_the_same_node(queue_store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from capstone_agent.thread_service import ThreadExecutionError

    store, thread_id = queue_store
    submission = command(store, thread_id, 'send_message', 'contended', payload={'text': 'Hello'})
    assert store.submit_command(submission).status == 'accepted'

    def compete(family):
        barrier = Barrier(2)
        def enter(worker):
            barrier.wait(timeout=10)
            return store.claim_attempt(worker, 30, family, owner_node_id='node-1')

        with ThreadPoolExecutor(max_workers=2) as pool:
            winner, = [value for value in pool.map(enter, ['worker1', 'worker2']) if value is not None]
        return winner

    original = compete('native')
    store.release_attempt_for_domain(original, 'pandapower')
    assert store.claim_attempt('first', 30, 'native') is None
    if isinstance(store, InMemoryThreadService):
        saved = store._attempts[original.attempt.attempt_id]
    else:
        with store._connect() as connection:
            saved = connection.execute(
                'SELECT * FROM capstone_thread_attempts WHERE attempt_id=%s',
                (original.attempt.attempt_id,),
            ).fetchone()
    assert all(saved[key] is None for key in ('lease_token', 'lease_deadline', 'owner_node_id'))
    successor = compete('pandapower')
    assert successor.attempt.attempt_id == original.attempt.attempt_id
    assert successor.lease_token != original.lease_token
    before = store.snapshot(thread_id)
    with pytest.raises(ThreadExecutionError, match='lease'):
        store.finish_attempt(original, phase='completed', payload={'answer': 'Stale'})
    with pytest.raises(ThreadExecutionError, match='lease'):
        store.release_attempt_for_domain(original, 'pypsa')
    assert store.snapshot(thread_id) == before
    store.finish_attempt(successor, phase='completed', payload={'answer': 'Current'})
    changes = [e.event_type for e in store.read_events(thread_id, 0).events
               if e.event_type in {'attempt_started', 'domain_execution_released', 'attempt_completed'}]
    assert changes == ['attempt_started', 'domain_execution_released', 'attempt_started', 'attempt_completed']


def test_mission_ownership_check_precedes_settlement_lock(execution_store, monkeypatch):
    from capstone_agent import thread_service

    store, thread_id = execution_store
    work = save_work(store, thread_id)
    receipt = store.submit_command(command(store, thread_id, 'start_work', 'lock_order',
        work_id=work['work_id'], revision=work['revision']))
    assert receipt.status == 'accepted'
    claim = store.claim_attempt('settlement_worker', 30)
    observations = []

    def check_ownership(service, workspace, submission):
        if isinstance(service, InMemoryThreadService):
            assert not service._lock._is_owned()
        else:
            with service._connect() as connection:
                row = connection.execute('SELECT thread_id FROM capstone_threads WHERE thread_id=%s FOR UPDATE NOWAIT',
                                         (thread_id,)).fetchone()
                assert row['thread_id'] == thread_id
        observations.append(workspace)
        return False

    monkeypatch.setattr(thread_service, '_mission_owns_queued_input', check_ownership)
    store.finish_attempt(claim, phase='completed', payload={'answer': 'Done'})
    assert observations == [claim.workspace_name]


def test_supplement_arriving_at_completion_has_only_one_owner(queue_store):
    """Pending input becomes a new instruction. It was not applied to the previous result."""
    from hashlib import sha256
    from capstone_agent.thread_protocol import ThreadSnapshot

    store, tid = queue_store
    store.submit_command(command(store, tid, "send_message", "first", payload={"text": "Read A"}))
    first = store.claim_attempt("first_worker", 30)
    work = store.snapshot(tid).works[0]
    attempt = first.attempt.attempt_id
    change = command(store, tid, "queue_instruction", "late", work_id=work["work_id"],
                     revision=work["revision"], payload={"text": "Read B instead"})
    assert store.submit_command(change).status == "accepted"
    effect = dict(attempt_id=attempt, task_id="pi-" + sha256((attempt + "\0conversation").encode()).hexdigest(),
                  through=9, revision=1, updates=[])
    store.finish_attempt(first, phase="completed", payload=dict(
        answer="Read A", work_application=effect, work_fulfillment=dict(outcome="complete", gap_count=0)))
    snap = store.snapshot(tid)
    saved = ThreadSnapshot.from_document(snap.to_document()).works[0]
    assert saved["task_state"]["revision_ref"] == attempt
    assert saved["task_state"]["instruction_application"]["updates"] == []
    successor = store.claim_attempt("second_worker", 30)
    assert successor.attempt.attempt_id != attempt
    assert successor.instruction == "Read B instead"
    assert successor.submission["_instruction_command_id"] == "cmd_late"
    assert "Read B instead" not in [m["content"] for m in successor.conversation_context.messages]
    assert store.submit_command(change).status == "accepted"
    store.finish_attempt(successor, phase="completed", payload={"answer": "Read B"})
    assert store.snapshot(tid).current_attempt is None
    assert store.snapshot(tid).works[0]["task_state"]["instruction_command_id"] == "cmd_late"


@pytest.mark.parametrize("lost_ack", [True, False])
def test_session_effect_is_bound_to_work_and_replayed_once(queue_store, lost_ack):
    from hashlib import sha256
    from capability_agent.runtime.work_graph import digest
    from capstone_agent.thread_protocol import ThreadSnapshot

    store, tid = queue_store
    store.submit_command(command(store, tid, "send_message", "first", payload={"text": "Calculate"}))
    claim = store.claim_attempt("worker", 30)
    work = store.snapshot(tid).works[0]
    attempt = claim.attempt.attempt_id
    assert store.submit_command(command(store, tid, "queue_instruction", "change", work_id=work["work_id"],
        revision=work["revision"], payload={"text": "Only the last minute"})).status == "accepted"
    store.reserve_instruction(claim, "cmd_change")
    if not lost_ack:
        store.acknowledge_instruction(claim, "cmd_change")
    update = dict(id="cmd_change", revision=6, through=4, content=digest(["cmd_change", "Only the last minute"]))
    effect = dict(attempt_id=attempt, task_id="pi-" + sha256((attempt + "\0conversation").encode()).hexdigest(),
                  through=8, revision=5, updates=[update])
    payload = dict(answer="Done", work_application=effect, work_fulfillment=dict(outcome="complete", gap_count=0))
    store.finish_attempt(claim, phase="completed", payload=payload)
    snap = store.snapshot(tid)
    saved = ThreadSnapshot.from_document(snap.to_document()).works[0]
    assert saved["instruction_queue"][0]["state"] == "admitted"
    assert saved["task_state"]["instruction_application"] == {
        "schema": "instruction-application/1", "through": 8, "revision": 5,
        "updates": [dict(id="cmd_change", revision=6, through=4)]}
    assert saved["task_state"]["instruction_command_id"] == "cmd_first"
    assert "unconfirmed_instruction_refs" not in saved["task_state"]
    terminal, = [e for e in store.read_events(tid, 0).events if e.event_type == "attempt_completed"]
    assert "work_application" not in terminal.payload and update["content"] not in str(terminal.payload)
    assert store.submit_command(command(store, tid, "send_message", "next", work_id=work["work_id"],
        revision=saved["revision"], payload={"text": "Explain"})).status == "accepted"
    next_claim = store.claim_attempt("new", 30)
    messages = next_claim.conversation_context.messages
    assert [m["content"] for m in messages].count("Only the last minute") == 1
    store.finish_attempt(next_claim, phase="completed", payload={"answer": "Explained"})
    assert "instruction_application" not in store.snapshot(tid).works[0]["task_state"]


def test_session_rejects_foreign_or_unverified_effect(queue_store):
    from hashlib import sha256
    from capability_agent.runtime.work_graph import digest
    from capstone_agent.thread_protocol import ThreadProtocolError
    from capstone_agent.thread_service import _prepare_terminal_transition

    store, tid = queue_store
    store.submit_command(command(store, tid, "send_message", "first", payload={"text": "Calculate"}))
    claim = store.claim_attempt("worker", 30)
    work = store.snapshot(tid).works[0]
    attempt = claim.attempt.attempt_id
    store.submit_command(command(store, tid, "queue_instruction", "change", work_id=work["work_id"],
        revision=work["revision"], payload={"text": "Only the last minute"}))
    store.reserve_instruction(claim, "cmd_change")
    store.acknowledge_instruction(claim, "cmd_change")
    update = dict(id="cmd_change", revision=2, through=3, content=digest(["cmd_change", "Only the last minute"]))
    effect = dict(attempt_id=attempt, task_id="pi-" + sha256((attempt + "\0conversation").encode()).hexdigest(),
                  through=4, revision=1, updates=[update])
    before = store.snapshot(tid)
    for patch in [dict(attempt_id="other"), dict(task_id="other"), dict(through=3), dict(updates=[]),
                  dict(updates=[dict(update, content="incorrect")]), dict(updates=[dict(update, id="other")]),
                  dict(updates=[dict(update, revision=True)]), dict(updates=[update, update])]:
        with pytest.raises(ThreadProtocolError):
            _prepare_terminal_transition(before, claim, "completed", dict(
                answer="Done", work_application={**effect, **patch}, work_fulfillment=dict(outcome="complete", gap_count=0)))
    assert store.snapshot(tid) == before


def test_durable_instruction_reservation_and_admission(queue_store):
    from capstone_agent.thread_service import ThreadExecutionError
    store, thread_id = queue_store
    work = save_work(store, thread_id)
    assert store.submit_command(command(store, thread_id, 'start_work', 'queue_start',
        work_id=work['work_id'], revision=work['revision'])).status == 'accepted'
    claim = store.claim_attempt('queue_worker', 30)
    def submit(kind, name, payload):
        current = store.snapshot(thread_id).works[0]
        return store.submit_command(command(store, thread_id, kind, name,
            work_id=work['work_id'], revision=current['revision'], payload=payload))
    assert submit('queue_instruction', 'input_one', {'text': 'First input'}).status == 'accepted'
    assert submit('queue_instruction', 'input_two', {'text': 'Second input'}).status == 'accepted'
    assert [item['id'] for item in store.peek_instructions(claim)] == ['cmd_input_one', 'cmd_input_two']
    assert store.reserve_instruction(claim, 'cmd_input_two') is None
    assert store.reserve_instruction(claim, 'cmd_input_one')['state'] == 'delivering'
    assert submit('withdraw_instruction', 'withdraw_busy', {'instruction_id': 'cmd_input_one'}).rejection == 'instruction_unavailable'
    assert store.acknowledge_instruction(claim, 'cmd_input_one')['state'] == 'admitted'
    assert store.acknowledge_instruction(claim, 'cmd_input_one')['state'] == 'admitted'
    events = store.read_events(thread_id, 0).events
    assert len([event for event in events if event.event_type == 'instruction_admitted']) == 1
    assert submit('cancel_work', 'stop_queue', {}).status == 'accepted'
    assert store.peek_instructions(claim) == ()
    assert store.reserve_instruction(claim, 'cmd_input_two') is None
    store.finish_attempt(claim, phase='cancelled', payload={})
    assert store.snapshot(thread_id).works[0]['instruction_queue'][1]['state'] == 'pending'
    with pytest.raises(ThreadExecutionError):
        store.reserve_instruction(claim, 'cmd_input_two')
    assert submit('start_work', 'explicit_resume', {}).status == 'accepted'
    resumed = store.claim_attempt('resumed_worker', 30)
    assert store.peek_instructions(resumed)[0]['id'] == 'cmd_input_two'


def test_instruction_withdraw_reserve_race_has_one_winner(queue_store):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    store, thread_id = queue_store
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'race_start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('race_worker', 30)
    work = store.snapshot(thread_id).works[0]
    store.submit_command(command(store, thread_id, 'queue_instruction', 'race_input',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Race input'}))
    work = store.snapshot(thread_id).works[0]
    gate = Barrier(2)
    def reserve():
        gate.wait()
        return store.reserve_instruction(claim, 'cmd_race_input')
    def withdraw():
        gate.wait()
        return store.submit_command(command(store, thread_id, 'withdraw_instruction', 'race_withdraw',
            work_id=work['work_id'], revision=work['revision'], payload={'instruction_id': 'cmd_race_input'}))
    with ThreadPoolExecutor(max_workers=2) as pool:
        reserved, withdrawn = pool.submit(reserve), pool.submit(withdraw)
        reserved, withdrawn = reserved.result(), withdrawn.result()
    state = store.snapshot(thread_id).works[0]['instruction_queue'][0]['state']
    assert (reserved is None and withdrawn.status == 'accepted' and state == 'withdrawn') or (
        reserved is not None and withdrawn.status == 'rejected' and state == 'delivering')
    store.finish_attempt(claim, phase='interrupted', payload={})
    final = store.snapshot(thread_id).works[0]['instruction_queue'][0]['state']
    assert final == ('delivery_unknown' if reserved is not None else 'withdrawn')
    work = store.snapshot(thread_id).works[0]
    assert store.submit_command(command(store, thread_id, 'start_work', 'uncertain_resume',
        work_id=work['work_id'], revision=work['revision'])).status == 'accepted'
    resumed = store.claim_attempt('uncertain_resume_worker', 30)
    assert store.peek_instructions(resumed) == ()
    assert store.snapshot(thread_id).works[0]['instruction_queue'][0]['attempt_id'] == claim.attempt.attempt_id


def test_queue_enforces_frozen_host_capacity_including_withdrawn(queue_store):
    store, thread_id = queue_store
    store._native_binding['capability']['instruction_limit'] = 2
    work = save_work(store, thread_id)
    assert store.submit_command(command(store, thread_id, 'start_work', 'capacity_start',
        work_id=work['work_id'], revision=work['revision'])).status == 'accepted'
    claim = store.claim_attempt('capacity_worker', 30)
    store._native_binding['capability']['instruction_limit'] = 128
    def submit(kind, name, payload):
        current = store.snapshot(thread_id).works[0]
        return store.submit_command(command(store, thread_id, kind, name,
            work_id=current['work_id'], revision=current['revision'], payload=payload))
    assert submit('queue_instruction', 'capacity_one', {'text': 'One'}).status == 'accepted'
    assert submit('withdraw_instruction', 'capacity_withdraw', {'instruction_id': 'cmd_capacity_one'}).status == 'accepted'
    assert submit('queue_instruction', 'capacity_two', {'text': 'Two'}).status == 'accepted'
    assert submit('queue_instruction', 'capacity_three', {'text': 'Three'}).rejection == 'instruction_queue_capacity_reached'
    assert len(store.snapshot(thread_id).works[0]['instruction_queue']) == 2
    assert [item['id'] for item in store.peek_instructions(claim)] == ['cmd_capacity_two']


@pytest.mark.parametrize('phase', ['completed', 'failed'])
def test_conversation_preserves_queue_overflow_for_next_attempt(queue_store, phase):
    store, thread_id = queue_store
    store._native_binding['capability']['instruction_limit'] = 1
    assert store.submit_command(command(store, thread_id, 'send_message', 'overflow_start',
        payload={'text': 'Start'})).status == 'accepted'
    claim = store.claim_attempt('overflow_worker', 30)
    for name in ('inline_input', 'deferred_input'):
        work = store.snapshot(thread_id).works[0]
        assert store.submit_command(command(store, thread_id, 'queue_instruction', name,
            work_id=work['work_id'], revision=work['revision'], payload={'text': name})).status == 'accepted'
    assert [item['id'] for item in store.peek_instructions(claim)] == ['cmd_inline_input']
    store.reserve_instruction(claim, 'cmd_inline_input')
    if phase == 'completed':
        store.acknowledge_instruction(claim, 'cmd_inline_input')
    store.finish_attempt(claim, phase=phase, payload={'answer': 'Saved' if phase == 'completed' else 'Failed'})
    next_attempt = store.claim_attempt('overflow_successor', 30)
    assert next_attempt.instruction == 'deferred_input'
    assert next_attempt.attempt.attempt_id != claim.attempt.attempt_id
    assert store.peek_instructions(next_attempt) == ()
    queue = store.snapshot(thread_id).works[0]['instruction_queue']
    assert queue[0]['state'] == ('admitted' if phase == 'completed' else 'delivery_unknown')
    assert queue[0]['attempt_id'] == claim.attempt.attempt_id


@pytest.mark.parametrize('draft', [False, True])
@pytest.mark.parametrize('outcome', ['completed', 'failed', 'unknown'])
def test_queued_attachment_keeps_admitted_resource_version(queue_store, draft, outcome):
    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.resource_manifest import checked_resource
    from capstone_agent.thread_resources import ResourceUploads

    store, thread_id = queue_store
    objects = MemoryObjectStore()
    store.set_material_store(objects)
    uploads = ResourceUploads(store, objects, chunk_bytes=4)
    assert store.submit_command(command(store, thread_id, 'send_message', 'attachment_source',
        payload={'text': 'Start'})).status == 'accepted'
    first = store.claim_attempt('attachment_source_worker', 30)
    upload = uploads.begin(thread_id, 'data.txt', 4, 'original', draft=draft)['upload_id']
    original_upload = upload
    uploads.part(thread_id, upload, 0, b'old!')
    original = uploads.complete(thread_id, upload)
    work = store.snapshot(thread_id).works[0]
    queued = command(store, thread_id, 'queue_instruction', 'attach_after', work_id=work['work_id'],
        revision=work['revision'], payload={'text': 'Read the attachment', 'attachment_refs': [original['resource_id']]})
    receipt = store.submit_command(queued)
    assert receipt.status == 'accepted'
    assert store.submit_command(queued) == receipt
    assert store.peek_instructions(first) == ()
    if draft:
        with pytest.raises(ValueError, match='queued attachments'):
            uploads.cancel(thread_id, original_upload)
    else:
        upload = uploads.begin(thread_id, 'data.txt', 4, 'replacement',
                               resource_id=original['resource_id'], expected_version=1)['upload_id']
        uploads.part(thread_id, upload, 0, b'new!')
        assert uploads.complete(thread_id, upload)['version'] == 2
    payload = {'answer': 'Saved'}
    if outcome != 'completed':
        payload = {'answer': 'Previous instruction failed', 'error_code': 'native_runtime_failed',
                   'outcome': {'execution_state': 'unknown'} if outcome == 'unknown' else {}}
    store.finish_attempt(first, phase='completed' if outcome == 'completed' else 'failed', payload=payload)
    successor = store.claim_attempt('attachment_successor', 30)
    if outcome == 'unknown':
        assert successor is None
        assert store.snapshot(thread_id).works[0]['instruction_queue'][0]['state'] == 'pending'
        return
    assert successor.submission['attachment_refs'] == [original['resource_id']]
    assert successor.submission['_resource_manifests'] == [checked_resource(original)]
    assert b''.join(uploads.read(thread_id, original['resource_id'], version=1)) == b'old!'
    with pytest.raises(ValueError, match='published resources'):
        uploads.cancel(thread_id, original_upload)


def test_instruction_delivery_survives_store_restart(queue_store):
    from capstone_agent.thread_service import PostgresThreadService
    store, thread_id = queue_store
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'restart_start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('restart_worker', 30)
    work = store.snapshot(thread_id).works[0]
    store.submit_command(command(store, thread_id, 'queue_instruction', 'restart_input',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Keep me'}))
    store.reserve_instruction(claim, 'cmd_restart_input')
    restored = PostgresThreadService(store.dsn) if hasattr(store, 'dsn') else store
    assert restored.snapshot(thread_id).works[0]['instruction_queue'][0]['state'] == 'delivering'
    assert restored.acknowledge_instruction(claim, 'cmd_restart_input')['state'] == 'admitted'


@pytest.mark.parametrize('missing', ['instruction_schemas', 'execution_authority_schemas', 'instruction_limit'])
def test_queue_requires_frozen_native_capability(queue_store, missing):
    from copy import deepcopy
    store, thread_id = queue_store
    binding = deepcopy(store._native_binding)
    store._native_binding['capability'].pop(missing)
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'unsupported_start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('old_host_worker', 30)
    assert claim is not None
    # Updating the live publication cannot expand the already accepted grants.
    store._native_binding = binding
    work = store.snapshot(thread_id).works[0]
    receipt = store.submit_command(command(store, thread_id, 'queue_instruction', 'unsupported_input',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Do not lose me'}))
    assert receipt.rejection == 'instruction_queue_unavailable'
    assert not store.snapshot(thread_id).works[0].get('instruction_queue')


def test_professional_execution_rejects_instruction_queue(execution_store):
    store, thread_id = execution_store
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'professional_start',
        work_id=work['work_id'], revision=work['revision']))
    assert store.claim_attempt('professional_worker', 30) is not None
    work = store.snapshot(thread_id).works[0]
    receipt = store.submit_command(command(store, thread_id, 'queue_instruction', 'professional_input',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Unsupported'}))
    assert receipt.rejection == 'instruction_queue_unavailable'


def test_followup_history_retains_only_consumed_instruction_directions(queue_store):
    from capstone_agent.task_record_reader import SelectedTaskRecordReader
    store, thread_id = queue_store
    store.submit_command(command(store, thread_id, 'send_message', 'history_start',
        payload={'text': 'Inspect the model'}))
    work = store.snapshot(thread_id).works[0]
    original = store.claim_attempt('history_worker', 30)
    directions = [('admitted', 'Keep the result in Chinese and use only saved files.'),
                  ('unknown', 'This uncertain direction must not be replayed.')]
    for name, text in directions:
        work = store.snapshot(thread_id).works[0]
        store.submit_command(command(store, thread_id, 'queue_instruction', 'history_' + name,
            work_id=work['work_id'], revision=work['revision'], payload={'text': text}))
        store.reserve_instruction(original, 'cmd_history_' + name)
        if name == 'admitted':
            store.acknowledge_instruction(original, 'cmd_history_' + name)
    store.finish_attempt(original, phase='interrupted', payload={})
    work = store.snapshot(thread_id).works[0]
    store.submit_command(command(store, thread_id, 'send_message', 'history_followup',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'Continue with the accepted direction.'}))
    followup = store.claim_attempt('history_followup_worker', 30)
    assert followup.instruction == 'Continue with the accepted direction.'
    admitted_messages = [item for item in followup.conversation_context.messages
        if item['message_id'] == original.attempt.attempt_id + ':instruction:cmd_history_admitted']
    assert len(admitted_messages) == 1
    assert admitted_messages[0]['role'] == 'user'
    assert admitted_messages[0]['content'] == directions[0][1]
    assert admitted_messages[0]['attempt_id'] == original.attempt.attempt_id
    assert [item['message_id'] for item in followup.conversation_context.messages] == [
        original.attempt.attempt_id + ':user', original.attempt.attempt_id + ':instruction:cmd_history_admitted']
    assert all(directions[1][1] not in item['content'] for item in followup.conversation_context.messages)
    reader = SelectedTaskRecordReader(store, thread_id, original.attempt.attempt_id)
    page = reader.read(limit=1)
    observed = list(page['events'])
    while page['has_more']:
        page = reader.read(after=page['next_after'], limit=1)
        observed.extend(page['events'])
    receipts = [event for event in observed if event['event_type'] == 'instruction_admitted']
    assert len(receipts) == 1
    assert receipts[0]['attempt_id'] == original.attempt.attempt_id
    assert receipts[0]['payload'] == {
        'work_id': work['work_id'], 'instruction_id': 'cmd_history_admitted',
        'sequence': 1, 'state': 'admitted', 'text': directions[0][1]}
    assert directions[1][1] not in str(observed)
    assert page['instruction'] == original.instruction
    assert sum(item['content'].count('Inspect the model') for item in followup.conversation_context.messages) == 1


def test_start_work_claim_and_terminal_share_one_ledger():
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    assert work['status'] == 'ready'
    assert work['start_available'] is True
    start = command(store, 'thr_work_exec', 'start_work', 'start', work_id=work['work_id'], revision=work['revision'])
    accepted = store.submit_command(start)
    assert accepted.status == 'accepted'
    assert store.submit_command(start) == accepted
    assert store.snapshot('thr_work_exec').works[0]['status'] == 'queued'
    claim = store.claim_attempt('worker', 30)
    assert claim is not None
    assert claim.task_context.binding.work_id == work['work_id']
    assert claim.task_context.model_contexts == (claim.model_context,)
    assert claim.model_context.enabled_profiles == (('pandapower-static-analysis', '1.0.1'),)
    assert claim.attempt.attempt_id == accepted.target['attempt_id']
    assert store.claim_attempt('other', 30) is None
    assert store.snapshot('thr_work_exec').works[0]['status'] == 'running'
    store.finish_attempt(claim, phase='failed', payload={'error_code': 'fixture_failure'})
    restored = store.snapshot('thr_work_exec').to_document()['works'][0]
    assert restored['status'] == 'failed'
    assert restored['latest_attempt_id'] == claim.attempt.attempt_id
    assert restored['start_available'] is True
    assert store.submit_command(start) == accepted
    events = store.read_events('thr_work_exec', 0).events
    assert [event.event_seq for event in events] == list(range(1, len(events) + 1))
    linked = [event for event in events if event.event_type in {'attempt_started', 'attempt_failed'}]
    assert all(event.payload['work_id'] == work['work_id'] for event in linked)
    assert all(event.payload['work']['latest_attempt_id'] == claim.attempt.attempt_id for event in linked)


@pytest.mark.parametrize('with_model', [False, True])
def test_start_without_model_or_profiles_never_queues(with_model):
    from capstone_agent.thread_protocol import ThreadSnapshot, RunSnapshot
    snapshot = (_snapshot('thr_work_exec') if with_model else
                ThreadSnapshot('thr_work_exec', RunSnapshot('run_free', 'open'), None, None, None, 0, 0,
                               minimum_protocol_version=2))
    store = InMemoryThreadService(snapshot)
    work = save_work(store, 'thr_work_exec')
    assert work['start_available'] is False
    start = command(store, 'thr_work_exec', 'start_work', 'start', work_id=work['work_id'], revision=work['revision'])
    assert store.submit_command(start).status == 'rejected'
    assert store.claim_attempt('worker', 30) is None


def test_postgres_work_claim_survives_restart(postgres_thread_service):
    from capstone_agent.thread_service import PostgresThreadService
    store, thread_id = postgres_thread_service
    store.create_thread(professional_snapshot(thread_id))
    work = save_work(store, thread_id)
    start = command(store, thread_id, 'start_work', 'start', work_id=work['work_id'], revision=work['revision'])
    accepted = store.submit_command(start)
    assert accepted.status == 'accepted'
    restored = PostgresThreadService(store.dsn)
    assert restored.submit_command(start) == accepted
    claim = restored.claim_attempt('worker', 30)
    assert claim is not None
    assert isinstance(claim.task_context, TaskContext)
    assert claim.task_context.binding.research_id == work['task_context']['binding']['research_id']
    restored.finish_attempt(claim, phase='failed', payload={'error_code': 'fixture_failure'})
    assert store.snapshot(thread_id).works[0]['status'] == 'failed'


def test_stopped_work_can_restart_and_old_claim_cannot_write():
    from capstone_agent.thread_service import ThreadExecutionError
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'first',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30)
    store.append_runtime_event(claim, event_type='attempt_worker_diagnostic',
        payload={'stage': 'worker_execution'}, visibility='diagnostic')
    assert store.interrupt_expired_attempts() == 1
    after = store.snapshot('thr_work_exec').to_document()['works'][0]
    assert after['status'] == 'interrupted' and after['start_available']
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'second',
        work_id=work['work_id'], revision=after['revision']))
    new_claim = store.claim_attempt('worker', 30)
    with pytest.raises(ThreadExecutionError):
        store.finish_attempt(claim, phase='completed', payload={'answer': 'late'})
    assert store.snapshot('thr_work_exec').works[0]['latest_attempt_id'] == new_claim.attempt.attempt_id


def test_same_work_rebinds_current_model_on_a_new_explicit_start():
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'first',
        work_id=work['work_id'], revision=work['revision']))
    first = store.claim_attempt('worker', 30)
    store.finish_attempt(first, phase='failed', payload={'error_code': 'fixture_failure'})
    store._snapshot = replace(store._snapshot, active_model_context=replace(
        store._snapshot.professional_context, id='ctx_next', model_revision='next-revision'))
    work = store.snapshot('thr_work_exec').to_document()['works'][0]
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'second',
        work_id=work['work_id'], revision=work['revision']))
    second = store.claim_attempt('worker', 30)
    assert first.task_context.binding == second.task_context.binding
    assert first.task_context.goal_revision == second.task_context.goal_revision
    assert first.task_context.snapshot_id != second.task_context.snapshot_id
    assert first.model_context.model_revision != second.model_context.model_revision
    assert first.task_context.model_contexts == (first.model_context,)
    assert second.task_context.model_contexts == (second.model_context,)


def test_production_kernel_builder_opens_real_work_research(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from capability_agent.application.workspace import ApplicationWorkspace
    from capstone_agent.attempt_research import AttemptResearch
    import capstone_agent.kernel_pi_session as module
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30)
    workspace = ApplicationWorkspace.create(tmp_path / 'contexts', binding_ids=('grid',))
    profile = SimpleNamespace(workspace=workspace, model_binding=SimpleNamespace(binding_id='grid'),
        profile=SimpleNamespace(reference_grants=()), prepared_application=SimpleNamespace(bindings={}))
    opened = []
    class ResearchOpened(Exception):
        pass
    def capture(*args, **kwargs):
        research = AttemptResearch(*args, **kwargs)
        opened.append(research)
        raise ResearchOpened()
    monkeypatch.setattr(module, 'AttemptResearch', capture)
    builder = object.__new__(module.PreparedKernelPiRpcSessionBuilder)
    builder._research_enabled = True
    builder._research_is_active = lambda selected: selected == claim
    with pytest.raises(ResearchOpened):
        builder(claim, None, (profile,))
    research = opened[0]
    assert research.task_context == claim.task_context
    assert research.model_context is None
    assert research.research_id == work['task_context']['binding']['research_id']
    assert research.identity_path.is_file()
    research.close(failed=True)


def test_postgres_worker_exit_restores_work_and_preserves_unconsumed_input(postgres_thread_service):
    import psycopg
    from capstone_agent.thread_service import ThreadExecutionError
    store, thread_id = postgres_thread_service
    store.create_thread(professional_snapshot(thread_id))
    work = save_work(store, thread_id)
    for index, text in enumerate(('supplement A', 'supplement B')):
        store.submit_command(command(store, thread_id, 'work_message', 'note' + str(index),
            work_id=work['work_id'], revision=work['revision'], payload={'text': text}))
        work = store.snapshot(thread_id).to_document()['works'][0]
    store.submit_command(command(store, thread_id, 'start_work', 'first',
        work_id=work['work_id'], revision=work['revision']))
    first = store.claim_attempt('worker', 30)
    assert 'supplement A' in first.instruction and 'supplement B' in first.instruction
    store.append_runtime_event(first, event_type='attempt_worker_diagnostic',
        payload={'stage': 'worker_execution'}, visibility='diagnostic')
    assert store.interrupt_expired_attempts() == 1
    after = store.snapshot(thread_id).to_document()['works'][0]
    assert after['status'] == 'interrupted' and after['start_available']
    store.submit_command(command(store, thread_id, 'start_work', 'second',
        work_id=work['work_id'], revision=after['revision']))
    second = store.claim_attempt('worker', 30)
    assert first.instruction == second.instruction
    with pytest.raises(ThreadExecutionError):
        store.finish_attempt(first, phase='completed', payload={'answer': 'late'})
    assert store.snapshot(thread_id).works[0]['latest_attempt_id'] == second.attempt.attempt_id


@pytest.mark.parametrize('phase', ['queued', 'running'])
def test_cancel_work_uses_existing_attempt_cancel_guard(phase):
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30) if phase == 'running' else None
    before = store.snapshot('thr_work_exec').to_document()['works'][0]
    cancel = command(store, 'thr_work_exec', 'cancel_work', 'cancel', work_id=work['work_id'], revision=before['revision'])
    receipt = store.submit_command(cancel)
    assert receipt.status == 'accepted'
    assert store.submit_command(cancel) == receipt
    after = store.snapshot('thr_work_exec').to_document()['works'][0]
    if phase == 'running':
        assert after['cancel_requested'] and after['status'] == phase
        assert store.cancel_requested(claim)
        store.finish_attempt(claim, phase='cancelled', payload={})
    else:
        assert after['status'] == 'cancelled' and after['cancel_requested'] is False
        assert store.claim_attempt('worker', 30) is None
    terminal = store.snapshot('thr_work_exec').to_document()['works'][0]
    assert terminal['status'] == 'cancelled' and terminal['cancel_requested'] is False


def test_runtime_factory_consumes_frozen_profile_reference():
    from types import SimpleNamespace
    from test_model_capability_context import _owner
    from capstone_agent.thread_application import PreparedApplicationPiRuntimeFactory
    snapshot = professional_snapshot()
    snapshot = replace(snapshot, active_model_context=replace(snapshot.professional_context,
                       enabled_profiles=(('static', '1.0.0'),)))
    store = InMemoryThreadService(snapshot)
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30)
    log = []
    owner, adapters = _owner(log)
    seen = []
    def session_factory(selected, prepared):
        seen.append((selected.task_context, prepared.selected_profiles))
        return SimpleNamespace(stop=lambda: None)
    runtime = PreparedApplicationPiRuntimeFactory(owner, session_factory)(claim)
    assert seen == [(claim.task_context, claim.model_context.enabled_profiles)]
    assert adapters['static'].inputs[0][1] == claim.task_context.model_contexts[0]
    runtime.stop()
    store.finish_attempt(claim, phase='failed', payload={'error_code': 'fixture_failure'})
    store._snapshot = replace(store._snapshot, active_model_context=replace(
        store._snapshot.professional_context, id='ctx_new_revision', model_revision='next-revision'))
    work = store.snapshot('thr_work_exec').to_document()['works'][0]
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'next_revision',
        work_id=work['work_id'], revision=work['revision']))
    next_claim = store.claim_attempt('worker', 30)
    next_runtime = PreparedApplicationPiRuntimeFactory(owner, session_factory)(next_claim)
    assert next_claim.model_context.selection_revision == claim.model_context.selection_revision
    assert next_claim.task_context.binding == claim.task_context.binding
    assert adapters['static'].inputs[-1][1] == next_claim.model_context
    next_runtime.stop()
    owner.close()


def test_work_worker_runs_and_commits_terminal_state():
    from capstone_agent.thread_worker import run_pending_attempt
    store = InMemoryThreadService(professional_snapshot())
    work = save_work(store, 'thr_work_exec')
    store.submit_command(command(store, 'thr_work_exec', 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    seen = []
    class Runtime:
        def start(self):
            pass
        def prompt(self, instruction, **kwargs):
            seen.append(instruction)
            return 'Ready to review supplied materials.'
        def stop(self):
            pass
    from capstone_agent.turn_router import FakeDecisionRouter
    result = run_pending_attempt(store, lambda claim: Runtime(), worker_id='worker',
                                 turn_router=FakeDecisionRouter('ordinary'))
    assert result.status == 'completed'
    assert seen == ['Inspect the model']
    completed = store.snapshot('thr_work_exec').to_document()['works'][0]
    assert completed['status'] == 'completed'
    assert completed['consumed_message_count'] == len(completed['messages'])


def test_unconsumed_supplements_survive_failure_and_completed_history_is_bounded(execution_store):
    store, thread_id = execution_store
    work = save_work(store, thread_id)
    for index, text in enumerate(('supplement A', 'supplement B')):
        store.submit_command(command(store, thread_id, 'work_message', 'note' + str(index),
            work_id=work['work_id'], revision=work['revision'], payload={'text': text}))
        work = store.snapshot(thread_id).to_document()['works'][0]
    instructions = []
    for name, phase in (('first', 'failed'), ('retry', 'completed')):
        work = store.snapshot(thread_id).to_document()['works'][0]
        store.submit_command(command(store, thread_id, 'start_work', name,
            work_id=work['work_id'], revision=work['revision']))
        claim = store.claim_attempt('worker', 30)
        instructions.append(claim.instruction)
        store.finish_attempt(claim, phase=phase, payload={'answer': 'fixture completion'} if phase == 'completed'
                             else {'error_code': 'fixture_failure'})
    assert instructions[0] == instructions[1]
    assert 'supplement A' in instructions[0] and 'supplement B' in instructions[0]
    work = store.snapshot(thread_id).to_document()['works'][0]
    assert work['consumed_message_count'] == len(work['messages'])
    store.submit_command(command(store, thread_id, 'work_message', 'new_note',
        work_id=work['work_id'], revision=work['revision'], payload={'text': 'supplement C'}))
    work = store.snapshot(thread_id).to_document()['works'][0]
    store.submit_command(command(store, thread_id, 'start_work', 'third',
        work_id=work['work_id'], revision=work['revision']))
    third = store.claim_attempt('worker', 30)
    assert 'supplement C' in third.instruction and 'supplement A' not in third.instruction
    assert third.previous_instruction.attempt_id == claim.attempt.attempt_id
    assert any('supplement A' in item['content'] for item in third.conversation_context.messages)
    from capstone_agent.task_record_reader import SelectedTaskRecordReader
    reader = SelectedTaskRecordReader(store, thread_id, third.previous_instruction.attempt_id)
    assert 'supplement A' in reader.read()['instruction']
    assert 'supplement B' in reader.read()['instruction']


def test_different_work_does_not_inherit_answers_or_result_refs(execution_store):
    store, thread_id = execution_store
    first = save_work(store, thread_id, 'first_work')
    store.submit_command(command(store, thread_id, 'start_work', 'first_start',
        work_id=first['work_id'], revision=first['revision']))
    first_claim = store.claim_attempt('worker', 30)
    result_ref, evidence_ref = 'result:sha256:' + 'b' * 64, 'evidence:sha256:' + 'c' * 64
    projection = {'schema': 'capstone-result-projection/1.0', 'result_id': 'projection_first',
        'result_ref': result_ref, 'evidence_refs': [evidence_ref], 'thread_id': thread_id,
        'run_id': first_claim.run_id, 'turn_id': first_claim.attempt.turn_id, 'attempt_id': first_claim.attempt.attempt_id,
        'model_context_id': first_claim.model_context.id, 'model_id': first_claim.model_context.model_id,
        'model_revision': first_claim.model_context.model_revision,
        'source': {'capability_id': 'analysis_fixture', 'domain_pack_id': 'pandapower-static-analysis', 'implementation_family': 'pandapower'},
        'status': 'completed', 'summary': [], 'tables': [], 'element_refs': [], 'overlay': None}
    store.finish_attempt(first_claim, phase='completed', payload={'answer': 'private answer for first Work',
        'result_refs': [result_ref], 'evidence_refs': [evidence_ref], 'result_projections': [projection]})
    second = save_work(store, thread_id, 'second_work')
    store.submit_command(command(store, thread_id, 'start_work', 'second_start',
        work_id=second['work_id'], revision=second['revision']))
    second_claim = store.claim_attempt('worker', 30)
    assert second_claim.previous_instruction is None
    assert second_claim.prior_results == ()
    assert second_claim.conversation_context.messages == ()
    assert first_claim.task_context.binding.research_id != second_claim.task_context.binding.research_id


def test_work_input_uses_existing_runtime_bound_without_new_16384_gate(execution_store):
    store, thread_id = execution_store
    long_goal = 'a' * 17000
    store.submit_command(command(store, thread_id, 'work_message', 'long_save', payload={'text': long_goal}))
    work = store.snapshot(thread_id).to_document()['works'][0]
    start = command(store, thread_id, 'start_work', 'start', work_id=work['work_id'], revision=work['revision'])
    assert store.submit_command(start).status == 'accepted'
    claim = store.claim_attempt('worker', 30)
    from capstone_agent.turn_router import routing_input_for_claim
    assert claim.instruction == long_goal
    assert len(routing_input_for_claim(claim).instruction) <= 16384


def test_work_over_existing_runtime_bound_is_rejected_idempotently(execution_store, request):
    from capstone_agent.application_capacity import current_capacity, initialize_capacity
    previous = current_capacity()
    request.addfinalizer(lambda: initialize_capacity(previous))
    initialize_capacity({'input_text_chars': 65536})
    store, thread_id = execution_store
    store.submit_command(command(store, thread_id, 'work_message', 'large_goal', payload={'text': 'g' * 33000}))
    work = store.snapshot(thread_id).to_document()['works'][0]
    store.submit_command(command(store, thread_id, 'work_message', 'large_note', work_id=work['work_id'],
        revision=work['revision'], payload={'text': 'n' * 33000}))
    work = store.snapshot(thread_id).to_document()['works'][0]
    assert work['start_available'] is False
    assert work['start_unavailable_reason'] == 'work_input_too_large'
    start = command(store, thread_id, 'start_work', 'start', work_id=work['work_id'], revision=work['revision'])
    rejected = store.submit_command(start)
    assert rejected.rejection == 'work_input_too_large'
    assert store.submit_command(start) == rejected
    assert store.claim_attempt('worker', 30) is None
    assert store.snapshot(thread_id).works[0]['messages'] == work['messages']


@pytest.mark.parametrize('claimed', [False, True])
def test_cancel_uses_same_ledger_in_both_adapters(execution_store, claimed):
    from capstone_agent.thread_worker import run_pending_attempt
    store, thread_id = execution_store
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30) if claimed else None
    work = store.snapshot(thread_id).to_document()['works'][0]
    cancel = command(store, thread_id, 'cancel_work', 'cancel', work_id=work['work_id'], revision=work['revision'])
    accepted = store.submit_command(cancel)
    assert accepted.status == 'accepted' and store.submit_command(cancel) == accepted
    if claimed:
        assert store.snapshot(thread_id).works[0]['status'] != 'cancelled'
        assert store.cancel_requested(claim)
        store.finish_attempt(claim, phase='cancelled', payload={})
    else:
        def forbidden_runtime(claim):
            raise AssertionError('cancelled queued Work must not prepare resources or Provider')
        assert store.snapshot(thread_id).works[0]['status'] == 'cancelled'
        assert run_pending_attempt(store, forbidden_runtime, worker_id='worker') is None
    terminal = store.snapshot(thread_id).to_document()['works'][0]
    assert terminal['status'] == 'cancelled' and terminal['cancel_requested'] is False
    assert store.submit_command(cancel) == accepted


def test_cancel_other_work_and_terminal_race_do_not_change_owner(execution_store):
    store, thread_id = execution_store
    other = save_work(store, thread_id, 'other')
    work = save_work(store, thread_id)
    store.submit_command(command(store, thread_id, 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    claim = store.claim_attempt('worker', 30)
    bad = store.submit_command(command(store, thread_id, 'cancel_work', 'other_cancel',
        work_id=other['work_id'], revision=other['revision']))
    assert bad.rejection == 'attempt_target_mismatch'
    assert not store.cancel_requested(claim)
    work = store.snapshot(thread_id).to_document()['works'][1]
    cancel = command(store, thread_id, 'cancel_work', 'cancel', work_id=work['work_id'], revision=work['revision'])
    accepted = store.submit_command(cancel)
    store.finish_attempt(claim, phase='completed', payload={'answer': 'Completed before cancellation was observed.'})
    terminal = store.snapshot(thread_id).to_document()['works'][1]
    assert terminal['status'] == 'completed' and terminal['cancel_requested'] is False
    assert store.submit_command(cancel) == accepted
    late = store.submit_command(command(store, thread_id, 'cancel_work', 'late_cancel',
        work_id=work['work_id'], revision=terminal['revision']))
    assert late.rejection == 'attempt_target_mismatch'


def test_context_mismatch_interrupts_work_without_poisoning_new_start(execution_store):
    store, thread_id = execution_store
    work = save_work(store, thread_id)
    first = command(store, thread_id, 'start_work', 'first', work_id=work['work_id'], revision=work['revision'])
    accepted = store.submit_command(first)
    if isinstance(store, InMemoryThreadService):
        store._snapshot = replace(store._snapshot, active_model_context=replace(
            store._snapshot.professional_context, id='ctx_next', model_revision='next-revision'))
    else:
        import psycopg
        with psycopg.connect(store.dsn) as connection:
            connection.execute('UPDATE capstone_threads SET model_context_id=%s,model_revision=%s WHERE thread_id=%s',
                               ('ctx_next', 'next-revision', thread_id))
    assert store.claim_attempt('worker', 30) is None
    interrupted = store.snapshot(thread_id).to_document()['works'][0]
    assert interrupted['status'] == 'interrupted' and interrupted['start_available']
    assert store.read_events(thread_id, 0).events[-1].payload['work']['status'] == 'interrupted'
    assert store.submit_command(first) == accepted
    store.submit_command(command(store, thread_id, 'start_work', 'second',
        work_id=work['work_id'], revision=interrupted['revision']))
    current = store.claim_attempt('worker', 30)
    assert current.model_context.model_revision == 'next-revision'
    assert current.task_context.binding.research_id == work['task_context']['binding']['research_id']


@pytest.mark.parametrize('start_kind', ['start_work', 'start_goal'])
def test_http_start_wakes_existing_worker_but_work_save_does_not(start_kind):
    from fastapi.testclient import TestClient
    from test_thread_http_api import _app, _auth
    calls = []
    store = InMemoryThreadService(professional_snapshot())
    with TestClient(_app(store, wake_worker=lambda: calls.append('wake') or True), base_url='http://localhost') as client:
        headers = {**_auth(), 'Capstone-Thread-Version': '2'}
        save = command(store, 'thr_work_exec', 'work_message', 'save', payload={'text': 'a' * 17000})
        assert client.post('/api/v1/threads/thr_work_exec/commands', json=save, headers=headers).status_code == 202
        assert calls == []
        work = store.snapshot('thr_work_exec').to_document()['works'][0]
        payload = ({'objective': work['goal'], 'max_attempts': 3,
                    'deadline_at': '2099-01-01T00:00:00Z'} if start_kind == 'start_goal' else {})
        start = command(store, 'thr_work_exec', start_kind, 'start', work_id=work['work_id'], revision=work['revision'], payload=payload)
        response = client.post('/api/v1/threads/thr_work_exec/commands', json=start, headers=headers)
        assert response.status_code == 202 and response.json()['status'] == 'accepted'
        assert calls == ['wake']


@pytest.mark.parametrize('pending_kind', ['selection', 'model'])
def test_start_activates_pending_resources_atomically_after_admission(execution_store, pending_kind):
    from types import SimpleNamespace
    from capstone_agent.thread_service import ThreadModelDescriptor
    from capstone_model_capability_spi import ModelCapabilitySelection
    store, thread_id = execution_store
    selected = ModelCapabilitySelection((('pandapower-static-analysis', '1.0.1'),))
    store.set_capability_catalog(SimpleNamespace(resolve=lambda model, selection: selection or selected))
    if pending_kind == 'selection':
        # A normal empty active selection must not defeat a pending explicit enable.
        if isinstance(store, InMemoryThreadService):
            store._snapshot = replace(store._snapshot, active_model_context=replace(
                store._snapshot.professional_context, enabled_profiles=()))
        else:
            import psycopg
            with psycopg.connect(store.dsn) as connection:
                connection.execute("UPDATE capstone_threads SET enabled_profiles='[]'::jsonb WHERE thread_id=%s", (thread_id,))
        kind = 'replace_selection'
        payload = {'enabled_profiles': [{'profile_id': 'pandapower-static-analysis', 'profile_version': '1.0.1'}]}
    else:
        store.set_model_catalog(SimpleNamespace(resolve=lambda identity: ThreadModelDescriptor(
            identity, 'revision:sha256:' + 'd' * 64, 'pandapower')))
        kind, payload = 'switch_model', {'model_id': 'case14'}
    change = {'schema': 'capstone-command/1', 'command_id': 'cmd_select', 'idempotency_key': 'key_select',
        'thread_id': thread_id, 'kind': kind, 'expected_event_seq': 0, 'payload': payload}
    assert store.submit_command(change).status == 'accepted'
    work = save_work(store, thread_id)
    assert work['start_available'] is True
    before = store.snapshot(thread_id)
    bad = command(store, thread_id, 'start_work', 'bad_start', work_id=work['work_id'], revision=0)
    assert store.submit_command(bad).rejection == 'revision_conflict'
    assert store.snapshot(thread_id) == before
    store.set_available_families(frozenset())
    no_worker = command(store, thread_id, 'start_work', 'no_worker', work_id=work['work_id'], revision=work['revision'])
    assert store.submit_command(no_worker).rejection == 'worker_unavailable'
    assert store.snapshot(thread_id) == before
    store.set_available_families(None)
    accepted = store.submit_command(command(store, thread_id, 'start_work', 'start',
        work_id=work['work_id'], revision=work['revision']))
    assert accepted.status == 'accepted'
    claimed = store.claim_attempt('worker', 30)
    assert claimed.task_context.model_contexts == (claimed.model_context,)
    assert claimed.model_context.enabled_profiles == selected.enabled_profiles
    assert store.snapshot(thread_id).pending_selection is None
    assert store.snapshot(thread_id).pending_model_switch is None
    if pending_kind == 'model':
        assert claimed.model_context.model_id == 'case14'
    events = store.read_events(thread_id, 0).events
    activation = next(event for event in events if event.event_type in {'selection_activated', 'model_context_activated'})
    assert activation.event_seq < accepted.accepted_event_seq


def test_explicit_replacement_settles_old_attempt_and_starts_once(queue_store):
    store, thread_id = queue_store
    assert store.submit_command(command(store, thread_id, 'send_message', 'replace_source',
        payload={'text': 'Original instruction'})).status == 'accepted'
    source = store.claim_attempt('source_worker', 30)
    assert source is not None
    work = store.snapshot(thread_id).works[0]
    request = command(store, thread_id, 'queue_instruction', 'explicit_replace',
        work_id=work['work_id'], revision=work['revision'],
        payload={'text': 'Replacement instruction', 'mode': 'interrupt'})
    receipt = store.submit_command(request)
    assert receipt.status == 'accepted'
    assert store.submit_command(request) == receipt
    assert store.peek_instructions(source) == ()
    assert store.cancel_requested(source)
    assert store.claim_attempt('next_worker', 30) is None

    snapshot = store.finish_attempt(source, phase='cancelled', payload={})
    assert snapshot.current_attempt is not None
    assert snapshot.current_attempt.attempt_id != source.attempt.attempt_id
    successor = store.claim_attempt('next_worker', 30)
    assert successor is not None
    assert successor.instruction == 'Replacement instruction'
    assert successor.task_context.binding == source.task_context.binding
    assert any(message['content'] == 'Original instruction' and message['status'] == 'cancelled'
               for message in successor.conversation_context.messages)
    assert successor.submission['_native_execution'] == source.submission['_native_execution']
    assert not store.cancel_requested(successor)
    events = store.read_events(thread_id, 0).events
    stopped = next(event for event in events if event.event_type == 'attempt_cancelled')
    started = next(event for event in events if event.event_type == 'command_accepted'
                   and event.attempt_id == successor.attempt.attempt_id)
    assert stopped.payload['reason'] == 'superseded_by_instruction'
    assert stopped.event_seq < started.event_seq
    assert started.payload['supersedes_attempt_id'] == source.attempt.attempt_id
    store.finish_attempt(successor, phase='completed', payload={'answer': 'Replacement answer'})
    assert store.snapshot(thread_id).current_attempt is None


def test_ordinary_turn_does_not_inherit_debug_answer_or_selected_task(queue_store):
    from capstone_agent.debug_commands import investigation_admission
    store, thread = queue_store
    token = investigation_admission.set('inv_test')
    try:
        receipt = store.submit_command(command(store, thread, 'send_message', 'debug',
                                      payload={'text': 'Investigate the failed request'}))
        assert receipt.status == 'accepted'
    finally:
        investigation_admission.reset(token)
    debug = store.claim_attempt('debug_worker', 30)
    assert debug.submission['_debug_investigation'] == 'inv_test'
    store.finish_attempt(debug, phase='completed', payload={'answer':'Private debug result'})
    work = store.snapshot(thread).works[0]
    receipt = store.submit_command(command(store, thread, 'send_message', 'ordinary',
        work_id=work['work_id'], revision=work['revision'], payload={'text':'Start normal work'}))
    assert receipt.status == 'accepted'
    ordinary = store.claim_attempt('ordinary_worker', 30)
    assert ordinary.previous_instruction is None
    assert ordinary.task_context.task_state_ref is None
    assert not ordinary.conversation_context.messages
