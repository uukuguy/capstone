"""Host transitions for a Thread's instructions. No I/O, model or tool selection."""
from hashlib import sha256

from capability_agent.runtime.work_graph import digest

from .session_verification import _check, _ordered_updates, verify_application


def command_gate(snapshot, command, archived):
    """Only control of a running owner is legal until the Thread has execution capacity."""
    if archived:
        return 'thread_archived'
    if snapshot.run.state != 'open':
        return 'run_not_open'
    if command['run_id'] is not None and command['run_id'] != snapshot.run.run_id:
        return 'run_mismatch'
    if snapshot.current_attempt is not None and command['kind'] not in {
            'cancel_work', 'pause_goal', 'cancel_goal', 'revise_goal_objective',
            'queue_instruction', 'withdraw_instruction', 'inspect_work'}:
        return 'attempt_in_progress'
    return None


def close_transport(work, attempt_id):
    """Close only the current transport. Already sent input is never implicitly retried."""
    for item in work.get('instruction_queue', ()):
        if item['attempt_id'] != attempt_id:
            continue
        if item['state'] == 'delivering':
            item['state'] = 'delivery_unknown'
        elif (item['state'] == 'pending' and item.get('mode') == 'interrupt'
              and work.get('cancel_requested')):
            item['state'] = 'withdrawn'


def select_successor(before, terminal, attempt_id, phase, terminal_payload, organizer_active, recovered_work_id):
    """Return (work, instruction, explicit interrupt) without allocating an Attempt."""
    if terminal.current_attempt is not None:
        return None
    source = before.current_attempt
    if recovered_work_id is None:
        if source is None or source.attempt_id != attempt_id:
            return None
    elif source is not None:
        return None
    outcome = terminal_payload or {}
    settled_failure = (phase == 'failed' and terminal_payload is not None
                       and (outcome.get('outcome') or {}).get('execution_state') not in {
                           'unknown', 'delivery_recovery_pending'}
                       and outcome.get('error_code') not in {
                           'native_execution_outcome_unknown', 'native_process_cleanup_unconfirmed',
                           'native_result_retention_expired'})
    for work in before.works:
        if (work.get('latest_attempt_id') != attempt_id or not work.get('conversation_mode')
                or work.get('cancel_requested') or 'goal_mode' in work
                or recovered_work_id is not None and recovered_work_id != work['work_id']):
            continue
        pending = [item for item in work.get('instruction_queue', ())
                   if item['attempt_id'] == attempt_id and item['state'] == 'pending']
        for item in pending:
            if item.get('mode') == 'interrupt' and recovered_work_id is None:
                return work['work_id'], item, True
        if (pending and not organizer_active and (phase == 'completed' or settled_failure)
                and pending[0].get('mode') != 'interrupt'):
            return work['work_id'], pending[0], False
    return None


def apply_committed(work, attempt_id, receipt):
    """Reconcile a lost acknowledgement only against its own committed native instruction."""
    task = "pi-" + sha256((attempt_id + "\0conversation").encode()).hexdigest()
    _check(work.get("latest_attempt_id") == attempt_id and work["status"] == "completed"
           and isinstance(receipt, dict)
           and set(receipt) == {"attempt_id", "task_id", "through", "revision", "updates"}
           and receipt["attempt_id"] == attempt_id and receipt["task_id"] == task
           and isinstance(receipt["updates"], list))
    queued = {item["id"]: item for item in _ordered_updates(work, attempt_id)}
    applied = []
    confirmed = set()
    for row in receipt["updates"]:
        _check(isinstance(row, dict) and set(row) == {"id", "content", "revision", "through"}
               and isinstance(row["id"], str) and row["id"] in queued)
        item = queued[row["id"]]
        _check(item["state"] in {"admitted", "delivery_unknown"}
               and digest([item["id"], item["text"]]) == row["content"])
        confirmed.add(row["id"])
        applied.append({k: row[k] for k in ("id", "revision", "through")})
    if confirmed:
        work = {**work, "instruction_queue": [
            {**item, "state": "admitted"} if item["id"] in confirmed else item
            for item in work["instruction_queue"]]}
    application = dict(schema="instruction-application/1", revision=receipt["revision"],
                       through=receipt["through"], updates=applied)
    verify_application(work, attempt_id, application)
    return work, application


def history_inputs(attempt_id, terminal_work, admitted):
    """Use the committed order after lost transport acknowledgements, without duplicate user turns."""
    if not isinstance(terminal_work, dict):
        return admitted
    state = terminal_work.get("task_state") or {}
    if "instruction_application" not in state or state.get("revision_ref") != attempt_id:
        return admitted
    verify_application(terminal_work, attempt_id, state["instruction_application"])
    return [dict(instruction_id=item["id"], text=item["text"], state="admitted")
            for item in _ordered_updates(terminal_work, attempt_id) if item["state"] == "admitted"]


def read_progress(snapshot, command, *, archived):
    """One visible observation, with no Attempt, queue edit or model activation."""
    from dataclasses import replace
    from .session_verification import verify_progress

    rejection = command_gate(snapshot, command, archived)
    target = command["target"]
    work = next((w for w in snapshot.works if w["work_id"] == target["id"]), None)
    text = command["payload"].get("text")
    if rejection:
        return snapshot, rejection, None
    if (set(command["payload"]) != {"text"} or not isinstance(text, str) or not text.strip()
            or len(text) > 512 or any(ord(c) < 32 and c not in "\t\n" for c in text)):
        return snapshot, "invalid_work_query", None
    if work is None:
        return snapshot, "work_not_found", None
    if target["expected_revision"] != work["revision"]:
        return snapshot, "revision_conflict", None
    current = snapshot.current_attempt
    attempt = work.get("latest_attempt_id")
    phase = current.phase if current and current.attempt_id == attempt else work["status"]
    state = work.get("task_state") or {}
    settled = state.get("revision_ref") == attempt and phase == "completed" and attempt is not None
    queue = work.get("instruction_queue", ())
    counts = {"pending": 0, "delivering": 0, "delivery_unknown": 0}
    for item in queue:
        if item["state"] in counts:
            counts[item["state"]] += 1
    progress = dict(schema="work-progress/1", command_id=command["command_id"], work_id=work["work_id"],
                    revision=work["revision"], through=snapshot.last_event_seq, text=text, phase=phase,
                    source_attempt_id=attempt, queue=counts,
                    fulfillment=state.get("fulfillment") if settled else None)
    after = replace(snapshot, last_event_seq=snapshot.last_event_seq + 1)
    verify_progress(snapshot, command, after, progress)
    return after, None, dict(progress, answer=progress_text(progress))


def progress_text(progress):
    """Use application state only. An accepted instruction has no execution proof."""
    phase = progress["phase"]
    message = {
        "ready": "任务已保存，尚未开始执行。", "queued": "任务已排队，等待执行。",
        "accepted": "任务已接收，等待执行。", "running": "任务正在执行，尚未提交最终答复。",
        "waiting": "任务正在等待后续输入或结果。", "committing": "正在保存结果，尚未确认交付。",
        "blocked": "任务暂时受阻，已保存的工作仍可查看。", "completed": "执行已结束，可在本会话查看答复。",
        "cancelled": "任务已取消。已保存的工作仍可查看。", "interrupted": "执行已中断，可核对已保存的进度后继续。",
        "failed": "本次执行失败。可查看本会话中的失败说明和已保存成果。",
    }[phase]
    fulfillment = progress["fulfillment"]
    if fulfillment:
        message += {
            "complete": "已登记的要求已完成。",
            "reported": "已提供答复，尚未核实是否覆盖全部要求。",
            "limited": "部分要求或结果仍未核实。",
            "needs_input": "请先回答上一次提出的问题。",
        }[fulfillment["outcome"]]
    counts = progress["queue"]
    if pending := counts["pending"] + counts["delivering"]:
        message += f"还有 {pending} 条补充指令等待确认。"
    if unknown := counts["delivery_unknown"]:
        message += f"另有 {unknown} 条指令的送达情况需要核对。"
    return message
