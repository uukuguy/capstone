"""Read-only audit of one local execution. Never emit prompts, tool output or paths."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from capability_agent.runtime.work_graph import digest, require
from capability_agent.runtime.work_journal import WorkJournal, reduce_event
from capability_agent.runtime.work_runtime import _route, delivery_limits


def summarize(journal):
    """Replay one consistent snapshot, including transition reasons absent from the final state."""
    state = {}
    previous = ""
    reasons = Counter()
    events = Counter()
    routes = Counter()
    rows = []
    claims = {}
    first_requirement = None
    with closing(sqlite3.connect(journal.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        for seq, body, checksum in db.execute(
            "SELECT seq,body,checksum FROM work_events WHERE stream=? ORDER BY seq", (journal.stream,)
        ):
            event = json.loads(body)
            require(event["seq"] == seq and event["stream"] == journal.stream
                    and event["previous"] == previous and digest(event) == checksum,
                    "Invalid event chain")
            previous = checksum
            reduce_event(state, event)
            # Counterfactual single-slot routing, not a dispatch or a historical capacity claim.
            route = _route(state, 1)
            routes[route["action"]] += 1
            kind = event["kind"]
            events[kind] += 1
            patch = event["patch"].get("nodes", {})
            if first_requirement is None and any(
                row["kind"] in {"question", "goal", "commitment"} for row in patch.values()
            ):
                first_requirement = seq
            if kind == "model_claim":
                claim = state["claim"]
                reason = claim["reason"]
                reasons[reason] += 1
                row = dict(seq=seq, revision=state["revision"], trigger=reason,
                           recent=len(claim["recent"]), permitted=False, response="unknown")
                claims[claim["request"]] = row
                rows.append(row)
            elif kind in {"model_permit", "decision", "rejected"}:
                row = claims.get(event["details"].get("request"))
                if row is None:
                    continue
                if kind == "model_permit":
                    row["permitted"] = True
                elif kind == "rejected":
                    row["response"] = "rejected"
                elif state.get("result"):
                    row["response"] = "delivery"
                elif any(n["kind"] == "external" and n["status"] == "running" for n in patch.values()):
                    row["response"] = "direct"
                elif any(n["kind"] == "read" and n["status"] == "planned" for n in patch.values()):
                    row["response"] = "planned"
                else:
                    row["response"] = "other"
    require(bool(state), "Missing work stream")
    return state, dict(events=events, triggers=reasons, decisions=rows, single_slot_routes=routes,
                       first_requirement=first_requirement,
                       responses=Counter(row["response"] for row in rows))


def compare(state, result, public):
    """Keep execution termination and fulfillment independent. No semantic inference."""
    work = state.get("result") or {}
    outcome = work.get("outcome")
    limits = work.get("limits", [])
    before = result.get("work_outcome")
    flags = []
    if outcome in {"limited", "needs_input"}:
        if before is None:
            flags.append("missing_native_outcome")
        elif before != outcome:
            flags.append("changed_native_outcome")
        if public.get("phase") == "completed" and public.get("open_count") == 0:
            flags.append("public_gaps_absent")
    if not outcome or not public.get("phase") or public.get("open_count") is None:
        flags.append("incomplete_trace")
    return dict(work_outcome=outcome, limits=len(limits), native_status=result.get("status"),
                native_outcome=before, same_native_text=work.get("text") == result.get("answer")
                if "text" in work else None, public_phase=public.get("phase"),
                public_open_count=public.get("open_count"), flags=flags)


def audit(root, task, workspace, attempt, public):
    require(bool(re.fullmatch(r"pi-[a-f0-9]{64}", task)), "Invalid local task identifier")
    require(public.get("attempt_id") == attempt and public.get("task_id") == task
            and public.get("workspace") == workspace, "Unmatched public projection")
    journal = WorkJournal(root / "work" / task / "events.sqlite3", workspace, attempt, read_only=True)
    saved = json.loads((root / "records" / (task + ".json")).read_bytes())
    request, result = saved["request"], saved["result"]
    require(result is not None and (request.get("managed_workspace") or task) == workspace
            and all(doc["task_id"] == task and doc["parent_attempt_id"] == attempt
                    for doc in (request, result)), "Unmatched native receipt")
    state, report = summarize(journal)
    require(state["instructions"].get(task) is not None, "Unmatched journal")
    receipt = issue(state, workspace, attempt, task)
    # Only simulate a new writer. Never attach a reconstructed receipt to a historical result.
    restored = json.loads(json.dumps(receipt))
    return {**report, **compare(state, result, public),
            "shadow": receive(restored, state, result, public),
            "as_saved": receive(result.get("work_receipt"), state, result, public)}


def issue(state, workspace, attempt, task):
    """Internal contract from a verified journal snapshot, never from model text."""
    work = state.get("result") or {}
    outcome = work.get("outcome")
    if (state.get("status") != "done" or task not in state["instructions"]
            or not isinstance(work.get("text"), str) or not work["text"].strip()
            or outcome not in {"limited", "needs_input", "complete"}):
        return None
    limits = work.get("limits")
    nodes = state["nodes"]
    if (not isinstance(limits, list) or not all(isinstance(k, str) and k in nodes for k in limits)
            or len(set(limits)) != len(limits) or outcome == "complete" and limits
            or outcome == "limited" and not limits or not set(delivery_limits(nodes)) <= set(limits)):
        return None
    return dict(schema="work-receipt/1", owner=digest([workspace, attempt, task]),
                revision=state["revision"], through=state["seq"], answer=digest(work["text"]),
                outcome=outcome, limits=digest(sorted(limits)),
                gaps=dict(Counter(nodes[k]["kind"] for k in limits)))


def receive(receipt, state, result, public):
    """Verify against the current trusted snapshot on both initial and recovery reads."""
    expected = issue(state, public["workspace"], public["attempt_id"], public["task_id"])
    if (expected is None or not isinstance(receipt, dict) or digest(receipt) != digest(expected)
            or result.get("task_id") != public["task_id"]
            or result.get("parent_attempt_id") != public["attempt_id"]
            or result.get("status") != "completed" or public.get("phase") != "completed"
            or result.get("answer") != state["result"]["text"]
            or result.get("work_outcome", expected["outcome"]) != expected["outcome"]):
        return {"fulfillment": "unknown"}
    return dict(fulfillment=expected["outcome"], acceptance="undecided",
                revision=expected["revision"], through=expected["through"], gaps=expected["gaps"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("receipts", type=Path)
    parser.add_argument("projection", type=json.loads)
    args = parser.parse_args()
    projection = args.projection
    print(json.dumps(audit(args.receipts, projection["task_id"], projection["workspace"],
                           projection["attempt_id"], projection), ensure_ascii=False))
