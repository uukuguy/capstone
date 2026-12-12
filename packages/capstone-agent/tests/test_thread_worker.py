from __future__ import annotations

from threading import Event, Thread
from types import SimpleNamespace

import pytest

from capstone_agent.harness import HarnessAttemptResult, HarnessAttemptRunner
from capstone_agent.native_task_context import MissionEquipmentChanged
from capstone_agent.thread_service import InMemoryThreadService, ThreadModelDescriptor
from capstone_agent.thread_protocol import ThreadSnapshot
from capstone_agent.thread_worker import run_pending_attempt, serve_thread_attempts
from capstone_agent.turn_router import DefaultTurnRouter, FakeDecisionRouter


def test_native_contact_write_failure_does_not_starve_other_attempts(caplog):
    from hashlib import sha256
    from capstone_agent.native_owner_recovery import observe_lost_contact

    def candidate(attempt):
        return {'attempt_id': attempt, 'binding': {
            'task_id': 'pi-' + sha256((attempt + '\0conversation').encode()).hexdigest(),
            'parent_attempt_id': attempt, 'executor_identity': {'engine': 'pi'},
        }}

    failed, independent = candidate('attempt_failed'), candidate('attempt_independent')
    observed = []

    def record(item, status):
        observed.append((item['attempt_id'], status))
        if item is failed:
            raise OSError('private storage details')
        return True

    service = SimpleNamespace(
        native_recovery_candidates=lambda: [failed, independent],
        record_native_recovery_observation=record,
    )
    executor = SimpleNamespace(observe_terminal_task=lambda *_: SimpleNamespace(status='completed'))
    assert observe_lost_contact(service, executor) == 1
    assert observed == [('attempt_failed', 'completed'), ('attempt_independent', 'completed')]
    assert 'attempt_failed' in caplog.text and 'OSError' in caplog.text
    assert 'private storage details' not in caplog.text


def test_native_worker_recovers_saved_delivery_before_settling_mission_review(monkeypatch):
    from capstone_agent import mission_continuation, native_owner_recovery, thread_worker

    stop = Event()
    calls = []
    times = iter([0, 11])
    monkeypatch.setattr(thread_worker, 'time', SimpleNamespace(monotonic=lambda: next(times)))
    monkeypatch.setattr(native_owner_recovery, 'observe_lost_contact', lambda *_: None)
    monkeypatch.setattr(native_owner_recovery, 'recover_exited_native_deliveries',
                        lambda *_: calls.append('recover'))

    def settle(_):
        calls.append('settle')
        return 0

    monkeypatch.setattr(mission_continuation, 'drain_mission_reviews', settle)
    monkeypatch.setattr(thread_worker, 'run_pending_attempt', lambda *_, **__: stop.set())
    service = SimpleNamespace(
        interrupt_expired_attempts=lambda: calls.append('interrupt'),
        control_host=SimpleNamespace(tick=lambda: None),
        native_recovery_candidates=lambda: [],
    )
    serve_thread_attempts(service, lambda _: None, stop_event=stop,
                          implementation_family='native', poll_seconds=0.001)
    assert calls == ['interrupt', 'recover', 'settle']


def test_native_worker_runs_independent_maintenance_after_error_and_progress(monkeypatch):
    from capstone_agent import goal_continuation, mission_continuation, session_goal_plan, thread_worker

    stop = Event()
    calls = []
    times = iter([0, 11, 12, 13, 14, 15, 16])
    monkeypatch.setattr(thread_worker, 'time', SimpleNamespace(monotonic=lambda: next(times)))

    def broken(_service):
        calls.append('mission review')
        raise OSError('fixture failure')

    monkeypatch.setattr(mission_continuation, 'drain_mission_reviews', broken)
    monkeypatch.setattr(session_goal_plan, 'drain_goal_step_reviews', lambda _: calls.append('goal review') or 1)
    monkeypatch.setattr(session_goal_plan, 'drain_initial_goal_plans', lambda _: calls.append('goal plan') or 1)
    monkeypatch.setattr(goal_continuation, 'drain_goal_continuations', lambda _: calls.append('goal next') or 1)
    monkeypatch.setattr(thread_worker, 'run_pending_attempt', lambda *_, **__: calls.append('claim') or stop.set())
    service = SimpleNamespace(interrupt_expired_attempts=lambda: None,
        control_host=SimpleNamespace(tick=lambda: None), submit_initial_goal_plan=lambda _: None,
        goal_continuation_candidates=lambda: [])
    serve_thread_attempts(service, lambda _: None, stop_event=stop,
                          implementation_family='native', poll_seconds=0.001)
    assert calls == ['mission review', 'goal review', 'goal plan', 'goal next', 'claim']


def _service() -> InMemoryThreadService:
    return InMemoryThreadService.from_document({
        "schema": "capstone-thread-snapshot/1", "thread_id": "thr_worker",
        "run": {"run_id": "run_worker", "state": "open"},
        "active_model_context": {
            "id": "ctx_ieee39", "model_id": "ieee39",
            "model_revision": "revision:sha256:" + "a" * 64,
            "implementation_family": "pandapower", "selection_revision": "sel_0",
        },
        "active_grid_page_id": "page_ieee39", "current_attempt": None,
        "last_event_seq": 0, "base_event_seq": 0,
    })


class _Runtime:
    def start(self) -> None:
        return None

    def prompt(self, question: str, *, on_event, correlation_id=None, on_heartbeat=None) -> str:
        assert question == "inspect"
        return "done"

    def stop(self) -> None:
        return None


def _submit(service: InMemoryThreadService) -> None:
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_worker_001",
        "idempotency_key": "idem_worker_001", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "inspect"},
    })


def test_worker_closes_prepared_runtime_if_research_recovery_cannot_be_verified():
    service = _service()
    _submit(service)
    closed = []
    class RecoveryRuntime(_Runtime):
        def bind_attempt_guard(self, active, terminal_phase):
            assert active()
            raise RuntimeError("old task has no verified terminal state")
        def stop(self):
            closed.append(True)
    result = run_pending_attempt(service, lambda _: RecoveryRuntime(), worker_id="recovery-test")
    assert closed == [True]
    assert result.status == "failed"
    assert result.answer


def test_local_context_preparation_does_not_emit_fake_llm_understanding_events() -> None:
    from capstone_agent.turn_router import TurnPlan
    service = _service()
    _submit(service)

    class Factory:
        def intent_stage_label(self, claim):
            return None

        def plan_intent(self, claim, control, freeze):
            return TurnPlan(claim.attempt.turn_id, claim.attempt.attempt_id,
                            'ordinary', 'native_conversation', 'local-context-v1', None, {})

        def __call__(self, claim):
            return _Runtime()

    result = run_pending_attempt(service, Factory(), worker_id='direct-context')
    assert result.status == 'completed'
    events = service.read_events('thr_worker', 0).events
    assert any(event.event_type == 'turn_plan_created' for event in events)
    assert not any(event.event_type == 'intent_started' for event in events)
    assert not any(event.event_type == 'runtime_action' and
                   event.payload.get('response_intent') == '理解当前指令' for event in events)


@pytest.mark.parametrize(('error', 'code', 'answer_prefix'), [
    (MissionEquipmentChanged(), 'mission_equipment_changed', '子任务绑定的工具注册版本已变化'),
    (TimeoutError('intent recognition deadline expired'), 'intent_deadline_exceeded',
     '理解当前指令超时。120 秒内没有形成可执行的决策'),
    (ValueError('invalid intent'), 'intent_recognition_failed', '本次指令识别失败'),
])
def test_understanding_failure_names_the_stage_and_does_not_start_execution(error, code, answer_prefix) -> None:
    service = _service()
    _submit(service)

    class Factory:
        def plan_intent(self, claim, control, freeze, freeze_decision=None):
            raise error

        def __call__(self, claim):
            raise AssertionError('execution must not start')

    result = run_pending_attempt(service, Factory(), worker_id='understanding-timeout')
    assert result.status == 'failed'
    assert result.error_code == code
    assert result.answer is not None
    assert result.answer.startswith(answer_prefix)
    assert '运行准备未完成' not in result.answer
    failed = service.read_events('thr_worker', 0).events[-1]
    assert failed.event_type == 'attempt_failed'
    assert failed.payload['error_code'] == code
    assert failed.payload['outcome']['execution_state'] == 'confirmed_not_started'
    assert failed.payload['answer'] == result.answer


def test_run_pending_attempt_claims_and_executes_without_http_affinity() -> None:
    service = _service()
    _submit(service)
    seen: list[str] = []

    def factory(claim):
        seen.append(claim.attempt.attempt_id)
        return _Runtime()

    result = run_pending_attempt(service, factory, worker_id="thread-worker")

    assert isinstance(result, HarnessAttemptResult)
    assert result.status == "completed"
    assert seen
    assert service.snapshot("thr_worker").current_attempt is None
    events = service.read_events("thr_worker", 0).events
    event_types = [event.event_type for event in events]
    assert event_types.index("turn_plan_created") < event_types.index("attempt_completed")
    assert event_types[event_types.index("turn_plan_created"):event_types.index("turn_plan_created") + 2] == [
        "turn_plan_created", "turn_route_selected",
    ]


def test_selected_followup_runtime_receives_only_original_task_reader():
    service = _service()
    _submit(service)
    first = run_pending_attempt(service, lambda claim: _Runtime(), worker_id="source-test")
    source = next(e.attempt_id for e in service.read_events("thr_worker", 0).events
                  if e.event_type == "attempt_completed")
    assert first.status == "completed" and source is not None
    snapshot = service.snapshot("thr_worker")
    receipt = service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_followup", "idempotency_key": "idem_followup",
        "thread_id": "thr_worker", "run_id": "run_worker", "kind": "send_ordinary",
        "expected_event_seq": snapshot.last_event_seq,
        "payload": {"text": "inspect", "source_attempt_id": source},
    })
    assert receipt.status == "accepted"
    def factory(claim):
        assert claim.selected_task_reader is not None
        page = claim.selected_task_reader.read()
        assert page["attempt_id"] == source
        assert page["attempt_id"] != claim.attempt.attempt_id
        assert page["historical_only"] is True
        assert any(e["event_type"] == "attempt_completed" for e in page["events"])
        return _Runtime()
    result = run_pending_attempt(service, factory, worker_id="followup-test")
    assert result.status == "completed"


def test_claim_preparation_does_not_consume_the_worker_lease(monkeypatch) -> None:
    from capstone_agent import thread_service

    clock = [100.0]
    monkeypatch.setattr(thread_service.time, "monotonic", lambda: clock[0])

    class SlowCatalog:
        def resolve(self, _model_id):
            raise AssertionError("claim must retain its already accepted context")

        def list_entries(self):
            clock[0] += 40.0
            return ()

    service = _service()
    _submit(service)
    service.set_model_catalog(SlowCatalog())
    claim = service.claim_attempt("slow-catalog-worker", 30)
    assert claim is not None
    assert clock[0] == 140.0
    assert service.renew_attempt(claim, 30)

    # A slow preparation or a missed heartbeat does not replace the owner.
    clock[0] += 31.0
    assert service.renew_attempt(claim, 30)


def test_thread_worker_stops_when_requested() -> None:
    service = _service()
    stop = Event()
    stop.set()

    serve_thread_attempts(service, lambda _claim: _Runtime(), stop_event=stop)
    assert service.read_events("thr_worker", 0).events == ()


@pytest.mark.parametrize("kind", ["send_professional", "send_auto"])
def test_empty_selection_calculation_requires_capability_before_runtime_creation(kind):
    service = _service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_empty_calculation",
        "idempotency_key": "idem_empty_calculation", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": kind, "expected_event_seq": 0,
        "payload": {"text": "计算当前模型的潮流"},
    })
    def factory(claim):
        pytest.fail("A zero-tool calculation must not create a Provider runtime")
    result = run_pending_attempt(service, factory, worker_id="thread-worker",
        turn_router=DefaultTurnRouter(decision_router=FakeDecisionRouter("professional")))
    assert result.error_code == "capability_required"
    terminal = service.read_events("thr_worker", 0).events[-1]
    assert terminal.event_type == "attempt_failed"
    assert terminal.payload["error_code"] == "capability_required"
    assert "请在设置中启用" in terminal.payload["message"]
    assert "普通对话" in terminal.payload["message"]
    assert not terminal.payload.get("result_refs") and not terminal.payload.get("evidence_refs")


def test_idle_worker_avoids_ledger_queries_and_drains_work_after_wake(monkeypatch):
    stop = Event()
    calls = []
    sweeps = []

    class Factory:
        def sweep_idle(self):
            sweeps.append(1)

        def close(self):
            calls.append('closed')

    class Wake(Event):
        waits = 0

        def wait(self, timeout=None):
            self.waits += 1
            assert calls == ['scan'] if self.waits < 3 else calls == ['scan', 'scan', 'scan']
            if self.waits == 1:
                return False
            if self.waits == 2:
                self.set()
                return True
            stop.set()
            return False

    results = iter([None, object(), None])
    def scan(*_args, **_kwargs):
        calls.append('scan')
        return next(results)

    monkeypatch.setattr('capstone_agent.thread_worker.run_pending_attempt', scan)
    serve_thread_attempts(_service(), Factory(), wake_event=Wake(), stop_event=stop)
    assert calls == ['scan', 'scan', 'scan', 'closed']
    assert len(sweeps) >= 3


def test_wake_arriving_during_a_scan_is_not_lost(monkeypatch):
    stop, wake = Event(), Event()
    calls = []
    def scan(*_args, **_kwargs):
        calls.append(1)
        if len(calls) == 1:
            wake.set()
        else:
            stop.set()
        return None
    monkeypatch.setattr('capstone_agent.thread_worker.run_pending_attempt', scan)
    serve_thread_attempts(_service(), lambda _: _Runtime(), wake_event=wake, stop_event=stop)
    assert len(calls) == 2


def test_worker_sweeps_idle_resources_without_commands_and_closes_on_stop():
    service = _service()
    stop = Event()
    calls = []

    class Factory:
        def __call__(self, _claim):
            raise AssertionError('Idle work must not start a runtime')

        def sweep_idle(self):
            calls.append('sweep')
            stop.set()

        def close(self):
            calls.append('close')

    serve_thread_attempts(service, Factory(), stop_event=stop)
    assert calls == ['sweep', 'close']


def test_thread_worker_keeps_polling_after_an_iteration_fails(monkeypatch, caplog) -> None:
    service = _service()
    _submit(service)
    stop = Event()
    calls: list[int] = []
    original = run_pending_attempt

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("ledger temporarily unavailable")
        result = original(*args, **kwargs)
        stop.set()
        return result

    monkeypatch.setattr("capstone_agent.thread_worker.run_pending_attempt", flaky)
    serve_thread_attempts(service, lambda _claim: _Runtime(), stop_event=stop, poll_seconds=0.001)
    assert len(calls) == 2
    assert service.read_events("thr_worker", 0).events[-1].event_type == "attempt_completed"
    assert "retrying after poll interval" in caplog.text


def test_worker_family_filter_leaves_other_family_attempt_unleased() -> None:
    service = _service()
    _submit(service)
    assert service.claim_attempt("pypsa-worker", 30, "pypsa") is None
    assert service.snapshot("thr_worker").current_attempt is not None
    claim = service.claim_attempt("grid-worker", 30, "pandapower")
    assert claim is not None


def test_thread_worker_reconciles_before_and_after_attempt() -> None:
    service = _service()
    _submit(service)
    stop = Event()
    calls: list[int] = []

    class _CaseService:
        def reconcile_active(self) -> int:
            calls.append(1)
            if len(calls) >= 2:
                stop.set()
            return 0

    # The stop event is set by the post-attempt reconciliation call.
    serve_thread_attempts(
        service, lambda _claim: _Runtime(), stop_event=stop,
        case_service=_CaseService(), poll_seconds=0.001,
    )
    assert calls[:2] == [1, 1]


def test_runtime_factory_failure_finishes_attempt_as_failed() -> None:
    service = _service()
    _submit(service)

    def factory(_claim):
        raise RuntimeError("runtime unavailable")

    result = run_pending_attempt(service, factory, worker_id="thread-worker")

    assert result is not None
    assert result.status == "failed"
    assert service.snapshot("thr_worker").current_attempt is None
    assert service.read_events("thr_worker", 0).events[-1].event_type == "attempt_failed"


@pytest.mark.parametrize("phase", ["factory", "startup", "prompt", "admission", "projection"])
def test_attempt_lease_survives_blocked_work_without_runtime_heartbeats(phase: str) -> None:
    service = _service()
    _submit(service)
    blocked, release = Event(), Event()
    renewals: list[bool] = []
    original_renew = service.renew_attempt

    def renew(claim, lease_seconds):
        renewals.append(original_renew(claim, lease_seconds))
        return renewals[-1]

    service.renew_attempt = renew

    def block(name: str) -> None:
        if phase == name:
            blocked.set()
            assert release.wait(4)

    class Runtime(_Runtime):
        network_projection_enabled = True

        def start(self):
            block("startup")

        def prompt(self, *_args, **_kwargs):
            block("prompt")
            return "done"

        def admit_attempt(self, *_args):
            block("admission")
            return None

        def network_projection(self, *_args):
            block("projection")
            return None

    def factory(_claim):
        block("factory")
        return Runtime()

    results: list[HarnessAttemptResult | None] = []
    thread = Thread(target=lambda: results.append(run_pending_attempt(
        service, factory, worker_id="thread-worker", lease_seconds=1,
    )), daemon=True)
    thread.start()
    try:
        assert blocked.wait(1)
        assert not release.wait(1.25)  # Exceed the claimed lease while work is blocked.
        assert service.interrupt_expired_attempts() == 0
    finally:
        release.set()
        thread.join(timeout=2)
    assert not thread.is_alive()
    assert results and results[0] is not None and results[0].status == "completed"
    count = len(renewals)
    Event().wait(0.4)
    assert len(renewals) == count, "renewal must stop when the Attempt ends"


@pytest.mark.parametrize("lost_during", ["factory", "startup"])
def test_lost_attempt_lease_stops_runtime_before_prompt(lost_during: str) -> None:
    service = _service()
    _submit(service)
    blocked, release, lost = Event(), Event(), Event()
    prompted: list[bool] = []
    stopped: list[bool] = []
    errors: list[Exception] = []
    original_renew = service.renew_attempt

    def renew(claim, lease_seconds):
        if blocked.is_set():
            service.finish_attempt(claim, phase="interrupted", payload={"reason": "lease_expired"})
            lost.set()
            return False
        return original_renew(claim, lease_seconds)

    service.renew_attempt = renew

    def block(name: str) -> None:
        if lost_during == name:
            blocked.set()
            assert release.wait(4)

    class Runtime(_Runtime):
        def start(self):
            block("startup")

        def prompt(self, *_args, **_kwargs):
            prompted.append(True)
            return "must not be committed"

        def stop(self):
            stopped.append(True)

    def factory(_claim):
        block("factory")
        return Runtime()

    def execute():
        try:
            run_pending_attempt(service, factory, worker_id="thread-worker", lease_seconds=1)
        except Exception as exc:
            errors.append(exc)

    thread = Thread(target=execute, daemon=True)
    thread.start()
    try:
        assert blocked.wait(1) and lost.wait(1)
    finally:
        release.set()
        thread.join(timeout=2)
    assert not thread.is_alive()
    assert errors and stopped and not prompted
    assert service.read_events("thr_worker", 0).events[-1].event_type == "attempt_interrupted"


def test_direct_harness_entry_renews_attempt_without_worker_wrapper() -> None:
    service = _service()
    _submit(service)
    claim = service.claim_attempt("direct-harness", lease_seconds=1)
    assert claim is not None

    class Runtime(_Runtime):
        def prompt(self, *_args, **_kwargs):
            Event().wait(1.25)
            assert service.interrupt_expired_attempts() == 0
            return "done"

    result = HarnessAttemptRunner(service, Runtime(), lease_seconds=1).run(claim)
    assert result.status == "completed"


def test_cancel_control_interrupts_runtime_at_heartbeat_and_commits_cancelled() -> None:
    service = _service()
    _submit(service)

    class _CancellableRuntime(_Runtime):
        def prompt(self, question: str, *, on_event, correlation_id=None, on_heartbeat=None) -> str:
            del on_event, correlation_id
            assert question == "inspect"
            assert on_heartbeat is not None
            claim = service._snapshot.current_attempt
            assert claim is not None
            receipt = service.submit_command({
                "schema": "capstone-command/1", "command_id": "cmd_cancel_worker",
                "idempotency_key": "idem_cancel_worker", "thread_id": "thr_worker",
                "run_id": "run_worker", "kind": "cancel_live_attempt",
                "expected_event_seq": service._snapshot.last_event_seq,
                "payload": {"attempt_id": claim.attempt_id},
            })
            assert receipt.status == "accepted"
            on_heartbeat()
            return "unreachable"

    result = run_pending_attempt(
        service, lambda _claim: _CancellableRuntime(), worker_id="thread-worker",
    )

    assert result is not None
    assert result.status == "cancelled"
    assert result.error_code == "attempt_cancelled"
    assert service.snapshot("thr_worker").current_attempt is None
    assert service.read_events("thr_worker", 0).events[-1].event_type == "attempt_cancelled"


def test_retry_control_reclaims_a_fresh_attempt_and_replays_the_instruction() -> None:
    service = _service()
    _submit(service)
    first = service.claim_attempt("thread-worker", lease_seconds=30)
    assert first is not None
    service.finish_attempt(first, phase="interrupted", payload={"reason": "lease_expired"})

    retry = service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_retry_worker",
        "idempotency_key": "idem_retry_worker", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": "retry_new_attempt",
        "expected_event_seq": service.snapshot("thr_worker").last_event_seq,
        "payload": {"attempt_id": first.attempt.attempt_id},
    })
    assert retry.status == "accepted"
    assert retry.target is not None
    assert retry.target["attempt_id"] != first.attempt.attempt_id

    seen: list[str] = []

    class _RetryRuntime(_Runtime):
        def prompt(self, question: str, *, on_event, correlation_id=None, on_heartbeat=None) -> str:
            del on_event, correlation_id, on_heartbeat
            assert question == "inspect"
            return "retried"

    def factory(claim):
        seen.append(claim.attempt.attempt_id)
        return _RetryRuntime()

    result = run_pending_attempt(
        service, factory, worker_id="thread-worker",
    )

    assert result is not None
    assert result.status == "completed"
    assert seen == [retry.target["attempt_id"]]
    events = service.read_events("thr_worker", 0).events
    assert events[-1].event_type == "attempt_completed"
    assert events[-1].turn_id == first.attempt.turn_id
    assert events[-1].attempt_id == retry.target["attempt_id"]


def test_prepared_context_failure_rolls_back_new_selection_before_attempt_failure() -> None:
    service = _service()

    class _Catalog:
        def resolve(self, model, selection):
            return selection

    service.set_capability_catalog(_Catalog())
    staged = service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_worker_profile",
        "idempotency_key": "idem_worker_profile", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": "enable_profile", "expected_event_seq": 0,
        "payload": {"profile_id": "static-analysis", "profile_version": "1.0.0"},
    })
    assert staged.status == "accepted"
    next_turn = service.submit_command({
        **{
            "schema": "capstone-command/1", "command_id": "cmd_worker_profile_turn",
            "idempotency_key": "idem_worker_profile_turn", "thread_id": "thr_worker",
            "run_id": "run_worker", "kind": "send_ordinary",
            "payload": {"text": "inspect"},
        },
        "expected_event_seq": service.snapshot("thr_worker").last_event_seq,
    })
    assert next_turn.status == "accepted"

    class _PreparationFailureFactory:
        rollback_selection_on_failure = True

        def __call__(self, _claim):
            raise RuntimeError("profile preparation failed")

    result = run_pending_attempt(
        service, _PreparationFailureFactory(), worker_id="thread-worker",
    )

    assert result is not None
    assert result.status == "failed"
    assert result.error_code == "capability_context_preparation_failed"
    snapshot = service.snapshot("thr_worker")
    assert snapshot.current_attempt is None
    assert snapshot.active_model_context.selection_revision == "sel_0"
    assert service.read_events("thr_worker", 0).events[-2].event_type == "selection_reverted"


def test_model_preparation_failure_commits_valid_snapshot_and_original_attempt_lineage() -> None:
    service = _service()

    class _Models:
        default_model_id = "ieee39"

        def resolve(self, model_id):
            assert model_id == "pypsa39"
            return ThreadModelDescriptor("pypsa39", "revision:sha256:" + "b" * 64, "pypsa")

    service.set_model_catalog(_Models())
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_worker_switch",
        "idempotency_key": "idem_worker_switch", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": "switch_model", "expected_event_seq": 0,
        "payload": {"model_id": "pypsa39"},
    })
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_worker_switch_turn",
        "idempotency_key": "idem_worker_switch_turn", "thread_id": "thr_worker",
        "run_id": "run_worker", "kind": "send_ordinary",
        "expected_event_seq": service.snapshot("thr_worker").last_event_seq,
        "payload": {"text": "inspect"},
    })

    class _PreparationFailureFactory:
        rollback_selection_on_failure = True

        def __call__(self, claim):
            assert claim.model_context.model_id == "pypsa39"
            raise RuntimeError("preparation failed")

    original_rollback = service.rollback_context_if_preparation_failed

    def observed_rollback(claim, *, error_code):
        result = original_rollback(claim, error_code=error_code)
        # Every snapshot visible after a public store operation must be valid.
        ThreadSnapshot.from_document(service.snapshot("thr_worker").to_document())
        return result

    service.rollback_context_if_preparation_failed = observed_rollback
    result = run_pending_attempt(service, _PreparationFailureFactory(), worker_id="thread-worker")
    assert result is not None and result.status == "failed"
    snapshot = ThreadSnapshot.from_document(service.snapshot("thr_worker").to_document())
    assert snapshot.active_model_context.model_id == "ieee39"
    events = service.read_events("thr_worker", 0).events
    assert [event.event_type for event in events[-2:]] == ["model_context_reverted", "attempt_failed"]
    activated = next(event for event in events if event.event_type == "model_context_activated")
    assert events[-1].model_context_id == activated.model_context_id


def test_prepared_cleanup_records_safe_failure_origin(caplog):
    from capstone_agent.thread_worker import _close_prepared_runtime
    class Runtime:
        def stop(self):
            raise OSError('private connection credential')
    _close_prepared_runtime(Runtime())
    assert 'Prepared runtime cleanup failed' in caplog.text
    assert 'origin=' in caplog.text
    assert 'exception_type=OSError' in caplog.text
    assert 'private connection credential' not in caplog.text


def test_worker_failure_is_saved_before_lease_expiry(monkeypatch, caplog):
    import capstone_agent.thread_worker as worker

    service = _service()
    _submit(service)

    def fail(*args, **kwargs):
        raise OSError("private worker error details")

    monkeypatch.setattr(worker, '_run_claimed_attempt', fail)
    with pytest.raises(OSError):
        run_pending_attempt(service, lambda _: _Runtime(), worker_id="reply-test")
    attempt_id, = service._attempts
    marker = next(event for event in service._events
                  if event.event_type == "attempt_worker_diagnostic")
    assert marker.attempt_id == attempt_id
    assert marker.visibility == "diagnostic"
    assert marker.payload["exception_type"] == "OSError"
    assert "private worker error details" not in str(marker.payload)
    assert "private worker error details" not in caplog.text

    service._attempts[attempt_id]["lease_deadline"] = 0
    assert service.interrupt_expired_attempts() == 1
    reply = next(event for event in service._events if event.event_type == "attempt_interrupted")
    assert reply.payload["error_code"] == "worker_execution_failed"
    assert reply.payload["stage"] == "worker_execution"
    assert reply.payload["answer"]
