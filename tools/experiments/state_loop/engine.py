"""Offline, single-work experiment. No Pi session, tool runtime or authority access."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import cognition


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
        self.instructions = {}
        try:
            for seq, kind, body in self.db.execute("SELECT seq,kind,body FROM log ORDER BY seq"):
                self._apply(kind, json.loads(body))
                self.seq = seq
        except Exception:
            self.db.close()
            raise

    def _apply(self, kind, data):
        s = self.state
        if kind in {"plan", "answer", "inspect", "focus", "rejected", "model_failure", "cancel"}:
            s.pop("claim", None)
            s.pop("interruption", None)
        if kind in {"plan", "answer", "inspect", "focus"} and "cognitive_delta" in data:
            delta = data.pop("cognitive_delta")
            s["cognition"].update(delta["changes"])
            s["focus_on"] = delta["focus_on"]
        if kind == "instruction":
            require(data["binding"] == self.binding, "work or catalog mismatch")
            if "instruction_id" in data:
                self.instructions[data["instruction_id"]] = (
                    data["revision"], self._fingerprint(data["goal"], data["scopes"], data.get("carry", [])))
            self.state = dict(data, nodes={}, receipts={}, pending={}, focus=[], decisions=[],
                              turns=0, answer=None, stopped=False, wake="instruction", error=None)
            self.state["receipts"] = data["retained"]
            self.state.setdefault("cognition", {})
            self.state["focus_on"] = data.get("focus_on", [])
        elif kind == "model_claim":
            s["claim"] = data
        elif kind == "model_unknown":
            s["interruption"] = data["type"]
        elif kind == "plan":
            data["focus_versions"] = {k: s["cognition"][k]["version"] for k in s["focus_on"]}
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
        elif kind in {"inspect", "focus"}:
            s["error"] = None
            s["turns"] += 1
            s.update(focus=data.get("refs", []), wake="requested_detail" if kind == "inspect" else "requested_context")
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
            if data.get("origin") != "host":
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

    @staticmethod
    def _fingerprint(goal, scopes, carry):
        return sha256(encode([goal, scopes, carry]).encode()).hexdigest()

    def instruct(self, goal, scopes, *, instruction_id=None, expected_revision=None, carry=None):
        """Host supplies the full accepted instruction and versioned input dimensions."""
        require(isinstance(scopes, dict) and all(isinstance(k, str) and k for k in scopes) and all(
            isinstance(v, str) and v for v in scopes.values()), "invalid scope")
        require(all(set(r.scopes) <= scopes.keys() for r in self.reads.values()), "missing dimension")
        goal = text(goal, 4000)
        carry = [] if carry is None else carry
        identity = {}
        if instruction_id is not None:
            identity["instruction_id"] = text(instruction_id, 128)
            previous = self.instructions.get(instruction_id)
            if previous:
                require(previous[1] == self._fingerprint(goal, scopes, carry), "instruction identity reused")
                return previous[0]
        revision = self.state.get("revision", 0)
        require(expected_revision is None or
                (type(expected_revision) is int and expected_revision == revision), "superseded instruction")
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
        graph = cognition.revise(self.state, scopes, retained, carry)
        focus_on = [k for k in carry if graph[k]["status"] not in cognition.RETIRED]
        self._commit("instruction", dict(binding=self.binding, goal=goal, scopes=scopes,
                                        cognition=graph, focus_on=focus_on, carry=carry,
                                        revision=revision + 1, retained=retained, **identity))
        return revision + 1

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

    def view(self, *, link_exceptions=False, cognitive=False):
        s = self.state
        require(s.get("wake") and not s["stopped"], "not a decision boundary")
        rows = s["receipts"]
        # Keep adverse facts and recent observations. A folded success retains its handle.
        recent = set(s["decisions"][-1]["nodes"]) if s["decisions"] else set(rows)
        if s["cognition"] and (not s["decisions"] or s["wake"] == "requested_context"):
            recent = set()
        evidence = {}
        for key, row in rows.items():
            item = {"status": row["status"]}
            if key in recent or row["status"] != "ok" or key in s["focus"] or (not s["cognition"] and any(
                    key in decision["basis"] for decision in s["decisions"])):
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
                  for d in s["decisions"] if not s["cognition"] or any(
                      k in s["focus_on"] and s["cognition"][k]["version"] == version
                      for k, version in d["focus_versions"].items())}
        available = self.available()
        view = dict(goal=s["goal"], revision=s["revision"], scopes=s["scopes"],
                    boundary=self.boundary(), reason=s["wake"], questions=issues, evidence=evidence,
                    latest_completed=sorted(recent),
                    correction=s["error"] if s["wake"] == "correct_decision" else None,
                    choices={k: dict(description=v.description, requires=list(v.inputs))
                             for k, v in self.reads.items() if k in available},
                    remaining=8 - s["turns"])
        if cognitive or s["cognition"]:
            view = cognition.compile_view(s, view, self.reads)
        return deepcopy(view)

    def boundary(self):
        """Summarize the unresolved decision, not the number of completed tools."""
        s = self.state
        require(s.get("wake") and not s["stopped"], "not a decision boundary")
        wake = s["wake"]
        if wake == "instruction":
            return {"cause": "new_instruction" if s["revision"] == 1 else "revised_instruction"}
        if wake == "requested_detail":
            return {"cause": wake, "requested": sorted(s["focus"])}
        if wake == "requested_context":
            return {"cause": wake, "requested": sorted(s["focus_on"])}
        if wake in ("correct_decision", "resume_decision"):
            return {"cause": wake}
        latest = s["decisions"][-1]
        changes = {}
        for key in sorted(latest["nodes"]):
            status = s["receipts"][key]["status"]
            if status != "ok":
                changes.setdefault(status, []).append(key)
        return {"cause": "exceptions" if changes else "segment_complete",
                "targets": latest["targets"], "exceptions": changes}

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

    def decide(self, revision, proposal, *, include_inputs=False, request_id=None, host=False):
        s = self.state
        claim = s.get("claim")
        require(revision == self.seq and s.get("wake") and not s["stopped"]
                and (host or s["turns"] < 8), "stale or exhausted decision")
        require(request_id == (claim["id"] if claim else None), "wrong model request")
        if claim:
            require(not host, "pending model request")
            include_inputs = claim["include_inputs"]
        require(isinstance(proposal, dict), "decision object required")
        require(not host or set(proposal) == {"answer", "refs"}, "invalid host projection")
        change = {}
        if "changes" in proposal or "focus_on" in proposal:
            proposal = dict(proposal)
            changes = proposal.pop("changes", [])
            selected = proposal.pop("focus_on", None)
            change["cognitive_delta"] = cognition.edit(s, changes, selected)
            if not proposal:
                require(not changes and selected and set(selected) != set(s["focus_on"]), "invalid refocus")
                self._commit("focus", change)
                return
        rows = s["receipts"]
        if set(proposal) == {"answer", "refs"}:
            refs = ids(proposal["refs"], rows)
            require(refs or not any(r["status"] in {"ok", "gap", "conflict"} for r in rows.values()),
                    "answer needs evidence")
            require(all(rows[k]["status"] in {"ok", "gap", "conflict"} for k in refs),
                    "failed or blocked work cannot support claims")
            result = dict(**change, answer=text(proposal["answer"], 2000),
                          refs={k: rows[k]["ref"] for k in refs})
            if host:
                result["origin"] = "host"
            self._commit("answer", result)
            return
        if set(proposal) == {"inspect"}:
            refs = ids(proposal["inspect"], rows)
            require(0 < len(refs) <= 3 and refs != s["focus"] and
                    all(rows[k]["status"] in {"ok", "gap", "conflict"} for k in refs), "invalid expansion")
            self._commit("inspect", {"refs": refs, **change})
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
        self._commit("plan", dict(**change, issue=text(proposal["issue"]), hypothesis=text(proposal["hypothesis"]),
                                  targets=targets,
                                  basis=ids(proposal["basis"], rows), nodes=nodes))

    def cancel(self):
        self._commit("cancel", {})

    def step(self, *, submit=None, collect=None, completed_ref=None):
        """One durable transition pair. Resuming an unfinished dispatch never resends it."""
        s = self.state
        if not s or s["stopped"] or s["answer"] or s["wake"]:
            return False
        rows = s["receipts"]
        key = next(iter(s["pending"]), None)
        if completed_ref is not None:
            require(collect is not None and submit is None, "collector required")
            key = next((k for k, ref in s["pending"].items() if ref == completed_ref), None)
            require(key is not None, "unknown dispatch")
        if key is None or (submit is not None and collect is None):
            key = next((k for k, deps in s["nodes"].items()
                        if k not in s["pending"] and set(deps) <= rows.keys()), None)
            if key is None:
                return False
        spec = self.reads[key]
        deps = {k: rows[k] for k in s["nodes"][key]}
        scope = {k: s["scopes"][k] for k in spec.scopes}
        for row in deps.values():
            scope.update(row["scope"])
        ref = s["pending"].get(key) or uuid4().hex
        detail = None
        if key in s["pending"] and collect is None:
            return False
        if any(r["status"] != "ok" and spec.guard != (k, r["status"]) for k, r in deps.items()):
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

    def route(self, *, ready=None, capacity=1):
        """Derive the next action without dispatching or mutating state."""
        require(type(capacity) is int and 1 <= capacity <= self.max_expanded_nodes, "invalid capacity")
        s = self.state
        if not s or s["stopped"] or s["answer"]:
            return "idle"
        if s.get("claim"):
            return "reconcile_model"
        if s["nodes"]:
            if len(s["pending"]) >= capacity:
                return "wait_read"
            if any(k not in s["pending"] and set(deps) <= s["receipts"].keys()
                   for k, deps in s["nodes"].items()):
                return "execute"
            require(s["pending"], "no runnable node or pending read")
            return "wait_read"
        require(s["wake"] and not s["pending"], "missing decision boundary")
        if ready and s["wake"] in ("observations_ready", "no_more_reads") and ready(deepcopy(s["receipts"])):
            return "deliver"
        return "model" if s["turns"] < 8 else "exhausted"

    def snapshot(self):
        """Internal observation only. No callbacks, model material or new events."""
        s = self.state
        statuses = {}
        for row in s.get("receipts", {}).values():
            status = row["status"]
            statuses[status] = statuses.get(status, 0) + 1
        return dict(watermark=self.seq, revision=s.get("revision", 0),
                    instruction_id=s.get("instruction_id"), completed=bool(s.get("answer")),
                    stopped=bool(s.get("stopped")), pending_reads=len(s.get("pending", {})),
                    remaining_nodes=len(s.get("nodes", {})), receipts=statuses,
                    decision_pending=bool(s.get("claim")), interrupted=bool(s.get("interruption")))

    def claim_model(self, *, include_inputs=False, project=None):
        """Fence competing workers before sending. Keep only a digest of the model input."""
        require(self.route() == "model", "not ready for a model")
        view = project(self) if project else self.view()
        payload = encode(view)
        request = dict(id=uuid4().hex, revision=self.state["revision"], watermark=self.seq,
                       boundary=self.boundary(),
                       reason=self.state["wake"], include_inputs=include_inputs,
                       digest=sha256(payload.encode()).hexdigest())
        self._commit("model_claim", request)
        return request["id"], json.loads(payload)

    def accept_model(self, request_id, choice):
        """Resolve one outstanding request, including a recovered response."""
        require(self.state.get("claim", {}).get("id") == request_id and request_id,
                "wrong model request")
        seq = self.seq
        try:
            self.decide(seq, choice, request_id=request_id)
        except ValueError as exc:
            if self.seq != seq or str(exc) == "stale writer":
                raise
            selection = choice.get("plan") if isinstance(choice, dict) else None
            self._commit("rejected", {"error": str(exc), "rejected_plan": encode(selection)[:300]})

    def confirm_failed(self, request_id):
        """Only the host may confirm a failed provider request after status lookup."""
        require(request_id and self.state.get("claim", {}).get("id") == request_id,
                "wrong model request")
        self._commit("model_failure", {"id": request_id, "type": "confirmed_failure"})

    def drive(self, model, *, include_inputs=False, pause_after=None, project=None,
              ready=None, render=None, submit=None, capacity=1):
        """Only a durable decision boundary can initiate inference."""
        require((ready is None) == (render is None), "incomplete delivery contract")
        require(submit is not None or capacity == 1, "parallel dispatch requires a submitter")
        while True:
            action = self.route(ready=ready, capacity=capacity if submit else 1)
            s = self.state
            if action == "idle":
                if s.get("answer"):
                    return deepcopy(s["answer"])
                reason = "Repeated invalid selection" if s.get("error") else "Cancelled" if s else "No instruction"
                return {"partial": reason, "saved": list(s.get("receipts", {}))}
            if action == "reconcile_model":
                return {"partial": "Decision pending", "request": s["claim"]["id"],
                        "saved": list(s["receipts"])}
            if action == "wait_read":
                return {"pending": dict(s["pending"]), "saved": list(s["receipts"])}
            if action == "execute":
                require(self.step(submit=submit), "execution stalled")
                if pause_after is not None and pause_after(s["receipts"].keys()):
                    return {"paused": self.seq}
                continue
            if action == "deliver":
                self.decide(self.seq, render(self), host=True)
                continue
            if action == "exhausted":
                return {"partial": "Decision limit reached", "saved": list(s["receipts"])}
            require(action == "model", "unsupported route")
            identity, view = self.claim_model(include_inputs=include_inputs, project=project)
            try:
                choice = model(view)
            except (TimeoutError, ConnectionError) as exc:
                self._commit("model_unknown", {"id": identity, "type": type(exc).__name__})
                return {"partial": "Decision interrupted", "request": identity, "saved": list(s["receipts"])}
            except json.JSONDecodeError:
                self.confirm_failed(identity)
                return {"partial": "Malformed response", "saved": list(s["receipts"])}
            self.accept_model(identity, choice)
