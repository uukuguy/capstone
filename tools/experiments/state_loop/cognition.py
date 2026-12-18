"""Versioned business judgments. Only the engine can bind observations and identity."""

from copy import deepcopy
import re


STATES = {
    "goal": {"open", "resolved", "suspended"},
    "question": {"open", "resolved", "suspended"},
    "constraint": {"active"},
    "concept": {"candidate", "matched"},
    "hypothesis": {"proposed", "supported", "refuted"},
    "decision": {"selected", "withdrawn"},
    "commitment": {"open", "resolved"},
}
RETIRED = {"invalidated", "withdrawn", "refuted"}
GLOBAL = {"goal", "constraint", "commitment"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def references(value, allowed):
    check(isinstance(value, list) and len(value) <= 16
          and all(isinstance(k, str) and k in allowed for k in value)
          and len(set(value)) == len(value), "invalid cognitive references")
    return value


def closure(graph, roots):
    found = set()
    queue = list(roots)
    while queue:
        key = queue.pop()
        if key not in found:
            found.add(key)
            queue.extend(graph[key]["depends"])
    return found


def invalidate(graph, invalid, edited):
    """A new parent version invalidates unchanged descendants even if its ID is reused."""
    while True:
        more = {k for k, row in graph.items() if k not in edited and row["status"] not in RETIRED
                and (set(row["depends"]) & invalid or any(
                    graph[parent]["version"] != version or graph[parent]["status"] in RETIRED
                    for parent, version in row["depends"].items()))}
        if more <= invalid:
            break
        invalid |= more
    for key in invalid:
        if graph[key]["status"] != "invalidated":
            graph[key]["version"] += 1
            graph[key]["status"] = "invalidated"


def revise(state, scopes, retained, carry):
    """An accepted instruction explicitly selects what can survive. No implicit preference reuse."""
    graph = deepcopy(state.get("cognition", {}))
    selected = set(references(carry, graph))
    invalid = {k for k, row in graph.items() if k not in selected or
               any(scopes.get(dim) != value for dim, value in row["scope"].items()) or
               any(retained.get(r, {}).get("ref") != ref for r, ref in row["refs"].items())}
    invalidate(graph, invalid, set())
    return graph


def edit(state, changes, focus):
    graph = deepcopy(state["cognition"])
    rows = state["receipts"]
    check(isinstance(changes, list) and len(changes) <= 16, "invalid change count")
    edited = set()
    for item in changes:
        check(isinstance(item, dict) and set(item) == {
            "id", "version", "kind", "text", "status", "depends", "refs", "scope"}, "invalid change shape")
        key, kind, value = item["id"], item["kind"], item["text"]
        check(isinstance(key, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", key)
              and key not in edited, "invalid or duplicate cognitive id")
        old = graph.get(key, {})
        check(type(item["version"]) is int and item["version"] == old.get("version", 0), "stale cognitive version")
        check(isinstance(kind, str) and kind in STATES and old.get("kind", kind) == kind
              and isinstance(item["status"], str) and item["status"] in STATES[kind], "invalid kind or status")
        check(isinstance(value, str) and value.strip() and len(value) <= 500, "invalid statement")
        refs = references(item["refs"], rows)
        check(all(rows[r]["status"] in {"ok", "gap", "conflict"} for r in refs), "unverified basis")
        if item["status"] in {"resolved", "matched", "supported", "refuted"}:
            check(refs, "missing judgment basis")
        if item["status"] in {"matched", "supported"}:
            check(all(rows[r]["status"] == "ok" for r in refs), "positive basis required")
        scope = references(item["scope"], state["scopes"])
        graph[key] = dict(kind=kind, text=value, status=item["status"], version=item["version"] + 1,
                          revision=state["revision"], author="model",
                          scope={k: state["scopes"][k] for k in scope},
                          refs={r: rows[r]["ref"] for r in refs}, depends={})
        edited.add(key)
    check(len(graph) <= 128, "cognitive capacity reached")
    for item in changes:
        parents = references(item["depends"], graph)
        graph[item["id"]]["depends"] = {k: graph[k]["version"] for k in parents}
    invalidate(graph, set(), edited)
    for key in edited:
        parents = graph[key]["depends"]
        check(key not in closure(graph, parents), "cognitive cycle")
        check(all(graph[p]["status"] not in RETIRED for p in parents), "retired dependency")
    selected = references(focus, graph)
    check(all(graph[k]["status"] not in RETIRED for k in selected), "retired focus")
    return {"changes": {k: row for k, row in graph.items() if row != state["cognition"].get(k)},
            "focus_on": selected}


def compile_view(state, view):
    """Resolve the decision's business dependencies. Other items stay addressable."""
    graph = state["cognition"]
    if not graph:
        return view
    roots = set(state["focus_on"])
    roots.update(k for k, r in graph.items() if r["kind"] in GLOBAL and r["status"] not in RETIRED)
    adverse = {k for k, row in state["receipts"].items() if row["status"] != "ok"}
    # Refutation is no longer a valid prerequisite but is critical counterevidence.
    roots.update(k for k, row in graph.items() if row["status"] == "refuted" or
                 (set(row["refs"]) & adverse and row["status"] not in RETIRED))
    chosen = closure(graph, roots)
    linked = set()
    objects, index = {}, {}
    for key, row in sorted(graph.items()):
        index[key] = {k: row[k] for k in ("kind", "version", "status")}
        if key not in chosen or row["status"] == "invalidated":
            continue
        check(all(state["receipts"].get(r, {}).get("ref") == ref for r, ref in row["refs"].items()),
              "stale decision evidence")
        linked.update(row["refs"])
        objects[key] = dict(row, refs=sorted(row["refs"]))
    for r in linked:
        view["evidence"][r]["summary"] = state["receipts"][r]["summary"]
    view["decision_request"] = {"focus": state["focus_on"], "objects": objects, "index": index,
                                "open_questions": sorted(k for k, row in graph.items()
                                                         if row["kind"] == "question" and row["status"] == "open")}
    return view
