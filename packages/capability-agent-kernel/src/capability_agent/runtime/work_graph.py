"""Bounded, versioned work graph. Plans are data, never executable expressions.

The application supplies current grants and admits observations. The graph accepts
only public judgments, declared reads and host-bound scalar inputs. Nothing in a
model edit can issue a grant, claim user approval or manufacture an observation.
"""

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import re
from typing import Any


class InvalidPlan(ValueError):
    """An uncommitted proposal needs correction."""


class NoContinuation(InvalidPlan):
    """The source has no published next step at the selected location."""


def require(condition, message):
    if not condition:
        raise InvalidPlan(message)


def encode(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode()
    except (TypeError, ValueError, RecursionError) as exc:
        raise InvalidPlan("Invalid JSON value") from exc


def digest(value):
    return sha256(encode(value)).hexdigest()


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", value),
            "Invalid node identity")
    return value


def text(value, limit=1024):
    require(isinstance(value, str) and value.strip() and len(value) <= limit, "Invalid text")
    return value


def refs(values, allowed, limit=32):
    require(isinstance(values, list) and len(values) <= limit
            and all(isinstance(k, str) and k in allowed for k in values)
            and len(set(values)) == len(values), "Invalid or duplicate reference")
    return values


@dataclass(frozen=True)
class BoundAction:
    """A published continuation selected by the model and bound by the host."""

    arguments: dict[str, Any]
    wait_ms: int = 0
    fresh: bool = False
    repeatable: bool = False


@dataclass(frozen=True)
class Grant:
    """One host-selected read contract. None means every current scope dimension."""

    version: str
    scope: tuple[str, ...] | None
    validate: Callable[[dict[str, Any]], bool] = field(repr=False)
    inputs: Mapping[str, str] = field(default_factory=dict)
    outputs: Mapping[str, str] = field(default_factory=dict)
    reusable: bool = False
    follow: Callable[[str, str], BoundAction | None] | None = field(default=None, repr=False)
    validate_follow: Callable[[dict[str, Any]], bool] | None = field(default=None, repr=False)
    # A correction may retain an independent observation only after a
    # current, host-owned check of the original receipt and its read contract.
    recheck: Callable[[str], bool] | None = field(default=None, repr=False)
    # Pure, local checks only. The adapter owns request equivalence and the
    # scoped handle. A candidate can be inspected without dispatching a read.
    transfers: Mapping[str, Callable[[str], dict[str, Any] | None]] = field(default_factory=dict, repr=False)
    # A direct read may already have fulfilled an offered transfer. This
    # lookup only identifies a receipt, never imports its values or scope.
    issued: Callable[[dict[str, Any]], str | None] | None = field(default=None, repr=False)
    # An optional local projection of sibling receipts. No new calls,
    # transferable values, grants or independently citable nodes.
    relate: Callable[[tuple[str, ...]], dict | None] | None = field(default=None, repr=False)


STATES = {
    "goal": {"open", "resolved", "suspended", "limited"},
    "question": {"open", "resolved", "suspended", "limited"},
    "constraint": {"active"},
    "concept": {"candidate", "matched"},
    "hypothesis": {"proposed", "supported", "refuted"},
    "finding": {"supported", "limited", "refuted"},
    "decision": {"selected", "withdrawn"},
    "commitment": {"open", "resolved", "limited"},
}
RETIRED = {"invalidated", "withdrawn", "refuted", "abandoned"}
CITABLE = {"ok", "gap", "conflict", "partial"}
OBSERVED = CITABLE | {"error", "unknown"}
GLOBAL = {"goal", "constraint", "commitment"}
MAX_NODES = 256
MAX_EDITS = 64


def _edges(row):
    return set(row["depends"]) | set(row["refs"]) | set(row.get("diagnostics", ()))


def closure(nodes, keys):
    found = set()
    queue = list(keys)
    while queue:
        key = queue.pop()
        if key not in found:
            found.add(key)
            queue.extend(_edges(nodes[key]))
    return found


def _ordered(nodes):
    pending = {k: _edges(row) | set(row.get("after", [])) for k, row in nodes.items()}
    while pending:
        ready = [k for k, parents in pending.items() if not parents.intersection(pending)]
        require(ready, "Cyclic work dependencies")
        for key in ready:
            del pending[key]
            yield key


def _invalidate(nodes, invalid, edited):
    """Do not propagate order-only dependencies. Explicit replacements win as one batch."""
    for key in _ordered(nodes):
        row = nodes[key]
        if key not in edited and (key in invalid or _edges(row).intersection(invalid)):
            invalid.add(key)
            if row["status"] != "invalidated":
                row["status"] = "invalidated"
                row["version"] += 1
                row.pop("receipt", None)
                row.pop("request", None)
    # Equal views each own a receipt. Losing one must neither hide its
    # surviving peer nor allow a new value to stand in for the old one.
    for row in nodes.values():
        if row.get("same_view_as") in invalid:
            row.pop("same_view_as")
        if row.get("resolves"):
            kept = [k for k in row["resolves"] if k not in invalid]
            if kept:
                row["resolves"] = kept
            else:
                row.pop("resolves", None)


def carry_forward(nodes, scope, carry, grants, *, reset=False):
    """A grant or run change cannot implicitly re-admit prior observations."""
    selected = set(refs(carry, nodes, MAX_NODES))
    invalid = set()
    for key, row in nodes.items():
        if reset or any(scope.get(k) != v for k, v in row["scope"].items()):
            invalid.add(key)
        elif row["kind"] == "read":
            grant = grants.get(row["tool"])
            if (not grant or grant.version != row["contract"] or row["status"] not in CITABLE
                    or grant.scope is None and set(scope) != set(row["scope"])):
                invalid.add(key)
        elif key not in selected or row["kind"] == "external":
            invalid.add(key)
    updated = deepcopy(nodes)
    _invalidate(updated, invalid, set())
    return updated


def withdraw_observations(nodes, keys):
    """The host withdrew a previously re-admitted source. Keep unrelated work."""
    updated = deepcopy(nodes)
    _invalidate(updated, set(keys), set())
    return updated


def _check_bound(settings):
    require(type(settings.get("max_steps", 1)) is int and 1 <= settings.get("max_steps", 1) <= 16
            and type(settings.get("max_wait_ms", 60000)) is int and 0 <= settings.get("max_wait_ms", 60000) <= 120000
            and text(settings.get("pointer"), 512) and settings["pointer"].startswith("/"),
            "Use an issued action pointer and bounded continuation")


def _read(item, nodes, grants, scope):
    require(not item.keys() - {"id", "version", "tool", "arguments", "bind", "depends", "after",
                               "scope", "when", "purpose", "targets", "follow", "repeat", "from_request"},
            "Unexpected action field")
    tool, args, bindings = item.get("tool"), item.get("arguments", {}), item.get("bind", {})
    require(isinstance(tool, str) and tool in grants,
            f"Tool not in declarative read plan for {item['id']}. If this tool is active, call it directly instead of placing it in agent_work changes.")
    grant = grants[tool]
    require(isinstance(args, dict) and isinstance(bindings, dict) and len(bindings) <= 16
            and not args.keys() & bindings.keys() and len(encode(args)) <= 65536, "Invalid arguments")
    deps = refs(item.get("depends", []), nodes)
    when = item.get("when", {})
    require(isinstance(when, dict) and all(k in nodes and isinstance(v, str) and v in CITABLE
                                         for k, v in when.items()), "Invalid guard")
    required = set(deps) | set(when)
    follow = item.get("follow")
    if "from_request" in item:
        origin = item["from_request"]
        require(isinstance(origin, str) and origin in nodes and when.get(origin, "ok") == "ok"
                and not {"arguments", "bind", "repeat", "follow"} & item.keys(),
                "Select one approved original without changing its inputs")
        required.add(origin)
    elif "follow" in item:
        require(grant.follow and isinstance(follow, dict) and {"node", "pointer"} <= follow.keys()
                and not follow.keys() - {"node", "pointer", "max_steps", "max_wait_ms"}
                and isinstance(follow["node"], str) and follow["node"] in nodes
                and not {"arguments", "bind", "repeat"} & item.keys(),
                "Select a returned action without changing its arguments")
        _check_bound(follow)
        required.add(follow["node"])
    else:
        require("arguments" in item, "Missing read arguments")
    if "repeat" in item:
        repeat = item["repeat"]
        require(grant.follow and isinstance(repeat, dict) and "max_steps" in repeat
                and not repeat.keys() - {"pointer", "max_steps", "max_wait_ms"},
                "Only repeat a selected read with a declared next action")
        _check_bound(repeat)
    for target, source in bindings.items():
        require(target in grant.inputs and isinstance(source, list) and len(source) == 2
                and all(isinstance(k, str) for k in source) and source[0] in nodes, "Invalid binding")
        required.add(source[0])
    require(len(required) <= 32, "Too many prerequisites")
    require(follow or bindings or "from_request" in item or grant.validate(deepcopy(args)) is True,
            f"Invalid read arguments for {item['id']}. Check the published schema. No changes were applied.")
    dimensions = set(scope if grant.scope is None else grant.scope) | set(refs(item.get("scope", []), scope))
    require(dimensions <= scope.keys(), "Missing scope")
    return dict(kind="read", tool=tool, contract=grant.version, arguments=args, bind=bindings,
                **({"from_request": item["from_request"]} if "from_request" in item else {}),
                follow=follow, **({"repeat": item["repeat"]} if "repeat" in item else {}),
                status="planned", depends=sorted(required), after=refs(item.get("after", []), nodes),
                when=when, scope={k: scope[k] for k in sorted(dimensions)}, refs=[],
                targets=refs(item.get("targets", []), nodes), text=text(item.get("purpose", tool)))


def _judgment(item, nodes, scope):
    require(not item.keys() - {"id", "version", "kind", "text", "status", "depends", "refs", "scope", "diagnostics", "targets", "quote", "resolves"}
            and ("quote" not in item or item.get("kind") == "question"),
            "Unexpected judgment field")
    kind, status = item.get("kind"), item.get("status")
    require(isinstance(kind, str) and kind in STATES and isinstance(status, str)
            and status in STATES[kind], "Invalid judgment")
    basis = refs(item.get("refs", []), nodes)
    diagnostics = refs(item.get("diagnostics", []), nodes)
    targets = refs(item.get("targets", []), nodes, 8)
    resolves = refs(item.get("resolves", []), nodes)
    require("targets" not in item or kind in {"decision", "finding"}, "Only judgments can address a question")
    require(not resolves or (kind == "finding" and status == "supported"),
            "Only a supported finding can resolve prior limitations")
    require(not diagnostics or kind == "decision" or kind == "finding" and status == "limited",
            "Use failed attempts only to explain a change of plan or a limitation")
    if kind == "finding" or status in {"resolved", "matched", "supported", "refuted"}:
        require(basis or diagnostics, "A finding needs an observation")
    return dict(kind=kind, status=status, text=text(item.get("text")), refs=basis,
                **({"quote": text(item["quote"])} if "quote" in item else {}),
                **({"diagnostics": diagnostics} if diagnostics else {}),
                **({"targets": targets} if targets else {}),
                **({"resolves": resolves} if resolves else {}),
                depends=list(dict.fromkeys([*refs(item.get("depends", []), nodes), *targets])),
                scope={k: scope[k] for k in refs(item.get("scope", []), scope)})


def _check_edges(nodes, row, grants):
    # A question can cite the result of a read it motivated. Its purpose
    # is not a prerequisite and must not introduce a cycle on resolution.
    for key in row.get("targets", []):
        if row["kind"] in {"decision", "finding"}:
            require(nodes[key]["kind"] == "question" and nodes[key]["status"] == "open",
                    "Link a judgment to an active question")
            continue
        require(nodes[key]["kind"] in {"goal", "question", "commitment", "decision"}
                and nodes[key]["status"] not in RETIRED,
                "Use only current goal, question, commitment or decision ids in targets. Omit targets if none apply.")
    if row.get("follow"):
        require(nodes[row["follow"]["node"]]["kind"] in {"read", "external"}, "Invalid action source")
    if row.get("from_request"):
        parent = nodes[row["from_request"]]
        source = grants.get(parent.get("tool"))
        require(parent["kind"] in {"read", "external"} and source
                and parent.get("contract", source.version) == source.version
                and parent["tool"] in grants[row["tool"]].transfers,
                "No approved transfer between these contracts")
    for key in row.get("diagnostics", ()):
        require(nodes[key]["status"] in {"error", "unknown", "blocked"},
                "A diagnostic must identify a failed, blocked or unconfirmed attempt")
    for key in row["refs"]:
        parent = nodes[key]
        allowed = {"ok"} if row["status"] in {"matched", "supported"} else CITABLE
        require(parent["status"] in allowed and "receipt" in parent,
                f"Unverified observation {key}. Use an eligible receipt. Mark partial results as limited.")
    for key in row["depends"]:
        parent = nodes[key]
        require(parent["status"] not in RETIRED, "Inactive prerequisite")
        if row["kind"] != "read":
            require(parent["kind"] in STATES, "Use refs for observed results")
        if key in row.get("when", {}):
            require(parent["kind"] in {"read", "external"}, "Invalid guard source")
    for target, (key, output) in row.get("bind", {}).items():
        parent = nodes[key]
        grant = grants.get(parent.get("tool"))
        require(parent["kind"] == "read" and grant and parent["contract"] == grant.version
                and grant.outputs.get(output) == grants[row["tool"]].inputs[target]
                and row["when"].get(key, "ok") == "ok", "Incompatible input or source")
    if row.get("resolves"):
        require(row["kind"] == "finding" and row["status"] == "supported",
                "Only a supported finding can resolve prior limitations")
        require(row["refs"], "A finding needs an observation")
        for r in row["refs"]:
            source = nodes[nodes[r].get("source_node", r)]
            require(source["status"] == "ok"
                    and nodes[r].get("receipt", {}).get("outline", {}).get("relation") != "capability",
                    "Only complete verified observations can resolve prior limitations")
        for key in row["resolves"]:
            target = nodes[key]
            require(key not in row["refs"] and target["status"] not in RETIRED,
                    "Invalid resolved limitation")
            if target["kind"] == "finding":
                require(target["status"] == "limited", "Only a limited finding can be resolved")
                require(bool(set(row["refs"]) - set(target["refs"])),
                        "Resolving a limited finding requires new verified evidence")
            else:
                require(target["kind"] in {"read", "external"}
                        and target["status"] in {"partial", "gap", "conflict", "blocked"},
                        "Only a non-unknown observation limitation can be resolved")
                target_ref = target.get("receipt", {}).get("ref")
                require(all(nodes[r].get("source_node") != key for r in row["refs"])
                        and any(nodes[r]["receipt"]["ref"] != target_ref for r in row["refs"]),
                        "Resolving a limitation requires independent verified evidence")


def _control(row, item):
    op = item["op"]
    require(set(item) == {"id", "version", "op", "reason"} and row and
            row["status"] not in RETIRED and row["kind"] != "external", "Invalid control target")
    if op == "suspend" and row["status"] == "planned":
        status = "suspended"
    elif op == "resume" and row["status"] == "suspended" and row["kind"] == "read":
        status = "planned"
    elif op == "abandon" and row["status"] not in OBSERVED and row["kind"] not in GLOBAL:
        status = "abandoned"
    else:
        raise InvalidPlan("Unsupported transition")
    return dict(row, status=status, reason=text(item["reason"]), version=row["version"] + 1)


def revise(nodes, changes, *, grants, scope, revision):
    """Validate a complete proposal before returning a replacement graph."""
    require(isinstance(changes, list) and len(changes) <= MAX_EDITS, "Too many edits")
    changes = deepcopy(changes)
    proposed = {}
    for item in changes:
        require(isinstance(item, dict), "Invalid edit")
        key = identifier(item.get("id"))
        require(key not in proposed, "Duplicate edit")
        require(type(item.get("version")) is int and item["version"] == nodes.get(key, {}).get("version", 0),
                "Stale node version")
        proposed[key] = item
    result = deepcopy(nodes)
    known = nodes.keys() | proposed.keys()
    require(len(known) <= MAX_NODES, "Work graph full")
    modified = set()
    for key, item in proposed.items():
        old = nodes.get(key, {})
        require("host_requirement" not in old, "Only the host can amend a confirmed requirement")
        require("part_of" not in old, "An intermediate receipt cannot be replaced")
        if "op" in item:
            result[key] = _control(old, item)
            if item["op"] == "abandon":
                modified.add(key)
            continue
        row = (_read(item, known, grants, scope) if "tool" in item else _judgment(item, known, scope))
        require(old.get("kind", row["kind"]) == row["kind"], "Node kind changed")
        if old and old["status"] not in RETIRED and all(
                encode(old.get(k)) == encode(v) for k, v in row.items() if k != "status" or row["kind"] != "read"):
            continue
        result[key] = dict(row, version=item["version"] + 1, revision=revision, author="model")
        modified.add(key)
    _invalidate(result, modified.copy(), modified)
    for key in proposed:
        if result[key]["status"] not in RETIRED or key in modified:
            _check_edges(result, result[key], grants)
    return result


def classify(nodes, key, cache=None):
    """Return a derived readiness state. Never create a receipt for skipped work."""
    if cache is None:
        cache = {}
    if key in cache:
        return cache[key]
    row = nodes[key]
    state = row["status"]
    if state == "planned":
        state = "ready"
        for parent in row["depends"]:
            value = classify(nodes, parent, cache)
            if value in {"waiting", "ready", "running", "suspended"}:
                state = "waiting"
            elif (row.get("follow") and row["follow"]["node"] == parent and parent not in row["when"]
                  and value in {"ok", "partial"}):
                continue
            elif (value in RETIRED or value == "blocked" or
                  nodes[parent]["kind"] in {"read", "external"} and value != row["when"].get(parent, "ok")):
                state = "blocked"
                break
        if state == "ready" and any(classify(nodes, p, cache) in {"waiting", "ready", "running", "suspended"}
                                    for p in row["after"]):
            state = "waiting"
    cache[key] = state
    return state


def continuation(source, row, grant, *, dispatching=True):
    require(source["status"] in {"ok", "partial"} and "receipt" in source and grant.follow,
            "No current action source")
    action = grant.follow(source["receipt"]["ref"], row["follow"]["pointer"])
    if action is None:
        raise NoContinuation("No authorized continuation at this location")
    check = grant.validate_follow or grant.validate
    require(isinstance(action, BoundAction) and type(action.wait_ms) is int and 0 <= action.wait_ms <= 120000
            and isinstance(action.arguments, dict) and len(encode(action.arguments)) <= 65536
            and type(action.fresh) is bool and type(action.repeatable) is bool
            and check(deepcopy(action.arguments)) is True, "No authorized continuation at this location")
    require(row.get("waited_ms", 0) + action.wait_ms <= row["follow"].get("max_wait_ms", 60000),
            "Continuation wait budget reached")
    if dispatching and row.get("parts"):
        require(action.repeatable and digest(action.arguments) == row["next_digest"],
                "The selected continuation changed")
    return action


def bound_transfer(source, grant):
    """Check the immutable original both when offering and when dispatching a transfer."""
    require(source["status"] == "ok" and "receipt" in source, "No verified source request")
    resolve = grant.transfers.get(source["tool"])
    require(resolve is not None, "No approved transfer between these contracts")
    bound = resolve(source["receipt"]["ref"])
    require(isinstance(bound, dict) and len(encode(bound)) <= 65536
            and grant.validate(deepcopy(bound)) is True,
            "Request transfer unavailable. Check the current source, scope and execution limits.")
    return BoundAction(deepcopy(bound))


def action_for(nodes, key, grants):
    row = nodes[key]
    require(classify(nodes, key) == "ready", "Action not ready")
    grant = grants.get(row["tool"])
    require(grant and grant.version == row["contract"], "Read contract changed")
    _check_edges(nodes, row, grants)
    if row.get("follow"):
        return continuation(nodes[row["follow"]["node"]], row, grant)
    if row.get("from_request"):
        return bound_transfer(nodes[row["from_request"]], grant)
    args = deepcopy(row["arguments"])
    for target, (producer, field_name) in row["bind"].items():
        fields = nodes[producer]["receipt"]["fields"]
        require(field_name in fields, "Required output unavailable")
        args[target] = fields[field_name]
    require(grant.validate(deepcopy(args)) is True, "Invalid bound request")
    return BoundAction(args)


def arguments_for(nodes, key, grants):
    return action_for(nodes, key, grants).arguments


def _scalar(value, tag):
    return ((tag == "str" and type(value) is str and len(value) <= 4096)
            or (tag == "bool" and type(value) is bool)
            or (tag == "int" and type(value) is int and abs(value) < 2**53)
            or (tag == "number" and isinstance(value, (int, float)) and not isinstance(value, bool)
                and abs(value) < 2**53 and math.isfinite(value)))


def bound_fields(grant, source):
    """A missing or invalid optional scalar blocks only the dependent read."""
    fields = {k: source[k] for k, tag in grant.outputs.items() if k in source and _scalar(source[k], tag)}
    return fields if len(fields) <= 16 else {}


def admit(nodes, key, *, status, summary, ref, fields, grants, outline=None, region=None):
    """The host calls this after source, request and ownership checks."""
    row = nodes[key]
    require(classify(nodes, key) in {"ready", "running"} and status in OBSERVED, "Invalid observation")
    grant = grants.get(row["tool"]) if row["kind"] == "read" else None
    if row["kind"] == "read":
        require(grant and grant.version == row["contract"], "Read contract changed")
    require(isinstance(fields, dict) and len(fields) <= 16 and (not fields or status == "ok" and grant
            and all(_scalar(v, grant.outputs.get(k)) for k, v in fields.items())), "Invalid output fields")
    receipt = dict(ref=text(ref, 256), summary=text(summary, 32768), fields=deepcopy(fields))
    if outline is not None:
        # Navigation is display data. Only the typed fields above can supply an input.
        require(isinstance(outline, dict) and len(encode(outline)) <= 4096, "Invalid observation outline")
        receipt["outline"] = deepcopy(outline)
    if region is not None:
        # Only the trusted reader adapter supplies a verified address. Never
        # coalesce equal values from unrelated sources, fields or revisions.
        require(isinstance(region, dict) and set(region) == {"source", "ref", "digest"}
                and status in {"ok", "partial"}, "Invalid observation region")
        root = identifier(region["source"])
        material = nodes.get(root)
        require(material and material["status"] in CITABLE and "source_node" not in material
                and material["receipt"]["ref"] == region["ref"] and root != key
                and material["revision"] == row["revision"]
                and key not in closure(nodes, [root]), "Inactive observation source")
        identity = digest([root, material["version"], region["ref"], text(region["digest"], 128), status])
        row = dict(row, source_node=root, region=identity, depends=sorted({root, *row["depends"]}))
        first = next((k for k, other in nodes.items() if k != key and other.get("region") == identity
                      and other["status"] == status and "same_view_as" not in other), None)
        if first:
            row["same_view_as"] = first
    return {**nodes, key: dict(row, receipt=receipt, status=status)}


def view(nodes, *, focus, recent, working=(), deferred=(), observation_chars=48000) -> dict[str, Any]:
    """Compile a decision packet. Include open obligations and all counterevidence."""
    selected = set(refs(focus, nodes))
    selected.update(recent)
    # A repeated inspection asks for the original body, not the new
    # duplicate receipt. It retains its priority even after deduplication.
    requested = dict.fromkeys(nodes[k].get("same_view_as", k) for k in (*recent, *deferred))
    selected.update(requested)
    decisions = [k for k, row in nodes.items() if row["kind"] == "decision" and row["status"] == "selected"]
    # Preserve the latest direction. Older choices remain addressable, but
    # they cannot silently become new assignments on each subsequent turn.
    if decisions:
        selected.add(max(decisions, key=lambda k: nodes[k].get("recorded_at", 0)))
    selected.update(k for k, row in nodes.items() if row["status"] != "invalidated" and
                    (row["kind"] in GLOBAL or row["status"] in {"gap", "partial", "conflict", "refuted",
                                                                "open", "limited", "matched", "supported"}))
    # An accepted finding carries the identity of each supporting result.
    # Include its body on explicit inspection, fresh receipt or counterevidence.
    # A reviewed source does not need to replay on every subsequent decision.
    reviewed = {ref for k in selected if nodes[k]["kind"] == "finding" for ref in nodes[k]["refs"]}
    selected = closure(nodes, selected) - {k for k in reviewed if k not in focus and k not in requested
                                           and nodes[k]["status"] == "ok"}
    index, objects, observations, limits, ready = {}, {}, {}, {}, {}
    eligible, opened = [], []
    # A local reader's byte limit is not a negative business result.
    # Only an old, independent window of a successful original can fold.
    # Keep the exact boundary, partial status and expansion address visible.
    linked = {k for row in nodes.values() if row["status"] != "invalidated" for k in _edges(row)}
    windows = {k for k in selected if k not in focus and k not in requested and k not in linked
               and nodes[k]["status"] == "partial" and nodes[k].get("region") and not nodes[k].get("targets")
               and nodes[nodes[k]["source_node"]]["status"] == "ok"
               and nodes[k]["receipt"].get("outline", {}).get("inspection_window")}
    # Preserve explicit requests and negative evidence first. All omitted
    # bodies retain a visible reference and an exact expansion path.
    required = {k for k in selected - windows if "receipt" in nodes[k] and (not nodes[k].get("same_view_as") or k in focus) and
                (nodes[k]["status"] != "ok" or k in focus)}
    remaining = observation_chars - sum(len(nodes[k]["receipt"]["summary"]) for k in required)
    # A new result must not be crowded out by the full body of an older,
    # successfully reviewed prerequisite. Retain its locator in either case.
    # Reserve negative evidence first. Among successful results, honor
    # specific requests for fields before incidental sibling results.
    inspected = [k for k in requested
                 if nodes[k].get("receipt", {}).get("outline", {}).get("relation") == "inspection"]
    # Until the model records a finding, keep its selected fields ahead of
    # older incidental successes, without displacing fresh results.
    retained_fields = [k for k in working if nodes[k].get("region")]
    priority = dict.fromkeys([*focus, *inspected, *reversed(recent), *deferred, *retained_fields,
                              *working, *nodes])
    for key in priority:
        row = nodes[key]
        status = classify(nodes, key, ready)
        index[key] = dict(kind=row["kind"], version=row["version"], status=status)
        if "previous_through" in row and row["kind"] in STATES:
            index[key]["previous_through"] = row["previous_through"]
        if status == "invalidated":
            continue
        if status in {"open", "suspended", "limited"} and row["kind"] in {"goal", "question", "commitment"}:
            opened.append(key)
        if row["kind"] in STATES:
            if key in selected:
                objects[key] = {k: row[k] for k in ("text", "status", "depends", "refs", "scope", "author", "diagnostics")
                                if k in row}
            else:
                index[key]["label"] = row["text"][:160]
            continue
        details = dict(tool=row["tool"], status=status, depends=row["depends"],
                       targets=row.get("targets", []), purpose=row["text"])
        if row.get("member_of"):
            index[key]["member_of"] = row["member_of"]
        if row.get("source_node"):
            index[key]["source_node"] = row["source_node"]
        if row.get("same_view_as"):
            index[key]["same_view_as"] = row["same_view_as"]
        if row.get("part_of"):
            index[key]["part_of"] = row["part_of"]
        if row.get("rechecked"):
            index[key]["rechecked"] = row["rechecked"]
        if row.get("parts") or row.get("stopped"):
            index[key]["continuation"] = dict(parts=row.get("parts", []), stopped=row.get("stopped"),
                                              waited_ms=row.get("waited_ms", 0))
        if "outline" in row.get("receipt", {}):
            index[key]["outline"] = deepcopy(row["receipt"]["outline"])
        if status in CITABLE:
            eligible.append(key)
            receipt = row["receipt"]
            index[key]["tool"] = row["tool"]
            if row.get("reused_from"):
                index[key]["reused_from"] = row["reused_from"]
            if row.get("same_view_as") and key not in focus:
                index[key].update(ref=receipt["ref"], expand_with_focus=key)
                continue
            if row["text"] != row["tool"]:
                index[key]["purpose"] = row["text"][:160]
            retained = key in working and len(receipt["summary"]) <= remaining
            if key not in selected and not retained:
                index[key].update(ref=receipt["ref"], expand_with_focus=key)
            if key in selected or retained:
                summary = receipt["summary"]
                if key in required or len(summary) <= remaining:
                    observations[key] = dict(details, summary=summary, ref=row["receipt"]["ref"])
                    if key not in required:
                        remaining -= len(summary)
                else:
                    observations[key] = dict(details, expand_with_focus=key, ref=row["receipt"]["ref"])
        else:
            index[key]["tool"] = row["tool"]
            if row["text"] != row["tool"]:
                index[key]["purpose"] = row["text"][:160]
            if "reason" in row:
                details["reason"] = row["reason"]
            if "receipt" in row:
                details["diagnostic"] = row["receipt"]["summary"]
            limits[key] = details
    # Select by relevance first. Present the retained originals in stable
    # event order, independent of receipt races or sorted snapshot keys.
    def ordered(items):
        return {k: items[k] for k in sorted(items, key=lambda k: (nodes[k].get("recorded_at", 0), k))}

    omitted = [k for k in requested if k in observations and "summary" not in observations[k]]
    return dict(index=ordered(index), objects=ordered(objects), observations=ordered(observations), limits=limits,
                deferred=omitted,
                open=opened, eligible_refs=eligible,
                diagnostic_refs=[k for k, r in nodes.items() if r["status"] in {"unknown", "error", "blocked"}])
