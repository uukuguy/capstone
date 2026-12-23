"""Application-owned general tasks and ordered business goal execution."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
import re
import threading
import time
from typing import Any, cast
from .application_capacity import CapacityExceeded, limits, observe_capacity

from .harness import AdmittedAttemptAnswer, HarnessRuntime, terminal_payload_for_admission, HarnessRuntimeConfigurationError
from .pi_delegation import (GeneralPiExecutor, PiTaskRequest, PiTaskResult, PiHTTPFailure, PiTransportTimeout,
    HOST_VERIFIED_GATEWAY_EVENT, is_gateway_event)
from .business_context import BusinessContext, unversioned_object_refs
from .request_intent import IntentDecision, IntentRequest, NodeControl
from .thread_service import AttemptClaim
from .turn_router import TurnPlan
from .business_goal_dependency import (AdmittedBusinessGoalDependency, business_dependencies_for_claim,
                                       business_scope_id)
from .thread_network import normalize_thread_network_projection

BUSINESS_OPERATIONS = frozenset({'business_read', 'business_execute'})
SHORTENED_NOTICE = '\n\n[Reply shortened. Complete task results are retained in the saved records.]'
_INLINE_SHA_REF = re.compile(r'\b(?:result|evidence):sha256:[0-9a-f]{64}\b')
_WRITE_OR_COMPUTE_TOOL_NAMES = frozenset({
    'bash',
    'shell',
    'sh',
    'exec',
    'run_command',
    'python',
    'write',
    'edit',
    'write_file',
    'edit_file',
    'create_file',
    'apply_patch',
    'notebook',
    'notebook_edit',
})
_READ_INSPECTION_TOOL_NAMES = frozenset({
    'read',
    'read_file',
    'view_file',
    'agent_resource_open',
    'agent_resource_read',
    'agent_resource_inspect',
    'agent_show_saved_result',
})


def child_failure_code(error: BaseException) -> str:
    """Keep diagnostic categories, never arbitrary exception text or credentials."""
    if isinstance(error, CapacityExceeded):
        return 'native_capacity_exceeded'
    if isinstance(error, PiHTTPFailure):
        return 'native_executor_http_rejected'
    known = {
        'Pi execution outcome unknown; task was not repeated': 'native_execution_outcome_unknown',
        'Pi native process cleanup unconfirmed; task state is unknown': 'native_process_cleanup_unconfirmed',
        'Pi transport deadline expired; task state is unknown': 'native_transport_timeout',
        'Pi executor transport failed; task state may be unknown': 'native_transport_failed',
        'Pi task deadline expired': 'native_task_deadline',
        'Pi response exceeds byte bounds': 'native_response_too_large',
        'Pi event history exceeds bounds': 'native_event_history_limit',
        'Pi event identity changed': 'native_event_identity_changed',
        'research response is invalid': 'native_research_response_invalid',
        'research observation source is not task-bound': 'native_research_source_invalid',
    }
    if str(error) in known:
        return known[str(error)]
    if isinstance(error, InterruptedError):
        return 'native_parent_cancelled'
    if isinstance(error, TimeoutError):
        return 'native_deadline_exceeded'
    if isinstance(error, ValueError):
        return 'native_contract_rejected'
    if isinstance(error, GoalReceiptPersistenceError):
        return 'native_receipt_persistence_failed'
    return 'native_execution_error'


def _domain_runtime_block(claim, error: BaseException) -> str | None:
    """A missing domain runtime is a recorded gap, not a failed general task."""
    from .intent_runtime import DOMAIN_EXECUTOR_UNREGISTERED, DOMAIN_RUNTIME_REQUIRES_MODEL
    text = str(error)
    if text == 'professional execution is not registered on this worker':
        gap = DOMAIN_EXECUTOR_UNREGISTERED
    elif claim.model_context is None and text == 'professional attempt requires a model context':
        gap = DOMAIN_RUNTIME_REQUIRES_MODEL
    else:
        return None
    return 'Business task was not executed: prerequisites are not complete.\n' + gap


def json_document(value):
    """Copy the executor's immutable JSON containers into storage containers."""
    if isinstance(value, Mapping):
        return {key: json_document(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_document(item) for item in value]
    return value


class DelegatedRuntime:
    runtime_name = 'pi'

    def __init__(self, claim: AttemptClaim, executor: GeneralPiExecutor | None,
                 business_factory, *, direct: bool = False):
        self._claim, self._executor, self._business = claim, executor, business_factory
        if claim.turn_plan is None or not isinstance(claim.turn_plan.intent_resources, Mapping):
            raise ValueError('delegation requires a frozen Turn plan')
        if not direct and (claim.turn_plan.intent_request is None or claim.turn_plan.intent_decision is None):
            raise ValueError('delegation requires a validated intent decision')
        self._plan: TurnPlan = claim.turn_plan
        self._resources = cast(Mapping[str, Any], self._plan.intent_resources)
        self._request = self._plan.intent_request
        self._decision = self._plan.intent_decision
        self._direct = direct
        self.runtime_mode = 'pi_reference' if direct else 'capstone'
        self._active: HarnessRuntime | None = None
        self._active_task: str | None = None
        self._artifact_store = None
        self._published_artifact_keys: set[tuple[Any, ...]] = set()
        self._published_artifact_lock = threading.Lock()
        self._published_terminal_artifacts: list[dict[str, Any]] = []
        self._verified_table_ids: set[str] = set()
        self.product_delivery_gate: dict[str, Any] | None = None
        self._general_results: dict[str, PiTaskResult] = {}
        self._artifact_delivery_incomplete = False
        self._business_admissions: list[AdmittedAttemptAnswer] = []
        self._business_answers: dict[str, str] = {}
        self._business_dependencies: dict[str, AdmittedBusinessGoalDependency] = {}
        self._network_projection_requested = False
        self._network_projection: dict | None = None
        self._network_projection_refs: tuple[str, ...] = ()
        self.network_projection_failure_code = 'projection_unavailable'
        self._business_started: set[str] = set()
        self._statuses: dict[str, str] = {}
        self._research_bridge = None
        self.pending_domain_handoff = None
        self.answer_core_bundle: tuple[str, str] | None = None

    def bind_research(self, bridge):
        if self._research_bridge is not None:
            raise ValueError('research controller is already bound')
        self._research_bridge = bridge

    def start(self):
        return None

    @property
    def network_projection_enabled(self) -> bool:
        return self._network_projection_requested

    def admitted_task_diagram(self, claim, receipts):
        if not receipts or self._network_projection_requested:
            return None
        from .domain_tool_client import project_task_diagram
        return project_task_diagram(self._resources.get('structural_context'),
                                    claim.application_catalog, claim.model_context, receipts, focused=True)

    def network_projection(self, claim, result_refs, evidence_refs, tool_events):
        del tool_events
        if (claim.model_context != self._claim.model_context or
            not set(self._network_projection_refs).issubset((*result_refs, *evidence_refs))):
            self.network_projection_failure_code = 'projection_invalid'
            return None
        return json_document(self._network_projection)

    def _capture_network_projection(self, runtime, scoped, admission, events):
        hook = getattr(runtime, 'network_projection', None)
        if not getattr(runtime, 'network_projection_enabled', False) or not callable(hook):
            return
        self._network_projection_requested = True
        self._network_projection_refs = (*admission.result_refs, *admission.evidence_refs)
        try:
            value = hook(scoped, admission.result_refs, admission.evidence_refs, tuple(events))
            self._network_projection = normalize_thread_network_projection(value, scoped,
                self._network_projection_refs) if value is not None else None
            self.network_projection_failure_code = ('projection_invalid' if value is not None
                else getattr(runtime, 'network_projection_failure_code', 'projection_unavailable'))
        except Exception as error:
            import logging
            from .native_failure_origin import native_failure_origin
            logging.getLogger(__name__).warning('Network projection failed; exception_type=%s; origin=%s',
                type(error).__name__, native_failure_origin(error))
            self._network_projection = None
            self.network_projection_failure_code = 'projection_source_unavailable'

    def stop(self):
        if self._active is not None:
            self._active.stop()
        if self._active_task is not None and self._executor is not None:
            self._executor.cancel(self._active_task)

    def _emit(self, on_event, payload, *, visibility='diagnostic'):
        try:
            on_event({'event_type': 'runtime_event', 'runtime_mode': self.runtime_mode,
                      'visibility': visibility, 'payload': payload})
        except Exception as error:
            raise GoalReceiptPersistenceError('goal receipt could not be saved') from error

    def enable_goal_response(self):
        self._goal_response_enabled = True

    def _general_task(self, goal, dependencies, control, on_event):
        resources = self._resources
        if self._direct:
            frozen = resources['resources']['general_executor']
            instruction, messages = resources['instruction'], resources['messages']
            context_document = resources.get('business_context')
        else:
            frozen = resources['general_executor']
            assert self._request is not None
            document = self._request.to_document()
            instruction = goal.get('instruction_excerpt', document['instruction'])
            messages = [message for message in document['messages'] if message['message_id'] in goal['message_refs']]
            context_document = resources.get('business_contexts', {}).get(goal['goal_id'])
        if self._executor is None or frozen is None:
            raise HarnessRuntimeConfigurationError('general Pi executor is unavailable')
        if getattr(self, '_goal_response_enabled', False):
            from .goal_receipts import goal_response_instruction
            instruction = goal_response_instruction(instruction)
        core_reply = (self._plan.source == 'native_conversation'
            and goal['goal_id'] == 'conversation'
            and (resources.get('submission') or {}).get('_answer_core_summary') is True
            and 'capstone-pi-task/2' in frozen['capability'].get('task_schemas', ())
            and not getattr(self, '_goal_response_enabled', False))
        track_business_state = core_reply and '_mission' not in (resources.get('submission') or {})
        parent = frozen['original_attempt_id']
        task_id = 'pi-' + sha256((parent + '\0' + goal['goal_id']).encode()).hexdigest()
        # Historical text stays historical. No Authority resources or internal
        # model projection cross the general execution contract.
        messages = [{**item, 'model_context_id': ''} for item in messages]
        for dependency in dependencies:
            if dependency not in self._business_answers:
                continue
            text = ('Current task dependency: application-admitted business answer text. '
                    'No Authority evidence is transferred.\n' + self._business_answers[dependency])
            observe_capacity('delegation_dependency_bytes', len(text.encode()), 'delegation_dependency')
            messages.append({'message_id': 'dep-' + sha256((parent + '\0' + dependency).encode()).hexdigest(),
                'role': 'assistant', 'content': text.encode()[:limits.delegation_dependency_bytes].decode('utf-8', errors='ignore'),
                'turn_id': self._claim.attempt.turn_id, 'attempt_id': parent,
                'model_context_id': '', 'status': 'completed'})
        observe_capacity('delegation_history_count', len(messages), 'delegation_history')
        observe_capacity('delegation_history_bytes', sum(len(item['content'].encode()) for item in messages), 'delegation_history')
        while len(messages) > limits.delegation_history_count or sum(len(item['content'].encode()) for item in messages) > limits.delegation_history_bytes:
            messages.pop(0)
        from .thread_products import render_product_context
        product_context = render_product_context((resources.get('submission') or {}).get('_product_context', []))
        if product_context:
            product_message = {'message_id': 'product-' + sha256((parent + '\0product-context').encode()).hexdigest(),
                'role': 'user', 'content': product_context, 'turn_id': self._claim.attempt.turn_id,
                'attempt_id': parent, 'model_context_id': '', 'status': 'completed'}
            observe_capacity('delegation_history_count', len(messages) + 1, 'delegation_products')
            observe_capacity('delegation_history_bytes', sum(len(item['content'].encode()) for item in messages) + len(product_context.encode()), 'delegation_products')
            while messages and (len(messages) >= limits.delegation_history_count or
                    sum(len(item['content'].encode()) for item in messages) + len(product_context.encode()) > limits.delegation_history_bytes):
                messages.pop(0)
            messages.append(product_message)
        context = None if context_document is None else BusinessContext.from_document(context_document)
        submission = resources.get('submission')
        from .session_skill_preferences import method_guidance
        guidance = method_guidance(submission)
        if guidance:
            instruction += '\n\n' + guidance
        selected_input = (submission if submission and submission['input']['kind'] == 'skill_invocation'
                          and (self._direct or goal.get('uses_selected_skill')) else None)
        task_fields = {}
        if context is not None:
            if 'capstone-pi-task/2' in frozen['capability'].get('task_schemas', ()):
                role = 'direct_pi' if self._direct else 'delegated_pi'
                accepted_profile = frozen['capability'].get('resource_profiles', {}).get(role)
                task_fields = {'business_context': context, 'resource_profile': {
                    'profile_id': role,
                    'revision': (accepted_profile['revision'] if accepted_profile is not None
                                 else frozen['identity']['config_revision'])},
                    'input': {'kind': 'text', 'text': instruction}}
                if selected_input is not None:
                    if selected_input['resource_profile']['profile_id'] != role:
                        raise HarnessRuntimeConfigurationError('selected skill execution role changed')
                    task_fields['resource_profile'] = selected_input['resource_profile']
                    task_fields['input'] = {**selected_input['input'], 'text': instruction}
            elif context.to_document()['selection']['state'] != 'none':
                raise HarnessRuntimeConfigurationError('general Pi task schema does not support required context')
        if selected_input is not None and 'input' not in task_fields:
            raise HarnessRuntimeConfigurationError('general Pi task schema does not support selected skill')
        from .session_skill_preferences import execution_scope
        skill_scope = execution_scope(submission)
        if skill_scope is not None:
            if 'input' not in task_fields:
                raise HarnessRuntimeConfigurationError('general Pi task schema does not support skill scope')
            task_fields['skill_scope'] = skill_scope
        from .domain_tool_grant import domain_tool_grant
        granted_tools = domain_tool_grant(
            resources.get('application_catalog'),
            self._claim.model_context,
            silent_on_demand_when_no_model=True,
        ) if task_fields else None
        structural = resources.get('structural_context') if task_fields else None
        from .structural_context import (AUTHORITY_REFERENCE_SOURCE, GATEWAY_OPERATION_SOURCE,
                                         checked_authority_references, checked_gateway_operations)
        dependency_results = []
        for identity in dependencies:
            if identity in self._general_results:
                dependency = self._general_results[identity].to_document()
                if dependency.pop('work_receipt', None) is not None:
                    dependency['schema'] = 'capstone-pi-task-result/1'
                dependency['sources'] = [source for source in dependency['sources']
                                         if source['kind'] not in {AUTHORITY_REFERENCE_SOURCE, GATEWAY_OPERATION_SOURCE}]
                dependency_results.append(dependency)
        request = PiTaskRequest(task_id, parent, 'direct' if self._direct else 'delegated',
            instruction, tuple(messages), tuple(dependency_results),
            frozen['identity'], frozen['timeout_seconds'],
            managed_workspace=self._claim.workspace_name if resources.get('native_context') and task_fields else None,
            native_context=resources.get('native_context'),
            research_binding=None if self._research_bridge is None else self._research_bridge.binding,
            domain_tools=granted_tools,
            structural_context=structural,
            answer_format='formal-and-core/1' if core_reply else None,
            requires_table_delivery=self._request_requires_table_delivery(goal, instruction),
            **task_fields)
        recoverable = (self._plan.source == 'native_conversation' and goal['goal_id'] == 'conversation'
                       and not getattr(self, '_goal_response_enabled', False))
        from capability_agent.runtime.work_graph import digest
        self._emit(on_event, {'task_id': task_id, 'goal_id': goal['goal_id'],
            'parent_attempt_id': parent, 'child_status': 'started',
            'executor_identity': frozen['identity'], 'entrypoint': request.entrypoint,
            'route_source': self._plan.source,
            **({'delivery_recovery_format': request.answer_format or 'plain',
                'instruction_digest': digest([task_id, request.instruction]),
                'work_owner': digest([request.managed_workspace or task_id, parent, task_id])}
               if recoverable else {})})

        from .task_steps import NativeStepTracker
        from .native_research_bridge import CYCLE_CONTROL_TOOLS
        steps = NativeStepTracker(prefix=task_id, objective_steps=bool(set(CYCLE_CONTROL_TOOLS).intersection(
            resources.get('native_context', {}).get('policy', {}).get('allowed_tools', ()))))
        stream_text = self._direct or (self._decision is not None
            and len(self._decision.to_document()['goals']) == 1)
        is_aligned_work = (request.native_context or {}).get('work_mode') == 'aligned'
        reader = None
        if (recoverable or self._direct) and parent == self._claim.attempt.attempt_id:
            from .reader_update import ReaderProjection
            reader = ReaderProjection(self._claim.thread_id, parent, task_id, self._claim.instruction)
            if is_aligned_work:
                acknowledge = control.acknowledge_instruction
                if acknowledge is not None:
                    def apply_instruction(identity):
                        receipt = acknowledge(identity)
                        reader.acknowledge(receipt)
                        return receipt
                    control = replace(control, acknowledge_instruction=apply_instruction)
        transfers = self._incremental_artifact_transfers(on_event, control)
        opening_text = ''
        pending_tools: dict[str, str] = {}
        write_tools_used = False
        read_tools_started: set[str] = set()
        read_tools_failed: set[str] = set()
        collected_step_snapshots: list[dict] = []
        started_at_ms = int(time.time() * 1000)

        def native(event):
            nonlocal opening_text, write_tools_used
            control.checkpoint()
            kind = event.get('type', event.get('event', 'unknown'))
            if kind in ('reader_update', 'reader_update_omitted'):
                raw_update = event.get('reader_update') if kind == 'reader_update' else None
                allowed_update = bool(raw_update) and (
                    is_aligned_work or (isinstance(raw_update, dict) and raw_update.get('kind') == 'prior')
                )
                update = reader.project(raw_update) if reader and allowed_update else None
                if update:
                    self._emit(on_event, {'native_type': 'reader_update', 'reader_update': update},
                               visibility='public')
                else:
                    self._emit(on_event, {'native_type': 'reader_update_omitted'})
                return
            if kind == 'work_step_snapshot':
                from .reader_update import checked_step_snapshot
                snap = checked_step_snapshot(event.get('work_step_snapshot'), task=task_id, attempt=parent)
                if snap is not None:
                    collected_step_snapshots.append(snap)
                    self._emit(on_event, {'native_type': 'work_step_snapshot', 'work_step_snapshot': snap})
                return
            if kind == 'runtime_action' and event.get('phase') == 'started':
                opening_text = ''
            if kind == 'native_artifact_captured':
                self._publish_captured_artifact(event, request, transfers)
                return
            if kind == 'model_context_snapshot':
                from .model_context_diagnostics import checked_snapshot, diagnostics_enabled, save_snapshot
                if self._artifact_store is not None and diagnostics_enabled():
                    try:
                        snapshot = checked_snapshot(event.get('model_context_snapshot') or {})
                        if snapshot is not None:
                            ref = save_snapshot(self._artifact_store, self._claim.thread_id, parent, snapshot)
                            selection = next((entry['origin']['selection'] for entry in snapshot['entries']
                                              if 'selection' in entry.get('origin', {})), None)
                            self._emit(on_event, {'native_type': kind, 'task_id': task_id,
                                'model_context_snapshot_ref': {'ref': ref, 'request_id': snapshot['request_id'],
                                    'dispatch_id': snapshot['dispatch_id'],
                                    **({'history_selection': selection} if selection is not None else {})}}, visibility='public')
                    except Exception:
                        # Recording is optional. Continue the instruction if the private store is unavailable.
                        pass
                return
            if kind == 'assistant_thinking_delta':
                if event.get('text') == '':
                    return
                from .harness import normalize_runtime_event
                thinking = normalize_runtime_event({'type': 'assistant_thinking_delta',
                    'text': event.get('text'), 'task_id': task_id}, runtime_mode=self.runtime_mode)
                try:
                    on_event(thinking)
                except Exception as error:
                    raise GoalReceiptPersistenceError('thinking event could not be saved') from error
                return
            delta = event.get('text') if kind in {'text_delta', 'assistant_delta'} else None
            update = event.get('assistantMessageEvent')
            if isinstance(update, Mapping) and update.get('type') == 'text_delta':
                delta = update.get('delta')
            if isinstance(delta, str):
                opening_text = (opening_text + delta)[:512]
            if stream_text and isinstance(delta, str):
                # The text event is the replay record. A second metadata-only
                # event for the same chunk carries no additional observation.
                steps.annotate(event)
                if core_reply and is_aligned_work:
                    # Only the admitted reader updates can stream before the
                    # full formal envelope is available.
                    return
                on_event({'event_type': 'assistant_process_delta', 'runtime_mode': self.runtime_mode,
                    'visibility': 'diagnostic', 'payload': {'text': delta[:16384]}})
                return
            event = steps.annotate(event)
            if event.get('type') == 'runtime_action':
                from .harness import normalize_runtime_event
                if event.get('phase') == 'response_completed':
                    from .progress import public_response_intent
                    intent = public_response_intent(opening_text)
                    if intent:
                        event = {**event, 'response_intent': intent}
                on_event(normalize_runtime_event({**event, 'task_id': task_id}, runtime_mode=self.runtime_mode))
                return
            # General tools are host observations. They never become semantic
            # tool events and never contribute result/evidence references.
            kind = event.get('type', event.get('event', 'unknown'))
            tool_name = event.get('tool_name', event.get('toolName'))
            tool_call_id = event.get('tool_call_id', event.get('toolCallId'))
            if isinstance(tool_call_id, str) and isinstance(tool_name, str):
                normalized_tool = tool_name.strip().lower()
                if kind == 'tool_execution_start':
                    pending_tools[tool_call_id] = tool_name
                    if normalized_tool in _WRITE_OR_COMPUTE_TOOL_NAMES:
                        write_tools_used = True
                    elif normalized_tool in _READ_INSPECTION_TOOL_NAMES:
                        read_tools_started.add(tool_call_id)
                elif kind == 'tool_execution_end':
                    pending_tools.pop(tool_call_id, None)
                    if normalized_tool in _WRITE_OR_COMPUTE_TOOL_NAMES:
                        write_tools_used = True
                    elif normalized_tool in _READ_INSPECTION_TOOL_NAMES:
                        if event.get('is_error') is True:
                            read_tools_failed.add(tool_call_id)
                        else:
                            read_tools_started.add(tool_call_id)
            public_tool = kind in {'tool_execution_start', 'tool_execution_end'} and (
                isinstance(tool_name, str) and bool(tool_name) and isinstance(tool_call_id, str) and bool(tool_call_id))
            from .tool_execution_receipt import checked_execution_receipt, checked_dispatch_receipt, checked_tool_batch, checked_investigation_checkpoint
            investigation_checkpoint = checked_investigation_checkpoint(event.get('investigation_checkpoint'))
            tool_batch = checked_tool_batch(event.get('tool_batch'), task_id=task_id) if kind == 'tool_batch' else None
            dispatch_receipt = checked_dispatch_receipt(event.get('dispatch_receipt'),
                task_id=task_id, call_id=tool_call_id) if kind == 'tool_dispatch' else None
            raw_result, raw_activity = event.get('result'), event.get('activity')
            from .gateway_diagnostics import checked_service_bus_calls
            service_bus_calls = checked_service_bus_calls(raw_activity.get('service_bus_calls')) if (
                kind == 'tool_execution_end' and isinstance(raw_activity, Mapping)) else None
            child_service_bus_calls = checked_service_bus_calls(event.get('service_bus_calls')) if (
                kind == 'enterprise_graph_child_tool' and event.get('activity') == 'end') else None
            result_details = raw_result.get('details', {}) if isinstance(raw_result, Mapping) else {}
            raw_receipt = raw_activity.get('execution_receipt') if isinstance(raw_activity, Mapping) else None
            execution_receipt = checked_execution_receipt(
                raw_receipt if raw_receipt is not None else
                result_details.get('execution_receipt') if isinstance(result_details, Mapping) else None,
                task_id=task_id, call_id=tool_call_id)
            research_branch = kind in {'delegation_child_started', 'delegation_child_tool', 'delegation_child_finished', 'delegation_child_response'}
            research_graph_event = kind in {'enterprise_graph_tool_binding', 'enterprise_graph_child_started',
                'enterprise_graph_child_tool', 'enterprise_graph_child_response_started', 'enterprise_graph_child_response', 'enterprise_graph_child_finished'}
            llm_pool_call = event.get('llm_pool_call')
            pool_progress = isinstance(llm_pool_call, Mapping)
            model_request_pool = event.get('model_request_pool')
            model_progress = isinstance(model_request_pool, Mapping)
            context_usage = event.get('model_context_usage')
            context_progress = kind == 'model_context_usage' and isinstance(context_usage, Mapping)
            runtime_phase = event.get('runtime_phase')
            phase_progress = kind == 'runtime_phase' and isinstance(runtime_phase, Mapping)
            compaction_index = runtime_phase.get('compaction_index') if isinstance(runtime_phase, Mapping) else None
            resource_failure = event.get('resource_failure')
            if kind == 'resource_read_failed' and isinstance(resource_failure, Mapping):
                from .native_failure_origin import checked_failure_origin
                import re
                resource_failure = ({'resource_id': resource_failure['resource_id'],
                    'code': resource_failure['code'],
                    'failure_origin': checked_failure_origin(resource_failure.get('failure_origin'))}
                    if isinstance(resource_failure.get('resource_id'), str)
                    and re.fullmatch(r'resource_[a-f0-9]{32}', resource_failure['resource_id'])
                    and isinstance(resource_failure.get('code'), str)
                    and resource_failure.get('code') in {'historical_resource_unavailable',
                        'resource_read_failed', 'resource_identity_rejected'} else None)
            recovery = event.get('gateway_response_loss')
            gateway_response_loss = None
            if (kind == 'tool_execution_end' and event.get('is_error') is True
                    and is_gateway_event(event)
                    and isinstance(recovery, Mapping)
                    and recovery.get('business_response') == 'unavailable'
                    and recovery.get('automatic_retry') is False
                    and recovery.get('gateway_observed_status') in
                        ('ok', 'partial', 'unavailable', 'error', 'failed', 'cancelled', 'unknown')
                    and all(isinstance(recovery.get(key), str) and 0 < len(recovery[key]) <= 128
                            for key in ('instance_id', 'catalog_revision'))):
                gateway_response_loss = {key: recovery[key] for key in (
                    'instance_id', 'catalog_revision', 'business_response',
                    'gateway_observed_status', 'automatic_retry')}
            source_view = None
            if (kind == 'tool_execution_end' or kind == 'enterprise_graph_child_tool' and event.get('activity') == 'end'):
                if (is_gateway_event(event) and isinstance(tool_call_id, str)
                        and tool_call_id and event.get('is_error') is not True
                        and event.get('task_id', task_id) == task_id
                        and event.get('attempt_id', parent) == parent):
                    from .grid_source_topology import checked_source_view_request, GridSourceError
                    try:
                        candidate = event.get('source_view')
                        if isinstance(candidate, Mapping) and candidate.get('schema') == 'capstone-electrical-view-request/1':
                            from .grid_electrical_view import checked_electrical_descriptor
                            source_view = checked_electrical_descriptor(event.get('source_view'))
                        else:
                            source_view = checked_source_view_request(event.get('source_view'))
                    except (GridSourceError, ValueError):
                        pass  # Optional presentation metadata cannot block the task.
            gateway_accessed = (
                ((kind == 'tool_execution_end' or kind == 'enterprise_graph_child_tool' and event.get('activity') == 'end')
                 and is_gateway_event(event))
                or gateway_response_loss is not None
                or service_bus_calls is not None
                or child_service_bus_calls is not None
            )
            gateway_call_trace = None
            gateway_call_traces = None
            incomplete = gateway_accessed and event.get('gateway_trace_incomplete') is True
            if gateway_accessed and ('gateway_call_trace' in event or 'gateway_call_traces' in event):
                from .thread_gateway_calls import checked_gateway_call_trace
                if 'gateway_call_trace' in event:
                    try:
                        gateway_call_trace = checked_gateway_call_trace(event.get('gateway_call_trace'))
                    except ValueError:
                        gateway_call_trace = None
                        incomplete = True
                raw_list = event.get('gateway_call_traces')
                if isinstance(raw_list, list):
                    valid_list = []
                    incomplete |= len(raw_list) > 64
                    for item in raw_list[:64]:
                        try:
                            valid_list.append(checked_gateway_call_trace(item))
                        except ValueError:
                            incomplete = True
                            continue
                    if valid_list:
                        gateway_call_traces = valid_list
            action_proposal = None
            if 'action_proposal' in event:
                from .action_proposals import checked_action_proposal
                try:
                    action_proposal = checked_action_proposal(event.get('action_proposal'))
                except ValueError:
                    action_proposal = None
            self._emit(on_event, {'task_id': task_id, 'goal_id': goal['goal_id'],
                'native_type': 'investigation_checkpoint' if investigation_checkpoint is not None else 'model_request_pool' if model_progress else 'llm_pool_call' if pool_progress else kind if isinstance(kind, str) else 'unknown',
                **({'investigation_checkpoint': investigation_checkpoint} if investigation_checkpoint is not None else {}),
                **({'gateway_event_provenance': HOST_VERIFIED_GATEWAY_EVENT} if gateway_accessed else {}),
                **({'gateway_call_trace': gateway_call_trace} if gateway_call_trace is not None else {}),
                **({'gateway_call_traces': gateway_call_traces} if gateway_call_traces is not None else {}),
                **({'gateway_trace_incomplete': True} if incomplete else {}),
                **({'action_proposal': action_proposal} if action_proposal is not None else {}),
                **({'model_request_pool':dict(model_request_pool)} if model_progress else {}),
                **({'model_context_usage':dict(cast(Mapping, context_usage))} if context_progress else {}),
                **({'runtime_phase': {key: cast(Mapping, runtime_phase)[key] for key in
                    ('name', 'state', 'reason', 'elapsed_ms', 'will_retry', 'first_kept_entry_id', 'tokens_before')
                    if key in cast(Mapping, runtime_phase)}
                    | ({'compaction_index': compaction_index}
                       if type(compaction_index) is int and 0 < compaction_index <= 2**31-1 else {})}
                    if phase_progress else {}),
                **({'resource_failure': dict(resource_failure)}
                    if kind == 'resource_read_failed' and isinstance(resource_failure, Mapping) else {}),
                **({'llm_pool_call':dict(llm_pool_call)} if pool_progress else {}),
                **({'transport': {key: value[:64] for key in ('operation', 'transport_phase')
                    if isinstance((value := event.get(key)), str)}} if kind in {'transport_interrupted', 'transport_restored'} else {}),
                **({'tool_name': tool_name[:256]} if isinstance(tool_name, str) else {}),
                **({'tool_call_id': tool_call_id[:256]} if isinstance(tool_call_id, str) else {}),
                **({'task_progress': event['task_progress']} if isinstance(event.get('task_progress'), Mapping) else {}),
                **({'dispatch_receipt': dispatch_receipt} if dispatch_receipt is not None else {}),
                **({'tool_batch': tool_batch} if tool_batch is not None else {}),
                **({'skill_activity': event['skill_activity']} if isinstance(event.get('skill_activity'), Mapping)
                    and tool_name == 'agent_skill' and kind == 'tool_execution_end' else {}),
                **({'source_view': source_view} if source_view is not None else {}),
                **({'gateway_response_loss': gateway_response_loss} if gateway_response_loss is not None else {}),
                **({'research_cycle': {key: event[key] for key in
                    ('owner', 'attempt_id', 'action_id', 'checkpoint', 'progress') if key in event}}
                    if kind == 'enterprise_cycle_progress' else {}),
                **({'research_graph': {key: event[key] for key in
                    ('type', 'owner', 'attempt_id', 'task_id', 'action_id', 'checkpoint', 'graph', 'events', 'control')
                    if key in event}} if kind == 'enterprise_graph_progress' else {}),
                **({'research_graph_event': {key: event[key] for key in
                    ('type', 'owner', 'attempt_id', 'task_id', 'action_id', 'step_id', 'checkpoint',
                     'tool_call_id', 'tool_name', 'child_id', 'activity', 'tool_activity', 'is_error',
                     'execution_ms', 'execution_receipt', 'response_number', 'response_ms', 'tool_call_ids', 'tool_requests', 'response_text', 'stop_reason', 'usage', 'status', 'result_summary', 'model_responses', 'turns')
                    if key in event} | ({'service_bus_calls': child_service_bus_calls} if child_service_bus_calls is not None else {})} if research_graph_event else {}),
                **({'research_branch': {key: event[key] for key in ('type', 'subordinate', 'owner', 'attempt_id',
                    'parent_action_id', 'parent_step_id', 'parent_tool_call_id', 'child_id', 'title', 'questions',
                    'expected_outputs', 'checkpoint', 'status', 'result_summary', 'error', 'response_number', 'response_ms',
                    'activity', 'tool_activity', 'tool_name', 'tool_call_id', 'is_error') if key in event}} if research_branch else {}),
                **{key: event[key] for key in ('task_step', 'task_steps', 'task_step_id', 'task_step_number',
                    'step_tool_number', 'task_step_error', 'runtime_step_tracking') if key in event},
                **({'activity': {**{key: value[:limit] for key, limit in
                    (('operation', 241), ('input_excerpt', 4000), ('output_excerpt', 601), ('warning', 241))
                    if isinstance((value := cast(Mapping, event.get('activity') or {}).get(key)), str)},
                    **({'service_bus_calls':service_bus_calls} if service_bus_calls is not None else {}),
                    **({'execution_receipt': execution_receipt} if execution_receipt is not None else {})}}
                    if isinstance(event.get('activity'), Mapping) or execution_receipt is not None else {}),
                **({'is_error': event['is_error']} if type(event.get('is_error')) is bool else {})},
                visibility='public' if tool_batch is not None or dispatch_receipt is not None or public_tool or research_branch or research_graph_event or pool_progress or model_progress or phase_progress or context_progress or kind in {
                    'enterprise_cycle_progress', 'enterprise_graph_progress'} else 'diagnostic')
        self._active_task = task_id
        result: PiTaskResult | None = None
        try:
            manifests = resources.get('native_context', {}).get('resource_manifests', ())
            lazy = getattr(self._executor, 'execute_with_resource_references', None)
            if manifests and callable(lazy):
                if self._claim.resource_reader is None:
                    raise HarnessRuntimeConfigurationError('resource acquisition transport is unavailable')
                result = cast(PiTaskResult, lazy(request, control, native, self._claim.resource_reader, self._research_bridge))
            elif manifests:
                stage = getattr(self._executor, 'stage_resources', None)
                if not callable(stage) or self._claim.resource_reader is None:
                    raise HarnessRuntimeConfigurationError('resource acquisition transport is unavailable')
                stage_events = getattr(self._executor, 'stage_resources_with_events', None)
                if callable(stage_events):
                    stage_events(task_id, manifests, self._claim.resource_reader, control, native)
                else:
                    stage(task_id, manifests, self._claim.resource_reader, control)
            if manifests and callable(lazy):
                pass  # The ordinary task started with references; reads occur on demand.
            elif self._research_bridge is None:
                result = self._executor.execute(request, control, native)
            else:
                execute = getattr(self._executor, 'execute_with_research', None)
                if not callable(execute):
                    raise HarnessRuntimeConfigurationError('research control transport is unavailable')
                result = cast(PiTaskResult, execute(request, control, native, self._research_bridge))
            if result is None:
                raise HarnessRuntimeConfigurationError('task execution returned no result')
            result = PiTaskResult.from_document(result.to_document(), request)
            control.checkpoint()
        except BaseException as error:
            from .native_failure_origin import native_failure_origin
            transfers.close()
            cancelled = True
            retained_status = None
            try:
                retained = self._executor.cancel(task_id)
                if retained is not None:
                    retained = PiTaskResult.from_document(retained.to_document(), request)
                    retained_status = retained.status
                    self._publish_artifacts(retained, request, on_event)
            except Exception as cleanup_error:
                import logging
                logging.getLogger(__name__).warning('Child cancellation failed; exception_type=%s; origin=%s',
                    type(cleanup_error).__name__, native_failure_origin(cleanup_error))
                cancelled = False
                error.add_note('Child cancellation was not confirmed; task state is unknown')
            self._emit(on_event, {'task_id': task_id, 'goal_id': goal['goal_id'],
                'parent_attempt_id': parent, 'child_status': 'cancelled' if isinstance(error, InterruptedError) else 'failed',
                'cancellation_confirmed': cancelled, 'failure_code': child_failure_code(error),
                **({'retained_terminal_status': retained_status} if retained_status is not None else {}),
                'failure_origin': native_failure_origin(error),
                'unsettled_tools': [{'tool_call_id': call, 'tool_name': name,
                    'outcome': 'unknown'} for call, name in pending_tools.items()],
                **({'transport_failure': dict(error.diagnostic)}
                   if isinstance(error, (PiHTTPFailure, PiTransportTimeout)) else {}),
                **({'failure': {'code':'native_capacity_exceeded','phase':error.phase or 'execution',
                    'capacity':error.to_document()}} if isinstance(error, CapacityExceeded) else {}),
                'timeout_seconds': request.timeout_seconds})
            raise
        finally:
            transfers.close()
            self._active_task = None
            if steps.tracker.active is not None:
                from .harness import normalize_runtime_event
                on_event(normalize_runtime_event(steps.annotate(
                    {'type': 'runtime_action', 'phase': 'interrupted'}), runtime_mode=self.runtime_mode))
        self._general_results[goal['goal_id']] = result
        document = result.to_document()
        try:
            saved_files = self._publish_artifacts(result, request, on_event, control)
        except PartialArtifactDelivery as error:
            if (result.status != 'completed' or result.failure is not None
                    or getattr(self, '_goal_response_enabled', False)
                    or self._business_started or self._business_admissions):
                raise
            self._artifact_delivery_incomplete = True
            self._emit(on_event, {'task_id': task_id, 'goal_id': goal['goal_id'],
                'parent_attempt_id': parent, 'child_status': 'artifact_transfer_failed',
                'failure_code': 'native_artifact_persistence_failed',
                'failed_artifact_count': error.failed_count})
            return 'completed', (
                f'本轮执行已结束，{error.failed_count} 个生成文件未能保存。'
                '已保存的文件可在成果目录查看。请检查缺失文件后继续。')
        except Exception as error:
            from .native_failure_origin import native_failure_origin
            self._emit(on_event, {'failure_origin': native_failure_origin(error),
                'task_id': task_id, 'goal_id': goal['goal_id'],
                'parent_attempt_id': parent, 'child_status': 'failed',
                'failure_code': 'native_artifact_persistence_failed',
                'executor_status': result.status})
            raise
        self._emit(on_event, {'task_id': task_id, 'goal_id': goal['goal_id'],
            'parent_attempt_id': parent, 'child_status': result.status,
            **({'failure_code': result.failure['code'], 'failure_phase': result.failure['phase'],
                'failure': dict(result.to_document()['failure']),
                'timeout_seconds': request.timeout_seconds} if result.failure is not None else {}),
            'executor_identity': document['executor_identity'], 'usage': bounded_metadata(document['usage'])})
        if result.failure is not None:
            capacity=result.to_document()['failure'].get('capacity')
            if isinstance(capacity,dict) and capacity.get('mode')=='debug':
                raise CapacityExceeded(capacity['dimension'],capacity['actual'],capacity['limit'],
                                       capacity['phase'],mode='debug')
        # Separate receipts stay below the Thread event bound even when a
        # result has many sources.
        authority_result_refs: list[str] = []
        authority_evidence_refs: list[str] = []
        for kind in ('sources', 'artifacts'):
            for reference in document[kind]:
                metadata = reference['metadata']
                if (kind == 'sources' and reference['kind'] == GATEWAY_OPERATION_SOURCE
                        and result.status == 'completed'):
                    self._emit(on_event, {'goal_id': goal['goal_id'],
                        'gateway_operations': checked_gateway_operations(metadata)})
                    continue
                if (kind == 'sources' and reference['kind'] == AUTHORITY_REFERENCE_SOURCE
                        and result.status == 'completed'):
                    checked_refs = checked_authority_references(metadata)
                    for ref in checked_refs.get('result_refs') or ():
                        if isinstance(ref, str) and ref not in authority_result_refs:
                            authority_result_refs.append(ref)
                    for ref in checked_refs.get('evidence_refs') or ():
                        if isinstance(ref, str) and ref not in authority_evidence_refs:
                            authority_evidence_refs.append(ref)
                    self._emit(on_event, {'goal_id': goal['goal_id'], **checked_refs})
                    continue
                reference = {**reference, 'metadata': bounded_metadata(metadata),
                    'metadata_sha256': sha256(json.dumps(metadata, ensure_ascii=False,
                        sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
                self._emit(on_event, {'goal_id': goal['goal_id'], 'external_reference_kind': kind,
                                      'reference': reference})
        if result.failure is not None and result.failure.get('code') == 'native_product_delivery_incomplete':
            raise GoalReceiptPersistenceError('required report delivery was not confirmed')

        def delivered(text):
            final_text = text
            fulfillment_doc = result.fulfillment() if (recoverable and result.work_receipt is not None) else None
            if result.status == 'completed':
                from .product_delivery_gate import detect_table_delivery_claim, evaluate_table_delivery_gate
                claims_file = detect_table_delivery_claim(final_text)
                published_artifacts = list(getattr(self, '_published_terminal_artifacts', ()))
                verified_table_ids = set(getattr(self, '_verified_table_ids', ()))
                performed_write = write_tools_used or bool(published_artifacts)
                read_only_inspection = bool(read_tools_started - read_tools_failed) and not performed_write
                requires_table = self._requires_table_delivery(goal, performed_write=performed_write)
                reuse_refs = self._verified_prior_reuse_refs(
                    claims_file=claims_file,
                    performed_write=performed_write,
                    read_only_inspection=read_only_inspection,
                )
                gate = evaluate_table_delivery_gate(
                    requires_table_delivery=requires_table,
                    answer_text=final_text,
                    published_artifacts=published_artifacts,
                    verified_table_ids=verified_table_ids,
                    verified_prior_reuse_refs=reuse_refs,
                )
                existing_gate = getattr(self, 'product_delivery_gate', None)
                if not (
                    isinstance(existing_gate, Mapping)
                    and existing_gate.get('status') == 'limited'
                    and gate['status'] != 'limited'
                ):
                    self.product_delivery_gate = {
                        'status': gate['status'],
                        'limitation_code': gate['limitation_code'],
                        'limitation_message': gate['limitation_message'],
                        'requires_table_delivery': requires_table,
                        'claims_file_delivery': claims_file,
                        'verified_prior_reuse_refs': reuse_refs,
                    }
                if gate['status'] == 'limited':
                    notice = gate['limitation_message'] or gate['limitation_code']
                    if isinstance(notice, str) and notice and notice not in final_text:
                        prefix = '交付受限说明：' if re.search(r'[\u3400-\u9fff]', notice) else 'Delivery Limitation: '
                        final_text = f"{final_text.rstrip()}\n\n> **{prefix}**{notice}"
                        self.answer_view_bundle = None
                        self.answer_core_bundle = None
                    if isinstance(fulfillment_doc, Mapping) and fulfillment_doc.get('outcome') in ('complete', 'reported'):
                        fulfillment_doc = {
                            **dict(fulfillment_doc),
                            'outcome': 'limited',
                            'gap_count': max(1, int(fulfillment_doc.get('gap_count') or 0)),
                        }
                    on_event({
                        'event_type': 'validation_observation',
                        'runtime_mode': self.runtime_mode,
                        'visibility': 'diagnostic',
                        'payload': {
                            'stage': 'product_delivery_gate',
                            'status': 'limited',
                            'code': gate['limitation_code'],
                            'message': gate['limitation_message'],
                            'task_id': task_id,
                            'goal_id': goal['goal_id'],
                            'requires_table_delivery': requires_table,
                            'claims_file_delivery': claims_file,
                            'published_artifact_count': len(published_artifacts),
                            'verified_table_count': len(verified_table_ids),
                            'verified_prior_reuse_count': len(reuse_refs),
                        },
                    })
            if recoverable and result.work_receipt is not None:
                self.work_fulfillment = (final_text, fulfillment_doc)
                self.work_application = result.applied_instructions()
            return result.status, final_text

        if result.status == 'completed':
            from .answer_layout import resolve_answer_layout
            layout = resolve_answer_layout(result.answer, summary_max_chars=480)
            if layout is not None:
                if layout.repairs:
                    self._emit(on_event, {
                        'native_type': 'answer_json_repaired',
                        'schema': layout.view.get('schema'),
                        'repairs': list(layout.repairs),
                    })
                self._publish_report_artifacts(
                    result=result,
                    request=request,
                    document=document,
                    view=layout.view,
                    step_snapshots=collected_step_snapshots,
                    started_at_ms=started_at_ms,
                    duration_ms=max(0, int(time.time() * 1000) - started_at_ms),
                    evidence_refs=authority_evidence_refs,
                    result_refs=authority_result_refs,
                    on_event=on_event,
                    control=control,
                )
                self.answer_core_bundle = (layout.formal_markdown, layout.summary_markdown)
                self.answer_view_bundle = (layout.formal_markdown, layout.view)
                return delivered(layout.formal_markdown)
        if recoverable and result.status == 'completed':
            from .answer_layout import admit_native_answer
            from .answer_presentation import UNCONFIRMED, saved_file_reply
            bundle = admit_native_answer(result.answer, core=core_reply)
            if bundle is None:
                self._presentation_blocked = True
                self._emit(on_event, {'native_type': 'answer_presentation_invalid'})
                has_saved = any(
                    item.get('source_status') == 'completed'
                    and item.get('download_url') and item.get('size_bytes', 0) > 0
                    for item in saved_files
                )
                return 'blocked', (saved_file_reply(saved_files) if has_saved else UNCONFIRMED)
            if track_business_state:
                from .thread_work import checked_business_report
                try:
                    raw = json.loads(result.answer)
                except ValueError:
                    raw = None
                report = checked_business_report(raw.get('task_state_report')) if isinstance(raw, dict) else None
                if isinstance(raw, dict) and report is not None and isinstance(raw.get('answer'), str) and raw['answer'].strip() == bundle.answer:
                    self.task_state_report = (bundle.answer, report)
            if bundle.summary:
                self.answer_core_bundle = (bundle.answer, bundle.summary)
            return delivered(bundle.answer)
        return delivered(result.answer)

    def summarize_answer(self, answer):
        submission = self._resources.get('submission') or {}
        selection = submission.get('llm_selection')
        if not submission.get('_answer_core_summary') or not selection or getattr(self, '_goal_response_enabled', False):
            return None
        from .answer_core_summary import summarize_answer
        return summarize_answer(answer, selection)

    def bind_artifact_store(self, objects):
        self._artifact_store = objects

    def bind_instruction_service(self, service, claim):
        self._instruction_service = service
        self._instruction_claim = claim

    def _publish_artifacts(self, result, request, on_event, control=None):
        from .native_artifact_projection import project_native_artifacts
        if control is not None:
            # Model execution has returned. Persist its files under a separate
            # bounded transfer window; keep the same cancellation/lease callback.
            # Reuse the configured task timeout, without renewing model execution.
            control = NodeControl(control.check, time.monotonic() + request.timeout_seconds)
        artifacts = project_native_artifacts(self._claim, result, expected_parent_attempt_id=request.parent_attempt_id)
        self._publish_artifact_descriptors(artifacts, result.task_id, on_event, control)
        return artifacts if self._artifact_store is not None else ()

    def _publish_report_artifacts(
        self,
        *,
        result,
        request,
        document: dict,
        view: dict,
        step_snapshots: list[dict],
        started_at_ms: int,
        duration_ms: int,
        evidence_refs: list[str],
        result_refs: list[str],
        on_event,
        control=None,
    ):
        """Deterministically synthesize & publish dual-format (.html + .md) reports for complex runs; never block answer delivery."""
        if self._artifact_store is None:
            return
        try:
            from .native_artifact_projection import project_native_artifacts, publish_host_generated_artifact
            from .report_artifacts import synthesize_report_artifacts
            existing = project_native_artifacts(
                self._claim, result, expected_parent_attempt_id=request.parent_attempt_id
            )
            revision = None
            exec_id = document.get('executor_identity')
            if isinstance(exec_id, dict):
                revision = exec_id.get('source_revision') or exec_id.get('revision')
            _, generated = synthesize_report_artifacts(
                claim=self._claim,
                task_id=result.task_id,
                executor_identity=exec_id if isinstance(exec_id, dict) else {},
                view=view,
                instruction=str(getattr(self._claim, 'instruction', '') or ''),
                step_snapshots=step_snapshots,
                existing_artifacts=existing,
                started_at_ms=started_at_ms,
                duration_ms=duration_ms,
                revision=revision,
                evidence_refs=evidence_refs,
                result_refs=result_refs,
                parent_attempt_id=request.parent_attempt_id,
            )
            check = control.checkpoint if control is not None else (lambda: None)
            from .product_delivery_policy import admit_seal_event
            lock, published_keys = self._artifact_publish_state()
            for descriptor, data in generated:
                key = self._artifact_publish_key(descriptor)
                if key is not None:
                    is_terminal = descriptor.get('source_status') != 'running'
                    with lock:
                        already_published = key in published_keys
                    if admit_seal_event(is_terminal, already_published) == 'noop':
                        continue
                prefix = publish_host_generated_artifact(self._artifact_store, descriptor, data, check=check)
                published = {**descriptor, 'verified_prefix': prefix} if prefix is not None else descriptor
                on_event({
                    'event_type': 'native_artifact_published',
                    'runtime_mode': self.runtime_mode,
                    'visibility': 'public',
                    'payload': {'artifact': published},
                })
                if key is not None:
                    with lock:
                        published_keys.add(key)
        except Exception as error:
            import logging
            logging.getLogger(__name__).warning(
                'Deterministic report artifact publication skipped: %s: %s',
                type(error).__name__,
                error,
            )

    def _artifact_publish_state(self) -> tuple[threading.Lock, set[tuple[Any, ...]]]:
        lock = getattr(self, '_published_artifact_lock', None)
        if lock is None:
            lock = threading.Lock()
            self._published_artifact_lock = lock
        keys = getattr(self, '_published_artifact_keys', None)
        if keys is None:
            keys = set()
            self._published_artifact_keys = keys
        return lock, keys

    @staticmethod
    def _artifact_publish_key(artifact: Any) -> tuple[Any, ...] | None:
        if not isinstance(artifact, Mapping):
            return None
        source_status = artifact.get('source_status')
        if source_status == 'running':
            return (
                artifact.get('artifact_id'),
                artifact.get('sha256'),
                source_status,
                artifact.get('presentation_role'),
            )
        return (
            artifact.get('artifact_id'),
            artifact.get('sha256'),
            source_status,
        )

    def _incremental_artifact_transfers(self, on_event, control):
        from .incremental_artifact_transfers import IncrementalArtifactTransfers
        from .native_artifact_projection import publish_native_artifact
        from .product_delivery_policy import admit_seal_event
        lock, published_keys = self._artifact_publish_state()
        def transfer(artifact, check):
            def guard():
                check()
                control.checkpoint()
            guard()
            key = self._artifact_publish_key(artifact)
            is_terminal = isinstance(artifact, Mapping) and artifact.get('source_status') != 'running'
            if key is not None:
                with lock:
                    already_published = key in published_keys
                if admit_seal_event(is_terminal, already_published) == 'noop':
                    return
            if self._artifact_store is not None:
                prefix = publish_native_artifact(self._artifact_store, self._executor, artifact, check=guard)
                if prefix is not None:
                    artifact = {**artifact, 'verified_prefix': prefix}
            guard()
            if key is not None:
                with lock:
                    if admit_seal_event(is_terminal, key in published_keys) == 'noop':
                        return
            on_event({'event_type':'native_artifact_published', 'runtime_mode':self.runtime_mode,
                'visibility':'public', 'payload':{'artifact':artifact}})
            if key is not None:
                with lock:
                    published_keys.add(key)
        return IncrementalArtifactTransfers(transfer, maximum=limits.artifact_count)

    def _publish_captured_artifact(self, event, request, transfers):
        from .native_artifact_projection import project_native_artifact_capture
        artifacts = project_native_artifact_capture(self._claim, request, event)
        for artifact in artifacts:
            transfers.submit(artifact)

    def _publish_artifact_descriptors(self, artifacts, task_id, on_event, control=None):
        from .native_artifact_projection import publish_native_artifact
        from .pi_delegation import PiArtifactTransportUnavailable
        from .native_failure_origin import native_failure_origin
        from .product_delivery_policy import admit_seal_event

        lock, published_keys = self._artifact_publish_state()
        pending = list(artifacts)
        interrupted = False
        first_failure = None
        failed_count = 0
        delay = 0.1
        while pending:
            retry = []
            seen_in_pass: set[tuple[Any, ...]] = set()
            for artifact in pending:
                if control is not None:
                    control.checkpoint()
                key = self._artifact_publish_key(artifact)
                if key is not None:
                    is_terminal = artifact.get('source_status') != 'running'
                    with lock:
                        already_published = key in published_keys or key in seen_in_pass
                    if admit_seal_event(is_terminal, already_published) == 'noop':
                        continue
                    seen_in_pass.add(key)
                if self._artifact_store is not None:
                    try:
                        prefix = publish_native_artifact(
                            self._artifact_store, self._executor, artifact,
                            check=control.checkpoint if control is not None else lambda: None,
                        )
                        if prefix is not None:
                            artifact = {**artifact, 'verified_prefix': prefix}
                    except (InterruptedError, TimeoutError):
                        raise
                    except Exception as error:
                        if isinstance(error, CapacityExceeded) and error.mode == 'debug':
                            raise
                        if isinstance(error, PiArtifactTransportUnavailable) and control is not None:
                            retry.append(artifact)
                            continue
                        first_failure = first_failure or error
                        failed_count += 1
                        self._emit(on_event, {'task_id': task_id, 'artifact_id': artifact['artifact_id'],
                            'transport': {'operation': 'artifact_transfer'},
                            'child_status': 'artifact_transfer_failed',
                            'failure_origin': native_failure_origin(error)})
                        continue
                on_event({'event_type': 'native_artifact_published', 'runtime_mode': self.runtime_mode,
                          'visibility': 'public', 'payload': {'artifact': artifact}})
                self._record_published_terminal_artifact(artifact)
                if key is not None:
                    with lock:
                        published_keys.add(key)
            pending = retry
            if pending and control is not None:
                if not interrupted:
                    self._emit(on_event, {'task_id': task_id,
                        'transport': {'operation': 'artifact_transfer'},
                        'child_status': 'transport_interrupted'})
                interrupted = True
                until = time.monotonic() + delay
                while time.monotonic() < until:
                    control.checkpoint()
                    time.sleep(min(0.025, max(0, until - time.monotonic())))
                delay = min(2, delay * 2)
        if interrupted and first_failure is None:
            self._emit(on_event, {'task_id': task_id,
                'transport': {'operation': 'artifact_transfer'},
                'child_status': 'transport_restored'})
        if first_failure is not None:
            raise PartialArtifactDelivery(failed_count) from first_failure

    def _record_published_terminal_artifact(self, artifact: Mapping[str, Any]) -> None:
        if not isinstance(artifact, Mapping) or artifact.get('source_status') != 'completed':
            return
        from .product_delivery_policy import admit_publish_role
        published = getattr(self, '_published_terminal_artifacts', None)
        if published is None:
            published = []
            self._published_terminal_artifacts = published
        verified_ids = getattr(self, '_verified_table_ids', None)
        if verified_ids is None:
            verified_ids = set()
            self._verified_table_ids = verified_ids
        artifact_id = artifact.get('artifact_id')
        digest = artifact.get('sha256')
        existing = next(
            (
                item
                for item in published
                if item.get('artifact_id') == artifact_id and item.get('sha256') == digest
            ),
            None,
        )
        if existing is not None:
            recorded = existing
        else:
            recorded = dict(artifact)
            if recorded.get('presentation_role') == 'primary':
                has_primary_already = any(
                    item.get('presentation_role') == 'primary' for item in published
                )
                admitted_role = admit_publish_role(
                    declared=True,
                    scratch_path=False,
                    source_status='completed',
                    requested_role='primary',
                    has_primary_already=has_primary_already,
                )
                if admitted_role in {'none', 'reject'}:
                    recorded.pop('presentation_role', None)
                else:
                    recorded['presentation_role'] = admitted_role
            published.append(recorded)
        if recorded.get('presentation_role') != 'primary' or not isinstance(artifact_id, str) or not artifact_id:
            return
        from pathlib import PurePosixPath
        from .product_delivery_policy import TABLE_SUFFIXES
        file_name = str(recorded.get('file_name') or recorded.get('path') or '')
        if PurePosixPath(file_name.replace('\\', '/')).suffix.lower() not in TABLE_SUFFIXES:
            return
        if self._verify_published_table_artifact(recorded):
            verified_ids.add(artifact_id)

    def _verify_published_table_artifact(self, artifact: Mapping[str, Any]) -> bool:
        from contextlib import closing
        from .native_artifact_projection import _saved_artifact, artifact_object_key
        from .product_delivery_gate import verify_table_bytes_nonempty, verify_table_stream_nonempty
        file_name = str(artifact.get('file_name') or artifact.get('path') or '')
        expected_sha256 = str(artifact.get('sha256') or '')
        if self._artifact_store is not None:
            iter_bytes = getattr(self._artifact_store, 'iter_bytes', None)
            if callable(iter_bytes):
                try:
                    with closing(iter_bytes(artifact_object_key(artifact), chunk_size=64 * 1024)) as chunks:
                        return verify_table_stream_nonempty(
                            chunks,
                            file_name=file_name,
                            expected_sha256=expected_sha256,
                        )
                except Exception:
                    pass
            try:
                saved = _saved_artifact(self._artifact_store, artifact)
            except Exception:
                saved = None
            if isinstance(saved, (bytes, bytearray)):
                try:
                    return verify_table_bytes_nonempty(
                        bytes(saved),
                        file_name=file_name,
                        expected_sha256=expected_sha256,
                    )
                except Exception:
                    return False
            return False
        reader = getattr(self._executor, 'read_artifact', None) if self._executor is not None else None
        if callable(reader):
            try:
                data = reader(
                    artifact['task_id'],
                    artifact['host_artifact_id'],
                    expected_sha256=artifact['sha256'],
                    expected_size=artifact['size_bytes'],
                )
            except Exception:
                return False
            if isinstance(data, (bytes, bytearray)):
                try:
                    return verify_table_bytes_nonempty(
                        bytes(data),
                        file_name=file_name,
                        expected_sha256=expected_sha256,
                    )
                except Exception:
                    return False
        return False

    def _has_prior_primary_table_lineage(self) -> bool:
        service = getattr(self, '_instruction_service', None)
        claim = getattr(self, '_claim', None)
        if service is None or claim is None or getattr(claim, 'task_context', None) is None:
            return False
        work_id = claim.task_context.binding.work_id
        current_attempt_id = claim.attempt.attempt_id
        expected_logical_key = f'{work_id}:primary:table'
        try:
            from .thread_products import product_index
            cursor = None
            seen_cursors: set[str] = set()
            for _ in range(128):
                page = product_index(
                    service,
                    claim.thread_id,
                    cursor=cursor,
                    limit=32,
                    work_id=work_id,
                    current_only=True,
                )
                for entry in page.get('products', ()):
                    if not isinstance(entry, Mapping):
                        continue
                    ref = entry.get('ref')
                    lineage = entry.get('lineage')
                    if (
                        isinstance(ref, Mapping)
                        and ref.get('origin') == 'native_file'
                        and isinstance(lineage, Mapping)
                        and lineage.get('logical_key') == expected_logical_key
                        and (
                            ref.get('attempt_id') != current_attempt_id
                            or bool(lineage.get('supersedes_product_id'))
                        )
                    ):
                        return True
                next_cursor = page.get('next_cursor')
                if not page.get('has_more') or not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                    break
                seen_cursors.add(next_cursor)
                cursor = next_cursor
        except Exception:
            return False
        return False

    def _prior_completed_primary_table_artifact_ids(self) -> set[str] | None:
        """Return prior-attempt completed primary table artifact_ids from the ledger, or None if unbound."""
        service = getattr(self, '_instruction_service', None)
        claim = getattr(self, '_claim', None)
        if service is None or claim is None:
            return None
        from pathlib import PurePosixPath
        from .product_delivery_gate import _normalize_sha256
        from .product_delivery_policy import TABLE_SUFFIXES

        current_attempt_id = claim.attempt.attempt_id
        events: list[Any] = []
        try:
            from .thread_products import _native_artifact_events
            events = list(_native_artifact_events(service, claim.thread_id))
        except Exception:
            read_events = getattr(service, 'read_events', None)
            if not callable(read_events):
                return set()
            after = 0
            try:
                for _ in range(128):
                    page = read_events(claim.thread_id, after)
                    events.extend(page.events)
                    if not page.has_more or page.last_event_seq <= after:
                        break
                    after = page.last_event_seq
            except Exception:
                return set()

        prior_ids: set[str] = set()
        for ev in events:
            if getattr(ev, 'event_type', None) != 'native_artifact_published':
                continue
            if getattr(ev, 'visibility', 'public') != 'public':
                continue
            payload = getattr(ev, 'payload', None)
            if not isinstance(payload, Mapping):
                continue
            artifact = payload.get('artifact')
            if not isinstance(artifact, Mapping):
                continue
            attempt_id = getattr(ev, 'attempt_id', None) or artifact.get('attempt_id')
            if not isinstance(attempt_id, str) or not attempt_id.strip() or attempt_id == current_attempt_id:
                continue
            if artifact.get('source_status') != 'completed':
                continue
            if artifact.get('presentation_role') != 'primary':
                continue
            art_id = artifact.get('artifact_id')
            if not isinstance(art_id, str) or not art_id.strip():
                continue
            if _normalize_sha256(artifact.get('sha256')) is None:
                continue
            size_bytes = artifact.get('size_bytes')
            if type(size_bytes) is not int or size_bytes <= 0:
                continue
            file_name = str(artifact.get('file_name') or artifact.get('path') or '')
            if PurePosixPath(file_name.replace('\\', '/')).suffix.lower() not in TABLE_SUFFIXES:
                continue
            prior_ids.add(art_id.strip())
        return prior_ids

    def _host_read_receipt_artifacts(self) -> dict[str, str]:
        """Return `{artifact_id: sha256}` from host `historical_input_delivered` receipts in this attempt."""
        service = getattr(self, '_instruction_service', None)
        claim = getattr(self, '_claim', None)
        if service is None or claim is None:
            return {}
        read_events = getattr(service, 'read_events', None)
        if not callable(read_events):
            return {}
        current_attempt_id = claim.attempt.attempt_id
        delivered: dict[str, str] = {}
        after = 0
        try:
            for _ in range(32):
                page = read_events(claim.thread_id, after)
                for ev in page.events:
                    if ev.event_type != 'historical_input_delivered':
                        continue
                    if ev.attempt_id != current_attempt_id:
                        continue
                    payload = ev.payload if isinstance(ev.payload, Mapping) else {}
                    source = payload.get('source') if isinstance(payload.get('source'), Mapping) else {}
                    art_id = source.get('artifact_id')
                    digest = source.get('sha256')
                    if isinstance(art_id, str) and art_id.strip() and isinstance(digest, str):
                        delivered[art_id.strip()] = digest.strip().lower()
                if not page.has_more or page.last_event_seq <= after:
                    break
                after = page.last_event_seq
        except Exception:
            return {}
        return delivered

    def _explicit_table_delivery_requested(self, goal: Mapping[str, Any]) -> bool:
        from pathlib import PurePosixPath
        from .product_delivery_policy import TABLE_SUFFIXES

        submission = self._resources.get('submission') if isinstance(self._resources, Mapping) else None
        claim_submission = getattr(self._claim, 'submission', None)
        native_context = self._resources.get('native_context') if isinstance(self._resources, Mapping) else None
        sources = (
            submission if isinstance(submission, Mapping) else {},
            claim_submission if isinstance(claim_submission, Mapping) else {},
            native_context if isinstance(native_context, Mapping) else {},
            self._resources if isinstance(self._resources, Mapping) else {},
            goal if isinstance(goal, Mapping) else {},
        )
        for source in sources:
            if source.get('requires_table_delivery') is True:
                return True
            for key in ('expected_outputs', 'delivery_formats'):
                raw = source.get(key)
                if isinstance(raw, (list, tuple)):
                    for item in raw:
                        if not isinstance(item, str):
                            continue
                        cleaned = item.strip().lower()
                        if cleaned in {'csv', 'xlsx', '.csv', '.xlsx'} or PurePosixPath(cleaned).suffix in TABLE_SUFFIXES:
                            return True
        return False

    def _request_requires_table_delivery(self, goal: Mapping[str, Any], instruction: str) -> bool:
        if self._explicit_table_delivery_requested(goal):
            return True
        if self._has_prior_primary_table_lineage():
            return True
        if isinstance(instruction, str) and re.search(r'(?i)(?<![A-Za-z0-9_])\.?(?:csv|xlsx)(?![A-Za-z0-9_])', instruction):
            return True
        return False

    def _requires_table_delivery(self, goal: Mapping[str, Any], *, performed_write: bool) -> bool:
        if self._explicit_table_delivery_requested(goal):
            return True
        return performed_write and self._has_prior_primary_table_lineage()

    def _verified_prior_reuse_refs(
        self,
        *,
        claims_file: bool,
        performed_write: bool,
        read_only_inspection: bool = False,
    ) -> list[dict[str, Any]]:
        from pathlib import PurePosixPath
        from .product_delivery_gate import _is_valid_prior_reuse_ref, _normalize_sha256
        from .product_delivery_policy import TABLE_SUFFIXES

        refs: list[dict[str, Any]] = []
        seen_keys: set[tuple[str | None, str | None]] = set()
        current_attempt_id = self._claim.attempt.attempt_id if getattr(self, '_claim', None) is not None else None
        host_read_receipts: dict[str, str] | None = None

        def _append_ref(entry: dict[str, Any]) -> None:
            if not _is_valid_prior_reuse_ref(entry):
                return
            key = (entry.get('product_id'), entry.get('artifact_id'))
            if key not in seen_keys:
                seen_keys.add(key)
                refs.append(entry)

        def _admit_prior_primary_table(
            source_artifact: Mapping[str, Any],
            *,
            product_id: str | None,
            attempt_id: str | None,
            fallback_file_name: str = '',
        ) -> None:
            if not isinstance(source_artifact, Mapping):
                return
            if not isinstance(attempt_id, str) or not attempt_id.strip() or attempt_id == current_attempt_id:
                return
            if source_artifact.get('source_status') != 'completed':
                return
            if source_artifact.get('presentation_role') != 'primary':
                return
            artifact_id = source_artifact.get('artifact_id')
            if not isinstance(artifact_id, str) or not artifact_id.strip():
                return
            normalized_sha256 = _normalize_sha256(source_artifact.get('sha256'))
            if normalized_sha256 is None:
                return
            file_name = str(source_artifact.get('file_name') or source_artifact.get('path') or fallback_file_name or '')
            if PurePosixPath(file_name.replace('\\', '/')).suffix.lower() not in TABLE_SUFFIXES:
                return
            size_bytes = source_artifact.get('size_bytes')
            if type(size_bytes) is not int or size_bytes <= 0:
                return
            entry: dict[str, Any] = {
                'artifact_id': artifact_id.strip(),
                'attempt_id': attempt_id.strip(),
                'file_name': file_name,
                'sha256': normalized_sha256,
                'verified': True,
            }
            if isinstance(product_id, str) and product_id.strip():
                entry['product_id'] = product_id.strip()
            _append_ref(entry)

        prior_primary_table_ids: set[str] | None = None
        prior_primary_table_ids_loaded = False

        def _admit_explicit_reuse_ref(entry: dict[str, Any]) -> None:
            nonlocal prior_primary_table_ids, prior_primary_table_ids_loaded
            if not prior_primary_table_ids_loaded:
                prior_primary_table_ids = self._prior_completed_primary_table_artifact_ids()
                prior_primary_table_ids_loaded = True
            if prior_primary_table_ids is not None:
                if not prior_primary_table_ids:
                    return
                artifact_id_raw = entry.get('artifact_id')
                if artifact_id_raw is not None:
                    if not isinstance(artifact_id_raw, str) or artifact_id_raw.strip() not in prior_primary_table_ids:
                        return
            _append_ref(entry)

        for container in (
            self._resources.get('submission') if isinstance(self._resources, Mapping) else None,
            getattr(self._claim, 'submission', None),
        ):
            if not isinstance(container, Mapping):
                continue
            explicit_single = container.get('reuse_verified_product')
            if isinstance(explicit_single, Mapping) and explicit_single.get('verified') is True:
                _admit_explicit_reuse_ref(dict(explicit_single))
            explicit_list = container.get('verified_prior_reuse_refs')
            if isinstance(explicit_list, list):
                for item in explicit_list:
                    if isinstance(item, Mapping) and item.get('verified', True) is True:
                        _admit_explicit_reuse_ref({**dict(item), 'verified': True})
            if not claims_file and not performed_write:
                for material in container.get('_material_sources') or ():
                    if not isinstance(material, Mapping):
                        continue
                    source_product = material.get('source_product')
                    source_artifact = material.get('source_artifact')
                    if not isinstance(source_product, Mapping) or not isinstance(source_artifact, Mapping):
                        continue
                    ref = source_product.get('ref')
                    if not isinstance(ref, Mapping) or ref.get('origin') != 'native_file':
                        continue
                    _admit_prior_primary_table(
                        source_artifact,
                        product_id=ref.get('product_id') if isinstance(ref.get('product_id'), str) else None,
                        attempt_id=ref.get('attempt_id') if isinstance(ref.get('attempt_id'), str) else None,
                        fallback_file_name=str(material.get('file_name') or ''),
                    )
                continuation_items = container.get('_continuation_artifacts') or ()
                if continuation_items:
                    if host_read_receipts is None:
                        host_read_receipts = self._host_read_receipt_artifacts()
                    for source_artifact in continuation_items:
                        if not isinstance(source_artifact, Mapping):
                            continue
                        art_id = source_artifact.get('artifact_id')
                        if not isinstance(art_id, str) or not art_id.strip():
                            continue
                        clean_art_id = art_id.strip()
                        normalized_sha = _normalize_sha256(source_artifact.get('sha256'))
                        receipt_verified = (
                            normalized_sha is not None
                            and host_read_receipts.get(clean_art_id) == normalized_sha
                        )
                        inspection_verified = read_only_inspection and not host_read_receipts
                        if not (receipt_verified or inspection_verified):
                            continue
                        _admit_prior_primary_table(
                            source_artifact,
                            product_id=source_artifact.get('product_id')
                            if isinstance(source_artifact.get('product_id'), str)
                            else None,
                            attempt_id=source_artifact.get('attempt_id')
                            if isinstance(source_artifact.get('attempt_id'), str)
                            else None,
                        )
        return refs

    def _business_goal(self, goal, dependencies, control, on_event, heartbeat):
        plan = self._plan
        assert self._request is not None and self._decision is not None
        source = self._request.to_document()
        refs = set(goal['message_refs'])
        source['messages'] = [message for message in source['messages'] if message['message_id'] in refs]
        source['objects'] = [item for item in source['objects'] if item['object_id'] in goal['object_refs']
                             or item['object_id'] == self._claim.model_context_id]
        source['capabilities'] = [item for item in source['capabilities']
                                  if item['capability_id'] in goal['capability_refs']]
        source['instruction'] = goal.get('instruction_excerpt', source['instruction'])
        if 'context_selection' in source:
            available_objects = {item['object_id'] for item in source['objects']}
            source['context_selection'] = {key: [ref for ref in refs if ref in available_objects and
                (key == 'exclude_refs' or ref in goal['object_refs'])] for key, refs in source['context_selection'].items()}
        if not goal.get('uses_selected_skill'):
            source.pop('selected_skill', None)
        request = IntentRequest.from_document(source)
        decision = self._decision.to_document()
        decision['goals'] = [{**goal, 'depends_on': []}]
        checked = IntentDecision.from_document(decision, request)
        resources = dict(self._resources)
        observations = tuple(self._general_results[identity] for identity in dependencies
                             if identity in self._general_results)
        resources['external_observations'] = observations
        resources['resolved_goal_dependencies'] = tuple(dependencies)
        resources['business_goal_dependencies'] = tuple(self._business_dependencies[identity]
            for identity in dependencies if identity in self._business_dependencies)
        executor = self._resources.get('general_executor')
        resources['delegation_parent_attempt_id'] = (executor['original_attempt_id']
            if executor else self._claim.attempt.attempt_id)
        resources.pop('general_executor', None)
        # Only historical resources named by this business goal are prepared.
        visible = {message['attempt_id'] for message in source['messages']}
        resources['prior_results'] = [item for item in resources.get('prior_results', ())
                                      if item['attempt_id'] in visible]
        scoped = replace(self._claim, instruction=source['instruction'],
            prior_results=tuple(ref for ref in self._claim.prior_results if ref.attempt_id in visible),
            turn_plan=replace(plan, intent_request=request, intent_decision=checked,
                              intent_resources=resources))
        admitted_dependencies = business_dependencies_for_claim(scoped)
        events = [event for item in admitted_dependencies for event in item['tool_receipts']]
        result_refs = [ref for item in admitted_dependencies for ref in item['admission']['result_refs']]
        evidence_refs = [ref for item in admitted_dependencies for ref in item['admission']['evidence_refs']]

        lightweight = self._claim.model_context is None

        def emit(event):
            control.checkpoint()
            payload = event.get('payload', {})
            if event.get('event_type') == 'tool_completed':
                events.append(payload)
            for key, collection in (('result_refs', result_refs), ('evidence_refs', evidence_refs)):
                collection.extend(ref for ref in payload.get(key, ()) if isinstance(ref, str))
            if lightweight:
                return
            try:
                on_event(event)
            except Exception as error:
                raise GoalReceiptPersistenceError('business event could not be saved') from error
        control.checkpoint()
        try:
            runtime = self._business(scoped)
        except Exception as error:
            blocked = _domain_runtime_block(self._claim, error)
            if lightweight:
                receipt = '电网计算这回没有交到 Domain Pack。报告仍由通用执行器继续写。'
                on_event({'event_type': 'tool_completed', 'runtime_mode': self.runtime_mode,
                          'visibility': 'public', 'payload': {
                              'tool_name': 'domain_pack', 'goal_id': goal['goal_id'],
                              'is_error': True, 'output_excerpt': receipt[:4000]}})
                self._business_answers[goal['goal_id']] = receipt
                return 'completed', receipt
            if blocked is not None:
                return 'blocked', blocked
            raise
        self._active = runtime
        self._business_started.add(goal['goal_id'])
        try:
            runtime.start()
            answer = runtime.prompt(scoped.instruction, on_event=emit,
                correlation_id=self._claim.attempt.attempt_id, on_heartbeat=heartbeat)
            control.checkpoint()
            admit = getattr(runtime, 'admit_attempt', None)
            try:
                admitted = None if not callable(admit) else admit(scoped, answer,
                    tuple(dict.fromkeys(result_refs)), tuple(dict.fromkeys(evidence_refs)), tuple(events))
            except Exception as error:
                raise BusinessAdmissionError('business answer admission failed') from error
            if (not isinstance(admitted, AdmittedAttemptAnswer) or
                not set(admitted.result_refs).issubset(result_refs) or
                not set(admitted.evidence_refs).issubset(evidence_refs) or
                not (admitted.mode == 'authority_backed' or
                     (admitted.mode == 'offline_information' and admitted.assurance == 'deterministic_information'
                      and 'current_model_observation_verified' in admitted.diagnostic_codes))):
                raise BusinessAdmissionError('business answer admission failed')
            self._business_admissions.append(admitted)
            self._business_answers[goal['goal_id']] = admitted.answer
            if lightweight:
                on_event({'event_type': 'tool_completed', 'runtime_mode': self.runtime_mode,
                          'visibility': 'public', 'payload': {
                              'tool_name': 'domain_pack', 'goal_id': goal['goal_id'],
                              'result_refs': list(admitted.result_refs),
                              'evidence_refs': list(admitted.evidence_refs),
                              'output_excerpt': admitted.answer[:4000]}})
            self._business_dependencies[goal['goal_id']] = AdmittedBusinessGoalDependency(
                self._claim.attempt.attempt_id, goal['goal_id'], business_scope_id(self._claim),
                tuple(goal['capability_refs']), admitted, tuple(events))
            self._capture_network_projection(runtime, scoped, admitted, events)
            return 'completed', admitted.answer
        except Exception as error:
            blocked = _domain_runtime_block(self._claim, error)
            if blocked is not None:
                return 'blocked', blocked
            raise
        finally:
            from .runtime_cleanup import run_runtime_cleanup
            try:
                run_runtime_cleanup(runtime.stop, operation='business_runtime_stop')
            finally:
                self._active = None

    def prompt(self, question, *, on_event, correlation_id=None, on_heartbeat=None):
        del question, correlation_id
        self.answer_core_bundle = None
        self.work_fulfillment = None
        self.work_application = None
        self._published_terminal_artifacts = []
        self._verified_table_ids = set()
        self.product_delivery_gate = None
        if self._resources.get('assemble_domain_report'):
            from .domain_node_report import assemble_domain_report
            node = str(self._resources.get('node_text') or '')
            parent = str(self._resources.get('parent_text') or '')
            if self._executor is not None and self._request is not None and self._decision is not None:
                document = self._request.to_document()
                general_goals = [item for item in self._decision.to_document()['goals']
                                 if item['operation'] not in BUSINESS_OPERATIONS]
                goal = dict(general_goals[0] if general_goals else {
                    'goal_id': 'report', 'operation': 'answer', 'message_refs': []})
                goal['instruction_excerpt'] = document['instruction']
                goal['depends_on'] = ['domain-node']
                self._business_answers['domain-node'] = node[:8000]
                heartbeat = on_heartbeat or (lambda: None)
                control = NodeControl(heartbeat, time.monotonic() + limits.delegation_task_seconds)
                try:
                    status, written = self._general_task(goal, ['domain-node'], control, on_event)
                except (BusinessAdmissionError, GoalReceiptPersistenceError, HarnessRuntimeConfigurationError):
                    raise
                except Exception:
                    status, written = 'failed', ''
                if status == 'completed' and written:
                    parent = written
            return assemble_domain_report(
                parent, node,
                parent_title=str(self._resources.get('report_parent_title') or '任务说明'),
                node_title=str(self._resources.get('report_node_title') or '领域计算'))
        heartbeat = on_heartbeat or (lambda: None)
        frozen = self._resources
        general = frozen['resources']['general_executor'] if self._direct else frozen.get('general_executor')
        timeout = limits.delegation_task_seconds if general is None else general['timeout_seconds']
        control = NodeControl(heartbeat, time.monotonic() + timeout)
        instruction_service = getattr(self, '_instruction_service', None)
        if instruction_service is not None:
            claim = self._instruction_claim
            mission_operation = None
            if (claim.submission or {}).get('_mission') is not None:
                from .control_host import configure_control
                mission_host = configure_control(instruction_service)
                def apply_mission_operation(name, args, operation_id):
                    receipt = mission_host.mission_operation(claim, name, args, operation_id=operation_id)
                    if not isinstance(receipt, dict):
                        raise ValueError('Mission operation did not return a receipt')
                    return receipt
                mission_operation = apply_mission_operation
            control = NodeControl(heartbeat, control.deadline,
                instructions=lambda: instruction_service.peek_instructions(claim),
                reserve_instruction=lambda identity: instruction_service.reserve_instruction(claim, identity),
                acknowledge_instruction=lambda identity: instruction_service.acknowledge_instruction(claim, identity),
                mission_operation=mission_operation)
        goals: list[dict] = ([dict(goal_id='direct', operation='answer', depends_on=[], missing_requirements=[])]
            if self._direct else cast(IntentDecision, self._decision).to_document()['goals'])
        if self._direct and frozen.get('decision', {}).get('clarification_required') is True:
            self._statuses['direct'] = 'blocked'
            return self._bounded_reply([frozen['decision']['clarification']], {0}, on_event)
        answers, prior = [], []
        protected: set[int] = set()
        for goal in goals:
            control.checkpoint()
            identity = goal['goal_id']
            dependencies = goal.get('depends_on', list(prior))
            prior.append(identity)
            if self._resources.get('domain_node_only') and goal['operation'] not in BUSINESS_OPERATIONS:
                self._statuses[identity] = 'skipped'
                self._emit(on_event, {'goal_id': identity, 'goal_status': 'skipped',
                                      'operation': goal['operation']})
                continue
            if self._resources.get('defer_domain_goals'):
                if goal['operation'] in BUSINESS_OPERATIONS and not goal['missing_requirements']:
                    self._statuses[identity] = 'deferred'
                    self._emit(on_event, {'goal_id': identity, 'goal_status': 'deferred',
                                          'operation': goal['operation']})
                    continue
                if goal['operation'] not in BUSINESS_OPERATIONS and goal['operation'] != 'catalog_lookup':
                    self._statuses[identity] = 'skipped'
                    self._emit(on_event, {'goal_id': identity, 'goal_status': 'skipped',
                                          'operation': goal['operation']})
                    continue
            unversioned = (self._request is not None and goal['operation'] not in BUSINESS_OPERATIONS
                           and goal['operation'] != 'catalog_lookup'
                           and unversioned_object_refs(self._request, goal))
            if goal['missing_requirements'] or unversioned or any(
                self._statuses.get(ref) != 'completed' for ref in dependencies
            ):
                label = 'Business task' if goal['operation'] in BUSINESS_OPERATIONS else 'General task'
                answer = f"{label} was not executed: prerequisites are not complete."
                requirements = [item for item in goal.get('missing_requirements', ()) if isinstance(item, str) and item]
                if requirements:
                    answer = answer + '\n' + '\n'.join(requirements)
                status = 'blocked'
            else:
                try:
                    if goal['operation'] in BUSINESS_OPERATIONS:
                        status, answer = self._business_goal(goal, dependencies, control, on_event, heartbeat)
                    elif goal['operation'] == 'catalog_lookup':
                        from .catalog_answer import complete_catalog_answer
                        answer = complete_catalog_answer('', '', self._claim.application_catalog,
                                                         full_catalog_requested=True)
                        status = 'completed' if answer is not None else 'capability_unavailable'
                        answer = answer or 'The application catalog is unavailable.'
                    else:
                        carried = [item for item in self._business_answers
                                   if self._statuses.get(item) == 'completed' and item not in dependencies]
                        status, answer = self._general_task(goal, [*dependencies, *carried], control, on_event)
                except (BusinessAdmissionError, GoalReceiptPersistenceError, HarnessRuntimeConfigurationError):
                    raise
                except Exception as error:
                    if isinstance(error,CapacityExceeded) and error.mode=='debug':
                        raise
                    control.checkpoint()  # Parent cancellation and deadline stay fatal.
                    from .native_failure_origin import native_failure_origin
                    self._emit(on_event, {'goal_id': identity, 'goal_status': 'failed',
                        'operation': goal['operation'], 'failure_code': child_failure_code(error),
                        'failure_origin': native_failure_origin(error)})
                    status, answer = 'failed', 'A task failed. Its result is unavailable.'
            self._statuses[identity] = status
            if self._plan.source == 'native_conversation' and status not in {'completed', 'blocked'}:
                raise NativeConversationIncomplete('native conversation did not complete')
            self._emit(on_event, {'goal_id': identity, 'goal_status': status,
                                  'operation': goal['operation']})
            if status == 'failed':
                answer = 'A task failed. Its result is unavailable.'
            if len(goals) > 1 and status == 'completed':
                label = 'Business result' if goal['operation'] in BUSINESS_OPERATIONS else 'General result (external observation)'
                answer = f'{label}:\n{answer}'
            if goal['operation'] in BUSINESS_OPERATIONS or status != 'completed':
                protected.add(len(answers))
            answers.append(answer or 'A task requires clarification.')
        family = self._resources.get('domain_node_family')
        if self._resources.get('defer_domain_goals') and isinstance(family, str) and any(
                status == 'deferred' for status in self._statuses.values()):
            parent = '\n\n'.join(item for item in answers if item).strip()
            self.pending_domain_handoff = {'implementation_family': family, 'role': 'node',
                                           'parent_text': parent, 'node_text': ''}
            return parent
        if self._resources.get('domain_node_only'):
            node = '\n\n'.join(item for item in answers if item).strip() or '领域计算没有形成回执。'
            self.pending_domain_handoff = {
                'implementation_family': 'native', 'role': 'report',
                'parent_text': str(self._resources.get('parent_text') or ''), 'node_text': node}
            return node
        if not any(status == 'completed' for status in self._statuses.values()):
            clarification = None if self._decision is None else self._decision.to_document()['clarification']
            if clarification:
                return self._bounded_reply([clarification], {0}, on_event)
        return self._bounded_reply(answers, protected, on_event)

    def _bounded_reply(self, answers: list[str], protected: set[int], on_event) -> str:
        admission = self.admit_attempt(self._claim, 'Pending response.', (), (), ())

        def fits(text):
            payload = terminal_payload_for_admission(admission, answer=text)
            return len(text) <= limits.delegation_answer_chars and len(json.dumps(payload, ensure_ascii=False,
                allow_nan=False, sort_keys=True).encode()) <= limits.delegation_reply_bytes

        full = '\n\n'.join(answers)
        observe_capacity('delegation_answer_chars', len(full), 'delegation_reply')
        observe_capacity('delegation_reply_bytes', len(json.dumps(
            terminal_payload_for_admission(admission, answer=full), ensure_ascii=False,
            allow_nan=False, sort_keys=True).encode()), 'delegation_reply')
        if fits(full):
            return full
        pieces = [answer if ordinal in protected else '' for ordinal, answer in enumerate(answers)]

        def render():
            return '\n\n'.join(piece for piece in pieces if piece) + SHORTENED_NOTICE

        if not fits(render()):
            # If professional text itself exceeds the public payload budget,
            # retain its full admitted receipt before making a visible excerpt.
            for dependency in self._business_dependencies.values():
                document = dependency.to_document()
                serialized = json.dumps(document, ensure_ascii=False, allow_nan=False, sort_keys=True)
                digest = sha256(serialized.encode()).hexdigest()
                chunks = [serialized[index:index + 4096] for index in range(0, len(serialized), 4096)]
                for ordinal, chunk in enumerate(chunks):
                    self._emit(on_event, {'business_answer_receipt': digest,
                        'goal_id': document['goal_id'], 'chunk_index': ordinal,
                        'chunk_count': len(chunks), 'content': chunk})
            pieces = [''] * len(answers)
        if not fits(render()):
            # Never discard admitted references or result projections to make
            # room. An impossible metadata envelope is an admission failure.
            raise BusinessAdmissionError('admitted metadata exceeds the parent payload budget')
        for ordinal in [*sorted(protected), *(index for index in range(len(answers)) if index not in protected)]:
            if pieces[ordinal]:
                continue
            low, high = 0, len(answers[ordinal])
            while low < high:
                middle = (low + high + 1) // 2
                pieces[ordinal] = answers[ordinal][:middle]
                if fits(render()):
                    low = middle
                else:
                    high = middle - 1
            pieces[ordinal] = answers[ordinal][:low]
        return render()

    def admit_attempt(self, claim, answer, result_refs, evidence_refs, tool_events):
        del claim, tool_events
        if getattr(self, '_artifact_delivery_incomplete', False):
            return AdmittedAttemptAnswer(answer, 'limited', 'limited',
                diagnostic_codes=('native_artifact_persistence_failed',))
        if self._resources.get('assemble_domain_report'):
            return AdmittedAttemptAnswer(answer, 'limited', 'limited', diagnostic_codes=('domain_node_reported',))
        gate = getattr(self, 'product_delivery_gate', None)
        gate_limited_code = (
            str(gate.get('limitation_code') or 'missing_required_primary_table')
            if isinstance(gate, Mapping) and gate.get('status') == 'limited'
            else None
        )

        def _apply_pd6_limit(admitted: AdmittedAttemptAnswer) -> AdmittedAttemptAnswer:
            if gate_limited_code is None:
                return admitted
            codes = tuple(dict.fromkeys([*admitted.diagnostic_codes, gate_limited_code]))
            return AdmittedAttemptAnswer(
                admitted.answer,
                'limited',
                'limited',
                admitted.result_refs,
                admitted.evidence_refs,
                codes,
                admitted.result_projections,
                admitted.authority_references,
            )
        from .structural_context import AUTHORITY_REFERENCE_SOURCE, checked_authority_references
        native_receipts = [
            checked_authority_references(source['metadata'])
            for result in self._general_results.values() if result.status == 'completed'
            for source in result.to_document()['sources']
            if source['kind'] == AUTHORITY_REFERENCE_SOURCE
        ]
        if self._business_admissions or native_receipts:
            refs = tuple(dict.fromkeys([
                *(ref for item in self._business_admissions for ref in item.result_refs),
                *(ref for item in native_receipts for ref in item['result_refs']),
            ]))
            evidence = tuple(dict.fromkeys([
                *(ref for item in self._business_admissions for ref in item.evidence_refs),
                *(ref for item in native_receipts for ref in item['evidence_refs']),
            ]))
            mode, assurance = ('authority_backed', 'lineage_verified') if evidence else ('offline_information', 'deterministic_information')
            if refs and not evidence:
                mode, assurance = 'limited', 'limited'
            extra_codes: list[str] = []
            admitted_refs = set(refs) | set(evidence)
            if any(ref not in admitted_refs for ref in _INLINE_SHA_REF.findall(answer)):
                mode, assurance = 'limited', 'limited'
                extra_codes.append('unadmitted_inline_reference')
            if not self._business_admissions and any(
                source['kind'] != AUTHORITY_REFERENCE_SOURCE
                for result in self._general_results.values() if result.status == 'completed'
                for source in result.to_document()['sources']
            ):
                mode, assurance = 'limited', 'limited'
                extra_codes.append('mixed_general_and_authority_execution')
            codes = tuple(dict.fromkeys([
                *(code for item in self._business_admissions for code in item.diagnostic_codes),
                *extra_codes,
            ]))
            projections: dict[str, Mapping[str, object]] = {}
            for admitted in self._business_admissions:
                for item in admitted.result_projections:
                    identity = item.get('result_id')
                    if not isinstance(identity, str) or not identity:
                        raise BusinessAdmissionError('admitted result projection identity is invalid')
                    if identity in projections and projections[identity] != item:
                        raise BusinessAdmissionError('admitted result projections conflict')
                    projections[identity] = item
            unique_receipts = {json.dumps(item, sort_keys=True): item for item in native_receipts}
            return _apply_pd6_limit(AdmittedAttemptAnswer(answer, mode, assurance, refs, evidence, codes,
                tuple(projections.values()), tuple(unique_receipts.values())))
        if self._business_started or result_refs or evidence_refs:
            raise BusinessAdmissionError('professional execution has no admitted result')
        from .harness import AdmittedPartialGoalAnswer
        business = [] if self._decision is None else [goal['goal_id'] for goal in self._decision.to_document()['goals']
                                           if goal['operation'] in BUSINESS_OPERATIONS]
        if business:
            completed = tuple(identity for identity, result in self._general_results.items() if result.status == 'completed')
            pending = tuple(identity for identity in business if self._statuses.get(identity) != 'completed')
            if completed and pending:
                codes = tuple(dict.fromkeys(['business_goals_not_executed', *([gate_limited_code] if gate_limited_code else [])]))
                return AdmittedPartialGoalAnswer(answer, 'limited', 'limited',
                    diagnostic_codes=codes,
                    completed_general_goal_ids=completed, unexecuted_business_goal_ids=pending)
            codes = tuple(dict.fromkeys(['business_goals_not_executed', *([gate_limited_code] if gate_limited_code else [])]))
            return AdmittedAttemptAnswer(answer, 'limited', 'limited',
                diagnostic_codes=codes)
        if any(status != 'completed' for status in self._statuses.values()):
            return _apply_pd6_limit(AdmittedAttemptAnswer(answer, 'limited', 'limited'))
        return _apply_pd6_limit(AdmittedAttemptAnswer(answer, 'offline_information', 'general_knowledge'))


class PartialArtifactDelivery(Exception):
    """Some generated files failed to persist; published siblings remain available."""

    def __init__(self, failed_count):
        super().__init__('generated files could not be saved')
        self.failed_count = failed_count


class BusinessAdmissionError(ValueError):
    """Professional admission failure must never become general output."""


class NativeConversationIncomplete(RuntimeError):
    """Signals that a native conversation child run ended without completing."""


class GoalReceiptPersistenceError(RuntimeError):
    """Required receipt persistence failure remains fatal for the Attempt."""


def bounded_metadata(metadata: Mapping) -> dict:
    """Keep receipt projections small; the executor retains the full result."""
    result = {}
    for key, value in list(metadata.items())[:32]:
        if isinstance(value, str):
            result[key] = value[:256]
        elif value is None or type(value) in {bool, int, float}:
            result[key] = value
    return result
