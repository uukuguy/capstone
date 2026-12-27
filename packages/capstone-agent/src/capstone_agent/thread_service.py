"""Server-side projection boundary for the public ``capstone-thread/1`` API.

The service deliberately sits above the old session ledger.  A durable adapter
can implement the same operations later without making the HTTP layer aware of
Pi, DSH, Domain Packs, or authority internals.
"""

from __future__ import annotations

from .application_capacity import CapacityExceeded, limits, require_capacity
from .workspace_scope import DEFAULT_WORKSPACE, workspace_name as normalize_workspace_name

from .thread_input import admission_submission, freeze_activated_submission

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
import hashlib
import json
import re
import secrets
import time
from itertools import islice
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from .execution_stages import preparation_step
from .thread_startup_timing import record_thread_startup
from threading import RLock
from typing import TYPE_CHECKING, Any, LiteralString, Mapping, Protocol, cast

if TYPE_CHECKING:
    from .turn_router import TurnPlan
    from .enterprise_context import TaskContext

from capstone_model_capability_spi import ModelCapabilitySelection

import psycopg
from capstone_agent.database_connect import DatabaseConnectionPool, connect_database
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .thread_protocol import (
    AttemptSnapshot,
    CommandReceipt,
    EventEnvelope,
    EventPage,
    ModelContextSnapshot,
    PendingModelSwitchSnapshot,
    PendingSelectionSnapshot,
    RunSnapshot,
    ThreadProtocolError,
    ThreadSnapshot,
)
from .thread_application_transition import (
    ThreadApplicationTransition,
    application_transition_hash,
)
from .model_identity import page_id_for_model, validate_model_id
from .conversation_context import ConversationContext, project_conversation
from .debug_commands import investigation_admission
from .task_record_reader import (
    PUBLIC_NATIVE_OBSERVATION_TYPES, PUBLIC_TASK_OBSERVATION_TYPES, SelectedTaskRecordReader,
    is_public_task_observation,
)
from .network_diagram import normalize_network_diagram
from .result_projection import ResultProjection, normalize_result_projection, validate_artifact_reference
from .alignment_memory import bind_checkpoint, checks_pending_choice, selection_receipt
from .thread_management import (
    CONVERSATION_EVENT_SQL, conversation_event,
    CONVERSATION_HISTORY_PAGE_ITEMS, CONVERSATION_HISTORY_TYPES, history_cursor, history_page,
    network_context_page, reader_event, thread_descriptor, thread_list_page, validate_limit,
)
from .thread_model_workspace import MODEL_COMMANDS, migrate_workspace, restore_work_contexts, prepare_workspace_change, synchronize_workspace, workspace_projection, workspace_outcome, workspace_has_capacity
from .session_title import SessionTitle


_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
FamilyAvailability = frozenset[str] | Callable[[], frozenset[str] | None] | None


def _resolve_available_families(source: FamilyAvailability) -> frozenset[str] | None:
    families = source() if callable(source) else source
    if families is not None and (
        not isinstance(families, frozenset)
        or any(not isinstance(item, str) or not _IDENTIFIER.fullmatch(item) for item in families)
    ):
        raise ValueError("available implementation families are invalid")
    return families


def _attempt_family_predicate(alias: LiteralString = '') -> LiteralString:
    """One ownership rule for the ledger. The open model does not choose the worker."""

    prefix = alias
    return f"""(%s::text IS NULL OR CASE
        WHEN {prefix}submission_snapshot ? '_domain_execution'
          THEN {prefix}submission_snapshot #>> '{{_domain_execution,implementation_family}}' = %s::text
        WHEN {prefix}submission_snapshot ? '_native_execution'
          THEN %s::text = 'native'
        WHEN {prefix}model_context_snapshot IS NOT NULL
          THEN {prefix}model_context_snapshot->>'implementation_family' = %s::text
        ELSE %s::text = 'native'
      END)"""


def _family_owns_attempt(implementation_family: str | None, context, submission) -> bool:
    """The main chain keeps the attempt. A domain handoff names one family.

    An open model is management context. It does not move the attempt to that
    model's worker while native execution is still recorded.
    """
    if implementation_family is None:
        return True
    if not isinstance(submission, Mapping):
        submission = {}
    domain = submission.get('_domain_execution')
    if isinstance(domain, Mapping) and isinstance(domain.get('implementation_family'), str):
        return domain['implementation_family'] == implementation_family
    if isinstance(submission.get('_native_execution'), Mapping):
        return implementation_family == 'native'
    if context is not None:
        return getattr(context, 'implementation_family', None) == implementation_family
    return implementation_family == 'native'


def _published_application_catalog(service) -> dict | None:
    """Public catalog projection stored with a no-model submission."""
    catalog = getattr(service, '_catalog_context', None)
    if catalog is None and (getattr(service, '_model_catalog', None) is not None
                            or getattr(service, '_capability_catalog', None) is not None):
        catalog = _thread_catalog_document(
            service._model_catalog, service._capability_catalog,
            _resolve_available_families(service._available_families))
    if not isinstance(catalog, Mapping):
        return None
    document = json.loads(_canonical(catalog))
    try:
        _validate_bounded_json(document, name='attempt.application_catalog', maximum=limits.control_document_bytes)
    except ThreadProtocolError:
        return None
    return document


def _claim_context_matches(
    context: ModelContextSnapshot | None, active: ModelContextSnapshot | None, *,
    absent: bool, context_id: str | None, selection: str | None,
    target: str | None, submission: object,
) -> bool:
    """An empty native selection must be explicit in every durable field."""
    if context != active or target != context_id:
        return False
    if context is None:
        binding = submission.get('_native_execution') if isinstance(submission, Mapping) else None
        return (absent and context_id is None and selection is None
                and isinstance(binding, Mapping) and bool(binding))
    return not absent and context.id == context_id and context.selection_revision == selection


def _claim_application_catalog(service, context, submission):
    """Service catalog first. A claim can fall back to the accepted submission copy."""
    if service._catalog_context is not None:
        return service._catalog_context
    if context is not None and service._model_catalog is not None:
        return _thread_catalog_document(service._model_catalog, service._capability_catalog)
    if isinstance(submission, Mapping):
        saved = submission.get('_application_catalog')
        if isinstance(saved, Mapping):
            return saved
    return None


def _goal_admission_catalog(service, snapshot, command, work, submission):
    """Carry the API's published catalog across asynchronous Goal admission."""
    if work is None or command['kind'] not in {'start_goal', 'admit_goal_plan', 'continue_goal', 'resume_goal'}:
        return submission
    if command['kind'] == 'start_goal':
        catalog = _published_application_catalog(service)
        if catalog is not None:
            work['goal_application_catalog'] = catalog
    elif 'goal_application_catalog' in work:
        # Actual tool grants are intersected with the active model selection at dispatch.
        return {**(submission or {}), '_application_catalog': work['goal_application_catalog']}
    return submission


def _goal_catalog_source(snapshot, command):
    if command['kind'] not in {'continue_goal', 'resume_goal'}:
        return None
    work_id = command['target']['id']
    work = next((item for item in snapshot.works if item['work_id'] == work_id), {})
    return work.get('goal_continuation', {}).get('predecessor_attempt_id')


def _mission_owns_queued_input(service, workspace, submission):
    binding = (submission or {}).get('_mission')
    if not binding:
        return False
    control = getattr(service, 'control_host', None)
    if control is None:
        return True
    try:
        mission = control.service.read(workspace, binding['mission_id'])
    except Exception as error:
        import logging
        logging.getLogger(__name__).warning('Mission queue ownership lookup unavailable; exception_type=%s',
                                            type(error).__name__)
        return True
    return mission['state'] not in {'accepted', 'cancelled', 'delivered'}


_MAX_COMMAND_BYTES = limits.command_bytes
_MAX_EVENT_BYTES = limits.event_bytes
_COMMAND_FIELDS = frozenset({
    "schema", "command_id", "idempotency_key", "thread_id", "run_id",
    "kind", "expected_event_seq", "payload",
})
_MESSAGE_COMMAND_KINDS = frozenset({"send_auto", "send_ordinary", "send_professional", "send_control"})
_CONTROL_COMMAND_KINDS = frozenset({
    "cancel_live_attempt", "retry_new_attempt",
    "enable_profile", "disable_profile", "replace_selection",
    "switch_model", "reopen_model_context", "switch_runtime",
}) | MODEL_COMMANDS
_SELECTION_COMMAND_KINDS = frozenset({"enable_profile", "disable_profile", "replace_selection"})
_CONTEXT_LOCK_COMMAND_KINDS = frozenset({
    "switch_model", "reopen_model_context", "enable_profile", "disable_profile", "replace_selection",
}) | MODEL_COMMANDS
_CASE_ACTIVE_BLOCKED_COMMAND_KINDS = _MESSAGE_COMMAND_KINDS | {"retry_new_attempt", "switch_runtime"}


def _workspace_blocked_reason(snapshot: ThreadSnapshot, archived: bool) -> str | None:
    if archived:
        return "thread_archived"
    if _application_context_lock(snapshot) or _application_case_active(snapshot):
        return "case_execution_active"
    if snapshot.current_attempt is not None:
        return "attempt_in_progress"
    if snapshot.pending_model_switch is not None or snapshot.pending_selection is not None:
        return "context_change_pending"
    return None if snapshot.run.state == "open" else "run_not_open"


def _workspace_activation_payload(command: Mapping[str, Any], snapshot: ThreadSnapshot, context: ModelContextSnapshot, *, resumed: bool = False) -> dict[str, Any]:
    return {"command_id": command["command_id"], "reason": "model_resume" if resumed else "model_switch",
            "previous_context": None if snapshot.active_model_context is None else snapshot.active_model_context.to_document(),
            "previous_grid_page_id": snapshot.active_grid_page_id,
            "active_grid_page_id": page_id_for_model(context.model_id), "model_context": context.to_document()}


def _historical_network_page(snapshot: ThreadSnapshot, events: list[EventEnvelope], context_id: str,
                             attempt_id: str | None) -> dict[str, Any]:
    _identifier(context_id, name="context_id")
    if attempt_id is not None:
        _identifier(attempt_id, name="attempt_id")
    context = snapshot.professional_context if context_id == snapshot.professional_context.id else None
    for event in reversed(events):
        for key in ("model_context", "previous_context", "restored_context"):
            document = event.payload.get(key)
            if isinstance(document, Mapping) and document.get("id") == context_id:
                context = ModelContextSnapshot.from_document(document)
                break
        if context is not None:
            break
    if context is None:
        raise ThreadProtocolError("historical model context is unavailable")
    eligible = [event for event in events if event.model_context_id == context_id and event.visibility == "public"]
    layers = [event for event in eligible if event.event_type in {"network_layer", "network_layer_unavailable"}
              and (attempt_id is None or event.attempt_id == attempt_id)]
    layer = max(layers, key=lambda event: event.event_seq) if layers else None
    target_attempt = layer.attempt_id if layer is not None else attempt_id
    selected = [] if layer is None else [layer]
    for kind in ("network_diagram", "attempt_completed"):
        candidates = [event for event in eligible if event.event_type == kind and event.attempt_id == target_attempt]
        if not candidates and kind == "network_diagram":
            candidates = [event for event in eligible if event.event_type == kind and event.attempt_id is None]
        if candidates:
            selected.append(max(candidates, key=lambda event: event.event_seq))
    page = network_context_page(replace(snapshot, active_model_context=context), selected)
    page["model_context"] = context.to_document()
    return page


def _terminal_result_projections(
    payload: Mapping[str, Any], *, claim: AttemptClaim, phase: str,
) -> tuple[ResultProjection, ...]:
    """Admit typed result projections against this exact terminal Attempt."""

    raw_projections = payload.get("result_projections", [])
    if isinstance(raw_projections, list):
        require_capacity('ui_result_projection_count', len(raw_projections), phase='attempt_result')
    if not isinstance(raw_projections, list) or len(raw_projections) > limits.ui_result_projection_count:
        raise ThreadProtocolError("attempt.result_projections is invalid")
    if not raw_projections:
        return ()
    admission = payload.get("admission")
    verified_partial = (
        phase == "failed" and isinstance(admission, Mapping)
        and admission.get("mode") == "authority_backed"
        and admission.get("assurance") == "lineage_verified"
    )
    if phase != "completed" and not verified_partial:
        raise ThreadProtocolError("result projections require a completed attempt")
    raw_results = payload.get("result_refs", [])
    raw_evidence = payload.get("evidence_refs", [])
    for refs in (raw_results, raw_evidence):
        if isinstance(refs, list):
            require_capacity('context_references', len(refs), phase='attempt_result')
    if (
        not isinstance(raw_results, list)
        or not isinstance(raw_evidence, list)
        or any(not isinstance(item, str) for item in (*raw_results, *raw_evidence))
    ):
        raise ThreadProtocolError("attempt admitted references are invalid")
    admitted_refs = (*raw_results, *raw_evidence)
    projections: list[ResultProjection] = []
    for raw in raw_projections:
        if not isinstance(raw, Mapping):
            raise ThreadProtocolError("attempt.result_projections contains an invalid item")
        raw_document = dict(raw)
        context_binding = raw_document.pop("_verified_context_binding", None)
        expected_revision = claim.professional_context.model_revision
        if context_binding is not None:
            if (
                not isinstance(context_binding, Mapping)
                or not isinstance(admission, Mapping)
                or admission.get("mode") != "authority_backed"
                or admission.get("assurance") != "lineage_verified"
                or context_binding.get("base_model_revision") != claim.professional_context.model_revision
                or context_binding.get("result_ref") != raw_document.get("result_ref")
                or context_binding.get("result_model_revision") != raw_document.get("model_revision")
                or not isinstance(context_binding.get("result_model_revision"), str)
            ):
                raise ThreadProtocolError("result projection verified context binding is invalid")
            expected_revision = context_binding["result_model_revision"]
        raw_diagram_ids = raw_document.pop("_diagram_element_ids", None)
        diagram_ids: tuple[str, ...] | None = None
        if raw_diagram_ids is not None:
            if (
                not isinstance(raw_diagram_ids, (list, tuple))
                or any(not isinstance(item, str) for item in raw_diagram_ids)
            ):
                raise ThreadProtocolError("result projection diagram identity is invalid")
            diagram_ids = tuple(raw_diagram_ids)
        document = normalize_result_projection(
            raw_document,
            admitted_refs=admitted_refs,
            diagram_ids=diagram_ids,
            expected_model_revision=expected_revision,
        )
        projection = ResultProjection.from_document(document)
        if diagram_ids is None and (projection.element_refs or any(
            row.element_ref is not None for table in projection.tables for row in table.rows
        ) or projection.overlay is not None):
            raise ThreadProtocolError("result projection diagram identity is unavailable")
        if (
            projection.thread_id != claim.thread_id
            or projection.run_id != claim.run_id
            or projection.turn_id != claim.attempt.turn_id
            or projection.attempt_id != claim.attempt.attempt_id
            or projection.model_context_id != claim.professional_context.id
            or projection.model_id != claim.professional_context.model_id
        ):
            raise ThreadProtocolError("result projection Attempt binding is invalid")
        projections.append(projection)
    if len({item.result_id for item in projections}) != len(projections):
        raise ThreadProtocolError("attempt.result_projections contain duplicates")
    return tuple(projections)


_WORKER_EXIT_EVENTS = {'attempt_settlement_diagnostic', 'attempt_worker_diagnostic'}
def _owner_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _extract_native_artifact(entry: Any) -> tuple[str | None, Mapping[str, Any] | None]:
    if isinstance(entry, EventEnvelope):
        artifact = entry.payload.get('artifact') if isinstance(entry.payload, Mapping) else None
        return entry.attempt_id, artifact if isinstance(artifact, Mapping) else None
    if isinstance(entry, Mapping):
        if isinstance(entry.get('artifact'), Mapping):
            artifact = entry['artifact']
            return entry.get('attempt_id') or artifact.get('attempt_id'), artifact
        return entry.get('attempt_id'), entry
    return None, None


def _admit_or_dedupe_native_artifact(
    existing_artifacts: Iterable[Any],
    payload: Mapping[str, Any],
    *,
    attempt_id: str | None = None,
) -> tuple[dict[str, Any] | None, Any | None]:
    """Enforce PD2, PD3, and PD4 for ``native_artifact_published`` events.

    Returns ``(admitted_payload, None)`` when a new event should be persisted,
    or ``(None, existing_entry)`` when an identical artifact publication already
    exists in the attempt ledger.
    """
    raw_artifact = payload.get('artifact')
    if not isinstance(raw_artifact, Mapping):
        return dict(payload), None

    from .product_delivery_policy import admit_publish_role, admit_seal_event

    artifact = dict(raw_artifact)
    resolved_attempt_id = attempt_id if attempt_id is not None else artifact.get('attempt_id')
    source_status = artifact.get('source_status')
    is_running = source_status == 'running'
    is_terminal = not is_running

    # PD3: Running captures may never carry presentation_role='primary'.
    requested_role = artifact.get('presentation_role')
    if is_running and requested_role in {'primary', 'support', 'reproduction'}:
        admitted_running_role = admit_publish_role(
            declared=True,
            scratch_path=False,
            source_status='running',
            requested_role=requested_role,
            has_primary_already=False,
        )
        if admitted_running_role in {'none', 'reject'}:
            artifact.pop('presentation_role', None)
        else:
            artifact['presentation_role'] = admitted_running_role

    existing_by_key: dict[tuple[Any, ...], Any] = {}
    terminal_primary_slots: set[str] = set()
    terminal_primary_digests: set[str] = set()
    for entry in existing_artifacts:
        entry_attempt_id, existing_art = _extract_native_artifact(entry)
        if existing_art is None:
            continue
        effective_attempt_id = entry_attempt_id if entry_attempt_id is not None else resolved_attempt_id
        if resolved_attempt_id is not None and effective_attempt_id != resolved_attempt_id:
            continue
        existing_status = existing_art.get('source_status')
        if existing_status == 'running':
            key: tuple[Any, ...] = (
                effective_attempt_id,
                existing_art.get('artifact_id'),
                existing_art.get('sha256'),
                existing_status,
                existing_art.get('presentation_role'),
            )
        else:
            key = (
                effective_attempt_id,
                existing_art.get('artifact_id'),
                existing_art.get('sha256'),
                existing_status,
            )
        existing_by_key.setdefault(key, entry)
        if (
            existing_status != 'running'
            and existing_art.get('presentation_role') == 'primary'
        ):
            raw_slot = existing_art.get('deliverable_slot')
            existing_slot = raw_slot.strip() if isinstance(raw_slot, str) and raw_slot.strip() else 'default'
            terminal_primary_slots.add(existing_slot)
            existing_digest = existing_art.get('sha256')
            if isinstance(existing_digest, str) and existing_digest:
                terminal_primary_digests.add(existing_digest)

    def _lookup_existing(role: Any) -> Any | None:
        if is_running:
            key: tuple[Any, ...] = (
                resolved_attempt_id,
                artifact.get('artifact_id'),
                artifact.get('sha256'),
                source_status,
                role,
            )
        else:
            key = (
                resolved_attempt_id,
                artifact.get('artifact_id'),
                artifact.get('sha256'),
                source_status,
            )
        return existing_by_key.get(key)

    # PD4: Replay of an already-published event returns the existing envelope
    # without re-writing. Terminal seals dedupe strictly by the 4-tuple
    # (attempt_id, artifact_id, sha256, source_status) regardless of role;
    # running captures retain presentation_role in their 5-tuple key.
    existing = _lookup_existing(artifact.get('presentation_role'))
    if existing is not None and admit_seal_event(is_terminal, True) == 'noop':
        return None, existing

    # PD2: At most one terminal primary per logical deliverable slot (defaulting to
    # 'default'), capped at MAX_PRIMARY_SLOTS, and no duplicate digest across slots.
    if is_terminal and artifact.get('presentation_role') == 'primary':
        from .native_product_roles import MAX_PRIMARY_SLOTS
        raw_slot = artifact.get('deliverable_slot')
        incoming_slot = raw_slot.strip() if isinstance(raw_slot, str) and raw_slot.strip() else 'default'
        incoming_digest = artifact.get('sha256')
        has_primary_conflict = (
            incoming_slot in terminal_primary_slots
            or (isinstance(incoming_digest, str) and bool(incoming_digest) and incoming_digest in terminal_primary_digests)
            or len(terminal_primary_slots) >= MAX_PRIMARY_SLOTS
        )
        admitted_role = admit_publish_role(
            declared=True,
            scratch_path=False,
            source_status='completed',
            requested_role='primary',
            has_primary_already=has_primary_conflict,
        )
        if admitted_role != 'primary':
            artifact.pop('deliverable_slot', None)
        if admitted_role in {'none', 'reject'}:
            artifact.pop('presentation_role', None)
        else:
            artifact['presentation_role'] = admitted_role

    if admit_seal_event(is_terminal, False) != 'emit':
        return None, None
    return {**payload, 'artifact': artifact}, None


def _owned_runtime_payload(event_type: str, payload, visibility: str, claim) -> dict:
    if visibility == 'diagnostic' and (event_type in _WORKER_EXIT_EVENTS or (
            event_type == 'runtime_event' and payload.get('child_status') == 'started'
            and payload.get('route_source') == 'native_conversation' and payload.get('goal_id') == 'conversation'
            and payload.get('parent_attempt_id') == claim.attempt.attempt_id)):
        return {**payload, 'owner_fingerprint': _owner_fingerprint(claim.lease_token)}
    return dict(payload)


def _terminal_write_identity(claim, phase: str, payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical({
        'thread_id': claim.thread_id, 'attempt_id': claim.attempt.attempt_id,
        'owner': _owner_fingerprint(claim.lease_token), 'phase': phase, 'payload': dict(payload),
    }).encode()).hexdigest()


_CONTACT_DELAYED = {'reason': 'heartbeat_delayed',
    'answer': '暂未收到执行进程的心跳。任务仍保留，已保存的记录和制品仍可查看。'}


def _interruption_details(diagnostic_events: set[str]) -> dict[str, str]:
    if 'native_terminal_confirmed' in diagnostic_events:
        return {'reason': 'native_terminal_confirmed', 'stage': 'native_recovery',
                'answer': '已确认原生执行结束。系统会检查并保留可恢复的交付，可继续发送新指令。'}
    if 'attempt_settlement_diagnostic' in diagnostic_events:
        return {'reason': 'worker_exit_recorded', 'error_code': 'terminal_write_failed',
                'stage': 'terminal_write', 'answer': '执行结果结算失败。已保存的制品仍可查看。'}
    if 'attempt_worker_diagnostic' in diagnostic_events:
        return {'reason': 'worker_exit_recorded', 'error_code': 'worker_execution_failed',
                'stage': 'worker_execution', 'answer': '执行进程因异常退出。已保存的执行记录和制品仍可查看。'}
    raise ValueError('worker exit record is required')


def _stage_goal_step_review(work, attempt_id, answer, product_refs, authority_refs):
    work['goal_mode'] = {**work['goal_mode'], 'state': 'waiting', 'reason': 'goal_review_pending'}
    work['goal_step_review'] = {'attempt_id': attempt_id, 'answer': answer[:4096],
                               'product_refs': list(product_refs[:64]), 'authority_refs': authority_refs}
    work.pop('goal_continuation', None)


def _recover_workflow_delivery(snapshot, original, payload, artifacts, *, terminal_failure=False):
    """Restore only the Work revision left by this recorded terminal event."""
    from .enterprise_context import TaskContext
    from .thread_work import project_work, settle_task_state, transition_work

    frozen = original['task_context_snapshot']
    interrupted = original['interrupted_work']
    if (frozen is None or not isinstance(interrupted, dict) or snapshot.run.state != 'open'
            or snapshot.current_attempt is not None or snapshot.pending_selection is not None
            or snapshot.pending_model_switch is not None):
        return snapshot, {}
    context = TaskContext.from_document(frozen)
    work = next((item for item in snapshot.works if item['work_id'] == context.binding.work_id), None)
    attempt_id = original['attempt_id']
    phase = original.get('phase', 'interrupted')
    if (work is None or work['status'] != phase or work.get('latest_attempt_id') != attempt_id
            or work['revision'] != interrupted.get('revision') or work['task_context'] != frozen):
        return snapshot, {}
    goal = work.get('goal_mode')
    submission = original['submission_snapshot'] or {}
    handoff = '_task_handoff' in submission
    goal_step = goal is not None and not handoff
    if goal_step:
        eligible = ('goal_plan' in work and 'goal_step_review' not in work
                    and goal['state'] == 'paused' and goal['reason'] == 'attempt_' + phase
                    and goal['last_settled_attempt_id'] == attempt_id)
    else:
        mission = submission.get('_mission')
        reference = next((ref for ref in reversed(snapshot.mission_refs)
                          if ref.get('work_id', work['work_id']) == work['work_id']), None)
        origin = {'thread_id': snapshot.thread_id}
        if reference is not None and 'work_id' in reference:
            origin['work_id'] = reference['work_id']
        bound_mission = (isinstance(mission, dict) and reference is not None
                         and mission['mission_id'] == reference['mission_id'] and mission['origin'] == origin)
        eligible = ('_mission_review' not in submission and
                    ((work.get('conversation_mode') and (mission is None or bound_mission))
                     or (handoff and (work.get('conversation_mode') or goal is not None))))
    if not eligible:
        return snapshot, {}
    if terminal_failure:
        if not goal_step:
            return snapshot, {'work_id': work['work_id'], 'work': project_work(snapshot, work)}
        from copy import deepcopy

        from .session_goal_plan import continue_after_failed_step

        restored = deepcopy(work)
        if not continue_after_failed_step(restored, attempt_id):
            _stage_goal_step_review(restored, attempt_id, '执行器已确认该步骤未完成。', [], [])
            restored['goal_step_review']['failed'] = True
        restored['revision'] += 1
        updated = replace(snapshot, works=tuple(restored if item is work else item for item in snapshot.works))
        return updated, {'work_id': restored['work_id'], 'work': project_work(updated, restored)}
    if goal is not None and handoff:
        # Handoffs on Goal Work enter as standalone user follow-ups.
        snapshot = replace(snapshot, works=tuple(
            {**item, 'goal_followup': True} if item['work_id'] == work['work_id'] else item
            for item in snapshot.works))
    updated, restored = transition_work(snapshot, context, attempt_id, 'completed')
    if restored is None:
        raise ThreadProtocolError('recovered attempt Work is unavailable')
    if goal_step:
        from .goal_receipts import goal_artifact_refs
        product_refs = list(goal_artifact_refs(artifacts))
        _stage_goal_step_review(restored, attempt_id, payload['answer'], product_refs, [])
    attempt = AttemptSnapshot(original['turn_id'], attempt_id, 'completed', None, snapshot.runtime_mode)
    return settle_task_state(updated, {'work_id': restored['work_id'], 'work': project_work(updated, restored)},
                             context, attempt, 'completed', original['submission_snapshot'],
                             payload.get('task_state_report'), payload.get('work_fulfillment'),
                             payload.get('work_application'))


def _prepare_terminal_transition(
    snapshot: ThreadSnapshot, claim: AttemptClaim, phase: str, payload: Mapping[str, Any],
    *, saved_product_refs: tuple[str, ...] = (),
) -> tuple[ThreadSnapshot, dict[str, Any], tuple[dict[str, Any], ...]]:
    """Compute the shared terminal outcome without changing storage or inputs.

    Each adapter validates its active lease under its own lock before calling
    this function, then commits capture seals, result parts and the terminal
    event with the returned snapshot in the same storage boundary.
    """
    from .session_verification import verify_owner
    verify_owner(snapshot, claim)
    from .answer_layout import checked_reader_payload
    payload = checked_reader_payload(payload, terminal=phase == 'completed')
    result_projections = _terminal_result_projections(payload, claim=claim, phase=phase)
    existing_result_ids = {item.result_id for item in snapshot.result_projections}
    if any(item.result_id in existing_result_ids for item in result_projections):
        raise ThreadProtocolError("result projection already exists")
    business_report = payload.get('task_state_report')
    public_payload = {key: value for key, value in payload.items()
                      if key not in {'task_state_report', 'work_fulfillment', 'work_application'}}
    # A saved answer can still leave an open Work obligation (including a
    # no-progress stop with zero counted gaps). Surface the committed verdict
    # on the terminal event as well as in the nested task state. Keep the
    # provenance and references of any admitted partial results untouched.
    fulfillment = payload.get('work_fulfillment')
    if phase == 'completed' and isinstance(fulfillment, Mapping) and fulfillment.get('outcome') == 'limited':
        public_payload['delivery_status'] = 'limited'
        public_payload.setdefault('limitation_code', 'native_work_limited')
    event_payload, projection_parts = _terminal_result_delivery(public_payload, result_projections)
    from .thread_work import settle_task_state, work_event_payload
    updated, work_payload = work_event_payload(
        replace(snapshot, current_attempt=None), claim.task_context,
        claim.attempt.attempt_id, phase)
    if phase == 'failed' and claim.task_context is not None:
        from .session_goal_plan import continue_after_failed_step, retry_unstarted_step
        from .thread_work import project_work
        work_id = claim.task_context.binding.work_id
        original = next((work for work in snapshot.works if work['work_id'] == work_id), None)
        if (original and 'goal_plan' in original and not original.get('goal_followup')
                and not original.get('cancel_requested') and 'pending_goal_control' not in original):
            work = next(item for item in updated.works if item['work_id'] == work_id)
            if retry_unstarted_step(work, claim.attempt.attempt_id, payload):
                work_payload['work'] = project_work(updated, work)
            elif (payload.get('error_code') != 'native_execution_outcome_unknown'
                  and (payload.get('outcome') or {}).get('execution_state') not in {'unknown', 'delivery_recovery_pending'}):
                if continue_after_failed_step(work, claim.attempt.attempt_id):
                    work_payload['work'] = project_work(updated, work)
                else:
                    answer = payload.get('answer') or payload.get('message')
                    _stage_goal_step_review(work, claim.attempt.attempt_id,
                        answer if isinstance(answer, str) and answer.strip() else '该步骤未交付结果。',
                        saved_product_refs, [])
                    work['goal_step_review']['failed'] = True
                    work_payload['work'] = project_work(updated, work)
    if phase == 'completed' and claim.task_context is not None and 'goal_proposal' in payload:
        from .goal_receipts import apply_terminal_goal_proposal
        original = next((work for work in snapshot.works
            if work['work_id'] == claim.task_context.binding.work_id), None)
        if original is None or 'goal_mode' not in original:
            raise ThreadProtocolError('goal proposal outside goal execution')
        if 'pending_goal_control' not in original:
            # Qualify against the running version, then retain the terminal Work
            # projection and message cursor prepared above in this transaction.
            try:
                from .structural_context import checked_authority_references
                trusted = [checked_authority_references(item) for item in payload.get('authority_references', ())]
                selected = {
                    ref for item in trusted for kind in ('result_refs', 'evidence_refs')
                    for ref in item[kind] if ref in payload.get(kind, ())}
                selected.update(ref for item in trusted for ref in item.get('context_refs', ()))
                qualified = apply_terminal_goal_proposal(snapshot, claim.task_context,
                    claim.attempt.attempt_id, payload['goal_proposal'],
                    saved_product_refs=saved_product_refs, saved_authority_refs=selected,
                    delivery_saved=isinstance(payload.get('answer'), str)
                    and bool(payload['answer'].strip()))
            except ValueError as error:
                raise ThreadProtocolError('invalid terminal goal proposal') from error
            source = next(work for work in qualified.works if work['work_id'] == original['work_id'])
            works = []
            for work in updated.works:
                if work['work_id'] == original['work_id']:
                    work = {**work, 'goal_mode': source['goal_mode']}
                    work.pop('goal_continuation', None)
                    if 'goal_continuation' in source:
                        work['goal_continuation'] = source['goal_continuation']
                    work_payload['work'] = work
                works.append(work)
            updated = replace(updated, works=tuple(works))
    if phase in ('completed', 'failed') and claim.task_context is not None and 'goal_proposal' not in payload:
        work_id = claim.task_context.binding.work_id
        original = next((work for work in snapshot.works if work['work_id'] == work_id), None)
        answer = payload.get('answer')
        if original and original.get('goal_followup') and 'goal_step_review' in original:
            work = next(item for item in updated.works if item['work_id'] == work_id)
            review = dict(work['goal_step_review'])
            followups = review.get('followups', [])
            review['followups'] = [*followups[-3:], {
                'instruction': claim.instruction[:1024], 'answer': answer[:2048] if isinstance(answer, str) else '',
                **({'failed': True} if phase == 'failed' else {}),
                'attempt_id': claim.attempt.attempt_id,
                'product_refs': list(saved_product_refs[:64]),
            }]
            review['product_refs'] = list(dict.fromkeys([
                *saved_product_refs, *review['product_refs']]))[:64]
            work['goal_step_review'] = review
        if (phase == 'completed' and original and 'goal_plan' in original and 'pending_goal_control' not in original
                and not original.get('goal_followup')
                and isinstance(answer, str) and answer.strip()):
            from .structural_context import checked_authority_references
            trusted = [checked_authority_references(item) for item in payload.get('authority_references', ())]
            authority_refs = sorted({
                ref for item in trusted for kind in ('context_refs', 'result_refs', 'evidence_refs')
                for ref in item.get(kind, ()) if kind == 'context_refs' or ref in payload.get(kind, ())
            })[:64]
            works = []
            for work in updated.works:
                if work['work_id'] == work_id:
                    _stage_goal_step_review(work, claim.attempt.attempt_id, answer,
                                            saved_product_refs, authority_refs)
                    from .thread_work import project_work
                    work_payload['work'] = project_work(updated, work)
                works.append(work)
            updated = replace(updated, works=tuple(works))
    updated, work_payload = settle_task_state(
        updated, work_payload, claim.task_context, claim.attempt, phase, claim.submission, business_report,
        payload.get('work_fulfillment'), payload.get('work_application'))
    updated = _result_projection_window(updated, result_projections)
    return updated, {**event_payload, **work_payload}, projection_parts


def _terminal_result_delivery(
    payload: Mapping[str, Any], projections: tuple[ResultProjection, ...],
) -> tuple[dict[str, Any], tuple[dict[str, Any], ...]]:
    """Keep each ledger event bounded without discarding admitted result data.

    Parts and the terminal manifest are committed in one service transaction.
    Existing small terminal events retain their public contract. Snapshot data
    remains complete; historical clients can retrieve the parts through the
    paged event or Attempt-record APIs.
    """
    document = dict(payload)
    document.pop("result_projection_manifest", None)
    if projections:
        document["result_projections"] = [item.to_document() for item in projections]
    if len(_canonical(document).encode("utf-8")) <= limits.event_bytes:
        return document, ()
    document.pop("result_projections", None)
    parts: list[dict[str, Any]] = []
    manifest = []
    for projection in projections:
        encoded = _canonical(projection.to_document())
        # JSON escaping can use six bytes per character. Keep envelope room.
        fragment_chars = max(1, min(limits.ui_result_part_chars, (limits.event_bytes - 512) // 6))
        fragments = [encoded[index:index + fragment_chars] for index in range(0, len(encoded), fragment_chars)]
        require_capacity('ui_result_part_count', len(fragments), phase='result_projection')
        manifest.append({"result_id": projection.result_id, "parts": len(fragments)})
        parts.extend({"result_id": projection.result_id, "part_index": index,
                      "parts": len(fragments), "data": fragment}
                     for index, fragment in enumerate(fragments))
    if manifest:
        document["result_projection_manifest"] = manifest
    _validate_bounded_json(document, name="attempt.payload", maximum=limits.event_bytes)
    for part in parts:
        _validate_bounded_json(part, name="projection.part", maximum=limits.event_bytes)
    return document, tuple(parts)


def _application_context_lock(snapshot: ThreadSnapshot) -> str | None:
    """Read the neutral application lock marker used by Case admission."""

    state = snapshot.application_state
    if not isinstance(state, Mapping):
        return None
    if state.get("context_locked") is True:
        return "case_context_locked"
    return None


def _application_case_active(snapshot: ThreadSnapshot) -> bool:
    state = snapshot.application_state
    if not isinstance(state, Mapping):
        return False
    execution = state.get("case_execution")
    if not isinstance(execution, Mapping):
        return False
    return execution.get("status") in {"created", "running", "waiting_step", "blocked"}


def _is_case_step_command(snapshot: ThreadSnapshot, command: Mapping[str, Any]) -> bool:
    if command["kind"] != "send_auto":
        return False
    payload = command["payload"]
    state = snapshot.application_state
    execution = state.get("case_execution") if isinstance(state, Mapping) else None
    if not isinstance(execution, Mapping) or execution.get("status") not in {
        "created", "running", "waiting_step",
    }:
        return False
    if set(payload) != {
        "text", "case_execution_id", "step_ordinal", "case_context",
        "step_instruction_digest",
    }:
        return False
    ordinal = payload.get("step_ordinal")
    if (
        not isinstance(payload.get("case_execution_id"), str)
        or payload["case_execution_id"] != execution.get("case_execution_id")
        or type(ordinal) is not int
        or ordinal != execution.get("current_step")
    ):
        return False
    steps = execution.get("steps")
    if (
        not isinstance(steps, list)
        or not 1 <= ordinal <= len(steps)
        or not isinstance(steps[ordinal - 1], Mapping)
        or steps[ordinal - 1].get("status") not in {"pending", "running"}
    ):
        return False
    context = execution.get("context")
    if not isinstance(context, Mapping) or payload.get("case_context") != dict(context):
        return False
    active_context = snapshot.professional_context
    if context != {
        "model_context_id": active_context.id,
        "model_id": active_context.model_id,
        "model_revision": active_context.model_revision,
        "selection_revision": active_context.selection_revision,
    }:
        return False
    instruction_digests = (
        state.get("case_step_instruction_digests")
        if isinstance(state, Mapping) else None
    )
    trusted_digest = None
    if isinstance(instruction_digests, list):
        for item in instruction_digests:
            if (
                isinstance(item, Mapping)
                and item.get("ordinal") == ordinal
                and isinstance(item.get("instruction_digest"), str)
            ):
                trusted_digest = item["instruction_digest"]
                break
    if trusted_digest is None or payload.get("step_instruction_digest") != trusted_digest:
        return False
    if not isinstance(payload.get("text"), str) or not payload["text"].strip():
        return False
    instruction_digest = hashlib.sha256(payload["text"].encode("utf-8")).hexdigest()
    if instruction_digest != trusted_digest:
        return False
    suffix = hashlib.sha256(
        f"{execution['case_execution_id']}:{ordinal}".encode(),
    ).hexdigest()[:24]
    return (
        command["command_id"] == f"case_step_{suffix}"
        and command["idempotency_key"] == f"case_step_idem_{suffix}"
    )


_GOAL_MAINTENANCE_COMMANDS = {'admit_goal_plan', 'fail_goal_plan', 'settle_goal_review', 'continue_goal', 'fail_goal_continuation'}


class ThreadNotFound(KeyError):
    """The requested Thread does not exist in the selected store."""


class ThreadResyncRequired(RuntimeError):
    """The requested cursor predates the retained canonical event window."""

    def __init__(self, snapshot: ThreadSnapshot) -> None:
        super().__init__("thread event cursor requires a verified snapshot")
        self.snapshot = snapshot


class ThreadExecutionError(RuntimeError):
    """An Attempt cannot be claimed or mutated by the supplied worker lease."""


class ThreadProtocolUpgradeRequired(RuntimeError):
    """The requested representation cannot carry this Thread."""


class ThreadService(Protocol):
    def list_action_proposals(self, thread_id, status, action_type, limit, after) -> dict: ...
    def resolve_action_proposal(self, thread_id, proposal_id, status, note) -> dict: ...
    def validate_preview_claim(self, thread_id: str, attempt_id: str, lease_token: str,
                               workspace_name: str) -> None: ...
    def read_thread_gateway(self, thread_id) -> dict | None: ...
    def submit_gateway_command(self, command, publication) -> CommandReceipt: ...
    def set_material_store(self, objects) -> None: ...
    """Persistence and admission operations required by the HTTP projection."""

    def create_thread(self, snapshot: ThreadSnapshot, *, workspace_name: str = DEFAULT_WORKSPACE) -> ThreadSnapshot: ...

    def require_workspace(self, thread_id: str, workspace_name: str = DEFAULT_WORKSPACE) -> None: ...

    def snapshot(self, thread_id: str) -> ThreadSnapshot: ...

    def catalog(self, thread_id: str) -> dict[str, object]: ...

    def input_catalog(self, thread_id: str) -> dict[str, object]: ...

    def set_input_catalog_provider(
        self, provider: Callable[[ThreadSnapshot], dict[str, object]],
    ) -> None: ...

    def is_family_available(self, family: str) -> bool: ...

    def read_models(self, thread_id: str) -> dict[str, Any]: ...

    def list_threads(self, *, before: str | None = None, limit: int = 20, archived: bool = False, workspace_name: str = DEFAULT_WORKSPACE) -> dict[str, Any]: ...

    def set_archived(self, thread_id: str, archived: bool) -> dict[str, Any]: ...
    def delete_thread(self, thread_id: str) -> None: ...

    def is_archived(self, thread_id: str) -> bool: ...

    def read_history(self, thread_id: str, *, before: int | None = None, limit: int = 128,
                     conversation: bool = False) -> dict[str, Any]: ...

    def read_network_events(self, thread_id: str, *, context_id: str | None = None, attempt_id: str | None = None) -> dict[str, Any]: ...

    def context_lock(self, thread_id: str) -> str | None: ...

    def read_events(self, thread_id: str, after_event_seq: int, *, protocol_version: int = 2) -> EventPage: ...

    def read_attempt_records(self, thread_id: str, attempt_id: str, *, after: int = 0,
                             limit: int = 32, observations_only: bool = False,
                             workspace_name: str | None = None) -> dict[str, Any]: ...

    def submit_command(self, command: Mapping[str, Any]) -> CommandReceipt: ...

    def record_rejected_command(
        self, command: Mapping[str, Any], *, rejection: str,
    ) -> CommandReceipt: ...

    def record_command_receipt(
        self, command: Mapping[str, Any], receipt: CommandReceipt,
    ) -> CommandReceipt: ...

    def apply_application_transition(
        self, transition: ThreadApplicationTransition,
    ) -> CommandReceipt: ...

    def active_application_threads(self, limit: int = 32) -> tuple[str, ...]: ...


@dataclass(frozen=True, slots=True)
class PriorResultReference:
    """A bounded retrieval candidate from an admitted prior Attempt."""

    result_ref: str
    evidence_refs: tuple[str, ...]
    capability_id: str
    attempt_id: str

    def __post_init__(self) -> None:
        try:
            validate_artifact_reference(self.result_ref, kind="result")
            for ref in self.evidence_refs:
                validate_artifact_reference(ref, kind="evidence")
        except (TypeError, ValueError) as exc:
            raise ThreadExecutionError("prior result retrieval candidate is invalid") from exc
        if (not isinstance(self.evidence_refs, tuple) or len(self.evidence_refs) > limits.context_references
                or not isinstance(self.capability_id, str) or not 0 < len(self.capability_id) <= 256
                or not isinstance(self.attempt_id, str) or not re.fullmatch(r"[a-z][a-z0-9_.:-]{0,127}", self.attempt_id)):
            raise ThreadExecutionError("prior result retrieval candidate is invalid")


def _prior_results_for_context(snapshot: ThreadSnapshot, *, allowed_attempt_ids: set[str] | None = None) -> tuple[PriorResultReference, ...]:
    if snapshot.active_model_context is None:
        return ()
    candidates: list[PriorResultReference] = []
    seen: set[str] = set()
    context = snapshot.professional_context
    for item in reversed(snapshot.result_projections):
        if allowed_attempt_ids is not None and item.attempt_id not in allowed_attempt_ids:
            continue
        if (item.result_ref is None or item.result_ref in seen or item.status not in {"completed", "partial"}
                or item.thread_id != snapshot.thread_id or item.run_id != snapshot.run.run_id
                or item.model_context_id != context.id or item.model_id != context.model_id
                or item.model_revision != context.model_revision
                or item.source.implementation_family != context.implementation_family):
            continue
        candidates.append(PriorResultReference(item.result_ref, item.evidence_refs, item.source.capability_id, item.attempt_id))
        seen.add(item.result_ref)
        require_capacity('context_references', len(candidates), phase='prior_results')
    return tuple(candidates)


def _visible_completed_attempts(conversation: ConversationContext,
                                allowed: set[str] | None) -> list[str]:
    return [message['attempt_id'] for message in conversation.messages
            if message['role'] == 'assistant' and message['status'] == 'completed'
            and (allowed is None or message['attempt_id'] in allowed)]


def _native_prior_context(prior, terminal_records) -> tuple[tuple[PriorResultReference, ...], tuple[str, ...], tuple[str, ...]]:
    from .structural_context import checked_authority_references

    receipts = {}
    standalone_evidence = {}
    contexts = {}
    for attempt_id, payload in terminal_records:
        for value in payload.get('authority_references', ()):
            receipt = checked_authority_references(value)
            if (not set(receipt['result_refs']).issubset(payload.get('result_refs', ()))
                    or not set(receipt['evidence_refs']).issubset(payload.get('evidence_refs', ()))):
                raise ThreadExecutionError('saved authority receipt is outside the terminal admission')
            if not receipt['result_refs']:
                standalone_evidence.update(dict.fromkeys(receipt['evidence_refs']))
            contexts.update(dict.fromkeys(receipt.get('context_refs', ())))
            for ref in receipt['result_refs']:
                existing = receipts.get(ref)
                if existing is None or (not existing.evidence_refs and receipt['evidence_refs']):
                    receipts[ref] = PriorResultReference(
                        ref, tuple(receipt['evidence_refs']), receipt['capability_id'], attempt_id)
    for item in prior:
        receipts.setdefault(item.result_ref, item)
    require_capacity('context_references', len(receipts), phase='prior_results')
    require_capacity('context_references', len(standalone_evidence), phase='prior_evidence')
    require_capacity('context_references', len(contexts), phase='prior_context')
    return tuple(receipts.values()), tuple(standalone_evidence), tuple(contexts)


def _legacy_authority_receipts(records):
    from .tool_execution_receipt import checked_execution_receipt

    receipts = {}
    for payload in records:
        task_id = payload.get('task_id')
        if (payload.get('native_type') != 'tool_execution_end' or payload.get('is_error') is not False
                or not isinstance(task_id, str) or not re.fullmatch(r'pi-[a-f0-9]{64}', task_id)):
            continue
        receipt = checked_execution_receipt((payload.get('activity') or {}).get('execution_receipt'),
                                            task_id=task_id, call_id=payload.get('tool_call_id'))
        if receipt is not None and [event['phase'] for event in receipt['events']] == [
                'submitted', 'queued', 'acquired', 'execution_started', 'execution_ended', 'released']:
            receipts.setdefault(task_id, receipt)
        if len(receipts) == 4:
            break
    return tuple(receipts.values())


def _result_projection_window(snapshot: ThreadSnapshot, additions: tuple[ResultProjection, ...]) -> ThreadSnapshot:
    """Bound the active catalog, with explicit metadata; the ledger retains all results."""
    catalog = snapshot.result_projections + additions
    omitted = max(0, len(catalog) - limits.ui_result_projection_count)
    if not omitted:
        return replace(snapshot, result_projections=catalog)
    state = dict(snapshot.application_state or {})
    context_id = None if snapshot.active_model_context is None else snapshot.active_model_context.id
    previous = state.get('result_projection_history')
    prior_count = (previous.get('omitted_count', 0) if isinstance(previous, Mapping)
                   and previous.get('model_context_id') == context_id else 0)
    if type(prior_count) is not int or prior_count < 0:
        prior_count = 0
    state['result_projection_history'] = {'omitted_count': prior_count + omitted, 'has_more': True,
                                          'model_context_id': context_id}
    return replace(snapshot, result_projections=catalog[-limits.ui_result_projection_count:], application_state=state)


@dataclass(frozen=True, slots=True)
class PreviousInstruction:
    """Bounded reader text from the saved Context; never calculation evidence."""

    attempt_id: str
    instruction: str
    answer: str
    phase: str
    model_context: ModelContextSnapshot | None = None
    instruction_truncated: bool = False
    answer_truncated: bool = False

    def __post_init__(self) -> None:
        _identifier(self.attempt_id, name="previous_instruction.attempt_id")
        if self.model_context is not None and not isinstance(self.model_context, ModelContextSnapshot):
            raise ThreadExecutionError("previous instruction model context is invalid")
        if (not isinstance(self.instruction, str) or not self.instruction or len(self.instruction) > limits.previous_instruction_chars
                or not isinstance(self.answer, str) or len(self.answer) > limits.previous_instruction_chars
                or type(self.instruction_truncated) is not bool or type(self.answer_truncated) is not bool
                or self.phase not in {"completed", "failed", "cancelled", "interrupted"}):
            raise ThreadExecutionError("previous instruction is invalid")


def _previous_instruction_from_events(events: list[EventEnvelope], attempts: Mapping[str, Any],
                                      context: ModelContextSnapshot | None, source_attempt_id: str | None = None) -> PreviousInstruction | None:
    terminal = next((event for event in reversed(events) if
        (event.attempt_id == source_attempt_id if source_attempt_id is not None else context is not None and event.model_context_id == context.id)
        and event.event_type in {"attempt_completed", "attempt_failed", "attempt_cancelled", "attempt_interrupted"}), None)
    if terminal is None or terminal.attempt_id is None:
        return None
    record = attempts.get(terminal.attempt_id)
    if record is None:
        return None
    answer = terminal.payload.get("answer")
    truncated = False
    if not isinstance(answer, str):
        deltas = [item for item in events if item.attempt_id == terminal.attempt_id and item.event_type == 'assistant_text_delta']
        truncated = len(deltas) > limits.previous_instruction_delta_items
        answer = ''.join(str(item.payload.get('text', ''))[:limits.previous_instruction_chars + 1]
                         for item in deltas[:limits.previous_instruction_delta_items])
    return PreviousInstruction(terminal.attempt_id, record['instruction'][:limits.previous_instruction_chars],
                               answer[:limits.previous_instruction_chars], record['attempt'].phase,
                               record.get('model_context') if source_attempt_id else None,
                               len(record['instruction']) > limits.previous_instruction_chars,
                               truncated or len(answer) > limits.previous_instruction_chars)


def _previous_instruction_from_postgres(connection: psycopg.Connection[dict[str, Any]], thread_id: str,
                                        context: ModelContextSnapshot | None, source_attempt_id: str | None = None) -> PreviousInstruction | None:
    row = connection.execute("""SELECT a.attempt_id, a.phase, a.instruction,
        COALESCE(r.payload->>'answer', e.payload->>'answer') AS answer,
        a.model_context_snapshot FROM capstone_thread_events e
        JOIN capstone_thread_attempts a ON a.thread_id = e.thread_id AND a.attempt_id = e.attempt_id
        LEFT JOIN capstone_thread_events r ON r.thread_id=e.thread_id AND r.attempt_id=e.attempt_id
          AND r.event_type='attempt_delivery_recovered' AND r.visibility='public'
        WHERE e.thread_id = %s AND ((%s::text IS NULL AND e.model_context_id = %s) OR e.attempt_id = %s) AND e.visibility = 'public'
        AND e.event_type IN ('attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted')
        ORDER BY e.event_seq DESC LIMIT 1""", (thread_id, source_attempt_id, None if context is None else context.id, source_attempt_id)).fetchone()
    if row is None:
        return None
    answer = row["answer"]
    truncated = False
    if answer is None:
        deltas = connection.execute("""SELECT substring(payload->>'text' FOR %s) AS text FROM capstone_thread_events
            WHERE thread_id = %s AND attempt_id = %s
            AND event_type = 'assistant_text_delta' AND visibility = 'public' ORDER BY event_seq LIMIT %s""",
            (limits.previous_instruction_chars + 1, thread_id, row['attempt_id'], limits.previous_instruction_delta_items + 1)).fetchall()
        truncated = len(deltas) > limits.previous_instruction_delta_items
        answer = ''.join(item['text'] or '' for item in deltas[:limits.previous_instruction_delta_items])
    source_context = ModelContextSnapshot.from_document(row["model_context_snapshot"]) if source_attempt_id and row["model_context_snapshot"] else None
    return PreviousInstruction(row['attempt_id'], row['instruction'][:limits.previous_instruction_chars],
                               answer[:limits.previous_instruction_chars], row['phase'], source_context,
                               len(row['instruction']) > limits.previous_instruction_chars,
                               truncated or len(answer) > limits.previous_instruction_chars)


def _selected_task_from_postgres(connection: psycopg.Connection[dict[str, Any]], thread_id: str,
                                 attempt_id: str) -> str | None:
    row = connection.execute("""SELECT COALESCE(payload->>'source_attempt_id', payload->'payload'->>'source_attempt_id') AS source
        FROM capstone_thread_events WHERE thread_id = %s AND attempt_id = %s
        AND event_type IN ('command_accepted', 'mission_review_requested') ORDER BY event_seq LIMIT 1""", (thread_id, attempt_id)).fetchone()
    return row["source"] if row else None


def _conversation_model_object(context: object, context_id: str | None) -> dict[str, str] | None:
    """Use saved ledger identity only; legacy absent metadata stays absent."""
    if isinstance(context, Mapping):
        try:
            context = ModelContextSnapshot.from_document(context)
        except ThreadProtocolError:
            return None
    if not isinstance(context, ModelContextSnapshot) or context.id != context_id:
        return None
    return {"object_id": context.id, "model_id": context.model_id,
            "model_revision": context.model_revision, "implementation_family": context.implementation_family}


def _conversation_from_events(events: list[EventEnvelope], attempts: Mapping[str, Any],
                              thread_id: str, cutoff: int, *, investigation=None) -> ConversationContext:
    from .session_control import history_inputs
    rows = []
    for event in events:
        if (event.thread_id != thread_id or event.event_seq > cutoff or event.visibility != "public"
                or event.attempt_id is None
                or event.event_type not in {"attempt_completed", "attempt_failed", "attempt_cancelled", "attempt_interrupted"}):
            continue
        record = attempts.get(event.attempt_id)
        if record is None:
            continue
        owner = (record.get('submission') or {}).get('_debug_investigation')
        if owner is not None and owner != investigation:
            continue
        answer = event.payload.get("answer")
        if event.event_type == "attempt_completed" and not isinstance(answer, str):
            answer = "".join(item.payload.get("text", "") for item in events
                if item.thread_id == thread_id and item.attempt_id == event.attempt_id
                and item.visibility == "public" and item.event_seq <= event.event_seq
                and item.event_type == "assistant_text_delta")
        rows.append({"turn_id": event.turn_id, "attempt_id": event.attempt_id,
                     "model_context_id": event.model_context_id, "status": event.event_type.removeprefix("attempt_"),
                     "instruction": (None if (record.get('submission') or {}).get('_mission_review') else
                         (record.get('submission') or {}).get('input', {}).get('text', record["instruction"])), "answer": answer,
                     "admitted_instructions": history_inputs(event.attempt_id, event.payload.get("work"), [
                         dict(item.payload) for item in events
                         if item.thread_id == thread_id and item.attempt_id == event.attempt_id
                         and item.visibility == 'public' and item.event_seq <= event.event_seq
                         and item.event_type == 'instruction_admitted']),
                     "object": _conversation_model_object(record.get("model_context"), event.model_context_id)})
    return project_conversation(rows, cutoff)


def _conversation_from_postgres(connection: psycopg.Connection[dict[str, Any]], thread_id: str,
                                cutoff: int, *, work_id: str | None = None, investigation=None) -> ConversationContext:
    from .session_control import history_inputs
    rows = connection.execute("""SELECT e.turn_id, e.attempt_id, e.model_context_id,
        CASE WHEN r.event_seq IS NOT NULL THEN 'completed'
            ELSE replace(e.event_type, 'attempt_', '') END AS status,
        CASE WHEN a.submission_snapshot ? '_mission_review' THEN NULL
            ELSE COALESCE(a.submission_snapshot->'input'->>'text', a.instruction) END AS instruction,
        COALESCE(r.payload->>'answer', e.payload->>'answer') AS answer,
        COALESCE(r.payload->'work', e.payload->'work') AS terminal_work,
        e.event_seq, a.model_context_snapshot FROM capstone_thread_events e JOIN capstone_thread_attempts a
        ON a.thread_id = e.thread_id AND a.attempt_id = e.attempt_id
        LEFT JOIN capstone_thread_events r ON r.thread_id=e.thread_id AND r.attempt_id=e.attempt_id
          AND r.event_type='attempt_delivery_recovered' AND r.visibility='public' AND r.event_seq <= %s
        WHERE e.thread_id = %s AND e.event_seq <= %s AND e.visibility = 'public'
        AND (COALESCE(a.submission_snapshot->>'_debug_investigation', a.submission_snapshot->>'_debug_history') IS NULL OR COALESCE(a.submission_snapshot->>'_debug_investigation', a.submission_snapshot->>'_debug_history') = %s)
        AND (%s::text IS NULL OR a.task_context_snapshot->'binding'->>'work_id' = %s)
        AND e.event_type IN ('attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted')
        ORDER BY e.event_seq DESC LIMIT %s""", (cutoff, thread_id, cutoff, investigation, work_id, work_id, limits.history_turn_count + 1)).fetchall()
    for row in rows:
        row['admitted_instructions'] = [item['payload'] for item in connection.execute("""SELECT payload
            FROM capstone_thread_events WHERE thread_id=%s AND attempt_id=%s
            AND event_seq <= %s AND visibility='public' AND event_type='instruction_admitted'
            ORDER BY event_seq""", (thread_id, row['attempt_id'], row['event_seq'])).fetchall()]
        row['admitted_instructions'] = history_inputs(
            row['attempt_id'], row.pop('terminal_work'), row['admitted_instructions'])
        row["object"] = _conversation_model_object(row["model_context_snapshot"], row["model_context_id"])
        if row["status"] == "completed" and row["answer"] is None:
            deltas = connection.execute("""SELECT payload->>'text' AS text FROM capstone_thread_events
                WHERE thread_id = %s AND attempt_id = %s AND event_seq <= %s
                AND visibility = 'public' AND event_type = 'assistant_text_delta' ORDER BY event_seq""",
                (thread_id, row["attempt_id"], row["event_seq"])).fetchall()
            row["answer"] = "".join(item["text"] or "" for item in deltas)
    return project_conversation(list(reversed(rows)), cutoff)


def _attempt_conversation_document(connection: psycopg.Connection[dict[str, Any]],
                                   attempt: Mapping[str, Any]) -> dict[str, object]:
    saved = attempt["conversation_context_snapshot"]
    if saved is not None:
        return ConversationContext.from_document(saved).to_document()
    accepted = connection.execute("""SELECT event_seq - 1 AS cutoff FROM capstone_thread_events
        WHERE thread_id = %s AND attempt_id = %s AND event_type = 'command_accepted'
        ORDER BY event_seq LIMIT 1""", (attempt["thread_id"], attempt["attempt_id"])).fetchone()
    if accepted is None:
        raise ThreadExecutionError("attempt acceptance event is unavailable")
    return _conversation_from_postgres(connection, attempt["thread_id"], accepted["cutoff"]).to_document()


@dataclass(frozen=True, slots=True)
class AttemptClaim:
    """One immutable Attempt leased to exactly one Harness worker."""

    thread_id: str
    run_id: str
    attempt: AttemptSnapshot
    kind: str
    instruction: str
    model_context_id: str | None
    selection_revision: str | None
    lease_token: str
    model_context: ModelContextSnapshot | None
    turn_plan: TurnPlan | None = None
    application_catalog: Mapping[str, object] | None = None
    prior_results: tuple[PriorResultReference, ...] = ()
    prior_evidence_refs: tuple[str, ...] = field(default=(), kw_only=True)
    legacy_authority_receipts: tuple[Mapping, ...] = field(default=(), kw_only=True)
    prior_context_refs: tuple[str, ...] = field(default=(), kw_only=True)
    prior_gateway_operations: tuple[Mapping, ...] = field(default=(), kw_only=True)
    previous_instruction: PreviousInstruction | None = None
    conversation_context: ConversationContext = ConversationContext()
    submission: Mapping[str, Any] | None = None
    research_generation: str | None = None
    selected_task_reader: SelectedTaskRecordReader | None = None
    resource_reader: Any = None
    started_at: str | None = None
    task_context: TaskContext | None = None
    workspace_name: str = DEFAULT_WORKSPACE

    @property
    def professional_context(self) -> ModelContextSnapshot:
        if self.model_context is None:
            raise ThreadExecutionError('professional attempt requires a model context')
        return self.model_context

    def __post_init__(self) -> None:
        normalize_workspace_name(self.workspace_name)
        if self.task_context is not None:
            from .enterprise_context import TaskContext
            if (not isinstance(self.task_context, TaskContext)
                    or self.task_context.binding.thread_id != self.thread_id
                    or self.task_context.model_contexts != (() if self.model_context is None else (self.model_context,))):
                raise ThreadExecutionError('attempt Work model snapshot is inconsistent')
        if not isinstance(self.conversation_context, ConversationContext):
            raise ThreadExecutionError("attempt conversation context is invalid")
        if self.previous_instruction is not None and not isinstance(self.previous_instruction, PreviousInstruction):
            raise ThreadExecutionError("attempt previous instruction is invalid")
        if isinstance(self.prior_results, tuple):
            require_capacity('context_references', len(self.prior_results), phase='attempt_claim')
        if not isinstance(self.prior_results, tuple) or any(not isinstance(item, PriorResultReference) for item in self.prior_results):
            raise ThreadExecutionError("attempt prior results are invalid")
        if not isinstance(self.prior_evidence_refs, tuple):
            raise ThreadExecutionError('attempt prior evidence is invalid')
        require_capacity('context_references', len(self.prior_evidence_refs), phase='attempt_claim')
        for reference in self.prior_evidence_refs:
            validate_artifact_reference(reference, kind='evidence')
        if self.model_context is None:
            from .native_conversation import validate_binding
            validate_binding((self.submission or {}).get('_native_execution'))
            if (self.task_context is None or self.model_context_id is not None
                    or self.selection_revision is not None or self.attempt.target_model_context_id is not None):
                raise ThreadExecutionError('native attempt has inconsistent model identity')
        elif (
            self.model_context.id != self.model_context_id
            or self.model_context.selection_revision != self.selection_revision
            or self.attempt.target_model_context_id != self.model_context_id
        ):
            raise ThreadExecutionError("attempt claim model context is inconsistent")
        if self.application_catalog is not None:
            _validate_bounded_json(
                self.application_catalog,
                name="attempt.application_catalog",
                maximum=limits.control_document_bytes,
            )


class ThreadExecutionService(ThreadService, Protocol):
    """Durable Attempt operations used by the Harness worker."""

    def claim_attempt(
        self,
        worker_id: str,
        lease_seconds: int,
        implementation_family: str | None = None,
        *,
        execution_lane: str | None = None,
        owner_node_id: str | None = None,
    ) -> AttemptClaim | None: ...

    def release_attempt_for_domain(self, claim: AttemptClaim, implementation_family: str,
                                   execution: Mapping[str, object] | None = None) -> None: ...

    def freeze_attempt_input(self, claim: AttemptClaim, document: Mapping[str, Any] | None = None) -> dict[str, Any] | None: ...

    def freeze_attempt_decision(self, claim: AttemptClaim, document: Mapping[str, Any] | None) -> dict[str, Any] | None: ...

    def renew_attempt(self, claim: AttemptClaim, lease_seconds: int) -> bool: ...

    def cancel_requested(self, claim: AttemptClaim) -> bool: ...

    def peek_instructions(self, claim: AttemptClaim) -> tuple[dict, ...]: ...

    def reserve_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None: ...

    def acknowledge_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None: ...

    def rollback_selection_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool: ...

    def rollback_context_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool: ...

    def interrupt_expired_attempts(self) -> int: ...

    def append_runtime_event(
        self, claim: AttemptClaim, *, event_type: str, payload: Mapping[str, Any],
        visibility: str = "public",
    ) -> EventEnvelope: ...

    def finish_attempt(
        self, claim: AttemptClaim, *, phase: str, payload: Mapping[str, Any],
    ) -> ThreadSnapshot: ...


_EXECUTION_LANE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_EXECUTOR_NODE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _identifier(value: Any, *, name: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ThreadProtocolError(f"{name} is invalid")
    return value


def _checked_execution_lane(value: str | None) -> str:
    lane = "default" if value is None else value
    if not isinstance(lane, str) or not _EXECUTION_LANE.fullmatch(lane):
        raise ValueError("execution lane is invalid")
    return lane


def _checked_executor_node(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _EXECUTOR_NODE.fullmatch(value):
        raise ValueError("executor node is invalid")
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _next_selection_revision(current: str, event_seq: int) -> str:
    prefix, separator, suffix = current.rpartition("_")
    if separator and suffix.isdigit():
        return f"{prefix}_{int(suffix) + 1}"
    return f"sel_{event_seq + 1}"


def _canonical(value: Mapping[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def _thread_catalog_document(
    model_catalog: ThreadModelCatalog | None,
    capability_catalog: ThreadCapabilityCatalog | None,
    available_families: frozenset[str] | None = None,
) -> dict[str, object]:
    """Project only bounded selector metadata from application-owned catalogs."""

    models: list[dict[str, object]] = []
    families: set[str] = set()
    list_entries = getattr(model_catalog, "list_entries", None)
    if callable(list_entries):
        entries = tuple(cast(Any, list_entries)())
        require_capacity('resource_profile_items', len(entries), phase='model_catalog')
        for entry in entries:
            model_id = getattr(entry, "model_id", None)
            authority_model_ref = getattr(entry, "authority_model_ref", None)
            display_name = getattr(entry, "display_name", None)
            diagram_provider_id = getattr(entry, "diagram_provider_id", None)
            implementation_family = getattr(entry, "implementation_family", None)
            if not all(
                isinstance(value, str) and value.strip()
                for value in (model_id, authority_model_ref, display_name, diagram_provider_id, implementation_family)
            ):
                continue
            family_name = cast(str, implementation_family)
            families.add(family_name)
            worker_available = available_families is None or family_name in available_families
            available = worker_available and getattr(entry, "available", True)
            reason = "worker_unavailable" if not worker_available else getattr(entry, "unavailable_reason", None)
            catalog_group = getattr(entry, "catalog_group", None)
            models.append({
                "model_id": model_id,
                "authority_model_ref": authority_model_ref,
                "display_name": display_name,
                "diagram_provider_id": diagram_provider_id,
                "implementation_family": implementation_family,
                "available": available,
                **({"catalog_group": catalog_group} if isinstance(catalog_group, str) and catalog_group.strip() else {}),
                **({"unavailable_reason": reason or "model_unavailable"} if not available else {}),
            })

    profiles: dict[tuple[str, str], dict[str, object]] = {}
    list_profiles = getattr(capability_catalog, "profiles_for_family", None)
    if callable(list_profiles):
        for family in sorted(families):
            for info in tuple(cast(Any, list_profiles)(family)):
                descriptor = getattr(info, "descriptor", None)
                profile_id = getattr(descriptor, "profile_id", None)
                profile_version = getattr(descriptor, "profile_version", None)
                display_name = getattr(info, "display_name", None)
                implementation_families = getattr(info, "implementation_families", None)
                if (
                    not isinstance(profile_id, str)
                    or not isinstance(profile_version, str)
                    or not isinstance(display_name, str)
                    or not isinstance(implementation_families, tuple)
                    or not all(isinstance(item, str) and item.strip() for item in implementation_families)
                ):
                    continue
                profiles[(profile_id, profile_version)] = {
                    "profile_id": profile_id,
                    "profile_version": profile_version,
                    "display_name": display_name,
                    "implementation_families": list(implementation_families),
                }

    require_capacity('resource_profile_items', len(profiles), phase='capability_catalog')
    return {
        "schema": "capstone-thread-catalog/1",
        "work_context_reset": True,
        "task_followup_binding": True,
        "models": models,
        "profiles": [profiles[key] for key in sorted(profiles)],
    }


def _validate_json(value: Any, *, name: str) -> None:
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise ThreadProtocolError(f"{name} is not JSON") from None


def _validate_bounded_json(value: Any, *, name: str, maximum: int) -> None:
    _validate_json(value, name=name)
    actual = len(_canonical(value).encode('utf-8'))
    if maximum == limits.event_bytes:
        require_capacity('event_bytes', actual, phase=name)
    elif maximum == limits.command_bytes:
        require_capacity('command_bytes', actual, phase=name)
    elif maximum == limits.control_document_bytes:
        require_capacity('control_document_bytes', actual, phase=name)
    if len(_canonical(value).encode("utf-8")) > maximum:
        raise ThreadProtocolError(f"{name} is too large")


def saved_task_diagram_inputs(service, thread_id, attempt_id, *, focused=False):
    """Read the versioned projection inputs of one completed, model-free Attempt."""
    from .structural_context import checked_authority_references
    tool_records = []
    if isinstance(service, InMemoryThreadService):
        with service._lock:
            row = dict(service._attempts.get(attempt_id) or {})
            event = next((e for e in reversed(service._events) if e.thread_id == thread_id
                and e.attempt_id == attempt_id and e.event_type == 'attempt_completed'
                and e.model_context_id is None), None)
            if event is None:
                raise ValueError('task diagram source unavailable')
            row.update(payload=event.payload, submission_snapshot=row.get('submission'))
            if focused:
                tool_records = [e.payload for e in service._events if e.thread_id == thread_id
                                and e.attempt_id == attempt_id and e.event_type == 'runtime_event'
                                and e.visibility == 'public' and e.event_seq < event.event_seq][-256:]
    else:
        with service._connect() as connection:
            row = connection.execute("""SELECT e.payload,a.intent_input_snapshot,a.submission_snapshot
                FROM capstone_thread_attempts a JOIN capstone_thread_events e
                ON a.thread_id=e.thread_id AND a.run_id=e.run_id AND a.attempt_id=e.attempt_id
                WHERE a.thread_id=%s AND a.attempt_id=%s AND a.phase='completed'
                AND a.model_context_snapshot IS NULL AND e.event_type='attempt_completed'""",
                (thread_id, attempt_id)).fetchone()
            if focused and row is not None:
                tool_records = [entry['payload'] for entry in reversed(connection.execute(
                    """SELECT payload FROM capstone_thread_events
                    WHERE thread_id=%s AND attempt_id=%s AND event_type='runtime_event'
                    AND visibility='public'
                    AND payload->>'native_type' IN ('tool_execution_start', 'tool_execution_end')
                    ORDER BY event_seq DESC LIMIT 256""", (thread_id, attempt_id)).fetchall())]
        if row is None:
            raise ValueError('task diagram source unavailable')
    payload = row['payload']
    references = [checked_authority_references(item) for item in payload.get('authority_references', ())]
    if not references or any(not set(item[key]) <= set(payload.get(key, ())) for item in references
                             for key in ('result_refs', 'evidence_refs')):
        raise ValueError('task diagram references are unavailable')
    structural = (row.get('intent_input_snapshot') or {}).get('resources', {}).get('structural_context')
    catalog = (row.get('submission_snapshot') or {}).get('_application_catalog')
    if not focused:
        return structural, catalog, None, references, []
    return structural, catalog, None, references, _saved_diagram_tool_calls(tool_records)


def _saved_diagram_tool_calls(records):
    """Recover complete inputs only for successful, owner-receipted native calls."""
    from .tool_execution_receipt import checked_execution_receipt

    inputs = {}
    calls = []
    for record in records:
        name, task, call = (record.get(key) for key in ('tool_name', 'task_id', 'tool_call_id'))
        if not all(isinstance(item, str) and 0 < len(item) <= 256 for item in (name, task, call)):
            continue
        key = (task, call, name)
        activity = record.get('activity')
        if not isinstance(activity, Mapping):
            continue
        kind = record.get('native_type')
        if kind == 'tool_execution_start':
            excerpt = activity.get('input_excerpt')
            if isinstance(excerpt, str) and len(excerpt) <= 640:
                inputs[key] = excerpt
        if kind == 'tool_execution_end' and record.get('is_error') is False and key in inputs:
            try:
                owner = checked_execution_receipt(activity.get('execution_receipt'), task_id=task, call_id=call)
                if owner is None or not any(item['phase'] == 'execution_ended' for item in owner['events']):
                    continue
                arguments = json.loads(inputs.pop(key))
            except ValueError:
                continue
            if isinstance(arguments, dict):
                calls.append({'name': name, 'arguments': arguments})
    return calls[-32:]


def _validate_runtime_payload(event_type: str, payload: Mapping[str, Any], claim: AttemptClaim) -> None:
    if event_type == 'attempt_native_recovery_checked':
        raise ThreadProtocolError('native recovery observations require the recovery transaction')
    if event_type == 'research_state_updated' and claim.task_context is not None:
        if (payload.get('task_context') != claim.task_context.to_document()
                or payload.get('research_id') != claim.task_context.binding.research_id):
            raise ThreadProtocolError('research event does not match the accepted Work snapshot')
    if {'work_id', 'work'} & payload.keys():
        raise ThreadProtocolError('runtime events cannot set host Work state')
    if event_type != "network_diagram":
        _validate_bounded_json(payload, name="event.payload", maximum=limits.event_bytes)
        return
    _validate_bounded_json(payload, name="event.payload", maximum=limits.control_document_bytes)
    if set(payload) != {"diagram"}:
        raise ThreadProtocolError("network diagram payload is invalid")
    try:
        diagram = normalize_network_diagram(payload["diagram"])
    except CapacityExceeded:
        raise
    except (TypeError, ValueError) as error:
        raise ThreadProtocolError("network diagram payload is invalid") from error
    if claim.model_context is not None and (diagram["model"]["id"] != claim.professional_context.model_id or
            diagram["model"]["revision"] != claim.professional_context.model_revision):
        raise ThreadProtocolError("network diagram does not match the claimed model")


def _bounded_event_page(thread_id: str, after: int, last: int, events: tuple[EventEnvelope, ...]) -> EventPage:
    selected: list[EventEnvelope] = []
    size = 1024
    for event in events[:limits.history_page_items]:
        event = reader_event(event)
        event_size = len(_canonical(event.to_document()).encode("utf-8")) + 2
        if size + event_size > limits.event_page_bytes:
            if not selected:
                require_capacity('event_page_bytes', size + event_size, phase='event_page')
            break
        selected.append(event)
        size += event_size
    cursor = selected[-1].event_seq if selected else after
    return EventPage(thread_id, after, cursor, bool(selected and cursor < last), tuple(selected))


def _validate_attempt_cursor(attempt_id: str, after: int, limit: int) -> None:
    _identifier(attempt_id, name="attempt_id")
    if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= limits.history_page_items:
        raise ThreadProtocolError("attempt record cursor is invalid")


def _attempt_records_page(thread_id: str, attempt_id: str, instruction: str,
                          context: dict[str, Any] | None, events: tuple[EventEnvelope, ...],
                          after: int, limit: int) -> dict[str, Any]:
    page = _bounded_event_page(thread_id, after, events[-1].event_seq if events else after, events[:limit])
    documents = [event.to_document() for event in page.events]
    cursor = page.events[-1].event_seq if page.events else after
    return {"schema": "capstone-attempt-records/1", "thread_id": thread_id,
            "attempt_id": attempt_id, "instruction": instruction, "model_context": context,
            "events": documents, "next_after": cursor,
            "has_more": bool(events and cursor < events[-1].event_seq)}


def _admission_rejection(command: Mapping[str, Any]) -> str | None:
    """Return a bounded semantic rejection before a command enters the ledger."""

    if command["kind"] in _CONTROL_COMMAND_KINDS:
        payload = command["payload"]
        if command["kind"] == "switch_runtime":
            if set(payload) != {"runtime_mode"} or payload["runtime_mode"] not in ("capstone", "pi_reference"):
                return "runtime_mode_invalid"
        elif command["kind"] == "cancel_live_attempt":
            if set(payload) != {"attempt_id"}:
                return "cancel_target_required"
            if not isinstance(payload["attempt_id"], str) or not _IDENTIFIER.fullmatch(payload["attempt_id"]):
                return "cancel_target_invalid"
        elif command["kind"] == "retry_new_attempt":
            if set(payload) not in ({"turn_id"}, {"attempt_id"}):
                return "retry_target_required"
            target = next(iter(payload.values()))
            if not isinstance(target, str) or not _IDENTIFIER.fullmatch(target):
                return "retry_target_invalid"
        elif command["kind"] in {"activate_model", "close_model"}:
            if set(payload) != {"entry_id"} or not isinstance(payload["entry_id"], str) or not _IDENTIFIER.fullmatch(payload["entry_id"]):
                return "model_target_invalid"
        elif command["kind"] in {"switch_model", "reopen_model_context", "open_model"}:
            required = {"model_id", "reason"} if command["kind"] == "reopen_model_context" else {"model_id"}
            allowed = [required, required | {"model_revision"}] if command["kind"] == "open_model" else [required]
            if set(payload) not in allowed:
                return "model_target_required"
            if "model_revision" in payload and (not isinstance(payload["model_revision"], str) or not payload["model_revision"].strip() or len(payload["model_revision"]) > 256):
                return "model_target_invalid"
            if not isinstance(payload["model_id"], str):
                return "model_target_invalid"
            try:
                validate_model_id(payload["model_id"])
            except ValueError:
                return "model_target_invalid"
            if command["kind"] == "reopen_model_context":
                reason = payload.get("reason")
                if (
                    not isinstance(reason, str) or not reason.strip()
                    or len(reason) > 256 or "\n" in reason or "\r" in reason
                ):
                    return "fresh_context_reason_invalid"
        elif command["kind"] in {"enable_profile", "disable_profile"}:
            if set(payload) != {"profile_id", "profile_version"}:
                return "profile_reference_required"
            if (
                not isinstance(payload["profile_id"], str)
                or not _IDENTIFIER.fullmatch(payload["profile_id"])
                or not isinstance(payload["profile_version"], str)
                or not payload["profile_version"]
            ):
                return "profile_reference_invalid"
        else:
            if set(payload) != {"enabled_profiles"} or not isinstance(payload["enabled_profiles"], list):
                return "selection_required"
            for entry in payload["enabled_profiles"]:
                if (
                    not isinstance(entry, dict)
                    or set(entry) != {"profile_id", "profile_version"}
                    or not isinstance(entry["profile_id"], str)
                    or not _IDENTIFIER.fullmatch(entry["profile_id"])
                    or not isinstance(entry["profile_version"], str)
                    or not entry["profile_version"]
                ):
                    return "selection_invalid"
            try:
                ModelCapabilitySelection(tuple(
                    (entry["profile_id"], entry["profile_version"])
                    for entry in payload["enabled_profiles"]
                ))
            except (TypeError, ValueError):
                return "selection_invalid"
        return None
    if command["kind"] not in _MESSAGE_COMMAND_KINDS:
        return "unsupported_command"
    if command["payload"].get("work_mode") == "answer_only" and command.get("schema") != "capstone-command/2":
        return "invalid_input"
    if "alignment_response" in command["payload"] and command.get("schema") != "capstone-command/2":
        return "alignment_checkpoint_unavailable"
    if "work_selection" in command["payload"] and command.get("schema") != "capstone-command/2":
        return "invalid_work_selection"
    text = command["payload"].get("text")
    if not isinstance(text, str) or not text.strip():
        return "message_text_required"
    source = command["payload"].get("source_attempt_id")
    if "source_attempt_id" in command["payload"] and (not isinstance(source, str) or not _IDENTIFIER.fullmatch(source)):
        return "source_attempt_invalid"
    if "enabled_profiles" in command["payload"]:
        try:
            _message_payload_selection(command)
        except (KeyError, TypeError, ValueError):
            return "selection_invalid"
    return None


def _message_payload_selection(command: Mapping[str, Any]) -> ModelCapabilitySelection:
    return ModelCapabilitySelection.from_document({
        "schema": "capstone-model-capability-selection/1",
        "enabled_profiles": command["payload"]["enabled_profiles"],
    })


def _message_selection_for_command(
    snapshot: ThreadSnapshot, command: Mapping[str, Any],
    catalog: ThreadCapabilityCatalog | None,
) -> tuple[ModelCapabilitySelection | None, str | None]:
    """Validate application-selected tools against the activating model."""
    if command["kind"] not in _MESSAGE_COMMAND_KINDS or "enabled_profiles" not in command["payload"]:
        return None, None
    try:
        selection = _message_payload_selection(command)
    except (KeyError, TypeError, ValueError):
        return None, "selection_invalid"
    if catalog is None:
        return None, "selection_catalog_unavailable"
    target = snapshot.pending_model_switch or snapshot.professional_context
    locked = _application_context_lock(snapshot)
    current = snapshot.pending_selection.enabled_profiles if snapshot.pending_selection is not None else target.enabled_profiles
    if locked is not None and selection.enabled_profiles != current:
        return None, locked
    try:
        resolved = catalog.resolve(ThreadModelDescriptor(
            target.model_id, target.model_revision, target.implementation_family,
        ), selection)
    except (KeyError, TypeError, ValueError):
        return None, "selection_unavailable"
    return (selection, None) if resolved == selection else (None, "selection_not_exact")


def _with_message_selection(
    snapshot: ThreadSnapshot, command: Mapping[str, Any],
    selection: ModelCapabilitySelection | None,
) -> ThreadSnapshot:
    if selection is None:
        return snapshot
    if snapshot.pending_model_switch is not None:
        return replace(snapshot, pending_model_switch=replace(
            snapshot.pending_model_switch, enabled_profiles=selection.enabled_profiles,
        ))
    if snapshot.pending_selection is not None or selection.enabled_profiles != snapshot.professional_context.enabled_profiles:
        return replace(snapshot, pending_selection=PendingSelectionSnapshot(
            command_id=command["command_id"], enabled_profiles=selection.enabled_profiles,
        ))
    return snapshot


@dataclass(frozen=True, slots=True)
class _StoredCommand:
    request_hash: str
    receipt: CommandReceipt


def _answer_only(submission):
    return (submission or {}).get('work_mode') == 'answer_only'


def _work_send_input(snapshot, parsed, provider, capability_catalog, *, previous_submission=None):
    # start_work has no client payload. Recover a restrictive retry from the
    # host's last accepted Attempt, never from text or an arbitrary source ID.
    if parsed['kind'] == 'start_work' and previous_submission is not None:
        prior = next((w for w in snapshot.works if w['work_id'] == parsed['target']['id']), None)
        if (prior and prior.get('latest_attempt_id') and prior.get('conversation_mode')
                and prior['status'] in {'failed', 'cancelled', 'interrupted'} and 'goal_mode' not in prior):
            saved = previous_submission(prior['latest_attempt_id'])
            if saved is None:
                return snapshot, None, 'execution_unavailable'
            if _answer_only(saved):
                if (snapshot.runtime_mode != 'capstone' or investigation_admission.get() is not None
                        or prior['messages'] != [saved.get('input', {}).get('text')]):
                    return snapshot, None, 'invalid_input'
                return snapshot, {k: saved[k] for k in ('input', 'runtime_mode', 'objects', 'context_selection',
                    'llm_selection', 'resource_profiles', 'model_context', 'work_mode', 'app_context') if k in saved}, None
    if _answer_only(parsed['payload']):
        if (parsed['kind'] != 'send_message' or 'task_handoff' in parsed['payload']
                or investigation_admission.get() is not None
                or any(w['work_id'] == parsed['target']['id'] and 'goal_mode' in w for w in snapshot.works)):
            return snapshot, None, 'invalid_input'
        # No skill catalog, material defaults or enabled-profile change.
        provider = None
    if parsed['kind'] in {'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'}:
        from .thread_work import work_instruction
        work = next((item for item in snapshot.works if item['work_id'] == parsed['target']['id']), None)
        if work is not None:
            if parsed['kind'] == 'admit_goal_plan':
                from .session_goal_plan import initial_plan_admission, parse_goal_plan
                if not initial_plan_admission.get():
                    return snapshot, None, 'goal_plan_admission_required'
                try:
                    text = parse_goal_plan(parsed['payload']['plan'], objective=work['goal'])['steps'][0]['instruction']
                except (KeyError, ValueError):
                    return snapshot, None, 'goal_plan_invalid'
            else:
                text = parsed['payload']['objective'] if parsed['kind'] == 'start_goal' else work_instruction(work)
            parsed = {**parsed, 'kind': 'send_message', 'payload': {'text': text}}
    if parsed['kind'] == 'start_work':
        from .thread_work import work_instruction
        work = next((item for item in snapshot.works if item['work_id'] == parsed['target']['id']), None)
        if work is not None and (work.get('context_product_refs') or snapshot.active_model_context is None):
            parsed = {**parsed, 'kind':'send_message', 'payload':{
                'text':work_instruction(work),
                **({'context_product_refs':work['context_product_refs']} if work.get('context_product_refs') else {})}}
    if parsed['kind'] != 'send_message':
        return snapshot, None, None
    message = {**parsed, 'kind': 'send_auto', 'payload': {
        **{key: value for key, value in parsed['payload'].items() if key != 'task_handoff'},
        'input': parsed['payload'].get('input', {'kind': 'text', 'text': parsed['payload'].get('text')})}}
    rejection = _admission_rejection(message)
    if _answer_only(message['payload']):
        # Some clients send an empty list by default. It must not clear an
        # open model's capability selection. validate_submission rejects edits.
        selection, selection_rejection = None, None
    elif snapshot.active_model_context is None and 'enabled_profiles' in message['payload']:
        selection, selection_rejection = None, (None if message['payload']['enabled_profiles'] == [] else 'selection_unavailable')
    else:
        selection, selection_rejection = _message_selection_for_command(snapshot, message, capability_catalog)
    if rejection or selection_rejection:
        return snapshot, None, rejection or selection_rejection
    submission, rejection = admission_submission(snapshot, message, provider)
    if not rejection and investigation_admission.get() is not None:
        submission = {**(submission or {}), '_debug_investigation': investigation_admission.get()}
    return _with_message_selection(snapshot, message, selection), submission, rejection


from .pi_delegation import HOST_VERIFIED_GATEWAY_EVENT
from .thread_gateway import ThreadGatewayOwner, historical_binding, publication_binding


def _event_indicates_gateway_access(event_type: str, payload: Mapping[str, Any]) -> bool:
    if event_type != 'runtime_event':
        return False
    if payload.get('gateway_event_provenance') == HOST_VERIFIED_GATEWAY_EVENT:
        return True
    if 'gateway_operations' in payload or 'gateway_response_loss' in payload:
        return True
    if (payload.get('external_reference_kind') == 'sources'
            and isinstance(payload.get('reference'), Mapping)
            and payload['reference'].get('kind') == 'external_gateway_observation'):
        return True
    activity = payload.get('activity')
    if isinstance(activity, Mapping) and isinstance(activity.get('service_bus_calls'), Mapping):
        return True
    graph_event = payload.get('research_graph_event')
    if isinstance(graph_event, Mapping) and isinstance(graph_event.get('service_bus_calls'), Mapping):
        return True
    return False


def _binding_from_submission(submission: Mapping[str, Any] | None) -> dict | None:
    publication = (submission or {}).get('_native_execution', {}).get('capability', {}).get('data_gateway', {})
    if isinstance(publication, Mapping) and (publication.get('connection_id') or (publication.get('identity') or {}).get('instance_id')):
        return publication_binding(publication, locked=True)
    return None


def _bind_gateway_reads(payload, claim, phase, recent_events):
    # Reconstruct from this lease's ledger, never from assistant text, caller
    # fields, a previous turn or the workspace's current connection selection.
    payload.pop('gateway_observations', None)
    if phase not in ('completed', 'failed'):
        return
    binding = _binding_from_submission(claim.submission)
    if not binding:
        return
    from .thread_gateway_calls import recent_gateway_reads
    index = recent_gateway_reads(recent_events(), claim.attempt.attempt_id, binding)
    if index:
        projected = {**payload, 'gateway_observations': index}
        if len(_canonical(projected).encode('utf-8')) <= min(limits.event_bytes, limits.control_document_bytes):
            payload['gateway_observations'] = index


class NativeExecutionOwner(ThreadGatewayOwner):
    def read_thread_gateway(self, thread_id):
        raise NotImplementedError

    def submit_mission_review(self, intent):
        from .mission_continuation import admit_review
        return admit_review(self, intent)

    def validate_mission_origin(self, workspace, origin, *, claim=None):
        from .mission_origin import access
        return access(self, workspace, origin, claim=claim)

    def attach_mission(self, workspace, mission_id, origin, *, claim=None):
        from .mission_origin import access
        return access(self, workspace, origin, mission_id=mission_id, claim=claim)

    _native_binding = None
    _material_objects = None
    _product_index_service = None

    def submit_initial_goal_plan(self, command):
        from .session_goal_plan import initial_plan_admission
        if command['kind'] not in {'admit_goal_plan', 'fail_goal_plan', 'settle_goal_review', 'fail_goal_continuation'}:
            raise ValueError('invalid initial Goal plan command')
        token = initial_plan_admission.set(True)
        try:
            return self.submit_goal_continuation(command)
        finally:
            initial_plan_admission.reset(token)

    def submit_goal_continuation(self, command):
        saved = self.read_thread_gateway(command['thread_id'])
        reader = getattr(getattr(self, '_native_executor', None), 'thread_gateway_publication', None)
        if callable(reader):
            from .thread_gateway import execution_publication
            publication = execution_publication(self._native_executor, saved)
            return self.submit_gateway_command(command, publication)
        if saved and saved.get('instance_id'):
            # A worker without this gateway adapter must not admit a stale or
            # different instance. The native worker will drain the same intent.
            return None
        return self.submit_command(command)

    def set_product_index_service(self, service) -> None:
        if service is not None and service.threads is not self:
            raise ValueError('product index owner mismatch')
        self._product_index_service = service

    def set_material_store(self, objects) -> None:
        self._material_objects = objects

    def refresh_native_gateway_publication(self) -> None:
        """Update the admission template, never an accepted attempt's binding."""
        from collections.abc import Mapping
        from .delegated_runtime import json_document
        if self._native_binding is None:
            return
        capability = getattr(self._native_executor, 'capability', {})
        if isinstance(capability, Mapping) and 'data_gateway' in capability:
            binding = json.loads(json.dumps(self._native_binding))
            binding['capability']['data_gateway'] = json_document(capability['data_gateway'])
            self._native_binding = binding

    def native_resource_profiles(self) -> dict:
        return {} if self._native_binding is None else json.loads(json.dumps(
            self._native_binding['capability']['resource_profiles']))

    def set_native_executor(self, executor) -> None:
        from .native_conversation import executor_binding
        self._native_binding = executor_binding(executor)
        self._native_executor = executor
        if hasattr(self, '_snapshot'):
            self._snapshot = replace(self._snapshot, native_execution=self._native_binding)
        if self._input_catalog_provider is None:
            from .thread_input_catalog import input_catalog_document
            binding = self._native_binding
            self._input_catalog_provider = lambda snapshot: input_catalog_document(snapshot,
                binding['capability']['resource_profiles'], [], family_available=False)


class InMemoryThreadService(NativeExecutionOwner):
    def list_action_proposals(self, thread_id, status, action_type, limit, after) -> dict:
        from .action_proposals import memory_list
        return memory_list(self, thread_id, status, action_type, limit, after)

    def resolve_action_proposal(self, thread_id, proposal_id, status, note) -> dict:
        from .action_proposals import memory_resolve
        return memory_resolve(self, thread_id, proposal_id, status, note)

    def goal_continuation_candidates(self, limit=32, *, include_planning=False, include_review=False):
        from .goal_continuation import continuation_command
        with self._lock:
            snapshot = self._snapshot
            if (self._archived or snapshot.current_attempt is not None
                    or not any(
                        (work.get('goal_plan_pending') and work['goal_mode']['state'] == 'ready')
                        if include_planning else
                        (work.get('goal_step_review') and work['goal_mode']['reason'] == 'goal_review_pending')
                        if include_review else continuation_command(snapshot.thread_id, work)
                        for work in snapshot.works)):
                return []
            return [snapshot.thread_id][:limit]

    """Deterministic Thread store used by contract tests and local prototypes.

    It is intentionally not a replacement for the durable production adapter.
    Its public methods define the minimum persistence boundary required by the
    HTTP projection.
    """

    def set_input_catalog_provider(self, provider) -> None:
        self._input_catalog_provider = provider

    def input_catalog(self, thread_id: str) -> dict:
        if self._input_catalog_provider is None:
            raise ThreadExecutionError('input catalog is unavailable')
        document = self._input_catalog_provider(self.snapshot(thread_id))
        from .thread_materials import material_page
        return {**document, 'materials': material_page(self, thread_id)['materials']}

    def __init__(
        self,
        snapshot: ThreadSnapshot,
        *,
        capability_catalog: ThreadCapabilityCatalog | None = None,
        model_catalog: ThreadModelCatalog | None = None,
        workspace_name: str = DEFAULT_WORKSPACE,
        execution_lane: str = "default",
        executor_node_id: str | None = None,
    ) -> None:
        self._snapshot = snapshot
        self._workspace_name = normalize_workspace_name(workspace_name)
        self.execution_lane = _checked_execution_lane(execution_lane)
        self.executor_node_id = _checked_executor_node(executor_node_id)
        self._capability_catalog = capability_catalog
        self._model_catalog = model_catalog
        self._catalog_context: Mapping[str, object] | None = None
        self._input_catalog_provider = None
        self._available_families: FamilyAvailability = None
        self._events: list[EventEnvelope] = []
        self._commands: dict[str, _StoredCommand] = {}
        self._command_ids: set[str] = set()
        self._attempts: dict[str, dict[str, Any]] = {}
        self._queued_attachments: dict[tuple[str, str], list] = {}
        self._gateway_binding = None
        self._cancel_requests: set[str] = set()
        self._lock = RLock()
        self._created_at = datetime.now(timezone.utc).isoformat()
        self._archived = False
        self._deleted = False
        self._model_workspace = (synchronize_workspace(None, snapshot, model_catalog)
                                 if snapshot.active_model_context is not None else None)

    @classmethod
    def from_document(
        cls,
        document: Mapping[str, Any],
        *,
        capability_catalog: ThreadCapabilityCatalog | None = None,
        model_catalog: ThreadModelCatalog | None = None,
        workspace_name: str = DEFAULT_WORKSPACE,
        execution_lane: str = "default",
        executor_node_id: str | None = None,
    ) -> InMemoryThreadService:
        return cls(
            ThreadSnapshot.from_document(dict(document)),
            capability_catalog=capability_catalog,
            model_catalog=model_catalog,
            workspace_name=workspace_name,
            execution_lane=execution_lane,
            executor_node_id=executor_node_id,
        )

    def create_thread(self, snapshot: ThreadSnapshot, *, workspace_name: str = DEFAULT_WORKSPACE) -> ThreadSnapshot:
        normalize_workspace_name(workspace_name)
        with self._lock:
            if snapshot.thread_id != self._snapshot.thread_id:
                raise ValueError("in-memory service only contains its configured thread")
            raise ValueError("thread identity already exists")

    def require_workspace(self, thread_id: str, workspace_name: str = DEFAULT_WORKSPACE) -> None:
        name = normalize_workspace_name(workspace_name)
        with self._lock:
            self._check_thread(thread_id)
            if self._workspace_name != name:
                raise ThreadNotFound(thread_id)

    def set_capability_catalog(self, capability_catalog: ThreadCapabilityCatalog) -> None:
        if not callable(getattr(capability_catalog, "resolve", None)):
            raise TypeError("capability catalog is invalid")
        with self._lock:
            self._capability_catalog = capability_catalog

    def set_model_catalog(self, model_catalog: ThreadModelCatalog) -> None:
        if not callable(getattr(model_catalog, "resolve", None)):
            raise TypeError("model catalog is invalid")
        with self._lock:
            self._model_catalog = model_catalog

    def set_catalog_context(self, catalog_context: Mapping[str, object]) -> None:
        if not isinstance(catalog_context, Mapping):
            raise TypeError("catalog context is invalid")
        self._catalog_context = cast(
            Mapping[str, object],
            json.loads(_canonical(catalog_context)),
        )

    def set_application_catalog(self, catalog_document: Mapping[str, object]) -> None:
        """Register a public application catalog (including model-free external Domain Packs)."""
        self.set_catalog_context(catalog_document)

    def snapshot(self, thread_id: str) -> ThreadSnapshot:
        from .session_title_backfill import ensure_session_title
        ensure_session_title(self, thread_id)
        with self._lock:
            self._check_thread(thread_id)
            self.interrupt_expired_attempts()
            from copy import deepcopy
            return replace(self._snapshot, works=deepcopy(self._snapshot.works))

    def catalog(self, thread_id: str) -> dict[str, object]:
        with self._lock:
            self._check_thread(thread_id)
            return _thread_catalog_document(self._model_catalog, self._capability_catalog, _resolve_available_families(self._available_families))

    def read_models(self, thread_id: str) -> dict[str, Any]:
        with self._lock:
            self._check_thread(thread_id)
            self._model_workspace = synchronize_workspace(self._model_workspace, self._snapshot, self._model_catalog)
            blocked = _workspace_blocked_reason(self._snapshot, self._archived)
            return workspace_projection(self._model_workspace, self._snapshot, blocked)

    def set_available_families(self, families: FamilyAvailability) -> None:
        if not callable(families):
            _resolve_available_families(families)
        with self._lock:
            self._available_families = families

    def is_family_available(self, family: str) -> bool:
        families = _resolve_available_families(self._available_families)
        return families is None or family in families

    def context_lock(self, thread_id: str) -> str | None:
        with self._lock:
            self._check_thread(thread_id)
            return _application_context_lock(self._snapshot)

    def active_application_threads(self, limit: int = 32) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= limits.history_page_items:
            raise ValueError("active thread limit is invalid")
        with self._lock:
            state = self._snapshot.application_state
            execution = state.get("case_execution") if isinstance(state, Mapping) else None
            status = execution.get("status") if isinstance(execution, Mapping) else None
            if status not in {"created", "running", "waiting_step", "blocked"}:
                return ()
            return (self._snapshot.thread_id,)

    def list_threads(self, *, before: str | None = None, limit: int = 20, archived: bool = False, workspace_name: str = DEFAULT_WORKSPACE) -> dict[str, Any]:
        validate_limit(limit, limits.history_page_items)
        name = normalize_workspace_name(workspace_name)
        if name != self._workspace_name:
            if before is not None:
                raise ThreadNotFound(before)
            return thread_list_page([], limit)
        if self._deleted:
            if before is not None:
                raise ThreadNotFound(before)
            return thread_list_page([], limit)
        if before is None and archived == self._archived:
            from .session_title_backfill import ensure_session_title
            ensure_session_title(self, self._snapshot.thread_id)
        with self._lock:
            if before is not None:
                self._check_thread(before)
            rows = [] if before is not None or archived != self._archived else [
                thread_descriptor(self._snapshot, created_at=self._created_at, archived=self._archived,
                                  updated_at=self._events[-1].occurred_at if self._events else None,
                                  gateway_binding=self.read_thread_gateway(self._snapshot.thread_id)),
            ]
            return thread_list_page(rows, limit)

    def set_archived(self, thread_id: str, archived: bool) -> dict[str, Any]:
        if type(archived) is not bool:
            raise ThreadProtocolError("archived must be a boolean")
        with self._lock:
            self._check_thread(thread_id)
            if self._snapshot.current_attempt is not None or _application_case_active(self._snapshot):
                raise ThreadExecutionError("thread has active work")
            self._archived = archived
            return thread_descriptor(self._snapshot, created_at=self._created_at, archived=archived,
                                     gateway_binding=self.read_thread_gateway(thread_id),
                                     updated_at=self._events[-1].occurred_at if self._events else None)

    def is_archived(self, thread_id: str) -> bool:
        with self._lock:
            self._check_thread(thread_id)
            return self._archived

    def read_history(self, thread_id: str, *, before: int | None = None, limit: int = 128,
                     conversation: bool = False) -> dict[str, Any]:
        validate_limit(limit, limits.history_page_items)
        if conversation:
            limit = min(limit, CONVERSATION_HISTORY_PAGE_ITEMS)
        with self._lock:
            self._check_thread(thread_id)
            cursor = history_cursor(self._snapshot, before)
            events = list(islice((event for event in reversed(self._events)
                if event.event_seq < cursor and event.visibility == "public"
                and (not conversation or conversation_event(event))), limit + 1))
            return history_page(thread_id, cursor, events, limit, conversation=conversation)

    def read_network_events(self, thread_id: str, *, context_id: str | None = None, attempt_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._check_thread(thread_id)
            if context_id is not None:
                return _historical_network_page(self._snapshot, self._events, context_id, attempt_id)
            layer = next((event for event in reversed(self._events)
                if event.model_context_id == self._snapshot.professional_context.id
                and event.visibility == "public"
                and event.event_type in {"network_layer", "network_layer_unavailable"}), None)
            baseline = next((event for event in reversed(self._events) if event.model_context_id == self._snapshot.professional_context.id
                             and event.event_type == "network_diagram" and event.attempt_id is None), None)
            events = ([] if baseline is None else [baseline]) if layer is None else [layer]
            if layer is not None and layer.event_type == "network_layer":
                for kind in ("network_diagram", "attempt_completed"):
                    source = next((event for event in reversed(self._events)
                        if event.attempt_id == layer.attempt_id and event.model_context_id == layer.model_context_id
                        and event.event_type == kind and event.visibility == "public"), None)
                    if source is not None:
                        events.append(source)
            return network_context_page(self._snapshot, events)

    def read_attempt_records(self, thread_id: str, attempt_id: str, *, after: int = 0,
                             limit: int = 32, observations_only: bool = False,
                             workspace_name: str | None = None) -> dict[str, Any]:
        _validate_attempt_cursor(attempt_id, after, limit)
        if type(observations_only) is not bool:
            raise ThreadProtocolError("observation filter is invalid")
        with self._lock:
            self._check_thread(thread_id)
            if workspace_name is not None and normalize_workspace_name(workspace_name) != self._workspace_name:
                raise ThreadNotFound(thread_id)
            record = self._attempts.get(attempt_id)
            if record is None:
                raise ThreadNotFound(attempt_id)
            context = record.get("model_context")
            events = tuple(islice((event for event in self._events
                if event.attempt_id == attempt_id and event.event_seq > after
                and (not observations_only or is_public_task_observation(
                    event.visibility, event.event_type, event.payload))), limit + 1))
            return _attempt_records_page(thread_id, attempt_id, record["instruction"],
                context.to_document() if context is not None else None, events, after, limit)

    def read_events(self, thread_id: str, after_event_seq: int, *, protocol_version: int = 2) -> EventPage:
        if type(after_event_seq) is not int or after_event_seq < 0:
            raise ThreadProtocolError("event cursor is invalid")
        with self._lock:
            self._check_thread(thread_id)
            if self._snapshot.minimum_protocol_version > protocol_version:
                raise ThreadProtocolUpgradeRequired()
            if after_event_seq < self._snapshot.base_event_seq:
                raise ThreadResyncRequired(self._snapshot)
            events = tuple(islice((event for event in self._events if event.event_seq > after_event_seq), limits.history_page_items))
            return _bounded_event_page(thread_id, after_event_seq, self._snapshot.last_event_seq, events)

    def _submit_progress(self, parsed, request_hash):
        from .session_control import read_progress
        after, rejection, progress = read_progress(self._snapshot, parsed, archived=self._archived)
        event_seq = None
        if progress is not None:
            event = self._append_control_event(event_type='work_progress_reported', payload=progress)
            self._snapshot, event_seq = after, event.event_seq
        receipt = self._receipt(parsed, status='rejected' if rejection else 'accepted',
                                rejection=rejection, accepted_event_seq=event_seq)
        self._commands[parsed['idempotency_key']] = _StoredCommand(request_hash, receipt)
        self._command_ids.add(parsed['command_id'])
        return receipt

    def _submit_title_command(self, parsed, request_hash):
        from .session_title import rename_session
        title, rejection = rename_session(self._snapshot, parsed, archived=self._archived)
        event_seq = None
        if title is not None:
            event = self._append_control_event(event_type='session_title_changed', payload={
                'command_id': parsed['command_id'], 'session_title': title.to_document()})
            event_seq = event.event_seq
            self._snapshot = replace(self._snapshot, session_title=title, last_event_seq=event_seq)
        receipt = self._receipt(parsed, status='rejected' if rejection else 'accepted',
                                rejection=rejection, accepted_event_seq=event_seq)
        self._commands[parsed['idempotency_key']] = _StoredCommand(request_hash, receipt)
        self._command_ids.add(parsed['command_id'])
        return receipt

    def _submit_skill_preferences(self, parsed, request_hash):
        from .session_skill_preferences import apply_preferences
        settings, rejection = apply_preferences(self._snapshot, parsed,
            archived=self._archived, provider=self._input_catalog_provider)
        event_seq = None
        if settings is not None:
            event = self._append_control_event(event_type='session_skills_changed', payload={
                'command_id': parsed['command_id'], 'session_skills': settings})
            event_seq = event.event_seq
            self._snapshot = replace(self._snapshot, session_skills=settings, last_event_seq=event_seq)
        receipt = self._receipt(parsed, status='rejected' if rejection else 'accepted',
                                rejection=rejection, accepted_event_seq=event_seq)
        self._commands[parsed['idempotency_key']] = _StoredCommand(request_hash, receipt)
        self._command_ids.add(parsed['command_id'])
        return receipt

    def gateway_bound_thread_counts(self) -> dict[str, int]:
        with self._lock:
            binding = self._gateway_binding
            if isinstance(binding, dict) and binding.get('locked') is True and isinstance(binding.get('connection_id'), str) and binding['connection_id']:
                return {binding['connection_id']: 1}
            return {}

    def read_thread_gateway(self, thread_id):
        from copy import deepcopy
        with self._lock:
            self._check_thread(thread_id)
            if self._gateway_binding is None and self._attempts:
                self._gateway_binding = historical_binding(next(iter(self._attempts.values())).get('submission'))
            return deepcopy(self._gateway_binding)

    def select_thread_gateway(self, thread_id, binding):
        from copy import deepcopy
        with self._lock:
            self._check_thread(thread_id)
            existing = self.read_thread_gateway(thread_id)
            if existing is not None and existing.get('locked') is True:
                raise ThreadProtocolError('gateway_session_locked')
            current = self._snapshot.current_attempt
            if current is not None and current.phase in {'accepted', 'running'}:
                raise ThreadProtocolError('gateway_connection_busy')
            self._gateway_binding = None if binding is None else {**deepcopy(binding), 'locked': False}
            return deepcopy(self._gateway_binding)

    def lock_thread_gateway(self, thread_id, *, connection_id: str | None = None, instance_id: str | None = None):
        from copy import deepcopy
        with self._lock:
            self._check_thread(thread_id)
            existing = self.read_thread_gateway(thread_id)
            if existing is not None:
                if existing.get('locked') is True:
                    return deepcopy(existing)
                updated = {**deepcopy(existing), 'locked': True}
                if not updated.get('connection_id') and connection_id:
                    updated['connection_id'] = connection_id
                if not updated.get('instance_id') and instance_id:
                    updated['instance_id'] = instance_id
            elif connection_id or instance_id:
                updated = {
                    'connection_id': connection_id,
                    'instance_id': instance_id,
                    'locked': True,
                    'identity': {'instance_id': instance_id} if instance_id else {},
                }
            else:
                return None
            self._gateway_binding = updated
            return deepcopy(updated)

    def _submit_work_command(self, parsed, request_hash):
        if self._archived and parsed['kind'] in _GOAL_MAINTENANCE_COMMANDS:
            # Archive is reversible. Do not consume a pending command's identity.
            return self._receipt(parsed, status='rejected', rejection='thread_archived')
        from .native_conversation import binding_for_session
        from .thread_work import apply_work, create_attempt, project_work, execution_model
        prepared, submission, input_rejection = _work_send_input(
            self._snapshot, parsed, self._input_catalog_provider, self._capability_catalog,
            previous_submission=lambda key: self._attempts.get(key, {}).get('submission'))
        if not input_rejection and (submission or {}).get('alignment_response'):
            source_id = parsed['payload'].get('source_attempt_id')
            latest = next((w.get('latest_attempt_id') for w in self._snapshot.works
                           if w['work_id'] == parsed['target']['id']), None)
            terminal = next((e.payload for e in reversed(self._events) if e.attempt_id == source_id
                             and e.event_type == 'attempt_completed' and e.visibility == 'public'), None)
            if not checks_pending_choice(submission, source_id, latest, terminal):
                input_rejection = 'alignment_checkpoint_unavailable'
        if input_rejection is None and 'task_handoff' in parsed['payload']:
            input_rejection = 'task_handoff_unavailable'
        if input_rejection is None and not _answer_only(submission) and parsed['kind'] in {'send_message', 'start_work', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'}:
            from .thread_materials import freeze_material_submission
            submission, input_rejection = freeze_material_submission(self, prepared, parsed['payload'], submission,
                work_id=parsed['target']['id'], resume_goal_inputs=parsed['kind'] in {'resume_goal', 'continue_goal'})
            if input_rejection is None:
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, prepared, parsed['payload'], submission)
        if input_rejection is None and not _answer_only(submission) and parsed['kind'] == 'start_work':
            saved_work = next((item for item in prepared.works if item['work_id'] == parsed['target']['id']), None)
            if saved_work is not None and saved_work.get('context_product_refs'):
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, prepared,
                    {'context_product_refs': saved_work['context_product_refs']}, submission)
        catalog_source = _goal_catalog_source(prepared, parsed)
        queue_after_attempt = False
        queued_attachments = []
        if parsed['kind'] == 'queue_instruction' and prepared.current_attempt is not None:
            from .instruction_queue import can_defer, enqueue_rejection, freeze_queue_attachments
            frozen = self._attempts.get(prepared.current_attempt.attempt_id, {}).get('submission') or {}
            queue_rejection = enqueue_rejection(frozen.get('_native_execution'), prepared, parsed['target']['id'])
            queue_after_attempt = can_defer(prepared, parsed, queue_rejection)
            if not queue_after_attempt:
                input_rejection = queue_rejection or input_rejection
            if 'attachment_refs' in parsed['payload']:
                try:
                    if not queue_after_attempt:
                        raise ValueError('queued attachments require a separate Instruction')
                    queued_attachments = freeze_queue_attachments(self, prepared.thread_id, parsed['payload']['attachment_refs'])
                except (ValueError, KeyError):
                    input_rejection = 'attachment_unavailable'
        updated, rejection, work = apply_work(prepared, parsed, archived=self._archived,
                                              queue_after_attempt=queue_after_attempt, answer_only=_answer_only(submission))
        rejection = input_rejection or rejection
        if rejection is None:
            submission = _goal_admission_catalog(self, updated, parsed, work, submission)
        native_binding, gateway_state = self._native_binding, None
        answer_only = _answer_only(submission)
        if answer_only and (native_binding is None or updated.active_model_context is not None
                            and updated.session_type not in {'enterprise-research', 'general-chat'}):
            rejection = rejection or 'execution_unavailable'
        if rejection is None and not answer_only and parsed['kind'] in {'send_message', 'start_work', 'work_message', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'}:
            native_binding, gateway_state, rejection = self.gateway_admission(self.read_thread_gateway(parsed['thread_id']))
        event_seq = None
        target = None
        attempt = task_context = None
        instruction = None
        previous_id = next((item.get('latest_attempt_id') for item in self._snapshot.works
                            if item['work_id'] == parsed['target']['id']), None)
        if parsed['kind'] == 'send_message' and 'source_attempt_id' in parsed['payload']:
            source_id = parsed['payload']['source_attempt_id']
            source = self._attempts.get(source_id)
            if (source is None or source.get('task_context') is None
                    or source['task_context'].binding.work_id != parsed['target']['id']):
                rejection = 'source_attempt_unavailable'
            else:
                previous_id = source_id
        excluded_source = False
        if previous_id and 'source_attempt_id' not in parsed['payload']:
            owner = (self._attempts.get(previous_id, {}).get('submission') or {}).get('_debug_investigation')
            if owner is not None and owner != investigation_admission.get():
                excluded_source = True
                previous_id = next((identity for identity, item in reversed(self._attempts.items())
                    if item.get('task_context') and item['task_context'].binding.work_id == parsed['target']['id']
                    and not (item.get('submission') or {}).get('_debug_investigation')), None)
        if rejection is None and parsed['kind'] in {'start_work', 'send_message', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'} and work is not None and work['status'] == 'queued':
            assert work is not None
            selected_model = None if answer_only else execution_model(updated)
            if selected_model is not None and not self.is_family_available(selected_model.implementation_family):
                rejection = 'worker_unavailable'
            else:
                # Stage the same activation used by legacy message admission.
                # Rejected starts leave both pending choices and events intact.
                from copy import copy, deepcopy
                staged = copy(self)
                staged._snapshot = updated
                staged._events = list(self._events)
                staged._model_workspace = deepcopy(self._model_workspace)
                turn_id = 'turn_' + secrets.token_hex(8)
                if selected_model is not None:
                    staged._activate_pending_model_switch(turn_id)
                    staged._activate_pending_selection(turn_id)
                updated, attempt, task_context, instruction = create_attempt(
                    staged._snapshot, work, turn_id=turn_id,
                    bind_task_state=parsed['kind'] == 'send_message')
                if excluded_source:
                    task_context = replace(task_context, task_state_ref=previous_id)
                    work['task_context'] = task_context.to_document()
                self._events = staged._events
                self._model_workspace = staged._model_workspace
        if rejection is None:
            assert work is not None
            if queued_attachments:
                self._queued_attachments[work['work_id'], parsed['command_id']] = queued_attachments
            if gateway_state is not None:
                self._gateway_binding = gateway_state
            self._snapshot = updated
            event = self._append_control_event(event_type='command.applied', event_version=2, payload={
                'command_id': parsed['command_id'], 'work_id': work['work_id'], 'work': project_work(updated, work)})
            event_seq = event.event_seq
            self._snapshot = replace(updated, last_event_seq=event_seq)
            target = {'kind': 'work', 'id': work['work_id'], 'expected_revision': work['revision']}
            if attempt is not None:
                assert instruction is not None
                work_attempts = {identity: item for identity, item in self._attempts.items()
                    if item.get('task_context') is not None
                    and item['task_context'].binding.work_id == work['work_id']}
                conversation = _conversation_from_events(self._events, work_attempts,
                    updated.thread_id, event_seq - 1, investigation=investigation_admission.get())
                if updated.active_model_context is None:
                    assert self._native_binding is not None
                    stored_submission = {**(submission or {}), '_native_execution': binding_for_session(native_binding, updated.session_type, answer_only=answer_only)}
                    published = None if answer_only else _published_application_catalog(self)
                    if published is not None:
                        stored_submission['_application_catalog'] = published
                else:
                    stored_submission = freeze_activated_submission(submission, updated.professional_context)
                    if native_binding is not None and updated.session_type in {'enterprise-research', 'general-chat'}:
                        # The open model stays a management object. This session's
                        # later instructions remain on the unified state-machine main chain.
                        stored_submission = {**(stored_submission or {}),
                            '_native_execution': binding_for_session(native_binding, updated.session_type, answer_only=answer_only)}
                        published = None if answer_only else _published_application_catalog(self)
                        if published is not None and '_application_catalog' not in stored_submission:
                            stored_submission['_application_catalog'] = published
                if not answer_only and updated.session_type == 'enterprise-research' and stored_submission is not None and '_native_execution' in stored_submission:
                    stored_submission['_answer_core_summary'] = True
                    source = self._attempts.get(catalog_source) if catalog_source is not None else None
                    if ('_application_catalog' not in stored_submission and source is not None and task_context is not None
                            and source['attempt'].phase == 'completed' and source.get('model_context') == updated.active_model_context
                            and source.get('task_context') is not None and source['task_context'].binding == task_context.binding):
                        catalog = (source.get('submission') or {}).get('_application_catalog')
                        if isinstance(catalog, Mapping):
                            stored_submission['_application_catalog'] = catalog
                from .mission_origin import bind_submission
                if not answer_only:
                    stored_submission = bind_submission(updated, work['work_id'], stored_submission, instruction=instruction)
                    from .session_goal_plan import bind_goal_step
                    stored_submission = bind_goal_step(stored_submission, work)
                if parsed['kind'] == 'send_message':
                    stored_submission = {**(stored_submission or {}), '_instruction_command_id': parsed['command_id']}
                self._attempts[attempt.attempt_id] = {
                    'attempt': attempt, 'kind': 'send_auto', 'instruction': instruction,
                    'lease_token': None, 'lease_deadline': None, 'model_context': updated.active_model_context,
                    'command_id': parsed['command_id'], 'conversation_context': conversation,
                    'submission': stored_submission,
                    'source_attempt_id': previous_id, 'task_context': task_context,
                    'execution_lane': self.execution_lane, 'owner_node_id': None}
                accepted = self._append_event(event_type='command_accepted', attempt=attempt, payload={
                    'command_id': parsed['command_id'], 'kind': 'send_auto',
                    **selection_receipt(submission, previous_id),
                    'attachment_refs': (submission or {}).get('attachment_refs', []),
                    'payload': {'text': parsed['payload']['text'] if parsed['kind'] == 'send_message' else instruction},
                    'work_id': work['work_id'], 'work': project_work(updated, work)})
                self._snapshot = replace(self._snapshot, last_event_seq=accepted.event_seq)
                target.update(turn_id=attempt.turn_id, attempt_id=attempt.attempt_id)
            if parsed['kind'] == 'cancel_work' or (work is not None and work.get('pending_goal_control') is not None):
                current = updated.current_attempt
                assert current is not None
                self._cancel_requests.add(current.attempt_id)
                requested = self._append_event(event_type='attempt_cancel_requested', attempt=current,
                    payload={'command_id': parsed['command_id'], 'attempt_id': current.attempt_id,
                             'work_id': work['work_id'], 'work': project_work(updated, work)})
                self._snapshot = replace(self._snapshot, last_event_seq=requested.event_seq)
                target.update(turn_id=current.turn_id, attempt_id=current.attempt_id)
                self._cancel_waiting_attempt(current)
        receipt = self._receipt(parsed, status='rejected' if rejection else 'accepted',
            rejection=rejection, accepted_event_seq=event_seq, target=target)
        self._commands[parsed['idempotency_key']] = _StoredCommand(request_hash, receipt)
        self._command_ids.add(parsed['command_id'])
        return receipt

    def submit_command(self, command: Mapping[str, Any]) -> CommandReceipt:
        parsed = self._parse_command(command)
        with self._lock:
            self._check_thread(parsed["thread_id"])
            request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
            existing = self._commands.get(parsed["idempotency_key"])
            if existing is not None:
                if existing.request_hash != request_hash:
                    return self._receipt(
                        parsed, status="rejected", rejection="idempotency_conflict",
                    )
                return existing.receipt
            if parsed["command_id"] in self._command_ids:
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            if command.get('schema') == 'capstone-command/2' and parsed['kind'] not in MODEL_COMMANDS:
                if parsed['kind'] == 'rename_session':
                    return self._submit_title_command(parsed, request_hash)
                if parsed['kind'] == 'inspect_work':
                    return self._submit_progress(parsed, request_hash)
                if parsed['kind'] == 'set_session_skills':
                    return self._submit_skill_preferences(parsed, request_hash)
                return self._submit_work_command(parsed, request_hash)
            if self._snapshot.minimum_protocol_version > 1 and command.get('schema') != 'capstone-command/2':
                return self._receipt(parsed, status='rejected', rejection='protocol_upgrade_required')
            if self._archived:
                receipt = self._receipt(parsed, status="rejected", rejection="thread_archived")
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["run_id"] is not None and parsed["run_id"] != self._snapshot.run.run_id:
                receipt = self._receipt(parsed, status="rejected", rejection="run_mismatch")
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            if parsed["expected_event_seq"] != self._snapshot.last_event_seq:
                receipt = self._receipt(parsed, status="rejected", rejection="stale_event_seq")
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            semantic_rejection = _admission_rejection(parsed)
            submission, input_rejection = admission_submission(self._snapshot, parsed, self._input_catalog_provider)
            if input_rejection is None and parsed['kind'] in _MESSAGE_COMMAND_KINDS:
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, self._snapshot, parsed['payload'], submission)
            semantic_rejection = semantic_rejection or input_rejection
            source = parsed["payload"].get("source_attempt_id") if parsed["kind"] in _MESSAGE_COMMAND_KINDS else None
            if semantic_rejection is None and source is not None and _previous_instruction_from_events(
                    self._events, self._attempts, self._snapshot.professional_context, source) is None:
                semantic_rejection = "source_attempt_unavailable"
            if semantic_rejection is not None:
                receipt = self._receipt(parsed, status="rejected", rejection=semantic_rejection)
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            context_lock = _application_context_lock(self._snapshot)
            if context_lock is not None and parsed["kind"] in _CONTEXT_LOCK_COMMAND_KINDS:
                receipt = self._receipt(parsed, status="rejected", rejection=context_lock)
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            if (
                _application_case_active(self._snapshot)
                and parsed["kind"] in _CASE_ACTIVE_BLOCKED_COMMAND_KINDS
                and not _is_case_step_command(self._snapshot, parsed)
                and not (
                    parsed["kind"] == "retry_new_attempt"
                    and isinstance(self._snapshot.application_state, Mapping)
                    and isinstance(self._snapshot.application_state.get("case_execution"), Mapping)
                    and self._snapshot.application_state["case_execution"].get("status") == "blocked"
                )
            ):
                receipt = self._receipt(
                    parsed, status="rejected", rejection="case_execution_active",
                )
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            if self._snapshot.run.state != "open":
                receipt = self._receipt(parsed, status="rejected", rejection="run_not_open")
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt
            if parsed["kind"] == "switch_runtime":
                if self._snapshot.current_attempt is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
                else:
                    mode = parsed["payload"]["runtime_mode"]
                    event = self._append_control_event(event_type="runtime_mode_changed", payload={
                        "command_id": parsed["command_id"], "runtime_mode": mode,
                        "previous_runtime_mode": self._snapshot.runtime_mode,
                    })
                    self._snapshot = replace(self._snapshot, runtime_mode=mode, last_event_seq=event.event_seq)
                    receipt = self._receipt(parsed, status="accepted", accepted_event_seq=event.event_seq, target={"runtime_mode": mode})
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["kind"] in MODEL_COMMANDS:
                self._model_workspace = synchronize_workspace(self._model_workspace, self._snapshot, self._model_catalog)
                change, rejection = prepare_workspace_change(self._snapshot, self._model_workspace, parsed, self._model_catalog, self.is_family_available,
                    capability_catalog=self._capability_catalog)
                if _application_case_active(self._snapshot):
                    rejection = "case_execution_active"
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert change is not None
                    if change.changed:
                        previous = self._snapshot
                        if change.clear_context:
                            self._snapshot = replace(previous, active_model_context=None, active_grid_page_id=None)
                        if change.context is not None:
                            event = self._append_control_event(event_type="model_context_activated", context=change.context,
                                payload=_workspace_activation_payload(parsed, previous, change.context, resumed=change.resumed))
                            self._snapshot = replace(previous, active_model_context=change.context,
                                active_grid_page_id=page_id_for_model(change.context.model_id), last_event_seq=event.event_seq)
                        if change.diagram is not None:
                            event = self._append_control_event(event_type="network_diagram", payload={"diagram": change.diagram})
                            self._snapshot = replace(self._snapshot, last_event_seq=event.event_seq)
                        event = self._append_control_event(event_type="model_workspace_changed", payload=workspace_outcome(parsed, self._model_workspace, change.workspace))
                        self._snapshot = replace(self._snapshot, last_event_seq=event.event_seq)
                        self._model_workspace = change.workspace
                    receipt = self._receipt(parsed, status="accepted", accepted_event_seq=self._snapshot.last_event_seq,
                        target={"entry_id": change.workspace["current_entry_id"], "changed": change.changed})
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["kind"] == "cancel_live_attempt":
                current = self._snapshot.current_attempt
                target = parsed["payload"]["attempt_id"]
                if current is None:
                    receipt = self._receipt(parsed, status="rejected", rejection="no_active_attempt")
                elif current.attempt_id != target:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_target_mismatch")
                else:
                    accepted = self._append_event(
                        event_type="command_accepted", attempt=current,
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._snapshot = replace(self._snapshot, last_event_seq=accepted.event_seq)
                    requested = self._append_event(
                        event_type="attempt_cancel_requested", attempt=current,
                        payload={"command_id": parsed["command_id"], "attempt_id": target},
                    )
                    self._snapshot = replace(self._snapshot, last_event_seq=requested.event_seq)
                    self._cancel_requests.add(target)
                    self._cancel_waiting_attempt(current)
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={"turn_id": current.turn_id, "attempt_id": current.attempt_id},
                    )
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["kind"] in {"switch_model", "reopen_model_context"}:
                pending, rejection = self._model_switch_for_command(parsed, allow_same=parsed["kind"] == "reopen_model_context")
                if pending is not None and not workspace_has_capacity(synchronize_workspace(self._model_workspace, self._snapshot, self._model_catalog), pending):
                    rejection = "opened_model_limit"
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert pending is not None
                    accepted = self._append_control_event(
                        event_type="command_accepted",
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._snapshot = replace(
                        self._snapshot,
                        pending_model_switch=pending,
                        pending_selection=None,
                        last_event_seq=accepted.event_seq,
                    )
                    requested = self._append_control_event(
                        event_type="model_context_change_pending",
                        payload={
                            "command_id": parsed["command_id"],
                            "model_id": pending.model_id,
                            "model_revision": pending.model_revision,
                            "implementation_family": pending.implementation_family,
                            "reason": pending.reason,
                            "selection": ModelCapabilitySelection(
                                pending.enabled_profiles,
                            ).to_document(),
                        },
                    )
                    self._snapshot = replace(self._snapshot, last_event_seq=requested.event_seq)
                    if pending.fresh_context_reason == "user_requested_work_reset":
                        self._activate_pending_model_switch(None)
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={
                            "model_id": pending.model_id,
                            "model_revision": pending.model_revision,
                        },
                    )
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["kind"] in _SELECTION_COMMAND_KINDS:
                selection, rejection = self._selection_for_command(parsed)
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert selection is not None
                    pending = PendingSelectionSnapshot(
                        command_id=parsed["command_id"],
                        enabled_profiles=selection.enabled_profiles,
                    )
                    accepted = self._append_control_event(
                        event_type="command_accepted",
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._snapshot = replace(
                        self._snapshot,
                        pending_selection=pending,
                        last_event_seq=accepted.event_seq,
                    )
                    requested = self._append_control_event(
                        event_type="selection_change_pending",
                        payload={"command_id": parsed["command_id"],
                                 "selection": selection.to_document()},
                    )
                    self._snapshot = replace(self._snapshot, last_event_seq=requested.event_seq)
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={
                            "model_context_id": self._snapshot.professional_context.id,
                            "selection_revision": self._snapshot.professional_context.selection_revision,
                        },
                    )
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if parsed["kind"] == "retry_new_attempt":
                if self._snapshot.current_attempt is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
                else:
                    target_key = next(iter(parsed["payload"]))
                    target_value = parsed["payload"][target_key]
                    prior = next(
                        (
                            record for record in self._attempts.values()
                            if (
                                record["attempt"].turn_id == target_value
                                if target_key == "turn_id"
                                else record["attempt"].attempt_id == target_value
                            )
                        ),
                        None,
                    )
                    if prior is None:
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_target_not_found")
                    elif any(
                        record["attempt"].turn_id == prior["attempt"].turn_id
                        and record["attempt"].phase == "completed"
                        for record in self._attempts.values()
                    ):
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_turn_committed")
                    elif prior["attempt"].phase not in {"interrupted", "failed", "cancelled"}:
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_target_not_retryable")
                    elif prior.get("model_context") != self._snapshot.professional_context:
                        receipt = self._receipt(parsed, status="rejected", rejection="model_context_mismatch")
                    else:
                        token = secrets.token_hex(8)
                        turn_id = prior["attempt"].turn_id
                        attempt_id = "attempt_" + token
                        attempt = AttemptSnapshot(
                            turn_id=turn_id, attempt_id=attempt_id, phase="accepted",
                            target_model_context_id=self._snapshot.professional_context.id,
                            runtime_mode=prior["attempt"].runtime_mode,
                        )
                        retry_payload = {
                            "turn_id": prior["attempt"].turn_id,
                            "retry_of": prior["attempt"].attempt_id,
                        }
                        if prior.get("source_attempt_id") is not None:
                            retry_payload["source_attempt_id"] = prior["source_attempt_id"]
                        event = self._append_event(
                            event_type="command_accepted", attempt=attempt,
                            payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                     "payload": retry_payload},
                        )
                        self._snapshot = replace(
                            self._snapshot, current_attempt=attempt, last_event_seq=event.event_seq,
                        )
                        self._attempts[attempt_id] = {
                            "attempt": attempt, "kind": prior["kind"],
                            "instruction": prior["instruction"], "lease_token": None,
                            "lease_deadline": None,
                            "model_context": self._snapshot.professional_context,
                            "command_id": parsed["command_id"],
                            "conversation_context": prior["conversation_context"],
                            "intent_input_snapshot": prior.get("intent_input_snapshot"),
                            "intent_decision_snapshot": prior.get("intent_decision_snapshot"),
                            "submission": prior.get("submission"),
                            "source_attempt_id": prior.get("source_attempt_id"),
                            "execution_lane": self.execution_lane,
                            "owner_node_id": None,
                        }
                        receipt = self._receipt(
                            parsed, status="accepted", accepted_event_seq=event.event_seq,
                            target={"turn_id": turn_id, "attempt_id": attempt_id},
                        )
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            if self._snapshot.current_attempt is not None:
                receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                return receipt

            selection, rejection = _message_selection_for_command(self._snapshot, parsed, self._capability_catalog)
            if rejection is not None:
                receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
                self._command_ids.add(parsed["command_id"])
                return receipt
            self._snapshot = _with_message_selection(self._snapshot, parsed, selection)
            token = secrets.token_hex(8)
            turn_id = "turn_" + token
            self._activate_pending_model_switch(turn_id)
            self._activate_pending_selection(turn_id)
            submission = freeze_activated_submission(submission, self._snapshot.professional_context)

            event_seq = self._snapshot.last_event_seq + 1
            attempt_id = "attempt_" + token
            attempt = AttemptSnapshot(
                turn_id=turn_id, attempt_id=attempt_id, phase="accepted",
                target_model_context_id=self._snapshot.professional_context.id,
                runtime_mode=self._snapshot.runtime_mode,
            )
            event = EventEnvelope(
                event_id="evt_" + secrets.token_hex(8), event_seq=event_seq,
                event_type="command_accepted", event_version=1,
                thread_id=self._snapshot.thread_id, run_id=self._snapshot.run.run_id,
                turn_id=turn_id, attempt_id=attempt_id,
                model_context_id=self._snapshot.professional_context.id,
                selection_revision=self._snapshot.professional_context.selection_revision,
                occurred_at=_now(), visibility="public",
                payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                         "payload": parsed["payload"], "runtime_mode": attempt.runtime_mode},
            )
            self._events.append(event)
            self._snapshot = replace(
                self._snapshot, current_attempt=attempt, last_event_seq=event_seq,
            )
            self._attempts[attempt_id] = {
                "attempt": attempt, "kind": parsed["kind"],
                "instruction": parsed["payload"]["text"], "lease_token": None,
                "submission": submission,
                "lease_deadline": None,
                "model_context": self._snapshot.professional_context,
                "command_id": parsed["command_id"],
                "conversation_context": _conversation_from_events(self._events, self._attempts, self._snapshot.thread_id, event_seq - 1),
                "source_attempt_id": parsed["payload"].get("source_attempt_id"),
                "execution_lane": self.execution_lane,
                "owner_node_id": None,
            }
            receipt = self._receipt(
                parsed, status="accepted", accepted_event_seq=event_seq,
                target={"turn_id": turn_id, "attempt_id": attempt_id},
            )
            self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
            self._command_ids.add(parsed["command_id"])
            return receipt

    def record_rejected_command(
        self, command: Mapping[str, Any], *, rejection: str,
    ) -> CommandReceipt:
        parsed = self._parse_command(command)
        _identifier(rejection, name="rejection")
        with self._lock:
            self._check_thread(parsed["thread_id"])
            request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
            existing = self._commands.get(parsed["idempotency_key"])
            if existing is not None:
                if existing.request_hash != request_hash:
                    return self._receipt(
                        parsed, status="rejected", rejection="idempotency_conflict",
                    )
                return existing.receipt
            if parsed["command_id"] in self._command_ids:
                return self._receipt(
                    parsed, status="rejected", rejection="command_id_conflict",
                )
            receipt = self._receipt(parsed, status="rejected", rejection=rejection)
            self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
            self._command_ids.add(parsed["command_id"])
            return receipt

    def record_command_receipt(
        self, command: Mapping[str, Any], receipt: CommandReceipt,
    ) -> CommandReceipt:
        parsed = self._parse_command(command)
        if receipt.command_id != parsed["command_id"] or receipt.idempotency_key != parsed["idempotency_key"]:
            raise ThreadProtocolError("command receipt identity does not match command")
        with self._lock:
            self._check_thread(parsed["thread_id"])
            request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
            existing = self._commands.get(parsed["idempotency_key"])
            if existing is not None:
                if existing.request_hash != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return existing.receipt
            if parsed["command_id"] in self._command_ids:
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
            self._command_ids.add(parsed["command_id"])
            return receipt

    def apply_application_transition(
        self, transition: ThreadApplicationTransition,
    ) -> CommandReceipt:
        """Atomically append opaque application events and state."""
        if not isinstance(transition, ThreadApplicationTransition):
            raise ThreadProtocolError("application transition is invalid")
        parsed = self._parse_command(transition.command)
        with self._lock:
            self._check_thread(parsed["thread_id"])
            request_hash = application_transition_hash(transition)
            existing = self._commands.get(parsed["idempotency_key"])
            if existing is not None:
                if existing.request_hash != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return existing.receipt
            if parsed["command_id"] in self._command_ids:
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            if self._snapshot.minimum_protocol_version > 1:
                receipt = self._receipt(parsed, status='rejected', rejection='protocol_upgrade_required')
            elif self._archived:
                receipt = self._receipt(parsed, status="rejected", rejection="thread_archived")
            elif parsed["run_id"] is not None and parsed["run_id"] != self._snapshot.run.run_id:
                receipt = self._receipt(parsed, status="rejected", rejection="run_mismatch")
            elif parsed["expected_event_seq"] != self._snapshot.last_event_seq:
                receipt = self._receipt(parsed, status="rejected", rejection="stale_event_seq")
            elif self._snapshot.run.state != "open":
                receipt = self._receipt(parsed, status="rejected", rejection="run_not_open")
            else:
                envelopes: list[EventEnvelope] = []
                for offset, application_event in enumerate(transition.events, start=1):
                    envelopes.append(EventEnvelope(
                        event_id="evt_" + secrets.token_hex(8),
                        event_seq=self._snapshot.last_event_seq + offset,
                        event_type=application_event.event_type, event_version=1,
                        thread_id=self._snapshot.thread_id, run_id=self._snapshot.run.run_id,
                        turn_id=None, attempt_id=None,
                        model_context_id=self._snapshot.professional_context.id,
                        selection_revision=self._snapshot.professional_context.selection_revision,
                        occurred_at=_now(), visibility=application_event.visibility,
                        payload=dict(application_event.payload),
                    ))
                self._events.extend(envelopes)
                self._snapshot = replace(
                    self._snapshot,
                    application_state=None if transition.state is None else dict(transition.state),
                    last_event_seq=self._snapshot.last_event_seq + len(envelopes),
                )
                receipt = self._receipt(
                    parsed, status="accepted",
                    accepted_event_seq=envelopes[0].event_seq if envelopes else None,
                )
            self._commands[parsed["idempotency_key"]] = _StoredCommand(request_hash, receipt)
            self._command_ids.add(parsed["command_id"])
            return receipt

    def has_pending_attempts(self, implementation_family: str | None = None, *, execution_lane: str | None = None) -> bool:
        """Read admission state without taking a claim or a thread-row lock."""
        if implementation_family is not None and not _IDENTIFIER.fullmatch(implementation_family):
            raise ValueError('implementation family is invalid')
        lane = self.execution_lane if execution_lane is None else _checked_execution_lane(execution_lane)
        with self._lock:
            return any(record['attempt'].phase == 'accepted' and record['lease_token'] is None
                and record.get('execution_lane', 'default') == lane
                and _family_owns_attempt(implementation_family, record.get('model_context'), record.get('submission'))
                for record in self._attempts.values())

    def claim_attempt(
        self,
        worker_id: str,
        lease_seconds: int,
        implementation_family: str | None = None,
        *,
        execution_lane: str | None = None,
        owner_node_id: str | None = None,
    ) -> AttemptClaim | None:
        if not worker_id or lease_seconds < 1:
            raise ValueError("attempt worker lease is invalid")
        if implementation_family is not None and not _IDENTIFIER.fullmatch(implementation_family):
            raise ValueError("implementation family is invalid")
        lane = self.execution_lane if execution_lane is None else _checked_execution_lane(execution_lane)
        node = self.executor_node_id if owner_node_id is None else _checked_executor_node(owner_node_id)
        with self._lock:
            for attempt_id, record in self._attempts.items():
                if record["attempt"].phase != "accepted" or record["lease_token"] is not None:
                    continue
                if record.get("execution_lane", "default") != lane:
                    continue
                context = record.get("model_context")
                if not _family_owns_attempt(implementation_family, context, record.get('submission')):
                    continue
                if not _claim_context_matches(
                    context, self._snapshot.active_model_context, absent=context is None,
                    context_id=None if context is None else context.id,
                    selection=None if context is None else context.selection_revision,
                    target=record["attempt"].target_model_context_id, submission=record.get("submission"),
                ):
                    terminal = replace(record["attempt"], phase="interrupted")
                    from .thread_work import settle_early_task_state
                    work_snapshot, work_payload = settle_early_task_state(
                        replace(self._snapshot, current_attempt=None), record.get('task_context'),
                        terminal, record.get('submission'))
                    event = self._draft_attempt_event(
                        event_type="attempt_interrupted", attempt=terminal,
                        payload={"reason": "model_context_snapshot_unavailable", **work_payload},
                    )
                    interrupted = replace(work_snapshot, current_attempt=None, last_event_seq=event.event_seq)
                    self._events.append(event)
                    record["attempt"] = terminal
                    self._snapshot = interrupted
                    return None
                # Catalog preparation can open Authority metadata. Complete it
                # before the claim starts its finite execution lease.
                application_catalog = _claim_application_catalog(self, context, record.get('submission'))
                token = secrets.token_hex(16)
                accepted = record["attempt"]
                running = replace(accepted, phase="running")
                from .thread_work import work_event_payload
                work_snapshot, work_payload = work_event_payload(
                    replace(self._snapshot, current_attempt=running), record.get('task_context'),
                    running.attempt_id, 'running')
                allowed_attempt_ids = None
                if record.get('task_context') is not None:
                    allowed_attempt_ids = {identity for identity, item in self._attempts.items()
                        if item.get('task_context') is not None
                        and item['task_context'].binding == record['task_context'].binding}
                previous = (None if record.get('task_context') is not None and record.get('source_attempt_id') is None
                            else _previous_instruction_from_events(self._events, self._attempts, context, record.get('source_attempt_id')))
                prior = _prior_results_for_context(work_snapshot, allowed_attempt_ids=allowed_attempt_ids)
                prior_evidence = ()
                legacy = ()
                gateway_operations = ()
                prior_contexts = ()
                from .structural_context import main_chain_native_binding
                conversation = record['conversation_context']
                if main_chain_native_binding(record.get('submission')) and (context is not None or allowed_attempt_ids is not None):
                    visible = set(_visible_completed_attempts(conversation, allowed_attempt_ids))
                    prior, prior_evidence, prior_contexts = _native_prior_context(prior, (
                        (item.attempt_id, item.payload) for item in reversed(self._events)
                        if item.attempt_id in visible and item.event_type == 'attempt_completed'
                        and item.event_seq <= conversation.history_cutoff and item.run_id == self._snapshot.run.run_id
                        and self._attempts[item.attempt_id].get('model_context') == context))
                    if allowed_attempt_ids is not None:
                        gateway_operations = tuple(islice((item.payload['gateway_operations']
                            for item in reversed(self._events) if item.attempt_id in visible
                            and item.run_id == self._snapshot.run.run_id and item.event_seq <= conversation.history_cutoff
                            and item.event_type == 'runtime_event' and 'gateway_operations' in item.payload), 64))
                    if context is None and allowed_attempt_ids is not None:
                        eligible = {
                            item.attempt_id for item in self._events
                            if item.attempt_id in visible and item.event_type == 'attempt_completed'
                            and item.event_seq <= conversation.history_cutoff and item.run_id == self._snapshot.run.run_id
                            and not item.payload.get('authority_references')
                            and (structural := (self._attempts[item.attempt_id].get('intent_input_snapshot') or {})
                                 .get('resources', {}).get('structural_context'))
                            and structural.get('model') is None and 'work_scope' not in structural}
                        legacy = _legacy_authority_receipts(item.payload for item in reversed(self._events)
                            if item.attempt_id in eligible and item.event_type == 'runtime_event'
                            and item.event_seq <= conversation.history_cutoff and item.run_id == self._snapshot.run.run_id)
                event = self._draft_attempt_event(
                    event_type="attempt_started", attempt=running,
                    payload={"attempt_id": running.attempt_id, "task_step": preparation_step(), **work_payload},
                )
                claim = AttemptClaim(
                    thread_id=self._snapshot.thread_id, run_id=self._snapshot.run.run_id,
                    workspace_name=self._workspace_name,
                    attempt=running, kind=record["kind"], instruction=record["instruction"],
                    model_context_id=None if context is None else context.id,
                    selection_revision=None if context is None else context.selection_revision,
                    lease_token=token,
                    model_context=context,
                    task_context=record.get('task_context'),
                    started_at=event.occurred_at,
                    prior_results=prior,
                    prior_evidence_refs=prior_evidence,
                    legacy_authority_receipts=legacy,
                    prior_context_refs=prior_contexts,
                    prior_gateway_operations=gateway_operations,
                    previous_instruction=previous,
                    conversation_context=record["conversation_context"],
                    submission=record.get("submission"),
                    application_catalog=application_catalog,
                    research_generation=next((item.event_id for item in reversed(self._events)
                        if item.event_type == "model_context_reopened"
                        and context is not None
                        and item.payload.get("model_context", {}).get("model_id") == context.model_id), None),
                )
                # Publish only after every fallible read and validation has
                # completed. Until then the accepted attempt remains claimable,
                # just as a rolled-back PostgreSQL transaction would leave it.
                updated = replace(work_snapshot, last_event_seq=event.event_seq)
                deadline = time.monotonic() + lease_seconds
                self._events.append(event)
                record["attempt"] = running
                record["lease_token"] = token
                record["lease_deadline"] = deadline
                record["owner_node_id"] = node
                self._snapshot = updated
                return claim
            return None

    def freeze_attempt_input(self, claim: AttemptClaim, document: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """Save recognition input once; retries retain its source and config identity.

        A missing document reads the saved snapshot and does not create one.
        """
        if document is not None:
            _validate_bounded_json(document, name="attempt.intent_input", maximum=limits.control_document_bytes)
        with self._lock:
            record = self._require_claim(claim)
            if record.get("intent_input_snapshot") is None:
                if document is None:
                    return None
                record["intent_input_snapshot"] = json.loads(_canonical(document))
            return json.loads(_canonical(record["intent_input_snapshot"]))

    def release_attempt_for_domain(self, claim: AttemptClaim, implementation_family: str,
                                   execution: Mapping[str, object] | None = None) -> None:
        """Return a recognized attempt to the family that can run its domain goal."""
        from .domain_node_report import domain_execution_record
        family = _identifier(implementation_family, name='implementation_family')
        handoff = domain_execution_record(family, execution)
        with self._lock:
            record = self._require_claim(claim)
            if record['attempt'].phase != 'running':
                raise ThreadExecutionError('attempt is not running')
            event = self._draft_attempt_event(
                event_type='domain_execution_released', attempt=record['attempt'],
                payload={key: handoff[key] for key in ('implementation_family', 'role') if key in handoff},
                context=record.get('model_context'))
            accepted = replace(record['attempt'], phase='accepted')
            submission = dict(record.get('submission') or {})
            submission['_domain_execution'] = handoff
            updated = replace(self._snapshot, current_attempt=accepted, last_event_seq=event.event_seq)
            self._events.append(event)
            record['attempt'] = accepted
            record['submission'] = submission
            record['lease_token'] = None
            record['lease_deadline'] = None
            record['owner_node_id'] = None
            self._snapshot = updated

    def freeze_attempt_decision(self, claim: AttemptClaim, document: Mapping[str, Any] | None) -> dict[str, Any] | None:
        """Save the accepted semantic goal identity once, including across retry."""
        if document is not None:
            _validate_bounded_json(document, name='attempt.intent_decision', maximum=limits.control_document_bytes)
        with self._lock:
            record = self._require_claim(claim)
            if record.get('intent_decision_snapshot') is None and document is not None:
                record['intent_decision_snapshot'] = json.loads(_canonical(document))
            frozen = record.get('intent_decision_snapshot')
            return None if frozen is None else json.loads(_canonical(frozen))

    def renew_attempt(self, claim: AttemptClaim, lease_seconds: int) -> bool:
        if lease_seconds < 1:
            raise ValueError("attempt worker lease is invalid")
        with self._lock:
            try:
                record = self._require_claim(claim)
            except ThreadExecutionError:
                return False
            record["lease_deadline"] = time.monotonic() + lease_seconds
            return True

    def peek_instructions(self, claim: AttemptClaim) -> tuple[dict, ...]:
        from .instruction_queue import access
        return access(self, claim, 'peek')

    def reserve_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None:
        from .instruction_queue import access
        return access(self, claim, 'reserve', instruction_id)

    def acknowledge_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None:
        from .instruction_queue import access
        return access(self, claim, 'acknowledge', instruction_id)

    def cancel_requested(self, claim: AttemptClaim) -> bool:
        with self._lock:
            self._require_claim(claim)
            from .mission_continuation import review_cancel_requested
            from .instruction_queue import replacement_item
            return (claim.attempt.attempt_id in self._cancel_requests
                    or replacement_item(self._snapshot, claim.attempt.attempt_id) is not None
                    or review_cancel_requested(self, claim))

    def rollback_context_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool:
        _identifier(error_code, name="selection.error_code")
        with self._lock:
            record = self._require_claim(claim)
            if record["attempt"].phase != "running":
                raise ThreadExecutionError("attempt is not running")
            active = self._snapshot.professional_context
            if (
                active.id != claim.professional_context.id
                or active.selection_revision != claim.professional_context.selection_revision
            ):
                return False
            activation = next(
                (
                    event for event in reversed(self._events)
                    if event.event_type in {
                        "selection_activated", "model_context_activated", "model_context_reopened",
                    }
                    and event.selection_revision == active.selection_revision
                    and event.model_context_id == active.id
                    and event.payload.get("activation_turn_id") == claim.attempt.turn_id
                ),
                None,
            )
            if activation is None:
                return False
            previous_context_document = activation.payload.get("previous_context")
            if activation.event_type in {"model_context_activated", "model_context_reopened"} and isinstance(previous_context_document, dict):
                try:
                    restored = ModelContextSnapshot.from_document(previous_context_document)
                except ThreadProtocolError:
                    return False
                previous_page = activation.payload.get("previous_grid_page_id")
                if not isinstance(previous_page, str):
                    return False
                event_type = "model_context_reverted"
                event_payload = {
                    "error_code": error_code,
                    "restored_context": restored.to_document(),
                    "restored_grid_page_id": previous_page,
                }
                event = self._append_control_event(
                    event_type=event_type, payload=event_payload, context=restored,
                )
                self._snapshot = replace(
                    self._snapshot, active_model_context=restored,
                    active_grid_page_id=previous_page,
                    last_event_seq=event.event_seq,
                )
                return True
            previous_document = activation.payload.get("previous_selection")
            previous_revision = activation.payload.get("previous_selection_revision")
            if not isinstance(previous_document, dict) or not isinstance(previous_revision, str):
                return False
            try:
                previous = ModelCapabilitySelection.from_document(previous_document)
            except ValueError:
                return False
            restored = replace(
                active, selection_revision=previous_revision,
                enabled_profiles=previous.enabled_profiles,
            )
            event = self._append_control_event(
                event_type="selection_reverted",
                payload={"error_code": error_code, "restored_selection": previous_document},
                context=restored,
            )
            self._snapshot = replace(
                self._snapshot, active_model_context=restored,
                last_event_seq=event.event_seq,
            )
            return True

    def rollback_selection_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool:
        return self.rollback_context_if_preparation_failed(claim, error_code=error_code)

    def interrupt_expired_attempts(self) -> int:
        cutoff = time.monotonic()
        interrupted = 0
        with self._lock:
            for record in list(self._attempts.values()):
                token = record.get("lease_token")
                if record["attempt"].phase != "running" or not token:
                    continue
                if record.get("execution_lane", "default") != self.execution_lane:
                    continue
                attempt = record["attempt"]
                events = [item for item in self._events if item.attempt_id == attempt.attempt_id]
                owner = _owner_fingerprint(token)
                diagnostics = {item.event_type for item in events if item.visibility == 'diagnostic'
                               and item.event_type in _WORKER_EXIT_EVENTS
                               and item.payload.get('owner_fingerprint') == owner}
                if 'attempt_worker_diagnostic' not in diagnostics:
                    deadline = record.get("lease_deadline")
                    if (deadline is not None and deadline <= cutoff
                            and not any(item.event_type == 'attempt_contact_delayed' for item in events)):
                        notice = self._append_event(event_type='attempt_contact_delayed',
                            attempt=attempt, payload=_CONTACT_DELAYED)
                        self._snapshot = replace(self._snapshot, last_event_seq=notice.event_seq)
                    continue
                terminal = replace(record["attempt"], phase="interrupted")
                from .thread_work import settle_task_state, work_event_payload
                work_snapshot, work_payload = work_event_payload(
                    replace(self._snapshot, current_attempt=None), record.get('task_context'),
                    terminal.attempt_id, 'interrupted')
                work_snapshot, work_payload = settle_task_state(
                    work_snapshot, work_payload, record.get('task_context'),
                    terminal, 'interrupted', record.get('submission'))
                self._commit_terminal(
                    record, terminal, work_snapshot,
                    {**_interruption_details(diagnostics), **work_payload},
                )
                interrupted += 1
        return interrupted

    def append_runtime_event(
        self, claim: AttemptClaim, *, event_type: str, payload: Mapping[str, Any],
        visibility: str = "public",
    ) -> EventEnvelope:
        _identifier(event_type, name="event_type")
        _validate_runtime_payload(event_type, payload, claim)
        with self._lock:
            record = self._require_claim(claim)
            if record["attempt"].phase != "running":
                raise ThreadExecutionError("attempt is not running")
            if visibility not in {"public", "diagnostic"}:
                raise ThreadProtocolError("event visibility is invalid")
            if event_type in {'historical_input_delivered', 'delegation_input_delivered'}:
                if event_type == 'historical_input_delivered':
                    from .historical_input_receipts import previous_delivery
                else:
                    from .delegation_resources import previous_delivery
                previous = previous_delivery(self, claim, payload)
                if visibility != 'public':
                    raise ThreadProtocolError('historical delivery must be public')
                if previous is not None:
                    return previous
            if event_type == 'native_artifact_published' and visibility == 'public':
                existing_artifacts = [
                    item for item in self._events
                    if item.attempt_id == claim.attempt.attempt_id
                    and item.event_type == 'native_artifact_published'
                    and item.visibility == 'public'
                ]
                admitted_payload, previous = _admit_or_dedupe_native_artifact(
                    existing_artifacts, payload, attempt_id=claim.attempt.attempt_id,
                )
                if previous is not None:
                    return previous
                if admitted_payload is None:
                    raise ThreadProtocolError("native artifact event was not admitted")
                payload = admitted_payload
            event = self._append_event(
                event_type=event_type, attempt=record["attempt"],
                payload=_owned_runtime_payload(event_type, payload, visibility, claim), visibility=visibility,
                context=record["model_context"],
            )
            if _event_indicates_gateway_access(event_type, payload):
                locked = self._gateway_binding
                if locked is None:
                    locked = _binding_from_submission(record.get('submission'))
                else:
                    locked = {**locked, 'locked': True}
                if locked is not None:
                    self._gateway_binding = locked
            self._snapshot = replace(self._snapshot, last_event_seq=event.event_seq)
            return event

    def _cancel_waiting_attempt(self, current: AttemptSnapshot) -> None:
        record = self._attempts[current.attempt_id]
        if record['attempt'].phase != 'accepted' or record['lease_token'] is not None:
            return
        from .thread_work import settle_early_task_state
        terminal = replace(current, phase='cancelled')
        updated, payload = settle_early_task_state(
            replace(self._snapshot, current_attempt=None), record.get('task_context'),
            terminal, record.get('submission'))
        event = self._append_event(event_type='attempt_cancelled', attempt=terminal,
                                   payload=payload, context=record.get('model_context'))
        record['attempt'] = terminal
        self._cancel_requests.discard(current.attempt_id)
        self._snapshot = replace(updated, last_event_seq=event.event_seq)

    def finish_attempt(
        self, claim: AttemptClaim, *, phase: str, payload: Mapping[str, Any],
    ) -> ThreadSnapshot:
        if phase not in {"completed", "failed", "cancelled", "interrupted"}:
            raise ValueError("attempt terminal phase is invalid")
        _validate_bounded_json(payload, name="attempt.payload", maximum=limits.control_document_bytes)
        write_id = _terminal_write_identity(claim, phase, payload)
        organizer_active = phase in {'completed', 'failed'} and _mission_owns_queued_input(
            self, claim.workspace_name, claim.submission)
        with self._lock:
            before = self._snapshot
            previous = self._attempts.get(claim.attempt.attempt_id)
            if (claim.thread_id == before.thread_id and previous is not None
                    and previous.get('terminal_write_id') == write_id):
                return before
            record = self._require_claim(claim)
            if record["attempt"].phase != "running":
                raise ThreadExecutionError("attempt is not running")
            from .goal_receipts import published_goal_refs
            refs = published_goal_refs([{'attempt_id': event.attempt_id, 'event_type': event.event_type,
                'payload': event.payload} for event in self._events], claim.attempt.attempt_id)
            work_snapshot, event_payload, projection_parts = _prepare_terminal_transition(
                self._snapshot, claim, phase, payload, saved_product_refs=refs)
            bind_checkpoint(event_payload, claim, phase, lambda: next((e.payload for e in reversed(self._events)
                if e.attempt_id == claim.attempt.attempt_id and e.event_type == 'runtime_event'
                and e.visibility == 'public' and e.payload.get('native_type') == 'tool_execution_end'
                and e.payload.get('tool_name') == 'agent_align_checkpoint'), None))
            def recent_events():
                from itertools import islice
                return islice(({'event_seq': e.event_seq, 'attempt_id': e.attempt_id, 'event_type': e.event_type,
                                'visibility': e.visibility, 'payload': e.payload} for e in reversed(self._events)
                    if e.attempt_id == claim.attempt.attempt_id and e.event_type == 'runtime_event'
                    and e.visibility == 'public' and e.payload.get('gateway_event_provenance') == HOST_VERIFIED_GATEWAY_EVENT
                    and ('gateway_call_trace' in e.payload or 'gateway_call_traces' in e.payload)), 16)
            _bind_gateway_reads(event_payload, claim, phase, recent_events)
            from .instruction_queue import replacement_item
            if phase == 'cancelled' and replacement_item(before, claim.attempt.attempt_id):
                event_payload = {**event_payload, 'reason': 'superseded_by_instruction'}
            terminal = replace(record["attempt"], phase=phase)
            self._commit_terminal(
                record, terminal, work_snapshot, event_payload, projection_parts=projection_parts,
                terminal_payload=payload, organizer_active=organizer_active, write_id=write_id,
            )
            snapshot = self._snapshot
        from .session_title_summary import schedule_completed_title
        schedule_completed_title(self, claim, phase, snapshot)
        return snapshot

    def _commit_terminal(
        self, record, terminal, work_snapshot, payload, *, projection_parts=(),
        terminal_payload=None, organizer_active=False, write_id=None,
    ) -> None:
        """Under the service lock, publish the terminal transition and its successor together."""
        from .instruction_queue import prepare_replacement
        from .native_artifact_projection import incomplete_capture_seals

        before = self._snapshot
        staged: list[EventEnvelope] = []

        def stage(kind, attempt, body, context):
            staged.append(self._draft_attempt_event(
                event_type=kind, attempt=attempt, payload=body, context=context,
                event_seq=before.last_event_seq + len(staged) + 1,
            ))

        context = record.get('model_context')
        published = [event.payload['artifact'] for event in self._events
                     if event.attempt_id == terminal.attempt_id
                     and event.event_type == 'native_artifact_published'
                     and isinstance(event.payload.get('artifact'), dict)]
        for artifact in incomplete_capture_seals(published):
            stage('native_artifact_published', terminal, {'artifact': artifact}, context)
        for part in projection_parts:
            stage('result_projection_part', terminal, part, context)
        stage('attempt_' + terminal.phase, terminal, payload, context)
        settled = replace(work_snapshot, current_attempt=None, last_event_seq=staged[-1].event_seq)

        replacement = prepare_replacement(
            before, settled, terminal.attempt_id, record.get('submission'),
            phase=terminal.phase, terminal_payload=terminal_payload, organizer_active=organizer_active,
            queued_attachments=lambda work, command: self._queued_attachments.get((work, command), []),
        )
        successor: dict[str, dict[str, Any]] = {}
        if replacement is not None:
            snapshot, attempt, task_context, submission, accepted = replacement
            if attempt.attempt_id in self._attempts:
                raise ThreadExecutionError('replacement attempt already exists')
            work_attempts = {identity: item for identity, item in self._attempts.items()
                             if item.get('task_context') is not None
                             and item['task_context'].binding == task_context.binding}
            conversation = _conversation_from_events(
                self._events + staged, work_attempts, snapshot.thread_id, settled.last_event_seq,
            )
            successor[attempt.attempt_id] = {
                'attempt': attempt, 'kind': 'send_auto', 'instruction': submission['input']['text'],
                'lease_token': None, 'lease_deadline': None, 'model_context': snapshot.active_model_context,
                'command_id': accepted['command_id'], 'conversation_context': conversation,
                'submission': submission, 'source_attempt_id': terminal.attempt_id, 'task_context': task_context,
                'execution_lane': self.execution_lane, 'owner_node_id': None,
            }
            stage('command_accepted', attempt, accepted, snapshot.active_model_context)
            settled = replace(snapshot, last_event_seq=staged[-1].event_seq)

        # No validation, callbacks or I/O after this point. An exception above
        # leaves even the original lease and the cancellation request intact.
        self._events.extend(staged)
        record['attempt'] = terminal
        record['lease_token'] = None
        record['lease_deadline'] = None
        if write_id is not None:
            record['terminal_write_id'] = write_id
        self._cancel_requests.discard(terminal.attempt_id)
        self._attempts.update(successor)
        self._snapshot = settled

    def validate_preview_claim(self, thread_id: str, attempt_id: str, lease_token: str,
                               workspace_name: str) -> None:
        with self._lock:
            self.require_workspace(thread_id, workspace_name)
            record = self._require_active_lease(thread_id, attempt_id, lease_token)
            if record['attempt'].phase != 'running' or attempt_id in self._cancel_requests:
                raise ThreadExecutionError('preview attempt is inactive')

    def _require_claim(self, claim: AttemptClaim) -> dict[str, Any]:
        return self._require_active_lease(claim.thread_id, claim.attempt.attempt_id, claim.lease_token)

    def _require_active_lease(self, thread_id: str, attempt_id: str, lease_token: str) -> dict[str, Any]:
        if thread_id != self._snapshot.thread_id:
            raise ThreadExecutionError("attempt thread is invalid")
        record = self._attempts.get(attempt_id)
        if (record is None or record["lease_token"] != lease_token
                or record["attempt"].phase != "running"):
            raise ThreadExecutionError("attempt lease is unavailable")
        return record

    def _selection_for_command(
        self, command: Mapping[str, Any],
    ) -> tuple[ModelCapabilitySelection | None, str | None]:
        if self._snapshot.pending_model_switch is not None:
            return None, "context_change_pending"
        current = (
            self._snapshot.pending_selection.enabled_profiles
            if self._snapshot.pending_selection is not None
            else self._snapshot.professional_context.enabled_profiles
        )
        payload = command["payload"]
        try:
            if command["kind"] == "enable_profile":
                reference = (payload["profile_id"], payload["profile_version"])
                if reference in current:
                    return None, "profile_already_enabled"
                selection = ModelCapabilitySelection((*current, reference))
            elif command["kind"] == "disable_profile":
                reference = (payload["profile_id"], payload["profile_version"])
                if reference not in current:
                    return None, "profile_not_enabled"
                selection = ModelCapabilitySelection(tuple(item for item in current if item != reference))
            else:
                selection = ModelCapabilitySelection(tuple(
                    (entry["profile_id"], entry["profile_version"])
                    for entry in payload["enabled_profiles"]
                ))
        except (KeyError, TypeError, ValueError):
            return None, "selection_invalid"
        catalog = self._capability_catalog
        if catalog is None:
            return None, "selection_catalog_unavailable"
        try:
            resolved = catalog.resolve(
                ThreadModelDescriptor(
                    self._snapshot.professional_context.model_id,
                    self._snapshot.professional_context.model_revision,
                    self._snapshot.professional_context.implementation_family,
                ),
                selection,
            )
        except (KeyError, TypeError, ValueError):
            return None, "selection_unavailable"
        if resolved != selection:
            return None, "selection_not_exact"
        return selection, None

    def _model_switch_for_command(
        self, command: Mapping[str, Any], *, allow_same: bool = False,
    ) -> tuple[PendingModelSwitchSnapshot | None, str | None]:
        if (command["payload"].get("reason") == "user_requested_work_reset"
                and self._snapshot.current_attempt is not None
                and self._snapshot.current_attempt.phase in {"accepted", "running", "waiting", "committing"}):
            return None, "attempt_in_progress"
        if self._snapshot.pending_model_switch is not None or self._snapshot.pending_selection is not None:
            return None, "context_change_pending"
        catalog = self._model_catalog
        if catalog is None:
            return None, "model_catalog_unavailable"
        try:
            descriptor = catalog.resolve(command["payload"]["model_id"])
        except (LookupError, TypeError, ValueError):
            return None, "model_unavailable"
        if not self.is_family_available(descriptor.implementation_family):
            return None, "worker_unavailable"
        if not descriptor.available:
            return None, descriptor.unavailable_reason or "model_unavailable"
        active = self._snapshot.professional_context
        if not allow_same and (
            descriptor.model_id == active.model_id
            and descriptor.model_revision == active.model_revision
            and descriptor.implementation_family == active.implementation_family
        ):
            return None, "model_already_active"
        selection = ModelCapabilitySelection.empty()
        if self._capability_catalog is not None:
            try:
                selection = self._capability_catalog.resolve(descriptor, None)
            except (KeyError, TypeError, ValueError):
                return None, "selection_unavailable"
        return PendingModelSwitchSnapshot(
            command_id=command["command_id"],
            model_id=descriptor.model_id,
            model_revision=descriptor.model_revision,
            implementation_family=descriptor.implementation_family,
            enabled_profiles=selection.enabled_profiles,
            reason="explicit_reopen" if command["kind"] == "reopen_model_context" else "model_switch",
            fresh_context_reason=(
                command["payload"].get("reason")
                if command["kind"] == "reopen_model_context" else None
            ),
        ), None

    def _activate_pending_model_switch(self, turn_id: str | None) -> None:
        pending = self._snapshot.pending_model_switch
        if pending is None:
            return
        previous = self._snapshot.professional_context
        active = ModelContextSnapshot(
            id="ctx_" + secrets.token_hex(10),
            model_id=pending.model_id,
            model_revision=pending.model_revision,
            implementation_family=pending.implementation_family,
            selection_revision="sel_0",
            enabled_profiles=pending.enabled_profiles,
        )
        event = self._append_control_event(
            event_type=(
                "model_context_reopened"
                if pending.reason == "explicit_reopen"
                else "model_context_activated"
            ),
            payload={
                "command_id": pending.command_id,
                **({"activation_turn_id": turn_id} if turn_id is not None else {}),
                "reason": pending.reason,
                **({"fresh_context_reason": pending.fresh_context_reason}
                   if pending.fresh_context_reason is not None else {}),
                "previous_context": previous.to_document(),
                "previous_grid_page_id": self._snapshot.active_grid_page_id,
                "active_grid_page_id": page_id_for_model(active.model_id),
                "model_context": active.to_document(),
            },
            context=active,
        )
        self._snapshot = replace(
            self._snapshot,
            active_model_context=active,
            active_grid_page_id=page_id_for_model(active.model_id),
            pending_model_switch=None,
            pending_selection=None,
            last_event_seq=event.event_seq,
        )
        self._model_workspace = synchronize_workspace(self._model_workspace, self._snapshot, self._model_catalog)

    def _activate_pending_selection(self, turn_id: str) -> None:
        pending = self._snapshot.pending_selection
        if pending is None:
            return
        context = self._snapshot.professional_context
        revision = _next_selection_revision(context.selection_revision, self._snapshot.last_event_seq)
        active = replace(
            context,
            selection_revision=revision,
            enabled_profiles=pending.enabled_profiles,
        )
        event = self._append_control_event(
            event_type="selection_activated",
            payload={
                "command_id": pending.command_id,
                "activation_turn_id": turn_id,
                "previous_selection_revision": context.selection_revision,
                "previous_selection": ModelCapabilitySelection(context.enabled_profiles).to_document(),
                "selection": ModelCapabilitySelection(pending.enabled_profiles).to_document(),
            },
            context=active,
        )
        self._snapshot = replace(
            self._snapshot,
            active_model_context=active,
            pending_selection=None,
            last_event_seq=event.event_seq,
        )

    def _append_control_event(
        self, *, event_type: str, payload: Mapping[str, Any],
        context: ModelContextSnapshot | None = None,
        event_version: int = 1,
    ) -> EventEnvelope:
        active = self._snapshot.active_model_context if context is None else context
        event = EventEnvelope(
            event_id="evt_" + secrets.token_hex(8),
            event_seq=self._snapshot.last_event_seq + 1,
            event_type=event_type, event_version=event_version,
            thread_id=self._snapshot.thread_id, run_id=self._snapshot.run.run_id,
            turn_id=None, attempt_id=None,
            model_context_id=None if active is None else active.id,
            selection_revision=None if active is None else active.selection_revision,
            occurred_at=_now(), visibility="public", payload=dict(payload),
        )
        self._events.append(event)
        return event

    def _append_event(
        self, *, event_type: str, attempt: AttemptSnapshot,
        payload: Mapping[str, Any], visibility: str = "public",
        context: ModelContextSnapshot | None = None,
    ) -> EventEnvelope:
        event = self._draft_attempt_event(event_type=event_type, attempt=attempt, payload=payload,
                                          visibility=visibility, context=context)
        self._events.append(event)
        return event

    def _draft_attempt_event(
        self, *, event_type: str, attempt: AttemptSnapshot,
        payload: Mapping[str, Any], visibility: str = "public",
        context: ModelContextSnapshot | None = None, event_seq: int | None = None,
    ) -> EventEnvelope:
        active = self._snapshot.active_model_context if context is None else context
        return EventEnvelope(
            event_id="evt_" + secrets.token_hex(8),
            event_seq=self._snapshot.last_event_seq + 1 if event_seq is None else event_seq,
            event_type=event_type, event_version=1,
            thread_id=self._snapshot.thread_id, run_id=self._snapshot.run.run_id,
            turn_id=attempt.turn_id, attempt_id=attempt.attempt_id,
            model_context_id=None if active is None else active.id,
            selection_revision=None if active is None else active.selection_revision,
            occurred_at=_now(), visibility=visibility, payload={**payload, **({"runtime_mode": attempt.runtime_mode} if event_type == "command_accepted" else {})},
        )

    def compact_before(self, base_event_seq: int) -> None:
        with self._lock:
            if type(base_event_seq) is not int or base_event_seq < self._snapshot.base_event_seq:
                raise ValueError("event base is invalid")
            if base_event_seq > self._snapshot.last_event_seq:
                raise ValueError("event base exceeds last event")
            self._snapshot = replace(self._snapshot, base_event_seq=base_event_seq)

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            self._check_thread(thread_id)
            if self._snapshot.current_attempt is not None or _application_case_active(self._snapshot):
                raise ThreadExecutionError('thread has active work')
            self._deleted = True
            self._events.clear()
            self._commands.clear()
            self._attempts.clear()

    def _check_thread(self, thread_id: str) -> None:
        if self._deleted or thread_id != self._snapshot.thread_id:
            raise ThreadNotFound(thread_id)

    @staticmethod
    def _parse_command(command: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(command, Mapping):
            raise ThreadProtocolError("command must be an object")
        if command.get('schema') == 'capstone-command/2':
            if command.get('kind') in MODEL_COMMANDS:
                from .thread_model_workspace import parse_workspace_command
                return parse_workspace_command(command)
            from .thread_work import parse_command
            return parse_command(command)
        unknown = set(command) - _COMMAND_FIELDS
        if unknown:
            raise ThreadProtocolError("command has unknown field: " + ", ".join(sorted(unknown)))
        required = _COMMAND_FIELDS - {"run_id"}
        missing = required - set(command)
        if missing:
            raise ThreadProtocolError("command is missing field: " + ", ".join(sorted(missing)))
        if command["schema"] != "capstone-command/1":
            raise ThreadProtocolError("command.schema is invalid")
        kind = command["kind"]
        if not isinstance(kind, str) or not _IDENTIFIER.fullmatch(kind):
            raise ThreadProtocolError("command.kind is invalid")
        expected = command["expected_event_seq"]
        if type(expected) is not int or expected < 0:
            raise ThreadProtocolError("command.expected_event_seq is invalid")
        payload = command["payload"]
        if not isinstance(payload, dict):
            raise ThreadProtocolError("command.payload is invalid")
        _validate_json(payload, name="command.payload")
        try:
            encoded_size = len(_canonical(command).encode('utf-8'))
        except (TypeError, ValueError):
            raise ThreadProtocolError("command is not JSON") from None
        require_capacity('command_bytes', encoded_size, phase='command')
        return {
            "command_id": _identifier(command["command_id"], name="command.command_id"),
            "idempotency_key": _identifier(command["idempotency_key"], name="command.idempotency_key"),
            "thread_id": _identifier(command["thread_id"], name="command.thread_id"),
            "run_id": None if command.get("run_id") is None else _identifier(command["run_id"], name="command.run_id"),
            "kind": kind, "expected_event_seq": expected, "payload": payload,
        }

    def _receipt(
        self, command: Mapping[str, Any], *, status: str,
        accepted_event_seq: int | None = None, rejection: str | None = None,
        target: dict[str, Any] | None = None,
    ) -> CommandReceipt:
        return CommandReceipt(
            command_id=command["command_id"], idempotency_key=command["idempotency_key"],
            thread_id=command["thread_id"], run_id=self._snapshot.run.run_id,
            status=status, accepted_event_seq=accepted_event_seq,
            rejection=rejection, target=target,
        )


@dataclass(frozen=True, slots=True)
class ThreadModelDescriptor:
    """Authority-resolved model identity used to create an immutable Context."""

    model_id: str
    model_revision: str
    implementation_family: str
    authority_model_ref: str | None = None
    display_name: str | None = None
    diagram_provider_id: str | None = None
    available: bool = True
    unavailable_reason: str | None = None
    catalog_group: str | None = None

    def __post_init__(self) -> None:
        if type(self.available) is not bool or (self.unavailable_reason is not None and not _IDENTIFIER.fullmatch(self.unavailable_reason)):
            raise ValueError("model availability is invalid")
        if self.catalog_group is not None and (not isinstance(self.catalog_group, str) or not re.fullmatch(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$", self.catalog_group)):
            raise ValueError("catalog_group is invalid")
        validate_model_id(self.model_id)
        if not isinstance(self.model_revision, str) or not self.model_revision.strip():
            raise ValueError("model_revision is invalid")
        if not isinstance(self.implementation_family, str) or not _IDENTIFIER.fullmatch(
            self.implementation_family
        ):
            raise ValueError("implementation_family is invalid")
        for name in ("authority_model_ref", "display_name", "diagram_provider_id"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} is invalid")


class ThreadModelCatalog(Protocol):
    default_model_id: str

    def resolve(self, model_id: str | None) -> ThreadModelDescriptor: ...


class ThreadCapabilityCatalog(Protocol):
    def resolve(
        self, model: ThreadModelDescriptor,
        selection: ModelCapabilitySelection | None = None,
    ) -> ModelCapabilitySelection: ...


class ThreadCreator:
    """Resolve a registered model once, then persist a pinned Thread snapshot."""

    def __init__(
        self,
        service: ThreadService,
        catalog: ThreadModelCatalog,
        capability_catalog: ThreadCapabilityCatalog | None = None,
    ) -> None:
        self._service = service
        self._catalog = catalog
        self._capability_catalog = capability_catalog
        configure_model = getattr(service, "set_model_catalog", None)
        if callable(configure_model):
            configure_model(catalog)
        if capability_catalog is not None:
            configure = getattr(service, "set_capability_catalog", None)
            if callable(configure):
                configure(capability_catalog)

    def entry_catalog(self) -> dict:
        return _thread_catalog_document(self._catalog, self._capability_catalog,
            _resolve_available_families(getattr(self._service, '_available_families', None)))

    def create(
        self,
        model_id: str | None = None,
        selection: ModelCapabilitySelection | None = None,
        *, model_free: bool = False, session_type: str | None = None,
        workspace_name: str = DEFAULT_WORKSPACE,
    ) -> ThreadSnapshot:
        name = normalize_workspace_name(workspace_name)
        def store(snapshot: ThreadSnapshot) -> ThreadSnapshot:
            # Preserve existing default callers that implement the original port.
            return (self._service.create_thread(snapshot) if name == DEFAULT_WORKSPACE
                    else self._service.create_thread(snapshot, workspace_name=name))
        names = {'grid-analysis':'电网分析与决策', 'enterprise-research':'企业研究与分析', 'general-chat':'通用聊天'}
        if session_type is not None and session_type not in names:
            raise ValueError('invalid session type')
        if session_type in {'enterprise-research', 'general-chat'}:
            model_free = True
        if session_type == 'grid-analysis' and (model_free or model_id is None):
            raise ValueError('grid session requires a registered model')
        title = SessionTitle.default(names[session_type]) if session_type else None
        if model_free:
            if model_id is not None or selection is not None:
                raise ValueError('model-free Thread cannot select a model')
            token = secrets.token_hex(10)
            return store(ThreadSnapshot(
                'thr_' + token, RunSnapshot('run_' + token, 'open'), None, None,
                None, 0, 0, minimum_protocol_version=2, session_type=session_type, session_title=title))
        started = time.perf_counter()
        descriptor = self._catalog.resolve(
            self._catalog.default_model_id if model_id is None else model_id
        )
        if not descriptor.available:
            raise ValueError(descriptor.unavailable_reason or "model_unavailable")
        token = secrets.token_hex(10)
        thread_id = 'thr_' + token
        record_thread_startup(thread_id, 'model_select', started)
        started = time.perf_counter()
        available = getattr(self._service, "is_family_available", None)
        if callable(available) and not available(descriptor.implementation_family):
            raise ValueError("worker_unavailable")
        record_thread_startup(thread_id, 'family_check', started)
        enabled_profiles = (
            self._capability_catalog.resolve(descriptor, selection).enabled_profiles
            if self._capability_catalog is not None
            else (() if selection is None else selection.enabled_profiles)
        )
        context = ModelContextSnapshot(
            id="ctx_" + token, model_id=descriptor.model_id,
            model_revision=descriptor.model_revision,
            implementation_family=descriptor.implementation_family,
            selection_revision="sel_0",
            enabled_profiles=enabled_profiles,
        )
        snapshot = ThreadSnapshot(
            thread_id="thr_" + token,
            run=RunSnapshot(run_id="run_" + token, state="open"),
            active_model_context=context,
            active_grid_page_id=page_id_for_model(descriptor.model_id),
            current_attempt=None, last_event_seq=0, base_event_seq=0,
            session_type=session_type, session_title=title,
        )
        return store(snapshot)


_THREAD_SCHEMA = """
CREATE TABLE IF NOT EXISTS capstone_presentation_templates (
    workspace text NOT NULL,
    template_id text NOT NULL,
    version text NOT NULL,
    owner_thread_id text NOT NULL,
    published boolean NOT NULL DEFAULT false,
    metadata jsonb NOT NULL,
    PRIMARY KEY (workspace,template_id,version)
);
CREATE INDEX IF NOT EXISTS capstone_presentation_templates_scope
    ON capstone_presentation_templates (workspace,published,owner_thread_id,template_id);
CREATE TABLE IF NOT EXISTS capstone_threads (
    thread_id text PRIMARY KEY,
    run_id text NOT NULL UNIQUE,
    run_state text NOT NULL CHECK (run_state IN ('created', 'open', 'closing', 'closed', 'failed')),
    model_context_id text NOT NULL,
    model_id text NOT NULL,
    model_revision text NOT NULL,
    implementation_family text NOT NULL,
    selection_revision text NOT NULL,
    enabled_profiles jsonb NOT NULL DEFAULT '[]'::jsonb,
    active_grid_page_id text NOT NULL,
    current_attempt jsonb,
    pending_selection jsonb,
    pending_model_switch jsonb,
    result_projections jsonb NOT NULL DEFAULT '[]'::jsonb,
    application_state jsonb,
    base_event_seq integer NOT NULL DEFAULT 0 CHECK (base_event_seq >= 0),
    last_event_seq integer NOT NULL DEFAULT 0 CHECK (last_event_seq >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS enabled_profiles jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS pending_selection jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS pending_model_switch jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS result_projections jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS application_state jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS mission_refs jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS session_title jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS session_type text;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS runtime_mode text NOT NULL DEFAULT 'capstone' CHECK (runtime_mode IN ('capstone', 'pi_reference'));
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS model_workspace jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS model_workspace_migrated boolean NOT NULL DEFAULT false;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS minimum_protocol_version integer NOT NULL DEFAULT 1;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS works jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS workspace_name text NOT NULL DEFAULT 'enterprise';
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS gateway_binding jsonb;
ALTER TABLE capstone_threads ALTER COLUMN model_context_id DROP NOT NULL;
ALTER TABLE capstone_threads ALTER COLUMN model_id DROP NOT NULL;
ALTER TABLE capstone_threads ALTER COLUMN model_revision DROP NOT NULL;
ALTER TABLE capstone_threads ALTER COLUMN implementation_family DROP NOT NULL;
ALTER TABLE capstone_threads ALTER COLUMN selection_revision DROP NOT NULL;
ALTER TABLE capstone_threads ALTER COLUMN active_grid_page_id DROP NOT NULL;
CREATE INDEX IF NOT EXISTS capstone_threads_catalog_idx ON capstone_threads(archived, created_at DESC, thread_id DESC);
CREATE INDEX IF NOT EXISTS capstone_threads_workspace_catalog_idx ON capstone_threads(workspace_name, archived, created_at DESC, thread_id DESC);
CREATE TABLE IF NOT EXISTS capstone_thread_events (
    thread_id text NOT NULL REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    event_seq integer NOT NULL CHECK (event_seq > 0),
    event_id text NOT NULL UNIQUE,
    event_type text NOT NULL,
    event_version integer NOT NULL CHECK (event_version > 0),
    run_id text NOT NULL,
    turn_id text,
    attempt_id text,
    model_context_id text,
    selection_revision text,
    occurred_at timestamptz NOT NULL,
    visibility text NOT NULL CHECK (visibility IN ('public', 'diagnostic')),
    payload jsonb NOT NULL,
    PRIMARY KEY (thread_id, event_seq)
);
CREATE TABLE IF NOT EXISTS capstone_thread_commands (
    thread_id text NOT NULL REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    idempotency_key text NOT NULL,
    request_hash text NOT NULL,
    command_id text NOT NULL,
    receipt jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, idempotency_key),
    UNIQUE (thread_id, command_id)
);
CREATE TABLE IF NOT EXISTS capstone_queued_attachments (
    thread_id text NOT NULL REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    work_id text NOT NULL,
    command_id text NOT NULL,
    manifests jsonb NOT NULL,
    PRIMARY KEY (thread_id, work_id, command_id)
);
CREATE TABLE IF NOT EXISTS capstone_thread_attempts (
    attempt_id text PRIMARY KEY,
    thread_id text NOT NULL REFERENCES capstone_threads(thread_id) ON DELETE CASCADE,
    run_id text NOT NULL,
    turn_id text NOT NULL,
    command_id text NOT NULL,
    kind text NOT NULL,
    instruction text NOT NULL,
    model_context_id text NOT NULL,
    selection_revision text NOT NULL,
    model_context_snapshot jsonb,
    phase text NOT NULL CHECK (phase IN ('accepted', 'running', 'waiting', 'committing', 'cancelled', 'interrupted', 'completed', 'failed')),
    lease_token text,
    lease_deadline timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (thread_id, command_id)
);
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS model_context_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS task_context_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ALTER COLUMN model_context_id DROP NOT NULL;
ALTER TABLE capstone_thread_attempts ALTER COLUMN selection_revision DROP NOT NULL;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS conversation_context_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS intent_input_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS intent_decision_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS submission_snapshot jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS terminal_write_id text;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS takeover_target_thread_id text;
ALTER TABLE capstone_threads ADD COLUMN IF NOT EXISTS session_skills jsonb;
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS runtime_mode text NOT NULL DEFAULT 'capstone' CHECK (runtime_mode IN ('capstone', 'pi_reference'));
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS execution_lane text NOT NULL DEFAULT 'default';
ALTER TABLE capstone_thread_attempts ADD COLUMN IF NOT EXISTS owner_node_id text;
ALTER TABLE capstone_thread_attempts DROP CONSTRAINT IF EXISTS capstone_thread_attempts_thread_id_turn_id_key;
CREATE INDEX IF NOT EXISTS capstone_thread_attempts_pending_idx
    ON capstone_thread_attempts(created_at, attempt_id)
    WHERE phase = 'accepted' AND lease_token IS NULL;
CREATE INDEX IF NOT EXISTS capstone_thread_attempts_lane_pending_idx
    ON capstone_thread_attempts(execution_lane, created_at, attempt_id)
    WHERE phase = 'accepted' AND lease_token IS NULL;
CREATE INDEX IF NOT EXISTS capstone_thread_events_attempt_seq_idx
    ON capstone_thread_events (thread_id, attempt_id, event_seq);
CREATE INDEX IF NOT EXISTS capstone_thread_attempts_phase_lease_idx
    ON capstone_thread_attempts (phase, lease_deadline);
CREATE INDEX IF NOT EXISTS capstone_thread_attempts_lane_phase_lease_idx
    ON capstone_thread_attempts (execution_lane, phase, lease_deadline);
CREATE INDEX IF NOT EXISTS capstone_thread_attempts_thread_id_idx
    ON capstone_thread_attempts (thread_id);
"""


def _timestamp(value: Any) -> str:
    if isinstance(value, datetime):
        value = value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return str(value)


class PostgresThreadService(NativeExecutionOwner):
    def list_action_proposals(self, thread_id, status, action_type, limit, after) -> dict:
        from .action_proposals import postgres_list
        return postgres_list(self, thread_id, status, action_type, limit, after)

    def resolve_action_proposal(self, thread_id, proposal_id, status, note) -> dict:
        from .action_proposals import postgres_resolve
        return postgres_resolve(self, thread_id, proposal_id, status, note)

    def goal_continuation_candidates(self, limit=32, *, include_planning=False, include_review=False):
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError('invalid goal scan limit')
        with self._connect() as connection:
            rows = connection.execute("""SELECT thread_id FROM capstone_threads
                WHERE NOT archived AND current_attempt IS NULL AND EXISTS (
                    SELECT 1 FROM jsonb_array_elements(works) AS work
                    WHERE work->'goal_mode'->>'state' = %s
                    AND jsonb_exists(work, %s))
                ORDER BY thread_id LIMIT %s""",
                ('waiting' if include_review else 'ready',
                 'goal_step_review' if include_review else
                 'goal_plan_pending' if include_planning else 'goal_continuation', limit)).fetchall()
        return [row['thread_id'] for row in rows]

    def _submit_skill_preferences(self, connection, thread, snapshot, parsed, request_hash):
        from .session_skill_preferences import apply_preferences
        duplicate = connection.execute('SELECT 1 FROM capstone_thread_commands WHERE thread_id=%s AND command_id=%s',
                                       (snapshot.thread_id, parsed['command_id'])).fetchone()
        if duplicate:
            return self._receipt(parsed, status='rejected', rejection='command_id_conflict')
        settings, rejection = apply_preferences(snapshot, parsed,
            archived=thread['archived'], provider=self._input_catalog_provider)
        event_seq = None
        if settings is not None:
            event_seq = snapshot.last_event_seq + 1
            event = EventEnvelope(event_id='evt_' + secrets.token_hex(8), event_seq=event_seq,
                event_type='session_skills_changed', event_version=1, thread_id=snapshot.thread_id,
                run_id=snapshot.run.run_id, turn_id=None, attempt_id=None, model_context_id=None,
                selection_revision=None, occurred_at=_now(), visibility='public',
                payload={'command_id': parsed['command_id'], 'session_skills': settings})
            self._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET session_skills=%s, last_event_seq=%s WHERE thread_id=%s',
                               (Jsonb(settings), event_seq, snapshot.thread_id))
        receipt = self._receipt({**parsed, 'run_id': snapshot.run.run_id},
            status='rejected' if rejection else 'accepted', rejection=rejection, accepted_event_seq=event_seq)
        connection.execute('INSERT INTO capstone_thread_commands (thread_id,idempotency_key,request_hash,command_id,receipt) VALUES (%s,%s,%s,%s,%s)',
            (snapshot.thread_id, parsed['idempotency_key'], request_hash, parsed['command_id'], Jsonb(receipt.to_document())))
        return receipt

    def _submit_progress(self, connection, thread, snapshot, parsed, request_hash):
        from .session_control import read_progress
        duplicate = connection.execute('SELECT 1 FROM capstone_thread_commands WHERE thread_id=%s AND command_id=%s',
                                       (snapshot.thread_id, parsed['command_id'])).fetchone()
        if duplicate:
            return self._receipt(parsed, status='rejected', rejection='command_id_conflict')
        after, rejection, progress = read_progress(snapshot, parsed, archived=thread['archived'])
        event_seq = None
        if progress is not None:
            event_seq = after.last_event_seq
            event = self._make_control_event(thread, snapshot.active_model_context, event_seq=event_seq,
                                             event_type='work_progress_reported', payload=progress)
            self._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                               (event_seq, snapshot.thread_id))
        receipt = self._receipt({**parsed, 'run_id': snapshot.run.run_id},
            status='rejected' if rejection else 'accepted', rejection=rejection, accepted_event_seq=event_seq)
        connection.execute('INSERT INTO capstone_thread_commands (thread_id,idempotency_key,request_hash,command_id,receipt) VALUES (%s,%s,%s,%s,%s)',
            (snapshot.thread_id, parsed['idempotency_key'], request_hash, parsed['command_id'], Jsonb(receipt.to_document())))
        return receipt

    def _submit_title(self, connection, thread, snapshot, parsed, request_hash):
        from .session_title import rename_session
        duplicate = connection.execute('SELECT 1 FROM capstone_thread_commands WHERE thread_id=%s AND command_id=%s',
                                       (snapshot.thread_id, parsed['command_id'])).fetchone()
        if duplicate:
            return self._receipt(parsed, status='rejected', rejection='command_id_conflict')
        title, rejection = rename_session(snapshot, parsed, archived=thread['archived'])
        event_seq = None
        if title is not None:
            event_seq = snapshot.last_event_seq + 1
            event = EventEnvelope(event_id='evt_' + secrets.token_hex(8), event_seq=event_seq,
                event_type='session_title_changed', event_version=1, thread_id=snapshot.thread_id,
                run_id=snapshot.run.run_id, turn_id=None, attempt_id=None, model_context_id=None,
                selection_revision=None, occurred_at=_now(), visibility='public',
                payload={'command_id': parsed['command_id'], 'session_title': title.to_document()})
            self._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET session_title=%s, last_event_seq=%s WHERE thread_id=%s',
                               (Jsonb(title.to_document()), event_seq, snapshot.thread_id))
        receipt = self._receipt({**parsed, 'run_id': snapshot.run.run_id},
            status='rejected' if rejection else 'accepted', rejection=rejection, accepted_event_seq=event_seq)
        connection.execute('INSERT INTO capstone_thread_commands (thread_id,idempotency_key,request_hash,command_id,receipt) VALUES (%s,%s,%s,%s,%s)',
            (snapshot.thread_id, parsed['idempotency_key'], request_hash, parsed['command_id'], Jsonb(receipt.to_document())))
        return receipt

    def _submit_takeover_command(self, connection, thread, snapshot, parsed, request_hash):
        from .task_handoff import lock_takeover_command_source, parse_task_handoff, reserve_instruction_takeover

        steering = parsed['kind'] == 'takeover_instruction'
        fields = {'source', 'text'} if steering else {'source'}
        if (parsed['target'] != {'kind': 'work', 'id': 'new', 'expected_revision': 0}
                or set(parsed['payload']) != fields):
            raise ThreadProtocolError('invalid Instruction takeover target')
        source = parse_task_handoff(parsed['payload']['source'])
        rejection = 'instruction_takeover_unavailable'
        if parsed.get('run_id') in {None, snapshot.run.run_id}:
            if steering:
                locked = lock_takeover_command_source(connection, thread['workspace_name'], source)
                if (locked is not None and locked['takeover_target_thread_id'] == snapshot.thread_id
                        and not thread['archived'] and snapshot.run.state == 'open'):
                    source_row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s',
                                                    (source['thread_id'],)).fetchone()
                    identity = 'cmd_takeover_' + hashlib.sha256(
                        f"{snapshot.thread_id}:{parsed['command_id']}".encode()).hexdigest()
                    forwarded = {**parsed, 'kind': 'queue_instruction', 'thread_id': source['thread_id'],
                        'run_id': source_row['run_id'], 'command_id': identity, 'idempotency_key': identity,
                        'target': {'kind': 'work', 'id': source['work_id'], 'expected_revision': source['work_revision']},
                        'payload': {'text': parsed['payload']['text']}}
                    outcome = self._submit_work(connection, source_row, self._snapshot_from_row(source_row),
                                                forwarded, request_hash, takeover_target=snapshot.thread_id)
                    rejection = outcome.rejection
            elif reserve_instruction_takeover(connection, thread['workspace_name'], snapshot.thread_id, source):
                rejection = None
        accepted = rejection is None
        event_seq = None
        if accepted:
            event_seq = snapshot.last_event_seq + 1
            self._insert_event(connection, EventEnvelope(
                event_id='evt_' + secrets.token_hex(8), event_seq=event_seq,
                event_type='instruction_takeover_guidance' if steering else 'instruction_takeover_reserved',
                event_version=1, thread_id=snapshot.thread_id,
                run_id=snapshot.run.run_id, turn_id=None, attempt_id=None, model_context_id=None,
                selection_revision=None, occurred_at=_now(), visibility='public',
                payload={'command_id': parsed['command_id'], 'source': source}))
            connection.execute('UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                               (event_seq, snapshot.thread_id))
        receipt = self._receipt({**parsed, 'run_id': snapshot.run.run_id},
            status='accepted' if accepted else 'rejected', accepted_event_seq=event_seq,
            rejection=rejection)
        connection.execute('''INSERT INTO capstone_thread_commands
            (thread_id,idempotency_key,request_hash,command_id,receipt) VALUES (%s,%s,%s,%s,%s)''',
            (snapshot.thread_id, parsed['idempotency_key'], request_hash, parsed['command_id'], Jsonb(receipt.to_document())))
        return receipt

    def _submit_work(self, connection, thread, snapshot, parsed, request_hash, *, takeover_target=None):
        if thread['archived'] and parsed['kind'] in _GOAL_MAINTENANCE_COMMANDS:
            # Archive is reversible. Do not consume a pending command's identity.
            return self._receipt(parsed, status='rejected', rejection='thread_archived')
        from .thread_work import apply_work, create_attempt, project_work, execution_model
        duplicate = connection.execute('SELECT 1 FROM capstone_thread_commands WHERE thread_id=%s AND command_id=%s',
                                       (snapshot.thread_id, parsed['command_id'])).fetchone()
        if duplicate:
            return self._receipt(parsed, status='rejected', rejection='command_id_conflict')
        if parsed['kind'] in {'reserve_instruction_takeover', 'takeover_instruction'}:
            return self._submit_takeover_command(connection, thread, snapshot, parsed, request_hash)
        if parsed['kind'] == 'continue_instruction_takeover':
            from .task_handoff import parse_task_handoff
            if set(parsed['payload']) != {'source', 'text'}:
                raise ThreadProtocolError('invalid Instruction takeover continuation')
            source = parse_task_handoff(parsed['payload']['source'])
            settled = connection.execute("""
                SELECT 1 FROM capstone_thread_attempts attempt
                JOIN capstone_threads source ON source.thread_id=attempt.thread_id
                WHERE source.workspace_name=%s AND attempt.thread_id=%s AND attempt.attempt_id=%s
                  AND attempt.takeover_target_thread_id=%s
                  AND attempt.phase IN ('completed', 'interrupted', 'failed', 'cancelled')
            """, (thread['workspace_name'], source['thread_id'], source['revision_ref'], snapshot.thread_id)).fetchone()
            if settled is None or 'mission_id' in source:
                return self._receipt(parsed, status='rejected', rejection='instruction_takeover_unavailable')
            parsed = {**parsed, 'kind': 'send_message',
                      'payload': {'text': parsed['payload']['text'], 'task_handoff': source}}
        prepared, submission, input_rejection = _work_send_input(
            snapshot, parsed, self._input_catalog_provider, self._capability_catalog,
            previous_submission=lambda key: (connection.execute(
                "SELECT submission_snapshot FROM capstone_thread_attempts WHERE thread_id=%s AND attempt_id=%s",
                (snapshot.thread_id, key)).fetchone() or {}).get('submission_snapshot'))
        if input_rejection is None and 'task_handoff' in parsed['payload']:
            from .task_handoff import freeze_task_handoff
            host = getattr(self, 'control_host', None)
            handoff = freeze_task_handoff(connection, thread, parsed['payload']['task_handoff'],
                                          control=None if host is None else host.service)
            if handoff is None:
                input_rejection = 'task_handoff_unavailable'
            else:
                submission = {**(submission or {}), '_task_handoff': handoff}
        if input_rejection is None and not _answer_only(submission) and parsed['kind'] in {'send_message', 'start_work', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'}:
            from .thread_materials import freeze_material_submission
            submission, input_rejection = freeze_material_submission(self, prepared, parsed['payload'], submission,
                connection=connection, work_id=parsed['target']['id'],
                resume_goal_inputs=parsed['kind'] in {'resume_goal', 'continue_goal'})
            if input_rejection is None:
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, prepared, parsed['payload'], submission, connection=connection)
        if input_rejection is None and not _answer_only(submission) and parsed['kind'] == 'start_work':
            saved_work = next((item for item in prepared.works if item['work_id'] == parsed['target']['id']), None)
            if saved_work is not None and saved_work.get('context_product_refs'):
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, prepared,
                    {'context_product_refs': saved_work['context_product_refs']}, submission, connection=connection)
        catalog_source = _goal_catalog_source(prepared, parsed)
        queue_after_attempt = False
        queued_attachments = []
        if parsed['kind'] == 'queue_instruction' and prepared.current_attempt is not None:
            from .instruction_queue import can_defer, enqueue_rejection, freeze_queue_attachments
            saved = connection.execute('''SELECT submission_snapshot, takeover_target_thread_id
                FROM capstone_thread_attempts WHERE thread_id=%s AND attempt_id=%s''',
                (snapshot.thread_id, prepared.current_attempt.attempt_id)).fetchone()
            frozen = {} if saved is None else saved['submission_snapshot'] or {}
            queue_rejection = enqueue_rejection(frozen.get('_native_execution'), prepared, parsed['target']['id'])
            queue_after_attempt = can_defer(prepared, parsed, queue_rejection)
            if not queue_after_attempt:
                input_rejection = queue_rejection or input_rejection
            if saved is not None and saved['takeover_target_thread_id'] != takeover_target:
                input_rejection = 'instruction_takeover_unavailable'
            if 'attachment_refs' in parsed['payload'] and input_rejection is None:
                try:
                    if not queue_after_attempt:
                        raise ValueError('queued attachments require a separate Instruction')
                    queued_attachments = freeze_queue_attachments(self, snapshot.thread_id,
                        parsed['payload']['attachment_refs'], connection=connection)
                except (ValueError, KeyError):
                    input_rejection = 'attachment_unavailable'
        if not input_rejection and (submission or {}).get('alignment_response'):
            source_id = parsed['payload'].get('source_attempt_id')
            latest = next((w.get('latest_attempt_id') for w in snapshot.works
                           if w['work_id'] == parsed['target']['id']), None)
            row = connection.execute("""SELECT payload FROM capstone_thread_events
                WHERE thread_id=%s AND attempt_id=%s AND event_type='attempt_completed'
                  AND visibility='public' ORDER BY event_seq DESC LIMIT 1""",
                (snapshot.thread_id, source_id)).fetchone()
            if not checks_pending_choice(submission, source_id, latest, row and row['payload']):
                input_rejection = 'alignment_checkpoint_unavailable'
        updated, rejection, work = apply_work(prepared, parsed, archived=thread['archived'],
                                              queue_after_attempt=queue_after_attempt, answer_only=_answer_only(submission))
        rejection = input_rejection or rejection
        if rejection is None:
            submission = _goal_admission_catalog(self, updated, parsed, work, submission)
        native_binding, gateway_state = self._native_binding, None
        answer_only = _answer_only(submission)
        if answer_only and (native_binding is None or updated.active_model_context is not None
                            and updated.session_type not in {'enterprise-research', 'general-chat'}):
            rejection = rejection or 'execution_unavailable'
        if rejection is None and not answer_only and parsed['kind'] in {'send_message', 'start_work', 'work_message', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'}:
            native_binding, gateway_state, rejection = self.gateway_admission(self._thread_gateway_row(connection, thread))
        event_seq = None
        target = None
        attempt = task_context = None
        instruction = None
        previous_id = next((item.get('latest_attempt_id') for item in snapshot.works
                            if item['work_id'] == parsed['target']['id']), None)
        if parsed['kind'] == 'send_message' and 'source_attempt_id' in parsed['payload']:
            source_id = parsed['payload']['source_attempt_id']
            source = connection.execute("""SELECT 1 FROM capstone_thread_attempts WHERE thread_id=%s
                AND attempt_id=%s AND task_context_snapshot->'binding'->>'work_id'=%s""",
                (snapshot.thread_id, source_id, parsed['target']['id'])).fetchone()
            if source is None:
                rejection = 'source_attempt_unavailable'
            else:
                previous_id = source_id
        excluded_source = False
        if previous_id and 'source_attempt_id' not in parsed['payload']:
            owner = connection.execute("""SELECT COALESCE(submission_snapshot->>'_debug_investigation',submission_snapshot->>'_debug_history') AS owner
                FROM capstone_thread_attempts WHERE thread_id=%s AND attempt_id=%s""",
                (snapshot.thread_id, previous_id)).fetchone()
            if owner and owner['owner'] is not None and owner['owner'] != investigation_admission.get():
                excluded_source = True
                prior = connection.execute("""SELECT attempt_id FROM capstone_thread_attempts WHERE thread_id=%s
                    AND task_context_snapshot->'binding'->>'work_id'=%s
                    AND COALESCE(submission_snapshot->>'_debug_investigation',submission_snapshot->>'_debug_history') IS NULL
                    ORDER BY created_at DESC,attempt_id DESC LIMIT 1""", (snapshot.thread_id, parsed['target']['id'])).fetchone()
                previous_id = prior['attempt_id'] if prior else None
        if rejection is None and parsed['kind'] in {'start_work', 'send_message', 'start_goal', 'resume_goal', 'continue_goal', 'admit_goal_plan'} and work is not None and work['status'] == 'queued':
            assert work is not None
            selected_model = None if answer_only else execution_model(updated)
            if selected_model is not None and not self.is_family_available(selected_model.implementation_family):
                rejection = 'worker_unavailable'
            else:
                turn_id = 'turn_' + secrets.token_hex(8)
                if not answer_only and updated.pending_model_switch is not None:
                    updated = self._activate_pending_model_switch(connection, thread, updated, turn_id)
                if not answer_only and updated.pending_selection is not None:
                    updated = self._activate_pending_selection(connection, thread, updated, turn_id)
                refreshed = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s', (snapshot.thread_id,)).fetchone()
                assert refreshed is not None
                thread = refreshed
                updated, attempt, task_context, instruction = create_attempt(
                    updated, work, turn_id=turn_id,
                    bind_task_state=parsed['kind'] == 'send_message')
                if excluded_source:
                    task_context = replace(task_context, task_state_ref=previous_id)
                    work['task_context'] = task_context.to_document()
        if rejection is None:
            assert work is not None
            if gateway_state is not None:
                connection.execute('UPDATE capstone_threads SET gateway_binding=%s WHERE thread_id=%s',
                                   (Jsonb(gateway_state), snapshot.thread_id))
            if queued_attachments:
                connection.execute("""INSERT INTO capstone_queued_attachments
                    (thread_id, work_id, command_id, manifests) VALUES (%s,%s,%s,%s)""",
                    (snapshot.thread_id, work['work_id'], parsed['command_id'], Jsonb(queued_attachments)))
            event_seq = updated.last_event_seq + 1
            event = EventEnvelope('evt_' + secrets.token_hex(8), event_seq, 'command.applied', 2,
                snapshot.thread_id, snapshot.run.run_id, None, None,
                thread['model_context_id'], thread['selection_revision'], _now(), 'public',
                {'command_id': parsed['command_id'], 'work_id': work['work_id'], 'work': project_work(updated, work)})
            self._insert_event(connection, event)
            target = {'kind': 'work', 'id': work['work_id'], 'expected_revision': work['revision']}
            last_event_seq = event_seq
            if attempt is not None:
                assert task_context is not None
                assert instruction is not None
                accepted = self._make_attempt_event(thread, attempt, event_seq=event_seq + 1,
                    event_type='command_accepted', context=updated.active_model_context, payload={
                        'command_id': parsed['command_id'], 'kind': 'send_auto',
                        **selection_receipt(submission, previous_id),
                        'attachment_refs': (submission or {}).get('attachment_refs', []),
                        'payload': {'text': parsed['payload']['text'] if parsed['kind'] == 'send_message' else instruction,
                            **({'source_attempt_id': previous_id} if previous_id else {})},
                        'work_id': work['work_id'], 'work': project_work(updated, work)})
                self._insert_event(connection, accepted)
                context = updated.active_model_context
                from .native_conversation import binding_for_session
                if context is None:
                    assert self._native_binding is not None
                    submission = {**(submission or {}), '_native_execution': binding_for_session(native_binding, snapshot.session_type, answer_only=answer_only)}
                    published = None if answer_only else _published_application_catalog(self)
                    if published is not None:
                        submission['_application_catalog'] = published
                else:
                    submission = freeze_activated_submission(submission, context)
                    if native_binding is not None and snapshot.session_type in {'enterprise-research', 'general-chat'}:
                        # The open model stays a management object. This session's
                        # later instructions remain on the unified state-machine main chain.
                        submission = {**(submission or {}),
                            '_native_execution': binding_for_session(native_binding, snapshot.session_type, answer_only=answer_only)}
                        published = None if answer_only else _published_application_catalog(self)
                        if published is not None and '_application_catalog' not in submission:
                            submission['_application_catalog'] = published
                if not answer_only and updated.session_type == 'enterprise-research' and submission is not None and '_native_execution' in submission:
                    submission['_answer_core_summary'] = True
                    if '_application_catalog' not in submission and catalog_source is not None:
                        source = connection.execute("""SELECT submission_snapshot->'_application_catalog' AS catalog
                            FROM capstone_thread_attempts
                            WHERE attempt_id=%s AND thread_id=%s AND run_id=%s AND phase='completed'
                            AND task_context_snapshot->'binding' = %s
                            AND model_context_snapshot IS NOT DISTINCT FROM %s::jsonb""",
                            (catalog_source, snapshot.thread_id, snapshot.run.run_id, Jsonb(task_context.binding.to_document()),
                             None if context is None else Jsonb(context.to_document()))).fetchone()
                        if source is not None and isinstance(source['catalog'], Mapping):
                            submission['_application_catalog'] = source['catalog']
                from .mission_origin import bind_submission
                if not answer_only:
                    submission = bind_submission(updated, work['work_id'], submission, instruction=instruction)
                    from .session_goal_plan import bind_goal_step
                    submission = bind_goal_step(submission, work)
                if parsed['kind'] == 'send_message':
                    submission = {**(submission or {}), '_instruction_command_id': parsed['command_id']}
                connection.execute("""INSERT INTO capstone_thread_attempts
                    (attempt_id,thread_id,run_id,turn_id,command_id,kind,instruction,model_context_id,
                     selection_revision,model_context_snapshot,conversation_context_snapshot,
                     task_context_snapshot,runtime_mode,submission_snapshot,execution_lane,phase)
                    VALUES (%s,%s,%s,%s,%s,'send_auto',%s,%s,%s,%s,%s,%s,%s,%s,%s,'accepted')""",
                    (attempt.attempt_id, snapshot.thread_id, snapshot.run.run_id, attempt.turn_id,
                     parsed['command_id'], instruction, None if context is None else context.id,
                     None if context is None else context.selection_revision,
                     None if context is None else Jsonb(context.to_document()), Jsonb(_conversation_from_postgres(connection,
                         snapshot.thread_id, event_seq - 1, work_id=work['work_id'], investigation=investigation_admission.get()).to_document()),
                     Jsonb(task_context.to_document()), attempt.runtime_mode,
                     None if submission is None else Jsonb(submission), self.execution_lane))
                last_event_seq = accepted.event_seq
                target.update(turn_id=attempt.turn_id, attempt_id=attempt.attempt_id)
            if parsed['kind'] == 'cancel_work' or (work is not None and work.get('pending_goal_control') is not None):
                current = updated.current_attempt
                assert current is not None
                requested = self._make_attempt_event(thread, current, event_seq=last_event_seq + 1,
                    event_type='attempt_cancel_requested', payload={
                        'command_id': parsed['command_id'], 'attempt_id': current.attempt_id,
                        'work_id': work['work_id'], 'work': project_work(updated, work)})
                self._insert_event(connection, requested)
                last_event_seq = requested.event_seq
                target.update(turn_id=current.turn_id, attempt_id=current.attempt_id)
            connection.execute('UPDATE capstone_threads SET minimum_protocol_version=2, works=%s, last_event_seq=%s, current_attempt=%s WHERE thread_id=%s',
                (Jsonb(list(updated.works)), last_event_seq,
                 None if updated.current_attempt is None else Jsonb(updated.current_attempt.to_document()), snapshot.thread_id))
            if parsed['kind'] == 'cancel_work' or (work is not None and work.get('pending_goal_control') is not None):
                self._cancel_waiting_attempt(connection, snapshot.thread_id)
        receipt = self._receipt({**parsed, 'run_id': snapshot.run.run_id}, status='rejected' if rejection else 'accepted', rejection=rejection,
            accepted_event_seq=event_seq, target=target)
        connection.execute('INSERT INTO capstone_thread_commands (thread_id,idempotency_key,request_hash,command_id,receipt) VALUES (%s,%s,%s,%s,%s)',
            (snapshot.thread_id, parsed['idempotency_key'], request_hash, parsed['command_id'], Jsonb(receipt.to_document())))
        return receipt

    """Durable Thread projection store kept separate from the legacy session ledger."""

    @staticmethod
    def _thread_gateway_row(connection, row):
        if row.get('gateway_binding') is not None:
            return row['gateway_binding']
        first = connection.execute('SELECT submission_snapshot FROM capstone_thread_attempts WHERE thread_id=%s ORDER BY created_at,attempt_id LIMIT 1',
                                   (row['thread_id'],)).fetchone()
        return historical_binding(first['submission_snapshot']) if first else None

    def gateway_bound_thread_counts(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT gateway_binding->>'connection_id' AS conn_id, COUNT(*)::int AS cnt
                   FROM capstone_threads
                   WHERE gateway_binding IS NOT NULL
                     AND COALESCE((gateway_binding->>'locked')::boolean, false) = true
                     AND gateway_binding->>'connection_id' IS NOT NULL
                   GROUP BY 1"""
            ).fetchall()
        return {row['conn_id']: int(row['cnt']) for row in rows if row.get('conn_id')}

    def read_thread_gateway(self, thread_id):
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s', (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            return self._thread_gateway_row(connection, row)

    def select_thread_gateway(self, thread_id, binding):
        from psycopg.types.json import Jsonb
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            existing = self._thread_gateway_row(connection, row)
            if existing is not None and existing.get('locked') is True:
                raise ThreadProtocolError('gateway_session_locked')
            current = row.get('current_attempt')
            if isinstance(current, dict) and current.get('phase') in {'accepted', 'running'}:
                raise ThreadProtocolError('gateway_connection_busy')
            value = None if binding is None else {**binding, 'locked': False}
            connection.execute('UPDATE capstone_threads SET gateway_binding=%s WHERE thread_id=%s',
                               (None if value is None else Jsonb(value), thread_id))
            return value

    def lock_thread_gateway(self, thread_id, *, connection_id: str | None = None, instance_id: str | None = None):
        from psycopg.types.json import Jsonb
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE', (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            existing = self._thread_gateway_row(connection, row)
            if existing is not None:
                if existing.get('locked') is True:
                    return dict(existing)
                updated = {**existing, 'locked': True}
                if not updated.get('connection_id') and connection_id:
                    updated['connection_id'] = connection_id
                if not updated.get('instance_id') and instance_id:
                    updated['instance_id'] = instance_id
            elif connection_id or instance_id:
                updated = {
                    'connection_id': connection_id,
                    'instance_id': instance_id,
                    'locked': True,
                    'identity': {'instance_id': instance_id} if instance_id else {},
                }
            else:
                return None
            connection.execute('UPDATE capstone_threads SET gateway_binding=%s WHERE thread_id=%s', (Jsonb(updated), thread_id))
            return updated

    def set_input_catalog_provider(self, provider) -> None:
        self._input_catalog_provider = provider

    def input_catalog(self, thread_id: str) -> dict:
        if self._input_catalog_provider is None:
            raise ThreadExecutionError('input catalog is unavailable')
        document = self._input_catalog_provider(self.snapshot(thread_id))
        from .thread_materials import material_page
        return {**document, 'materials': material_page(self, thread_id)['materials']}

    def __init__(
        self,
        dsn: str,
        *,
        capability_catalog: ThreadCapabilityCatalog | None = None,
        model_catalog: ThreadModelCatalog | None = None,
        execution_lane: str = "default",
        executor_node_id: str | None = None,
    ) -> None:
        if not dsn:
            raise ValueError("database URL is required")
        self.dsn = dsn
        self.execution_lane = _checked_execution_lane(execution_lane)
        self.executor_node_id = _checked_executor_node(executor_node_id)
        self._input_catalog_provider = None
        self._capability_catalog = capability_catalog
        self._model_catalog = model_catalog
        self._catalog_context: Mapping[str, object] | None = None
        self._available_families: FamilyAvailability = None
        self._pool = DatabaseConnectionPool(self.dsn, row_factory=cast(Any, dict_row))

    def set_capability_catalog(self, capability_catalog: ThreadCapabilityCatalog) -> None:
        if not callable(getattr(capability_catalog, "resolve", None)):
            raise TypeError("capability catalog is invalid")
        self._capability_catalog = capability_catalog

    def set_model_catalog(self, model_catalog: ThreadModelCatalog) -> None:
        if not callable(getattr(model_catalog, "resolve", None)):
            raise TypeError("model catalog is invalid")
        self._model_catalog = model_catalog

    def set_catalog_context(self, catalog_context: Mapping[str, object]) -> None:
        if not isinstance(catalog_context, Mapping):
            raise TypeError("catalog context is invalid")
        self._catalog_context = cast(
            Mapping[str, object],
            json.loads(_canonical(catalog_context)),
        )

    def set_application_catalog(self, catalog_document: Mapping[str, object]) -> None:
        """Register a public application catalog (including model-free external Domain Packs)."""
        self.set_catalog_context(catalog_document)

    def _connect(self) -> AbstractContextManager[psycopg.Connection[dict[str, Any]]]:
        return self._pool.connection()

    def initialize(self) -> None:
        from .resource_projection import SCHEMA as resource_schema
        from .action_proposals import SCHEMA_SQL as proposal_schema
        from .session_pins import SCHEMA as pin_schema
        from .debug_investigations import SCHEMA as investigation_schema
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('capstone-thread-schema/1'))")
            for statement in (_THREAD_SCHEMA + resource_schema + pin_schema + investigation_schema + proposal_schema).split(";\n"):
                if statement.strip():
                    connection.execute(statement)

    def create_thread(self, snapshot: ThreadSnapshot, *, workspace_name: str = DEFAULT_WORKSPACE) -> ThreadSnapshot:
        name = normalize_workspace_name(workspace_name)
        context = snapshot.active_model_context
        if context is None:
            with self._connect() as connection:
                connection.execute('''INSERT INTO capstone_threads
                    (thread_id, run_id, run_state, minimum_protocol_version, works, session_title, session_type, workspace_name, session_skills)
                    VALUES (%s, %s, %s, 2, %s, %s, %s, %s, %s)''',
                    (snapshot.thread_id, snapshot.run.run_id, snapshot.run.state, Jsonb(list(snapshot.works)),
                     None if snapshot.session_title is None else Jsonb(snapshot.session_title.to_document()), snapshot.session_type, name, Jsonb(dict(snapshot.session_skills or {}))))
            return snapshot
        started = time.perf_counter()
        initial_diagram = None
        diagram_provider = getattr(self._model_catalog, "diagram", None)
        if callable(diagram_provider):
            initial_diagram = normalize_network_diagram(diagram_provider(context.model_id, context.model_revision))
            if initial_diagram["model"]["id"] != context.model_id or initial_diagram["model"]["revision"] != context.model_revision:
                raise ThreadProtocolError("initial model diagram identity mismatch")
        record_thread_startup(snapshot.thread_id, 'base_diagram', started)
        started = time.perf_counter()
        with self._connect() as connection:
            record_thread_startup(snapshot.thread_id, 'database_connect', started)
            started = time.perf_counter()
            try:
                connection.execute(
                    """INSERT INTO capstone_threads
                    (thread_id, run_id, run_state, model_context_id, model_id, model_revision,
                     implementation_family, selection_revision, enabled_profiles,
                     active_grid_page_id, current_attempt, pending_selection,
                     pending_model_switch, result_projections, application_state,
                     base_event_seq, last_event_seq, runtime_mode, workspace_name)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (snapshot.thread_id, snapshot.run.run_id, snapshot.run.state,
                     context.id, context.model_id, context.model_revision,
                     context.implementation_family, context.selection_revision,
                     Jsonb(list({"profile_id": profile_id, "profile_version": profile_version}
                                for profile_id, profile_version in context.enabled_profiles)),
                     snapshot.active_grid_page_id,
                     None if snapshot.current_attempt is None else Jsonb(snapshot.current_attempt.to_document()),
                     None if snapshot.pending_selection is None else Jsonb(snapshot.pending_selection.to_document()),
                     None if snapshot.pending_model_switch is None else Jsonb(snapshot.pending_model_switch.to_document()),
                     Jsonb([item.to_document() for item in snapshot.result_projections]),
                     None if snapshot.application_state is None else Jsonb(dict(snapshot.application_state)),
                     snapshot.base_event_seq, snapshot.last_event_seq, snapshot.runtime_mode, name),
                )
            except psycopg.errors.UniqueViolation:
                raise ValueError("thread identity already exists") from None
            if snapshot.session_title is not None:
                connection.execute('UPDATE capstone_threads SET session_title=%s WHERE thread_id=%s',
                                   (Jsonb(snapshot.session_title.to_document()), snapshot.thread_id))
            if snapshot.session_type is not None:
                connection.execute('UPDATE capstone_threads SET session_type=%s WHERE thread_id=%s',
                                   (snapshot.session_type, snapshot.thread_id))
            if snapshot.session_skills:
                connection.execute('UPDATE capstone_threads SET session_skills=%s WHERE thread_id=%s',
                                   (Jsonb(dict(snapshot.session_skills)), snapshot.thread_id))
            if initial_diagram is not None:
                event = self._make_control_event({"thread_id": snapshot.thread_id, "run_id": snapshot.run.run_id}, context,
                    event_seq=snapshot.last_event_seq + 1, event_type="network_diagram", payload={"diagram": initial_diagram})
                self._insert_event(connection, event)
                snapshot = replace(snapshot, last_event_seq=event.event_seq)
                connection.execute("UPDATE capstone_threads SET last_event_seq = %s WHERE thread_id = %s", (event.event_seq, snapshot.thread_id))
        record_thread_startup(snapshot.thread_id, 'database_write', started)
        return snapshot

    def require_workspace(self, thread_id: str, workspace_name: str = DEFAULT_WORKSPACE) -> None:
        name = normalize_workspace_name(workspace_name)
        with self._connect() as connection:
            row = connection.execute(
                'SELECT 1 FROM capstone_threads WHERE thread_id = %s AND workspace_name = %s',
                (thread_id, name)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)

    def snapshot(self, thread_id: str) -> ThreadSnapshot:
        self._interrupt_expired_attempts(thread_id)
        from .session_title_backfill import ensure_session_title
        saved = ensure_session_title(self, thread_id)
        if saved is not None:
            return saved
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s", (thread_id,),
            ).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        return self._snapshot_from_row(row)

    def instruction_takeover(self, thread_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute("""
                SELECT source.thread_id, attempt.attempt_id, attempt.turn_id, attempt.phase,
                    attempt.task_context_snapshot->'binding'->>'work_id' AS work_id,
                    COALESCE(terminal.payload->'work'->>'revision', item.work->>'revision') AS work_revision,
                    left(terminal.payload->>'answer', 4096) AS answer,
                    length(terminal.payload->>'answer') > 4096 AS answer_truncated
                FROM capstone_threads destination
                JOIN LATERAL (
                    SELECT payload FROM capstone_thread_events
                    WHERE thread_id=destination.thread_id AND event_type='instruction_takeover_reserved'
                    ORDER BY event_seq DESC LIMIT 1
                ) reservation ON true
                JOIN capstone_thread_attempts attempt
                  ON attempt.attempt_id=reservation.payload->'source'->>'revision_ref'
                  AND attempt.takeover_target_thread_id=destination.thread_id
                JOIN capstone_threads source ON source.thread_id=attempt.thread_id
                  AND source.workspace_name=destination.workspace_name
                JOIN LATERAL jsonb_array_elements(source.works) AS item(work)
                  ON item.work->>'work_id'=attempt.task_context_snapshot->'binding'->>'work_id'
                LEFT JOIN LATERAL (
                    SELECT payload FROM capstone_thread_events
                    WHERE thread_id=source.thread_id AND attempt_id=attempt.attempt_id AND visibility='public'
                      AND event_type IN ('attempt_completed', 'attempt_failed', 'attempt_cancelled',
                                         'attempt_interrupted', 'attempt_delivery_recovered')
                    ORDER BY event_seq DESC LIMIT 1
                ) terminal ON true
                WHERE destination.thread_id=%s
            """, (thread_id,)).fetchone()
        if row is None:
            return None
        return {'source': {'thread_id': row['thread_id'], 'work_id': row['work_id'],
                           'work_revision': int(row['work_revision']), 'revision_ref': row['attempt_id']},
                'turn_id': row['turn_id'], 'phase': row['phase'],
                'answer': row['answer'], 'answer_truncated': bool(row['answer_truncated'])}

    def catalog(self, thread_id: str) -> dict[str, object]:
        self.snapshot(thread_id)
        return _thread_catalog_document(self._model_catalog, self._capability_catalog, _resolve_available_families(self._available_families))

    def read_models(self, thread_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM capstone_threads WHERE thread_id = %s", (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            if row["model_workspace_migrated"]:
                snapshot = self._snapshot_from_row(row)
                workspace = synchronize_workspace(row["model_workspace"], snapshot, self._model_catalog)
                if workspace == row["model_workspace"] and all(entry["work_context"] is not None for entry in workspace["models"]):
                    return workspace_projection(workspace, snapshot, _workspace_blocked_reason(snapshot, row["archived"]))
            # Migration and repair can write. Re-read under lock before either.
            row = connection.execute("SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE", (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            snapshot = self._snapshot_from_row(row)
            workspace = self._synchronize_model_workspace(connection, row, snapshot)
            return workspace_projection(workspace, snapshot, _workspace_blocked_reason(snapshot, row["archived"]))

    def _synchronize_model_workspace(self, connection: psycopg.Connection[dict[str, Any]],
                                     row: Mapping[str, Any], snapshot: ThreadSnapshot) -> dict[str, Any]:
        """Run under the Thread row lock, including before the first model command."""
        if row.get("model_workspace_migrated"):
            workspace = synchronize_workspace(row.get("model_workspace"), snapshot, self._model_catalog)
        else:
            # Read retained Context identities, independent of the compacted live cursor.
            # Stop legacy import at the first explicit membership event.
            contexts = connection.execute("""SELECT document, seq FROM (
                SELECT DISTINCT ON (document->>'implementation_family', document->>'model_id', document->>'model_revision')
                document, seq FROM capstone_thread_events e CROSS JOIN LATERAL
                (VALUES (e.payload->'previous_context', e.event_seq - 1),
                        (e.payload->'model_context', e.event_seq),
                        (e.payload->'restored_context', e.event_seq)) AS c(document, seq)
                WHERE e.thread_id = %s AND e.visibility = 'public'
                AND e.event_type IN ('model_context_activated', 'model_context_reopened', 'model_context_reverted')
                AND jsonb_typeof(document) = 'object'
                AND e.event_seq < COALESCE((SELECT MIN(event_seq) FROM capstone_thread_events
                    WHERE thread_id = %s AND event_type = 'model_workspace_changed'), 2147483647)
                ORDER BY document->>'implementation_family', document->>'model_id', document->>'model_revision', seq DESC
                ) AS identities ORDER BY seq DESC LIMIT %s""",
                (snapshot.thread_id, snapshot.thread_id, limits.open_models)).fetchall()
            # Older membership events recorded display names. Treat a recorded close
            # conservatively; entries already in the workspace are preserved.
            closed = connection.execute("""SELECT DISTINCT payload->>'closed_model_name' AS name
                FROM capstone_thread_events WHERE thread_id = %s AND event_type = 'model_workspace_changed'
                AND payload->>'kind' = 'close_model'""", (snapshot.thread_id,)).fetchall()
            workspace = migrate_workspace(row.get("model_workspace"), snapshot,
                [(item["seq"], item["document"]) for item in contexts], {item["name"] for item in closed}, self._model_catalog)
        missing = [entry for entry in workspace["models"] if entry["work_context"] is None]
        if missing:
            # Recover work positions for preceding-release members, including
            # Contexts created after the membership migration boundary.
            saved = connection.execute("""SELECT DISTINCT ON (document->>'implementation_family', document->>'model_id', document->>'model_revision')
                document, seq FROM capstone_thread_events e CROSS JOIN LATERAL
                (VALUES (e.payload->'previous_context', e.event_seq - 1),
                        (e.payload->'model_context', e.event_seq),
                        (e.payload->'restored_context', e.event_seq)) AS c(document, seq)
                CROSS JOIN jsonb_array_elements(%s) AS m(entry)
                WHERE e.thread_id = %s AND e.visibility = 'public'
                AND e.event_type IN ('model_context_activated', 'model_context_reopened', 'model_context_reverted')
                AND document->>'implementation_family' = entry->>'implementation_family'
                AND document->>'model_id' = entry->>'model_id'
                AND document->>'model_revision' = entry->>'model_revision'
                ORDER BY document->>'implementation_family', document->>'model_id', document->>'model_revision', seq DESC""",
                (Jsonb(missing), snapshot.thread_id)).fetchall()
            workspace = restore_work_contexts(workspace, [(item["seq"], item["document"]) for item in saved])
        if workspace != row.get("model_workspace") or not row.get("model_workspace_migrated"):
            connection.execute("UPDATE capstone_threads SET model_workspace = %s, model_workspace_migrated = true WHERE thread_id = %s",
                (Jsonb(workspace), snapshot.thread_id))
        return workspace

    def set_available_families(self, families: FamilyAvailability) -> None:
        if not callable(families):
            _resolve_available_families(families)
        self._available_families = families

    def is_family_available(self, family: str) -> bool:
        families = _resolve_available_families(self._available_families)
        return families is None or family in families

    def context_lock(self, thread_id: str) -> str | None:
        return _application_context_lock(self.snapshot(thread_id))

    def active_application_threads(self, limit: int = 32) -> tuple[str, ...]:
        if type(limit) is not int or not 1 <= limit <= limits.history_page_items:
            raise ValueError("active thread limit is invalid")
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT thread_id FROM capstone_threads
                   WHERE application_state->'case_execution'->>'status'
                         IN ('created', 'running', 'waiting_step', 'blocked')
                   ORDER BY thread_id LIMIT %s""",
                (limit,),
            ).fetchall()
        return tuple(row["thread_id"] for row in rows)

    def list_threads(self, *, before: str | None = None, limit: int = 20, archived: bool = False, workspace_name: str = DEFAULT_WORKSPACE) -> dict[str, Any]:
        validate_limit(limit, limits.history_page_items)
        name = normalize_workspace_name(workspace_name)
        with self._connect() as connection:
            cursor = None
            if before is not None:
                cursor = connection.execute(
                    "SELECT created_at, thread_id FROM capstone_threads WHERE thread_id = %s AND workspace_name = %s", (before, name),
                ).fetchone()
                if cursor is None:
                    raise ThreadNotFound(before)
            rows = connection.execute(
                """SELECT t.thread_id, model_id, implementation_family, created_at, archived, last_event_seq, minimum_protocol_version, session_title, session_type,
                   COALESCE(t.gateway_binding, (
                     SELECT jsonb_build_object(
                       'locked', true,
                       'connection_id', a.submission_snapshot #> '{_native_execution,capability,data_gateway,connection_id}',
                       'instance_id', a.submission_snapshot #> '{_native_execution,capability,data_gateway,identity,instance_id}',
                       'identity', a.submission_snapshot #> '{_native_execution,capability,data_gateway,identity}')
                     FROM capstone_thread_attempts a WHERE a.thread_id=t.thread_id
                       AND COALESCE((a.submission_snapshot #>> '{_native_execution,capability,data_gateway,session_bound}')::boolean, true) = true
                     ORDER BY a.created_at,a.attempt_id LIMIT 1
                   )) AS gateway_binding,
                   CASE WHEN last_event_seq = 0 THEN created_at ELSE e.occurred_at END AS updated_at,
                   (session_title->>'source' = 'user' OR
                    (e.event_type = 'session_title_changed' AND e.payload->>'naming_method' = 'completed_topic_source'
                     AND e.payload->'session_title' = session_title)) AS title_current
                   FROM capstone_threads t LEFT JOIN capstone_thread_events e
                     ON e.thread_id=t.thread_id AND e.event_seq=t.last_event_seq
                   WHERE archived = %s AND workspace_name = %s
                   AND (%s::timestamptz IS NULL OR (created_at, t.thread_id) < (%s, %s))
                   ORDER BY created_at DESC, t.thread_id DESC LIMIT %s""",
                (archived, name, None if cursor is None else cursor["created_at"],
                 None if cursor is None else cursor["created_at"],
                 None if cursor is None else cursor["thread_id"], limit + 1),
            ).fetchall()
        from .session_title_backfill import ensure_session_title
        from .thread_management import gateway_summary
        for row in rows[:limit]:
            if row["title_current"]:
                continue
            saved = ensure_session_title(self, row['thread_id'])
            if saved is not None:
                row['session_title'] = None if saved.session_title is None else saved.session_title.to_document()
                if row['last_event_seq'] != saved.last_event_seq:
                    page = self.read_events(row['thread_id'], saved.last_event_seq - 1)
                    event = next((event for event in page.events if event.event_seq == saved.last_event_seq), None)
                    row['updated_at'] = None if event is None else event.occurred_at
                row['last_event_seq'] = saved.last_event_seq
        descriptors = []
        for row in rows:
            gw = gateway_summary(row.get('gateway_binding'))
            desc = {
                **{key: value for key, value in row.items()
                   if key not in ('title_current', 'gateway_binding') and (key != 'minimum_protocol_version' or value == 2)},
                "created_at": row["created_at"].isoformat(),
                "updated_at": _timestamp(row['updated_at']) if row['updated_at'] is not None else None,
            }
            if gw is not None:
                desc["gateway_summary"] = gw
            descriptors.append(desc)
        return thread_list_page(descriptors, limit)

    def set_archived(self, thread_id: str, archived: bool) -> dict[str, Any]:
        if type(archived) is not bool:
            raise ThreadProtocolError("archived must be a boolean")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE", (thread_id,),
            ).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            snapshot = self._snapshot_from_row(row)
            if snapshot.current_attempt is not None or _application_case_active(snapshot):
                raise ThreadExecutionError("thread has active work")
            connection.execute("UPDATE capstone_threads SET archived = %s WHERE thread_id = %s", (archived, thread_id))
            binding = self._thread_gateway_row(connection, row)
            latest = connection.execute('SELECT occurred_at FROM capstone_thread_events WHERE thread_id = %s AND event_seq = %s',
                                        (thread_id, snapshot.last_event_seq)).fetchone()
        return thread_descriptor(snapshot, created_at=row["created_at"].isoformat(), archived=archived,
                                 gateway_binding=binding,
                                 updated_at=_timestamp(latest['occurred_at']) if latest else None)

    def delete_thread(self, thread_id: str) -> None:
        # Lock the same catalog row as command admission. Never cancel active work.
        # Thread-owned ledger rows cascade; external authorities and stored blobs
        # are not deleted by this catalog operation.
        with self._connect() as connection:
            row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE', (thread_id,)).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            snapshot = self._snapshot_from_row(row)
            if snapshot.current_attempt is not None or _application_case_active(snapshot):
                raise ThreadExecutionError('thread has active work')
            connection.execute('DELETE FROM capstone_threads WHERE thread_id = %s', (thread_id,))

    def is_archived(self, thread_id: str) -> bool:
        with self._connect() as connection:
            row = connection.execute("SELECT archived FROM capstone_threads WHERE thread_id = %s", (thread_id,)).fetchone()
        if row is None:
            raise ThreadNotFound(thread_id)
        return row["archived"]

    def read_history(self, thread_id: str, *, before: int | None = None, limit: int = 128,
                     conversation: bool = False) -> dict[str, Any]:
        validate_limit(limit, limits.history_page_items)
        if conversation:
            limit = min(limit, CONVERSATION_HISTORY_PAGE_ITEMS)
        types = list(CONVERSATION_HISTORY_TYPES) if conversation else None
        cursor = history_cursor(self.snapshot(thread_id), before)
        with self._connect() as connection:
            rows = connection.execute(
                f"""WITH candidates AS (
                     SELECT event_seq, octet_length(payload::text) + 1024 AS bytes
                     FROM capstone_thread_events
                     WHERE thread_id = %s AND event_seq < %s AND visibility = 'public'
                       AND {CONVERSATION_EVENT_SQL}
                     ORDER BY event_seq DESC LIMIT %s
                   ), budget AS (
                     SELECT event_seq, sum(bytes) OVER (ORDER BY event_seq DESC) AS total,
                            row_number() OVER (ORDER BY event_seq DESC) AS rank FROM candidates
                   )
                   SELECT event.* FROM capstone_thread_events event
                   JOIN budget ON budget.event_seq = event.event_seq
                   WHERE event.thread_id = %s AND (budget.total <= %s OR budget.rank = 1)
                   ORDER BY event.event_seq DESC""",
                (thread_id, cursor, types, limit + 1, thread_id, limits.event_page_bytes - 1024),
            ).fetchall()
            events = [self._event_from_row(row) for row in rows]
            page = history_page(thread_id, cursor, events, limit, conversation=conversation)
            if page["events"]:
                remaining = connection.execute(
                    "SELECT EXISTS(SELECT 1 FROM capstone_thread_events WHERE thread_id = %s AND event_seq < %s "
                    f"AND visibility = 'public' AND {CONVERSATION_EVENT_SQL}) AS more",
                    (thread_id, page["next_before_event_seq"], types),
                ).fetchone()
                assert remaining is not None
                page["has_more"] = remaining["more"]
        return page

    def read_attempt_records(self, thread_id: str, attempt_id: str, *, after: int = 0,
                             limit: int = 32, observations_only: bool = False,
                             workspace_name: str | None = None) -> dict[str, Any]:
        _validate_attempt_cursor(attempt_id, after, limit)
        if type(observations_only) is not bool:
            raise ThreadProtocolError("observation filter is invalid")
        if workspace_name is None:
            self.snapshot(thread_id)
        else:
            workspace_name = normalize_workspace_name(workspace_name)
        with self._connect() as connection:
            attempt = connection.execute(
                "SELECT a.instruction, a.model_context_snapshot FROM capstone_thread_attempts a "
                "JOIN capstone_threads t ON t.thread_id = a.thread_id "
                "WHERE a.thread_id = %s AND a.attempt_id = %s "
                "AND (%s::text IS NULL OR t.workspace_name = %s)",
                (thread_id, attempt_id, workspace_name, workspace_name),
            ).fetchone()
            if attempt is None:
                raise ThreadNotFound(attempt_id)
            rows = connection.execute(
                "SELECT * FROM capstone_thread_events WHERE thread_id = %s AND attempt_id = %s "
                "AND event_seq > %s AND (NOT %s OR (visibility = 'public' "
                "AND (event_type = ANY(%s) OR (event_type = 'runtime_event' "
                "AND payload->>'native_type' = ANY(%s))))) ORDER BY event_seq LIMIT %s",
                (thread_id, attempt_id, after, observations_only,
                 sorted(PUBLIC_TASK_OBSERVATION_TYPES), sorted(PUBLIC_NATIVE_OBSERVATION_TYPES), limit + 1),
            ).fetchall()
        events = tuple(self._event_from_row(row) for row in rows)
        context = attempt["model_context_snapshot"]
        return _attempt_records_page(thread_id, attempt_id, attempt["instruction"],
            context, events, after, limit)

    def read_events(self, thread_id: str, after_event_seq: int, *, protocol_version: int = 2) -> EventPage:
        if type(after_event_seq) is not int or after_event_seq < 0:
            raise ThreadProtocolError("event cursor is invalid")
        with self._connect() as connection:
            thread = connection.execute(
                'SELECT base_event_seq, last_event_seq, minimum_protocol_version '
                'FROM capstone_threads WHERE thread_id=%s FOR SHARE', (thread_id,),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(thread_id)
            if thread['minimum_protocol_version'] > protocol_version:
                raise ThreadProtocolUpgradeRequired()
            if after_event_seq < thread['base_event_seq']:
                row = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s',
                                         (thread_id,)).fetchone()
                if row is None:
                    raise ThreadNotFound(thread_id)
                raise ThreadResyncRequired(self._snapshot_from_row(row))
            if after_event_seq >= thread['last_event_seq']:
                return _bounded_event_page(thread_id, after_event_seq, thread['last_event_seq'], ())
            rows = connection.execute(
                """WITH sizes AS (
                     SELECT event_seq, octet_length(payload::text) + 1024 AS bytes
                     FROM capstone_thread_events WHERE thread_id = %s AND event_seq > %s
                     ORDER BY event_seq LIMIT %s
                   ), budget AS (
                     SELECT event_seq, sum(bytes) OVER (ORDER BY event_seq) AS total,
                            row_number() OVER (ORDER BY event_seq) AS rank FROM sizes
                   )
                   SELECT event.* FROM capstone_thread_events AS event
                   JOIN budget ON budget.event_seq = event.event_seq
                   WHERE event.thread_id = %s AND (budget.total <= %s OR budget.rank = 1)
                   ORDER BY event.event_seq""",
                (thread_id, after_event_seq, limits.history_page_items, thread_id, limits.event_page_bytes - 1024),
            ).fetchall()
        events = tuple(self._event_from_row(row) for row in rows)
        return _bounded_event_page(thread_id, after_event_seq, thread['last_event_seq'], events)

    def read_network_events(self, thread_id: str, *, context_id: str | None = None, attempt_id: str | None = None) -> dict[str, Any]:
        snapshot = self.snapshot(thread_id)
        with self._connect() as connection:
            if context_id is not None:
                _identifier(context_id, name="context_id")
                if attempt_id is not None:
                    _identifier(attempt_id, name="attempt_id")
                target_attempt = attempt_id
                if target_attempt is None:
                    latest_layer = connection.execute("""SELECT attempt_id FROM capstone_thread_events WHERE thread_id = %s
                        AND model_context_id = %s AND visibility = 'public'
                        AND event_type IN ('network_layer', 'network_layer_unavailable') ORDER BY event_seq DESC LIMIT 1""", (thread_id, context_id)).fetchone()
                    target_attempt = latest_layer["attempt_id"] if latest_layer is not None else None
                rows = connection.execute("""SELECT DISTINCT ON (event_type, attempt_id) * FROM capstone_thread_events WHERE thread_id = %s
                    AND model_context_id = %s AND visibility = 'public'
                    AND event_type IN ('model_context_activated', 'model_context_reopened', 'model_context_reverted', 'network_diagram', 'network_layer', 'network_layer_unavailable', 'attempt_completed')
                    AND (attempt_id IS NULL OR attempt_id = %s) ORDER BY event_type, attempt_id, event_seq DESC LIMIT %s""",
                    (thread_id, context_id, target_attempt, limits.ui_network_event_items)).fetchall()
                identity = connection.execute("""SELECT * FROM capstone_thread_events WHERE thread_id = %s
                    AND (payload->'model_context'->>'id' = %s OR payload->'previous_context'->>'id' = %s OR payload->'restored_context'->>'id' = %s)
                    AND event_type IN ('model_context_activated', 'model_context_reopened', 'model_context_reverted')
                    AND visibility = 'public' ORDER BY event_seq DESC LIMIT 1""", (thread_id, context_id, context_id, context_id)).fetchone()
                if identity is not None:
                    rows.append(identity)
                return _historical_network_page(snapshot, sorted([self._event_from_row(row) for row in rows], key=lambda event: event.event_seq), context_id, attempt_id)
            layer = connection.execute(
                """SELECT * FROM capstone_thread_events WHERE thread_id = %s
                   AND model_context_id = %s AND visibility = 'public'
                   AND event_type IN ('network_layer', 'network_layer_unavailable')
                   ORDER BY event_seq DESC LIMIT 1""",
                (thread_id, snapshot.professional_context.id),
            ).fetchone()
            rows = [] if layer is None else [layer]
            if layer is None:
                baseline = connection.execute("""SELECT * FROM capstone_thread_events WHERE thread_id = %s
                    AND model_context_id = %s AND event_type = 'network_diagram' AND attempt_id IS NULL
                    AND visibility = 'public' ORDER BY event_seq DESC LIMIT 1""", (thread_id, snapshot.professional_context.id)).fetchone()
                if baseline is not None:
                    rows.append(baseline)
            if layer is not None and layer["event_type"] == "network_layer":
                rows.extend(connection.execute(
                    """SELECT DISTINCT ON (event_type) * FROM capstone_thread_events
                       WHERE thread_id = %s AND attempt_id = %s AND model_context_id = %s
                       AND visibility = 'public' AND event_type IN ('network_diagram', 'attempt_completed')
                       ORDER BY event_type, event_seq DESC""",
                    (thread_id, layer["attempt_id"], snapshot.professional_context.id),
                ).fetchall())
        return network_context_page(snapshot, [self._event_from_row(row) for row in rows])

    def submit_command(self, command: Mapping[str, Any]) -> CommandReceipt:
        parsed = InMemoryThreadService._parse_command(command)
        request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (parsed["thread_id"],),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(parsed["thread_id"])
            snapshot = self._snapshot_from_row(thread)
            # Recheck after the Thread lock: a concurrent identical request may
            # have committed while this connection waited for the row.
            existing = connection.execute("SELECT request_hash, receipt FROM capstone_thread_commands WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"])).fetchone()
            if existing is not None:
                if existing["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(existing["receipt"])
            if command.get('schema') == 'capstone-command/2' and parsed['kind'] not in MODEL_COMMANDS:
                if parsed['kind'] == 'rename_session':
                    return self._submit_title(connection, thread, snapshot, parsed, request_hash)
                if parsed['kind'] == 'inspect_work':
                    return self._submit_progress(connection, thread, snapshot, parsed, request_hash)
                if parsed['kind'] == 'set_session_skills':
                    return self._submit_skill_preferences(connection, thread, snapshot, parsed, request_hash)
                return self._submit_work(connection, thread, snapshot, parsed, request_hash)
            if snapshot.minimum_protocol_version > 1 and command.get('schema') != 'capstone-command/2':
                return self._receipt(parsed, status='rejected', rejection='protocol_upgrade_required')
            message_selection, message_selection_rejection = _message_selection_for_command(snapshot, parsed, self._capability_catalog)
            submission, input_rejection = admission_submission(snapshot, parsed, self._input_catalog_provider)
            if input_rejection is None and parsed['kind'] in _MESSAGE_COMMAND_KINDS:
                from .thread_products import freeze_product_selection
                submission, input_rejection = freeze_product_selection(self, snapshot, parsed['payload'], submission, connection=connection)
            command_row = connection.execute(
                "SELECT 1 FROM capstone_thread_commands WHERE thread_id = %s AND command_id = %s",
                (parsed["thread_id"], parsed["command_id"]),
            ).fetchone()
            if command_row is not None:
                receipt = self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            elif thread["archived"]:
                receipt = self._receipt(parsed, status="rejected", rejection="thread_archived")
            elif parsed["run_id"] is not None and parsed["run_id"] != snapshot.run.run_id:
                receipt = self._receipt(parsed, status="rejected", rejection="run_mismatch")
            elif parsed["expected_event_seq"] != snapshot.last_event_seq:
                receipt = self._receipt(parsed, status="rejected", rejection="stale_event_seq")
            elif (semantic_rejection := _admission_rejection(parsed)) is not None:
                receipt = self._receipt(parsed, status="rejected", rejection=semantic_rejection)
            elif input_rejection is not None:
                receipt = self._receipt(parsed, status="rejected", rejection=input_rejection)
            elif (parsed["kind"] in _MESSAGE_COMMAND_KINDS and parsed["payload"].get("source_attempt_id") is not None
                  and _previous_instruction_from_postgres(connection, snapshot.thread_id, snapshot.professional_context,
                      parsed["payload"]["source_attempt_id"]) is None):
                receipt = self._receipt(parsed, status="rejected", rejection="source_attempt_unavailable")
            elif (
                (context_lock := _application_context_lock(snapshot)) is not None
                and parsed["kind"] in _CONTEXT_LOCK_COMMAND_KINDS
            ):
                receipt = self._receipt(parsed, status="rejected", rejection=context_lock)
            elif (
                _application_case_active(snapshot)
                and parsed["kind"] in _CASE_ACTIVE_BLOCKED_COMMAND_KINDS
                and not _is_case_step_command(snapshot, parsed)
                and not (
                    parsed["kind"] == "retry_new_attempt"
                    and isinstance(snapshot.application_state, Mapping)
                    and isinstance(snapshot.application_state.get("case_execution"), Mapping)
                    and snapshot.application_state["case_execution"].get("status") == "blocked"
                )
            ):
                receipt = self._receipt(
                    parsed, status="rejected", rejection="case_execution_active",
                )
            elif snapshot.run.state != "open":
                receipt = self._receipt(parsed, status="rejected", rejection="run_not_open")
            elif parsed["kind"] == "switch_runtime":
                if snapshot.current_attempt is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
                else:
                    mode = parsed["payload"]["runtime_mode"]
                    event = self._make_control_event(thread, snapshot.professional_context,
                        event_seq=snapshot.last_event_seq + 1, event_type="runtime_mode_changed",
                        payload={"command_id": parsed["command_id"], "runtime_mode": mode, "previous_runtime_mode": snapshot.runtime_mode})
                    self._insert_event(connection, event)
                    connection.execute("UPDATE capstone_threads SET runtime_mode = %s, last_event_seq = %s WHERE thread_id = %s", (mode, event.event_seq, snapshot.thread_id))
                    receipt = self._receipt(parsed, status="accepted", accepted_event_seq=event.event_seq, target={"runtime_mode": mode})
            elif parsed["kind"] in MODEL_COMMANDS:
                workspace = self._synchronize_model_workspace(connection, thread, snapshot)
                change, rejection = prepare_workspace_change(snapshot, workspace, parsed, self._model_catalog, self.is_family_available,
                    capability_catalog=self._capability_catalog)
                if _application_case_active(snapshot):
                    rejection = "case_execution_active"
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert change is not None
                    context = None if change.clear_context else change.context or snapshot.active_model_context
                    seq = snapshot.last_event_seq
                    if change.changed:
                        events = []
                        if change.context is not None:
                            events.append(("model_context_activated", _workspace_activation_payload(parsed, snapshot, change.context, resumed=change.resumed)))
                        if change.diagram is not None:
                            events.append(("network_diagram", {"diagram": change.diagram}))
                        events.append(("model_workspace_changed", workspace_outcome(parsed, workspace, change.workspace)))
                        for event_type, payload in events:
                            seq += 1
                            self._insert_event(connection, self._make_control_event(thread, context, event_seq=seq, event_type=event_type, payload=payload))
                        connection.execute("""UPDATE capstone_threads SET model_context_id = %s, model_id = %s,
                            model_revision = %s, implementation_family = %s, selection_revision = %s,
                            enabled_profiles = %s, active_grid_page_id = %s, model_workspace = %s, last_event_seq = %s
                            WHERE thread_id = %s""", (None if context is None else context.id,
                            None if context is None else context.model_id, None if context is None else context.model_revision,
                            None if context is None else context.implementation_family,
                            None if context is None else context.selection_revision,
                            Jsonb([] if context is None else [{"profile_id": pid, "profile_version": version} for pid, version in context.enabled_profiles]),
                            None if context is None else page_id_for_model(context.model_id), Jsonb(change.workspace), seq, snapshot.thread_id))
                    receipt = self._receipt(parsed, status="accepted", accepted_event_seq=seq,
                        target={"entry_id": change.workspace["current_entry_id"], "changed": change.changed})
            elif parsed["kind"] == "cancel_live_attempt":
                current = snapshot.current_attempt
                target = parsed["payload"]["attempt_id"]
                if current is None:
                    receipt = self._receipt(parsed, status="rejected", rejection="no_active_attempt")
                elif current.attempt_id != target:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_target_mismatch")
                else:
                    accepted = self._make_attempt_event(
                        thread, current, event_seq=snapshot.last_event_seq + 1,
                        event_type="command_accepted",
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._insert_event(connection, accepted)
                    requested = self._make_attempt_event(
                        thread, current, event_seq=accepted.event_seq + 1,
                        event_type="attempt_cancel_requested",
                        payload={"command_id": parsed["command_id"], "attempt_id": target},
                    )
                    self._insert_event(connection, requested)
                    connection.execute(
                        "UPDATE capstone_threads SET last_event_seq = %s WHERE thread_id = %s",
                        (requested.event_seq, snapshot.thread_id),
                    )
                    self._cancel_waiting_attempt(connection, snapshot.thread_id)
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={"turn_id": current.turn_id, "attempt_id": current.attempt_id},
                    )
            elif parsed["kind"] in {"switch_model", "reopen_model_context"}:
                pending, rejection = self._model_switch_for_command(snapshot, parsed, allow_same=parsed["kind"] == "reopen_model_context")
                if pending is not None and not workspace_has_capacity(self._synchronize_model_workspace(connection, thread, snapshot), pending):
                    rejection = "opened_model_limit"
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert pending is not None
                    accepted = self._make_control_event(
                        thread, snapshot.professional_context,
                        event_seq=snapshot.last_event_seq + 1,
                        event_type="command_accepted",
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._insert_event(connection, accepted)
                    requested = self._make_control_event(
                        thread, snapshot.professional_context,
                        event_seq=accepted.event_seq + 1,
                        event_type="model_context_change_pending",
                        payload={
                            "command_id": parsed["command_id"],
                            "model_id": pending.model_id,
                            "model_revision": pending.model_revision,
                            "implementation_family": pending.implementation_family,
                            "reason": pending.reason,
                            **({"fresh_context_reason": pending.fresh_context_reason}
                               if pending.fresh_context_reason is not None else {}),
                            "selection": ModelCapabilitySelection(
                                pending.enabled_profiles,
                            ).to_document(),
                        },
                    )
                    self._insert_event(connection, requested)
                    connection.execute(
                        """UPDATE capstone_threads
                           SET pending_model_switch = %s, pending_selection = NULL,
                               last_event_seq = %s
                           WHERE thread_id = %s""",
                        (Jsonb(pending.to_document()), requested.event_seq, snapshot.thread_id),
                    )
                    if pending.fresh_context_reason == "user_requested_work_reset":
                        self._activate_pending_model_switch(connection, thread,
                            replace(snapshot, pending_model_switch=pending, pending_selection=None,
                                    last_event_seq=requested.event_seq), None)
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={
                            "model_id": pending.model_id,
                            "model_revision": pending.model_revision,
                        },
                    )
            elif parsed["kind"] in _SELECTION_COMMAND_KINDS:
                selection, rejection = self._selection_for_command(snapshot, parsed)
                if rejection is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection=rejection)
                else:
                    assert selection is not None
                    pending = PendingSelectionSnapshot(
                        command_id=parsed["command_id"],
                        enabled_profiles=selection.enabled_profiles,
                    )
                    accepted = self._make_control_event(
                        thread, snapshot.professional_context,
                        event_seq=snapshot.last_event_seq + 1,
                        event_type="command_accepted",
                        payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                 "payload": parsed["payload"]},
                    )
                    self._insert_event(connection, accepted)
                    requested = self._make_control_event(
                        thread, snapshot.professional_context,
                        event_seq=accepted.event_seq + 1,
                        event_type="selection_change_pending",
                        payload={"command_id": parsed["command_id"],
                                 "selection": selection.to_document()},
                    )
                    self._insert_event(connection, requested)
                    connection.execute(
                        """UPDATE capstone_threads
                           SET pending_selection = %s, last_event_seq = %s
                           WHERE thread_id = %s""",
                        (Jsonb(pending.to_document()), requested.event_seq, snapshot.thread_id),
                    )
                    receipt = self._receipt(
                        parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                        target={
                            "model_context_id": snapshot.professional_context.id,
                            "selection_revision": snapshot.professional_context.selection_revision,
                        },
                    )
            elif parsed["kind"] == "retry_new_attempt":
                if snapshot.current_attempt is not None:
                    receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
                else:
                    target_key = next(iter(parsed["payload"]))
                    target_value = parsed["payload"][target_key]
                    if target_key == "turn_id":
                        prior = connection.execute(
                               """SELECT * FROM capstone_thread_attempts
                               WHERE thread_id = %s AND turn_id = %s
                               ORDER BY created_at DESC, attempt_id DESC
                               LIMIT 1
                               FOR UPDATE""",
                            (snapshot.thread_id, target_value),
                        ).fetchone()
                    else:
                        prior = connection.execute(
                            """SELECT * FROM capstone_thread_attempts
                               WHERE thread_id = %s AND attempt_id = %s
                               FOR UPDATE""",
                            (snapshot.thread_id, target_value),
                        ).fetchone()
                    if prior is None:
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_target_not_found")
                    elif connection.execute(
                        """SELECT 1 FROM capstone_thread_attempts
                           WHERE thread_id = %s AND turn_id = %s AND phase = 'completed'
                           LIMIT 1""",
                        (snapshot.thread_id, prior["turn_id"]),
                    ).fetchone() is not None:
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_turn_committed")
                    elif prior["phase"] not in {"interrupted", "failed", "cancelled"}:
                        receipt = self._receipt(parsed, status="rejected", rejection="retry_target_not_retryable")
                    else:
                        prior_context = None
                        try:
                            if prior["model_context_snapshot"] is not None:
                                prior_context = ModelContextSnapshot.from_document(
                                    prior["model_context_snapshot"]
                                )
                        except ThreadProtocolError:
                            prior_context = None
                        if (
                            prior_context is None
                            or prior_context != snapshot.professional_context
                            or prior["model_context_id"] != snapshot.professional_context.id
                            or prior["selection_revision"] != snapshot.professional_context.selection_revision
                        ):
                            receipt = self._receipt(parsed, status="rejected", rejection="model_context_mismatch")
                        else:
                            token = secrets.token_hex(8)
                            turn_id = prior["turn_id"]
                            attempt_id = "attempt_" + token
                            attempt = AttemptSnapshot(
                                turn_id=turn_id, attempt_id=attempt_id, phase="accepted",
                                target_model_context_id=snapshot.professional_context.id,
                                runtime_mode=prior["runtime_mode"],
                            )
                            retry_payload = {
                                "turn_id": prior["turn_id"],
                                "retry_of": prior["attempt_id"],
                            }
                            source = _selected_task_from_postgres(connection, snapshot.thread_id, prior["attempt_id"])
                            if source is not None:
                                retry_payload["source_attempt_id"] = source
                            accepted = self._make_attempt_event(
                                thread, attempt, event_seq=snapshot.last_event_seq + 1,
                                event_type="command_accepted",
                                payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                                         "payload": retry_payload},
                            )
                            self._insert_event(connection, accepted)
                            connection.execute(
                                """INSERT INTO capstone_thread_attempts
                                   (attempt_id, thread_id, run_id, turn_id, command_id, kind,
                                    instruction, model_context_id, selection_revision,
                                    model_context_snapshot, conversation_context_snapshot, intent_input_snapshot,
                                    intent_decision_snapshot, runtime_mode, submission_snapshot, execution_lane, phase)
                                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'accepted')""",
                                (attempt_id, snapshot.thread_id, snapshot.run.run_id, turn_id,
                                 parsed["command_id"], prior["kind"], prior["instruction"],
                                 snapshot.professional_context.id,
                                 snapshot.professional_context.selection_revision,
                                 Jsonb(snapshot.professional_context.to_document()),
                                 Jsonb(_attempt_conversation_document(connection, prior)),
                                 None if prior["intent_input_snapshot"] is None else Jsonb(prior["intent_input_snapshot"]),
                                 None if prior['intent_decision_snapshot'] is None else Jsonb(prior['intent_decision_snapshot']),
                                 attempt.runtime_mode, None if prior['submission_snapshot'] is None else Jsonb(prior['submission_snapshot']),
                                 self.execution_lane),
                            )
                            connection.execute(
                                """UPDATE capstone_threads
                                   SET current_attempt = %s, last_event_seq = %s
                                   WHERE thread_id = %s""",
                                (Jsonb(attempt.to_document()), accepted.event_seq, snapshot.thread_id),
                            )
                            receipt = self._receipt(
                                parsed, status="accepted", accepted_event_seq=accepted.event_seq,
                                target={"turn_id": turn_id, "attempt_id": attempt_id},
                            )
            elif snapshot.current_attempt is not None:
                receipt = self._receipt(parsed, status="rejected", rejection="attempt_in_progress")
            elif message_selection_rejection is not None:
                receipt = self._receipt(parsed, status="rejected", rejection=message_selection_rejection)
            else:
                snapshot = _with_message_selection(snapshot, parsed, message_selection)
                token = secrets.token_hex(8)
                turn_id = "turn_" + token
                if snapshot.pending_model_switch is not None:
                    snapshot = self._activate_pending_model_switch(connection, thread, snapshot, turn_id)
                    thread = {
                        **thread,
                        "model_context_id": snapshot.professional_context.id,
                        "model_id": snapshot.professional_context.model_id,
                        "model_revision": snapshot.professional_context.model_revision,
                        "implementation_family": snapshot.professional_context.implementation_family,
                        "selection_revision": snapshot.professional_context.selection_revision,
                        "enabled_profiles": [
                            {"profile_id": profile_id, "profile_version": profile_version}
                            for profile_id, profile_version in snapshot.professional_context.enabled_profiles
                        ],
                        "active_grid_page_id": snapshot.active_grid_page_id,
                        "pending_model_switch": None,
                        "pending_selection": None,
                        "last_event_seq": snapshot.last_event_seq,
                    }
                if snapshot.pending_selection is not None:
                    snapshot = self._activate_pending_selection(connection, thread, snapshot, turn_id)
                    thread = {
                        **thread,
                        "model_context_id": snapshot.professional_context.id,
                        "model_id": snapshot.professional_context.model_id,
                        "model_revision": snapshot.professional_context.model_revision,
                        "implementation_family": snapshot.professional_context.implementation_family,
                        "selection_revision": snapshot.professional_context.selection_revision,
                        "enabled_profiles": [
                            {"profile_id": profile_id, "profile_version": profile_version}
                            for profile_id, profile_version in snapshot.professional_context.enabled_profiles
                        ],
                        "pending_selection": None,
                        "last_event_seq": snapshot.last_event_seq,
                    }
                submission = freeze_activated_submission(submission, snapshot.professional_context)
                event_seq = snapshot.last_event_seq + 1
                attempt_id = "attempt_" + token
                attempt = AttemptSnapshot(
                    turn_id=turn_id, attempt_id=attempt_id, phase="accepted",
                    target_model_context_id=snapshot.professional_context.id,
                    runtime_mode=snapshot.runtime_mode,
                )
                event = EventEnvelope(
                    event_id="evt_" + secrets.token_hex(8), event_seq=event_seq,
                    event_type="command_accepted", event_version=1,
                    thread_id=snapshot.thread_id, run_id=snapshot.run.run_id,
                    turn_id=turn_id, attempt_id=attempt_id,
                    model_context_id=snapshot.professional_context.id,
                    selection_revision=snapshot.professional_context.selection_revision,
                    occurred_at=_now(), visibility="public",
                    payload={"command_id": parsed["command_id"], "kind": parsed["kind"],
                             "payload": parsed["payload"], "runtime_mode": attempt.runtime_mode},
                )
                connection.execute(
                    """INSERT INTO capstone_thread_events
                       (thread_id, event_seq, event_id, event_type, event_version, run_id,
                        turn_id, attempt_id, model_context_id, selection_revision,
                        occurred_at, visibility, payload)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (event.thread_id, event.event_seq, event.event_id, event.event_type,
                     event.event_version, event.run_id, event.turn_id, event.attempt_id,
                     event.model_context_id, event.selection_revision, event.occurred_at,
                     event.visibility, Jsonb(event.payload)),
                )
                connection.execute(
                    """INSERT INTO capstone_thread_attempts
                       (attempt_id, thread_id, run_id, turn_id, command_id, kind,
                        instruction, model_context_id, selection_revision, model_context_snapshot, conversation_context_snapshot, runtime_mode, submission_snapshot, execution_lane, phase)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'accepted')""",
                    (attempt_id, snapshot.thread_id, snapshot.run.run_id, turn_id,
                     parsed["command_id"], parsed["kind"], parsed["payload"]["text"],
                     snapshot.professional_context.id,
                     snapshot.professional_context.selection_revision,
                     Jsonb(snapshot.professional_context.to_document()),
                     Jsonb(_conversation_from_postgres(connection, snapshot.thread_id, event_seq - 1).to_document()), attempt.runtime_mode,
                     None if submission is None else Jsonb(submission), self.execution_lane),
                )
                connection.execute(
                    "UPDATE capstone_threads SET current_attempt = %s, last_event_seq = %s WHERE thread_id = %s",
                    (Jsonb(attempt.to_document()), event_seq, snapshot.thread_id),
                )
                receipt = self._receipt(
                    parsed, status="accepted", accepted_event_seq=event_seq,
                    target={"turn_id": turn_id, "attempt_id": attempt_id},
                )
            connection.execute(
                """INSERT INTO capstone_thread_commands
                   (thread_id, idempotency_key, request_hash, command_id, receipt)
                   VALUES (%s, %s, %s, %s, %s)""",
                (parsed["thread_id"], parsed["idempotency_key"], request_hash,
                 parsed["command_id"], Jsonb(receipt.to_document())),
            )
            return receipt

    def record_rejected_command(
        self, command: Mapping[str, Any], *, rejection: str,
    ) -> CommandReceipt:
        """Persist a rejected command receipt without emitting a Thread event."""
        parsed = InMemoryThreadService._parse_command(command)
        _identifier(rejection, name="rejection")
        request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (parsed["thread_id"],),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(parsed["thread_id"])
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            command_row = connection.execute(
                "SELECT 1 FROM capstone_thread_commands "
                "WHERE thread_id = %s AND command_id = %s",
                (parsed["thread_id"], parsed["command_id"]),
            ).fetchone()
            if command_row is not None:
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            receipt = self._receipt(parsed, status="rejected", rejection=rejection)
            connection.execute(
                """INSERT INTO capstone_thread_commands
                   (thread_id, idempotency_key, request_hash, command_id, receipt)
                   VALUES (%s, %s, %s, %s, %s)""",
                (parsed["thread_id"], parsed["idempotency_key"], request_hash,
                 parsed["command_id"], Jsonb(receipt.to_document())),
            )
            return receipt

    def record_command_receipt(
        self, command: Mapping[str, Any], receipt: CommandReceipt,
    ) -> CommandReceipt:
        parsed = InMemoryThreadService._parse_command(command)
        if receipt.command_id != parsed["command_id"] or receipt.idempotency_key != parsed["idempotency_key"]:
            raise ThreadProtocolError("command receipt identity does not match command")
        request_hash = hashlib.sha256(_canonical(command).encode()).hexdigest()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            thread = connection.execute(
                "SELECT 1 FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (parsed["thread_id"],),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(parsed["thread_id"])
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            command_row = connection.execute(
                "SELECT 1 FROM capstone_thread_commands "
                "WHERE thread_id = %s AND command_id = %s",
                (parsed["thread_id"], parsed["command_id"]),
            ).fetchone()
            if command_row is not None:
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            connection.execute(
                """INSERT INTO capstone_thread_commands
                   (thread_id, idempotency_key, request_hash, command_id, receipt)
                   VALUES (%s, %s, %s, %s, %s)""",
                (parsed["thread_id"], parsed["idempotency_key"], request_hash,
                 parsed["command_id"], Jsonb(receipt.to_document())),
            )
            return receipt

    def apply_application_transition(
        self, transition: ThreadApplicationTransition,
    ) -> CommandReceipt:
        """Persist one opaque application transition in one transaction."""
        if not isinstance(transition, ThreadApplicationTransition):
            raise ThreadProtocolError("application transition is invalid")
        parsed = InMemoryThreadService._parse_command(transition.command)
        request_hash = application_transition_hash(transition)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (parsed["thread_id"],),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(parsed["thread_id"])
            # The first lookup is a fast path only. A concurrent transition can
            # insert the command while this request waits for the thread lock,
            # so recheck under that lock before admitting or inserting anything.
            row = connection.execute(
                "SELECT request_hash, receipt FROM capstone_thread_commands "
                "WHERE thread_id = %s AND idempotency_key = %s",
                (parsed["thread_id"], parsed["idempotency_key"]),
            ).fetchone()
            if row is not None:
                if row["request_hash"] != request_hash:
                    return self._receipt(parsed, status="rejected", rejection="idempotency_conflict")
                return CommandReceipt.from_document(row["receipt"])
            snapshot = self._snapshot_from_row(thread)
            command_row = connection.execute(
                "SELECT 1 FROM capstone_thread_commands WHERE thread_id = %s AND command_id = %s",
                (parsed["thread_id"], parsed["command_id"]),
            ).fetchone()
            if command_row is not None:
                # The command identity is protected by a durable unique key.
                # Do not insert a second receipt with the same command_id; the
                # rejection is deterministic and can be recomputed on retry.
                return self._receipt(parsed, status="rejected", rejection="command_id_conflict")
            elif snapshot.minimum_protocol_version > 1:
                receipt = self._receipt(parsed, status='rejected', rejection='protocol_upgrade_required')
            elif thread["archived"]:
                receipt = self._receipt(parsed, status="rejected", rejection="thread_archived")
            elif parsed["run_id"] is not None and parsed["run_id"] != snapshot.run.run_id:
                receipt = self._receipt(parsed, status="rejected", rejection="run_mismatch")
            elif parsed["expected_event_seq"] != snapshot.last_event_seq:
                receipt = self._receipt(parsed, status="rejected", rejection="stale_event_seq")
            elif snapshot.run.state != "open":
                receipt = self._receipt(parsed, status="rejected", rejection="run_not_open")
            else:
                events: list[EventEnvelope] = []
                for offset, application_event in enumerate(transition.events, start=1):
                    event = EventEnvelope(
                        event_id="evt_" + secrets.token_hex(8),
                        event_seq=snapshot.last_event_seq + offset,
                        event_type=application_event.event_type, event_version=1,
                        thread_id=snapshot.thread_id, run_id=snapshot.run.run_id,
                        turn_id=None, attempt_id=None,
                        model_context_id=snapshot.professional_context.id,
                        selection_revision=snapshot.professional_context.selection_revision,
                        occurred_at=_now(), visibility=application_event.visibility,
                        payload=dict(application_event.payload),
                    )
                    events.append(event)
                    self._insert_event(connection, event)
                connection.execute(
                    "UPDATE capstone_threads SET application_state = %s, last_event_seq = %s WHERE thread_id = %s",
                    (None if transition.state is None else Jsonb(dict(transition.state)),
                     snapshot.last_event_seq + len(events), snapshot.thread_id),
                )
                receipt = self._receipt(
                    parsed, status="accepted",
                    accepted_event_seq=events[0].event_seq if events else None,
                )
            connection.execute(
                """INSERT INTO capstone_thread_commands
                   (thread_id, idempotency_key, request_hash, command_id, receipt)
                   VALUES (%s, %s, %s, %s, %s)""",
                (parsed["thread_id"], parsed["idempotency_key"], request_hash,
                 parsed["command_id"], Jsonb(receipt.to_document())),
            )
            return receipt

    def has_pending_attempts(self, implementation_family: str | None = None, *, execution_lane: str | None = None) -> bool:
        """A skipped busy thread is still pending; an empty queue stays idle."""
        if implementation_family is not None and not _IDENTIFIER.fullmatch(implementation_family):
            raise ValueError('implementation family is invalid')
        lane = self.execution_lane if execution_lane is None else _checked_execution_lane(execution_lane)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT EXISTS(SELECT 1 FROM capstone_thread_attempts "
                "WHERE execution_lane = %s AND phase = 'accepted' AND lease_token IS NULL AND "
                + _attempt_family_predicate() + ") AS pending",
                (lane, *((implementation_family,) * 5)),
            ).fetchone()
        assert row is not None
        return bool(row['pending'])

    def _cancel_waiting_attempt(self, connection, thread_id: str) -> None:
        # Caller owns the thread row. Claims acquire that row first as well.
        thread = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s',
                                    (thread_id,)).fetchone()
        snapshot = self._snapshot_from_row(thread)
        current = snapshot.current_attempt
        if current is None or current.phase != 'accepted':
            return
        attempt = connection.execute(
            "UPDATE capstone_thread_attempts SET phase='cancelled' WHERE attempt_id=%s "
            "AND phase='accepted' AND lease_token IS NULL RETURNING *",
            (current.attempt_id,)).fetchone()
        if attempt is None:
            return
        from .enterprise_context import TaskContext
        from .thread_work import settle_early_task_state
        task_context = (TaskContext.from_document(attempt['task_context_snapshot'])
                        if attempt.get('task_context_snapshot') is not None else None)
        terminal = replace(current, phase='cancelled')
        updated, payload = settle_early_task_state(replace(snapshot, current_attempt=None),
            task_context, terminal, attempt['submission_snapshot'])
        event = self._make_attempt_event(thread, terminal,
            event_seq=thread['last_event_seq'] + 1, event_type='attempt_cancelled', payload=payload)
        self._insert_event(connection, event)
        connection.execute('UPDATE capstone_threads SET current_attempt=NULL, works=%s, last_event_seq=%s WHERE thread_id=%s',
            (Jsonb(list(updated.works)), event.event_seq, thread_id))

    def claim_attempt(
        self,
        worker_id: str,
        lease_seconds: int,
        implementation_family: str | None = None,
        *,
        execution_lane: str | None = None,
        owner_node_id: str | None = None,
    ) -> AttemptClaim | None:
        if not worker_id or lease_seconds < 1:
            raise ValueError("attempt worker lease is invalid")
        if implementation_family is not None and not _IDENTIFIER.fullmatch(implementation_family):
            raise ValueError("implementation family is invalid")
        lane = self.execution_lane if execution_lane is None else _checked_execution_lane(execution_lane)
        node = self.executor_node_id if owner_node_id is None else _checked_executor_node(owner_node_id)
        token = secrets.token_hex(16)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT a.attempt_id FROM capstone_thread_attempts a "
                "JOIN capstone_threads t ON t.thread_id = a.thread_id "
                "WHERE a.execution_lane = %s AND a.phase = 'accepted' AND a.lease_token IS NULL AND "
                + _attempt_family_predicate('a.')
                + " ORDER BY a.created_at, a.attempt_id LIMIT 1 FOR UPDATE OF t SKIP LOCKED",
                (lane, *((implementation_family,) * 5)),
            ).fetchone()
            if row is None:
                return None
            attempt_row = connection.execute(
                "SELECT *, model_context_snapshot IS NULL AS model_absent "
                "FROM capstone_thread_attempts WHERE attempt_id = %s FOR UPDATE",
                (row["attempt_id"],),
            ).fetchone()
            assert attempt_row is not None
            if attempt_row['phase'] != 'accepted' or attempt_row['lease_token'] is not None:
                return None
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (attempt_row["thread_id"],),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(attempt_row["thread_id"])
            current = thread["current_attempt"]
            if not isinstance(current, dict) or current.get("attempt_id") != attempt_row["attempt_id"]:
                raise ThreadExecutionError("attempt snapshot is inconsistent")
            # psycopg decodes SQL NULL and JSON null to the same Python value.
            # Only the former represents an intentionally absent model.
            context = None
            if not attempt_row["model_absent"]:
                try:
                    context = ModelContextSnapshot.from_document(attempt_row["model_context_snapshot"])
                except ThreadProtocolError:
                    pass
            snapshot = self._snapshot_from_row(thread)
            if not _claim_context_matches(
                context, snapshot.active_model_context, absent=attempt_row["model_absent"],
                context_id=attempt_row["model_context_id"], selection=attempt_row["selection_revision"],
                target=current.get("target_model_context_id"), submission=attempt_row.get("submission_snapshot"),
            ):
                terminal = AttemptSnapshot.from_document({**current, "phase": "interrupted"})
                from .enterprise_context import TaskContext
                from .thread_work import settle_early_task_state
                saved_task = (None if attempt_row.get('task_context_snapshot') is None
                              else TaskContext.from_document(attempt_row['task_context_snapshot']))
                work_snapshot, work_payload = settle_early_task_state(
                    replace(snapshot, current_attempt=None),
                    saved_task, terminal, attempt_row.get('submission_snapshot'))
                event = self._make_attempt_event(
                    thread, terminal, event_seq=thread["last_event_seq"] + 1,
                    event_type="attempt_interrupted",
                    payload={"reason": "model_context_snapshot_unavailable", **work_payload},
                )
                self._insert_event(connection, event)
                connection.execute(
                    "UPDATE capstone_thread_attempts SET phase = 'interrupted' WHERE attempt_id = %s",
                    (attempt_row["attempt_id"],),
                )
                connection.execute(
                    "UPDATE capstone_threads SET current_attempt = NULL, last_event_seq = %s, works = %s WHERE thread_id = %s",
                    (event.event_seq, Jsonb(list(work_snapshot.works)), thread["thread_id"]),
                )
                return None
            application_catalog = _claim_application_catalog(self, context, attempt_row.get('submission_snapshot'))
            running = AttemptSnapshot.from_document({**current, "phase": "running"})
            from .enterprise_context import TaskContext
            from .thread_work import work_event_payload
            task_context = (None if attempt_row.get('task_context_snapshot') is None
                            else TaskContext.from_document(attempt_row['task_context_snapshot']))
            if task_context is not None and task_context.model_contexts != (() if context is None else (context,)):
                raise ThreadExecutionError('attempt Work model snapshot is inconsistent')
            work_snapshot, work_payload = work_event_payload(
                replace(snapshot, current_attempt=running),
                task_context, running.attempt_id, 'running')
            conversation = _attempt_conversation_document(connection, attempt_row)
            if attempt_row["conversation_context_snapshot"] is None:
                connection.execute("UPDATE capstone_thread_attempts SET conversation_context_snapshot = %s WHERE attempt_id = %s", (Jsonb(conversation), attempt_row["attempt_id"]))
            research_reset = connection.execute(
                """SELECT event_id FROM capstone_thread_events
                   WHERE thread_id = %s AND event_type = 'model_context_reopened'
                   AND payload->'model_context'->>'model_id' = %s
                   ORDER BY event_seq DESC LIMIT 1""", (thread["thread_id"], None if context is None else context.model_id)).fetchone()
            source = _selected_task_from_postgres(connection, thread["thread_id"], running.attempt_id)
            allowed_attempt_ids = None
            if task_context is not None:
                same_work = connection.execute('''SELECT attempt_id FROM capstone_thread_attempts
                    WHERE thread_id=%s AND task_context_snapshot->'binding'->>'work_id'=%s''',
                    (thread['thread_id'], task_context.binding.work_id)).fetchall()
                allowed_attempt_ids = {item['attempt_id'] for item in same_work}
            previous = (None if task_context is not None and source is None
                        else _previous_instruction_from_postgres(connection, thread['thread_id'], context, source))
            prior = _prior_results_for_context(self._snapshot_from_row(thread), allowed_attempt_ids=allowed_attempt_ids)
            prior_evidence = ()
            legacy = ()
            gateway_operations = ()
            prior_contexts = ()
            from .structural_context import main_chain_native_binding
            frozen_conversation = ConversationContext.from_document(conversation)
            if main_chain_native_binding(attempt_row.get('submission_snapshot')) and (context is not None or allowed_attempt_ids is not None):
                visible = _visible_completed_attempts(frozen_conversation, allowed_attempt_ids)
                if visible:
                    records = connection.execute("""SELECT e.attempt_id, e.payload
                        FROM capstone_thread_events e
                        JOIN capstone_thread_attempts a ON a.attempt_id = e.attempt_id
                        WHERE e.thread_id = %s AND e.run_id = %s AND e.attempt_id = ANY(%s)
                        AND e.event_seq <= %s AND e.event_type = 'attempt_completed'
                        AND e.payload ? 'authority_references'
                        AND a.model_context_snapshot IS NOT DISTINCT FROM %s::jsonb
                        ORDER BY e.event_seq DESC""",
                        (thread['thread_id'], thread['run_id'], visible, frozen_conversation.history_cutoff,
                         None if context is None else Jsonb(context.to_document()))).fetchall()
                    prior, prior_evidence, prior_contexts = _native_prior_context(
                        prior, ((item['attempt_id'], item['payload']) for item in records))
                    if allowed_attempt_ids is not None:
                        operations = connection.execute("""SELECT payload->'gateway_operations' AS receipt
                            FROM capstone_thread_events
                            WHERE thread_id=%s AND run_id=%s AND attempt_id=ANY(%s) AND event_seq<=%s
                            AND event_type='runtime_event' AND payload ? 'gateway_operations'
                            ORDER BY event_seq DESC LIMIT 64""",
                            (thread['thread_id'], thread['run_id'], visible, frozen_conversation.history_cutoff)).fetchall()
                        gateway_operations = tuple(item['receipt'] for item in operations)
                    if context is None and allowed_attempt_ids is not None:
                        rows = connection.execute("""SELECT e.payload
                            FROM capstone_thread_events e
                            JOIN capstone_thread_attempts a ON a.attempt_id=e.attempt_id AND a.thread_id=e.thread_id
                            JOIN capstone_thread_events c ON c.attempt_id=e.attempt_id AND c.thread_id=e.thread_id
                            WHERE e.thread_id=%s AND e.run_id=%s AND e.attempt_id=ANY(%s)
                            AND e.event_seq<c.event_seq AND c.event_seq<=%s
                            AND c.event_type='attempt_completed' AND NOT c.payload ? 'authority_references'
                            AND e.event_type='runtime_event' AND e.payload->>'native_type'='tool_execution_end'
                            AND e.payload->'activity' ? 'execution_receipt'
                            AND a.model_context_snapshot IS NULL
                            AND a.intent_input_snapshot#>'{resources,structural_context,model}'='null'::jsonb
                            AND NOT (a.intent_input_snapshot#>'{resources,structural_context}') ? 'work_scope'
                            ORDER BY e.event_seq DESC LIMIT 128""",
                            (thread['thread_id'], thread['run_id'], visible, frozen_conversation.history_cutoff)).fetchall()
                        legacy = _legacy_authority_receipts(item['payload'] for item in rows)
            event = self._make_attempt_event(
                thread, running, event_seq=thread["last_event_seq"] + 1,
                event_type="attempt_started", payload={"attempt_id": running.attempt_id, "task_step": preparation_step(), **work_payload},
            )
            claim = AttemptClaim(
                thread_id=thread["thread_id"], run_id=thread["run_id"], attempt=running, workspace_name=thread["workspace_name"],
                kind=attempt_row["kind"], instruction=attempt_row["instruction"],
                model_context_id=thread["model_context_id"],
                selection_revision=thread["selection_revision"], lease_token=token,
                model_context=context,
                task_context=task_context,
                started_at=event.occurred_at,
                prior_results=prior,
                prior_evidence_refs=prior_evidence,
                legacy_authority_receipts=legacy,
                prior_context_refs=prior_contexts,
                prior_gateway_operations=gateway_operations,
                previous_instruction=previous,
                conversation_context=frozen_conversation,
                submission=attempt_row.get("submission_snapshot"),
                application_catalog=application_catalog,
                research_generation=research_reset["event_id"] if research_reset else None,
            )
            self._insert_event(connection, event)
            connection.execute(
                "UPDATE capstone_threads SET current_attempt = %s, last_event_seq = %s, works = %s WHERE thread_id = %s",
                (Jsonb(running.to_document()), event.event_seq, Jsonb(list(work_snapshot.works)), thread["thread_id"]),
            )
            # Start the lease only after all Claim preparation and ledger writes.
            # The row locks keep acceptance, Work state, and this lease atomic.
            updated = connection.execute(
                """UPDATE capstone_thread_attempts
                   SET phase = 'running', lease_token = %s,
                       lease_deadline = clock_timestamp() + (%s * interval '1 second'),
                       owner_node_id = %s
                   WHERE attempt_id = %s AND phase = 'accepted' AND lease_token IS NULL
                     AND execution_lane = %s
                   RETURNING attempt_id""",
                (token, lease_seconds, node, attempt_row["attempt_id"], lane),
            ).fetchone()
            if updated is None:
                raise ThreadExecutionError("attempt acceptance changed during claim preparation")
            return claim

    def release_attempt_for_domain(self, claim: AttemptClaim, implementation_family: str,
                                   execution: Mapping[str, object] | None = None) -> None:
        """Return a recognized attempt to the family that can run its domain goal."""
        from .domain_node_report import domain_execution_record
        family = _identifier(implementation_family, name='implementation_family')
        handoff = domain_execution_record(family, execution)
        with self._connect() as connection:
            thread = connection.execute(
                'SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE',
                (claim.thread_id,),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(claim.thread_id)
            attempt = connection.execute(
                """SELECT * FROM capstone_thread_attempts
                   WHERE attempt_id = %s AND thread_id = %s AND lease_token = %s AND phase = 'running'
                   FOR UPDATE""",
                (claim.attempt.attempt_id, claim.thread_id, claim.lease_token),
            ).fetchone()
            if attempt is None:
                raise ThreadExecutionError('attempt lease is unavailable')
            current = thread['current_attempt']
            if not isinstance(current, dict) or current.get('attempt_id') != claim.attempt.attempt_id:
                raise ThreadExecutionError('attempt snapshot is inconsistent')
            running = AttemptSnapshot.from_document(current)
            event = self._make_attempt_event(
                thread, running, event_seq=thread['last_event_seq'] + 1,
                event_type='domain_execution_released',
                payload={key: handoff[key] for key in ('implementation_family', 'role') if key in handoff})
            self._insert_event(connection, event)
            accepted = {**current, 'phase': 'accepted'}
            connection.execute(
                """UPDATE capstone_thread_attempts
                   SET phase = 'accepted', lease_token = NULL, lease_deadline = NULL, owner_node_id = NULL,
                       submission_snapshot = COALESCE(submission_snapshot, '{}'::jsonb)
                           || %s::jsonb
                   WHERE attempt_id = %s AND lease_token = %s AND phase = 'running'""",
                (Jsonb({'_domain_execution': handoff}),
                 claim.attempt.attempt_id, claim.lease_token),
            )
            connection.execute(
                """UPDATE capstone_threads
                   SET current_attempt = %s, last_event_seq = %s
                   WHERE thread_id = %s AND current_attempt->>'attempt_id' = %s""",
                (Jsonb(accepted), event.event_seq, claim.thread_id, claim.attempt.attempt_id),
            )

    def freeze_attempt_input(self, claim: AttemptClaim, document: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        """Save input/config once; callers rebind the current retry Attempt identity."""
        if document is not None:
            _validate_bounded_json(document, name="attempt.intent_input", maximum=limits.control_document_bytes)
        with self._connect() as connection:
            row = connection.execute("""SELECT intent_input_snapshot FROM capstone_thread_attempts
                WHERE thread_id = %s AND attempt_id = %s AND lease_token = %s
                AND phase = 'running' FOR UPDATE""",
                (claim.thread_id, claim.attempt.attempt_id, claim.lease_token)).fetchone()
            if row is None:
                raise ThreadExecutionError("attempt lease is unavailable")
            frozen = row["intent_input_snapshot"]
            if frozen is None:
                if document is None:
                    return None
                frozen = json.loads(_canonical(document))
                connection.execute("UPDATE capstone_thread_attempts SET intent_input_snapshot = %s WHERE attempt_id = %s", (Jsonb(frozen), claim.attempt.attempt_id))
            return json.loads(_canonical(frozen))

    def freeze_attempt_decision(self, claim: AttemptClaim, document: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if document is not None:
            _validate_bounded_json(document, name='attempt.intent_decision', maximum=limits.control_document_bytes)
        with self._connect() as connection:
            row = connection.execute("""SELECT intent_decision_snapshot FROM capstone_thread_attempts
                WHERE thread_id = %s AND attempt_id = %s AND lease_token = %s
                AND phase = 'running' FOR UPDATE""",
                (claim.thread_id, claim.attempt.attempt_id, claim.lease_token)).fetchone()
            if row is None:
                raise ThreadExecutionError('attempt lease is unavailable')
            frozen = row['intent_decision_snapshot']
            if frozen is None and document is not None:
                frozen = json.loads(_canonical(document))
                connection.execute('UPDATE capstone_thread_attempts SET intent_decision_snapshot = %s WHERE attempt_id = %s',
                                   (Jsonb(frozen), claim.attempt.attempt_id))
            return None if frozen is None else json.loads(_canonical(frozen))

    def renew_attempt(self, claim: AttemptClaim, lease_seconds: int) -> bool:
        if lease_seconds < 1:
            raise ValueError("attempt worker lease is invalid")
        with self._connect() as connection:
            updated = connection.execute(
                """UPDATE capstone_thread_attempts
                   SET lease_deadline = clock_timestamp() + (%s * interval '1 second')
                   WHERE attempt_id = %s AND thread_id = %s AND lease_token = %s AND phase = 'running'
                   RETURNING attempt_id""",
                (lease_seconds, claim.attempt.attempt_id, claim.thread_id, claim.lease_token),
            ).fetchone()
            return updated is not None

    def peek_instructions(self, claim: AttemptClaim) -> tuple[dict, ...]:
        from .instruction_queue import access
        return access(self, claim, 'peek')

    def reserve_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None:
        from .instruction_queue import access
        return access(self, claim, 'reserve', instruction_id)

    def acknowledge_instruction(self, claim: AttemptClaim, instruction_id: str) -> dict | None:
        from .instruction_queue import access
        return access(self, claim, 'acknowledge', instruction_id)

    def cancel_requested(self, claim: AttemptClaim) -> bool:
        try:
            return self._read_cancel_requested(claim)
        except (psycopg.errors.DeadlockDetected, psycopg.errors.SerializationFailure):
            import logging

            logging.getLogger(__name__).warning(
                'Retrying cancellation status after a transient database conflict; attempt_id=%s',
                claim.attempt.attempt_id)
            return self._read_cancel_requested(claim)

    def _read_cancel_requested(self, claim: AttemptClaim) -> bool:
        with self._connect() as connection:
            active = connection.execute(
                """SELECT 1 FROM capstone_thread_attempts
                   WHERE attempt_id = %s AND thread_id = %s AND lease_token = %s
                     AND phase = 'running'""",
                (claim.attempt.attempt_id, claim.thread_id, claim.lease_token),
            ).fetchone()
            if active is None:
                raise ThreadExecutionError("attempt lease is unavailable")
            requested = connection.execute(
                """SELECT 1 FROM capstone_thread_events
                   WHERE thread_id = %s AND attempt_id = %s
                     AND event_type = 'attempt_cancel_requested' LIMIT 1""",
                (claim.thread_id, claim.attempt.attempt_id),
            ).fetchone()
            from .mission_continuation import review_cancel_requested
            replacement = connection.execute("""SELECT 1 FROM capstone_threads t,
                LATERAL jsonb_array_elements(t.works) w,
                LATERAL jsonb_array_elements(COALESCE(w->'instruction_queue', '[]'::jsonb)) q
                WHERE t.thread_id=%s AND w->>'latest_attempt_id'=%s
                  AND q->>'attempt_id'=%s AND q->>'state'='pending' AND q->>'mode'='interrupt'
                LIMIT 1""", (claim.thread_id, claim.attempt.attempt_id, claim.attempt.attempt_id)).fetchone()
            return requested is not None or replacement is not None or review_cancel_requested(self, claim)

    def validate_preview_claim(self, thread_id: str, attempt_id: str, lease_token: str,
                               workspace_name: str) -> None:
        name = normalize_workspace_name(workspace_name)
        with self._connect() as connection:
            active = connection.execute(
                """SELECT 1 FROM capstone_thread_attempts a
                   JOIN capstone_threads t ON t.thread_id = a.thread_id
                   WHERE a.attempt_id = %s AND a.thread_id = %s AND a.lease_token = %s
                     AND a.phase = 'running'
                     AND t.workspace_name = %s
                     AND t.current_attempt->>'attempt_id' = a.attempt_id
                     AND NOT EXISTS (SELECT 1 FROM capstone_thread_events e
                         WHERE e.thread_id = a.thread_id AND e.attempt_id = a.attempt_id
                           AND e.event_type = 'attempt_cancel_requested')""",
                (attempt_id, thread_id, lease_token, name)).fetchone()
            if active is None:
                raise ThreadExecutionError('preview attempt is inactive')

    def rollback_context_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool:
        _identifier(error_code, name="selection.error_code")
        with self._connect() as connection:
            attempt = connection.execute(
                """SELECT 1 FROM capstone_thread_attempts
                   WHERE attempt_id = %s AND thread_id = %s AND lease_token = %s
                     AND phase = 'running'""",
                (claim.attempt.attempt_id, claim.thread_id, claim.lease_token),
            ).fetchone()
            if attempt is None:
                raise ThreadExecutionError("attempt lease is unavailable")
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (claim.thread_id,),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(claim.thread_id)
            snapshot = self._snapshot_from_row(thread)
            active = snapshot.professional_context
            if (
                active.id != claim.professional_context.id
                or active.selection_revision != claim.professional_context.selection_revision
            ):
                return False
            row = connection.execute(
                """SELECT event_type, payload FROM capstone_thread_events
                   WHERE thread_id = %s
                     AND event_type IN ('selection_activated', 'model_context_activated', 'model_context_reopened')
                     AND selection_revision = %s AND model_context_id = %s
                     AND payload->>'activation_turn_id' = %s
                   ORDER BY event_seq DESC LIMIT 1""",
                (claim.thread_id, active.selection_revision, active.id, claim.attempt.turn_id),
            ).fetchone()
            if row is None or not isinstance(row["payload"], dict):
                return False
            previous_context_document = row["payload"].get("previous_context")
            if row["event_type"] in {"model_context_activated", "model_context_reopened"} and isinstance(previous_context_document, dict):
                try:
                    restored = ModelContextSnapshot.from_document(previous_context_document)
                except ThreadProtocolError:
                    return False
                previous_page = row["payload"].get("previous_grid_page_id")
                if not isinstance(previous_page, str):
                    return False
                event = self._make_control_event(
                    thread, restored, event_seq=snapshot.last_event_seq + 1,
                    event_type="model_context_reverted",
                    payload={
                        "error_code": error_code,
                        "restored_context": restored.to_document(),
                        "restored_grid_page_id": previous_page,
                    },
                )
                self._insert_event(connection, event)
                connection.execute(
                    """UPDATE capstone_threads
                       SET model_context_id = %s, model_id = %s, model_revision = %s,
                           implementation_family = %s, selection_revision = %s,
                           enabled_profiles = %s, active_grid_page_id = %s,
                           pending_selection = NULL, pending_model_switch = NULL,
                           last_event_seq = %s
                       WHERE thread_id = %s""",
                    (
                        restored.id, restored.model_id, restored.model_revision,
                        restored.implementation_family, restored.selection_revision,
                        Jsonb([
                            {"profile_id": profile_id, "profile_version": profile_version}
                            for profile_id, profile_version in restored.enabled_profiles
                        ]), previous_page, event.event_seq, claim.thread_id,
                    ),
                )
                return True
            previous_document = row["payload"].get("previous_selection")
            previous_revision = row["payload"].get("previous_selection_revision")
            if not isinstance(previous_document, dict) or not isinstance(previous_revision, str):
                return False
            try:
                previous = ModelCapabilitySelection.from_document(previous_document)
            except ValueError:
                return False
            restored = replace(
                active, selection_revision=previous_revision,
                enabled_profiles=previous.enabled_profiles,
            )
            event = self._make_control_event(
                thread, restored, event_seq=snapshot.last_event_seq + 1,
                event_type="selection_reverted",
                payload={"error_code": error_code, "restored_selection": previous_document},
            )
            self._insert_event(connection, event)
            connection.execute(
                """UPDATE capstone_threads
                   SET selection_revision = %s, enabled_profiles = %s,
                       pending_selection = NULL, last_event_seq = %s
                   WHERE thread_id = %s""",
                (
                    restored.selection_revision,
                    Jsonb([
                        {"profile_id": profile_id, "profile_version": profile_version}
                        for profile_id, profile_version in restored.enabled_profiles
                    ]),
                    event.event_seq, claim.thread_id,
                ),
            )
            return True

    def rollback_selection_if_preparation_failed(
        self, claim: AttemptClaim, *, error_code: str,
    ) -> bool:
        return self.rollback_context_if_preparation_failed(claim, error_code=error_code)

    MAX_NATIVE_DELIVERY_RECOVERY_CHECKS = 30

    def _native_delivery_recovery_rows(self, connection, attempt_id=None, limit=2):
        return connection.execute(
            """SELECT a.*, b.payload AS binding, i.payload->'work' AS interrupted_work,
                      COALESCE((
                          SELECT count(*) FROM capstone_thread_events d
                          WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                            AND d.event_type='attempt_native_delivery_checked'
                      ), 0) AS check_count
               FROM capstone_thread_attempts a
               JOIN capstone_thread_events i ON i.attempt_id=a.attempt_id AND i.thread_id=a.thread_id
                 AND i.visibility='public' AND (
                     (a.phase='interrupted' AND i.event_type='attempt_interrupted'
                         AND i.payload->>'reason' IN ('worker_exit_recorded','native_terminal_confirmed'))
                     OR (a.phase='failed' AND i.event_type='attempt_failed'
                         AND i.payload->'outcome'->>'execution_state' IN ('unknown','delivery_recovery_pending')))
               JOIN LATERAL (
                   SELECT e.payload FROM capstone_thread_events e
                   WHERE e.thread_id=a.thread_id AND e.attempt_id=a.attempt_id
                     AND e.event_type='runtime_event' AND e.visibility='diagnostic'
                     AND e.event_seq < i.event_seq AND e.payload->>'child_status'='started'
                     AND e.payload->>'route_source'='native_conversation'
                     AND e.payload->>'goal_id'='conversation'
                   ORDER BY e.event_seq DESC LIMIT 1
               ) b ON true
               WHERE a.execution_lane=%s AND (%s::text IS NULL OR a.owner_node_id IS NULL OR a.owner_node_id=%s)
                 AND a.phase IN ('interrupted','failed') AND (%s::text IS NULL OR a.attempt_id=%s)
                 AND b.payload->>'delivery_recovery_format' IN ('plain', 'formal-and-core/1')
                 AND EXISTS (
                   SELECT 1 FROM capstone_thread_events d
                   WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                     AND d.event_type='attempt_delivery_recovery_owner' AND d.visibility='diagnostic'
                     AND d.event_seq < i.event_seq
                     AND d.payload->>'owner_fingerprint'=b.payload->>'owner_fingerprint')
                 AND NOT EXISTS (
                   SELECT 1 FROM capstone_thread_events d
                   WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                     AND (d.event_type IN ('attempt_cancel_requested', 'attempt_delivery_recovered',
                                           'attempt_native_terminal_observed')
                          OR (d.event_type='attempt_native_delivery_checked'
                              AND (d.payload->>'status'='ineligible'
                                   OR d.occurred_at >= clock_timestamp() - interval '60 seconds'))))
                 AND (
                   SELECT count(*) FROM capstone_thread_events d
                   WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                     AND d.event_type='attempt_native_delivery_checked'
                 ) < %s
               ORDER BY (
                   SELECT d.occurred_at FROM capstone_thread_events d
                   WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                     AND d.event_type='attempt_native_delivery_checked'
                   ORDER BY d.event_seq DESC LIMIT 1
               ) NULLS FIRST, i.occurred_at, a.attempt_id LIMIT %s""",
            (self.execution_lane, self.executor_node_id, self.executor_node_id, attempt_id, attempt_id,
             self.MAX_NATIVE_DELIVERY_RECOVERY_CHECKS, limit)).fetchall()

    def native_delivery_recovery_candidates(self) -> list[dict]:
        with self._connect() as connection:
            return self._native_delivery_recovery_rows(connection)

    def record_native_delivery_recovery(self, candidate, status, payload, artifacts) -> bool:
        thread_id, attempt_id = candidate['thread_id'], candidate['attempt_id']
        with self._connect() as connection:
            owner = connection.execute(
                'SELECT 1 FROM capstone_thread_attempts WHERE thread_id=%s AND attempt_id=%s FOR UPDATE',
                (thread_id, attempt_id)).fetchone()
            if owner is None:
                return False
            rows = self._native_delivery_recovery_rows(connection, attempt_id, limit=1)
            if not rows or rows[0]['binding'] != candidate['binding']:
                return False
            original = rows[0]
            thread = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE',
                                        (thread_id,)).fetchone()
            if thread is None:
                return False
            snapshot = self._snapshot_from_row(thread)
            before = snapshot
            thread.update(model_context_id=original['model_context_id'],
                          selection_revision=original['selection_revision'])
            attempt = AttemptSnapshot(original['turn_id'], attempt_id, original['phase'],
                                      original['model_context_id'], original['runtime_mode'])
            event_seq = thread['last_event_seq']

            def append(event_type, document, visibility='public'):
                nonlocal event_seq
                event_seq += 1
                self._insert_event(connection, self._make_attempt_event(
                    thread, attempt, event_seq=event_seq, event_type=event_type,
                    payload=document, visibility=visibility))

            if artifacts:
                saved = connection.execute(
                    """SELECT * FROM capstone_thread_events
                       WHERE thread_id=%s AND attempt_id=%s AND event_type='native_artifact_published'
                         AND visibility='public' ORDER BY event_seq""", (thread_id, attempt_id)).fetchall()
                existing_events = [self._event_from_row(row) for row in saved]
                for artifact in artifacts:
                    admitted_payload, existing = _admit_or_dedupe_native_artifact(
                        existing_events, {'artifact': artifact}, attempt_id=attempt_id,
                    )
                    if existing is not None or admitted_payload is None:
                        continue
                    event_seq += 1
                    created = self._make_attempt_event(
                        thread, attempt, event_seq=event_seq,
                        event_type='native_artifact_published', payload=admitted_payload,
                        visibility='public',
                    )
                    self._insert_event(connection, created)
                    existing_events.append(created)
            work_payload = {}
            if status == 'recovered':
                from .answer_layout import checked_reader_payload
                payload = checked_reader_payload(payload, terminal=True)
                if not thread['archived']:
                    snapshot, work_payload = _recover_workflow_delivery(snapshot, original, payload, artifacts)
                    payload = {**payload, **work_payload}
                append('attempt_delivery_recovered', {k: v for k, v in payload.items()
                    if k not in {'work_fulfillment', 'work_application', 'task_state_report'}})
            elif status == 'terminal_observed':
                if not thread['archived']:
                    snapshot, work_payload = _recover_workflow_delivery(
                        snapshot, original, payload, artifacts, terminal_failure=True)
                append('attempt_native_terminal_observed', {'status': payload['status'], **work_payload})
                append('attempt_native_delivery_checked', payload, 'diagnostic')
            else:
                from .requirement_delivery_policy import admit_recovery_poll
                prior_checks = int(original.get('check_count', 0) or 0)
                if not admit_recovery_poll(
                    'transient_unavailable' if status == 'unavailable' else status,
                    prior_checks + 1 >= self.MAX_NATIVE_DELIVERY_RECOVERY_CHECKS,
                ):
                    effective_status = 'ineligible'
                    extra = {'reason': 'check_limit_reached'} if status == 'unavailable' else {}
                else:
                    effective_status = status
                    extra = {}
                append('attempt_native_delivery_checked',
                       {'status': effective_status, 'retained_artifact_count': len(artifacts), **extra},
                       'diagnostic')
            settled = connection.execute(
                'UPDATE capstone_threads SET last_event_seq=%s, works=%s WHERE thread_id=%s RETURNING *',
                (event_seq, Jsonb(list(snapshot.works)), thread_id)).fetchone()
            submission = original['submission_snapshot'] or {}
            if work_payload and '_mission' not in submission:
                phase = 'completed' if status == 'recovered' else 'failed'
                self._append_replacement_postgres(
                    connection, settled, before, replace(attempt, phase=phase), original,
                    terminal_payload=payload, recovered_work_id=work_payload['work_id'])
            return status in {'recovered', 'terminal_observed'}

    def native_recovery_candidates(self, limit: int = 2) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 8:
            raise ValueError('invalid native recovery scan limit')
        with self._connect() as connection:
            return connection.execute(
                """SELECT a.thread_id, a.attempt_id, a.lease_token, e.payload AS binding
                   FROM capstone_thread_attempts a
                   JOIN LATERAL (
                       SELECT e.payload FROM capstone_thread_events e
                       WHERE e.thread_id=a.thread_id AND e.attempt_id=a.attempt_id
                         AND e.event_type='runtime_event' AND e.visibility='diagnostic'
                         AND e.payload->>'owner_fingerprint'=encode(sha256(convert_to(a.lease_token,'UTF8')),'hex')
                         AND e.payload->>'child_status'='started'
                         AND e.payload->>'route_source'='native_conversation' AND e.payload->>'goal_id'='conversation'
                       ORDER BY e.event_seq DESC LIMIT 1
                   ) e ON true
                   LEFT JOIN LATERAL (
                       SELECT d.occurred_at,d.payload->>'status' AS status FROM capstone_thread_events d
                       WHERE d.thread_id=a.thread_id AND d.attempt_id=a.attempt_id
                         AND d.event_type='attempt_native_recovery_checked'
                         AND d.payload->>'owner_fingerprint'=e.payload->>'owner_fingerprint'
                       ORDER BY d.event_seq DESC LIMIT 1
                   ) probe ON true
                   WHERE a.execution_lane=%s AND (%s::text IS NULL OR a.owner_node_id IS NULL OR a.owner_node_id=%s)
                     AND a.phase='running' AND a.lease_deadline <= clock_timestamp()
                     AND (probe.occurred_at IS NULL OR (probe.status IN ('admitted','queued','running','unknown')
                          AND probe.occurred_at < clock_timestamp() - interval '60 seconds'))
                   ORDER BY probe.occurred_at NULLS FIRST, a.lease_deadline, a.attempt_id LIMIT %s""",
                (self.execution_lane, self.executor_node_id, self.executor_node_id, limit)).fetchall()

    def record_native_recovery_observation(self, candidate: dict, status: str) -> bool:
        if status not in {'admitted', 'queued', 'running', 'completed', 'failed', 'cancelled', 'unknown'}:
            raise ValueError('invalid native recovery observation')
        thread_id, attempt_id = candidate['thread_id'], candidate['attempt_id']
        fingerprint = _owner_fingerprint(candidate['lease_token'])
        with self._connect() as connection:
            owner = connection.execute(
                """SELECT 1 FROM capstone_thread_attempts
                   WHERE thread_id=%s AND attempt_id=%s AND phase='running'
                     AND lease_token=%s AND lease_deadline <= clock_timestamp() FOR UPDATE""",
                (thread_id, attempt_id, candidate['lease_token'])).fetchone()
            if owner is None:
                return False
            exists = connection.execute(
                """SELECT 1 FROM capstone_thread_events
                   WHERE thread_id=%s AND attempt_id=%s AND event_type='attempt_native_recovery_checked'
                     AND payload->>'owner_fingerprint'=%s
                     AND (payload->>'status' IN ('completed','failed','cancelled')
                          OR occurred_at >= clock_timestamp() - interval '60 seconds')""",
                (thread_id, attempt_id, fingerprint)).fetchone()
            if exists is not None:
                return False
            thread = connection.execute('SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE',
                                        (thread_id,)).fetchone()
            if thread is None:
                return False
            current = thread['current_attempt']
            if not isinstance(current, dict) or current.get('attempt_id') != attempt_id:
                return False
            running = AttemptSnapshot.from_document(current)
            event = self._make_attempt_event(
                thread, running, event_seq=thread['last_event_seq'] + 1,
                event_type='attempt_native_recovery_checked',
                payload={'status': status, 'task_id': candidate['binding']['task_id'],
                         'owner_fingerprint': fingerprint}, visibility='diagnostic',
            )
            self._insert_event(connection, event)
            latest_visible = connection.execute(
                """SELECT payload->>'status' AS status FROM capstone_thread_events
                   WHERE thread_id=%s AND attempt_id=%s AND event_type='attempt_native_result_observed'
                     AND visibility='public' ORDER BY event_seq DESC LIMIT 1""",
                (thread_id, attempt_id)).fetchone()
            if latest_visible is None or latest_visible['status'] != status:
                event = self._make_attempt_event(
                    thread, running, event_seq=event.event_seq + 1,
                    event_type='attempt_native_result_observed', payload={'status': status},
                )
                self._insert_event(connection, event)
            connection.execute('UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                               (event.event_seq, thread_id))
            return True

    def interrupt_expired_attempts(self) -> int:
        return self._interrupt_expired_attempts()

    def _interrupt_expired_attempts(self, thread_id: str | None = None) -> int:
        interrupted = 0
        params: tuple[Any, ...] = (self.execution_lane, thread_id) if thread_id is not None else (self.execution_lane,)
        with self._connect() as connection:
            rows = connection.execute(
                """SELECT a.attempt_id, a.thread_id, (a.lease_deadline <= clock_timestamp()) AS contact_delayed
                   FROM capstone_thread_attempts a
                   JOIN capstone_threads t ON t.thread_id = a.thread_id
                   WHERE a.execution_lane = %s AND a.phase = 'running' AND a.lease_token IS NOT NULL AND (
                      EXISTS (SELECT 1 FROM capstone_thread_events e
                          WHERE e.thread_id=a.thread_id AND e.attempt_id=a.attempt_id
                            AND e.visibility='diagnostic' AND e.event_type='attempt_worker_diagnostic'
                            AND e.payload->>'owner_fingerprint' = encode(sha256(convert_to(a.lease_token,'UTF8')),'hex'))
                      OR (a.lease_deadline <= clock_timestamp() AND NOT EXISTS (
                          SELECT 1 FROM capstone_thread_events e WHERE e.thread_id=a.thread_id
                            AND e.attempt_id=a.attempt_id AND e.event_type='attempt_contact_delayed'))
                      OR (a.lease_deadline <= clock_timestamp() AND EXISTS (
                          SELECT 1 FROM capstone_thread_events e WHERE e.thread_id=a.thread_id
                            AND e.attempt_id=a.attempt_id AND e.visibility='diagnostic'
                            AND e.event_type='attempt_native_recovery_checked'
                            AND e.payload->>'status' IN ('completed','failed','cancelled')
                            AND e.payload->>'owner_fingerprint'=encode(sha256(convert_to(a.lease_token,'UTF8')),'hex'))))
                """ + (" AND a.thread_id = %s" if thread_id is not None else "") +
                " ORDER BY a.lease_deadline, a.attempt_id FOR UPDATE OF t SKIP LOCKED",
                params,
            ).fetchall()
            for item in rows:
                thread = connection.execute(
                    "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                    (item["thread_id"],),
                ).fetchone()
                if thread is None:
                    raise ThreadExecutionError("attempt thread is unavailable")
                attempt = connection.execute(
                    "SELECT * FROM capstone_thread_attempts WHERE attempt_id = %s AND phase = 'running' FOR UPDATE",
                    (item["attempt_id"],),
                ).fetchone()
                if attempt is None:
                    continue
                contact_delayed = item["contact_delayed"]
                current = thread["current_attempt"]
                if not isinstance(current, dict) or current.get("attempt_id") != attempt["attempt_id"]:
                    raise ThreadExecutionError("attempt snapshot is inconsistent")
                markers = {row['event_type'] for row in connection.execute(
                    """SELECT DISTINCT event_type FROM capstone_thread_events
                       WHERE thread_id=%s AND attempt_id=%s AND (event_type='attempt_contact_delayed'
                          OR (visibility='diagnostic' AND event_type=ANY(%s)
                              AND payload->>'owner_fingerprint'=%s))""",
                    (attempt['thread_id'], attempt['attempt_id'], sorted(_WORKER_EXIT_EVENTS),
                     _owner_fingerprint(attempt['lease_token']))).fetchall()}
                diagnostics = markers & _WORKER_EXIT_EVENTS
                if contact_delayed and connection.execute(
                    """SELECT 1 FROM capstone_thread_events WHERE thread_id=%s AND attempt_id=%s
                       AND visibility='diagnostic' AND event_type='attempt_native_recovery_checked'
                       AND payload->>'status' IN ('completed','failed','cancelled')
                       AND payload->>'owner_fingerprint'=%s LIMIT 1""",
                    (attempt['thread_id'], attempt['attempt_id'], _owner_fingerprint(attempt['lease_token']))).fetchone():
                    diagnostics.add('native_terminal_confirmed')
                if not diagnostics & {'attempt_worker_diagnostic', 'native_terminal_confirmed'}:
                    if contact_delayed and 'attempt_contact_delayed' not in markers:
                        notice = self._make_attempt_event(thread, AttemptSnapshot.from_document(current),
                            event_seq=thread['last_event_seq'] + 1,
                            event_type='attempt_contact_delayed', payload=_CONTACT_DELAYED)
                        self._insert_event(connection, notice)
                        connection.execute(
                            'UPDATE capstone_threads SET last_event_seq=%s WHERE thread_id=%s',
                            (notice.event_seq, thread['thread_id']))
                    continue
                terminal = AttemptSnapshot.from_document({**current, "phase": "interrupted"})
                before = self._snapshot_from_row(thread)
                from .enterprise_context import TaskContext
                from .thread_work import settle_task_state, work_event_payload
                task_context = (None if attempt.get('task_context_snapshot') is None
                                else TaskContext.from_document(attempt['task_context_snapshot']))
                work_snapshot, work_payload = work_event_payload(
                    replace(before, current_attempt=None),
                    task_context, terminal.attempt_id, 'interrupted')
                work_snapshot, work_payload = settle_task_state(
                    work_snapshot, work_payload, task_context, terminal, 'interrupted', attempt.get('submission_snapshot'))
                event_seq = self._seal_open_captures_postgres(
                    connection, thread, terminal, thread["last_event_seq"], context=None)
                owner = self._make_attempt_event(
                    thread, terminal, event_seq=event_seq + 1,
                    event_type='attempt_delivery_recovery_owner',
                    payload={'owner_fingerprint': _owner_fingerprint(attempt['lease_token'])},
                    visibility='diagnostic',
                )
                self._insert_event(connection, owner)
                event = self._make_attempt_event(
                    thread, terminal, event_seq=owner.event_seq + 1,
                    event_type="attempt_interrupted",
                    payload={**_interruption_details(diagnostics), **work_payload},
                )
                self._insert_event(connection, event)
                connection.execute(
                    """UPDATE capstone_thread_attempts
                       SET phase = 'interrupted', lease_token = NULL, lease_deadline = NULL
                       WHERE attempt_id = %s""",
                    (attempt["attempt_id"],),
                )
                settled = connection.execute(
                    """UPDATE capstone_threads SET current_attempt = NULL, last_event_seq = %s, works = %s
                       WHERE thread_id = %s RETURNING *""",
                    (event.event_seq, Jsonb(list(work_snapshot.works)), thread["thread_id"]),
                ).fetchone()
                self._append_replacement_postgres(connection, settled, before, terminal, attempt)
                interrupted += 1
        return interrupted

    def append_runtime_event(
        self, claim: AttemptClaim, *, event_type: str, payload: Mapping[str, Any],
        visibility: str = "public",
    ) -> EventEnvelope:
        _identifier(event_type, name="event_type")
        _validate_runtime_payload(event_type, payload, claim)
        if visibility not in {"public", "diagnostic"}:
            raise ThreadProtocolError("event visibility is invalid")
        with self._connect() as connection:
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (claim.thread_id,),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(claim.thread_id)
            attempt = connection.execute(
                """SELECT * FROM capstone_thread_attempts
                   WHERE attempt_id = %s AND thread_id = %s AND lease_token = %s AND phase = 'running'
                   FOR UPDATE""",
                (claim.attempt.attempt_id, claim.thread_id, claim.lease_token),
            ).fetchone()
            if attempt is None:
                raise ThreadExecutionError("attempt lease is unavailable")
            current = thread["current_attempt"]
            if not isinstance(current, dict) or current.get("attempt_id") != claim.attempt.attempt_id:
                raise ThreadExecutionError("attempt snapshot is inconsistent")
            running = AttemptSnapshot.from_document(current)
            if event_type in {'historical_input_delivered', 'delegation_input_delivered'}:
                if event_type == 'historical_input_delivered':
                    from .historical_input_receipts import previous_delivery
                else:
                    from .delegation_resources import previous_delivery
                previous = previous_delivery(self, claim, payload, connection)
                if visibility != 'public':
                    raise ThreadProtocolError('historical delivery must be public')
                if previous is not None:
                    return previous
            if event_type == 'native_artifact_published' and visibility == 'public':
                rows = connection.execute(
                    """SELECT * FROM capstone_thread_events
                       WHERE thread_id = %s AND attempt_id = %s
                         AND event_type = 'native_artifact_published' AND visibility = 'public'
                       ORDER BY event_seq""",
                    (claim.thread_id, claim.attempt.attempt_id),
                ).fetchall()
                existing_artifacts = [self._event_from_row(row) for row in rows]
                admitted_payload, previous = _admit_or_dedupe_native_artifact(
                    existing_artifacts, payload, attempt_id=claim.attempt.attempt_id,
                )
                if previous is not None:
                    return previous
                if admitted_payload is None:
                    raise ThreadProtocolError("native artifact event was not admitted")
                payload = admitted_payload
            event = self._make_attempt_event(
                thread, running, event_seq=thread["last_event_seq"] + 1,
                event_type=event_type, payload=_owned_runtime_payload(event_type, payload, visibility, claim), visibility=visibility,
                context=claim.model_context,
            )
            self._insert_event(connection, event)
            if _event_indicates_gateway_access(event_type, payload):
                locked = self._thread_gateway_row(connection, thread)
                if locked is None:
                    locked = _binding_from_submission(attempt.get('submission_snapshot'))
                else:
                    locked = {**locked, 'locked': True}
                if locked is not None and thread.get('gateway_binding') != locked:
                    connection.execute(
                        "UPDATE capstone_threads SET last_event_seq = %s, gateway_binding = %s WHERE thread_id = %s",
                        (event.event_seq, Jsonb(locked), claim.thread_id),
                    )
                    return event
            connection.execute(
                "UPDATE capstone_threads SET last_event_seq = %s WHERE thread_id = %s",
                (event.event_seq, claim.thread_id),
            )
            return event

    def finish_attempt(
        self, claim: AttemptClaim, *, phase: str, payload: Mapping[str, Any],
    ) -> ThreadSnapshot:
        if phase not in {"completed", "failed", "cancelled", "interrupted"}:
            raise ValueError("attempt terminal phase is invalid")
        _validate_bounded_json(payload, name="attempt.payload", maximum=limits.control_document_bytes)
        write_id = _terminal_write_identity(claim, phase, payload)
        organizer_active = phase in {'completed', 'failed'} and _mission_owns_queued_input(
            self, claim.workspace_name, claim.submission)
        with self._connect() as connection:
            thread = connection.execute(
                "SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (claim.thread_id,),
            ).fetchone()
            if thread is None:
                raise ThreadNotFound(claim.thread_id)
            attempt = connection.execute(
                """SELECT * FROM capstone_thread_attempts
                   WHERE attempt_id = %s AND thread_id = %s FOR UPDATE""",
                (claim.attempt.attempt_id, claim.thread_id),
            ).fetchone()
            replay = attempt is not None and attempt['terminal_write_id'] == write_id
            if not replay and (attempt is None or attempt['phase'] != 'running'
                               or attempt['lease_token'] != claim.lease_token):
                raise ThreadExecutionError("attempt lease is unavailable")
            if replay:
                return self._snapshot_from_row(thread)
            current = thread["current_attempt"]
            if not isinstance(current, dict) or current.get("attempt_id") != claim.attempt.attempt_id:
                raise ThreadExecutionError("attempt snapshot is inconsistent")
            terminal = AttemptSnapshot.from_document({**current, "phase": phase})
            from .goal_receipts import published_goal_refs
            products = connection.execute("SELECT attempt_id,event_type,payload FROM capstone_thread_events "
                "WHERE thread_id=%s AND attempt_id=%s AND event_type='native_artifact_published'",
                (claim.thread_id, claim.attempt.attempt_id)).fetchall()
            before = self._snapshot_from_row(thread)
            work_snapshot, event_payload, projection_parts = _prepare_terminal_transition(
                before, claim, phase, payload,
                saved_product_refs=published_goal_refs(products, claim.attempt.attempt_id))

            def last_alignment_call():
                record = connection.execute("""SELECT payload FROM capstone_thread_events
                    WHERE thread_id=%s AND attempt_id=%s AND event_type='runtime_event' AND visibility='public'
                      AND payload->>'native_type'='tool_execution_end'
                      AND payload->>'tool_name'='agent_align_checkpoint' ORDER BY event_seq DESC LIMIT 1""",
                    (claim.thread_id, claim.attempt.attempt_id)).fetchone()
                return record and record['payload']

            bind_checkpoint(event_payload, claim, phase, last_alignment_call)
            def recent_events():
                return connection.execute("""SELECT event_seq,attempt_id,event_type,visibility,payload
                    FROM capstone_thread_events
                    WHERE thread_id=%s AND attempt_id=%s AND event_type='runtime_event' AND visibility='public'
                      AND payload->>'gateway_event_provenance'=%s
                      AND (payload ? 'gateway_call_trace' OR payload ? 'gateway_call_traces')
                    ORDER BY event_seq DESC LIMIT 16""",
                    (claim.thread_id, claim.attempt.attempt_id, HOST_VERIFIED_GATEWAY_EVENT)).fetchall()
            _bind_gateway_reads(event_payload, claim, phase, recent_events)
            from .instruction_queue import replacement_item
            if phase == 'cancelled' and replacement_item(before, claim.attempt.attempt_id):
                event_payload = {**event_payload, 'reason': 'superseded_by_instruction'}
            event_seq = thread["last_event_seq"]
            event_seq = self._seal_open_captures_postgres(
                connection, thread, terminal, event_seq, context=claim.model_context)
            if phase == 'failed' and (payload.get('outcome') or {}).get('execution_state') in {
                    'unknown', 'delivery_recovery_pending'}:
                event_seq += 1
                owner = self._make_attempt_event(thread, terminal, event_seq=event_seq,
                    event_type='attempt_delivery_recovery_owner',
                    payload={'owner_fingerprint': _owner_fingerprint(claim.lease_token)},
                    visibility='diagnostic')
                self._insert_event(connection, owner)
            for part in projection_parts:
                event_seq += 1
                part_event = self._make_attempt_event(
                    thread, terminal, event_seq=event_seq, event_type="result_projection_part",
                    payload=part, context=claim.model_context,
                )
                self._insert_event(connection, part_event)
            event = self._make_attempt_event(
                thread, terminal, event_seq=event_seq + 1,
                event_type="attempt_" + phase,
                payload=event_payload, context=claim.model_context,
            )
            self._insert_event(connection, event)
            connection.execute(
                """UPDATE capstone_thread_attempts
                   SET phase = %s, lease_token = NULL, lease_deadline = NULL, terminal_write_id = %s
                   WHERE attempt_id = %s""",
                (phase, write_id, claim.attempt.attempt_id),
            )
            updated = connection.execute(
                """UPDATE capstone_threads
                   SET current_attempt = NULL, result_projections = %s, last_event_seq = %s, works = %s, application_state = %s
                   WHERE thread_id = %s RETURNING *""",
                (Jsonb([item.to_document() for item in work_snapshot.result_projections]),
                 event.event_seq, Jsonb(list(work_snapshot.works)),
                 None if work_snapshot.application_state is None else Jsonb(dict(work_snapshot.application_state)), claim.thread_id),
            ).fetchone()
            assert updated is not None
            snapshot = self._append_replacement_postgres(
                connection, updated, before, terminal, attempt, terminal_payload=payload, organizer_active=organizer_active)
        from .session_title_summary import schedule_completed_title
        schedule_completed_title(self, claim, phase, snapshot)
        return snapshot

    def _append_replacement_postgres(self, connection, thread, before, terminal, source, *, terminal_payload=None,
                                     recovered_work_id=None, organizer_active=False):
        from .instruction_queue import prepare_replacement
        settled = self._snapshot_from_row(thread)
        # The destination owns continuation once it reserves the source Attempt.
        if source.get('takeover_target_thread_id') is not None:
            return settled

        def queued_attachments(work_id, command_id):
            item = connection.execute("""SELECT manifests FROM capstone_queued_attachments
                WHERE thread_id=%s AND work_id=%s AND command_id=%s""",
                (settled.thread_id, work_id, command_id)).fetchone()
            return [] if item is None else item['manifests']

        prepared = prepare_replacement(before, settled, terminal.attempt_id, source['submission_snapshot'],
                                       phase=terminal.phase, terminal_payload=terminal_payload,
                                       queued_attachments=queued_attachments, recovered_work_id=recovered_work_id,
                                       organizer_active=organizer_active)
        if prepared is None:
            return settled
        snapshot, attempt, task_context, submission, accepted = prepared
        event = self._make_attempt_event(thread, attempt, event_seq=settled.last_event_seq + 1,
                                        event_type='command_accepted', payload=accepted)
        conversation = _conversation_from_postgres(connection, snapshot.thread_id, settled.last_event_seq,
                                                  work_id=task_context.binding.work_id)
        connection.execute("""INSERT INTO capstone_thread_attempts
            (attempt_id,thread_id,run_id,turn_id,command_id,kind,instruction,conversation_context_snapshot,
             task_context_snapshot,runtime_mode,submission_snapshot,execution_lane,phase)
            VALUES (%s,%s,%s,%s,%s,'send_auto',%s,%s,%s,%s,%s,%s,'accepted')""",
            (attempt.attempt_id, snapshot.thread_id, snapshot.run.run_id, attempt.turn_id,
             accepted['command_id'], submission['input']['text'], Jsonb(conversation.to_document()),
             Jsonb(task_context.to_document()), attempt.runtime_mode, Jsonb(submission), self.execution_lane))
        self._insert_event(connection, event)
        connection.execute("""UPDATE capstone_threads SET current_attempt=%s, works=%s, last_event_seq=%s
                              WHERE thread_id=%s""",
                           (Jsonb(attempt.to_document()), Jsonb(list(snapshot.works)), event.event_seq, snapshot.thread_id))
        return replace(snapshot, last_event_seq=event.event_seq)

    def _seal_open_captures_postgres(self, connection, thread, terminal, event_seq, *, context) -> int:
        from .native_artifact_projection import incomplete_capture_seals
        rows = connection.execute(
            """SELECT payload->'artifact' AS artifact FROM capstone_thread_events
               WHERE thread_id = %s AND attempt_id = %s AND event_type = 'native_artifact_published'
               ORDER BY event_seq""",
            (thread['thread_id'], terminal.attempt_id)).fetchall()
        for artifact in incomplete_capture_seals(row['artifact'] for row in rows):
            event_seq += 1
            event = self._make_attempt_event(
                thread, terminal, event_seq=event_seq, event_type='native_artifact_published',
                payload={'artifact': artifact}, context=context)
            self._insert_event(connection, event)
        return event_seq

    def _selection_for_command(
        self, snapshot: ThreadSnapshot, command: Mapping[str, Any],
    ) -> tuple[ModelCapabilitySelection | None, str | None]:
        if snapshot.pending_model_switch is not None:
            return None, "context_change_pending"
        current = (
            snapshot.pending_selection.enabled_profiles
            if snapshot.pending_selection is not None
            else snapshot.professional_context.enabled_profiles
        )
        payload = command["payload"]
        try:
            if command["kind"] == "enable_profile":
                reference = (payload["profile_id"], payload["profile_version"])
                if reference in current:
                    return None, "profile_already_enabled"
                selection = ModelCapabilitySelection((*current, reference))
            elif command["kind"] == "disable_profile":
                reference = (payload["profile_id"], payload["profile_version"])
                if reference not in current:
                    return None, "profile_not_enabled"
                selection = ModelCapabilitySelection(tuple(item for item in current if item != reference))
            else:
                selection = ModelCapabilitySelection(tuple(
                    (entry["profile_id"], entry["profile_version"])
                    for entry in payload["enabled_profiles"]
                ))
        except (KeyError, TypeError, ValueError):
            return None, "selection_invalid"
        catalog = self._capability_catalog
        if catalog is None:
            return None, "selection_catalog_unavailable"
        try:
            resolved = catalog.resolve(
                ThreadModelDescriptor(
                    snapshot.professional_context.model_id,
                    snapshot.professional_context.model_revision,
                    snapshot.professional_context.implementation_family,
                ),
                selection,
            )
        except (KeyError, TypeError, ValueError):
            return None, "selection_unavailable"
        if resolved != selection:
            return None, "selection_not_exact"
        return selection, None

    def _model_switch_for_command(
        self, snapshot: ThreadSnapshot, command: Mapping[str, Any], *, allow_same: bool = False,
    ) -> tuple[PendingModelSwitchSnapshot | None, str | None]:
        if (command["payload"].get("reason") == "user_requested_work_reset"
                and snapshot.current_attempt is not None
                and snapshot.current_attempt.phase in {"accepted", "running", "waiting", "committing"}):
            return None, "attempt_in_progress"
        if snapshot.pending_model_switch is not None or snapshot.pending_selection is not None:
            return None, "context_change_pending"
        catalog = self._model_catalog
        if catalog is None:
            return None, "model_catalog_unavailable"
        try:
            descriptor = catalog.resolve(command["payload"]["model_id"])
        except (LookupError, TypeError, ValueError):
            return None, "model_unavailable"
        if not self.is_family_available(descriptor.implementation_family):
            return None, "worker_unavailable"
        if not descriptor.available:
            return None, descriptor.unavailable_reason or "model_unavailable"
        active = snapshot.professional_context
        if not allow_same and (
            descriptor.model_id == active.model_id
            and descriptor.model_revision == active.model_revision
            and descriptor.implementation_family == active.implementation_family
        ):
            return None, "model_already_active"
        selection = ModelCapabilitySelection.empty()
        if self._capability_catalog is not None:
            try:
                selection = self._capability_catalog.resolve(descriptor, None)
            except (KeyError, TypeError, ValueError):
                return None, "selection_unavailable"
        return PendingModelSwitchSnapshot(
            command_id=command["command_id"],
            model_id=descriptor.model_id,
            model_revision=descriptor.model_revision,
            implementation_family=descriptor.implementation_family,
            enabled_profiles=selection.enabled_profiles,
            reason="explicit_reopen" if command["kind"] == "reopen_model_context" else "model_switch",
            fresh_context_reason=(
                command["payload"].get("reason")
                if command["kind"] == "reopen_model_context" else None
            ),
        ), None

    def _activate_pending_model_switch(
        self,
        connection: psycopg.Connection[dict[str, Any]],
        thread: Mapping[str, Any],
        snapshot: ThreadSnapshot,
        turn_id: str | None,
    ) -> ThreadSnapshot:
        pending = snapshot.pending_model_switch
        assert pending is not None
        previous = snapshot.professional_context
        active = ModelContextSnapshot(
            id="ctx_" + secrets.token_hex(10),
            model_id=pending.model_id,
            model_revision=pending.model_revision,
            implementation_family=pending.implementation_family,
            selection_revision="sel_0",
            enabled_profiles=pending.enabled_profiles,
        )
        event = self._make_control_event(
            thread, active, event_seq=snapshot.last_event_seq + 1,
            event_type=(
                "model_context_reopened"
                if pending.reason == "explicit_reopen"
                else "model_context_activated"
            ),
            payload={
                "command_id": pending.command_id,
                **({"activation_turn_id": turn_id} if turn_id is not None else {}),
                "reason": pending.reason,
                **({"fresh_context_reason": pending.fresh_context_reason}
                   if pending.fresh_context_reason is not None else {}),
                "previous_context": previous.to_document(),
                "previous_grid_page_id": snapshot.active_grid_page_id,
                "active_grid_page_id": page_id_for_model(active.model_id),
                "model_context": active.to_document(),
            },
        )
        self._insert_event(connection, event)
        workspace = self._synchronize_model_workspace(connection, thread, snapshot)
        workspace = synchronize_workspace(workspace, replace(snapshot, active_model_context=active, last_event_seq=event.event_seq), self._model_catalog)
        connection.execute("UPDATE capstone_threads SET model_workspace = %s WHERE thread_id = %s", (Jsonb(workspace), snapshot.thread_id))
        connection.execute(
            """UPDATE capstone_threads
               SET model_context_id = %s, model_id = %s, model_revision = %s,
                   implementation_family = %s, selection_revision = %s,
                   enabled_profiles = %s, active_grid_page_id = %s,
                   pending_model_switch = NULL, pending_selection = NULL,
                   last_event_seq = %s
               WHERE thread_id = %s""",
            (
                active.id, active.model_id, active.model_revision,
                active.implementation_family, active.selection_revision,
                Jsonb([
                    {"profile_id": profile_id, "profile_version": profile_version}
                    for profile_id, profile_version in active.enabled_profiles
                ]), page_id_for_model(active.model_id), event.event_seq, snapshot.thread_id,
            ),
        )
        return replace(
            snapshot, active_model_context=active,
            active_grid_page_id=page_id_for_model(active.model_id),
            pending_model_switch=None, pending_selection=None,
            last_event_seq=event.event_seq,
        )

    def _activate_pending_selection(
        self,
        connection: psycopg.Connection[dict[str, Any]],
        thread: Mapping[str, Any],
        snapshot: ThreadSnapshot,
        turn_id: str,
    ) -> ThreadSnapshot:
        pending = snapshot.pending_selection
        assert pending is not None
        context = snapshot.professional_context
        revision = _next_selection_revision(context.selection_revision, snapshot.last_event_seq)
        active = replace(
            context,
            selection_revision=revision,
            enabled_profiles=pending.enabled_profiles,
        )
        event = self._make_control_event(
            thread, active, event_seq=snapshot.last_event_seq + 1,
            event_type="selection_activated",
            payload={
                "command_id": pending.command_id,
                "activation_turn_id": turn_id,
                "previous_selection_revision": context.selection_revision,
                "previous_selection": ModelCapabilitySelection(context.enabled_profiles).to_document(),
                "selection": ModelCapabilitySelection(pending.enabled_profiles).to_document(),
            },
        )
        self._insert_event(connection, event)
        connection.execute(
            """UPDATE capstone_threads
               SET model_context_id = %s, model_id = %s, model_revision = %s,
                   implementation_family = %s, selection_revision = %s,
                   enabled_profiles = %s, pending_selection = NULL,
                   last_event_seq = %s
               WHERE thread_id = %s""",
            (
                active.id, active.model_id, active.model_revision,
                active.implementation_family, active.selection_revision,
                Jsonb([
                    {"profile_id": profile_id, "profile_version": profile_version}
                    for profile_id, profile_version in active.enabled_profiles
                ]), event.event_seq, snapshot.thread_id,
            ),
        )
        return replace(
            snapshot, active_model_context=active,
            pending_selection=None, last_event_seq=event.event_seq,
        )

    @staticmethod
    def _make_attempt_event(
        thread: Mapping[str, Any], attempt: AttemptSnapshot, *, event_seq: int,
        event_type: str, payload: Mapping[str, Any], visibility: str = "public",
        context: ModelContextSnapshot | None = None,
    ) -> EventEnvelope:
        model_context_id = thread["model_context_id"] if context is None else context.id
        selection_revision = thread["selection_revision"] if context is None else context.selection_revision
        return EventEnvelope(
            event_id="evt_" + secrets.token_hex(8), event_seq=event_seq,
            event_type=event_type, event_version=1,
            thread_id=thread["thread_id"], run_id=thread["run_id"],
            turn_id=attempt.turn_id, attempt_id=attempt.attempt_id,
            model_context_id=model_context_id,
            selection_revision=selection_revision,
            occurred_at=_now(), visibility=visibility, payload={**payload, **({"runtime_mode": attempt.runtime_mode} if event_type == "command_accepted" else {})},
        )

    @staticmethod
    def _make_control_event(
        thread: Mapping[str, Any], context: ModelContextSnapshot | None, *, event_seq: int,
        event_type: str, payload: Mapping[str, Any], visibility: str = "public",
    ) -> EventEnvelope:
        return EventEnvelope(
            event_id="evt_" + secrets.token_hex(8), event_seq=event_seq,
            event_type=event_type, event_version=1,
            thread_id=thread["thread_id"], run_id=thread["run_id"],
            turn_id=None, attempt_id=None,
            model_context_id=None if context is None else context.id,
            selection_revision=None if context is None else context.selection_revision,
            occurred_at=_now(), visibility=visibility, payload=dict(payload),
        )

    @staticmethod
    def _insert_event(connection: psycopg.Connection[dict[str, Any]], event: EventEnvelope) -> None:
        connection.execute(
            """INSERT INTO capstone_thread_events
               (thread_id, event_seq, event_id, event_type, event_version, run_id,
                turn_id, attempt_id, model_context_id, selection_revision,
                occurred_at, visibility, payload)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (event.thread_id, event.event_seq, event.event_id, event.event_type,
             event.event_version, event.run_id, event.turn_id, event.attempt_id,
             event.model_context_id, event.selection_revision, event.occurred_at,
             event.visibility, Jsonb(event.payload)),
        )

    def compact_before(self, thread_id: str, base_event_seq: int) -> None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT base_event_seq, last_event_seq FROM capstone_threads WHERE thread_id = %s FOR UPDATE",
                (thread_id,),
            ).fetchone()
            if row is None:
                raise ThreadNotFound(thread_id)
            if base_event_seq < row["base_event_seq"] or base_event_seq > row["last_event_seq"]:
                raise ValueError("event base is invalid")
            connection.execute(
                "UPDATE capstone_threads SET base_event_seq = %s WHERE thread_id = %s",
                (base_event_seq, thread_id),
            )

    def _snapshot_from_row(self, row: Mapping[str, Any]) -> ThreadSnapshot:
        from .thread_protocol import AttemptSnapshot, ModelContextSnapshot, RunSnapshot

        attempt = None if row["current_attempt"] is None else AttemptSnapshot.from_document(row["current_attempt"])
        pending = (
            None
            if row.get("pending_selection") is None
            else PendingSelectionSnapshot.from_document(row["pending_selection"])
        )
        pending_model_switch = (
            None
            if row.get("pending_model_switch") is None
            else PendingModelSwitchSnapshot.from_document(row["pending_model_switch"])
        )
        selection = ModelCapabilitySelection.from_document({
            "schema": "capstone-model-capability-selection/1",
            "enabled_profiles": row.get("enabled_profiles") or [],
        })
        return ThreadSnapshot(
            thread_id=row["thread_id"],
            run=RunSnapshot(row["run_id"], row["run_state"]),
            active_model_context=None if row['model_context_id'] is None else ModelContextSnapshot(
                row["model_context_id"], row["model_id"], row["model_revision"],
                row["implementation_family"], row["selection_revision"],
                selection.enabled_profiles,
            ),
            active_grid_page_id=row["active_grid_page_id"], current_attempt=attempt,
            last_event_seq=row["last_event_seq"], base_event_seq=row["base_event_seq"],
            pending_selection=pending,
            pending_model_switch=pending_model_switch,
            result_projections=tuple(
                ResultProjection.from_document(item)
                for item in (row.get("result_projections") or [])
            ),
            application_state=row.get("application_state"),
            runtime_mode=row.get("runtime_mode", "capstone"),
            minimum_protocol_version=row.get('minimum_protocol_version', 1),
            works=tuple(row.get('works') or []),
            native_execution=self._native_binding,
            session_title=None if row.get('session_title') is None else SessionTitle.from_document(row['session_title']),
            session_type=row.get('session_type'),
            session_skills=row.get('session_skills'),
            mission_refs=tuple(row.get('mission_refs') or []),
        )

    @staticmethod
    def _event_from_row(row: Mapping[str, Any]) -> EventEnvelope:
        return EventEnvelope(
            event_id=row["event_id"], event_seq=row["event_seq"], event_type=row["event_type"],
            event_version=row["event_version"], thread_id=row["thread_id"], run_id=row["run_id"],
            turn_id=row["turn_id"], attempt_id=row["attempt_id"],
            model_context_id=row["model_context_id"], selection_revision=row["selection_revision"],
            occurred_at=_timestamp(row["occurred_at"]), visibility=row["visibility"],
            payload=row["payload"],
        )

    @staticmethod
    def _receipt(
        command: Mapping[str, Any], *, status: str,
        accepted_event_seq: int | None = None, rejection: str | None = None,
        target: dict[str, Any] | None = None,
    ) -> CommandReceipt:
        return CommandReceipt(
            command_id=command["command_id"], idempotency_key=command["idempotency_key"],
            thread_id=command["thread_id"], run_id=command.get("run_id"), status=status,
            accepted_event_seq=accepted_event_seq, rejection=rejection, target=target,
        )
