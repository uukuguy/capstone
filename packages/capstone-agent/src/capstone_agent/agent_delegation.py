"""Public Agent delegation service. Control never writes execution ledger rows."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import re

from .thread_protocol import ThreadSnapshot, RunSnapshot
from .thread_service import ThreadNotFound
from .workspace_scope import workspace_name as normalize_workspace_name

REGISTERED_AGENTS = frozenset({'capstone'})


class DelegationConflict(ValueError):
    pass


class DelegationRevoked(ValueError):
    pass


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _request(value):
    fields = {'schema', 'delegation_id', 'operation_id', 'goal_id', 'goal_revision',
              'task_id', 'task_revision', 'generation', 'agent_id', 'binding', 'requested_control',
              'objective', 'delivery_requirements', 'mode', 'max_attempts', 'deadline_at', 'context_products'}
    v2 = isinstance(value, dict) and value.get('schema') == 'capstone-agent-delegation/2'
    if v2:
        fields |= {'equipment', 'restrictions', 'mission_origin'}
    if (not isinstance(value, dict) or not fields <= set(value)
            or set(value) - fields - {'control_revision', 'required_products', 'required_reference_sources'} - (
                {'context_authority_sources', 'context_gateway_sources', 'placement'} if v2 else set())
            or value['schema'] not in {'capstone-agent-delegation/1', 'capstone-agent-delegation/2'}):
        raise ValueError('invalid Agent delegation contract')
    if v2:
        from capstone_control.mission import references
        from .mission_origin import checked_origin
        references(value['equipment'])
        references(value['restrictions'])
        checked_origin(value['mission_origin'])
        if value.get('placement', 'child') not in ('child', 'origin') or (
                value.get('placement') == 'origin' and value['mode'] != 'goal'):
            raise ValueError('Mission origin placement requires Goal mode')
        from capstone_control.contracts import authority_source
        for field in ('context_authority_sources', 'context_gateway_sources'):
            sources = value.get(field, [])
            if not isinstance(sources, list) or len(sources) > 64:
                raise ValueError('invalid delegation receipt sources')
            for source in sources:
                authority_source(source)
    for key in ['delegation_id', 'operation_id', 'goal_id', 'task_id', 'agent_id']:
        if not isinstance(value[key], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', value[key]):
            raise ValueError('invalid delegation identity')
    for key in ['goal_revision', 'task_revision', 'generation', 'max_attempts']:
        if type(value[key]) is not int or value[key] < 1:
            raise ValueError('invalid delegation version or budget')
    if (value['agent_id'] not in REGISTERED_AGENTS or not isinstance(value['mode'], str) or value['mode'] not in {'single', 'goal'}
            or value['mode'] == 'single' and value['max_attempts'] != 1):
        raise ValueError('unregistered Agent or execution mode')
    if not isinstance(value['objective'], str) or not value['objective'].strip() or len(value['objective']) > 16384:
        raise ValueError('invalid delegation objective')
    if (not isinstance(value['delivery_requirements'], list) or not value['delivery_requirements']
            or len(value['delivery_requirements']) > 64
            or any(not isinstance(item, str) or not item.strip() or len(item) > 16384 for item in value['delivery_requirements'])):
        raise ValueError('invalid delivery requirements')
    if not isinstance(value['deadline_at'], str):
        raise ValueError('explicit UTC deadline required')
    deadline = datetime.fromisoformat(value['deadline_at'])
    if deadline.utcoffset() != timedelta(0):
        raise ValueError('explicit UTC deadline required')
    if not isinstance(value['context_products'], list) or len(value['context_products']) > 64:
        raise ValueError('invalid delegation context')
    # Binding and control are server state, not part of the immutable request.
    return deepcopy({key: item for key, item in value.items() if key not in {'binding', 'requested_control', 'control_revision'}})


def read_saved_attempt_delivery(threads, binding, attempt_id, *, start_command=None,
                                expected='attempt_completed'):
    """Read the exact Attempt's saved answer and completed product descriptors."""
    after, artifacts, terminal, authoritative, gateway, sequence = 0, {}, None, False, False, 0
    original_start = False
    phase = None
    for _ in range(128):
        page = threads.read_attempt_records(binding['thread_id'], attempt_id, after=after, limit=128)
        for event in page['events']:
            if (event['event_type'] == 'command_accepted' and event['visibility'] == 'public'
                    and event['payload'].get('command_id') == start_command
                    and event['payload'].get('work_id') == binding['work_id']):
                original_start = True
            if event['event_type'] == 'runtime_event' and event['payload'].get('gateway_operations'):
                gateway = True
            if event['event_type'] == 'native_artifact_published' and event['visibility'] == 'public':
                item = event['payload']['artifact']
                if item['work_id'] == binding['work_id'] and item.get('source_status') == 'completed':
                    artifacts[item['file_name']] = item
            if event['visibility'] == 'public' and event['event_type'] in {
                    'attempt_completed', 'attempt_failed', 'attempt_cancelled', 'attempt_interrupted'}:
                phase = event['event_type'].removeprefix('attempt_')
                sequence = event['event_seq']
            if (event['event_type'] == expected and event['visibility'] == 'public'
                    and str(event['payload'].get('answer', '')).strip()):
                terminal = event['event_id']
                sequence = event['event_seq']
                authoritative = bool(event['payload'].get('authority_references'))
        if not page['has_more']:
            break
        if page['next_after'] <= after:
            raise ValueError('Agent observation cursor did not advance')
        after = page['next_after']
    else:
        raise ValueError('Agent observation exceeds bounded page budget')
    return terminal, list(artifacts.values()), sequence, original_start, authoritative, gateway, phase


def goal_delivery_products(threads, binding, work, final_products, *, paused_review=False):
    """Include admitted products from earlier steps of the current Goal plan."""
    plan = work.get('goal_plan') or {}
    mode = work.get('goal_mode') or {}
    if (plan.get('objective_revision') != mode.get('objective_revision')
            or plan.get('generation') != mode.get('generation')):
        return final_products
    refs = set(plan.get('review_refs', ()))
    refs.update(ref for criterion in plan.get('criteria', ()) for ref in criterion['refs'])
    prior = {}
    for attempt_id in sorted(ref for ref in refs if ref.startswith('attempt_')):
        if attempt_id == work['latest_attempt_id'] and not paused_review:
            continue
        try:
            answer, artifacts, sequence, _, _, _, phase = read_saved_attempt_delivery(threads, binding, attempt_id)
        except ThreadNotFound:
            # A legacy product alias can share the prefix of an Attempt ID.
            continue
        if phase == 'completed' and answer is not None:
            for item in artifacts:
                name = item['file_name']
                selected = item['artifact_id'] in refs or (not paused_review and name in refs)
                if selected and (name not in prior or sequence > prior[name][0]):
                    prior[name] = (sequence, item)
    products = {name: item for name, (_, item) in prior.items()}
    products.update({item['file_name']: item for item in final_products})
    return list(products.values())


def delegation_state(work):
    goal = work.get('goal_mode')
    if goal:
        # Planning, a queued next step, and saved-step review all have an
        # automatic owner. They do not require user input.
        if goal['state'] == 'ready' or (goal['state'] == 'waiting' and goal.get('reason') == 'goal_review_pending'):
            return 'running'
        if goal['state'] == 'paused' and goal.get('reason') in {
                'attempt_failed', 'attempt_interrupted', 'attempt_budget_exhausted',
                'deadline_elapsed', 'goal_planning_failed'}:
            return 'failed'
        return goal['state']
    return {'ready': 'waiting', 'queued': 'running', 'blocked': 'waiting',
            'interrupted': 'unknown'}.get(work['status'], work['status'])


class AgentDelegations:
    def __init__(self, threads, registry, *, wake=None):
        self.threads, self.registry, self.wake = threads, registry, wake

    def _reserve(self, workspace, delegation):
        workspace = normalize_workspace_name(workspace)
        request = _request(delegation)
        digest = _digest(request)
        def reserve(current):
            if current is None:
                token = _digest([workspace, request['operation_id']])[:32]
                thread = request['mission_origin']['thread_id'] if request.get('placement') == 'origin' else 'thr_' + token
                current = {'request': request, 'digest': digest, 'thread_id': thread,
                           'binding': None, 'control': None, 'control_receipts': {}}
            elif current['digest'] != digest:
                raise DelegationConflict('delegation operation content conflict')
            return current, current
        return self.registry.transact(workspace, request['operation_id'], reserve)

    def _command(self, thread, work, kind, name, payload=None, *, gateway_publication=None):
        token = _digest([thread, name])[:32]
        command = {'schema': 'capstone-command/2', 'command_id': 'cmd_' + token,
            'idempotency_key': 'delegation_' + token, 'thread_id': thread, 'kind': kind,
            'target': {'kind': 'work', 'id': 'new' if work is None else work['work_id'],
                       'expected_revision': 0 if work is None else work['revision']},
            'payload': {} if payload is None else payload}
        if gateway_publication is None:
            submit = getattr(self.threads, 'submit_goal_continuation', self.threads.submit_command)
            receipt = submit(command)
        else:
            receipt = self.threads.submit_gateway_command(command, gateway_publication)
        if receipt is None or receipt.status != 'accepted':
            raise DelegationConflict('Agent command admission unavailable')
        return receipt

    def delegate(self, workspace, delegation):
        workspace = normalize_workspace_name(workspace)
        self._reserve(workspace, delegation)
        def admit(current):
            if current['control'] is not None:
                raise DelegationRevoked('delegation was revoked before admission')
            if current['binding'] is not None:
                return current, current['binding']
            request, thread = current['request'], current['thread_id']
            in_origin = request.get('placement') == 'origin'
            command_prefix = request['operation_id'] + ':' if in_origin else ''
            selection = None
            equipment_binding_revision = None
            source_binding = None
            invocation = None
            if request['schema'] == 'capstone-agent-delegation/2':
                from .mission_equipment import resolve_admission
                selection, equipment_binding_revision, source_binding, invocation = resolve_admission(self.threads, workspace, request['mission_origin'],
                    request['equipment'], request['restrictions'])
            if datetime.fromisoformat(request['deadline_at']) <= datetime.now(timezone.utc):
                raise DelegationRevoked('delegation deadline expired')
            try:
                self.threads.require_workspace(thread, workspace)
            except ThreadNotFound:
                if in_origin:
                    raise
                try:
                    self.threads.create_thread(ThreadSnapshot(thread, RunSnapshot('run_' + thread[4:], 'open'),
                        None, None, None, 0, 0, minimum_protocol_version=2,
                        session_type='enterprise-research'), workspace_name=workspace)
                except ValueError:
                    self.threads.require_workspace(thread, workspace)
            snapshot = self.threads.snapshot(thread)
            if in_origin and (snapshot.current_attempt is not None or snapshot.active_model_context is not None
                              or self.threads.is_archived(thread)):
                raise DelegationConflict('Mission origin is unavailable for Goal admission')
            if source_binding is not None and not in_origin and not snapshot.works:
                self.threads.select_thread_gateway(thread, source_binding)
            if in_origin or not snapshot.works:
                text = request['objective'] + '\n\n交付要求：\n' + '\n'.join(request['delivery_requirements'])
                if request.get('required_products'):
                    text += '\n必须保存的成果文件：' + json.dumps(request['required_products'], ensure_ascii=False)
                    text += ('\n只有达到原指令要求的文件才能使用这些必需成果名称。'
                             '发现源材料不可用或无法生成成果时，在答复中说明实际缺口。'
                             '可另存有用的诊断或部分成果，但不要用必需成果名称保存说明、占位文件或替代内容。')
                if request.get('required_reference_sources'):
                    text += '\n必须交付已注册工具签发的引用回执：' + json.dumps(request['required_reference_sources'])
                receipt = self._command(thread, None, 'work_message', command_prefix + 'create-work', {'text': text})
                work_id = (receipt.target or {}).get('id')
            else:
                work_id = snapshot.works[0]['work_id']

            def read_work():
                return next(item for item in self.threads.snapshot(thread).to_document()['works']
                            if item['work_id'] == work_id)

            work = read_work()
            if selection is not None:
                from .mission_equipment import bind_work
                bind_work(self.threads, workspace, thread, work['work_id'], selection,
                    binding_revision=equipment_binding_revision, invocation=invocation, origin_goal=in_origin)
                work = read_work()
            if request['context_products']:
                from .delegation_resources import grant_resources
                grant_resources(self.threads, workspace, thread, work['work_id'],
                                request['delegation_id'], request['context_products'])
            if request['schema'] == 'capstone-agent-delegation/2':
                from .delegation_authority import grant_authority_sources
                grant_authority_sources(self.threads, workspace, thread, work['work_id'],
                    request['delegation_id'], request.get('context_authority_sources', []),
                    request['mission_origin'], gateway_sources=request.get('context_gateway_sources', []))
            upload_refs = [ref for ref in request.get('equipment', []) if ref['kind'] == 'resource']
            if upload_refs:
                from .delegation_resources import grant_mission_uploads
                grant_mission_uploads(self.threads, workspace, thread, work['work_id'],
                    request['delegation_id'], request['mission_origin'], upload_refs)
            if work['latest_attempt_id'] is None and 'goal_mode' not in work and work['start_available']:
                if request['mode'] == 'goal':
                    self._command(thread, work, 'start_goal', command_prefix + 'start',
                        {'objective': work['goal'], 'max_attempts': request['max_attempts'],
                         'deadline_at': request['deadline_at']})
                else:
                    self._command(thread, work, 'start_work', 'start')
            admitted = read_work()
            if in_origin and 'goal_mode' not in admitted:
                raise DelegationConflict('Mission origin Goal has not started')
            binding = {'thread_id': thread, 'work_id': work['work_id']}
            current['binding'] = binding
            current['work_goal_revision'] = admitted['goal_revision']
            current['work_goal_digest'] = _digest(admitted['goal'])
            return current, binding
        binding = self.registry.transact(workspace, delegation['operation_id'], admit)
        if self.wake is not None:
            self.wake(binding['thread_id'])
        return binding

    def _bound(self, workspace, delegation):
        current = self.registry.read(workspace, delegation['operation_id'])
        if current['digest'] != _digest(_request(delegation)):
            raise DelegationConflict('delegation operation content conflict')
        binding = current['binding']
        if binding is None or delegation['binding'] != binding:
            raise DelegationConflict('delegation execution binding mismatch')
        self.threads.require_workspace(binding['thread_id'], workspace)
        return current, binding

    def observe(self, workspace, delegation):
        observation = self.observe_for_reconciliation(workspace, delegation)
        observation.pop('recovered', None)
        return observation

    def observe_for_reconciliation(self, workspace, delegation):
        workspace = normalize_workspace_name(workspace)
        current, binding = self._bound(workspace, delegation)
        snapshot = self.threads.snapshot(binding['thread_id'])
        sequence = snapshot.last_event_seq + len(current['control_receipts'])
        work = next(w for w in snapshot.works if w['work_id'] == binding['work_id'])
        active = snapshot.current_attempt is not None and snapshot.current_attempt.attempt_id == work['latest_attempt_id']
        if current['control'] is not None and not active:
            return {'sequence': sequence,
                    'state': 'cancelled' if current['control'] == 'cancel' else 'paused',
                    'summary': 'execution stopped', 'delivery': None}
        if (work['goal_revision'] != current.get('work_goal_revision') or
                _digest(work['goal']) != current.get('work_goal_digest')):
            return {'sequence': sequence, 'state': 'unknown',
                    'summary': '委托目标已在执行侧修改，请在长期目标中核对。', 'delivery': None}
        status = work.get('goal_mode', {}).get('state', work['status'])
        state = delegation_state(work)
        delivery = None
        recovered = False
        can_recover = (status == 'interrupted' and delegation['schema'] == 'capstone-agent-delegation/2'
                       and delegation['mode'] == 'single' and not work.get('cancel_requested'))
        if state == 'completed' or can_recover:
            partial = (delegation['mode'] == 'goal'
                       and work.get('goal_mode', {}).get('reason') == 'partial_delivery'
                       and bool((work.get('goal_plan') or {}).get('closure_summary')))
            # Match the original idempotent start even for older delegations.
            start_command = 'cmd_' + _digest([binding['thread_id'], 'start'])[:32]
            expected = 'attempt_delivery_recovered' if can_recover else 'attempt_completed'
            terminal, artifacts, terminal_seq, original_start, authoritative, gateway, _ = read_saved_attempt_delivery(
                self.threads, binding, work['latest_attempt_id'], start_command=start_command, expected=expected)
            if terminal is None and partial:
                terminal, artifacts, terminal_seq, _, _, _, _ = read_saved_attempt_delivery(
                    self.threads, binding, work['latest_attempt_id'], expected='attempt_failed')
                authoritative = gateway = False
            sequence = max(sequence, terminal_seq + len(current['control_receipts']))
            if can_recover and (terminal is None or not original_start):
                return {'sequence': sequence, 'state': state, 'summary': state, 'delivery': None}
            if terminal is None:
                raise ValueError('completed Work has no persisted answer')
            recovered = can_recover
            state = 'completed'
            if delegation['mode'] == 'goal':
                artifacts = goal_delivery_products(self.threads, binding, work, artifacts)
            delivery = {'answer_ref': terminal, 'products': artifacts, 'status': 'completed'}
            if work.get('goal_mode', {}).get('reason') == 'partial_delivery':
                delivery['outcome'] = 'partial'
            if not recovered and authoritative and (delegation['schema'] == 'capstone-agent-delegation/2'
                                  or 'authority_source' in delegation.get('required_reference_sources', ())):
                delivery['authority_source'] = {**binding, 'attempt_id': work['latest_attempt_id'], 'answer_ref': terminal}
            if not recovered and gateway and (delegation['schema'] == 'capstone-agent-delegation/2'
                            or 'gateway_source' in delegation.get('required_reference_sources', ())):
                delivery['gateway_source'] = {**binding, 'attempt_id': work['latest_attempt_id'], 'answer_ref': terminal}
        summary = work.get('goal_mode', {}).get('reason') or work.get('blocked_reason') or state
        if state == 'paused' and summary == 'goal_review_input_required':
            summary = (work.get('goal_step_review') or {}).get('waiting_reason') or summary
        if state in {'paused', 'waiting'} and current.get('resume_limit'):
            summary = current['resume_limit']
        reviewed = (goal_delivery_products(self.threads, binding, work, [], paused_review=True)
                    if state == 'paused' and delegation['schema'] == 'capstone-agent-delegation/2' else [])
        return {'sequence': sequence, 'state': state, 'summary': summary,
                **({'review_products': reviewed} if reviewed else {}),
                'delivery': delivery, **({'recovered': True} if recovered else {})}

    def control(self, workspace, delegation, kind, operation_id):
        workspace = normalize_workspace_name(workspace)
        if not isinstance(kind, str) or kind not in {'cancel', 'pause', 'resume'}:
            raise ValueError('unsupported delegation control')
        if not isinstance(operation_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', operation_id):
            raise ValueError('invalid control operation identity')
        self._reserve(workspace, delegation)
        def revoke(current):
            old = current['control_receipts'].get(operation_id)
            if old is not None:
                if old != kind:
                    raise DelegationConflict('control operation content conflict')
                return current, current
            if kind == 'resume' and (current['control'] == 'cancel' or current['binding'] is None
                                     or current['request']['mode'] != 'goal'):
                raise DelegationRevoked('delegation cannot resume')
            current['control'] = None if kind == 'resume' else kind
            current.pop('resume_limit', None)
            current['control_receipts'][operation_id] = kind
            binding = current['binding']
            if binding is not None:
                snapshot = self.threads.snapshot(binding['thread_id'])
                work = next(w for w in snapshot.works if w['work_id'] == binding['work_id'])
                goal = work.get('goal_mode')
                if kind == 'resume':
                    if goal is None or goal['state'] not in {'paused', 'waiting', 'running', 'ready'}:
                        raise DelegationRevoked('Agent goal cannot resume')
                    if goal['state'] in {'paused', 'waiting'}:
                        publication = None
                        if datetime.fromisoformat(goal['deadline_at']) <= datetime.now(timezone.utc):
                            current['resume_limit'] = '子 Goal 的执行期限已到，请核对剩余工作并调整计划。'
                        elif goal['attempts_admitted'] >= goal['max_attempts']:
                            current['resume_limit'] = (
                                f"子 Goal 已用完 {goal['max_attempts']} 次 Instruction 配额。"
                                "请核对已保存的输入和产物，调整剩余任务的执行安排。")
                        elif work.get('mission_equipment') is not None:
                            from .mission_equipment import origin_binding, registry_revision
                            try:
                                equipment_binding, _ = origin_binding(
                                    self.threads, workspace, {'thread_id': binding['thread_id']}, refresh=True)
                            except ValueError:
                                equipment_binding = {}
                            if (work.get('mission_equipment_binding_revision')
                                    != registry_revision(equipment_binding)):
                                current['resume_limit'] = (
                                    '子 Goal 的工具注册版本已变化。已保存的成果可继续查阅。'
                                    '请核对可用工具，再派发剩余工作。')
                            else:
                                publication = equipment_binding['capability']['data_gateway']
                        if not current.get('resume_limit'):
                            self._command(binding['thread_id'], work, 'resume_goal', operation_id,
                                          gateway_publication=publication)
                elif goal and goal['state'] not in {'completed', 'cancelled', 'failed'}:
                    self._command(binding['thread_id'], work, kind + '_goal', operation_id)
                elif (snapshot.current_attempt is not None and
                      snapshot.current_attempt.attempt_id == work['latest_attempt_id'] and not work.get('cancel_requested')):
                    self._command(binding['thread_id'], work, 'cancel_work', operation_id)
            return current, current
        current = self.registry.transact(workspace, delegation['operation_id'], revoke)
        if kind == 'resume' and self.wake is not None:
            self.wake(current['binding']['thread_id'])
        if current['binding'] is None:
            return {'sequence': 1, 'state': 'cancelled' if kind == 'cancel' else 'paused',
                    'summary': 'revoked before admission', 'delivery': None}
        observation = self.observe(workspace, {**delegation, 'binding': current['binding']})
        if kind == 'resume' and current.get('resume_limit') and observation['state'] in {'paused', 'waiting'}:
            observation['resume_limited'] = True
        return observation
