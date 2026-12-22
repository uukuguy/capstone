"""Private execution journal for a host-owned work item.

One stream per workspace and work ID. Events are the source of truth. Checkpoints
are replaceable projections, never grants or an independent answer ledger.
"""

from contextlib import closing, contextmanager, nullcontext
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from time import time_ns

from . import work_acceptance
from .scheduling_policy import ON_REJECT, PLAN_STEP
from .work_graph import CITABLE, OBSERVED, classify, digest, encode, require, text

SCHEMA = "capstone-work/1"
INDEXES = {"nodes", "instructions", "settled"}


class ConcurrentUpdate(RuntimeError):
    """Reload the current work before trying a new decision."""


def changes(previous, current):
    patch = {}
    for key, value in current.items():
        if key in INDEXES:
            old = previous.get(key, {})
            require(old.keys() <= value.keys(), "Cannot remove records")
            delta = {k: v for k, v in value.items() if old.get(k) != v}
            if delta or key not in previous:
                patch[key] = delta
        elif value != previous.get(key) or key not in previous:
            patch[key] = value
    return patch


CONTROL = "work-lifecycle/1"
ACTIONS = "work-actions/1"
PLANNING = "work-planning/1"


def plan_transition(before, kind, patch, details):
    """Only an admitted operation, receipt or instruction opens another plan."""
    old = before.get("scope", {})
    policy = patch.get("scope", old).get("planning_policy")
    reset = (kind in {"instruction", "dispatch", "observed", "withdrawn", "retired_confirmed"}
             or kind == "handoff" and details.get("reset") is True)
    if policy is None and "planning_policy" not in old:
        return None, reset or kind in {"decision", "inspect"}
    require(policy == PLANNING, "Invalid planning policy")
    used = before.get("planned", False)
    require(type(used) is bool, "Invalid plan allowance")
    planning = kind == "decision"
    if planning:
        # Look at committed changes, never the model's description of a step.
        edits = patch.get("nodes", {})
        operation = any(
            row.get("recorded_at") == before["seq"] + 1 and (
                row["kind"] == "external" and row["status"] == "running"
                or row["kind"] == "read" and row["status"] == "planned"
                or row.get("rechecked") and row.get("receipt") and row.get("author") == "host")
            for row in edits.values())
        reset = bool(patch.get("result") or operation)
        if not reset and not edits and not patch.get("focus") and (
                before["recent"] or any(row["status"] == "running" for row in before["nodes"].values())):
            planning = False  # A join is neutral, even with an outstanding plan.
    planned = PLAN_STEP[used, planning, reset]
    require(planned is not None, "A plan is already recorded. Select an operation or give the answer.")
    return planned, reset


def _verify_model(before, kind, patch, details):
    """Verify a single-use model ticket without consulting the scheduler."""
    claim = before.get("claim")
    updated = patch.get("claim", claim)
    owner = digest(before["binding"])
    if kind == "model_claim":
        capacity = details.get("capacity")
        nodes = before["nodes"]
        pending = {r["request"] for r in nodes.values() if r["status"] == "running"}
        require(type(capacity) is int and capacity > 0 and updated["through"] == before["seq"]
                and not {"dispatch", "permitted", "withdrawn"}.intersection(updated)
                and updated.get("dispatch_owner", owner) == owner, "Invalid decision ticket")
        require(before["model_count"] < before["max_models"]
                and (before.get("repair") or {}).get("stage") != "held"
                and (not pending or updated.get("ready_issues") and before["model_count"] + 1 < before["max_models"]),
                "No decision budget or new actionable issue")
        cache = {}
        if len(pending) < capacity and before["read_count"] < before["max_reads"]:
            require(not any(classify(nodes, key, cache) == "ready" for key in nodes),
                    "A ready read must run before the model")
        return
    if kind not in {"model_queue", "model_permit", "model_superseded", "decision", "inspect", "rejected", "model_timeout"}:
        return
    require(claim["revision"] == before["revision"] and not claim.get("withdrawn"), "Stale model ticket")
    if kind in {"decision", "inspect", "rejected", "model_timeout"}:
        if "dispatch_owner" in claim or "dispatch" in claim:
            require(claim.get("permitted") is True and claim.get("dispatch_owner") == owner,
                    "Response belongs to a different dispatch")
        require(all(key in before["nodes"] and digest(before["nodes"][key]) == stamp
                    for key, stamp in claim["inputs"].items()), "Decision input changed")
        return
    require((not claim.get("permitted") or kind == "model_superseded" and details.get("sent") is False)
            and claim.get("dispatch_owner") == owner, "Ticket owner or usage changed")
    dispatch = text(details.get("dispatch"), 128)
    if kind == "model_queue":
        require("dispatch" not in claim and updated == dict(claim, dispatch=dispatch), "Invalid queue reservation")
        return
    require(dispatch == claim.get("dispatch"), "Wrong dispatch owner")
    if kind == "model_permit":
        require(updated == dict(claim, permitted=True)
                and all(details.get(k) == claim[k] for k in ("revision", "through", "digest"))
                and all(key in before["nodes"] and digest(before["nodes"][key]) == fingerprint
                        for key, fingerprint in claim["inputs"].items()), "Model permit changed since selection")
    else:
        require(updated == dict(claim, withdrawn=True) or updated is None and details.get("sent") is False,
                "Invalid dispatch withdrawal")


def _verify_recovery(before, kind, patch, details, progress):
    """Only a rejection can charge a correction. Its draft changes no work."""
    old = before.get("repair")
    new = patch.get("repair", old)
    if kind != "rejected":
        require(new == (None if progress else old), "Unexpected rejection reset")
        return
    require(not patch.keys() - {"claim", "diagnostic", "wake", "repair", "recent"}
            and set(details) == {"request", "recovery"}, "Work changed on rejection")
    previous = old or {}
    stage = ON_REJECT.get((previous.get("stage", "clear"), bool(before["recent"])))
    claim = before["claim"]
    key = digest(text(patch.get("diagnostic", before.get("diagnostic"))))
    expected = None if stage == "clear" else dict(
        stage=stage, since=previous.get("since", claim["through"]), constraint=key,
        repeated=previous.get("constraint") == key)
    require(stage and digest(new) == digest(expected)
            and details["recovery"] == ("changed" if stage == "clear" else stage)
            and patch.get("wake", before.get("wake")) == ("replan" if stage == "replan" else "repair")
            and patch.get("recent", before["recent"]) == list(dict.fromkeys([*claim["recent"], *before["recent"]])),
            "Invalid rejection recovery")


def _verify_reads(before, patch, details):
    capacity = details.get("capacity")
    running = {r["request"] for r in before["nodes"].values() if r["status"] == "running"}
    issued = details.get("requests")
    require(type(capacity) is int and capacity > len(running) and isinstance(issued, list)
            and len(issued) == len(set(issued)) <= capacity - len(running)
            and running.isdisjoint(issued) and set(before["settled"]).isdisjoint(issued),
            "Invalid dispatch capacity or request identity")
    claim = before.get("claim")
    require((not claim and "during" not in details) or (claim and claim.get("permitted") is True
            and not claim.get("withdrawn")
            and claim["dispatch_owner"] == digest(before["binding"]) and details.get("during") == claim["request"]),
            "Concurrent dispatch has no owner")
    starts = set()
    unresolved = patch.get("unresolved", before["unresolved"])
    for key, row in patch.get("nodes", {}).items():
        if row["status"] != "running":
            continue
        previous = before["nodes"].get(key)
        require(previous and row["kind"] == previous["kind"] == "read" and previous["tool"] == row["tool"]
                and row["revision"] == before["revision"] and row["scope"] == previous["scope"]
                and all(before["scope"].get(k) == v for k, v in row["scope"].items())
                and row["contract"] == previous["contract"] and row["arguments"] == previous["arguments"]
                and classify(before["nodes"], key) == "ready" and (not claim or key in claim.get("continuing", {})),
                "Read was not ready in the authorized scope")
        request = row["request"]
        require(unresolved.get(row["fingerprint"]) == request, "Missing unresolved request")
        if request not in running:
            starts.add(request)
    require(starts == set(issued) and before["read_count"] + len(starts)
            == patch.get("read_count", before["read_count"]) <= before["max_reads"], "Dispatch count changed")


def _verify_observation(before, patch, details):
    request = text(details.get("request"), 256)
    settled = patch.get("settled", {})
    require(set(settled) == {request}, "Unrelated settlement")
    owed = {key for key, row in before["nodes"].items()
            if row.get("request") == request and row["status"] in {"running", "unknown"}}
    received = set()
    for key, row in patch.get("nodes", {}).items():
        if "receipt" not in row:
            continue
        owner = row.get("part_of", key)
        old = before["nodes"].get(owner)
        if owner != key:
            continuation = patch["nodes"].get(owner, {})
            require(key not in before["nodes"] and old and old["kind"] == "read"
                    and continuation.get("status") == "planned" and key in continuation.get("parts", ()),
                    "Unowned continuation receipt")
        if old is None:
            parent = before["nodes"].get(row.get("member_of"))
            require(not owed and not received and not before["claim"] and request not in before["settled"]
                    and parent and parent["kind"] == "external" and parent["status"] == "running"
                    and parent["revision"] == before["revision"] and row["kind"] == "external"
                    and row["fingerprint"] == settled[request], "Unowned child receipt")
        else:
            require(owner in owed and owner not in received and all(old.get(field) == row.get(field) for field in (
                "kind", "request", "tool", "contract", "arguments", "fingerprint", "member_of", "frozen_selection",
                "report")),
                "Changed action on settlement")
            if old["status"] == "unknown":
                require(not before["claim"] and row["status"] != "unknown", "Invalid reconciliation")
        require(row["status"] in OBSERVED and row["request"] == request
                and row["scope"] == (old["scope"] if old else before["scope"])
                and row["revision"] == before["revision"] and row.get("observed_at") == before["seq"] + 1,
                "Unbound action receipt")
        received.add(owner)
    require(received and owed <= received, "Missing observation")


def _verify_basis(before, kind, patch):
    """Check protection of host rules and their evidence independently of model decisions."""
    prior = before["nodes"]
    delta = patch.get("nodes", {})
    guidance = before.get("binding", {}).get("guidance", ())
    for key, row in delta.items():
        old = prior.get(key, {})
        if guidance and row.get("kind") == "finding":
            require(not any(delta.get(ref, prior.get(ref, {})).get("tool") in guidance for ref in row.get("refs", ())),
                    "A finding cannot cite routing guidance")
        require(row.get("host_requirement") == old.get("host_requirement")
                and row.get("host_required") is old.get("host_required"), "Host obligation changed")
        if "host_required" in row and kind != "observed" and "receipt" in row:
            require(row.get("receipt") == old.get("receipt") and row["status"] == old.get("status")
                    and row.get("revision") == old.get("revision"), "Required receipt changed")
    if kind not in {"delivery", "decision", "model_timeout"} or patch.get("status") != "done":
        return
    result = patch["result"]
    outcome = result.get("outcome")
    require(outcome in {"complete", "limited", "needs_input"}, "Missing delivery outcome")
    nodes = prior | delta
    limits = set(result["limits"])
    complete = outcome == "complete"
    cache, missing, bound = {}, set(), set()
    for key, row in nodes.items():
        require(row["status"] != "running" and (not complete or classify(nodes, key, cache) != "ready"),
                "Delivery still has pending work")
        if row.get("host_required") and (row["status"] != "ok" or "receipt" not in row):
            missing.add(key)
        rule = row.get("host_requirement")
        if not rule or rule["withdrawn"] or not rule["required"]:
            continue
        action = nodes.get(rule["read"], {})
        bound.add(rule["read"])
        valid = (action.get("host_required") is True and action.get("revision") == rule["revision"]
                 and action.get("status") == "ok" and "receipt" in action)
        require((row["status"] == "resolved") == valid, "Inconsistent fulfillment")
        if not valid:
            missing.add(key)
    missing -= bound
    require(not missing or not complete and missing <= limits, "Missing required delivery basis")
    for key, ref in result["references"].items():
        row = nodes.get(key, {})
        require(row.get("tool") not in guidance, "A result cannot cite routing guidance")
        require(row.get("status") in CITABLE and row.get("receipt", {}).get("ref") == ref,
                "Unbound delivery reference")
    work_acceptance.verify(before, nodes, result)


def _verify_actions(before, kind, patch, details):
    # The reporting choice belongs to dispatch. A result, a later model
    # turn or a restarted executor cannot retroactively add that choice.
    for key, row in patch.get("nodes", {}).items():
        old = before.get("nodes", {}).get(key, {})
        if "report" in row or "report" in old:
            require((old and row.get("report") is old.get("report") is True)
                    or (not old and kind == "decision" and row.get("report") is True
                        and row["status"] == "running" and row["kind"] == "external"
                        and row.get("tool") in before["binding"].get("reports", ())
                        and before["scope"].get("acceptance_policy") == work_acceptance.POLICY),
                    "Invalid result selection")
    target = work_acceptance.report_target(before)
    result = patch.get("result") or {}
    output = work_acceptance.output_route(before)
    if "output_read" in before.get("scope", {}):
        require(kind != "model_claim" and (kind != "dispatch" or output == "schedule"),
                "An application output cannot start a model or repeat a settled read")
    if details.get("reason") in {"selected_output", "output_incomplete"} or (
            "output_read" in before.get("scope", {}) and kind == "delivery"):
        require(kind == "delivery" and details.get("author") == "host" and set(patch) == {"status", "result"}
                and output in ("publish", "limited"), "Unexpected application output")
        success = output == "publish"
        key = before["scope"]["output_read"]
        require(details.get("reason") == ("selected_output" if success else "output_incomplete")
                and result.get("outcome") == ("complete" if success else "limited")
                and result.get("acceptance", {}).get("verdict") == result["outcome"]
                and result.get("references") == ({key: before["nodes"][key]["receipt"]["ref"]} if success else {}),
                "Output differs from the admitted read")
    if target is not None:
        require(kind not in {"model_claim", "dispatch"}, "Selected result awaits delivery")
    if ("reported_from" in result or details.get("reason") == "selected_report"
            or target is not None and kind == "delivery"):
        require(kind == "delivery" and details.get("reason") == "selected_report" and details.get("author") == "host"
                and set(patch) == {"status", "result"} and patch["status"] == "done",
                "Unexpected selected report")
        work_acceptance.verify_report(before, result)
    planned, progress = plan_transition(before, kind, patch, details)
    require(patch.get("planned", before.get("planned")) is planned, "Unverified plan allowance")
    _verify_recovery(before, kind, patch, details, progress)
    require(kind == "instruction" or not patch.keys() & {"instruction", "instructions", "scope"},
            "Instruction scope changed outside instruction admission")
    if "acceptance_policy" in before.get("scope", {}):
        require(patch.get("scope", before["scope"]).get("acceptance_policy") == work_acceptance.POLICY,
                "Cannot discard the scope policy")
    require(kind in {"handoff", "instruction"} or not patch.keys() & {"binding", "scope", "prior_direct"},
            "Action binding changed")
    require(kind in {"handoff", "instruction", "retired_confirmed"} or "retired_direct" not in patch,
            "Pending action guard changed")
    if kind not in {"dispatch", "decision"}:
        require(not any(row["status"] == "running" for row in patch.get("nodes", {}).values()),
                "Action started outside dispatch")
    if kind == "instruction":
        require(patch.get("action_contract", before.get("action_contract")) == ACTIONS, "Invalid action contract")
        if "output_read" in patch.get("scope", {}):
            require(not before, "Only a new work stream can select an output")
            required = work_acceptance.check_output_plan(patch)
            require(len(required) <= patch["max_reads"], "Insufficient budget for the selected reads")
        return
    require(before.get("action_contract") == ACTIONS and "action_contract" not in patch,
            "Action policy changed during work")
    require(patch.get("model_count", before["model_count"]) == before["model_count"] + int(kind == "model_claim")
            and (kind == "dispatch" or "read_count" not in patch), "Action counters changed")
    _verify_model(before, kind, patch, details)
    _verify_basis(before, kind, patch)
    if kind == "dispatch":
        _verify_reads(before, patch, details)
    if kind == "observed":
        _verify_observation(before, patch, details)
    if kind != "decision":
        return
    rules = before["binding"].get("selections")
    frozen = set()
    activations = {}
    failures = {}
    rows = (r for r in before["nodes"].values() if r["revision"] == before["revision"]
            and r["kind"] == "external" and not r.get("member_of"))
    for prior in sorted(rows, key=lambda r: r.get("observed_at") or before["seq"] + 1):
        key = prior["tool"], prior["fingerprint"]
        rule = (rules or {}).get(key[0], {})
        if prior.get("frozen_selection") and prior["recorded_at"] > activations.get(rule.get("until"), 0):
            if prior["status"] == "error":
                # Historical journals may have an unbounded flag. Access.binding
                # never issues that policy for new work.
                if rule.get("retry_error") is True:
                    continue
                failures[key] = failures.get(key, 0) + 1
            if prior["status"] != "error" or failures[key] > rule.get("max_retries", 0):
                frozen.add(key)
        if prior["status"] == "ok" and rules:
            activations[key[0]] = prior["observed_at"]
            frozen = {pair for pair in frozen if pair == key or rules[pair[0]].get("until") != key[0]}
            failures = {pair: count for pair, count in failures.items()
                        if pair == key or rules[pair[0]].get("until") != key[0]}
    requests = {r["request"] for r in before["nodes"].values() if "request" in r}
    guards = set(before.get("prior_direct", [])) | set(before.get("retired_direct", {}).values())
    guards.update(digest(["direct", r["tool"], r["fingerprint"]]) for r in before["nodes"].values()
                  if r["kind"] == "external" and not r.get("member_of") and r["status"] in {"running", "unknown"})
    direct = before["binding"].get("direct")
    for key, row in patch.get("nodes", {}).items():
        if row["status"] != "running":
            continue
        require(row["kind"] == "external" and key not in before["nodes"] and row["scope"] == before["scope"]
                and row["revision"] == before["revision"] and row["request"] not in requests
                and row["request"] not in before["settled"], "Unowned action")
        requests.add(row["request"])
        signature = row["tool"], row["fingerprint"]
        require((direct is None or row["tool"] in direct) and row["request"] not in before.get("retired_direct", {})
                and digest(["direct", *signature]) not in guards, "Unconfirmed or ungranted direct action")
        if rules is not None:
            require((row.get("frozen_selection") is True) == (row["tool"] in rules),
                    "Selection policy changed")
        require(signature not in frozen, "Repeated frozen selection")
        if row.get("frozen_selection"):
            frozen.add(signature)


def _verify_interruption(before, patch, details, *, delivery=False):
    """Check an exit record against the last durable permission, even on replay."""
    claim = before.get("claim")
    stage = "none"
    if claim:
        if claim.get("withdrawn"):
            stage = "withdrawn"
        elif claim.get("permitted"):
            stage = "permitted"
        elif "dispatch_owner" not in claim:
            stage = "unknown"
        else:
            stage = "queued" if "dispatch" in claim else "claimed"
    record = patch.get("interruption")
    require(isinstance(record, dict) and record.get("reason") in
            ("failed", "cancelled", "timeout", "cleanup_unconfirmed")
            and type(record.get("through")) is int
            and record == dict(owner=digest(before["binding"]), reason=record["reason"],
                               through=before["seq"], ticket=digest(claim), model=stage),
            "Invalid interruption record")
    if not delivery:
        require(not details and not patch.keys() - {"interruption", "status", "claim"},
                "Unexpected interruption changes")
        return
    result = patch.get("result")
    nodes = before["nodes"]
    require(set(patch) == {"interruption", "status", "claim", "result"}
            and stage == "permitted" and record["reason"] == "timeout"
            and claim.get("dispatch_owner") == record["owner"] and claim.get("dispatch")
            and details == dict(request=claim["request"], dispatch=claim["dispatch"])
            and before["scope"].get("acceptance_policy") == work_acceptance.POLICY
            and not before["recent"] and not before["unresolved"]
            and not before.get("prior_direct") and not before.get("retired_direct")
            and not any(n["status"] in {"running", "unknown"} and n.get("request") for n in nodes.values())
            and isinstance(result, dict) and result.get("outcome") == "limited"
            and text(result.get("text"), 262144) and isinstance(result.get("references"), dict)
            and result["references"], "Invalid timeout delivery")
    for key, ref in result["references"].items():
        node = nodes.get(key, {})
        require(node.get("kind") in {"read", "external"} and node.get("status") == "ok"
                and node.get("revision") == before["revision"] and ref and node.get("receipt", {}).get("ref") == ref,
                "Timeout delivery requires a current result")


def verify_transition(before, event):
    """Check the control projection of a proposed event without applying its data patch."""
    require(event["control"] == CONTROL, "Unsupported work lifecycle")
    kind, patch, details = event["kind"], event["patch"], event["details"]
    old = before.get("status")
    new = patch.get("status", old)
    revision = before.get("revision", 0)
    claim = before.get("claim")
    next_claim = patch.get("claim", claim)
    result = patch.get("result", before.get("result"))
    reset = kind == "handoff" and details.get("reset") is True
    require(old in {"active", "done", "cancelled", "interrupted"} or not before and kind == "instruction",
            "Work must start with an instruction")
    if kind not in {"interrupted", "model_timeout"}:
        require("interruption" not in patch or kind == "instruction" and patch["interruption"] is None,
                "Interruption record changed")
    if kind == "instruction" or reset:
        require(old != "interrupted" or kind == "instruction" and patch.get("interruption", before.get("interruption")) is None,
                "Interrupted work needs a new instruction")
        if not before and patch.get("predecessor"):
            revision = patch["predecessor"]["revision"]
        revision += 1
        target = "cancelled" if reset and old == "cancelled" else "active"
        require(new == target and next_claim is None, "Invalid work revision change")
    elif kind in {"handoff", "retired_confirmed"}:
        require(new == old and next_claim == claim and result == before.get("result"),
                "Bookkeeping changed the work outcome")
    else:
        require(old == "active", "Closed work cannot advance")
        if kind in {"decision", "inspect", "model_failure", "rejected", "model_queue",
                    "model_superseded", "model_permit"}:
            require(claim and details.get("request") == claim["request"], "Unowned model transition")
            if kind in {"model_queue", "model_permit", "model_superseded"} and next_claim is not None:
                require(next_claim["request"] == claim["request"], "Changed model request")
            else:
                require(next_claim is None and kind not in {"model_queue", "model_permit"},
                        "Invalid model claim release")
        elif kind == "model_claim":
            require(claim is None and next_claim and next_claim.get("revision") == revision
                    and next_claim.get("request"), "Invalid model claim")
        elif kind in {"interrupted", "model_timeout"}:
            require(next_claim is None, "Interrupted work retained a permit")
            _verify_interruption(before, patch, details, delivery=kind == "model_timeout")
        elif kind == "cancelled":
            require(next_claim is None, "Cancelled work retained a claim")
        elif kind in {"dispatch", "observed", "withdrawn", "delivery"}:
            require(next_claim == claim, "Unexpected model claim change")
        else:
            require(False, "Unknown work transition")
        allowed = {"delivery": {"done"}, "decision": {"active", "done"}, "cancelled": {"cancelled"},
                   "interrupted": {"interrupted"}, "model_timeout": {"done"}}
        require(new in allowed.get(kind, {"active"}), "Invalid work status change")
    proposed_revision = patch.get("revision", before.get("revision"))
    require(type(proposed_revision) is int and proposed_revision == revision, "Invalid work revision")
    require((new == "done" and isinstance(result, dict) and next_claim is None)
            or (new != "done" and result is None), "Invalid work result ownership")
    if "action_contract" in before or "action_contract" in patch:
        _verify_actions(before, kind, patch, details)


def reduce_event(state, event):
    require(event["schema"] == SCHEMA and event["seq"] == state.get("seq", 0) + 1,
            "Invalid work stream sequence")
    if "action_contract" in state or "action_contract" in event["patch"]:
        require("control" in event, "Missing action controls")
    if "control" in event:  # Historical events predate lifecycle enforcement.
        verify_transition(state, event)
    for key, value in event["patch"].items():
        if key in INDEXES:
            state.setdefault(key, {}).update(value)
        else:
            state[key] = value
    state["seq"] = event["seq"]


class WorkJournal:
    """SQLite compare-and-append for one executor's private receipt volume."""

    def __init__(self, path: Path, workspace: str, work: str, *, checkpoint_every=32, write_budget=None, read_only=False):
        self.path = path
        self.owner = (text(workspace, 256), text(work, 256))
        self.stream = digest(self.owner)
        require(type(checkpoint_every) is int and checkpoint_every > 0, "Invalid interval")
        self.interval = checkpoint_every
        self.write_budget = write_budget
        self.read_only = read_only
        if read_only:
            return
        with self._transaction() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_events(
                    stream TEXT NOT NULL, seq INTEGER NOT NULL, body BLOB NOT NULL,
                    checksum TEXT NOT NULL, PRIMARY KEY(stream,seq));
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS work_snapshots(
                    stream TEXT NOT NULL PRIMARY KEY, seq INTEGER NOT NULL,
                    body BLOB NOT NULL, checksum TEXT NOT NULL);
            """)

    @contextmanager
    def _transaction(self):
        """Check durable page growth before committing, under the host quota lock."""
        require(not self.read_only, "Read-only work stream")
        with self.write_budget() if self.write_budget else nullcontext() as check:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                before = db.execute("PRAGMA page_count").fetchone()[0] if check else 0
                yield db
                if check:
                    after = db.execute("PRAGMA page_count").fetchone()[0]
                    check((after - before) * db.execute("PRAGMA page_size").fetchone()[0])

    def load(self, *, at=None, replay=False):
        if at is not None:
            require(type(at) is int and at >= 0, "Invalid event position")
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            snapshot = None if replay else db.execute(
                "SELECT seq,body,checksum FROM work_snapshots WHERE stream=? AND (? IS NULL OR seq<=?)",
                (self.stream, at, at)).fetchone()
            state, previous = {}, ""
            if snapshot:
                seq, body, checksum = snapshot
                saved = json.loads(body)
                require(digest(saved) == checksum and saved["stream"] == self.stream
                        and saved["schema"] == SCHEMA and saved["state"]["seq"] == seq, "Invalid checkpoint")
                state, previous = saved["state"], saved["last"]
                require(db.execute("SELECT checksum FROM work_events WHERE stream=? AND seq=?",
                                   (self.stream, seq)).fetchone() == (previous,), "Detached checkpoint")
                if state.get("status") == "done" and "action_contract" in state:
                    work_acceptance.verify(state, state["nodes"], state["result"])
            for body, checksum in db.execute(
                    "SELECT body,checksum FROM work_events WHERE stream=? AND seq>? AND (? IS NULL OR seq<=?) ORDER BY seq",
                    (self.stream, state.get("seq", 0), at, at)):
                event = json.loads(body)
                require(digest(event) == checksum and event["stream"] == self.stream
                        and event["previous"] == previous, "Invalid event chain")
                reduce_event(state, event)
                previous = checksum
            require(at is None or state.get("seq", 0) == at, "Missing event")
            return state

    def append(self, before, after, kind, details):
        """Commit before returning permission to dispatch. Writers never overwrite an event."""
        with self._transaction() as db:
            head = db.execute("SELECT seq,checksum FROM work_events WHERE stream=? ORDER BY seq DESC LIMIT 1",
                              (self.stream,)).fetchone() or (0, "")
            if head[0] != before.get("seq", 0):
                raise ConcurrentUpdate("Work advanced")
            seq = head[0] + 1
            event = dict(schema=SCHEMA, stream=self.stream, seq=seq, at_ns=time_ns(), previous=head[1],
                         control=CONTROL, kind=kind, details=details, patch=changes(before, after))
            verify_transition(before, event)
            checksum = digest(event)
            db.execute("INSERT INTO work_events VALUES(?,?,?,?)", (self.stream, seq, encode(event), checksum))
            if seq % self.interval == 0:
                state = deepcopy(before)
                reduce_event(state, event)
                snapshot = dict(schema=SCHEMA, stream=self.stream, state=state, last=checksum)
                db.execute("INSERT OR REPLACE INTO work_snapshots VALUES(?,?,?,?)",
                           (self.stream, seq, encode(snapshot), digest(snapshot)))
            return seq
