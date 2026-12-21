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
            'queue_instruction', 'withdraw_instruction'}:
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
