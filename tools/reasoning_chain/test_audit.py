import json
import sqlite3

import pytest

from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
from capstone_agent.native_work import NativeWork
from audit import audit, project

TASK = "pi-" + "a" * 64
PUBLIC = dict(task_id=TASK, workspace="w", attempt_id="a", phase="completed", open_count=0)


def fixture(root):
    path = root / "work" / TASK / "events.sqlite3"
    path.parent.mkdir(parents=True)
    journal = WorkJournal(path, "w", "a")
    access = Access("s", "r", "l", "scope", "catalog", {"compute": Grant("v1", (), lambda _: True)})
    work = Work(journal, lambda: access)
    work.instruct(TASK, "private instruction", scope={}, expected=0)
    work.decide(work.claim()["request"], {"changes": [
        dict(kind="question", id="need", version=0, text="private goal", status="open"),
        dict(id="job", version=0, tool="compute", arguments={}, targets=["need"]),
    ]})
    call, = work.dispatch()
    work.observe(call["request"], status="error", summary="private failure", ref="private ref")
    work.decide(work.claim()["request"], {}, build_answer=lambda nodes: NativeWork._delivery(
        nodes, "private answer", False))
    record = dict(task_id=TASK, parent_attempt_id="a")
    (root / "records").mkdir()
    (root / "records" / (TASK + ".json")).write_text(json.dumps(dict(
        request=dict(record, managed_workspace="w"),
        result=dict(record, status="completed", answer="private answer"))))
    return journal


def test_shadow_preserves_gap_and_reads_only(tmp_path):
    journal = fixture(tmp_path)
    before = journal.path.read_bytes()
    report = audit(tmp_path, TASK, "w", "a", PUBLIC)
    assert report["flags"] == ["missing_native_outcome", "public_gaps_absent"]
    assert report["shadow"]["gaps"] == {"question": 1}
    assert report["shadow"]["fulfillment"] == "limited"
    assert report["shadow"]["acceptance"] == "undecided"
    assert report["responses"] == {"planned": 1, "delivery": 1}
    assert report["single_slot_routes"]["execute"] == 1
    assert "private" not in json.dumps(report)
    assert journal.path.read_bytes() == before


def test_wrong_attempt_or_changed_journal_is_rejected(tmp_path):
    journal = fixture(tmp_path)
    with pytest.raises(InvalidPlan):
        audit(tmp_path, TASK, "w", "a", dict(PUBLIC, attempt_id="b"))
    with sqlite3.connect(journal.path) as db:
        db.execute("UPDATE work_events SET checksum='invalid' WHERE seq=2")
    with pytest.raises(InvalidPlan):
        audit(tmp_path, TASK, "w", "a", PUBLIC)


@pytest.mark.parametrize("change", [
    {"outcome": "complete"}, {"outcome": "other"}, {"limits": ["absent"]},
    {"limits": ["need", "need"]}, {"text": "different"},
])
def test_ambiguous_projection_cannot_establish_fulfillment(tmp_path, change):
    state = fixture(tmp_path).load()
    state["result"].update(change)
    assert project(state, dict(status="completed", answer="private answer"), PUBLIC) == {"fulfillment": "unknown"}
