"""Independent finite oracle for the Work lifecycle, not business fulfillment."""
from itertools import product

import pytest

from capability_agent.runtime.work_graph import InvalidPlan
from capability_agent.runtime.work_journal import CONTROL, SCHEMA, WorkJournal, changes, reduce_event
from capability_agent.runtime.work_runtime import _lifecycle


STATES = (None, "active", "done", "cancelled")
# Target by source state. A dash means the transition is forbidden.
TABLE = {
    "instruction": ("active", "active", "active", "active"),
    "handoff": ("-", "active", "done", "cancelled"),
    "reset": ("-", "active", "active", "cancelled"),
    "retired_confirmed": ("-", "active", "done", "cancelled"),
    "cancelled": ("-", "cancelled", "-", "-"),
    "delivery": ("-", "done", "-", "-"),
    "dispatch": ("-", "active", "-", "-"),
    "observed": ("-", "active", "-", "-"),
    "withdrawn": ("-", "active", "-", "-"),
    "unknown": ("-", "-", "-", "-"),
}


def snapshot(status):
    if status is None:
        return {}
    return dict(status=status, revision=2, claim=None, result={"text": "old"} if status == "done" else None)


def event(kind, patch, **details):
    return dict(schema=SCHEMA, control=CONTROL, seq=1, kind=kind, patch=patch, details=details)


@pytest.mark.parametrize("action", TABLE)
def test_host_and_replay_match_lifecycle_table(action):
    kind = "handoff" if action == "reset" else action
    details = {"reset": action == "reset"} if kind == "handoff" else {}
    for source, target in zip(STATES, TABLE[action], strict=True):
        before = snapshot(source)
        updates = {"result": {"text": "new"}} if kind == "delivery" else {}
        if target == "-":
            with pytest.raises(InvalidPlan):
                _lifecycle(before, kind, updates, details)
        else:
            after = _lifecycle(before, kind, updates, details)
            assert after["status"] == target
            copy = before.copy()
            reduce_event(copy, event(kind, changes(before, after), **details))
            assert copy == dict(after, seq=1)
        # Mutate both status and revision independently of the host's proposal.
        current = before.get("revision", 0)
        assert isinstance(current, int)
        for status, delta in product(STATES[1:], (-1, 0, 1, 2)):
            revision = current + delta
            patch = dict(status=status, revision=revision,
                         result={"text": "old"} if status == "done" else None)
            valid = status == target and delta == int(action in {"instruction", "reset"})
            state = before.copy()
            if valid:
                reduce_event(state, event(kind, patch, **details))
            else:
                with pytest.raises(InvalidPlan):
                    reduce_event(state, event(kind, patch, **details))
                assert state == before


def test_rejected_append_is_atomic_and_legacy_replay_has_no_new_admission(tmp_path):
    journal = WorkJournal(tmp_path / "state.db", "workspace", "work")
    journal.append({}, dict(snapshot("active"), revision=1), "instruction", {})
    before = journal.load()
    with pytest.raises(InvalidPlan):
        journal.append(before, dict(before, status="done", result={"text": "bad"}), "observed", {})
    assert journal.load(replay=True) == journal.load() == before
    old = event("legacy", {"status": "active"})
    old["control"] = "work-lifecycle/999"
    with pytest.raises(InvalidPlan):
        reduce_event({}, old)
    del old["control"]
    state = {}
    reduce_event(state, old)
    assert state == {"seq": 1, "status": "active"}


@pytest.mark.parametrize("kind", ["decision", "inspect", "model_failure", "rejected",
                                  "model_queue", "model_permit", "model_superseded"])
def test_stale_decision_cannot_release_or_replace_current_claim(kind):
    before = dict(snapshot("active"), claim={"request": "current", "revision": 2})
    with pytest.raises(InvalidPlan):
        reduce_event(before, event(kind, {"claim": None}, request="stale"))
    assert before["claim"] == {"request": "current", "revision": 2}
