from copy import deepcopy
import json

import pytest

from capability_agent.runtime.work_graph import InvalidPlan
from session import compare, conversation_task, native_facts
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Work, Access


def events(attempt="one", first=1):
    base = dict(thread_id="thread", attempt_id=attempt, work_id="work")
    return [
        dict(base, event_type="command_accepted", event_seq=first, command_id="cmd-" + attempt),
        dict(base, event_type="attempt_started", event_seq=first + 1),
        dict(base, event_type="attempt_completed", event_seq=first + 2, state_ref=attempt, has_answer=True,
             fulfillment="complete"),
    ]


def journal(thread, attempt):
    return dict(revision=1, through=3, outcome="complete", updates=set(), receipt=True,
                selected="one" if attempt == "two" else None, predecessor=None)


def test_selected_history_does_not_prove_shared_revision():
    sample = events() + events("two", 5)
    sample[3]["state_ref"] = "one"
    sample[5]["state_ref"] = "one"
    sample[5]["fulfillment"] = None
    original = deepcopy(sample)
    one, two = compare(sample, journal)
    assert one["flags"] == []
    assert two["history_selected"] and not two["predecessor_bound"] and two["inherited_state"]
    assert two["flags"] == ["unbound_public_state", "fulfillment_not_reproduced"]
    assert sample == original


@pytest.mark.parametrize("fault", ["duplicate", "foreign", "reorder", "lost", "redirect"])
def test_rejects_mismatched_submission(fault):
    sample = events()
    if fault == "duplicate":
        sample.extend(events("one", 4))
    if fault == "foreign":
        sample[1]["thread_id"] = "other"
    if fault == "reorder":
        sample[2]["event_seq"] = 1
    if fault == "lost":
        sample.pop(0)
    if fault == "redirect":
        sample[2]["work_id"] = "other"
    with pytest.raises(InvalidPlan):
        compare(sample, journal)


def test_consumption_requires_corresponding_work_update():
    accepted, started, published = events()
    admitted = dict(started, event_seq=3, event_type="instruction_admitted", instruction_id="revision")
    published["event_seq"] = 4
    sample = [accepted, started, admitted, published]
    assert compare(sample, journal)[0]["flags"] == ["instruction_set_mismatch"]
    assert compare(sample, lambda *_: None)[0]["flags"] == ["missing_work_stream"]
    assert compare(sample[:-1], journal)[0]["flags"] == ["awaiting_result"]


def test_read_only_join_with_legacy_journal(tmp_path):
    task = conversation_task("one")
    path = tmp_path / "work" / task / "events.sqlite3"
    path.parent.mkdir(parents=True)
    work = Work(WorkJournal(path, "ws", "one"), lambda: Access("thread", "one", task, "scope", "source", {}))
    work.instruct(task, "private input", expected=0, scope={})
    work.deliver({"text": "private answer"})
    binding = dict(parent_attempt_id="one", task_id=task)
    saved = dict(request=dict(binding, managed_workspace="ws", business_context={"workspace_id": "thread"}),
                 result=dict(binding, status="completed", answer="private answer"))
    (tmp_path / "records").mkdir()
    (tmp_path / "records" / (task + ".json")).write_text(json.dumps(saved))
    before = work.snapshot()
    report = compare(events(), lambda t, a: native_facts(tmp_path, t, a))
    assert report[0]["flags"] == ["no_saved_binding"]
    assert "private" not in json.dumps(report) and work.snapshot() == before
    with pytest.raises(InvalidPlan):
        native_facts(tmp_path, "other", "one")
