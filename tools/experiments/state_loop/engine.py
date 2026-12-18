"""Offline, single-work experiment. No Pi session, tool runtime or authority access."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


@dataclass(frozen=True)
class Read:
    description: str
    inputs: tuple[str, ...]
    scopes: tuple[str, ...]
    run: Callable[[dict, dict], tuple[str, str, dict]]
    guard: tuple[str, str] | None = None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def text(value, limit=500):
    require(isinstance(value, str) and 0 < len(value.strip()) and len(value) <= limit, "invalid text")
    return value


def ids(items, allowed):
    require(isinstance(items, list) and all(isinstance(x, str) and x in allowed for x in items)
            and len(set(items)) == len(items), "invalid or duplicate references")
    return items


class Loop:
    """A local journal is the only input on restart. Writes compare the event sequence."""

    max_expanded_nodes = 12

    def __init__(self, path: Path, work: str, version: str, reads: dict[str, Read]):
        self.db = sqlite3.connect(path)
        self.reads = dict(reads)
        self.binding = [text(work), text(version), {
            key: [spec.description, list(spec.inputs), list(spec.scopes), list(spec.guard or ())]
            for key, spec in reads.items()
        }]
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, kind TEXT, body TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS originals(ref TEXT PRIMARY KEY, body TEXT)")
        self.seq = 0
        self.state = {}
        try:
            for seq, kind, body in self.db.execute("SELECT seq,kind,body FROM log ORDER BY seq"):
                self._apply(kind, json.loads(body))
                self.seq = seq
        except Exception:
            self.db.close()
            raise

    def _apply(self, kind, data):
        s = self.state
        if kind == "instruction":
            require(data["binding"] == self.binding, "work or catalog mismatch")
            self.state = dict(data, nodes={}, receipts={}, pending={}, focus=[], decisions=[],
                              turns=0, answer=None, stopped=False, wake="instruction", error=None)
            self.state["receipts"] = data["retained"]
        elif kind == "plan":
            s["error"] = None
            s["turns"] += 1
            s["decisions"].append(data)
            s["nodes"].update(data["nodes"])
            s["focus"] = []
            s["wake"] = None
        elif kind == "model_failure":
            s["turns"] += 1
            s["wake"] = "resume_decision"
        elif kind == "rejected":
            s["turns"] += 1
            s.update(wake="correct_decision", stopped=data == s["error"], error=data)
        elif kind == "inspect":
            s["error"] = None
            s["turns"] += 1
            s.update(focus=data["refs"], wake="requested_detail")
        elif kind == "dispatch":
            s["pending"][data["id"]] = data["ref"]
        elif kind == "receipt":
            key = data["id"]
            s["pending"].pop(key, None)
            s["receipts"][key] = data
            s["nodes"].pop(key)
            if not s["nodes"]:
                s["wake"] = "observations_ready" if self.available() else "no_more_reads"
        elif kind == "answer":
            s["turns"] += 1
            s.update(answer=data, wake=None)
        elif kind == "cancel":
            s.update(stopped=True, wake=None, error=None)

    def _commit(self, kind, body, original=None):
        payload = encode(body)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute("SELECT coalesce(max(seq),0) FROM log").fetchone()[0]
            require(current == self.seq, "stale writer")
            self.db.execute("INSERT INTO log VALUES(?,?,?)", (current + 1, kind, payload))
            if original is not None:
                self.db.execute("INSERT INTO originals VALUES(?,?)", (body["ref"], encode(original)))
        self._apply(kind, json.loads(payload))
        self.seq += 1

    def instruct(self, goal, scopes):
        """Host supplies the full accepted instruction and versioned input dimensions."""
        require(isinstance(scopes, dict) and all(
            isinstance(v, str) and v for v in scopes.values()), "invalid scope")
        require(all(set(r.scopes) <= scopes.keys() for r in self.reads.values()), "missing dimension")
        old = self.state.get("receipts", {})
        # Reuse only successful reads, in this work, with unchanged transitive inputs.
        retained = {}
        while True:
            before = len(retained)
            for key, row in old.items():
                if (row["status"] == "ok" and row["inputs"].keys() <= retained.keys()
                        and all(scopes.get(k) == v for k, v in row["scope"].items())):
                    retained[key] = row
            if len(retained) == before:
                break
        self._commit("instruction", dict(binding=self.binding, goal=text(goal, 4000), scopes=scopes,
                                        revision=self.state.get("revision", 0) + 1, retained=retained))

    def _original(self, row):
        return json.loads(self.db.execute("SELECT body FROM originals WHERE ref=?", (row["ref"],)).fetchone()[0])

    def available(self):
        rows = self.state["receipts"]
        reachable = {k for k, r in rows.items() if r["status"] == "ok"}
        while True:
            more = {k for k, r in self.reads.items() if k not in rows and set(r.inputs) <= reachable
                    and (not r.guard or rows.get(r.guard[0], {}).get("status") == r.guard[1])}
            if more <= reachable:
                return more
            reachable.update(more)

    def view(self, *, link_exceptions=False):
        s = self.state
        require(s.get("wake") and not s["stopped"], "not a decision boundary")
        rows = s["receipts"]
        # Keep adverse facts and recent observations. A folded success retains its handle.
        recent = set(s["decisions"][-1]["nodes"]) if s["decisions"] else set(rows)
        evidence = {}
        for key, row in rows.items():
            item = {"status": row["status"]}
            if key in recent or row["status"] != "ok" or key in s["focus"] or any(
                    key in decision["basis"] for decision in s["decisions"]):
                item["summary"] = row["summary"]
            if key in s["focus"]:
                item["detail"] = self._original(row)
            evidence[key] = item
        if link_exceptions:
            roots = [k for k, r in rows.items() if r["status"] in ("gap", "conflict")]
            for parent in self.support(roots, depth=1):
                evidence[parent]["summary"] = rows[parent]["summary"]
        issues = {d["issue"]: {"previous_hypothesis": d["hypothesis"], "basis": d["basis"],
                               "completed": {k: rows[k]["status"] for k in d["nodes"]}}
                  for d in s["decisions"]}
        available = self.available()
        return deepcopy(dict(goal=s["goal"], revision=s["revision"], scopes=s["scopes"],
                             reason=s["wake"], questions=issues, evidence=evidence,
                             latest_completed=sorted(recent),
                             correction=s["error"] if s["wake"] == "correct_decision" else None,
                             choices={k: dict(description=v.description, requires=list(v.inputs))
                                      for k, v in self.reads.items() if k in available},
                             remaining=8 - s["turns"]))

    def support(self, roots, *, depth):
        """Traverse admitted input identities only. Never follow ordering or text."""
        rows = self.state["receipts"]
        frontier = set(ids(roots, rows))
        require(0 <= depth <= 8, "unsupported depth")
        seen = set()
        for _ in range(depth):
            parents = set()
            for key in frontier:
                for parent in self.reads[key].inputs:
                    current = rows.get(parent)
                    if current and rows[key]["inputs"].get(parent) == current["ref"]:
                        parents.add(parent)
            frontier = parents - seen
            seen.update(frontier)
        return seen

    def visible_inputs(self, keys, *, link_exceptions=False):
        """Load host values only for current, projected observations at this boundary."""
        evidence = self.view(link_exceptions=link_exceptions)["evidence"]
        refs = ids(keys, evidence)
        require(all("summary" in evidence[k] and evidence[k]["status"] in {"ok", "gap", "conflict"}
                    for k in refs), "required evidence not visible")
        return {k: self._original(self.state["receipts"][k]) for k in refs}

    def decide(self, revision, proposal, *, include_inputs=False):
        s = self.state
        require(revision == self.seq and s.get("wake") and s["turns"] < 8, "stale or exhausted decision")
        require(isinstance(proposal, dict), "decision object required")
        rows = s["receipts"]
        if set(proposal) == {"answer", "refs"}:
            refs = ids(proposal["refs"], rows)
            require(refs or not any(r["status"] in {"ok", "gap", "conflict"} for r in rows.values()),
                    "answer needs evidence")
            require(all(rows[k]["status"] in {"ok", "gap", "conflict"} for k in refs),
                    "failed or blocked work cannot support claims")
            self._commit("answer", dict(answer=text(proposal["answer"], 2000),
                                        refs={k: rows[k]["ref"] for k in refs}))
            return
        if set(proposal) == {"inspect"}:
            refs = ids(proposal["inspect"], rows)
            require(0 < len(refs) <= 3 and refs != s["focus"] and
                    all(rows[k]["status"] in {"ok", "gap", "conflict"} for k in refs), "invalid expansion")
            self._commit("inspect", {"refs": refs})
            return
        require(set(proposal) - {"after"} == {"issue", "hypothesis", "basis", "plan"}, "unknown decision shape")
        selected = ids(proposal["plan"], self.available())
        targets = selected.copy()
        require(len(targets) <= 12, "too many targets (limit 12). Select the desired output with its declared inputs or split the plan")
        if include_inputs:
            # Only fixed public read dependencies belong to the host grant.
            # Optional paths and after edges never trigger new reads.
            selected = selected.copy()
            for key in selected:
                for parent in self.reads[key].inputs:
                    if parent not in rows and parent not in selected:
                        selected.append(parent)
        after = proposal.get("after", {})
        require(targets and len(selected) <= self.max_expanded_nodes and isinstance(after, dict) and
                after.keys() <= set(selected), "unavailable selection")
        plan = {k: after.get(k, []) for k in selected}
        nodes = {}
        for key, after in plan.items():
            extra = ids(after, plan.keys() | rows.keys())
            spec = self.reads[key]
            deps = set(extra).union(spec.inputs)
            if spec.guard:
                deps.add(spec.guard[0])
            require(deps <= plan.keys() | rows.keys(), "missing input")
            nodes[key] = sorted(deps)
        reached = set(rows)
        while plan.keys() - reached:
            ready = {k for k in plan.keys() - reached if set(nodes[k]) <= reached}
            require(ready, "cyclic plan")
            reached.update(ready)
        self._commit("plan", dict(issue=text(proposal["issue"]), hypothesis=text(proposal["hypothesis"]),
                                  targets=targets,
                                  basis=ids(proposal["basis"], rows), nodes=nodes))

    def cancel(self):
        self._commit("cancel", {})

    def step(self, *, submit=None, collect=None):
        """One durable transition pair. Resuming an unfinished dispatch never resends it."""
        s = self.state
        if not s or s["stopped"] or s["answer"] or s["wake"]:
            return False
        rows = s["receipts"]
        key = next(iter(s["pending"]), None)
        if key is None:
            key = next(k for k, deps in s["nodes"].items() if set(deps) <= rows.keys())
        spec = self.reads[key]
        deps = {k: rows[k] for k in s["nodes"][key]}
        scope = {k: s["scopes"][k] for k in spec.scopes}
        for row in deps.values():
            scope.update(row["scope"])
        ref = s["pending"].get(key) or uuid4().hex
        detail = None
        if key in s["pending"] and collect is None:
            status, summary = "unknown", "Interrupted after dispatch. Reconcile before retry."
        elif any(r["status"] != "ok" and spec.guard != (k, r["status"]) for k, r in deps.items()):
            status, summary = "blocked", "Input unavailable: " + ", ".join(
                k for k, r in deps.items() if r["status"] != "ok")
        else:
            pending = key in s["pending"]
            if not pending:
                self._commit("dispatch", {"id": key, "ref": ref})
            fence = self.seq
            try:
                if pending:
                    outcome = collect(ref)
                else:
                    inputs = {k: self._original(deps[k]) for k in spec.inputs}
                    if submit is not None:
                        submit(ref, spec.run, dict(scope), inputs)
                        return True
                    outcome = spec.run(dict(scope), inputs)
                status, summary, detail = outcome
                require(status in {"ok", "gap", "conflict"} and isinstance(detail, dict)
                        and len(encode(detail)) <= 4096, "invalid fixture response")
                text(summary)
            except (TimeoutError, ConnectionError) as exc:
                status, summary, detail = "unknown", type(exc).__name__, None
            except Exception as exc:
                status, summary, detail = "error", type(exc).__name__, None
            require(fence == self.seq, "superseded dispatch")
        self._commit("receipt", dict(id=key, ref=ref, status=status, scope=scope, summary=summary,
                                     inputs={k: r["ref"] for k, r in deps.items()}), detail)
        return True

    def drive(self, model, *, include_inputs=False, pause_after=None):
        """The model is a stateless callback. No chat transcript is accepted or supplied."""
        while self.state and not self.state["stopped"] and not self.state["answer"]:
            if self.step():
                if pause_after is not None and pause_after(self.state["receipts"].keys()):
                    return {"paused": self.seq}
                continue
            if self.state["turns"] >= 8:
                return {"partial": "Decision limit reached", "saved": list(self.state["receipts"])}
            revision = self.seq
            view = self.view()
            try:
                choice = model(view)
            except (TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
                self._commit("model_failure", {"type": type(exc).__name__})
                return {"partial": "Decision interrupted", "saved": list(self.state["receipts"])}
            try:
                self.decide(revision, choice, include_inputs=include_inputs)
            except ValueError as exc:
                if self.seq != revision or str(exc) == "stale writer":
                    raise
                selection = choice.get("plan") if isinstance(choice, dict) else None
                self._commit("rejected", {"error": str(exc), "rejected_plan": encode(selection)[:300]})
        if self.state.get("stopped"):
            return {"partial": "Repeated invalid selection" if self.state["error"] else "Cancelled",
                    "saved": list(self.state["receipts"])}
        return deepcopy(self.state.get("answer"))
