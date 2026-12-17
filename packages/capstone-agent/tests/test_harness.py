from __future__ import annotations

import json
import pytest


def test_model_usage_survives_kernel_and_public_harness_projection():
    from capability_agent.runtime.step_events import project_runtime_action
    from capstone_agent.harness import normalize_runtime_event
    event = project_runtime_action({'type': 'message_end', 'message': {
        'role': 'assistant', 'content': [], 'usage': {
            'input': 8000, 'output': 400, 'cacheRead': 5000, 'cacheWrite': 0,
            'totalTokens': 13400, 'cost': {'total': 99}, 'secret': 'hidden'},
    }})
    payload = normalize_runtime_event(event, runtime_mode='capstone')['payload']
    assert payload['usage'] == {'input': 8000, 'output': 400, 'cacheRead': 5000,
                               'cacheWrite': 0, 'totalTokens': 13400}


def test_retry_lifecycle_survives_kernel_and_public_harness_projection():
    from capability_agent.runtime.step_events import project_runtime_action
    from capstone_agent.harness import normalize_runtime_event
    started = project_runtime_action({'type': 'auto_retry_start', 'attempt': 1,
                                    'maxAttempts': 2, 'delayMs': 1500})
    payload = normalize_runtime_event(started, runtime_mode='capstone')['payload']
    assert payload['retry_attempt'] == 1
    assert payload['retry_maximum'] == 2
    assert payload['retry_delay_ms'] == 1500
    ended = project_runtime_action({'type': 'auto_retry_end', 'attempt': 1, 'success': True})
    assert normalize_runtime_event(ended, runtime_mode='capstone')['payload']['retry_success'] is True


@pytest.mark.parametrize('code', ['model_read_timeout', 'model_connection_failed', 'model_stream_aborted', 'model_transport'])
def test_runtime_action_admits_granular_transport_failure_codes(code):
    from capstone_agent.harness import normalize_runtime_event
    event = normalize_runtime_event({
        'type': 'runtime_action', 'phase': 'response_completed',
        'response_kind': 'error', 'error_code': code,
    }, runtime_mode='capstone')
    assert event['payload']['error_code'] == code


def test_public_model_metrics_discard_untrusted_and_invalid_fields():
    from capstone_agent.harness import normalize_runtime_event
    payload = normalize_runtime_event({'type': 'runtime_action', 'phase': 'response_completed',
        'usage': {'input': True, 'output': -1, 'cacheRead': float('inf'),
                  'cacheWrite': 0, 'totalTokens': 100_000_001, 'secret': 'hidden'},
        'retry_attempt': True, 'retry_maximum': 200, 'retry_delay_ms': float('nan'),
        'retry_success': 'yes'}, runtime_mode='capstone')['payload']
    assert payload['usage'] == {'cacheWrite': 0}
    assert not any(key.startswith('retry_') for key in payload)


def test_task_progress_receipt_is_public_text_not_calculation_evidence():
    from capstone_agent.harness import normalize_runtime_event
    record = {"kind": "observation", "text": "已取得计算结果，准备核对约束。", "refs": ["result:one"]}
    event = normalize_runtime_event({"type": "tool_result", "event": "tool_result",
        "tool_name": "agent_task_progress", "capability": "agent_task_progress", "ok": True,
        "result": record, "evidence_refs": []}, runtime_mode="capstone")
    assert event["payload"]["task_progress"] == record
    assert not event["payload"].get("result_refs")
    assert not event["payload"].get("evidence_refs")


def test_historical_record_receipt_is_visible_without_admitting_nested_evidence():
    from capstone_agent.harness import normalize_runtime_event
    event = normalize_runtime_event({
        "type": "tool_execution_end", "toolName": "agent_task_records_read", "toolCallId": "call_records",
        "result": {"details": {"event": "tool_result", "capability": "agent_task_records_read", "ok": True,
            "request_parameters": {"after": 0}, "evidence_refs": [],
            "result": {"historical_only": True, "events": [{"payload": {"evidence_refs": ["evidence:old"]}}]}}},
    }, runtime_mode="capstone")
    assert event["event_type"] == "tool_completed"
    assert event["payload"]["ok"] is True
    assert event["payload"]["request_parameters"] == {"after": 0}
    assert not event["payload"].get("evidence_refs")


def test_public_thinking_normalization_has_no_answer_or_authority_metadata():
    event = normalize_runtime_event({'type': 'assistant_thinking_delta', 'text': 'Check available inputs.',
        'task_id': 'native-task', 'result_refs': ['forged-result'], 'evidence_refs': ['forged-evidence'],
        'signature': 'PRIVATE', 'thinking': 'PRIVATE', 'trace_sequence': 1, 'trace_correlation_id': 'PRIVATE'}, runtime_mode='capstone')
    assert event['event_type'] == 'assistant_thinking_delta'
    assert event['visibility'] == 'public'
    assert event['payload'] == {'text': 'Check available inputs.', 'task_id': 'native-task'}


@pytest.mark.parametrize('text', [None, {'thinking': 'PRIVATE'}, 'x' * 4097])
def test_public_thinking_normalization_rejects_non_text_and_oversized_chunks(text):
    with pytest.raises(ValueError):
        normalize_runtime_event({'type': 'assistant_thinking_delta', 'text': text}, runtime_mode='capstone')

from capstone_agent.harness import (
    AdmittedAttemptAnswer,
    CapstoneHarness,
    HarnessDSHClient,
    HarnessAttemptRunner,
    HarnessPiClient,
    HarnessRuntimeRegistry,
    HarnessRuntimeUnavailable,
    normalize_runtime_event,
)
from capstone_agent.thread_service import InMemoryThreadService
from capstone_agent.turn_router import DefaultTurnRouter, FakeDecisionRouter
from capstone_agent.kernel_pi_session import _build_kernel_admission
from capstone_agent.thread_worker import run_pending_attempt


def test_catalog_text_without_catalog_intent_keeps_the_model_answer():
    service = _thread_service()
    service.set_catalog_context({"models": [
        {"model_id": "model-first", "display_name": "First", "implementation_family": "pypsa"},
        {"model_id": "model-second", "display_name": "Second", "implementation_family": "pypsa"},
    ]})
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_catalog_commit",
        "idempotency_key": "idem_catalog_commit", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_auto", "expected_event_seq": 0,
        "payload": {"text": "有哪些 PyPSA 的电网模型？"},
    })

    class IncompleteCatalogSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({"type": "text_delta", "text": "有两个模型：model-first。"})
            return "有两个模型：model-first。"

    session = IncompleteCatalogSession()
    result = run_pending_attempt(
        service, lambda claim: HarnessPiClient(session, admission=_build_kernel_admission(())),
        worker_id="catalog-worker",
        turn_router=DefaultTurnRouter(decision_router=FakeDecisionRouter("ordinary")),
    )
    assert result is not None and result.status == "completed" and session.stopped
    events = service.read_events("thr_harness", 0).events
    assert [event.event_seq for event in events] == list(range(1, len(events) + 1))
    terminal = events[-1]
    assert terminal.event_type == "attempt_completed"
    assert terminal.payload["answer"] == "有两个模型：model-first。"
    assert terminal.payload["result_refs"] == terminal.payload["evidence_refs"] == []
    assert terminal.payload["admission"]["assurance"] == "general_knowledge"


class _PiSession:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def prompt_and_wait(self, question: str, **kwargs: object) -> str:
        assert question == "hello"
        callback = kwargs["on_semantic_event"]
        assert callable(callback)
        callback({"type": "text_delta", "text": "hi"})
        callback({"type": "tool_execution_start", "toolCallId": "call-1", "toolName": "grid_model_list"})
        return "answer"

    def stop(self) -> None:
        self.stopped = True


class _ProtocolRuntime:
    def start(self) -> None:
        return None

    def prompt(
        self,
        question: str,
        *,
        on_event,
        correlation_id=None,
        on_heartbeat=None,
    ) -> str:
        del question, on_event, correlation_id, on_heartbeat
        return "answer"

    def stop(self) -> None:
        return None


def _network_projection() -> dict[str, object]:
    return {
        "schema": "capstone-network-view/2.0", "ordinal": 1,
        "diagram": {
            "schema": "capstone-network-diagram/1.0",
            "model": {
                "id": "ieee39", "revision": "revision:sha256:" + "a" * 64,
                "source": "gridctl",
            },
            "coordinate_system": "schematic",
            "buses": [
                {"id": "0", "label": "Bus 0", "x": 0.0, "y": 0.0, "vn_kv": 345.0},
                {"id": "1", "label": "Bus 1", "x": 1.0, "y": 0.0, "vn_kv": 345.0},
            ],
            "branches": [{"id": "line:1", "kind": "line", "label": "Line 1",
                          "from_bus": "0", "to_bus": "1"}],
        },
        "layer": {"focus_ids": [], "next_focus_ids": [], "overlay": None},
    }


class _NetworkProvider:
    def __init__(self, projection=None, error: Exception | None = None) -> None:
        self.projection = projection
        self.error = error

    def project(self, claim, result_refs, evidence_refs, tool_events):
        del claim, result_refs, evidence_refs, tool_events
        if self.error is not None:
            raise self.error
        return self.projection


def _thread_service() -> InMemoryThreadService:
    return InMemoryThreadService.from_document({
        "schema": "capstone-thread-snapshot/1", "thread_id": "thr_harness",
        "run": {"run_id": "run_harness", "state": "open"},
        "active_model_context": {
            "id": "ctx_ieee39", "model_id": "ieee39", "model_revision": "revision:sha256:" + "a" * 64,
            "implementation_family": "pandapower", "selection_revision": "sel_0",
        },
        "active_grid_page_id": "page_ieee39", "current_attempt": None,
        "last_event_seq": 0, "base_event_seq": 0,
    })


def test_pi_client_normalizes_native_events_and_preserves_answer() -> None:
    session = _PiSession()
    events: list[dict[str, object]] = []
    client = HarnessPiClient(session, runtime_mode="capstone")

    client.start()
    answer = client.prompt("hello", on_event=events.append)
    client.stop()

    assert answer == "answer"
    assert session.started and session.stopped
    assert [event["event_type"] for event in events] == [
        "assistant_process_delta", "tool_started",
    ]
    assert events[0]["visibility"] == "diagnostic"
    assert events[1]["runtime_mode"] == "capstone"
    assert events[1]["payload"] == {"tool_call_id": "call-1", "tool_name": "grid_model_list"}


def test_normalizer_drops_unbounded_native_payloads() -> None:
    event = normalize_runtime_event(
        {"type": "provider_internal", "messages": [{"secret": "do-not-persist"}], "text": "x" * 10000},
        runtime_mode="pi_reference",
    )

    assert event == {
        "event_type": "runtime_event",
        "runtime_mode": "pi_reference",
        "visibility": "diagnostic",
        "payload": {"native_type": "provider_internal"},
    }


def test_application_observer_gets_native_event_without_publishing_raw_details():
    observed = []
    public = []

    class Observer(_NetworkProvider):
        def observe_runtime_event(self, event):
            observed.append(event)

    class Session(_PiSession):
        def prompt_and_wait(self, question, **kwargs):
            kwargs["on_semantic_event"]({"type": "provider_internal", "private_rows": ["raw"]})
            return "answer"

    client = HarnessPiClient(Session(), network_projection_provider=Observer())
    assert client.prompt("hello", on_event=public.append) == "answer"
    assert observed[0]["private_rows"] == ["raw"]
    assert public[0]["payload"] == {"native_type": "provider_internal"}


def test_normalizer_does_not_publish_native_executor_arguments() -> None:
    event = normalize_runtime_event({"type": "tool_execution_start", "toolName": "bash",
        "args": {"command": "private task command"}}, runtime_mode="capstone")
    assert "args" not in event["payload"]
    assert "request_parameters" not in event["payload"]


def test_normalizer_preserves_dataset_sources_without_promoting_rows_to_evidence():
    dataset = "dataset:input.sources:sha256:" + "a" * 64
    row_reference = "dataset:row.value:sha256:" + "b" * 64
    event = normalize_runtime_event({"type": "tool_result", "event": "tool_result",
        "tool_name": "domain_dataset_query", "capability": "model.dataset.query", "ok": True,
        "result": {"dataset_ref": dataset, "context_ref": "context:selected", "revision_ref": "revision:selected",
                   "rows": [{"dataset_ref": row_reference, "private_value": 42}]}}, runtime_mode="capstone")
    assert event["payload"]["dataset_refs"] == [dataset]
    assert "result_refs" not in event["payload"]
    assert "evidence_refs" not in event["payload"]
    assert "rows" not in event["payload"]
    assert row_reference not in str(event)


def test_normalizer_preserves_nested_authority_refs_and_model_identity() -> None:
    result_ref = "result:sha256:" + "a" * 64
    context_ref = "context:sha256:" + "b" * 64
    revision_ref = "revision:sha256:" + "c" * 64
    event = normalize_runtime_event({
        "type": "tool_execution_end", "toolName": "grid_analysis_powerflow_ac",
        "result": {"details": {
            "ok": True, "capability": "analysis.powerflow.ac.run",
            "result": {"result_ref": result_ref, "context_ref": context_ref,
                       "revision_ref": revision_ref, "model": "case24_ieee_rts",
                       "raw_network": {"secret": "must-not-cross"}},
        }},
    }, runtime_mode="capstone")
    payload = event["payload"]
    assert payload["result_refs"] == [result_ref]
    assert payload["context_ref"] == context_ref
    assert payload["model_revision"] == revision_ref
    assert payload["model_id"] == "case24_ieee_rts"
    assert "must-not-cross" not in str(payload)


def test_canonical_rpc_result_keeps_authority_references_and_identity() -> None:
    from capability_agent.runtime.rpc import _canonical_tool_result_event

    result_ref = "result:sha256:" + "a" * 64
    context_ref = "context:sha256:" + "b" * 64
    revision_ref = "revision:sha256:" + "c" * 64
    canonical = _canonical_tool_result_event({
        "type": "tool_execution_end", "toolCallId": "call_1",
        "result": {"details": {
            "ok": True, "capability": "analysis.powerflow.ac.run",
            "request_parameters": {"solver": "nr", "max_iteration": 20},
            "result": {"result_ref": result_ref, "context_ref": context_ref,
                       "revision_ref": revision_ref, "model": "case24_ieee_rts"},
            "evidence_refs": ["evidence:sha256:" + "d" * 64],
        }},
    })
    assert canonical is not None
    payload = normalize_runtime_event(canonical, runtime_mode="capstone")["payload"]
    assert payload["result_refs"] == [result_ref]
    assert payload["context_ref"] == context_ref
    assert payload["model_revision"] == revision_ref
    assert payload["model_id"] == "case24_ieee_rts"
    assert payload["evidence_refs"] == ["evidence:sha256:" + "d" * 64]
    assert payload["request_parameters"] == {"solver": "nr", "max_iteration": 20}


def test_canonical_authority_business_details_do_not_hide_pypsa_identity() -> None:
    from capability_agent.runtime.rpc import _canonical_tool_result_event

    model_ref = "model:sha256:" + "b" * 64
    result_ref = "result:sha256:" + "a" * 64
    canonical = _canonical_tool_result_event({
        "type": "tool_execution_end", "result": {"details": {
            "ok": True, "capability": "model.inspect",
            "result": {"model_ref": model_ref, "result_ref": result_ref,
                       "details": {"component": "Bus", "secret": "must-not-cross"}},
        }},
    })
    assert canonical is not None
    payload = normalize_runtime_event(canonical, runtime_mode="capstone")["payload"]
    assert payload["model_ref"] == model_ref
    assert payload["result_refs"] == [result_ref]
    assert "must-not-cross" not in str(payload)


@pytest.mark.parametrize("identity", [
    {"model_id": "ieee39", "model": "case24_ieee_rts"},
    {"revision_ref": "revision:sha256:" + "a" * 64,
     "model_revision": "revision:sha256:" + "b" * 64},
    {"model_id": "x" * 513}, {"context_ref": ""},
    {"revision_ref": None}, {"model_ref": {"id": "foreign"}},
])
def test_successful_tool_cannot_hide_invalid_or_conflicting_identity(identity) -> None:
    with pytest.raises(ValueError, match="identity"):
        normalize_runtime_event({
            "type": "tool_result", "ok": True, "capability": "context.open",
            "result": identity,
        }, runtime_mode="capstone")


def test_successful_tool_rejects_conflict_between_native_metadata_and_result() -> None:
    with pytest.raises(ValueError, match="identity"):
        normalize_runtime_event({
            "type": "tool_execution_end", "model_id": "ieee39",
            "result": {"details": {"ok": True, "capability": "context.open",
                                   "result": {"model_id": "case24_ieee_rts"}}},
        }, runtime_mode="capstone")


def test_failed_tool_cannot_introduce_nested_result_refs() -> None:
    event = normalize_runtime_event({
        "type": "tool_execution_end", "result": {"details": {
            "ok": False, "result": {"result_ref": "result:sha256:" + "a" * 64},
        }},
    }, runtime_mode="capstone")
    assert "result_refs" not in event["payload"]


def test_normalizer_preserves_bounded_tool_provenance_and_evidence_refs() -> None:
    event = normalize_runtime_event(
        {
            "type": "tool_result",
            "toolCallId": "call-1",
            "toolName": "grid_powerflow_run",
            "capability": "analysis.powerflow.ac.run",
            "capability_key": {"binding_id": "grid", "capability_id": "powerflow"},
            "projector_id": "pandapower.powerflow",
            "result": {"details": {"result_kind": "powerflow", "secret": "drop"}},
            "evidence_refs": ["evidence:sha256:" + "a" * 64, "x" * 512],
        },
        runtime_mode="capstone",
    )

    assert event["event_type"] == "tool_completed"
    assert event["payload"] == {
        "tool_call_id": "call-1",
        "tool_name": "grid_powerflow_run",
        "capability": "analysis.powerflow.ac.run",
        "binding_id": "grid",
        "capability_id": "powerflow",
        "projector_id": "pandapower.powerflow",
        "result_kind": "powerflow",
        "evidence_refs": ["evidence:sha256:" + "a" * 64, "x" * 512],
    }


def test_dsh_client_is_an_explicitly_unavailable_shell() -> None:
    client = HarnessDSHClient()
    with pytest.raises(HarnessRuntimeUnavailable, match="DSH"):
        client.start()
    with pytest.raises(HarnessRuntimeUnavailable, match="DSH"):
        client.prompt("hello", on_event=lambda _event: None)


def test_runtime_registry_rejects_duplicate_names_and_resolves_registered_factory() -> None:
    registry = HarnessRuntimeRegistry()

    def factory(_claim):
        return _ProtocolRuntime()

    registry.register("pi", factory)

    assert registry.resolve("pi") is factory
    with pytest.raises(ValueError, match="duplicate runtime"):
        registry.register("pi", factory)


def test_pi_client_normalizes_runtime_mode_and_tool_provenance_at_harness_boundary() -> None:
    class _ProvenanceSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            del question
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({
                "type": "tool_result",
                "toolCallId": "call-1",
                "toolName": "grid_powerflow_run",
                "capability_key": {
                    "binding_id": "grid",
                    "capability_id": "powerflow",
                },
                "projector_id": "pandapower.powerflow",
                "evidence_refs": ["evidence:sha256:" + "a" * 64],
            })
            return "answer"

    events: list[dict[str, object]] = []
    HarnessPiClient(
        _ProvenanceSession(), runtime_mode="pi_reference",
    ).prompt("hello", on_event=events.append)

    assert events == [{
        "event_type": "tool_completed",
        "runtime_mode": "pi_reference",
        "visibility": "public",
        "payload": {
            "tool_call_id": "call-1",
            "tool_name": "grid_powerflow_run",
            "binding_id": "grid",
            "capability_id": "powerflow",
            "projector_id": "pandapower.powerflow",
            "evidence_refs": ["evidence:sha256:" + "a" * 64],
        },
    }]


def test_capstone_harness_delegates_protocol_runtime_to_attempt_runner() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_facade",
        "idempotency_key": "idem_harness_facade", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None

    result = CapstoneHarness.run_attempt(
        service, claim, _ProtocolRuntime(),
    )

    assert result.status == "completed"
    assert result.answer == "answer"


def test_harness_attempt_runner_persists_runtime_events_and_terminal_answer() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_001",
        "idempotency_key": "idem_harness_001", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(service, HarnessPiClient(
        _PiSession(), admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
            answer, "limited", "limited",
        ),
    )).run(claim)

    assert result.status == "completed"
    assert result.answer == "answer"
    assert service.snapshot("thr_harness").current_attempt is None
    records = service.read_events("thr_harness", 0).events
    terminal = next(item for item in reversed(records) if item.event_type == "attempt_completed")
    started = next(item for item in records if item.event_type == 'attempt_started')
    assert claim.started_at == started.occurred_at
    assert started.payload['task_step']['title'] == '任务准备'
    assert terminal.payload['task_steps'][0]['title'] == '核验与结果整理'
    assert terminal.payload['task_steps'][0]['status'] == 'completed'
    assert terminal.payload['task_steps'][0]['duration_ms'] >= 0


def test_executor_component_failure_is_actionable_without_fake_verification():
    service = _thread_service()
    service.submit_command({
        'schema': 'capstone-command/1', 'command_id': 'cmd_component_failure',
        'idempotency_key': 'idem_component_failure', 'thread_id': 'thr_harness',
        'run_id': 'run_harness', 'kind': 'send_ordinary', 'expected_event_seq': 0,
        'payload': {'text': 'hello'},
    })
    claim = service.claim_attempt('worker', lease_seconds=30)
    assert claim is not None

    class FailedRuntime(_ProtocolRuntime):
        def prompt(self, question, *, on_event, **kwargs):
            on_event({'event_type': 'runtime_event', 'runtime_mode': 'capstone',
                'visibility': 'public', 'payload': {'child_status': 'failed',
                    'failure_code': 'native_runtime_dependency_missing'}})
            raise RuntimeError('PRIVATE environment detail')

    result = HarnessAttemptRunner(service, FailedRuntime()).run(claim)
    assert result.status == 'failed'
    assert '缺少必需的运行组件' in result.answer
    assert '无需修改任务指令或重新上传资料' in result.answer
    assert 'PRIVATE' not in result.answer
    events = service.read_events('thr_harness', 0).events
    steps = [step for event in events for step in event.payload.get('task_steps', [])]
    assert all(step['title'] != '核验与结果整理' for step in steps)
    assert events[-1].payload['task_steps'][0]['finish_reason'] == 'error'
    assert events[-1].payload['task_steps'][0]['status'] == 'failed'


def test_harness_attempt_runner_persists_network_events_before_terminal_answer() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_network",
        "idempotency_key": "idem_harness_network", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(service, HarnessPiClient(
        _PiSession(),
        admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
            answer, "limited", "limited",
        ),
        network_projection_provider=_NetworkProvider(_network_projection()),
    )).run(claim)

    assert result.status == "completed"
    event_types = [event.event_type for event in service.read_events("thr_harness", 0).events]
    assert event_types[-3:] == ["network_diagram", "network_layer", "attempt_completed"]


def test_network_provider_failure_keeps_attempt_completed_and_emits_unavailable(caplog) -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_network_failure",
        "idempotency_key": "idem_harness_network_failure", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(service, HarnessPiClient(
        _PiSession(),
        admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
            answer, "limited", "limited",
        ),
        network_projection_provider=_NetworkProvider(error=RuntimeError("authority unavailable")),
    )).run(claim)

    assert result.status == "completed"
    events = service.read_events("thr_harness", 0).events
    assert events[-2].event_type == "network_layer_unavailable"
    assert events[-2].payload == {"ordinal": 1, "code": "projection_source_unavailable"}
    assert "Network projection failed" in caplog.text
    assert "authority unavailable" not in caplog.text
    assert events[-1].event_type == "attempt_completed"


def test_professional_attempt_persists_only_application_admitted_refs() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_evidence",
        "idempotency_key": "idem_harness_evidence", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "analyze"},
    })

    class _EvidenceSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({
                "type": "tool_result", "toolCallId": "call-1",
                "toolName": "grid_powerflow_run", "capability": "analysis.run",
                "ok": True, "result_refs": ["result:sha256:" + "a" * 64],
                "evidence_refs": ["evidence:sha256:" + "b" * 64],
            })
            return "grounded answer"

    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(service, HarnessPiClient(
        _EvidenceSession(), admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
            answer, "authority_backed", "lineage_verified",
            ("result:sha256:" + "a" * 64,), ("evidence:sha256:" + "b" * 64,),
        ),
    )).run(claim)

    assert result.status == "completed"
    assert result.result_refs == ("result:sha256:" + "a" * 64,)
    assert result.evidence_refs == ("evidence:sha256:" + "b" * 64,)
    terminal = service.read_events("thr_harness", 0).events[-1]
    assert terminal.payload["result_refs"] == list(result.result_refs)
    assert terminal.payload["evidence_refs"] == list(result.evidence_refs)


def test_professional_attempt_without_application_admission_fails_closed() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_no_evidence",
        "idempotency_key": "idem_harness_no_evidence", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "analyze"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None

    class _NoEvidenceSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            del question
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({
                "type": "tool_execution_start",
                "toolCallId": "call-no-evidence",
                "toolName": "grid_powerflow_run",
            })
            return "ungrounded answer"

    result = HarnessAttemptRunner(
        service, HarnessPiClient(_NoEvidenceSession())
    ).run(claim)

    assert result.status == "failed"
    assert result.error_code == "capability_required"
    assert service.read_events("thr_harness", 0).events[-1].payload["error_code"] == (
        "capability_required"
    )


def test_application_admission_is_persisted_before_professional_completion() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_admit",
        "idempotency_key": "idem_harness_admit", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "analyze"},
    })

    class _AdmittedSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            del question
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({
                "type": "tool_result", "toolCallId": "call-admit",
                "toolName": "grid_powerflow_run", "ok": True,
                "evidence_refs": ["evidence:sha256:" + "c" * 64],
            })
            return "admitted answer"

        def admit_attempt(self, claim, answer, result_refs, evidence_refs, tool_events):
            assert claim.kind == "send_professional"
            assert answer == "admitted answer"
            assert result_refs == ()
            assert evidence_refs == ("evidence:sha256:" + "c" * 64,)
            assert tool_events
            return AdmittedAttemptAnswer(
                "validated answer", "authority_backed", "lineage_verified",
                evidence_refs=("evidence:sha256:" + "c" * 64,),
            )

    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    session = _AdmittedSession()
    result = HarnessAttemptRunner(service, HarnessPiClient(
        session, admission=session.admit_attempt,
    )).run(claim)

    assert result.status == "completed"
    terminal = service.read_events("thr_harness", 0).events[-1]
    assert terminal.payload["admission"] == {
        "mode": "authority_backed", "assurance": "lineage_verified",
    }
    assert terminal.payload["answer"] == "validated answer"


def test_professional_model_observation_admission_is_accepted_without_evidence() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_observation",
        "idempotency_key": "idem_harness_observation", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_auto", "expected_event_seq": 0,
        "payload": {"text": "IEEE-39 有哪些母线和线路?"},
    })

    class _ObservationSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            del question
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            for capability in ("context.open", "model.dataset.query"):
                callback({
                    "type": "tool_result", "toolCallId": capability,
                    "toolName": "grid_" + capability.replace(".", "_"),
                    "capability": capability, "ok": True,
                })
            return "IEEE-39 包含 39 条母线和 46 条线路。"

        def admit_attempt(self, claim, answer, result_refs, evidence_refs, tool_events):
            del claim, result_refs, evidence_refs, tool_events
            return AdmittedAttemptAnswer(
                answer, "offline_information", "deterministic_information",
                diagnostic_codes=("current_model_observation_verified",),
            )

    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    session = _ObservationSession()
    result = HarnessAttemptRunner(
        service, HarnessPiClient(session, admission=session.admit_attempt),
        turn_router=DefaultTurnRouter(decision_router=FakeDecisionRouter("professional")),
    ).run(claim)

    assert result.status == "completed"
    assert result.error_code is None


def test_normalizer_rejects_oversized_reference_instead_of_forging_a_shorter_identity():
    with pytest.raises(ValueError, match='identity'):
        normalize_runtime_event({'type': 'tool_result', 'evidence_refs': ['x' * 10000]}, runtime_mode='capstone')


@pytest.mark.parametrize('large', [False, True])
def test_application_admission_persists_bounded_result_projection(large, request) -> None:
    from capstone_agent.application_capacity import current_capacity, initialize_capacity
    previous = current_capacity()
    request.addfinalizer(lambda: initialize_capacity(previous))
    initialize_capacity({'event_bytes': 65536})
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_projection",
        "idempotency_key": "idem_harness_projection", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "analyze"},
    })
    result_ref = "result:sha256:" + "a" * 64
    evidence_ref = "evidence:sha256:" + "b" * 64
    projection = {
        "schema": "capstone-result-projection/1.0",
        "result_id": "powerflow_result_1", "result_ref": result_ref,
        "evidence_refs": [evidence_ref], "thread_id": "thr_harness",
        "run_id": "run_harness", "turn_id": "turn_harness_1",
        "attempt_id": "attempt_harness_1", "model_context_id": "ctx_ieee39",
        "model_id": "ieee39", "model_revision": "revision:sha256:" + "a" * 64,
        "source": {"capability_id": "analysis_powerflow_ac_run",
                    "domain_pack_id": "pandapower_static_analysis",
                    "implementation_family": "pandapower"},
        "status": "completed", "summary": [], "tables": [], "element_refs": [],
        "overlay": None,
    }
    if large:
        projection["tables"] = [{
            "table_id": "details", "title": "Details",
            "columns": [{"column_id": f"c{index}", "label": f"Column {index}"} for index in range(4)],
            "rows": [{"row_id": f"row:{index}", "cells": {f"c{column}": "测量" * 64
                     for column in range(4)}} for index in range(128)],
        }]

    class _ProjectionSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            del question
            callback = kwargs["on_semantic_event"]
            assert callable(callback)
            callback({
                "type": "tool_result", "toolCallId": "call-projection",
                "toolName": "grid_powerflow_run", "ok": True,
                "result_refs": [result_ref], "evidence_refs": [evidence_ref],
            })
            return "projected answer"

        def admit_attempt(self, claim, answer, result_refs, evidence_refs, tool_events):
            del tool_events
            assert answer == "projected answer"
            assert result_refs == (result_ref,)
            assert evidence_refs == (evidence_ref,)
            admitted_projection = dict(projection)
            admitted_projection["turn_id"] = claim.attempt.turn_id
            admitted_projection["attempt_id"] = claim.attempt.attempt_id
            return AdmittedAttemptAnswer(
                answer, "authority_backed", "lineage_verified",
                (result_ref,), (evidence_ref,), result_projections=(admitted_projection,),
            )

    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    session = _ProjectionSession()
    result = HarnessAttemptRunner(
        service, HarnessPiClient(session, admission=session.admit_attempt),
    ).run(claim)

    assert result.status == "completed"
    events = service.read_events("thr_harness", 0).events
    terminal = events[-1]
    if large:
        assert "result_projections" not in terminal.payload
        manifest = terminal.payload["result_projection_manifest"]
        pieces = [e.payload for e in events if e.event_type == "result_projection_part"]
        assert manifest == [{"result_id": projection["result_id"], "parts": len(pieces)}]
        restored = json.loads("".join(p["data"] for p in pieces))
        assert restored["tables"] == projection["tables"]
        assert all(len(json.dumps(e.to_document(), ensure_ascii=False).encode()) < 64 * 1024 for e in events)
    else:
        assert terminal.payload["result_projections"][0]["result_id"] == projection["result_id"]
    assert service.snapshot("thr_harness").result_projections[-1].to_document()["tables"] == projection["tables"]


def test_harness_pi_heartbeat_renews_attempt_lease() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_heartbeat",
        "idempotency_key": "idem_harness_heartbeat", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=1)
    assert claim is not None

    class _HeartbeatSession(_PiSession):
        def prompt_and_wait(self, question: str, **kwargs: object) -> str:
            callback = kwargs["on_heartbeat"]
            assert callable(callback)
            callback()
            return super().prompt_and_wait(question, **kwargs)

    result = HarnessAttemptRunner(
        service, HarnessPiClient(
            _HeartbeatSession(), admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
                answer, "limited", "limited",
            ),
        ), lease_seconds=30,
    ).run(claim)
    assert result.status == "completed"


def test_dense_heartbeats_do_not_renew_per_token_and_still_observe_cancellation(monkeypatch):
    import capstone_agent.harness as module
    now = [100.0]
    monkeypatch.setattr(module, 'monotonic', lambda: now[0], raising=False)
    service = _thread_service()
    service.submit_command({
        'schema': 'capstone-command/1', 'command_id': 'cmd_dense_heartbeat',
        'idempotency_key': 'idem_dense_heartbeat', 'thread_id': 'thr_harness',
        'run_id': 'run_harness', 'kind': 'send_ordinary', 'expected_event_seq': 0,
        'payload': {'text': 'hello'},
    })
    claim = service.claim_attempt('worker', lease_seconds=30)
    renew = service.renew_attempt
    reads = {'renew': 0, 'cancel': 0}
    cancelled = [False]
    def renew_counted(*args):
        reads['renew'] += 1
        return renew(*args)
    def cancel_counted(*args):
        reads['cancel'] += 1
        return cancelled[0]
    monkeypatch.setattr(service, 'renew_attempt', renew_counted)
    monkeypatch.setattr(service, 'cancel_requested', cancel_counted)
    class Session(_PiSession):
        def prompt_and_wait(self, question, **kwargs):
            before = dict(reads)
            for _ in range(1000):
                kwargs['on_heartbeat']()
            assert reads['renew'] == before['renew']
            assert reads['cancel'] - before['cancel'] <= 1
            cancelled[0] = True
            now[0] += .101
            kwargs['on_heartbeat']()
            raise AssertionError('Cancellation must stop the runtime')
    result = HarnessAttemptRunner(service, HarnessPiClient(Session())).run(claim)
    assert result.status == 'cancelled'


def test_professional_route_delivers_admitted_limited_answer() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_limited",
        "idempotency_key": "idem_harness_limited", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(
        service,
        HarnessPiClient(
            _PiSession(),
            admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
                answer, "limited", "limited",
            ),
        ),
        turn_router=DefaultTurnRouter(),
    ).run(claim)
    assert result.status == "completed"
    assert result.answer == "answer"
    terminal = service.read_events("thr_harness", 0).events[-1]
    assert terminal.payload["answer"] == "answer"
    assert terminal.payload["admission"] == {"mode": "limited", "assurance": "limited"}
    assert terminal.payload["result_refs"] == terminal.payload["evidence_refs"] == []


def test_explicit_professional_route_cannot_be_downgraded_by_classifier() -> None:
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_harness_explicit",
        "idempotency_key": "idem_harness_explicit", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_professional", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    assert claim is not None
    result = HarnessAttemptRunner(
        service,
        HarnessPiClient(
            _PiSession(),
            admission=lambda _claim, answer, _results, _evidence, _events: AdmittedAttemptAnswer(
                answer, "limited", "limited",
            ),
        ),
        turn_router=DefaultTurnRouter(decision_router=FakeDecisionRouter("ordinary")),
    ).run(claim)
    assert result.status == "completed"
    events = service.read_events("thr_harness", 0).events
    selected = next(event for event in events if event.event_type == "turn_route_selected")
    assert selected.payload["route"] == "professional"
    assert events[-1].payload["admission"]["mode"] == "limited"


def test_terminal_write_failure_records_stage_and_keeps_published_artifact(monkeypatch, caplog):
    service = _thread_service()
    service.submit_command({
        "schema": "capstone-command/1", "command_id": "cmd_terminal_fault",
        "idempotency_key": "idem_terminal_fault", "thread_id": "thr_harness",
        "run_id": "run_harness", "kind": "send_ordinary", "expected_event_seq": 0,
        "payload": {"text": "hello"},
    })
    claim = service.claim_attempt("worker", lease_seconds=30)
    service.append_runtime_event(claim, event_type="native_artifact_published",
        payload={"artifact": {"artifact_id": "published_report", "file_name": "report.md"}})

    def fail_write(*args, **kwargs):
        assert kwargs["phase"] == "completed", kwargs["payload"]
        raise OSError("private connection details")

    monkeypatch.setattr(service, "finish_attempt", fail_write)
    runtime = HarnessPiClient(_PiSession(), admission=lambda _claim, answer, *_:
        AdmittedAttemptAnswer(answer, "limited", "limited"))
    with pytest.raises(OSError):
        HarnessAttemptRunner(service, runtime).run(claim)

    assert 'stage=terminal_write' in caplog.text
    assert 'private connection details' not in caplog.text
    assert any(event.event_type == 'native_artifact_published' for event in service._events)
    diagnostic = next(event for event in service._events
                      if event.event_type == 'attempt_settlement_diagnostic')
    assert diagnostic.payload['error_code'] == 'terminal_write_failed'
    assert diagnostic.attempt_id == claim.attempt.attempt_id
    assert service.interrupt_expired_attempts() == 0
    service.append_runtime_event(claim, event_type='attempt_worker_diagnostic',
        payload={'stage': 'worker_execution'}, visibility='diagnostic')
    assert service.interrupt_expired_attempts() == 1
    public = next(event for event in service._events if event.event_type == 'attempt_interrupted')
    assert public.payload['stage'] == 'terminal_write'
    assert public.payload['error_code'] == 'terminal_write_failed'


def test_harness_corrects_unambiguous_table_row_breaks_after_admission():
    from capstone_agent.answer_correction import presentation_rule_bundle
    from capstone_agent.harness_validation import Decision, Rule, RuleBundle

    service = _thread_service()
    service.submit_command({
        'schema': 'capstone-command/1', 'command_id': 'cmd_table_lint',
        'idempotency_key': 'idem_table_lint', 'thread_id': 'thr_harness',
        'run_id': 'run_harness', 'kind': 'send_ordinary', 'expected_event_seq': 0,
        'payload': {'text': 'show ranking'},
    })
    claim = service.claim_attempt('worker', lease_seconds=30)
    assert claim is not None
    malformed = '| Bus | Voltage |\n| --- | --- |\n| 2 | 1.01 |n| 3 | 1.0177 |n| 4 | 1.0195 |'
    expected = malformed.replace('|n|', '|\n|')
    code = '\n\n```markdown\n' + malformed + '\n```'
    class TableRuntime(_ProtocolRuntime):
        def prompt(self, question, **kwargs):
            return malformed + code

    observed = []

    def check_rows(answer):
        observed.append(answer)
        return Decision.accepted(answer)

    builtin = presentation_rule_bundle()
    bundle = RuleBundle(2, 'test-version', (
        Rule('test.finding', 1, lambda answer: Decision.rejected(answer, 'test_missing_item')),
        *builtin.rules,
        Rule('test.table_delivery', 1, check_rows),
    ))
    result = HarnessAttemptRunner(service, TableRuntime(), presentation_bundle=bundle).run(claim)
    assert result.status == 'completed'
    assert result.answer == expected + code
    assert observed == [expected + code]
    records = service.read_events('thr_harness', 0).events
    assert records[-1].payload['answer'] == expected + code
