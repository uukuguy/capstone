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

from .work_graph import digest, encode, require, text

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
    require(old in {"active", "done", "cancelled"} or not before and kind == "instruction",
            "Work must start with an instruction")
    if kind == "instruction" or reset:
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
        elif kind == "cancelled":
            require(next_claim is None, "Cancelled work retained a claim")
        elif kind in {"dispatch", "observed", "withdrawn", "delivery"}:
            require(next_claim == claim, "Unexpected model claim change")
        else:
            require(False, "Unknown work transition")
        allowed = {"delivery": {"done"}, "decision": {"active", "done"}, "cancelled": {"cancelled"}}
        require(new in allowed.get(kind, {"active"}), "Invalid work status change")
    proposed_revision = patch.get("revision", before.get("revision"))
    require(type(proposed_revision) is int and proposed_revision == revision, "Invalid work revision")
    require((new == "done" and isinstance(result, dict) and next_claim is None)
            or (new != "done" and result is None), "Invalid work result ownership")


def reduce_event(state, event):
    require(event["schema"] == SCHEMA and event["seq"] == state.get("seq", 0) + 1,
            "Invalid work stream sequence")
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
