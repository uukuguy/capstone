"""Capstone-aware boundary over replaceable agent runtime clients.

The public Thread protocol never receives native Pi or DSH frames directly.
This module keeps the runtime seam small: a selected runtime emits bounded,
typed events and returns one answer; Harness/Thread persistence can attach
identities and event sequence numbers around that seam.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json
import logging
from time import monotonic
from typing import Protocol, cast

from .answer_correction import presentation_rule_bundle
from .harness_validation import RuleBundle, RuleObservation, archive_rule_input
from .result_table_checks import result_table_rule_bundle
from .attempt_lease import AttemptLeaseRenewal
from .reference_limits import ReferenceCapacityExceeded
from .application_capacity import CapacityExceeded, limits, require_capacity, current_capacity
from .progress import project_tool_failure
from .thread_service import AttemptClaim, ThreadExecutionService, _terminal_result_projections
from .failure_delivery import (
    NATIVE_FAILURE_REASONS,
    format_failure_reply,
    native_transport_summary,
    recorded_failure_summary,
    retained_result_summary,
)
from .execution_stages import ExecutionStages, preparation_seconds
from .thread_network import (
    ThreadNetworkProjectionProvider,
    ThreadNetworkRuntimeObserver,
    NetworkProjectionUnavailable,
    normalize_thread_network_projection,
)
from .turn_router import DecisionUnavailable, DefaultTurnRouter, TurnPlan, TurnRouter, routing_input_for_claim


RuntimeEventSink = Callable[[dict[str, object]], None]
AttemptAdmission = Callable[
    [AttemptClaim, str, tuple[str, ...], tuple[str, ...], tuple[Mapping[str, object], ...]],
    "AdmittedAttemptAnswer",
]


@dataclass(frozen=True, slots=True)
class AdmittedAttemptAnswer:
    """Trusted application decision over references verified by their owners."""

    answer: str
    mode: str
    assurance: str
    result_refs: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    diagnostic_codes: tuple[str, ...] = ()
    result_projections: tuple[Mapping[str, object], ...] = ()
    authority_references: tuple[Mapping[str, object], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.answer, str) or not self.answer.strip():
            raise ValueError("admitted answer is invalid")
        require_capacity('answer_bytes', len(self.answer.encode('utf-8')), phase='answer_admission')
        if (self.mode, self.assurance) not in {
            ("authority_backed", "lineage_verified"),
            ("offline_information", "deterministic_information"),
            ("offline_information", "guide_access_verified"),
            ("offline_information", "general_knowledge"),
            ("limited", "limited"),
        }:
            raise ValueError("answer admission assurance is invalid")
        for name in ("result_refs", "evidence_refs"):
            refs = getattr(self, name)
            if isinstance(refs, tuple):
                require_capacity('context_references', len(refs), phase='answer_admission')
            if not isinstance(refs, tuple) or any(
                not isinstance(ref, str) or not ref or len(ref) > 512 for ref in refs
            ) or len(set(refs)) != len(refs):
                raise ValueError("admitted references are invalid")
        if isinstance(self.diagnostic_codes, tuple):
            require_capacity('context_references', len(self.diagnostic_codes), phase='answer_admission')
        if not isinstance(self.diagnostic_codes, tuple) or any(
            not isinstance(code, str) or not code or len(code) > 256
            for code in self.diagnostic_codes
        ) or len(set(self.diagnostic_codes)) != len(self.diagnostic_codes):
            raise ValueError("admission diagnostic codes are invalid")
        if isinstance(self.result_projections, tuple):
            require_capacity('ui_result_projection_count', len(self.result_projections), phase='answer_admission')
        if (
            not isinstance(self.result_projections, tuple)
            or any(not isinstance(item, Mapping) for item in self.result_projections)
        ):
            raise ValueError("admitted result projections are invalid")
        try:
            encoded_projections = json.dumps(
                [dict(item) for item in self.result_projections],
                ensure_ascii=False, allow_nan=False, sort_keys=True,
            ).encode("utf-8")
        except (TypeError, ValueError):
            raise ValueError("admitted result projections are not JSON") from None
        require_capacity('product_bytes', len(encoded_projections), phase='answer_admission')
        if self.mode == "authority_backed" and not self.evidence_refs:
            raise ValueError("authority-backed admission requires evidence")
        if self.mode == "offline_information" and (self.result_refs or self.evidence_refs):
            raise ValueError("offline admission must not create run evidence")
        if self.authority_references:
            from .structural_context import checked_authority_references
            require_capacity('context_references', len(self.authority_references), phase='answer_admission')
            for value in self.authority_references:
                receipt = checked_authority_references(value)
                if (not set(receipt['result_refs']).issubset(self.result_refs)
                        or not set(receipt['evidence_refs']).issubset(self.evidence_refs)):
                    raise ValueError('authority receipt is outside the answer admission')


@dataclass(frozen=True, slots=True)
class AdmittedPartialGoalAnswer(AdmittedAttemptAnswer):
    """Trusted scheduler receipt: general work finished; business never started."""

    completed_general_goal_ids: tuple[str, ...] = ()
    unexecuted_business_goal_ids: tuple[str, ...] = ()

    def __post_init__(self):
        super(AdmittedPartialGoalAnswer, self).__post_init__()
        if (self.mode != 'limited' or self.result_refs or self.evidence_refs
            or not self.completed_general_goal_ids or not self.unexecuted_business_goal_ids
            or any(not isinstance(identity, str) or not identity for identity in
                   (*self.completed_general_goal_ids, *self.unexecuted_business_goal_ids))):
            raise ValueError('partial goal admission is invalid')


class HarnessRuntimeUnavailable(RuntimeError):
    """The requested replaceable runtime is not installed or enabled."""


class HarnessRuntimeConfigurationError(RuntimeError):
    """Application runtime settings are invalid; prepared model resources remain valid."""


def terminal_payload_for_admission(admission: AdmittedAttemptAnswer, *, answer: str | None = None) -> dict[str, object]:
    """One payload projection shared by answer rendering and Thread persistence."""
    assurance: dict[str, object] = {'mode': admission.mode, 'assurance': admission.assurance}
    if admission.diagnostic_codes:
        assurance['diagnostic_codes'] = list(admission.diagnostic_codes)
    payload: dict[str, object] = {'answer': admission.answer if answer is None else answer,
        'result_refs': list(admission.result_refs), 'evidence_refs': list(admission.evidence_refs),
        'admission': assurance}
    if admission.result_projections:
        payload['result_projections'] = [dict(item) for item in admission.result_projections]
    if admission.authority_references:
        payload['authority_references'] = [dict(item) for item in admission.authority_references]
    return payload


def _apply_product_gate(gate, terminal_payload, admission):
    """Publish the host's delivery verdict without revisiting the model."""
    if isinstance(gate, Mapping):
        gate_status = gate.get('status')
        if gate_status == 'limited':
            code = str(gate.get('limitation_code') or 'missing_required_primary_table')
            message = gate.get('limitation_message')
            terminal_payload['delivery_status'] = 'limited'
            terminal_payload.setdefault('limitation_code', code)
            limitations = list(terminal_payload.get('delivery_limitations') or [])
            entry = message if isinstance(message, str) and message else code
            if entry not in limitations:
                limitations.append(entry)
            terminal_payload['delivery_limitations'] = limitations
            if admission is None:
                admission = {'mode': 'limited', 'assurance': 'limited', 'diagnostic_codes': [code]}
            else:
                admission = dict(admission)
                admission['mode'] = 'limited'
                admission['assurance'] = 'limited'
                codes = list(admission.get('diagnostic_codes') or [])
                if code not in codes:
                    codes.append(code)
                admission['diagnostic_codes'] = codes
            fulfillment_doc = terminal_payload.get('work_fulfillment')
            if isinstance(fulfillment_doc, Mapping) and fulfillment_doc.get('outcome') in ('complete', 'reported'):
                terminal_payload['work_fulfillment'] = {
                    **dict(fulfillment_doc),
                    'outcome': 'limited',
                    'gap_count': max(1, int(fulfillment_doc.get('gap_count') or 0)),
                }
        elif gate_status == 'completed':
            reuse_refs = gate.get('verified_prior_reuse_refs')
            if isinstance(reuse_refs, list) and reuse_refs:
                from .product_delivery_gate import _is_valid_prior_reuse_ref
                valid_reuse_refs = [
                    dict(item) for item in reuse_refs
                    if _is_valid_prior_reuse_ref(item)
                ]
                if valid_reuse_refs:
                    terminal_payload['verified_prior_reuse_refs'] = valid_reuse_refs
                    terminal_payload['reuse_verified_product'] = {
                        **valid_reuse_refs[0],
                        'verified': True,
                    }
        if gate.get('requires_table_delivery'):
            terminal_payload['requires_table_delivery'] = True
        if gate.get('claims_file_delivery'):
            terminal_payload['claims_file_delivery'] = True
    return admission


def _terminal_projection(runtime, candidate, answer, admitted_answer, presented_answer, recovery_attempted,
                         result_refs, evidence_refs, result_projections):
    """Bind presentation, verified references and delivery before committing the terminal event."""
    from .answer_layout import checked_reader_payload
    admission: dict[str, object] | None = None if candidate is None else {
        "mode": candidate.mode, "assurance": candidate.assurance,
    }
    if candidate is not None and candidate.diagnostic_codes:
        if admission is None:
            raise _AttemptAdmissionError("answer_admission_invalid")
        admission["diagnostic_codes"] = list(candidate.diagnostic_codes)
    terminal_payload: dict[str, object] = {
        "answer": admitted_answer,
        "result_refs": list(result_refs),
        "evidence_refs": list(evidence_refs),
    }
    if result_projections:
        terminal_payload["result_projections"] = [dict(item) for item in result_projections]
    if candidate is not None:
        terminal_payload = terminal_payload_for_admission(candidate)
    terminal_payload.update(_core_summary_payload(runtime, answer, admitted_answer, recovery_attempted))
    task_report = getattr(runtime, 'task_state_report', None)
    if task_report is not None and not recovery_attempted and task_report[0] == answer == admitted_answer:
        terminal_payload['task_state_report'] = task_report[1]
    fulfillment = getattr(runtime, 'work_fulfillment', None)
    if fulfillment is not None and not recovery_attempted and fulfillment[0] == answer == admitted_answer:
        terminal_payload['work_fulfillment'] = fulfillment[1]
        application = getattr(runtime, 'work_application', None)
        if application is not None:
            terminal_payload['work_application'] = application
    # The native executor, non-native adapters, persisted history and recovery
    # share a decoder. Never replace an intact sealed envelope with a notice
    # before the reader has had a chance to validate its explicit body.
    terminal_payload["answer"] = presented_answer
    if getattr(runtime, '_presentation_blocked', False):
        terminal_payload["limitation_code"] = "reader_answer_unconfirmed"
    if admission is not None:
        terminal_payload["admission"] = admission
    terminal_payload = checked_reader_payload(terminal_payload, terminal=True)
    admission = terminal_payload.get("admission")
    admitted_answer = terminal_payload["answer"]
    gate = getattr(runtime, 'product_delivery_gate', None)
    admission = _apply_product_gate(gate, terminal_payload, admission)
    if admission is not None:
        terminal_payload["admission"] = admission
    # The optional summary is appended after the child has sized its reply.
    # Count escaped UTF-8 bytes, reserving all mandatory references and facts.
    if ('answer_core_summary' in terminal_payload and
            len(json.dumps(terminal_payload, ensure_ascii=False, allow_nan=False, sort_keys=True).encode())
            > limits.delegation_reply_bytes):
        terminal_payload.pop('answer_core_summary')
    return terminal_payload, admitted_answer, admission


def _core_summary_payload(runtime: object, answer: str, admitted_answer: str, recovery_attempted: bool) -> dict[str, object]:
    from .answer_layout import extract_core_summary, reader_text

    if getattr(runtime, '_presentation_blocked', False) or not reader_text(admitted_answer):
        return {}
    extra: dict[str, object] = {}
    view_bundle = getattr(runtime, 'answer_view_bundle', None)
    if view_bundle is not None and not recovery_attempted and view_bundle[0] == answer == admitted_answer:
        extra['answer_view'] = view_bundle[1]
    bundle = getattr(runtime, 'answer_core_bundle', None)
    if bundle is not None and not recovery_attempted and bundle[0] == answer == admitted_answer:
        return {**extra, 'answer_core_summary': bundle[1]} if reader_text(bundle[1]) else extra
    if getattr(runtime, 'work_fulfillment', None) is not None:
        # Verified work deliveries never invoke a second LLM summarizer, but long
        # Markdown replies still receive a deterministic verbatim core summary.
        extracted = extract_core_summary(admitted_answer)
        if extracted is not None:
            return {**extra, 'answer_core_summary': extracted}
        return extra
    summarize = getattr(runtime, 'summarize_answer', None)
    if callable(summarize):
        summary = summarize(admitted_answer)
        if isinstance(summary, str) and 0 < len(summary) <= 480 and reader_text(summary):
            return {**extra, 'answer_core_summary': summary}
    extracted = extract_core_summary(admitted_answer)
    if extracted is not None:
        return {**extra, 'answer_core_summary': extracted}
    return extra


@dataclass(frozen=True, slots=True)
class HarnessAttemptResult:
    status: str
    answer: str | None
    error_code: str | None
    result_refs: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    admission: Mapping[str, object] | None = None


class PiPromptSession(Protocol):
    def start(self) -> None: ...

    def prompt_and_wait(
        self,
        question: str,
        *,
        on_semantic_event: Callable[[Mapping[str, object]], None],
        correlation_id: str | None,
        on_heartbeat: Callable[[], None],
    ) -> str: ...

    def stop(self) -> None: ...


class HarnessRuntime(Protocol):
    def start(self) -> None: ...

    def prompt(
        self, question: str, *, on_event: RuntimeEventSink,
        correlation_id: str | None = None,
        on_heartbeat: Callable[[], None] | None = None,
    ) -> str: ...

    def stop(self) -> None: ...


RuntimeFactory = Callable[[AttemptClaim], HarnessRuntime]


class HarnessRuntimeRegistry:
    """Application-owned registry for exact Harness runtime factories."""

    def __init__(
        self, factories: Mapping[str, RuntimeFactory] | None = None,
    ) -> None:
        self._factories: dict[str, RuntimeFactory] = {}
        if factories is not None:
            if not isinstance(factories, Mapping):
                raise TypeError("runtime factories must be a mapping")
            for runtime_name, factory in factories.items():
                self.register(runtime_name, factory)

    def register(self, runtime_name: str, factory: RuntimeFactory) -> None:
        if not isinstance(runtime_name, str) or not runtime_name.strip():
            raise ValueError("runtime name is invalid")
        if not callable(factory):
            raise TypeError("runtime factory is invalid")
        if runtime_name in self._factories:
            raise ValueError(f"duplicate runtime: {runtime_name}")
        self._factories[runtime_name] = factory

    def resolve(self, runtime_name: str) -> RuntimeFactory:
        if not isinstance(runtime_name, str) or not runtime_name.strip():
            raise ValueError("runtime name is invalid")
        try:
            return self._factories[runtime_name]
        except KeyError:
            raise KeyError(f"runtime is not registered: {runtime_name}") from None


_EVENT_TYPES = {
    "runtime_action": ("runtime_action", "public"),
    "research_step_resumed": ("research_step_resumed", "public"),
    "research_state": ("research_state_updated", "public"),
    "text_delta": ("assistant_process_delta", "diagnostic"),
    "assistant_process_delta": ("assistant_process_delta", "diagnostic"),
    "assistant_thinking_delta": ("assistant_thinking_delta", "public"),
    "message_update": ("assistant_process_update", "diagnostic"),
    "message_end": ("assistant_process_end", "diagnostic"),
    "tool_execution_start": ("tool_started", "public"),
    "tool_execution_end": ("tool_completed", "public"),
    "tool_result": ("tool_completed", "public"),
    "agent_end": ("runtime_completed", "public"),
    "application_turn_completed": ("runtime_completed", "public"),
    "auto_retry_start": ("runtime_retry_started", "diagnostic"),
    "auto_retry_end": ("runtime_retry_completed", "diagnostic"),
    "prompt_ack": ("runtime_prompt_ack", "diagnostic"),
    "response": ("runtime_response", "diagnostic"),
}


def normalize_runtime_event(
    event: Mapping[str, object], *, runtime_mode: str,
) -> dict[str, object]:
    """Map one native runtime event to a bounded Harness event document."""

    native_type = event.get("type")
    if not isinstance(native_type, str) or not native_type:
        native_type = "unknown"
    event_type, visibility = _EVENT_TYPES.get(native_type, ("runtime_event", "diagnostic"))
    payload: dict[str, object]
    if event_type == "runtime_action":
        payload = {key: event[key] for key in ("phase", "response_kind") if isinstance(event.get(key), str)}
        if 'task_id' in event:
            task_id = event['task_id']
            if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
                raise ValueError('runtime task identity is invalid')
            payload['task_id'] = task_id
        if event.get('phase') == 'response_completed' and isinstance(event.get('response_intent'), str):
            from .progress import public_response_intent
            intent = public_response_intent('// ' + str(event['response_intent']))
            if intent:
                payload['response_intent'] = intent
        usage = event.get('usage')
        if event.get('phase') == 'response_completed' and isinstance(usage, Mapping):
            counts = {key: usage[key] for key in ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')
                      if type(usage.get(key)) is int and 0 <= usage[key] <= 100_000_000}
            if counts:
                payload['usage'] = counts
        retry_attempt = event.get('retry_attempt')
        if type(retry_attempt) is int and 1 <= retry_attempt <= 16:
            if event.get('phase') == 'retry_started':
                maximum, delay = event.get('retry_maximum'), event.get('retry_delay_ms')
                if (type(maximum) is int and retry_attempt <= maximum <= 16
                    and isinstance(delay, (int, float)) and not isinstance(delay, bool) and 0 <= delay <= 3_600_000):
                    payload.update(retry_attempt=retry_attempt, retry_maximum=maximum, retry_delay_ms=delay)
            elif event.get('phase') == 'retry_completed':
                payload['retry_attempt'] = retry_attempt
                if type(event.get('retry_success')) is bool:
                    payload['retry_success'] = event['retry_success']
        if event.get('error_code') in {'model_context_limit', 'model_rate_limit', 'model_authentication',
                                      'model_transport', 'model_read_timeout', 'model_connection_failed',
                                      'model_stream_aborted', 'model_output_invalid', 'model_output_rejected',
                                      'model_turn_incomplete'}:
            payload['error_code'] = event['error_code']
        error_status = event.get('error_status')
        if isinstance(error_status, int) and 400 <= error_status <= 599:
            payload['error_status'] = error_status
        step = event.get("task_step")
        if isinstance(step, Mapping):
            payload["task_step"] = dict(step)
    elif event_type == "research_step_resumed":
        budget = event.get("budget_seconds")
        if event.get("reason") != "model_step_budget" or isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget <= max(limits.execution_seconds, limits.research_execution_seconds):
            raise ValueError("invalid research step budget event")
        payload = {"reason": "model_step_budget", "budget_seconds": budget}
    elif event_type == "research_state_updated":
        from .thread_protocol import ModelContextSnapshot
        from .enterprise_context import TaskContext
        identity, goal, revision = event.get("research_id"), event.get("goal"), event.get("research_revision")
        if (not isinstance(identity, str) or not 0 < len(identity) <= 128
            or not isinstance(goal, str) or not 0 < len(goal) <= limits.input_text_chars
            or type(revision) is not int or revision < 1):
            raise ValueError("invalid research projection")
        payload = {"research_id": identity, "research_revision": revision, "goal": goal}
        if "task_context" in event:
            if "baseline_model_context" in event:
                raise ValueError("research projection mixes work and legacy contexts")
            task_context = TaskContext.from_document(event["task_context"])
            if task_context.binding.research_id != identity:
                raise ValueError("work research identity does not match projection")
            payload["task_context"] = task_context.to_document()
        else:
            context = ModelContextSnapshot.from_document(event.get("baseline_model_context"))
            payload["baseline_model_context"] = context.to_document()
        if "research_snapshot" in event:
            from capability_agent.application.research_models import ResearchState
            state = ResearchState.model_validate(event["research_snapshot"])
            if state.research_id != identity or state.revision != revision or state.goal != goal:
                raise ValueError("research snapshot identity does not match projection")
            payload["research_snapshot"] = state.model_dump(mode="json")
            if "current_note_ids" in event:
                note_ids = event["current_note_ids"]
                if (not isinstance(note_ids, list) or len(note_ids) > limits.research_note_count
                    or any(not isinstance(note_id, str) for note_id in note_ids)
                    or len(set(note_ids)) != len(note_ids)
                    or not set(note_ids).issubset({note.note_id for note in state.notes})):
                    raise ValueError("invalid current research note identities")
                payload["current_note_ids"] = note_ids
    elif event_type == "assistant_thinking_delta":
        text = event.get('text')
        if not isinstance(text, str) or not text or len(text) > 4096:
            raise ValueError('thinking delta must contain bounded display text')
        require_capacity('event_bytes', len(text.encode('utf-8')), phase='thinking_delta')
        payload = {'text': text}
        if 'task_id' in event:
            task_id = event['task_id']
            if not isinstance(task_id, str):
                raise ValueError('thinking task identity is invalid')
            payload['task_id'] = _identity_text(task_id, 256)
    elif event_type == "assistant_process_delta":
        text = event.get("text")
        if isinstance(text, str):
            require_capacity('tool_observation_bytes', len(text.encode('utf-8')), phase='process_delta')
        payload = {'text': text} if isinstance(text, str) else {}
    elif event_type in {"tool_started", "tool_completed"}:
        payload = _tool_payload(event)
    elif event_type == "runtime_event":
        payload = {"native_type": native_type}
    else:
        payload = _small_runtime_payload(event)
    sequence = event.get("trace_sequence")
    correlation = event.get("trace_correlation_id")
    if event_type != 'assistant_thinking_delta' and type(sequence) is int and sequence > 0 and isinstance(correlation, str) and 0 < len(correlation) <= 128:
        payload["trace_sequence"] = sequence
        payload["trace_correlation_id"] = correlation
    return {
        "event_type": event_type,
        "runtime_mode": runtime_mode,
        "visibility": visibility,
        "payload": payload,
    }


def _identity_text(value: str, maximum: int = 512) -> str:
    if not value or len(value) > maximum or any(ord(char) < 32 for char in value):
        raise ValueError('runtime identity is invalid')
    return value


def _tool_payload(event: Mapping[str, object]) -> dict[str, object]:
    payload: dict[str, object] = {}
    # These annotations are added by the application's Attempt-scoped tracker.
    for key in ("task_step", "task_step_id", "task_step_number", "step_tool_number", "task_step_error", "runtime_step_tracking"):
        if key in event:
            payload[key] = event[key]
    for source, target in (
        ("toolCallId", "tool_call_id"), ("tool_call_id", "tool_call_id"),
        ("toolName", "tool_name"), ("tool_name", "tool_name"),
    ):
        value = event.get(source)
        if isinstance(value, str) and value and target not in payload:
            payload[target] = _identity_text(value, 256)
    details = _tool_details(event)
    # Parameters come from the validated semantic-tool receipt, not native args
    # or model process messages. Do not expose general executor arguments.
    parameters = details.get("request_parameters")
    if isinstance(parameters, Mapping) and isinstance(details.get("capability"), str):
        payload["request_parameters"] = dict(parameters)
    ok = event.get("ok", details.get("ok"))
    if isinstance(ok, bool):
        payload["ok"] = ok
    if ok is False:
        failure = project_tool_failure(event.get("error", details.get("error")))
        if failure:
            payload["failure"] = failure
    for source, target in (
        ("capability", "capability"),
        ("projector_id", "projector_id"),
        ("result_kind", "result_kind"),
    ):
        value = event.get(source, details.get(source))
        if isinstance(value, str) and value:
            payload[target] = _identity_text(value)
    capability_key = event.get("capability_key", details.get("capability_key"))
    if isinstance(capability_key, Mapping):
        for source, target in (
            ("binding_id", "binding_id"), ("bindingId", "binding_id"),
            ("capability_id", "capability_id"), ("capabilityId", "capability_id"),
        ):
            value = capability_key.get(source)
            if isinstance(value, str) and value and target not in payload:
                payload[target] = _identity_text(value, 256)
    refs = event.get("evidence_refs", details.get("evidence_refs"))
    if isinstance(refs, (list, tuple)):
        bounded = [_identity_text(ref) for ref in refs if isinstance(ref, str) and ref]
        if bounded:
            payload["evidence_refs"] = bounded
    result_refs = event.get("result_refs", details.get("result_refs"))
    if isinstance(result_refs, (list, tuple)):
        bounded_results = [
            _identity_text(ref) for ref in result_refs if isinstance(ref, str) and ref
        ]
        if bounded_results:
            payload["result_refs"] = bounded_results
    result_ref = event.get("result_ref", details.get("result_ref"))
    if isinstance(result_ref, str) and result_ref and "result_refs" not in payload:
        payload["result_refs"] = [_identity_text(result_ref)]
    # Native Pi tools retain authority output in details.result. Preserve only
    # bounded references and identity, never the raw authority document.
    result = details.get("result")
    if ok is True and payload.get("capability") == "agent_task_progress":
        from capability_agent.application.research_models import TaskProgress
        _precheck_task_progress(result)
        try:
            progress = TaskProgress.model_validate(result)
        except ValueError:
            payload["ok"] = False
            payload["failure"] = {"code": "invalid_task_progress", "phase": "validate",
                "message": "Task progress could not be read. The tool record is retained."}
        else:
            payload["task_progress"] = progress.model_dump(mode="json", exclude_none=True)
        if isinstance(event.get("task_step_error"), str):
            payload["ok"] = False
            payload["failure"] = {"code": "task_step_transition_not_applied", "phase": "validate",
                "message": "步骤状态未更新，已有步骤和执行记录已保留。"}
        return payload
    if ok is True and isinstance(result, Mapping):
        # Dataset identities are observation sources, not calculation evidence.
        # Read only declared descriptor fields, never references inside rows.
        dataset_sources = [result.get("dataset_ref")]
        descriptors = result.get("datasets")
        if isinstance(descriptors, (list, tuple)):
            dataset_sources.extend(item.get("dataset_ref") for item in descriptors if isinstance(item, Mapping))
        dataset_refs = list(dict.fromkeys(ref for ref in dataset_sources
            if isinstance(ref, str) and ref.startswith("dataset:") and len(ref) <= 256))
        if dataset_refs:
            payload["dataset_refs"] = dataset_refs
        nested_refs = result.get("result_refs", ())
        raw_references = payload.get("result_refs")
        references = [ref for ref in raw_references if isinstance(ref, str)] if isinstance(raw_references, list) else []
        if isinstance(nested_refs, (list, tuple)):
            references.extend(ref for ref in nested_refs if isinstance(ref, str) and ref)
        if isinstance(result.get("result_ref"), str):
            references.append(result["result_ref"])
        if references:
            payload["result_refs"] = list(dict.fromkeys(_identity_text(ref) for ref in references))
        for identity in (event, details, result):
            for source, target in (
                ("context_ref", "context_ref"), ("model_ref", "model_ref"),
                ("revision_ref", "model_revision"), ("model_revision", "model_revision"),
                ("model_id", "model_id"), ("model", "model_id"),
            ):
                if source not in identity:
                    continue
                value = identity[source]
                if not isinstance(value, str) or not 0 < len(value) <= 512:
                    raise ValueError("tool model identity is invalid")
                if target in payload and payload[target] != value:
                    raise ValueError("tool model identity is conflicting")
                payload[target] = value
    return payload


def _tool_details(event: Mapping[str, object]) -> Mapping[str, object]:
    if event.get("event") == "tool_result" and isinstance(event.get("capability"), str):
        # RPC canonicalization has already unwrapped native tool details.
        return event
    result = event.get("result")
    if isinstance(result, Mapping):
        details = result.get("details")
        if isinstance(details, Mapping):
            return details
    if event.get("type") == "tool_result" and isinstance(event.get("capability"), str):
        return event
    details = event.get("details")
    return details if isinstance(details, Mapping) else {}


def _small_runtime_payload(event: Mapping[str, object]) -> dict[str, object]:
    allowed = {
        "command": str, "success": bool, "ok": bool, "attempt": int,
        "maxAttempts": int, "delayMs": int, "stop_status": str,
    }
    return {
        key: value
        for key, expected in allowed.items()
        if isinstance((value := event.get(key)), expected)
    }


class HarnessPiClient:
    """Adapt an injected Pi-compatible session to the Harness event seam."""

    runtime_name = "pi"

    def bind_attempt_guard(self, check: Callable[[], bool],
                           terminal_phase: Callable[[str], str | None] | None = None) -> None:
        bind = getattr(self._session, "bind_attempt_guard", None)
        if callable(bind):
            bind(check, terminal_phase)

    def __init__(
        self,
        session: PiPromptSession,
        *,
        runtime_mode: str = "capstone",
        admission: AttemptAdmission | None = None,
        network_projection_provider: ThreadNetworkProjectionProvider | None = None,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        if runtime_mode not in {"capstone", "pi_reference"}:
            raise ValueError("Pi runtime mode is invalid")
        self._session = session
        self._on_stop = on_stop
        self.runtime_mode = runtime_mode
        self._admission = admission
        if network_projection_provider is not None and not isinstance(
            network_projection_provider, ThreadNetworkProjectionProvider,
        ):
            raise TypeError("network projection provider is invalid")
        self._network_projection_provider = network_projection_provider
        self.network_projection_failure_code = "projection_unavailable"

    @property
    def network_projection_enabled(self) -> bool:
        return self._network_projection_provider is not None

    def network_projection(
        self,
        claim: AttemptClaim,
        result_refs: tuple[str, ...],
        evidence_refs: tuple[str, ...],
        tool_events: tuple[Mapping[str, object], ...],
    ) -> dict[str, object] | None:
        provider = self._network_projection_provider
        self.network_projection_failure_code = "projection_unavailable"
        if provider is None:
            return None
        try:
            value = provider.project(claim, result_refs, evidence_refs, tool_events)
        except NetworkProjectionUnavailable as error:
            self.network_projection_failure_code = error.code
            return None
        except Exception as error:
            from .native_failure_origin import native_failure_origin
            logging.getLogger(__name__).warning('Network projection failed; exception_type=%s; origin=%s',
                type(error).__name__, native_failure_origin(error))
            self.network_projection_failure_code = "projection_source_unavailable"
            return None
        normalized = normalize_thread_network_projection(
            value, claim, (*result_refs, *evidence_refs),
        )
        if normalized is None:
            self.network_projection_failure_code = "projection_invalid"
        return normalized

    def admit_attempt(
        self,
        claim: AttemptClaim,
        answer: str,
        result_refs: tuple[str, ...],
        evidence_refs: tuple[str, ...],
        tool_events: tuple[Mapping[str, object], ...],
    ) -> AdmittedAttemptAnswer | None:
        if self._admission is None:
            return None
        return self._admission(
            claim, answer, result_refs, evidence_refs, tool_events,
        )

    def start(self) -> None:
        self._session.start()

    def recover_after_failure(
        self, feedback: Mapping[str, object], *, on_event: RuntimeEventSink,
        correlation_id: str, on_heartbeat: Callable[[], None],
    ) -> str:
        recover = getattr(self._session, "recover_after_failure", None)
        if not callable(recover):
            raise HarnessRuntimeUnavailable("runtime recovery is unavailable")

        def emit(native: Mapping[str, object]) -> None:
            if isinstance(self._network_projection_provider, ThreadNetworkRuntimeObserver):
                self._network_projection_provider.observe_runtime_event(native)
            on_event(normalize_runtime_event(native, runtime_mode=self.runtime_mode))

        answer = recover(feedback, on_semantic_event=emit,
                         correlation_id=correlation_id, on_heartbeat=on_heartbeat)
        if not isinstance(answer, str):
            raise TypeError("recovery answer is invalid")
        return answer

    @property
    def recovery_available(self) -> bool:
        return callable(getattr(self._session, "recover_after_failure", None))

    def prompt(
        self, question: str, *, on_event: RuntimeEventSink,
        correlation_id: str | None = None,
        on_heartbeat: Callable[[], None] | None = None,
    ) -> str:
        def emit(native: Mapping[str, object]) -> None:
            if isinstance(self._network_projection_provider, ThreadNetworkRuntimeObserver):
                self._network_projection_provider.observe_runtime_event(native)
            on_event(normalize_runtime_event(native, runtime_mode=self.runtime_mode))

        return self._session.prompt_and_wait(
            question,
            on_semantic_event=emit,
            correlation_id=correlation_id,
            on_heartbeat=on_heartbeat or (lambda: None),
        )

    def stop(self) -> None:
        callback, self._on_stop = self._on_stop, None
        try:
            self._session.stop()
        finally:
            if callback is not None:
                from .runtime_cleanup import run_runtime_cleanup
                run_runtime_cleanup(callback, operation='session_stop_callback')


class HarnessDSHClient:
    """Reserved DSH adapter; no DSH runtime is enabled in this milestone."""

    runtime_name = "dsh"
    runtime_mode = "dsh_reference"

    def start(self) -> None:
        raise HarnessRuntimeUnavailable("DSH Harness runtime is not installed")

    def prompt(
        self, question: str, *, on_event: RuntimeEventSink,
        correlation_id: str | None = None,
        on_heartbeat: Callable[[], None] | None = None,
    ) -> str:
        del question, on_event, correlation_id, on_heartbeat
        raise HarnessRuntimeUnavailable("DSH Harness runtime is not installed")

    def stop(self) -> None:
        return None


class CapstoneHarness:
    """Public Harness facade for running one claimed Attempt."""

    @staticmethod
    def run_attempt(
        service: ThreadExecutionService,
        claim: AttemptClaim,
        runtime: HarnessRuntime,
    ) -> HarnessAttemptResult:
        return HarnessAttemptRunner(service, runtime).run(claim)


class HarnessAttemptRunner:
    """Run one claimed Attempt and commit only a terminal, bounded outcome."""

    def __init__(
        self, service: ThreadExecutionService, runtime: HarnessRuntime,
        *, lease_seconds: int = 30, turn_router: TurnRouter | None = None,
        lease: AttemptLeaseRenewal | None = None,
        presentation_bundle: RuleBundle[str] | None = None,
        validation_objects=None,
    ) -> None:
        if lease_seconds < 1:
            raise ValueError("attempt worker lease is invalid")
        self._service = service
        self._runtime = runtime
        self._lease_seconds = lease_seconds
        self._lease = lease
        self._presentation_bundle = presentation_bundle or presentation_rule_bundle()
        self._result_table_bundle = result_table_rule_bundle()
        self._validation_objects = validation_objects
        self._turn_router = turn_router if isinstance(turn_router, DefaultTurnRouter) else DefaultTurnRouter(decision_router=turn_router)
        self._tools_observed = False
        self._result_refs: list[str] = []
        self._evidence_refs: list[str] = []
        self._tool_events: list[Mapping[str, object]] = []
        self._retained_file_ids: set[str] = set()
        self._runtime_failure_code: str | None = None
        self._runtime_launch_not_started = False
        self._runtime_execution_unknown = False
        self._runtime_retained_completed = False
        self._runtime_transport_detail = ''
        self._runtime_failure_origin: list[dict] = []
        self._runtime_timeout_seconds: float | None = None
        self._runtime_capacity_failure: dict[str, object] | None = None
        self._stages = ExecutionStages()

    def run(self, claim: AttemptClaim) -> HarnessAttemptResult:
        bind_instructions = getattr(self._runtime, 'bind_instruction_service', None)
        if callable(bind_instructions):
            bind_instructions(self._service, claim)
        if self._lease is not None:
            return self._run(claim, self._lease)
        with AttemptLeaseRenewal(self._service, claim, self._lease_seconds) as lease:
            return self._run(claim, lease)

    def _publish_network_projection(
        self, claim: AttemptClaim, lease: AttemptLeaseRenewal,
        result_refs: tuple[str, ...], evidence_refs: tuple[str, ...],
    ) -> None:
        network_projection = getattr(self._runtime, "network_projection", None)
        if getattr(self._runtime, "network_projection_enabled", False) and callable(
            network_projection
        ):
            lease.check()
            project_network = cast(
                Callable[
                    [AttemptClaim, tuple[str, ...], tuple[str, ...], tuple[Mapping[str, object], ...]],
                    Mapping[str, object] | None,
                ],
                network_projection,
            )
            projection = project_network(
                claim, result_refs, evidence_refs, tuple(self._tool_events),
            )
            if projection is None:
                self._service.append_runtime_event(
                    claim,
                    event_type="network_layer_unavailable",
                    payload={"ordinal": 1, "code": getattr(self._runtime, "network_projection_failure_code", "projection_unavailable")},
                    visibility="public",
                )
            else:
                self._service.append_runtime_event(
                    claim,
                    event_type="network_diagram",
                    payload={"diagram": projection["diagram"]},
                    visibility="public",
                )
                self._service.append_runtime_event(
                    claim,
                    event_type="network_layer",
                    payload={
                        "ordinal": projection["ordinal"],
                        "layer": projection["layer"],
                    },
                    visibility="public",
                )

    def _publish_task_diagram(
        self, claim: AttemptClaim, lease: AttemptLeaseRenewal, candidate: AdmittedAttemptAnswer | None,
    ) -> None:
        task_diagram = getattr(self._runtime, 'admitted_task_diagram', None)
        if candidate is not None and candidate.authority_references and callable(task_diagram):
            lease.check()
            try:
                view = cast(Mapping[str, object] | None, task_diagram(claim, candidate.authority_references))
                if view is not None:
                    self._service.append_runtime_event(claim, event_type='network_diagram',
                        payload={'diagram': view['diagram']}, visibility='public')
                    self._service.append_runtime_event(claim, event_type='network_layer',
                        payload={'ordinal': view['ordinal'], 'layer': view['layer'], 'projection_version': 2},
                        visibility='public')
            except (OSError, TypeError, ValueError):
                pass

    def _publish_shadow_decision(
        self, claim: AttemptClaim, plan: TurnPlan | None,
    ) -> None:
        if plan is not None and plan.shadow_decision is not None:
            shadow_payload: dict[str, object] = {"status": "pending"}
            if plan.shadow_decision.done():
                try:
                    shadow = plan.shadow_decision.result()
                    shadow_payload = {"status": "completed", "route": shadow.route, "source": shadow.source}
                except Exception as error:
                    from .native_failure_origin import native_failure_origin
                    shadow_payload = {"status": "unavailable", "failure_origin": native_failure_origin(error)}
            self._service.append_runtime_event(claim, event_type="turn_router_shadow", payload=shadow_payload, visibility="diagnostic")

    def _release_domain_handoff(self, claim: AttemptClaim) -> bool:
        handoff = getattr(self._runtime, 'pending_domain_handoff', None)
        if isinstance(handoff, Mapping) and isinstance(handoff.get('implementation_family'), str):
            release = getattr(self._service, 'release_attempt_for_domain', None)
            if not callable(release):
                raise HarnessRuntimeConfigurationError('domain execution handoff is unavailable')
            release(claim, handoff['implementation_family'], execution={
                'role': handoff.get('role'),
                'parent_text': handoff.get('parent_text') or '',
                'node_text': handoff.get('node_text') or '',
            })
            from .thread_worker import _wake_released_family
            _wake_released_family(handoff['implementation_family'])
            return True
        return False

    def _prompt_attempt(
        self, claim: AttemptClaim, persist: Callable[[Mapping[str, object]], None],
        heartbeat: Callable[[], None],
    ) -> str:
        goal_mode = False
        if claim.task_context is not None:
            work = next((item for item in self._service.snapshot(claim.thread_id).works
                if item['work_id'] == claim.task_context.binding.work_id), None)
            goal_mode = (work is not None and 'goal_mode' in work and 'goal_plan' not in work
                         and not work.get('goal_followup'))
        prompt = self._runtime.prompt
        if goal_mode:
            from functools import partial
            from .goal_receipts import prompt_goal_runtime
            prompt = partial(prompt_goal_runtime, self._runtime)
        return prompt(
            claim.instruction,
            correlation_id=claim.attempt.attempt_id,
            on_event=persist,
            on_heartbeat=heartbeat,
        )

    def _run(self, claim: AttemptClaim, lease: AttemptLeaseRenewal) -> HarnessAttemptResult:
        from .goal_receipts import GoalProposalCapture
        goal_progress = GoalProposalCapture()
        self._stages = ExecutionStages(preparation_seconds=preparation_seconds(claim.started_at))
        self._tools_observed = False
        self._result_refs.clear()
        self._evidence_refs.clear()
        self._tool_events.clear()
        self._retained_file_ids.clear()
        self._runtime_failure_code = None
        self._runtime_launch_not_started = False
        self._runtime_execution_unknown = False
        self._runtime_retained_completed = False
        self._runtime_transport_detail = ''
        self._runtime_failure_origin = []
        self._runtime_timeout_seconds = None
        self._runtime_capacity_failure = None
        plan: TurnPlan | None = claim.turn_plan
        recovery_attempted = False
        terminal_commit_started = False
        next_cancel_check = 0.0

        def persist(event: Mapping[str, object]) -> None:
            lease.check()
            if goal_progress.observe(event):
                return
            self._persist_event(claim, event)

        def heartbeat() -> None:
            nonlocal next_cancel_check
            lease.check()
            # AttemptLeaseRenewal owns the background renewal. Dense token
            # callbacks need a local ownership check, not another lease write.
            now = monotonic()
            if now >= next_cancel_check:
                if self._service.cancel_requested(claim):
                    raise _AttemptCancelled
                next_cancel_check = now + .1

        try:
            lease.check()
            if plan is None and claim.kind in {
                "send_auto", "send_ordinary", "send_professional",
            }:
                try:
                    plan = self._turn_router.plan(routing_input_for_claim(claim))
                except DecisionUnavailable as error:
                    error_code = "llm_route_unavailable" if str(error) == "llm_route_unavailable" else "ordinary_conversation_disabled"
                    return self._deliver_failure(claim, error_code, "routing", False, lease.check)
                self._persist_plan(claim, plan)
            self._runtime.start()
            lease.check()
            if self._service.cancel_requested(claim):
                raise _AttemptCancelled
            self._stages.mark_execution_entry()
            answer = self._prompt_attempt(claim, persist, heartbeat)
            if self._service.cancel_requested(claim):
                raise _AttemptCancelled
            if self._release_domain_handoff(claim):
                return HarnessAttemptResult('released', None, None)
            lease.check()
            if not isinstance(answer, str) or not answer.strip():
                raise TypeError("runtime answer is invalid")
            require_capacity('answer_bytes', len(answer.encode('utf-8')), phase='runtime_answer')

            def record_rule_diagnostic(payload: dict[str, object]) -> None:
                lease.check()
                try:
                    self._service.append_runtime_event(
                        claim, event_type="validation_observation", visibility="diagnostic",
                        payload=payload,
                    )
                except Exception:
                    lease.check()
                    logging.getLogger(__name__).warning("Advisory validation diagnostic could not be saved")

            def observe_rule(observation: RuleObservation, **subject: object) -> None:
                record_rule_diagnostic({**observation.to_payload(), **subject})

            def retain_rule_input(bundle, value, **subject):
                if self._validation_objects is None or bundle.source is None:
                    return
                lease.check()
                try:
                    ref = archive_rule_input(self._validation_objects, claim.thread_id,
                                             claim.attempt.attempt_id, bundle, value,
                                             answer_limit=limits.answer_bytes if bundle.target == "answer.text" else None)
                except Exception:
                    record_rule_diagnostic({"stage": bundle.pipeline().stage.value,
                                            "target": bundle.target, "status": "replay_unavailable", **subject})
                else:
                    record_rule_diagnostic({"stage": bundle.pipeline().stage.value,
                                            "target": bundle.target, "status": "replay_saved",
                                            "replay_ref": ref, "rule_bundle_sha256": bundle.digest, **subject})

            candidate = None
            for correction in range(2):
                try:
                    self._begin_finalization(claim)
                    candidate = self._admit_answer(claim, plan, answer)
                    break
                except _AttemptAdmissionError as error:
                    self._record_validation_failure(claim, answer, lease.check, error.code)
                    if error.code == "answer_reference_capacity_exceeded":
                        # Rewriting prose cannot change a host capacity limit.
                        # Deliver the independently verified products instead.
                        raise
                    recover = getattr(self._runtime, "recover_after_failure", None)
                    if correction or not callable(recover) or not getattr(self._runtime, "recovery_available", True):
                        raise
                    heartbeat()
                    recovery_attempted = True
                    try:
                        answer = recover(
                            {"stage": "answer_check", "code": error.code,
                             "status": "failed", "task_terminal": False,
                             "products_retained": True},
                            on_event=persist, correlation_id=claim.attempt.attempt_id,
                            on_heartbeat=heartbeat,
                        )
                    except _AttemptCancelled:
                        raise
                    except Exception as error:
                        raise _AttemptAdmissionError("answer_recovery_unavailable") from error
                    heartbeat()
                    if not isinstance(answer, str) or not answer.strip():
                        raise _AttemptAdmissionError("answer_admission_invalid")
                    require_capacity('answer_bytes', len(answer.encode('utf-8')), phase='recovery_answer')
            admitted_answer = answer if candidate is None else candidate.answer
            bundle = self._presentation_bundle
            retain_rule_input(bundle, admitted_answer)
            record_rule_diagnostic({"stage": "answer_presentation", "status": "bundle_selected",
                                    "rule_bundle_version": bundle.version, "rule_bundle_sha256": bundle.digest})
            from .answer_layout import reader_text
            presentation = bundle.pipeline().run(
                admitted_answer, observe=observe_rule,
                accept_correction=lambda value: isinstance(value, str) and reader_text(value)
                and len(value.encode('utf-8')) <= limits.answer_bytes,
            )
            result_refs = () if candidate is None else candidate.result_refs
            evidence_refs = () if candidate is None else candidate.evidence_refs
            result_projections = () if candidate is None else candidate.result_projections
            table_rules = self._result_table_bundle.pipeline()
            for projection in result_projections:
                tables = projection.get("tables")
                if isinstance(tables, (list, tuple)):
                    for table in tables:
                        if isinstance(table, Mapping):
                            retain_rule_input(self._result_table_bundle, dict(table),
                                              result_id=projection.get("result_id"), table_id=table.get("table_id"))
                            table_rules.run(table, observe=lambda item: observe_rule(
                                item, result_id=projection.get("result_id"), table_id=table.get("table_id"),
                            ))
            terminal_payload, admitted_answer, admission = _terminal_projection(
                self._runtime, candidate, answer, admitted_answer, presentation.value, recovery_attempted,
                result_refs, evidence_refs, result_projections)
            self._publish_shadow_decision(claim, plan)
            self._publish_network_projection(claim, lease, result_refs, evidence_refs)
            self._publish_task_diagram(claim, lease, candidate)
            lease.check()
            terminal_commit_started = True
            terminal_payload['task_steps'] = self._stages.finish()
            if goal_progress.proposal is not None:
                terminal_payload['goal_proposal'] = goal_progress.proposal
            self._service.finish_attempt(
                claim, phase="completed", payload=terminal_payload,
            )
            return HarnessAttemptResult(
                "completed", admitted_answer, None, result_refs, evidence_refs, admission,
            )
        except CapacityExceeded as error:
            if terminal_commit_started:
                raise
            lease.check()
            return self._deliver_failure(claim, 'capacity_exceeded', 'execution', recovery_attempted, lease.check,
                                         capacity=error)
        except _AttemptAdmissionError as error:
            from .native_failure_origin import native_failure_origin
            self._runtime_failure_origin = native_failure_origin(error)
            lease.check()
            return self._deliver_failure(claim, error.code, "answer_check", recovery_attempted, lease.check)
        except HarnessRuntimeConfigurationError as error:
            from .native_failure_origin import native_failure_origin
            self._runtime_failure_origin = native_failure_origin(error)
            lease.check()
            return self._deliver_failure(claim, 'runtime_configuration_invalid', 'preparation', recovery_attempted, lease.check)
        except _AttemptCancelled:
            answer = "已按你的要求停止本次任务。已记录的执行过程仍保留，未完成的分析不作为结论。"
            self._finish_cancelled(claim, answer)
            return HarnessAttemptResult("cancelled", answer, "attempt_cancelled")
        except Exception as error:
            if terminal_commit_started:
                from .native_failure_origin import native_failure_origin
                origin = native_failure_origin(error)
                logging.getLogger(__name__).warning(
                    'Attempt terminal write failed; attempt_id=%s stage=terminal_write origin=%s',
                    claim.attempt.attempt_id, origin)
                try:
                    self._service.append_runtime_event(claim, event_type='attempt_settlement_diagnostic',
                        payload={'stage': 'terminal_write', 'error_code': 'terminal_write_failed',
                                 'failure_origin': origin}, visibility='diagnostic')
                except Exception:
                    # The write may have committed or the ledger may be unavailable.
                    # The sanitized worker log remains available in both cases.
                    pass
                raise
            from .delegated_runtime import NativeConversationIncomplete
            from .native_failure_origin import native_failure_origin
            if not isinstance(error, NativeConversationIncomplete):
                self._runtime_failure_origin = self._runtime_failure_origin or native_failure_origin(error)
            lease.check()
            return self._deliver_failure(claim, "runtime_failed", "execution", recovery_attempted, lease.check)
        finally:
            try:
                self._runtime.stop()
            except Exception as error:
                from .native_failure_origin import native_failure_origin
                logging.getLogger(__name__).warning('Runtime cleanup failed; origin=%s', native_failure_origin(error))

    def _admit_answer(
        self, claim: AttemptClaim, plan: TurnPlan | None, answer: str,
    ) -> AdmittedAttemptAnswer | None:
        candidate = None
        admit = getattr(self._runtime, "admit_attempt", None)
        if callable(admit):
            try:
                candidate = admit(claim, answer, tuple(self._result_refs),
                                  tuple(self._evidence_refs), tuple(self._tool_events))
            except CapacityExceeded:
                raise
            except ReferenceCapacityExceeded as error:
                raise _AttemptAdmissionError("answer_reference_capacity_exceeded") from error
            except Exception as error:
                raise _AttemptAdmissionError("answer_admission_failed") from error
        if candidate is not None and not isinstance(candidate, AdmittedAttemptAnswer):
            raise _AttemptAdmissionError("answer_admission_invalid")
        if candidate is not None and (
            not set(candidate.result_refs).issubset(self._result_refs)
            or not set(candidate.evidence_refs).issubset(self._evidence_refs)
        ):
            raise _AttemptAdmissionError("answer_admission_invalid")
        observation_admitted = candidate is not None and (
            candidate.mode == "offline_information"
            and candidate.assurance == "deterministic_information"
            and "current_model_observation_verified" in candidate.diagnostic_codes
        )
        if plan is not None and plan.route == "professional" and (
            candidate is None
            or (candidate.mode not in {"authority_backed", "limited"} and not observation_admitted)
            or (candidate.mode == "authority_backed" and not candidate.evidence_refs)
        ):
            raise _AttemptAdmissionError("capability_required")
        professional_route = plan is not None and plan.route == "professional"
        if candidate is None and (
            professional_route
            or (plan is None and claim.kind not in {"send_auto", "send_ordinary"})
            or self._tools_observed
        ):
            raise _AttemptAdmissionError("answer_admission_unavailable")
        return candidate

    def _persist_plan(self, claim: AttemptClaim, plan: TurnPlan) -> None:
        self._service.append_runtime_event(
            claim,
            event_type="turn_plan_created",
            payload=plan.to_payload(),
            visibility="public",
        )
        self._service.append_runtime_event(
            claim,
            event_type="turn_route_fallback" if plan.fallback else "turn_route_selected",
            payload={
                "route": plan.route,
                "source": plan.source,
                "plan_revision": plan.plan_revision,
                "fallback": plan.fallback,
            },
            visibility="public",
        )

    def _persist_event(self, claim: AttemptClaim, event: Mapping[str, object]) -> None:
        event = self._stages.annotate(event)
        event_type = event.get("event_type")
        runtime_mode = event.get("runtime_mode")
        visibility = event.get("visibility", "diagnostic")
        payload = event.get("payload")
        if not isinstance(event_type, str) or not isinstance(runtime_mode, str):
            raise ValueError("runtime event is invalid")
        if not isinstance(payload, Mapping):
            raise ValueError("runtime event payload is invalid")
        thinking = getattr(self._service, 'append_thinking', None)
        if event_type == 'assistant_thinking_delta' and visibility == 'public' and callable(thinking):
            thinking(claim, {"runtime_mode": runtime_mode, **dict(payload)}, visibility)
            return
        self._service.append_runtime_event(
            claim,
            event_type=event_type,
            payload={"runtime_mode": runtime_mode, **dict(payload)},
            visibility=visibility if isinstance(visibility, str) else "diagnostic",
        )
        if event_type in {"tool_started", "tool_completed"}:
            self._tools_observed = True
        _extend_refs(self._result_refs, payload.get("result_refs"))
        _extend_refs(self._evidence_refs, payload.get("evidence_refs"))
        if event_type == "tool_completed":
            self._tool_events.append(dict(payload))
        if event_type == 'native_artifact_published' and visibility == 'public':
            artifact = payload.get('artifact')
            if (isinstance(artifact, Mapping) and artifact.get('schema') == 'capstone-process-artifact/1'
                    and artifact.get('scope') == 'instruction' and artifact.get('thread_id') == claim.thread_id
                    and artifact.get('attempt_id') == claim.attempt.attempt_id
                    and artifact.get('source_status') in ('completed', 'failed', 'cancelled', 'incomplete')
                    and isinstance(artifact.get('artifact_id'), str)):
                self._retained_file_ids.add(artifact['artifact_id'])
        if (event_type == 'runtime_event' and payload.get('child_status') == 'cancelled'
                and self._runtime_failure_code is None):
            self._runtime_failure_code = 'native_child_cancelled'
        if event_type == 'runtime_event' and payload.get('child_status') == 'failed':
            failure = _capacity_failure(payload.get('failure'))
            if failure is not None:
                self._runtime_capacity_failure = failure
                self._runtime_failure_code = str(failure['code'])
        if (event_type == 'runtime_event' and payload.get('child_status') == 'failed'
                and isinstance(payload.get('failure_code'), str)
                and payload['failure_code'] in NATIVE_FAILURE_REASONS):
            self._runtime_failure_code = payload['failure_code']
            self._runtime_launch_not_started = (
                payload.get('failure') == {'code': 'native_launch_not_started', 'phase': 'execution'})
            self._runtime_execution_unknown = (payload['failure_code'] in {
                'native_execution_outcome_unknown', 'native_process_cleanup_unconfirmed'}
                or (payload['failure_code'] in {'native_transport_timeout', 'native_transport_failed',
                                                'native_executor_http_rejected', 'native_task_deadline'}
                    and payload.get('cancellation_confirmed') is False))
            self._runtime_retained_completed = payload.get('retained_terminal_status') == 'completed'
            self._runtime_transport_detail = native_transport_summary(payload.get('transport_failure'))
            from .native_failure_origin import checked_failure_origin
            self._runtime_failure_origin = checked_failure_origin(payload.get('failure_origin'))
            timeout = payload.get('timeout_seconds')
            if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) and 0 < timeout < float('inf'):
                self._runtime_timeout_seconds = timeout
        if (event_type == 'runtime_event' and payload.get('goal_status') == 'failed'
                and not self._runtime_failure_origin):
            from .native_failure_origin import checked_failure_origin
            self._runtime_failure_origin = checked_failure_origin(payload.get('failure_origin'))

    def _begin_finalization(self, claim: AttemptClaim) -> None:
        event = self._stages.begin_finalization()
        if event is not None:
            self._persist_event(claim, event)

    def _finish_cancelled(self, claim: AttemptClaim, answer: str) -> None:
        try:
            self._service.finish_attempt(
                claim, phase="cancelled", payload={"error_code": "attempt_cancelled", "answer": answer, "task_steps": self._stages.finish(interrupted=True)},
            )
        except Exception as exc:
            raise RuntimeError("attempt terminal persistence failed") from exc

    def _deliver_failure(
        self, claim: AttemptClaim, code: str, stage: str, recovery_attempted: bool,
        check_lease: Callable[[], None],
        *, capacity: CapacityExceeded | None = None,
    ) -> HarnessAttemptResult:
        if code == 'runtime_failed' and self._runtime_failure_code is not None:
            code = self._runtime_failure_code
        submission = claim.submission if isinstance(claim.submission, Mapping) else {}
        llm_selection = submission.get('llm_selection') if isinstance(submission.get('llm_selection'), Mapping) else None
        model_name = llm_selection.get('model') if isinstance(llm_selection, Mapping) else None
        failure = self._runtime_capacity_failure
        if capacity is not None:
            failure = {'code': 'capacity_exceeded', 'phase': capacity.phase or stage,
                       'capacity': capacity.to_document()}

        def render_answer(*, has_partial_results: bool) -> str:
            return format_failure_reply(
                code=code, stage=stage, model=model_name, recovery_attempted=recovery_attempted,
                transport_detail=self._runtime_transport_detail,
                retained_completed=code == self._runtime_failure_code and self._runtime_retained_completed,
                execution_unknown=code == self._runtime_failure_code and self._runtime_execution_unknown,
                capacity_failure=failure, timeout_seconds=self._runtime_timeout_seconds,
                has_partial_results=has_partial_results, retained_file_count=len(self._retained_file_ids),
                failure_origin=self._runtime_failure_origin,
            )

        # This text describes execution state only. Numerical findings still
        # require the application's normal authority and evidence admission.
        answer = render_answer(has_partial_results=False)
        candidate = self._admit_partial_results(claim, answer, check_lease)
        results = () if candidate is None else candidate.result_refs
        evidence = () if candidate is None else candidate.evidence_refs
        admission = None if candidate is None else {
            "mode": candidate.mode, "assurance": candidate.assurance,
        }
        if candidate is not None:
            answer = render_answer(has_partial_results=True)
        payload: dict[str, object] = {
            "answer": answer, "error_code": code,
            "result_refs": list(results), "evidence_refs": list(evidence),
            "outcome": {"status": "partial" if candidate or self._retained_file_ids else "blocked",
                        "stage": stage,
                        "recovery": "attempted" if recovery_attempted else "unavailable"},
        }
        if failure is not None:
            payload['failure'] = failure
        if code == 'native_launch_not_started' and self._runtime_launch_not_started:
            cast(dict, payload['outcome'])['execution_state'] = 'confirmed_not_started'
        elif code == self._runtime_failure_code and self._runtime_retained_completed:
            cast(dict, payload['outcome'])['execution_state'] = 'delivery_recovery_pending'
        elif code == self._runtime_failure_code and self._runtime_execution_unknown:
            cast(dict, payload['outcome'])['execution_state'] = 'unknown'
        if self._runtime_failure_origin:
            payload['failure_origin'] = self._runtime_failure_origin
        if admission is not None:
            payload["admission"] = admission
        if candidate is not None and candidate.result_projections:
            payload["result_projections"] = [dict(item) for item in candidate.result_projections]
            # Use the same identity, lineage and reference checks as terminal
            # persistence before any result value enters the formal reply.
            projections = _terminal_result_projections(payload, claim=claim, phase="failed")
            answer += retained_result_summary(projections)
            payload["answer"] = answer
        answer += recorded_failure_summary(self._tool_events)
        payload["answer"] = answer
        check_lease()
        payload['task_steps'] = self._stages.finish(failed=True)
        self._service.finish_attempt(claim, phase="failed", payload=payload)
        return HarnessAttemptResult("failed", answer, code, results, evidence, admission)

    def _record_validation_failure(
        self, claim: AttemptClaim, answer: str, check_lease: Callable[[], None],
        code: str = "answer_admission_failed",
    ) -> None:
        # Preserve the rejected product separately from the formal answer.
        # No raw exception text enters the public stream or model feedback.
        for index, offset in enumerate(range(0, len(answer), 8_000)):
            check_lease()
            self._service.append_runtime_event(
                claim, event_type="unverified_answer_recorded", visibility="diagnostic",
                payload={"status": "not_admitted", "chunk_index": index,
                         "text": answer[offset:offset + 8_000]},
            )
        check_lease()
        self._service.append_runtime_event(
            claim, event_type="validation_observation", visibility="public",
            payload={"status": "failed", "stage": "answer_check",
                     "code": code, "task_terminal": False,
                     "products_retained": True,
                     "message": "回答核验未通过，原始内容和执行记录已保留，交由智能体继续处理。",
                     "observed_result_refs": list(self._result_refs),
                     "observed_evidence_refs": list(self._evidence_refs)},
        )

    def _admit_partial_results(
        self, claim: AttemptClaim, answer: str, check_lease: Callable[[], None],
    ) -> AdmittedAttemptAnswer | None:
        admit = getattr(self._runtime, "admit_attempt", None)
        if not self._result_refs or not self._evidence_refs or not callable(admit):
            return None

        def checked_group(results: tuple[str, ...], evidence: tuple[str, ...]) -> AdmittedAttemptAnswer | None:
            check_lease()
            try:
                checked = admit(claim, answer, results, evidence, tuple(self._tool_events))
                if (isinstance(checked, AdmittedAttemptAnswer)
                    and checked.mode == "authority_backed"
                    and checked.result_refs and checked.evidence_refs
                    and set(checked.result_refs).issubset(results)
                    and set(checked.evidence_refs).issubset(evidence)):
                    return checked
            except Exception as error:
                from .native_failure_origin import native_failure_origin
                self._service.append_runtime_event(claim, event_type='runtime_event', visibility='diagnostic',
                    payload={'operation': 'partial_result_admission', 'status': 'failed',
                        'failure_origin': native_failure_origin(error)})
            return None

        candidate = checked_group(tuple(self._result_refs), tuple(self._evidence_refs))
        if candidate is not None:
            return candidate
        # Check every observed group. A late invalid group must not hide
        # earlier verified products behind an arbitrary recovery count.
        seen: set[tuple[tuple[str, ...], tuple[str, ...]]] = set()
        valid_groups: list[AdmittedAttemptAnswer] = []
        retained_results: list[str] = []
        retained_evidence: list[str] = []
        for event in reversed(self._tool_events):
            if event.get("ok") is not True:
                continue
            group_results: list[str] = []
            group_evidence: list[str] = []
            _extend_refs(group_results, event.get("result_refs"))
            _extend_refs(group_evidence, event.get("evidence_refs"))
            group = (tuple(group_results), tuple(group_evidence))
            if not group_results or not group_evidence or group in seen:
                continue
            seen.add(group)
            candidate = checked_group(*group)
            if candidate is not None:
                valid_groups.append(candidate)
                _extend_refs(retained_results, candidate.result_refs)
                _extend_refs(retained_evidence, candidate.evidence_refs)
        if not retained_results or not retained_evidence:
            return None
        # Re-admit the combined references: separately valid groups need not
        # share a compatible model revision or answer policy.
        combined = checked_group(tuple(retained_results), tuple(retained_evidence))
        if combined is not None:
            return combined
        # A capacity or compatibility failure in the union must not discard
        # every valid group. Retain a jointly verified subset; all original
        # receipts remain in the attempt record, including excluded groups.
        selected: AdmittedAttemptAnswer | None = None
        for group in valid_groups:
            next_results = tuple(dict.fromkeys((() if selected is None else selected.result_refs) + group.result_refs))
            next_evidence = tuple(dict.fromkeys((() if selected is None else selected.evidence_refs) + group.evidence_refs))
            candidate = checked_group(next_results, next_evidence)
            if candidate is not None:
                selected = candidate
        return selected


class _AttemptAdmissionError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _AttemptCancelled(RuntimeError):
    """The user requested cancellation at a safe runtime checkpoint."""


def _extend_refs(target: list[str], value: object) -> None:
    if not isinstance(value, (list, tuple)):
        return
    for reference in value:
        if isinstance(reference, str) and reference and reference not in target:
            require_capacity('context_references', len(target) + 1, phase='runtime_references')
            target.append(_identity_text(reference))


def _precheck_task_progress(value):
    if current_capacity().mode != 'debug':
        return
    from capability_agent.application.research_models import precheck_research_capacity
    from capability_agent.runtime.capacity import CapacityExceeded as KernelCapacityExceeded
    try:
        precheck_research_capacity(value,kind='progress')
    except KernelCapacityExceeded as error:
        raise CapacityExceeded(error.dimension,error.actual,error.limit,error.phase,mode='debug') from None


def _capacity_failure(value: object) -> dict[str, object] | None:
    """Copy only bounded structured capacity facts, never executor exception text."""
    if not isinstance(value, Mapping) or value.get('code') not in {'capacity_exceeded', 'native_capacity_exceeded'}:
        return None
    phase, detail = value.get('phase'), value.get('capacity')
    debug_fields={'mode','fatal','effective','source','location'} if isinstance(detail,Mapping) and detail.get('mode')=='debug' else set()
    if (not isinstance(phase, str) or not 0 < len(phase) <= 128
            or any(ord(char) < 32 for char in phase) or not isinstance(detail, Mapping)
            or set(detail)-debug_fields != {'code', 'dimension', 'actual', 'limit', 'phase', 'unit', 'retryable'}):
        return None
    if debug_fields and (detail.get('fatal') is not True or detail.get('effective')!=detail['limit']
            or detail.get('source')!='application_capacity' or detail.get('location')!=detail['phase']):
        return None
    dimension, inner_phase = detail.get('dimension'), detail.get('phase')
    if (detail.get('code') != 'capacity_exceeded' or not isinstance(dimension, str)
            or not 0 < len(dimension) <= 128 or not dimension.replace('_', '').isalnum()
            or type(detail.get('actual')) is not int or not 0 <= detail['actual'] <= 9007199254740991
            or type(detail.get('limit')) is not int or not 0 <= detail['limit'] <= 9007199254740991
            or detail['actual'] <= detail['limit']
            or (inner_phase is not None and (not isinstance(inner_phase, str) or len(inner_phase) > 128
                                            or any(ord(char) < 32 for char in inner_phase)))
            or detail.get('unit') not in {'bytes', 'seconds', 'items', 'chars', 'tokens', 'milliseconds'}
            or detail.get('retryable') is not False):
        return None
    return {'code': value['code'], 'phase': phase, 'capacity': dict(detail)}


__all__ = [
    "CapstoneHarness", "HarnessAttemptResult", "HarnessAttemptRunner",
    "HarnessDSHClient", "HarnessPiClient", "HarnessRuntimeRegistry",
    "HarnessRuntimeUnavailable",
    "HarnessRuntimeConfigurationError",
    "PiPromptSession", "normalize_runtime_event",
    "HarnessRuntime", "RuntimeFactory",
    "AttemptAdmission",
    "AdmittedAttemptAnswer",
]
