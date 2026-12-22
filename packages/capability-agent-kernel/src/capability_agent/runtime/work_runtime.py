"""Work routing and transactional model turns independent of chat history.

Adapters supply fresh authorization on every transition. The host owns all I/O.
A claim gives permission for one invocation only after the journal commit.
"""

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import uuid4

from .work_graph import (
    CITABLE, MAX_EDITS, MAX_NODES, RETIRED, Grant, InvalidPlan, NoContinuation, action_for, admit, carry_forward,
    bound_transfer, classify, closure, continuation, digest, encode, identifier, refs, require, revise, text, view,
    withdraw_observations,
)
from .work_journal import ACTIONS, WorkJournal, changes as event_changes, plan_transition
from .scheduling_policy import ON_REJECT, ROUTES
from . import work_acceptance, work_contract, work_reference


@dataclass(frozen=True)
class Access:
    """Opaque identities from trusted application state, never from model output."""

    session: str
    run: str
    lease: str
    authorization: str
    source: str
    grants: Mapping[str, Grant]
    publication: Mapping[str, str] | None = None
    # Direct host selections. A successful activation can change the set
    # visible to an otherwise identical request.
    selections: Mapping[str, dict] | None = None
    direct: frozenset[str] | None = None
    # These observations may guide a choice but cannot substantiate a finding.
    guidance: frozenset[str] = frozenset()
    # These direct operations have an application-owned result renderer.
    reports: frozenset[str] = frozenset()

    def binding(self):
        require(not self.reports or (self.direct is not None and self.reports <= self.direct
                and self.reports.isdisjoint(self.guidance)), "Invalid report grant")
        for rule in (self.selections or {}).values():
            require(isinstance(rule, dict) and not rule.keys() - {"until", "max_retries"}
                    and type(rule.get("max_retries", 0)) is int and rule.get("max_retries", 0) in (0, 1)
                    and ("until" not in rule or isinstance(rule["until"], str) and bool(rule["until"].strip())),
                    "Invalid direct selection policy")
        contracts = {k: v.version for k, v in self.grants.items()}
        if self.publication is not None:
            # Exact schemas may arrive after the first turn. Only expand the
            # frozen host publication, never an unrelated catalog.
            require(all(self.publication.get(k) == v for k, v in contracts.items()), "Contract outside publication")
            contracts = dict(self.publication)
        return dict(session=text(self.session), lease=text(self.lease), run=text(self.run),
                    authorization=text(self.authorization), source=text(self.source),
                    contracts=digest(contracts),
                    **({"guidance": sorted(self.guidance)} if self.guidance else {}),
                    **({"reports": sorted(self.reports)} if self.reports else {}),
                    **({"selections": deepcopy(dict(self.selections))} if self.selections is not None else {}),
                    **({"direct": sorted(self.direct)} if self.direct is not None else {}))


def _selection_exists(state, nodes, tool, fingerprint, rule):
    same = [row for row in nodes.values() if row["revision"] == state["revision"]
            and row["kind"] == "external" and not row.get("member_of")]
    changed = max((row.get("observed_at", 0) for row in same
                   if row["tool"] == rule.get("until") and row["status"] == "ok"
                   and (row["tool"], row["fingerprint"]) != (tool, fingerprint)), default=0)
    attempts = [row for row in same if row.get("frozen_selection") and row["recorded_at"] > changed
                and (row["tool"], row["fingerprint"]) == (tool, fingerprint)]
    return not work_reference.may_attempt(len(attempts), failed=all(row["status"] == "error" for row in attempts),
                                          retry=rule.get("max_retries", 0) == 1)


def _waiting(state):
    return sorted({row["request"] for row in state["nodes"].values() if row["status"] == "running"})


def _direct_key(tool, fingerprint):
    return digest(["direct", text(tool, 256), text(fingerprint)])


def _open_direct(state):
    # Keep request identity private. Invalidation removes the original
    # node's request pointer, so save the guard before changing revision.
    active = {row["request"]: _direct_key(row["tool"], row["fingerprint"])
              for row in state.get("nodes", {}).values() if row["kind"] == "external"
              and row["status"] in {"running", "unknown"} and not row.get("member_of")}
    return {**state.get("retired_direct", {}), **active}


def direct_guards(state) -> list[str]:
    """Host-only equality checks. No argument, result, action or permission transfers."""
    return sorted([*state.get("prior_direct", ()), *_open_direct(state).values()])


def blocked_selections(state, tool, fingerprints) -> set[str]:
    """Project the direct repeat guard. This does not grant access or reserve an action."""
    pending = set(direct_guards(state))
    rule = (state["binding"].get("selections") or {}).get(tool)
    attempted = {row["fingerprint"] for row in state["nodes"].values()
                 if row.get("tool") == tool and row.get("frozen_selection")}
    if not pending and not attempted:
        return set()
    return {fp for fp in fingerprints if (pending and _direct_key(tool, fp) in pending)
            or (rule is not None and fp in attempted and _selection_exists(state, state["nodes"], tool, fp, rule))}


def recovery_view(state) -> dict[str, Any]:
    """Separate known unsent decisions from calls whose outcomes need verification."""
    claim = state.get("claim")
    model = (state.get("interruption") or {}).get("model", "none")
    if claim:
        if claim.get("withdrawn"):
            model = "withdrawn"
        elif claim.get("permitted"):
            model = "permitted"
        elif "dispatch_owner" in claim:
            model = "queued" if "dispatch" in claim else "claimed"
        else:
            model = "unknown"  # Older streams lack a durable pre-send boundary.
    reads = len(set(state.get("unresolved", {}).values()))
    direct = len(direct_guards(state))
    return dict(reads=reads, direct=direct, model=model,
                unconfirmed=reads + direct + int(model in {"permitted", "unknown"}))


def _prior_query(row):
    """A clipped label cannot establish the scope of an independent read."""
    if row["kind"] == "read":
        query = encode(row["arguments"]).decode()
    else:
        query = row["receipt"].get("outline", {}).get("query_excerpt")
    if isinstance(query, str) and 0 < len(query) <= 512 and not query.endswith("…"):
        return query
    return None


def _expired(nodes, access):
    for key, row in nodes.items():
        if not row.get("rechecked") or row["status"] not in CITABLE:
            continue
        grant = access.grants.get(row["tool"])
        if not (grant and grant.reusable and grant.recheck and grant.recheck(row["receipt"]["ref"]) is True):
            yield key


@dataclass(frozen=True)
class _Review:
    """Issues visible at one watermark and the subset still waiting for peers."""

    issues: tuple[str, ...]
    joining: tuple[str, ...]
    ready: tuple[str, ...]
    guarded: tuple[str, ...]
    paused: dict[str, list[str]]


def _paused_inputs(nodes, key, cache, memo):
    """A suspended premise requires a decision even when another read is still running."""
    if key not in memo:
        status = classify(nodes, key, cache)
        if status == "suspended":
            memo[key] = {key}
        elif status == "waiting":
            row = nodes[key]
            # Ordering can prevent execution without making the predecessor
            # a source of evidence. Only trace paths that still block a start.
            memo[key] = {item for parent in [*row["depends"], *row.get("after", ())]
                         for item in _paused_inputs(nodes, parent, cache, memo)}
        else:
            memo[key] = set()
    return memo[key]


def _review(state) -> _Review:
    nodes = state["nodes"]
    # Recent is an event delta. An earlier local choice can consume that
    # delta without consuming a separate question's pending join.
    candidates = {k for k in set(state["recent"]).union(state.get("joining", ()))
                  if nodes[k]["status"] in {"gap", "partial", "conflict", "error", "unknown", "blocked"}}
    if not candidates:
        return _Review((), (), (), (), {})
    handled, guarded, cache = set(), set(), {}
    stops, memo = {}, {}
    for key, row in nodes.items():
        if row["status"] in RETIRED | {"blocked"}:
            continue
        sources = {p for p, expected in row.get("when", {}).items()
                   if p in candidates and nodes[p]["status"] == expected}
        if row.get("follow"):
            source = row["follow"]["node"]
            if source in candidates and nodes[source]["status"] == "partial":
                sources.add(source)
        if not sources:
            continue
        # Matching one condition is not proof the action can run. Retain
        # the source until dispatch or until another prerequisite rules it out.
        if row["status"] not in {"planned", "suspended"}:
            handled.update(sources)
        elif state["read_count"] < state["max_reads"]:
            paused = _paused_inputs(nodes, key, cache, memo)
            if paused:
                for source in sources:
                    stops.setdefault(source, set()).update(paused)
            elif classify(nodes, key, cache) in {"ready", "waiting"}:
                guarded.update(sources)
    issues = tuple(sorted(candidates - handled - guarded))
    joining = tuple(_awaiting_related(nodes, issues))
    held = set(joining)
    ready = tuple(key for key in issues if key not in held)
    return _Review(issues, joining, ready, tuple(sorted(guarded - handled)),
                   {key: sorted(stops[key]) for key in ready if key in stops})


def _ready(state):
    nodes, cache = state["nodes"], {}
    return [k for k in nodes if classify(nodes, k, cache) == "ready"]


def _awaiting_related(nodes, issues):
    """Join incomplete reads with their in-flight checks before requesting a judgment."""
    active = [row for row in nodes.values() if row["status"] == "running"]
    if not active:
        return []
    targets = {target for row in active for target in row.get("targets", ())}
    prerequisites = {key for row in active if not row.get("targets") for key in row["depends"]}
    # Without an explicit target, partial information belongs to the current
    # batch. A conflict, explicit gap or separate failure can still require
    # an early choice. Frozen inputs are checked again at admission.
    waiting = []
    for key in issues:
        row = nodes[key]
        if row["status"] not in {"partial", "error"}:
            continue
        if row.get("targets"):
            related = not targets.isdisjoint(row["targets"])
        else:
            # Two field reads of one original share an input even when
            # the caller did not label the question. Order is not an input.
            related = row["status"] == "partial" or not prerequisites.isdisjoint(row["depends"])
        if related:
            waiting.append(key)
    return waiting


class HandoffView(TypedDict):
    judgments: dict[str, dict[str, Any]]
    other_judgments: int
    other_unresolved: int


def handoff_view(nodes) -> HandoffView:
    """Project active business judgments only. History confers no execution or citation rights."""
    coverage = work_acceptance.question_reviews(nodes)
    unresolved = set(work_acceptance.outstanding(nodes, coverage))
    priority = {}
    for key, row in nodes.items():
        kind, status = row["kind"], row["status"]
        if kind in {"read", "external"} or status in RETIRED - {"refuted"}:
            continue
        if kind == "constraint" or key in unresolved:
            rank = 0
        elif status in {"refuted", "limited"}:
            rank = 1
        elif kind in {"finding", "decision"}:
            rank = 2
        else:
            rank = 3
        priority[key] = (rank, -row.get("recorded_at", 0), key)
    keep = sorted(priority, key=priority.__getitem__)[:16]
    judgments = {}
    for key in keep:
        row = nodes[key]
        entry = {k: row[k] for k in ("kind", "version", "text", "status", "author")}
        if key in coverage:
            entry["coverage"] = coverage[key]["status"]
        targets = [k for k in row.get("targets", ()) if k in keep]
        if targets:
            entry["targets"] = targets
        judgments[key] = entry
    return HandoffView(judgments=judgments, other_judgments=len(priority) - len(keep),
                       other_unresolved=len(unresolved.difference(keep)))


def _missing_reads(nodes):
    """Only an admitted receipt can discharge a required host read."""
    return sorted(k for k, row in nodes.items() if row.get("host_required")
                  and (row["status"] != "ok" or "receipt" not in row))


def _admit_read_plan(nodes, plan, access, scope, revision, position):
    """Install a closed graph of application-selected reads, without extending grants."""
    require(isinstance(plan, list) and len(plan) <= MAX_EDITS, "Expected a bounded read plan")
    jobs = []
    for step in plan:
        require(isinstance(step, dict) and type(step.get("required")) is bool
                and not step.keys() - {"id", "version", "tool", "arguments", "depends", "after",
                                       "bind", "purpose", "required"}
                and "tool" in step and identifier(step.get("id")) not in nodes,
                "Expected a new read with explicit required status")
        jobs.append({k: v for k, v in step.items() if k != "required"})
    # Validate in isolation. Previous revisions cannot supply implicit inputs.
    admitted = revise({}, jobs, grants=access.grants, scope=scope, revision=revision)
    require(len(nodes) + len(admitted) <= MAX_NODES, "Work graph full")
    for step in plan:
        admitted[step["id"]].update(host_required=step["required"], author="host", recorded_at=position)
    for row in nodes.values():
        row.pop("host_required", None)
    nodes.update(admitted)


def _resolved_limits(nodes, questions):
    """Identify prior limitations superseded by verified complete observations."""
    resolved = {k for item in nodes.values() if item["status"] == "resolved" for k in item["refs"]}
    resolved.update(work_contract.bound_reads(nodes))
    # A complete issued sequence supersedes its partial intermediate pages.
    for item in nodes.values():
        if item.get("follow") and item["status"] == "ok" and not item.get("part_of"):
            resolved.update(item.get("parts", []))
            resolved.add(item.get("start", item["follow"]["node"]))
    # Explicit resolutions on active supported findings backed by complete non-capability observations.
    for item in nodes.values():
        if item["kind"] == "finding" and item["status"] == "supported" and item.get("resolves"):
            if item["refs"] and all(
                    nodes[nodes[r].get("source_node", r)]["status"] == "ok"
                    and nodes[r].get("receipt", {}).get("outline", {}).get("relation") != "capability"
                    for r in item["refs"]):
                resolved.update(k for k in item["resolves"] if k in nodes and nodes[k]["status"] != "unknown")
    # Question-scoped non-unknown limited observations superseded by answered targets.
    for key, row in nodes.items():
        if (row["kind"] in {"read", "external"}
                and row["status"] in {"partial", "conflict", "gap", "blocked"}
                and row.get("targets")):
            observed_at = row.get("observed_at", row.get("recorded_at", 0))
            if all(
                (t in nodes and nodes[t]["status"] == "resolved")
                or (
                    questions.get(t, {}).get("status") == "answered"
                    and questions[t]["findings"]
                    and all(
                        key not in {nodes[r].get("source_node", r) for r in nodes[f]["refs"]}
                        and nodes[f].get("recorded_at", 0) >= observed_at
                        for f in questions[t]["findings"]
                    )
                )
                for t in row["targets"]
            ):
                resolved.add(key)
    superseded_findings = {
        key
        for key, row in nodes.items()
        if row["kind"] == "finding" and row["status"] == "limited" and row.get("targets")
        and all(
            (t in nodes and nodes[t]["status"] == "resolved")
            or (t in questions and key not in questions[t]["findings"])
            for t in row["targets"]
        )
    }
    return resolved, superseded_findings


def delivery_limits(nodes, questions=None):
    """Conservative coverage for a plain-text delivery without an explicit resolution."""
    questions = work_acceptance.question_reviews(nodes) if questions is None else questions
    outstanding = set(work_acceptance.outstanding(nodes, questions)) | set(_missing_reads(nodes))
    outstanding.difference_update(work_contract.bound_reads(nodes))
    resolved, superseded_findings = _resolved_limits(nodes, questions)
    return [k for k, row in nodes.items() if
            k in outstanding
            or row["kind"] == "finding" and row["status"] == "limited"
            and k not in resolved and k not in superseded_findings
            or k not in resolved and row["status"] in {"partial", "conflict", "gap", "unknown", "blocked"}]


def _related_observations(state, grants):
    """Only compare the complete group selected in the same decision."""
    nodes = state["nodes"]
    active = {k for name in ("focus", "recent", "working", "deferred") for k in state.get(name, ())}
    groups = {}
    for key, row in nodes.items():
        tool = row.get("tool")
        step = row.get("recorded_at")
        grant = grants.get(tool)
        if not step or not grant or not grant.reusable or not grant.relate:
            continue
        groups.setdefault((step, tool, tuple(sorted(row.get("targets", [])))), []).append(key)
    results = []
    # Bound local work as well as the material in the decision. Prefer fresh
    # groups. Never take the first few members of a larger group.
    inspected = 0
    for (_, tool, _), keys in sorted(groups.items(), reverse=True):
        if not 2 <= len(keys) <= 8 or not active.intersection(keys):
            continue
        keys.sort()
        rows = [nodes[k] for k in keys]
        if any(row["revision"] != state["revision"] or row["status"] != "ok"
               or row.get("contract", grants[tool].version) != grants[tool].version
               or any(row.get(k) for k in ("part_of", "member_of", "follow", "repeat", "region", "rechecked",
                                            "reused_from", "stopped"))
               or row["receipt"].get("outline", {}).get("reused_from") for row in rows):
            continue
        relate = grants[tool].relate
        if not relate:
            continue
        inspected += 1
        comparison = relate(tuple(row["receipt"]["ref"] for row in rows))
        if comparison and len(encode(comparison)) <= 2048:
            results.append({"refs": keys, "check": comparison})
        if inspected == 4:
            break
    return results


def _evidence_use(packet):
    """Present the same receipt limits used for admission and question coverage."""
    index = packet["index"]
    restricted = {k: index[k]["status"] for k in packet["eligible_refs"] if index[k]["status"] != "ok"}
    if not restricted:
        return None
    # A complete local selection can establish the selected fields even
    # when its original cannot establish coverage of the whole request.
    fields = {k: root for k in packet["eligible_refs"] if k not in restricted
              and (root := index[k].get("source_node")) in restricted}
    return {"restricted": restricted, **({"field_only": fields} if fields else {})}


def _decision_need(state, packet, trigger, questions, grants, window: _Review):
    """Separate new evidence from a closer look at old evidence or a repaired proposal."""
    nodes = state["nodes"]
    directions = [k for k, row in nodes.items() if row["kind"] == "decision" and row["status"] == "selected"]
    current = max(directions, key=lambda k: nodes[k].get("recorded_at", 0), default=None)
    changes = {"obtained": [], "expanded": [], "reused": [], "rechecked": [], "capabilities": [], "failed": []}
    seen_before = {}
    for key in state["recent"]:
        row = nodes[key]
        outline = row.get("receipt", {}).get("outline", {})
        if row.get("rechecked"):
            changes["rechecked"].append(key)
        elif row.get("same_view_as"):
            changes["reused"].append(key)
            seen_before[key] = row["same_view_as"]
        elif row.get("reused_from") or outline.get("reused_from"):
            changes["reused"].append(key)
        elif row["status"] not in CITABLE:
            changes["failed"].append(key)
        elif outline.get("relation") == "inspection":
            changes["expanded"].append(key)
        elif outline.get("relation") == "capability":
            changes["capabilities"].append(key)
        else:
            changes["obtained"].append(key)
    can_advance = {}
    consumed = {n["follow"]["node"] for n in nodes.values()
                if n.get("follow") and n["status"] not in RETIRED}
    for key in packet["eligible_refs"]:
        row = nodes[key]
        outline = row["receipt"].get("outline", {})
        if (key not in consumed and row["status"] in {"ok", "partial"} and "continuation_pointer" in outline
                and not row.get("part_of") and not row.get("stopped") and not row.get("reused_from")
                and not outline.get("reused_from")):
            target = outline.get("continuation_tool", row["tool"])
            pointer = outline["continuation_pointer"]
            grant = grants.get(target)
            if grant and grant.follow:
                # A newer status or revoked contract may supersede this offer
                # while the original observation remains valid history.
                action = grant.follow(row["receipt"]["ref"], pointer)
                if action and action.repeatable:
                    can_advance[key] = {"tool": target, "pointer": pointer}
    previous = state.get("selection")
    selection = None
    if previous and previous["revision"] == state["revision"]:
        # This is the model's actual action choice. It does not assert a
        # motive or a finding, even when the choice follows a failed read.
        current_versions = {k for k, v in previous["versions"].items()
                            if nodes[k]["version"] == v and nodes[k]["status"] != "invalidated"}
        actions = [key for key in previous["actions"] if key in current_versions]
        if actions:
            selection = dict(actions=actions, trigger=previous["trigger"],
                             seen=[key for key in previous["seen"] if key in current_versions],
                             judgments=[key for key in previous["judgments"] if key in current_versions])
            if current and nodes[current].get("recorded_at", 0) <= previous["through"]:
                current = None
    source_limits = {key: packet["index"][key]["outline"]["source_limits"]
                     for key in packet["eligible_refs"] if packet["index"][key].get("outline", {}).get("source_limits")}
    # Route attention by actual links and the committed event boundary. An
    # older gap stays visible without becoming a fresh request each turn.
    recent = set(state["recent"]).union(window.ready)
    review = {key: new for key, item in questions.items()
              if (new := [k for k in item["unreviewed"] if k in recent])}
    resolved, _ = _resolved_limits(nodes, questions)
    return {
        "trigger": trigger, "current_decision": current,
        "remaining_decisions": state["max_models"] - state["model_count"] - 1,
        **({"review": review} if review else {}),
        **({"source_limits": source_limits} if source_limits else {}),
        **({"questions": questions} if questions else {}),
        "seen_before": seen_before,
        "last_selection": selection,
        "can_advance": can_advance,
        "new": [k for k in state["recent"] if k not in changes["reused"]], **changes,
        "unresolved": packet["open"], "coverage_limits": delivery_limits(nodes, questions),
        "awaiting_related": list(window.joining),
        **({"ready_issues": list(window.ready)} if window.ready else {}),
        **({"awaiting_guard": list(window.guarded)} if window.guarded else {}),
        **({"paused_inputs": window.paused} if window.paused else {}),
        "counterevidence": [
            k for k, row in nodes.items()
            if row["status"] == "refuted"
            or row["status"] in {"partial", "gap", "conflict"} and k not in resolved
        ],
        "pending": [k for k, row in nodes.items() if row["status"] == "running"],
    }


def _transfer_choices(state, packet, grants, transfers):
    """Show a concrete optional action only for a live, unconsumed original.

    Never include bound arguments in the view. The choice is advisory. All
    contracts and receipt identities are checked again on dispatch.
    """
    if state["read_count"] >= state["max_reads"]:
        return {}
    nodes = state["nodes"]
    consumed = {(n["from_request"], n["tool"]) for n in nodes.values()
                if n.get("from_request") and n["status"] not in RETIRED}
    issued = {(nodes[k]["tool"], nodes[k]["receipt"]["ref"]) for k in packet["eligible_refs"]}
    choices = {}
    for key in packet["eligible_refs"]:
        row = nodes[key]
        source = grants.get(row["tool"])
        if (not source or row["status"] != "ok" or row.get("part_of") or row.get("stopped")
                or row.get("contract", source.version) != source.version or row.get("reused_from")
                or row["receipt"].get("outline", {}).get("reused_from")):
            continue
        for target, origins in sorted(transfers.items()):
            if row["tool"] not in origins or (key, target) in consumed:
                continue
            try:
                grant = grants[target]
                proposed = bound_transfer(row, grant)
                if grant.issued and (target, grant.issued(proposed.arguments)) in issued:
                    continue
            except InvalidPlan:
                continue
            choices.setdefault(key, []).append(target)
    return choices


def _signature(row, args, access):
    return digest([row["tool"], row["contract"], row["scope"], args,
                   access.run, access.source, access.authorization])


def _only_renames_visible_reads(state, claim, nodes, changes, access):
    """Reject only a new name for an already presented, host-reused plan."""
    if not changes or not claim["recent"] or state["recent"] or any(
            "tool" not in edit or edit["version"] for edit in changes):
        return False

    def identity(row):
        # An issued continuation or transfer can require a fresh request.
        # Never resolve it speculatively while reviewing an edit.
        grant = access.grants.get(row.get("tool"))
        if (not grant or not grant.reusable or row["kind"] != "read" or grant.version != row["contract"]
                or any(row.get(k) for k in ("bind", "repeat", "follow", "from_request", "part_of"))):
            return None
        return digest([_signature(row, row["arguments"], access), row.get("targets", []), row["depends"],
                       row.get("after", []), row.get("when", {}), row["text"]])

    visible = set()
    for key in claim["recent"]:
        row = state["nodes"][key]
        if (row["status"] != "ok" or not row.get("reused_from") or row.get("reused_from") != row.get("request")
                or row.get("same_view_as", key) not in claim.get("presented", ())):
            return False
        match = identity(row)
        if not match:
            return False
        visible.add(match)
    return all(identity(nodes[edit["id"]]) in visible for edit in changes)


def _advance(nodes, key, access):
    """Keep each receipt. Make the selected node ready for dependants only at the end."""
    row = nodes[key]
    follow = row.get("follow") or (dict(row["repeat"], node=key) if row.get("repeat") else None)
    if not follow or follow.get("max_steps", 1) == 1 or row["status"] not in {"ok", "partial"}:
        return key
    grant = access.grants[row["tool"]]
    parts = row.get("parts", [])
    try:
        action = continuation(row, dict(row, follow=follow), grant, dispatching=False)
    except NoContinuation:
        return key
    except InvalidPlan as error:
        nodes[key] = dict(row, stopped=str(error), status="partial")
        return key
    previous = [*parts, key, row.get("start", follow["node"])]
    signature = _signature(row, action.arguments, access)
    reason = None
    if not action.repeatable:
        reason = "Review the available actions"
    elif len(parts) + 1 >= follow["max_steps"] or len(nodes) >= MAX_NODES:
        reason = "Continuation budget reached"
    elif not action.fresh and any(nodes[k].get("fingerprint") == signature for k in previous):
        reason = "Repeated continuation"
    if reason:
        nodes[key] = dict(row, stopped=reason, status="partial")
        return key
    part = "part_" + uuid4().hex
    nodes[part] = dict(row, part_of=key, author="host")
    planned = {k: v for k, v in row.items()
               if k not in {"receipt", "request", "fingerprint", "reused_from", "stopped", "repeat"}}
    prior = {follow["node"]: nodes[follow["node"]]["status"]} if follow["node"] != key else {}
    nodes[key] = dict(planned, status="planned", start=row.get("start", follow["node"] if prior else part),
                      parts=[*parts, part], depends=sorted({*row["depends"], part}),
                      when={**row["when"], **prior, part: row["status"]},
                      follow=dict(follow, node=part), next_digest=digest(action.arguments))
    return part


def _continuing(state, window: _Review, grants):
    """Freeze only previously selected independent reads for a live local call."""
    nodes = state["nodes"]
    if not window.ready or not _waiting(state) or state["read_count"] >= state["max_reads"]:
        return {}

    def explicit(row):
        return row.get("targets") and all(
            nodes[t]["kind"] in {"goal", "question", "commitment"} and nodes[t]["status"] == "open"
            and nodes[t].get("recorded_at", 0) <= row.get("recorded_at", 0) for t in row["targets"])

    if not all(explicit(nodes[key]) for key in window.ready):
        return {}
    affected = {t for key in window.ready for t in nodes[key]["targets"]}
    protected = closure(nodes, [*affected, *window.ready])
    selected = {}
    for key, row in nodes.items():
        if row["kind"] != "read" or not explicit(row):
            continue
        if row["status"] != "planned" and not (row["status"] == "running" and (
                row.get("repeat") or row.get("follow") or {}).get("max_steps", 1) > 1):
            continue
        grant = grants.get(row["tool"])
        if not grant or not grant.reusable or row["contract"] != grant.version:
            continue
        inputs = closure(nodes, [key, *row["targets"]])
        if inputs & protected or any(affected.intersection(nodes[k].get("targets", ())) or
                nodes[k]["status"] in {"running", "planned"} and not explicit(nodes[k]) for k in inputs):
            continue
        selected[key] = digest(row)
    return selected


def _route(state, capacity, window: _Review | None = None, *, during=None) -> dict[str, Any]:
    if during is not None:
        claim = state.get("claim")
        require(state.get("status") == "active" and claim and claim["request"] == during
                and claim["revision"] == state["revision"] and claim.get("permitted") is True
                and not claim.get("withdrawn") and claim["dispatch_owner"] == digest(state["binding"]),
                "No live decision for independent reads")
    if not state:
        return {"action": "new"}
    if state["status"] != "active":
        return {"action": state["status"], "result": state.get("result")}
    if (target := work_acceptance.report_target(state)) is not None:
        return {"action": "report", "target": target, "through": state["seq"]}
    output = work_acceptance.output_route(state)
    if output == "publish":
        return {"action": "direct", "through": state["seq"]}
    if output == "limited":
        return {"action": "limited", "reason": "output_incomplete"}
    mode = "parallel" if during is not None else "occupied" if state["claim"] else "ordinary"
    # An occupied slot is independent of every graph and budget input.
    pending = [] if mode == "occupied" else _waiting(state)
    ready = [] if mode == "occupied" else _ready(state)
    if during is not None:
        ready = [key for key in ready if key in state["claim"].get("continuing", {})]
    can_run = bool(ready) and len(pending) < capacity and state["read_count"] < state["max_reads"]
    held = (state.get("repair") or {}).get("stage") == "held"
    budget = max(0, min(2, state["max_models"] - state["model_count"]))
    action, with_issue = ROUTES[mode, can_run, held, bool(pending), budget]
    if action != with_issue:
        # Only construct the review when it can change the decision.
        window = window or _review(state)
        if window.ready:
            action = with_issue
    if action == "execute":
        return {"action": "execute", "ready": ready}
    if action == "wait":
        return {"action": "wait", "requests": [state["claim"]["request"]] if state["claim"] else pending}
    if action == "limited":
        return {"action": "limited", "reason": "no_progress" if held else "model_budget"}
    require(action == "model" and mode == "ordinary", "Invalid scheduling decision")
    window = window or _review(state)
    # A reused partial window can still report the same gap. A new
    # failure or an earlier issue now ready for review takes priority.
    if not state["wake"] and not pending and not ready and set(window.ready).issubset(state["recent"]):
        received = [state["nodes"][k] for k in state["recent"]]
        if received and all(r.get("reused_from") and r["status"] == "ok" for r in received):
            return {"action": "model", "reason": "reconsider"}
        if any(r.get("same_view_as") or (r.get("region") and r.get("reused_from")) for r in received) and all(
                r.get("same_view_as") or r.get("reused_from") or
                r.get("receipt", {}).get("outline", {}).get("reused_from") for r in received):
            return {"action": "model", "reason": "reconsider"}
        if not window.ready and received and all(
                r["status"] == "ok" and r.get("receipt", {}).get("outline", {}).get("relation") == "capability"
                for r in received):
            return {"action": "model", "reason": "capability"}
    return {"action": "model", "reason": state["wake"] or (
        "exception" if window.ready else "read_budget" if ready else "synthesis")}


def _answer(nodes, answer):
    require(isinstance(answer, dict) and not answer.keys() - {"text", "refs", "outcome", "limits"},
            "Invalid delivery")
    outcome = answer.get("outcome", "complete")
    require(outcome in ("complete", "limited", "needs_input"), "Invalid outcome")
    basis = refs(answer.get("refs", []), nodes, MAX_NODES)
    require(all(nodes[k]["status"] in CITABLE and "receipt" in nodes[k] for k in basis), "Unverified citation")
    outstanding = set(work_acceptance.outstanding(nodes, work_acceptance.question_reviews(nodes))) | set(_missing_reads(nodes))
    limits = refs(answer.get("limits", []), nodes, MAX_NODES)
    outstanding.difference_update(work_contract.bound_reads(nodes))
    work_acceptance.require_gaps(outstanding, outcome, limits)
    require(not any(r["status"] == "running" for r in nodes.values()), "Pending requests")
    require(not any(classify(nodes, k) == "ready" for k in nodes) or outcome != "complete", "Pending reads")
    return dict(text=text(answer.get("text"), 262144), outcome=outcome, limits=limits,
                references={k: nodes[k]["receipt"]["ref"] for k in basis})


def _affected_changed(state, claim):
    affected = set(claim["affected"])
    return any(affected.intersection(state["nodes"][k].get("targets", ())) for k in state["recent"])


def _check_local_edits(state, claim, nodes, edits):
    """Validate additional inputs selected during a local decision.

    Pending work is visible for planning. If its inputs changed during
    this call, the model cannot resolve it or use it as a basis.
    Ordering alone does not convey evidence.
    """
    # Revising an upstream input can also invalidate a read the proposal
    # did not name. Its owner still needs to settle the original request.
    for key, previous in state["nodes"].items():
        if nodes[key]["status"] == "invalidated" and previous["status"] != "invalidated":
            require(previous["status"] != "running" and previous.get("observed_at", 0) <= claim["through"],
                    "Cannot invalidate a concurrent read. Review the original result first.")
    if not state["recent"]:
        return
    changed = set(state["recent"])
    arrivals = [state["nodes"][key] for key in state["recent"]]
    changed.update(t for row in arrivals for t in row.get("targets", ()))
    changed.update(row["part_of"] for row in arrivals if "part_of" in row)
    for key in claim.get("joining", ()):
        waiting = state["nodes"][key]
        if not waiting.get("targets") and (waiting["status"] == "partial" or any(
                not row.get("targets") and set(waiting["depends"]).intersection(row["depends"]) for row in arrivals)):
            changed.add(key)
    todo = [item["id"] for item in edits]
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        require(key not in changed, "Affected observations changed")
        seen.add(key)
        row = nodes[key]
        for field in ("targets", "depends", "refs", "diagnostics", "resolves"):
            todo.extend(row.get(field, ()))


def _annotate(nodes, records, claim, state, access, external, *, final=False):
    """Admit business judgments without allowing any additional operation."""
    # One decision may have eight questions and sixteen findings.
    require(isinstance(records, list) and 0 < len(records) <= 25
            and len(nodes) + len(records) + len(external) <= MAX_NODES, "Invalid record")
    reserved = {c["id"] for c in external}
    reserved.update(row["receipt"]["ref"] for row in nodes.values() if "receipt" in row)
    remaining = {"decision": 1, "question": 8, "finding": 16}
    for item in records:
        require(isinstance(item, dict) and item.get("kind") in ("decision", "finding", "question")
                and not item.keys() - {"kind", "status", "text", "refs", "diagnostics", "id", "version", "targets", "quote", "resolves"}
                and item.get("version") == 0 and identifier(item.get("id")) not in reserved
                and (item["kind"] != "question" or item.get("status") == "open")
                and (item["kind"] != "decision" or item.get("status") == "selected"), "Invalid judgment")
        remaining[item["kind"]] -= 1
        require(remaining[item["kind"]] >= 0, "Too many statements of one kind")
        if final:
            require(item["kind"] != "decision", "Only assessments may accompany final delivery")
            if item["kind"] == "question":
                require(any(isinstance(r, dict) and r.get("kind") == "finding" and isinstance(r.get("targets"), list)
                            and item["id"] in r["targets"] for r in records), "Unassessed final question")
        for field in ("refs", "diagnostics", "resolves"):
            for key in refs(item.get(field, []), claim["inputs"]):
                require(nodes[key] == state["nodes"][key], "Judgment basis changed")
    annotated = revise(nodes, records, grants=access.grants, scope=state["scope"], revision=state["revision"])
    _check_local_edits(state, claim, annotated, records)
    return annotated


def _lifecycle(state, kind, updates, details):
    """Derive the host lifecycle from a domain-neutral event, before any I/O."""
    require(not {"status", "revision"} & updates.keys(), "Lifecycle fields belong to the host")
    require(state or kind == "instruction", "Work must start with an instruction")
    after = {**state, **updates}
    if kind == "instruction" or kind == "handoff" and details.get("reset"):
        require(kind == "instruction" or state.get("status") != "interrupted",
                "Interrupted work needs a new instruction")
        if state.get("interruption"):
            after["interruption"] = None
        parent = state or updates.get("predecessor") or {}
        cancelled = kind == "handoff" and state["status"] == "cancelled"
        after.update(revision=parent.get("revision", 0) + 1, claim=None, result=None,
                     status="cancelled" if cancelled else "active")
    elif kind in {"retired_confirmed", "handoff"}:
        require(state, "No work to reconcile")
    else:
        require(state.get("status") == "active", "Work is not active")
        if kind == "interrupted":
            after.update(status="interrupted", claim=None)
        elif kind == "cancelled":
            after.update(status="cancelled", claim=None)
        elif kind in {"delivery", "model_timeout"} or kind == "decision" and "result" in updates:
            after["status"] = "done"
        elif kind not in {"dispatch", "observed", "withdrawn", "model_claim", "model_queue",
                          "model_permit", "model_superseded", "decision", "inspect", "rejected", "model_failure"}:
            raise InvalidPlan("Unknown work event")
        if kind in {"decision", "inspect", "rejected", "model_failure", "model_timeout"}:
            after["claim"] = None
    return after


class Work:
    def __init__(self, journal: WorkJournal, authorize: Callable[[], Access | None], *,
                 max_models=64, max_reads=256):
        self.journal = journal
        self.authorize = authorize
        require(type(max_models) is int and 0 < max_models <= 1024 and type(max_reads) is int
                and 0 < max_reads <= 4096, "Invalid invocation budget")
        self.max_models = max_models
        self.max_reads = max_reads

    def _access(self) -> Access:
        access = self.authorize()
        if not access:
            raise PermissionError("Work grant expired")
        return access

    def _load(self, *, transfer=False) -> tuple[dict[str, Any], Access]:
        access = self._access()
        state = self.journal.load()
        if state and not transfer and state["binding"] != access.binding():
            raise PermissionError("Work ownership changed")
        return state, access

    def _commit(self, state, updates, kind, **details):
        if "nodes" in updates:
            updates = dict(updates, nodes=work_contract.reconcile(updates["nodes"]))
        # Neither request IDs nor queue, permit or retry bookkeeping open
        # a new repair cycle. Only changes to the work can do that.
        delta = event_changes(state, updates) if kind == "decision" else updates
        planned, progress = plan_transition(state, kind, delta, details)
        if planned is not None:
            updates = dict(updates, planned=planned)
        if progress:
            if state.get("repair"):
                updates = dict(updates, repair=None)
            if kind in {"dispatch", "observed", "retired_confirmed"} and state.get("wake") in {"repair", "replan"}:
                updates = dict(updates, wake=None, diagnostic=None)
        if "result" in updates and "acceptance_policy" in state.get("scope", {}):
            result = updates["result"]
            review = work_acceptance.assess(state, updates.get("nodes", state["nodes"]), result)
            updates = dict(updates, result=dict(result, acceptance=review))
        after = _lifecycle(state, kind, updates, details)
        current = self._access()
        if after["binding"] != current.binding():
            raise PermissionError("Work grant changed")
        if kind in {"model_claim", "model_permit", "delivery", "decision", "dispatch", "model_timeout"}:
            require(not any(_expired(after["nodes"], current)),
                    "The rechecked observation changed. Verify the affected scope again.")
        return self.journal.append(state, after, kind, details)

    def _prepare(self):
        state, access = self._load()
        if state.get("status") == "active" and not state["claim"]:
            expired = list(_expired(state["nodes"], access))
            if expired:
                nodes = withdraw_observations(state["nodes"], expired)
                retain = {field: [k for k in state.get(field, ()) if nodes[k]["status"] != "invalidated"]
                          for field in ("focus", "recent", "working", "deferred", "joining")}
                self._commit(state, dict(nodes=nodes, **retain, wake="revalidate", history=None,
                                         diagnostic="Rechecked observations changed. Review the affected work."),
                             "withdrawn", sources=expired)
                return self._load()
        return state, access

    def attach(self, *, expected):
        """The application grants an explicit takeover. Fence the old lease."""
        state, access = self._load(transfer=True)
        require(state and expected == state["seq"], "Stale handoff")
        binding = access.binding()
        previous = state["binding"]
        reset = any(binding.get(k) != previous.get(k)
                    for k in ("run", "source", "authorization", "contracts", "selections", "direct"))
        updates: dict[str, Any] = {"binding": binding}
        if reset:
            nodes = carry_forward(state["nodes"], state["scope"], [], access.grants, reset=True)
            updates.update(nodes=nodes, focus=[], recent=[], working=[], deferred=[], joining=[], wake="revalidate", history=None,
                           retired_direct={}, prior_direct=direct_guards(state),
                           unresolved={}, diagnostic=None, correction=None, selection=None)
        return self._commit(state, updates, "handoff", reset=reset)

    def instruct(self, identity, instruction, *, scope, expected, carry=None, predecessor=None, prior_direct=None,
                 read_plan=None, requirements=None, source_text=None):
        state, access = self._load()
        text(identity, 256)
        text(instruction, 262144)
        require(isinstance(scope, dict) and len(scope) <= 32 and all(
            identifier(k) and text(v) for k, v in scope.items()), "Invalid instruction scope")
        carry = [] if carry is None else carry
        require(prior_direct is None or predecessor and isinstance(prior_direct, list) and all(
                isinstance(key, str) and len(key) == 64 and not set(key) - set("0123456789abcdef")
                for key in prior_direct), "Invalid inherited action guard")
        applied = {}
        if source_text is not None:
            text(source_text, 262144)
            require(instruction.endswith(source_text), "Instruction source is absent")
            applied = dict(content=digest([identity, source_text]), through=state.get("seq", 0) + 1)
        signature = digest([instruction, scope, carry] + ([predecessor] if predecessor else [])
                           + ([{"source": applied["content"]}] if applied else [])
                           + ([prior_direct] if prior_direct else [])
                           + ([{"read_plan": read_plan}] if read_plan is not None else [])
                           + ([{"requirements": requirements}] if requirements is not None else []))
        old = state.get("instructions", {}).get(identity)
        if old:
            require(old["digest"] == signature, "Instruction identity changed")
            return old["revision"]
        require(type(expected) is int and state.get("revision", 0) == expected, "Stale instruction")
        require(len(state.get("instructions", {})) < 256, "Instruction capacity reached")
        nodes = carry_forward(state.get("nodes", {}), scope, carry, access.grants)
        if predecessor is not None:
            require(not state and isinstance(predecessor, dict)
                    and set(predecessor) == {"work_id", "run", "revision", "through", "digest"}
                    and all(text(predecessor[k], 256) for k in ("work_id", "run", "digest"))
                    and all(type(predecessor[k]) is int and predecessor[k] > 0 for k in ("revision", "through")),
                    "Invalid work predecessor")
        revision = (predecessor["revision"] if predecessor else expected) + 1
        if read_plan is not None:
            _admit_read_plan(nodes, read_plan, access, scope, revision, state.get("seq", 0) + 1)
        if requirements is not None:
            work_contract.amend(nodes, requirements, identity=identity, instruction=instruction,
                                revision=revision, through=state.get("seq", 0) + 1)
        # Without an explicit replacement, carry_forward invalidates affected
        # inputs but retains their requirements. Never replay work on correction.
        previous = predecessor or state.get("predecessor")
        work_id = (predecessor or state).get("work_id") or "work-" + uuid4().hex
        updates = dict(binding=access.binding(), instruction=instruction, scope=scope, action_contract=ACTIONS,
                       work_id=work_id, predecessor=previous,
                       correction=dict(through=state["seq"], revision=state["revision"]) if state else None,
                       instructions={**state.get("instructions", {}),
                                     identity: dict(digest=signature, revision=revision, **applied)},
                       nodes=nodes, focus=[], recent=[], working=[], deferred=[], joining=[],
                       diagnostic=None, history=None, selection=None,
                       settled=state.get("settled", {}), unresolved=state.get("unresolved", {}),
                       retired_direct=_open_direct(state), prior_direct=state.get("prior_direct", prior_direct or []),
                       model_count=state.get("model_count", 0), read_count=state.get("read_count", 0),
                       max_models=self.max_models, max_reads=self.max_reads,
                       wake="correction" if state else "handoff" if predecessor else "instruction")
        self._commit(state, updates, "instruction", identity=identity)
        return revision

    def next(self, capacity=1, *, during=None):
        require(type(capacity) is int and capacity > 0, "Invalid capacity")
        return _route(self._prepare()[0], capacity, during=during)

    def contract_view(self):
        state, _ = self._prepare()
        require(state, "No instruction")
        return work_contract.project(state)

    def snapshot(self):
        state, _ = self._load()
        return {k: state[k] for k in ("seq", "status", "revision", "model_count", "read_count") if k in state}

    def history(self, key, through):
        """Inspect a previous judgment as history, with no executable data or old evidence."""
        state, access = self._load()
        require(key in state["nodes"] and type(through) is int and 0 < through <= state["seq"],
                "Invalid history reference")
        old = self.journal.load(at=through)
        require(old["binding"]["authorization"] == access.authorization
                and old["binding"]["source"] == access.source, "History is outside current permission")
        row = old["nodes"].get(key)
        require(row and row["kind"] not in {"read", "external"}, "Historical judgment not found")
        return {"historical": True, "id": key, "through": through,
                **{k: row[k] for k in ("kind", "version", "revision", "status", "text", "author")}}

    def _independent(self, state, access):
        """Uncommitted leads from the last instruction. Never expose superseded results."""
        prior = state.get("correction")
        if not prior:
            return {}
        old = self.journal.load(at=prior["through"])
        if (old["binding"] != access.binding() or old["revision"] != prior["revision"]
                or old["work_id"] != state["work_id"]):
            return {}
        # A reissued read may already have an admitted receipt in this revision.
        # Match its host identity, never the text or argument resemblance.
        adopted = set()
        for current in state["nodes"].values():
            if (current["kind"] in {"read", "external"} and current["status"] == "ok"
                    and current["revision"] == state["revision"]):
                origin = current["receipt"].get("outline", {}).get("reused_from")
                if isinstance(origin, str) and origin:
                    adopted.add((current["tool"], origin))
        candidates = {}
        for key, row in old["nodes"].items():
            if ("host_required" in row or row["kind"] not in {"read", "external"} or row["status"] != "ok" or row["depends"]
                    or row.get("member_of") or row.get("part_of") or row.get("follow") or row.get("repeat")
                    or row["receipt"].get("outline", {}).get("continuation_pointer")
                    or state["nodes"][key]["status"] != "invalidated" or row["revision"] != prior["revision"]
                    or state["nodes"][key]["version"] != row["version"] + 1
                    or state["nodes"][key]["revision"] != row["revision"] or _prior_query(row) is None):
                continue
            receipt = row["receipt"]
            origin = receipt.get("outline", {}).get("reused_from") or receipt["ref"]
            if isinstance(origin, str) and (row["tool"], origin) in adopted:
                continue
            grant = access.grants.get(row["tool"])
            if (grant and grant.reusable and grant.recheck and grant.scope is None
                    and row.get("contract", grant.version) == grant.version
                    and grant.recheck(row["receipt"]["ref"]) is True):
                candidates[key] = row
        return candidates

    def _recheck(self, state, claim, access, selection):
        nodes = state["nodes"]
        keys = refs(selection, claim.get("candidates", {}))
        if not keys:
            return nodes
        available = self._independent(state, access)
        nodes = dict(nodes)
        for key in keys:
            row = available.get(key)
            if row is None or digest(row) != claim["candidates"][key]:
                raise InvalidPlan("The previous observation is no longer current. Read the selected scope again.")
            # Keep the original request and receipt identity. New scope
            # adoption is its own revision and never revives a descendant.
            renewed: dict[str, Any] = dict(row, scope=state["scope"], version=nodes[key]["version"] + 1,
                                           revision=state["revision"], rechecked=state["correction"],
                                           recorded_at=state["seq"] + 1, author="host", targets=[])
            if row["kind"] == "read":
                renewed.update(after=[], fingerprint=_signature(renewed, row["arguments"], access))
            nodes[key] = renewed
        return nodes

    def cancel(self):
        state, _ = self._load()
        if state.get("status") == "active":
            self._commit(state, {}, "cancelled")

    def interrupt(self, *, owner, reason):
        """Record an exited executor. This path can only take authority away.

        The execution grant may already be revoked. The host must retain its
        original binding digest. Compare-and-append fences a concurrent owner.
        """
        state = self.journal.load()
        require(bool(state) and owner == digest(state["binding"]), "Interrupted work changed owner")
        if state["status"] != "active":
            return False
        record = dict(owner=owner, through=state["seq"], reason=reason,
                      ticket=digest(state["claim"]), model=recovery_view(state)["model"])
        after = _lifecycle(state, "interrupted", dict(interruption=record), {})
        self.journal.append(state, after, "interrupted", {})
        return True

    def claim(self, *, capacity=1, historical=None, capabilities=None, inputs=None, managed=False):
        require(type(capacity) is int and capacity > 0, "Invalid capacity")
        state, access = self._prepare()
        require(state.get("status") == "active" and not state["claim"], "No model decision due")
        window = _review(state)
        route = _route(state, capacity, window)
        require(route["action"] == "model", "No model decision due")
        nodes = state["nodes"]
        attention = list(dict.fromkeys([*state["recent"], *window.ready]))
        packet = view(nodes, focus=state["focus"], recent=attention,
                      working=state.get("working", ()), deferred=state.get("deferred", ()))
        guides = [k for k in packet["eligible_refs"] if nodes[k].get("tool") in access.guidance]
        if guides:
            packet["guidance_refs"] = guides
            packet["eligible_refs"] = [k for k in packet["eligible_refs"] if k not in guides]
        questions = work_acceptance.question_reviews(nodes)
        for key, coverage in questions.items():
            packet["objects"][key]["coverage"] = coverage["status"]
        packet["open"] = work_acceptance.outstanding(nodes, questions)
        reported = {k: {field: row[field] for field in ("text", "status", "refs", "diagnostics", "targets", "resolves") if field in row}
                    for k, row in nodes.items() if row["kind"] == "finding" and row["status"] != "invalidated"}
        for key in reported:
            packet["objects"].pop(key, None)
        packet["findings"] = reported
        packet["decision_need"] = _decision_need(state, packet, route["reason"], questions, access.grants, window)
        if state.get("planned"):
            packet["decision_need"]["planned"] = True
        if missing := _missing_reads(nodes):
            packet["decision_need"]["required_reads"] = missing
        confirmed = {k: {"required": rule["required"], "read": rule["read"]}
                     for k, row in nodes.items() if (rule := row.get("host_requirement"))
                     and row["status"] == "open"}
        if confirmed:
            packet["decision_need"]["confirmed_requirements"] = confirmed
        if state.get("repair"):
            packet["decision_need"]["recovery"] = {
                key: state["repair"][key] for key in ("stage", "since", "repeated", "attempts")
                if key in state["repair"]}
        unconfirmed = len(state.get("prior_direct", ())) + len(_open_direct(state).keys() - set(_waiting(state)))
        if unconfirmed:
            packet["decision_need"]["unconfirmed_direct"] = unconfirmed
        evidence = _evidence_use(packet)
        if evidence:
            packet["decision_need"]["evidence"] = evidence
        # Record exactly which summaries this request contains. A locator
        # alone neither presents the result nor establishes a finding.
        presented = [k for k, item in packet["observations"].items() if "summary" in item]
        deferred = packet.pop("deferred")
        if deferred:
            packet["decision_need"]["deferred"] = deferred
        relations = _related_observations(state, access.grants)
        if relations:
            packet["decision_need"]["relations"] = relations
        candidates = self._independent(state, access)
        if candidates:
            packet["prior_scope"] = {**state["correction"], "candidates": {
                k: dict(tool=r["tool"], purpose=r["text"][:160], query_excerpt=_prior_query(r))
                for k, r in candidates.items()},
                "notice": "Previous requests only. Check their scope against the correction. "
                          "Select independent unchanged items with recheck. Prior values are not evidence."}
        if state["recent"] and not packet["decision_need"]["new"]:
            packet["reuse"] = {"originals": {k: (nodes[nodes[k]["same_view_as"]]["receipt"]["ref"]
                                            if nodes[k].get("same_view_as") else nodes[k].get("reused_from") or
                                            nodes[k]["receipt"]["outline"]["reused_from"]) for k in state["recent"]},
                               "notice": "All reads reused existing observations. No new data was obtained. "
                                         "Read a saved field, revise the question or answer with the known limitations."}
        if state.get("predecessor"):
            if historical is not None and digest(historical) == state["predecessor"]["digest"]:
                packet["historical_work"] = historical
            else:
                packet["historical_work"] = {"status": "unavailable", "revalidate": True}
        packet.update(reason=route["reason"], revision=state["revision"], through=state["seq"],
                      instruction=state["instruction"], scope=state["scope"], issues=list(window.issues),
                      grants=sorted(access.grants), diagnostic=state["diagnostic"],
                      remaining_reads=state["max_reads"] - state["read_count"])
        # An application may describe unselected alternatives. Include
        # that view in the claim digest without deriving grants from it.
        if capabilities:
            packet["capabilities"] = deepcopy(capabilities)
        if inputs:
            packet["inputs"] = deepcopy(inputs)
        if state.get("history"):
            packet["history"] = self.history(**state["history"])
        bindings = {k: {"inputs": dict(v.inputs), "outputs": dict(v.outputs)}
                    for k, v in access.grants.items() if v.inputs or v.outputs}
        if bindings:
            packet["bindings"] = bindings
        transfers = {key: sorted(v.transfers.keys() & access.grants.keys()) for key, v in access.grants.items()
                     if v.transfers.keys() & access.grants.keys()}
        if transfers:
            packet["transfers"] = transfers
            options = _transfer_choices(state, packet, access.grants, transfers)
            if options:
                packet["decision_need"]["can_execute"] = options
        # Ongoing reads are explicitly *not* a basis. Their independent results may
        # arrive during this decision, but cannot be cited or silently finalized.
        continuing = _continuing(state, window, access.grants) if managed else {}
        if continuing:
            packet["decision_need"]["continuing"] = sorted(continuing)
        frozen = {k: digest(row) for k, row in nodes.items() if row["status"] != "running" and k not in continuing}
        request = "model-" + uuid4().hex
        affected = {target for k in window.ready for target in nodes[k].get("targets", [])}
        packet["affected"] = sorted(affected)
        claim = dict(request=request, revision=state["revision"], through=state["seq"],
                     presented=presented, deferred=deferred,
                     affected=packet["affected"], recent=state["recent"],
                     ready_issues=list(window.ready), joining=[*window.joining, *window.guarded],
                     candidates={k: digest(r) for k, r in candidates.items()},
                     reason=route["reason"], inputs=frozen, digest=digest(packet))
        if managed:
            claim["dispatch_owner"] = digest(state["binding"])
        if continuing:
            claim["continuing"] = continuing
        if relations:
            claim["relations"] = relations
        if evidence:
            claim["evidence"] = evidence
        self._commit(state, dict(claim=claim, recent=[], wake=None, diagnostic=None,
                                 model_count=state["model_count"] + 1), "model_claim", capacity=capacity)
        return {"request": request, "view": packet, "digest": claim["digest"]}

    @staticmethod
    def _claimed(state, request, *, response=False):
        claim = state.get("claim")
        require(claim and not claim.get("withdrawn") and request == claim["request"] and state["revision"] == claim["revision"]
                and state["status"] == "active", "Model request no longer owns this decision")
        require(all(key in state["nodes"] and digest(state["nodes"][key]) == fingerprint
                    for key, fingerprint in claim["inputs"].items()), "Decision inputs changed")
        if response and ("dispatch_owner" in claim or "dispatch" in claim):
            require(claim.get("permitted") is True and claim.get("dispatch_owner") == digest(state["binding"]),
                    "No current send permission for this response")
        return claim

    def deliver_timeout(self, request, dispatch, build_answer):
        """Seal the live permit with a host-only result. No model response is admitted."""
        state, _ = self._load()
        claim = self._claimed(state, request, response=True)
        require(claim.get("dispatch") == text(dispatch, 128) and claim.get("permitted") is True
                and not state["recent"] and not state["unresolved"] and not direct_guards(state)
                and state["scope"].get("acceptance_policy") == work_acceptance.POLICY,
                "Cannot deliver from this model timeout")
        answer = build_answer(deepcopy(state["nodes"]))
        result = _answer(state["nodes"], answer)
        require(result["outcome"] == "limited" and result["references"], "Missing partial delivery")
        record = dict(owner=digest(state["binding"]), reason="timeout", through=state["seq"],
                      ticket=digest(claim), model="permitted")
        self._commit(state, dict(interruption=record, result=result), "model_timeout",
                     request=request, dispatch=dispatch)
        return result["text"]

    def fail_model(self, request, reason):
        state, _ = self._load()
        self._claimed(state, request)
        require(reason in ("confirmed_failure", "confirmed_not_sent"), "Verify the pending request first")
        self._commit(state, dict(wake="retry", diagnostic=reason,
                                 recent=state["claim"]["recent"] + state["recent"]),
                     "model_failure", request=request)

    def bind_dispatch(self, request, dispatch):
        """Link a queue reservation to its pre-existing decision. A retry needs a new claim."""
        state, _ = self._load()
        claim = self._claimed(state, request)
        text(dispatch, 128)
        require("dispatch" not in claim, "Model already queued")
        require(claim.get("dispatch_owner") == digest(state["binding"]), "Not the original queue owner")
        self._commit(state, dict(claim=dict(claim, dispatch=dispatch)), "model_queue",
                     request=request, dispatch=dispatch)

    def _dispatch_claim(self, request, dispatch, view_digest):
        state, access = self._load()
        claim = self._claimed(state, request)
        require("dispatch" in claim and claim["dispatch"] == dispatch and claim["digest"] == view_digest
                and claim.get("dispatch_owner") == digest(state["binding"]), "Invalid dispatch permission")
        return state, access, claim

    def withdraw_dispatch(self, request, dispatch, view_digest):
        """Only the trusted pre-send hook can confirm a pending instruction stopped this call."""
        state, _, claim = self._dispatch_claim(request, dispatch, view_digest)
        # Hold the old request closed until the actual instruction is
        # admitted. A crash in between must not wake the old instruction.
        self._commit(state, dict(claim=dict(claim, withdrawn=True)), "model_superseded",
                     request=request, dispatch=dispatch, reason="instruction_pending", sent=False)

    def permit_dispatch(self, request, dispatch, view_digest) -> bool:
        """Commit before the trusted transport can send. A lost reply is not a retry grant."""
        state, access, claim = self._dispatch_claim(request, dispatch, view_digest)
        require(not claim.get("permitted"), "Consumed dispatch permission")
        if _affected_changed(state, claim) or any(_expired(state["nodes"], access)):
            # The transport is still waiting for this answer. No provider
            # invocation has begun, so a fresh decision is safe.
            self._commit(state, dict(claim=None, wake="revalidate",
                                     recent=list(dict.fromkeys([*claim["recent"], *state["recent"]]))),
                         "model_superseded", request=request, dispatch=dispatch, reason="inputs_changed", sent=False)
            return False
        self._commit(state, dict(claim=dict(claim, permitted=True)), "model_permit",
                     request=request, dispatch=dispatch, through=claim["through"],
                     revision=claim["revision"], digest=claim["digest"])
        return True

    def reject(self, request, diagnostic):
        state, _ = self._load()
        claim = self._claimed(state, request, response=True)
        diagnostic = text(diagnostic)
        previous = state.get("repair") or {}
        stage = ON_REJECT[previous.get("stage", "clear"), bool(state["recent"])]
        # A proposal made before a concurrent receipt did not get a chance
        # to consider it. Charge no failed correction to the new view.
        recovery = None if stage == "clear" else dict(
            stage=stage, since=previous.get("since", claim["through"]), constraint=digest(diagnostic),
            repeated=previous.get("constraint") == digest(diagnostic))
        self._commit(state, dict(wake="replan" if recovery and stage == "replan" else "repair",
                                 repair=recovery, diagnostic=diagnostic,
                                 recent=list(dict.fromkeys([*claim["recent"], *state["recent"]]))),
                     "rejected", request=request, recovery=stage if recovery else "changed")

    def check_assessments(self, request, records):
        """Validate an explicit delivery before issuing the terminal receipt. Commit nothing here."""
        state, access = self._load()
        claim = self._claimed(state, request, response=True)
        _annotate(state["nodes"], records, claim, state, access, (), final=True)

    def decide(self, request, proposal, *, external=(), records=None, build_answer=None, require_assessments=False,
               fallback_questions=None):
        """Accept model edits and host-attested direct calls together, or none."""
        state, access = self._load()
        claim = self._claimed(state, request, response=True)
        require(not _affected_changed(state, claim), "Affected observations changed")
        require(isinstance(proposal, dict) and not proposal.keys() - {"changes", "focus", "answer", "wait", "history", "recheck"}
                and ("wait" not in proposal or type(proposal["wait"]) is bool),
                "Invalid decision fields")
        if build_answer is not None:
            require(callable(build_answer) and not proposal and not external, "Only a final answer is allowed")
        if "history" in proposal:
            record = proposal["history"]
            require(set(proposal) == {"history"} and not external and isinstance(record, dict)
                    and set(record) == {"key", "through"} and isinstance(record["key"], str)
                    and record != state.get("history"), "Invalid history selection")
            self.history(**record)
            self._commit(state, dict(history=record, wake="inspect", recent=claim["recent"] + state["recent"]),
                         "inspect", request=request, selection=record)
            return
        changes = proposal.get("changes", [])
        selection = proposal.get("recheck", [])
        restored = self._recheck(state, claim, access, selection)
        require(not selection or not {"answer", "focus", "wait"}.intersection(proposal),
                "Review rechecked observations before delivery")
        nodes = revise(restored, changes, grants=access.grants, scope=state["scope"], revision=state["revision"])
        note = {}
        if records is not None:
            # The operational decision has already passed validation. A
            # malformed optional record must not cause a new model request,
            # alter a valid call, or repair a rejected plan.
            try:
                if build_answer is None:
                    require(external or any("tool" in c for c in changes), "Missing action")
                nodes = _annotate(nodes, records, claim, state, access, external, final=build_answer is not None)
                changes = [*changes, *records]
                note["judgments"] = [c["id"] for c in records]
            except InvalidPlan:
                if require_assessments:
                    raise
                note["record_omitted"] = True
                note["record_stage"] = "admission" if records else "normalization"
                if (fallback_questions and build_answer is None and
                        (external or any("tool" in c for c in changes))):
                    try:
                        require(isinstance(fallback_questions, list) and all(
                            isinstance(q, dict) and q.get("kind") == "question"
                            and set(q) - {"quote"} == {"id", "version", "kind", "text", "status"}
                            for q in fallback_questions), "Only independent questions may survive")
                        nodes = _annotate(nodes, fallback_questions, claim, state, access, external)
                    except InvalidPlan:
                        note["questions_omitted"] = True
                    else:
                        changes = [*changes, *fallback_questions]
                        note["retained_questions"] = [q["id"] for q in fallback_questions]
        directions = [c["id"] for c in changes if c.get("kind") == "decision" and c.get("status") == "selected"]
        targets = nodes[directions[0]].get("targets", directions) if len(directions) == 1 else []
        for edit in changes:
            require(edit["id"] not in selection and not set(edit.get("refs", [])).intersection(selection),
                    "Review rechecked observations before editing or citing them")
            prior = state["nodes"].get(edit["id"])
            require(not prior or "host_required" not in prior, "Only the host can revise an admitted read")
            require(not prior or edit["id"] in claim["inputs"] or (
                    prior["status"] == "planned" and claim.get("continuing", {}).get(edit["id"]) == digest(prior)),
                    "Cannot edit a concurrent read")
            require(not set([*edit.get("refs", []), *edit.get("diagnostics", []), *edit.get("resolves", [])]) - claim["inputs"].keys(),
                    "Unseen observation")
            if nodes[edit["id"]] != state["nodes"].get(edit["id"]):
                nodes[edit["id"]]["recorded_at"] = state["seq"] + 1
                if "tool" in edit and "targets" not in edit and targets:
                    nodes[edit["id"]]["targets"] = targets
            if edit["version"] and nodes[edit["id"]]["version"] > edit["version"]:
                nodes[edit["id"]]["previous_through"] = state["seq"]
        _check_local_edits(state, claim, nodes, changes)
        focus = refs(proposal.get("focus", [k for k in nodes if nodes[k] != state["nodes"].get(k)
                                            and nodes[k]["kind"] != "read"
                                            and nodes[k]["status"] not in RETIRED][:32]), nodes)
        require(all(nodes[k]["status"] not in RETIRED for k in focus), "Invalid focus")
        if not external and not selection and "answer" not in proposal and (not focus or focus == state["focus"]):
            require(not _only_renames_visible_reads(state, claim, nodes, changes, access),
                    "The same result is already visible. Use it, select a different input or revise the plan.")
        require(len(nodes) + len(external) <= MAX_NODES, "Work graph full")
        pending = set(direct_guards(state)) if external else set()
        for call in external:
            key = identifier(call["id"])
            require(access.direct is None or call["tool"] in access.direct, "Direct action not granted")
            if "report" in call:
                require(call["report"] is True and call["tool"] in access.reports
                        and state["scope"].get("acceptance_policy") == work_acceptance.POLICY,
                        "Result reporting not granted")
            require(key not in nodes and call["request"] not in state.get("retired_direct", {})
                    and call["request"] not in state["settled"]
                    and not any(row.get("request") == call["request"] for row in nodes.values()),
                    "Duplicate host request")
            # Old records used the SDK's original property order. Check that
            # form on replay, but store only the canonical digest from now on.
            require(all(_direct_key(call["tool"], call[field]) not in pending for field in
                        ("fingerprint", "original_fingerprint") if field in call),
                    "The same action has an unconfirmed outcome. Check its original request before repeating it.")
            rules = state["binding"].get("selections")
            frozen = call["tool"] in rules if rules is not None else call.get("frozen_selection") is True
            if frozen:
                rule = rules[call["tool"]] if rules is not None else {}
                require(not _selection_exists(state, nodes, call["tool"], call["fingerprint"], rule),
                        "This input or catalog selection was already made. Use its result or choose a different action.")
            nodes[key] = dict(kind="external", status="running", version=1, revision=state["revision"],
                              request=text(call["request"], 256), tool=text(call["tool"], 256),
                              fingerprint=text(call["fingerprint"]), scope=state["scope"], depends=[], refs=[],
                              **({"frozen_selection": True} if frozen else {}),
                              **({"report": True} if call.get("report") else {}),
                              author="host", text=text(call.get("purpose") or call["tool"], 240), targets=targets, recorded_at=state["seq"] + 1)
        # Tool use alone is not a review. Keep the prior material available
        # across discovery and inspection until a judgment replaces it.
        reviewed = {k for r in nodes.values() if r["kind"] == "finding" and r["status"] != "invalidated"
                    for k in r["refs"]}
        # Renew the selected original's place, not the duplicate's. A
        # changed node cannot inherit attention from an earlier version.
        selected_fields = (nodes[k].get("same_view_as", k) for k in reversed(claim["recent"])
                           if nodes[k] == state["nodes"][k])
        working = list(dict.fromkeys(
            k for k in [*selected_fields, *state.get("working", ())]
            if k not in reviewed and nodes[k]["status"] == "ok"
            and "outline" in nodes[k].get("receipt", {})
            and not nodes[k].get("same_view_as") and not nodes[k].get("reused_from")
            and not nodes[k]["receipt"]["outline"].get("reused_from")))
        # Move the queue only when this decision commits. Failed sends,
        # rejected proposals and a lost lease cannot consume a presentation.
        deferred = [key for key in claim.get("deferred", ()) if nodes[key] == state["nodes"][key]]
        joining = [k for k in claim.get("joining", ()) if nodes[k] == state["nodes"][k]]
        updates: dict[str, Any] = dict(nodes=nodes, focus=focus, history=None, working=working,
                                      deferred=deferred, joining=joining)
        actions = [c["id"] for c in changes if ("tool" in c or c.get("op") == "resume")
                   and nodes[c["id"]] != state["nodes"].get(c["id"])]
        actions.extend(c["id"] for c in external)
        if actions:
            judgments = [c["id"] for c in changes if c.get("kind") in ("decision", "finding", "question")]
            presented = set(claim.get("presented", claim["recent"]))
            seen = [key for key in dict.fromkeys([*claim["recent"], *claim.get("ready_issues", ()),
                                                  *state.get("deferred", ())])
                    if nodes[key] == state["nodes"][key] and
                    (nodes[key]["status"] not in CITABLE or nodes[key].get("same_view_as", key) in presented)]
            versions = {key: nodes[key]["version"] for key in (*actions, *judgments, *seen)}
            updates["selection"] = dict(revision=state["revision"], through=claim["through"],
                                        trigger=claim["reason"], actions=actions, judgments=judgments,
                                        seen=seen, versions=versions)
        if selection:
            updates["recent"] = [*state["recent"], *selection]
        if "answer" in proposal or build_answer is not None:
            require(not state["recent"] and not external, "Recheck new observations before answering")
            # Only the host can supply this callback. Optional final findings
            # and the normalized delivery share a single revision check.
            answer = build_answer(deepcopy(nodes)) if build_answer is not None else proposal["answer"]
            updates.update(result=_answer(nodes, answer))
        elif "focus" in proposal and not changes and not external:
            require(focus and focus != state["focus"], "Already in focus")
            updates.update(wake="inspect")
        else:
            require(nodes != state["nodes"] or proposal.get("wait") is True and
                    (_waiting(state) or state["recent"]), "No committed progress")
        self._commit(state, updates, "decision", request=request, changes=changes, rechecked=selection,
                     author="model", **note)
        return updates.get("selection")

    def finish_limit(self, message, *, expected, capacity, additional_limits=(), references=()):
        """Close a stalled, exhausted or incomplete selected operation without a model response."""
        state, _ = self._prepare()
        require(type(capacity) is int and capacity > 0 and type(expected) is int and state.get("seq") == expected,
                "Work changed before the limited reply")
        route = _route(state, capacity)
        require(route["action"] == "limited" and route["reason"] in {"no_progress", "model_budget", "output_incomplete"}
                and not _waiting(state), "Work can still progress")
        limits = list(dict.fromkeys([*delivery_limits(state["nodes"]), *additional_limits]))
        result = _answer(state["nodes"], dict(text=message, outcome="limited", limits=limits, refs=list(references)))
        self._commit(state, dict(result=result), "delivery", author="host", reason=route["reason"])
        return result["text"]

    def report(self, answer, *, target, expected):
        """Publish one selected result. It cannot close an unregistered instruction."""
        state, _ = self._prepare()
        require(type(expected) is int and expected == state.get("seq") and target is not None
                and work_acceptance.report_target(state) == target, "Selected result changed")
        result = _answer(state["nodes"], answer)
        require(result["outcome"] == "complete" and not result["limits"]
                and set(result["references"]) == {target}, "Missing selected result")
        self._commit(state, dict(result=dict(result, reported_from=target)), "delivery", author="host",
                     reason="selected_report")

    def deliver(self, answer, *, expected=None):
        """Only for an application-owned, explicitly satisfied delivery contract."""
        state, _ = self._prepare()
        require(state.get("status") == "active" and not state["claim"], "Not available for delivery")
        output = "output_read" in state["scope"]
        require(not output or expected is not None and work_acceptance.output_route(state) == "publish",
                "Selected read is not ready for delivery")
        result = _answer(state["nodes"], answer)
        if expected is not None:
            require(type(expected) is int and expected == state["seq"], "Work changed before direct delivery")
            assessment = work_acceptance.assess(state, state["nodes"], result)
            require(work_acceptance.direct_reply(closed=not delivery_limits(state["nodes"]),
                                                 verdict=assessment["verdict"]), "Incomplete direct delivery")
        self._commit(state, dict(result=result), "delivery", author="host",
                     **({"reason": "selected_output"} if output else {}))

    def dispatch(self, capacity=1, *, during=None):
        """Return only newly committed requests. Never re-send an unresolved request."""
        require(type(capacity) is int and capacity > 0, "Invalid capacity")
        state, access = self._prepare()
        route = _route(state, capacity, during=during)
        if route["action"] != "execute":
            return []
        nodes = deepcopy(state["nodes"])
        remaining = min(capacity - len(_waiting(state)), state["max_reads"] - state["read_count"])
        calls, recent, unresolved = [], list(state["recent"]), dict(state["unresolved"])
        for key in route["ready"]:
            row = nodes[key]
            try:
                if during is not None:
                    grant = access.grants.get(row["tool"])
                    require(grant and grant.reusable, "Independent read no longer granted")
                action = action_for(nodes, key, access.grants)
                args = action.arguments
            except InvalidPlan as error:
                nodes[key] = dict(row, status="blocked", reason=str(error))
                recent.append(key)
                continue
            signature = _signature(row, args, access)
            original = next((k for k, r in nodes.items() if r.get("fingerprint") == signature and
                             r["status"] in CITABLE | {"running"} and r["kind"] == "read"), None)
            if original and access.grants[row["tool"]].reusable and not action.fresh:
                existing = nodes[original]
                row.update(status=existing["status"], request=existing["request"], fingerprint=signature,
                           reused_from=existing["request"])
                if "receipt" in existing:
                    row.update(receipt=existing["receipt"], observed_at=state["seq"] + 1)
                    if "region" in existing:
                        root = existing["source_node"]
                        row.update(region=existing["region"], source_node=root,
                                   depends=sorted({root, *row["depends"]}))
                        if existing["status"] == "ok":
                            row["same_view_as"] = existing.get("same_view_as", original)
                    recent.append(_advance(nodes, key, access))
                continue
            if signature in unresolved:
                row.update(status="blocked", reason="Check the original request before repeating this read")
                recent.append(key)
                continue
            if len(calls) >= remaining:
                continue
            request = "read-" + uuid4().hex
            unresolved[signature] = request
            row.update(request=request, fingerprint=signature, status="running")
            if action.wait_ms:
                row["waited_ms"] = row.get("waited_ms", 0) + action.wait_ms
            calls.append(dict(id=key, request=request, tool=row["tool"], arguments=args, scope=row["scope"],
                              **({"wait_ms": action.wait_ms} if action.wait_ms else {}),
                              **({"fresh": True} if action.fresh else {})))
        self._commit(state, dict(nodes=nodes, read_count=state["read_count"] + len(calls), recent=recent,
                                 unresolved=unresolved),
                     "dispatch", capacity=capacity, requests=[c["request"] for c in calls],
                     **({"during": during} if during else {}))
        return calls

    def confirm_retired(self, request, tool, fingerprint):
        """A trusted owner confirmed a superseded call. Do not admit its old evidence."""
        state, _ = self._load()
        pending = dict(state.get("retired_direct", {}))
        signature = _direct_key(tool, fingerprint)
        require(pending.get(request) == signature, "Unverified superseded request")
        del pending[request]
        self._commit(state, dict(retired_direct=pending, settled={
            **state["settled"], request: digest(["retired", signature])}), "retired_confirmed", request=request)

    def confirm_retired_read(self, call):
        """Verify a late read against the original dispatch without applying its content."""
        state, access = self._load()
        tool, request = call["tool"], call["request"]
        grant = access.grants.get(tool)
        if grant is None or any(row.get("request") == request for row in state["nodes"].values()):
            raise InvalidPlan("Read is active or no longer granted")
        signature = _signature(dict(tool=tool, contract=grant.version, scope=call["scope"]), call["arguments"], access)
        unresolved = dict(state["unresolved"])
        require(unresolved.get(signature) == request, "Unverified superseded read")
        del unresolved[signature]
        self._commit(state, dict(unresolved=unresolved, settled={
            **state["settled"], request: digest(["retired", signature])}), "retired_confirmed", request=request)

    def observe(self, request, *, status, summary, ref, fields=None, reconcile=False, outline=None, member=None,
                region=None):
        state, access = self._load()
        fields = {} if fields is None else fields
        fingerprint = digest([status, summary, ref, fields] + ([outline] if outline is not None else [])
                             + ([region] if region is not None else [])
                             + ([member] if member is not None else []))
        old = state["settled"].get(request)
        if old and not reconcile:
            require(old == fingerprint, "Receipt identity changed")
            return False
        nodes = state["nodes"]
        if member is not None:
            # A host-authorized container may issue several independently
            # verifiable observations. Its program output has no such authority.
            parent = nodes.get(member["parent"])
            require(not reconcile and parent and parent["kind"] == "external" and parent["status"] == "running"
                    and parent["revision"] == state["revision"] and not state["claim"], "Inactive parent")
            key = identifier(member["id"])
            require(key not in nodes and not any(row.get("request") == request for row in nodes.values()),
                    "Duplicate child observation")
            if len(nodes) >= MAX_NODES:
                return False  # The primary receipt and the container still own all outputs.
            name = text(member["tool"], 256)
            nodes = {**nodes, key: dict(kind="external", status="running", version=1, revision=state["revision"],
                     request=text(request, 256), tool=name, member_of=member["parent"], fingerprint=fingerprint,
                     scope=state["scope"], depends=[], refs=[], author="host", text=name,
                     targets=parent.get("targets", []), recorded_at=parent.get("recorded_at", state["seq"] + 1))}
        expected = "unknown" if reconcile else "running"
        keys = [k for k, row in nodes.items() if row["status"] == expected and row["request"] == request]
        if state["status"] != "active" or not keys:
            return False
        unresolved = dict(state["unresolved"])
        for key in keys:
            if reconcile:
                require(not state["claim"] and status != "unknown", "Cannot reconcile an active decision")
                nodes = {**nodes, key: dict(nodes[key], status="running")}
            nodes = admit(nodes, key, status=status, summary=summary, ref=ref, fields=fields,
                          grants=access.grants, outline=outline, region=region)
            nodes[key]["observed_at"] = state["seq"] + 1
            if (status != "unknown" and nodes[key]["kind"] == "read"
                    and unresolved.get(nodes[key]["fingerprint"]) == request):
                unresolved.pop(nodes[key]["fingerprint"], None)
        added = [_advance(nodes, key, access) for key in keys]
        self._commit(state, dict(nodes=nodes, recent=list(dict.fromkeys([*state["recent"], *added])),
                                 unresolved=unresolved,
                                 settled={**state["settled"], request: fingerprint}), "observed", request=request)
        return True
