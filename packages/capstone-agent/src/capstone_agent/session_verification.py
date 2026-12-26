"""Independent safety checks at the session ledger boundary.

Check a proposed before/after pair. Do not call the scheduler or select a successor.
"""
from .thread_protocol import ThreadProtocolError


def _check(condition):
    if not condition:
        raise ThreadProtocolError("instruction application does not match the current work")


def _positive(value):
    return type(value) is int and value > 0


def _ordered_updates(work, attempt_id):
    return [item for item in work.get("instruction_queue", ())
            if item["attempt_id"] == attempt_id and item.get("mode") is None]


def verify_application(work, attempt_id, application):
    """Recheck the public control fields independently on admission and snapshot read."""
    _check(isinstance(application, dict)
           and set(application) == {"schema", "revision", "through", "updates"}
           and application["schema"] == "instruction-application/1"
           and _positive(application["revision"]) and _positive(application["through"])
           and application["through"] > 1 and isinstance(application["updates"], list))
    admitted = [row["id"] for row in _ordered_updates(work, attempt_id) if row["state"] == "admitted"]
    _check(len(admitted) == len(application["updates"]))
    through = 1
    for index, (identity, update) in enumerate(zip(admitted, application["updates"], strict=True), 1):
        _check(isinstance(update, dict) and set(update) == {"id", "revision", "through"}
               and update["id"] == identity and _positive(update["revision"])
               and update["revision"] == application["revision"] + index
               and _positive(update["through"]) and through < update["through"] < application["through"])
        through = update["through"]


def _invariant(condition, message):
    if not condition:
        raise ThreadProtocolError(message)


def verify_command(before, command, decision):
    """A rejected command has no effects. An accepted one writes only its named scope."""
    after, rejection, work = decision
    if rejection is not None:
        _invariant(before == after and work is None, "rejected command changed the session")
        return
    target = command["target"]
    old = {w["work_id"]: w for w in before.works}
    current = {w["work_id"]: w for w in after.works}
    key = work["work_id"]
    _invariant(before.thread_id == after.thread_id == command.get("thread_id", before.thread_id)
               and before.run == after.run and before.current_attempt == after.current_attempt
               and len(after.works) == len(current) and key in current and work == current[key],
               "command changed the session owner")
    _invariant([w for w in before.works if w["work_id"] != key]
               == [w for w in after.works if w["work_id"] != key],
               "command changed an unrelated work")
    revision = target["expected_revision"]
    if target["id"] == "new":
        _invariant(key not in old and revision == 0 and work["revision"] == 1,
                   "command did not create a new work")
    else:
        _invariant(key in old and key == target["id"] and old[key]["revision"] == revision
                   and work["revision"] == revision + 1, "command changed a different revision")
    if (command["kind"] == "send_message" and key in old and old[key].get("conversation_mode")
            and old[key]["status"] in {"cancelled", "failed", "interrupted"}):
        _invariant(work["messages"] == [command["payload"]["text"]]
                   and work["consumed_message_count"] == 0 and not work.get("context_product_refs"),
                   "new instruction inherited unfinished input")
    if command["kind"] in {"queue_instruction", "withdraw_instruction"}:
        prior = old[key]
        _invariant({**prior, "revision": revision + 1, "instruction_queue": work["instruction_queue"]} == work,
                   "queue command changed execution")
        queue = prior.get("instruction_queue", [])
        result = work["instruction_queue"]
        if command["kind"] == "queue_instruction":
            row = result[-1]
            _invariant(result[:-1] == queue and row["state"] == "pending"
                       and row["id"] == command["command_id"] and row["text"] == command["payload"]["text"]
                       and row["sequence"] == (queue[-1]["sequence"] + 1 if queue else 1)
                       and not any(item["id"] == row["id"] for item in queue)
                       and before.current_attempt is not None
                       and row["attempt_id"] == prior["latest_attempt_id"] == before.current_attempt.attempt_id,
                       "queued instruction lost its identity")
        else:
            identity = command["payload"]["instruction_id"]
            verify_transport(queue, result, identity, None, "withdraw")


def verify_transport(queue, result, identity, attempt, event):
    """Only an eligible queue row may move. Delivery and admission are separate facts."""
    allowed = {"reserve": ({"pending"}, "delivering"),
               "acknowledge": ({"delivering"}, "admitted"),
               "withdraw": ({"pending", "withdrawn"}, "withdrawn")}
    prior_states, state = allowed[event]
    entries = [row for row in queue if row["id"] == identity]
    _invariant(len(entries) == 1 and entries[0]["state"] in prior_states,
               "instruction is unavailable for this transition")
    row = entries[0]
    if event != "withdraw":
        _invariant(attempt == row["attempt_id"] and "mode" not in row, "instruction targets another execution")
    if event == "reserve":
        _invariant(not any(item["attempt_id"] == attempt and item["state"] == "pending" and "mode" not in item
                           and item["sequence"] < row["sequence"] for item in queue), "instruction order changed")
    _invariant(result == [{**item, "state": state} if item["id"] == identity else item for item in queue],
               "instruction transition changed unrelated input")


def verify_successor(before, terminal, outcome, source_attempt):
    """Check single-owner transfer and preserve every unconsumed or uncertain instruction."""
    after, attempt, context, submission, event = outcome
    work_id = event["work_id"]
    source = next((w for w in before.works if w["work_id"] == work_id), None)
    original = next((w for w in terminal.works if w["work_id"] == work_id), None)
    target = next((w for w in after.works if w["work_id"] == work_id), None)
    if source is None or original is None or target is None:
        raise ThreadProtocolError("instruction owner is missing")
    _invariant(terminal.current_attempt is None and after.current_attempt == attempt
               and attempt.attempt_id != source_attempt and context.binding.work_id == work_id
               and after.thread_id == terminal.thread_id == before.thread_id == context.binding.thread_id
               and source["latest_attempt_id"] == original["latest_attempt_id"] == source_attempt
               and target["latest_attempt_id"] == attempt.attempt_id
               and target["revision"] == original["revision"] + 1 and target["status"] == "queued"
               and target.get("task_state") == original.get("task_state")
               and not source.get("cancel_requested") and "goal_mode" not in source
               and source.get("conversation_mode") is True, "invalid instruction successor")
    _invariant([w for w in terminal.works if w["work_id"] != work_id]
               == [w for w in after.works if w["work_id"] != work_id], "successor replaced unrelated work")
    identity = submission["_instruction_command_id"]
    queue = original["instruction_queue"]
    owners = [item for item in queue if item["id"] == identity]
    _invariant(len(owners) == 1 and owners[0]["state"] == "pending" and owners[0]["attempt_id"] == source_attempt
               and owners[0]["text"] == submission["input"]["text"] == event["payload"]["text"]
               and event["command_id"] == identity and event["payload"]["source_attempt_id"] == source_attempt,
               "successor does not own the accepted instruction")
    selected = owners[0]
    _invariant((selected.get("mode") == "interrupt") == (event.get("supersedes_attempt_id") == source_attempt)
               and not any(item["state"] == "pending" and item["attempt_id"] == source_attempt
                           and (item.get("mode") == "interrupt" and item["id"] != identity
                                or selected.get("mode") != "interrupt" and item["sequence"] < selected["sequence"])
                           for item in queue), "successor skipped an earlier instruction")
    expected = []
    for row in queue:
        if row["id"] == identity:
            expected.append({**row, "state": "admitted", "mode": row.get("mode", "after_attempt")})
        elif row["state"] == "pending":
            expected.append({**row, "attempt_id": attempt.attempt_id})
        else:
            expected.append(row)
    _invariant(target["instruction_queue"] == expected, "successor changed an unowned instruction")
    state = target.get("task_state", {})
    if "instruction_application" in state:
        verify_application(target, state["revision_ref"], state["instruction_application"])


def verify_settlement(thread_id, prior, settled, attempt, phase, submission):
    """Require the same provenance on first publication, late recovery and early closure."""
    state = settled["task_state"]
    previous = prior.get("task_state", {})
    prior_id = previous.get("revision_ref")
    if prior_id == attempt.attempt_id:
        _invariant(previous["execution"]["phase"] in {"failed", "interrupted", "cancelled"}
                   and phase == "completed", "attempt already settled")
        prior_id = previous.get("previous_revision_ref")
    _invariant(prior["work_id"] == settled["work_id"] and prior["latest_attempt_id"] == attempt.attempt_id
               and state["task"] == {"thread_id": thread_id, "work_id": prior["work_id"]}
               and state["revision_ref"] == attempt.attempt_id and state["previous_revision_ref"] == prior_id
               and state["execution"] == dict(attempt_id=attempt.attempt_id, turn_id=attempt.turn_id, phase=phase)
               and state.get("instruction_command_id") == (submission or {}).get("_instruction_command_id"),
               "delivery belongs to a different instruction")
    queue = settled.get("instruction_queue", [])
    _invariant(not any(row["attempt_id"] == attempt.attempt_id and row["state"] == "delivering" for row in queue)
               and state.get("unconfirmed_instruction_refs", []) ==
               [row["id"] for row in queue if row["state"] == "delivery_unknown"],
               "settlement lost pending confirmation")
    if "instruction_application" in state:
        _invariant(phase == "completed" and "fulfillment" in state, "unconfirmed instruction application")
        verify_application(settled, attempt.attempt_id, state["instruction_application"])


def verify_owner(snapshot, claim):
    owner = snapshot.current_attempt
    _invariant(owner is not None and snapshot.thread_id == claim.thread_id and snapshot.run.run_id == claim.run_id
               and owner.attempt_id == claim.attempt.attempt_id and owner.turn_id == claim.attempt.turn_id,
               "stale session owner")
    if claim.task_context is not None:
        binding = claim.task_context.binding
        matches = [work["work_id"] for work in snapshot.works if work.get("latest_attempt_id") == owner.attempt_id]
        _invariant(binding.thread_id == snapshot.thread_id and matches == [binding.work_id],
                   "ambiguous execution owner")


def verify_progress(before, command, after, payload):
    """A progress answer can advance only the Thread's public event cursor."""
    from dataclasses import replace

    _invariant(command["kind"] == "inspect_work" and command["thread_id"] == before.thread_id
               and after == replace(before, last_event_seq=before.last_event_seq + 1)
               and payload["through"] == before.last_event_seq and payload["command_id"] == command["command_id"]
               and payload["text"] == command["payload"]["text"], "Progress changed the work or lost its command")
    target = command["target"]
    matches = [w for w in before.works if w["work_id"] == target["id"]]
    _invariant(len(matches) == 1 and target["id"] == payload["work_id"]
               and target["expected_revision"] == matches[0]["revision"] == payload["revision"],
               "Progress belongs to another work revision")
    work = matches[0]
    attempt = work.get("latest_attempt_id")
    running = before.current_attempt
    observed = running.phase if running and running.attempt_id == attempt else work["status"]
    _invariant(payload["source_attempt_id"] == attempt and payload["phase"] == observed
               and payload["queue"] == {state: sum(row["state"] == state for row in work.get("instruction_queue", ()))
                                       for state in ("pending", "delivering", "delivery_unknown")},
               "Progress has a different execution owner or queue")
    saved = work.get("task_state") or {}
    current = observed == "completed" and attempt and attempt == saved.get("revision_ref")
    _invariant(payload["fulfillment"] == (saved.get("fulfillment") if current else None),
               "Progress included an outdated result")
