"""Join bounded, trusted Thread projections to read-only native logs. Output contains no message text."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from capability_agent.runtime.work_graph import digest, require
from capability_agent.runtime.work_journal import WorkJournal
from audit import summarize


def conversation_task(attempt):
    return "pi-" + sha256((attempt + "\0conversation").encode()).hexdigest()


def native_facts(root, thread, attempt):
    task = conversation_task(attempt)
    path = root / "records" / (task + ".json")
    journal = root / "work" / task / "events.sqlite3"
    if not path.is_file() or not journal.is_file():
        return None
    saved = json.loads(path.read_bytes())
    request, result = saved["request"], saved.get("result")
    workspace = request.get("managed_workspace") or task
    require(request["task_id"] == task and request["parent_attempt_id"] == attempt
            and request["business_context"]["workspace_id"] == thread, "Unmatched source request")
    state, _ = summarize(WorkJournal(journal, workspace, attempt, read_only=True))
    binding = state["binding"]
    require((binding["session"], binding["run"], binding["lease"]) == (thread, attempt, task)
            and task in state["instructions"], "Unmatched journal binding")
    terminal = state.get("result") or {}
    if result:
        require(result["task_id"] == task and result["parent_attempt_id"] == attempt,
                "Unmatched saved result")
        if result["status"] == "completed":
            require(state["status"] == "done" and result["answer"] == terminal.get("text"),
                    "Result differs from committed work")
    receipt = (result or {}).get("work_receipt")
    if receipt:
        require(receipt["owner"] == digest([workspace, attempt, task])
                and receipt["revision"] == state["revision"] and receipt["through"] == state["seq"]
                and receipt["answer"] == digest(terminal["text"]) and receipt["outcome"] == terminal["outcome"],
                "Unmatched receipt")
    return dict(revision=state["revision"], through=state["seq"], outcome=terminal.get("outcome"),
                predecessor=(state.get("predecessor") or {}).get("run"),
                selected=((request.get("native_context") or {}).get("selected_task_source") or {}).get("attempt_id"),
                updates=set(state["instructions"]) - {task}, receipt=bool(receipt))


def compare(events, reader):
    """One Thread in sequence order. Never infer working state from a previous public task state."""
    attempts, owners, latest, commands = {}, {}, {}, {}
    thread = None
    sequence = 0
    rows = []
    for event in events:
        if thread is None:
            thread = event["thread_id"]
        require(thread and event["thread_id"] == thread and type(event["event_seq"]) is int
                and event["event_seq"] > sequence, "Mixed Thread or unordered events")
        sequence = event["event_seq"]
        attempt, kind, work = event["attempt_id"], event["event_type"], event["work_id"]
        if kind == "command_accepted":
            command = event["command_id"]
            require(command and attempt and work and command not in commands and attempt not in attempts,
                    "Missing or duplicate command ownership")
            commands[command] = attempt
            owners[attempt] = work
            row = dict(accepted=sequence, started=None, published=None, visible=False,
                       inherited_state=bool(event.get("state_ref") and event["state_ref"] != attempt),
                       flags=[])
            attempts[attempt] = row, latest.get(work), set()
            rows.append(row)
            latest[work] = attempt
            continue
        require(attempt in attempts and work == owners[attempt], "Attempt has no matching command")
        row, previous, updates = attempts[attempt]
        if kind == "attempt_started":
            require(not row["started"] and not row["published"], "Duplicate or late start")
            row["started"] = sequence
        elif kind == "instruction_admitted":
            require(row["started"] and not row["published"] and event["instruction_id"] not in commands,
                    "Duplicate or unowned admission")
            updates.add(event["instruction_id"])
            commands[event["instruction_id"]] = attempt
        elif kind in {"attempt_completed", "attempt_failed", "attempt_cancelled", "attempt_interrupted",
                      "attempt_delivery_recovered"}:
            require(not row["published"] or kind == "attempt_delivery_recovered" and not row.get("recovered"),
                    "Duplicate attempt result")
            row.update(published=sequence, visible=event["has_answer"] is True,
                       recovered=kind == "attempt_delivery_recovered")
            flags = row["flags"]
            if not row["visible"]:
                flags.append("missing_reply")
            if event.get("state_ref") != attempt:
                flags.append("unbound_public_state")
            if latest.get(work) != attempt:
                flags.append("historical_delivery")
            native = reader(thread, attempt)
            if native is None:
                flags.append("missing_work_stream")
                continue
            row.update(revision=native["revision"], through=native["through"], outcome=native["outcome"],
                       history_selected=bool(previous and native["selected"] == previous),
                       predecessor_bound=bool(previous and native["predecessor"] == previous),
                       supplement_count=len(updates), saved_receipt=native["receipt"])
            if native["updates"] != updates:
                flags.append("instruction_set_mismatch")
            if not native["receipt"]:
                flags.append("no_saved_binding")
            if event.get("fulfillment") != native["outcome"]:
                flags.append("fulfillment_not_reproduced")
            if kind == "attempt_completed" and not row["started"]:
                flags.append("missing_start")
        else:
            raise ValueError("Unexpected event type")
    for row in rows:
        if not row["published"]:
            row["flags"].append("awaiting_result")
    return rows


if __name__ == "__main__":
    source = Path(sys.argv[1])
    print(json.dumps(compare(json.load(sys.stdin), lambda t, a: native_facts(source, t, a))))
