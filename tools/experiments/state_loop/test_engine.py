"""Offline tests for decision boundaries, not checks of a model's prose."""

import json
import pytest

from .cases import anhui, inventory, observation
from .compare import trial
from .engine import Loop, Read
from .replay import replay, summary


def start(tmp_path, case=inventory):
    goal, dims, reads = case()
    loop = Loop(tmp_path / "work.db", "work", "v1", reads)
    loop.instruct(goal, dims)
    return loop


def reopen(tmp_path, loop):
    loop.db.close()
    return Loop(tmp_path / "work.db", "work", "v1", loop.reads)


def plan(*keys, basis=(), **extra):
    return dict(issue="supply", hypothesis="pending", plan=list(keys), basis=list(basis), **extra)


def settle(loop):
    while loop.step():
        pass


def test_answer_without_planning_or_evidence(tmp_path):
    loop = start(tmp_path)
    assert loop.drive(lambda v: {"answer": "请确认库区。", "refs": []})["refs"] == {}
    assert loop.state["turns"] == 1 and not loop.state["receipts"]


def test_cold_restart_at_every_boundary_and_conflict_revision(tmp_path):
    loop = start(tmp_path)
    assert "signed" not in loop.view()["choices"]
    loop.decide(loop.seq, plan("audit"), include_inputs=True)
    for key in ("key", "count", "audit"):
        loop = reopen(tmp_path, loop)
        with pytest.raises(ValueError):
            loop.view()
        assert loop.step()
        assert list(loop.state["receipts"])[-1] == key
    assert loop.state["turns"] == 1
    assert set(loop.view()["choices"]) == {"signed"}
    loop.decide(loop.seq, dict(plan("signed", basis=["audit"]), hypothesis="revise"))
    settle(loop)
    loop = reopen(tmp_path, loop)
    v = loop.view()
    assert v["questions"]["supply"]["previous_hypothesis"] == "revise"
    assert v["evidence"]["audit"]["status"] == "conflict"
    assert "summary" not in v["evidence"]["count"]
    n = len(loop.state["receipts"])
    loop.decide(loop.seq, {"inspect": ["count"]})
    assert loop.view()["evidence"]["count"]["detail"] == {"n": 4}
    assert len(loop.state["receipts"]) == n
    loop.decide(loop.seq, {"answer": "4", "refs": ["count", "signed", "audit"]})
    assert reopen(tmp_path, loop).state["answer"] == loop.state["answer"]


def test_same_policy_branches_only_on_returned_facts(tmp_path):
    def policy(view):
        if view["reason"] == "instruction":
            return plan("audit")
        if "signed" in view["choices"]:
            return plan("signed", basis=["audit"])
        return {"answer": "done", "refs": list(view["evidence"])}
    for conflict in (True, False):
        path = tmp_path / str(conflict)
        path.mkdir()
        loop = start(path, lambda: inventory(conflict))
        out = loop.drive(policy, include_inputs=True)
        assert ("signed" in out["refs"]) is conflict
        assert loop.state["turns"] == (3 if conflict else 2)


def test_anhui_gap_blocks_only_dependents_and_stays_visible(tmp_path):
    loop = start(tmp_path, anhui)
    loop.decide(loop.seq, plan("series"), include_inputs=True)
    settle(loop)
    rows = loop.state["receipts"]
    assert rows["series"]["status"] == "blocked"
    assert rows["mapping"]["status"] == rows["partition"]["status"] == "gap"
    assert list(loop.view()["choices"]) == ["alternate"]
    loop.decide(loop.seq, plan("alternate"))
    settle(loop)
    assert "51032001" in loop.view()["evidence"]["mapping"]["summary"]
    assert loop.view()["choices"] == {}
    for ref in ["series", "fabricated"]:
        with pytest.raises(ValueError):
            loop.decide(loop.seq, {"answer": "no", "refs": [ref]})
    assert loop.state["turns"] == 2


def test_correction_invalidates_transitive_inputs_and_late_decisions(tmp_path):
    loop = start(tmp_path)
    loop.decide(loop.seq, plan("audit"), include_inputs=True)
    settle(loop)
    old = loop.seq
    key = loop.state["receipts"]["key"]["ref"]
    loop.instruct("改为第二天，仍禁止相加", {"day": "D2", "zone": "north"})
    with pytest.raises(ValueError):
        loop.decide(old, {"answer": "yesterday", "refs": ["key"]})
    loop = reopen(tmp_path, loop)
    assert list(loop.view()["evidence"]) == ["key"]
    assert loop.state["receipts"]["key"]["ref"] == key
    assert loop.view()["questions"] == {}
    loop.decide(loop.seq, plan("count"))
    settle(loop)
    assert "7" in loop.view()["evidence"]["count"]["summary"]


def test_contract_does_not_allow_implicit_or_forged_actions(tmp_path):
    loop = start(tmp_path)
    for action in (plan("count"), plan("absent"), plan("signed"), plan("key", basis=["other"]),
                   plan("key", "count", after={"key": ["count"]}), plan("key", facts={"x": 3}),
                   {"inspect": ["other"]}, {"answer": "result", "refs": ["other"]}):
        with pytest.raises(ValueError):
            loop.decide(loop.seq, action)
    assert loop.seq == 1
    for work, version in (("other", "v1"), ("work", "v2")):
        with pytest.raises(ValueError, match="mismatch"):
            Loop(tmp_path / "work.db", work, version, loop.reads)


def test_in_flight_interruption_marks_unknown_without_replay(tmp_path):
    loop = start(tmp_path)
    loop.decide(loop.seq, plan("count"), include_inputs=True)
    loop._commit("dispatch", {"id": "key", "ref": "unfinished"})
    loop = reopen(tmp_path, loop)
    assert loop.drive(lambda _: pytest.fail())["pending"] == {"key": "unfinished"}
    assert not loop.step()
    def lost(_):
        raise ConnectionError
    loop.step(collect=lost)
    settle(loop)
    assert [r["status"] for r in loop.state["receipts"].values()] == ["unknown", "blocked"]
    assert loop.db.execute("SELECT count(*) FROM log WHERE kind='dispatch'").fetchone()[0] == 1
    assert loop.drive(lambda v: {"answer": "未确认，需核对原请求。", "refs": []})["refs"] == {}


def test_cancellation_fences_late_commit(tmp_path):
    def cancel(scope, inputs):
        other = Loop(tmp_path / "work.db", "work", "v1", loop.reads)
        other.cancel()
        other.db.close()
        return "ok", "late", {}
    loop = start(tmp_path, lambda: ("test", {}, {"read": Read("read", (), (), cancel)}))
    loop.decide(loop.seq, plan("read"))
    with pytest.raises(ValueError, match="stale writer"):
        loop.step()
    loop = reopen(tmp_path, loop)
    assert not loop.step() and not loop.state["receipts"]
    assert loop.drive(lambda v: pytest.fail())["partial"] == "Cancelled"


def test_failure_is_local_and_not_evidence(tmp_path):
    def fail(*args):
        raise RuntimeError("private diagnostic")
    loop = start(tmp_path, lambda: ("test", {}, {
        "bad": Read("test", (), (), fail), "other": observation("independent", "kept")}))
    loop.decide(loop.seq, plan("bad", "other"))
    settle(loop)
    assert "private diagnostic" not in json.dumps(loop.view())
    assert loop.view()["evidence"]["other"]["summary"] == "kept"
    with pytest.raises(ValueError):
        loop.decide(loop.seq, {"answer": "no", "refs": ["bad"]})


def test_repeated_invalid_choice_has_no_dispatch_and_halts(tmp_path):
    loop = start(tmp_path)
    assert loop.drive(lambda v: plan("fake"))["partial"] == "Repeated invalid selection"
    assert loop.state["turns"] == 2 and not loop.state["receipts"]


def test_model_timeout_can_resume_at_same_boundary(tmp_path):
    loop = start(tmp_path)
    loop.decide(loop.seq, plan("key"))

    def timeout(view):
        raise TimeoutError("do not save credentials")

    interrupted = loop.drive(timeout)
    assert interrupted["saved"] == ["key"]
    loop = reopen(tmp_path, loop)
    assert loop.drive(lambda _: pytest.fail())["request"] == interrupted["request"]
    loop.confirm_failed(interrupted["request"])
    assert loop.view()["reason"] == "resume_decision"
    assert loop.drive(lambda v: {"answer": "北区", "refs": ["key"]})["answer"] == "北区"
    assert loop.db.execute("SELECT count(*) FROM log WHERE kind='dispatch'").fetchone()[0] == 1


def test_retained_trace_replays_across_closes(tmp_path):
    answer = replay(tmp_path / "archived.db")
    assert set(answer["refs"]) == {"definitions", "object", "mapping", "partition", "alternate"}
    assert len(list(summary())) == 4


@pytest.mark.parametrize("arm", ["A", "B", "C", "D"])
def test_compare_uses_actual_fresh_or_accumulated_prompts(tmp_path, arm):
    sizes = []
    def complete(messages):
        sizes.append(len(messages))
        if len(sizes) == 1:
            return dict(plan("key"), plan="key") if arm == "A" else plan("key")
        return {"answer": "北区", "refs": ["key"]}
    result = trial(tmp_path / "trial.db", inventory, arm, complete)
    assert result["reads"] == ["key"]
    assert sizes == [2, 4 if arm in "AB" else 2]
