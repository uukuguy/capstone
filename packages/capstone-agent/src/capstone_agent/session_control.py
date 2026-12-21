"""Host transitions for a Thread's instructions. No I/O, model or tool selection."""
from hashlib import sha256

from capability_agent.runtime.work_graph import digest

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
