"""Long-work invariants. No provider access."""

import json

import pytest

from .continuity import (
    MODES, REQUIRED, SOURCES, checkpoint, decision_input, open_work, outcome_view,
    render_settlement, run,
)
from .engine import Loop
from .replay_continuity import trials, verify


def dispatches(loop):
    return [json.loads(body)["id"] for body, in loop.db.execute(
        "SELECT body FROM log WHERE kind='dispatch' ORDER BY seq")]


def test_rule_is_the_only_visible_difference_and_is_not_in_the_scope(tmp_path):
    prompts = {}
    for source in SOURCES:
        loop = checkpoint(tmp_path / source, source)
        try:
            prompts[source] = {mode: decision_input(loop, mode) for mode in MODES}
            assert len(dispatches(loop)) == 49
            with pytest.raises(ValueError, match="not visible"):
                loop.visible_inputs(["terms07"])
            assert set(loop.visible_inputs(sorted(REQUIRED), link_exceptions=True)) == REQUIRED
        finally:
            loop.db.close()
    assert prompts["ledger"]["state"] == prompts["signed"]["state"]
    for mode in ("linked", "history"):
        left, right = [prompts[s][mode][1]["content"] for s in SOURCES]
        assert left != right
        assert left.replace("07仓。对账差异按 ledger", "07仓。对账差异按 signed") == right


def test_restarts_and_mid_plan_correction_preserve_only_current_evidence(tmp_path):
    first = checkpoint(tmp_path / "first", "signed", reopen=False)
    second = checkpoint(tmp_path / "second", "signed")
    try:
        assert dispatches(first) == dispatches(second)
        for mode in MODES:
            assert decision_input(first, mode) == decision_input(second, mode)
        assert second.state["revision"] == 2
        assert all(r["scope"].get("day", "D2") == "D2" for r in second.state["receipts"].values())
        assert "D1" not in decision_input(second, "linked")[1]["content"]
        assert "D1" in decision_input(second, "history")[1]["content"]
        assert len({k for k in dispatches(second) if k.startswith("terms")}) == 20
        assert dispatches(second).count("terms07") == 1
        assert dispatches(second).count("qty06") == 2
        assert dispatches(second).count("qty07") == 1
    finally:
        first.db.close()
        second.db.close()


def test_links_ignore_stale_refs_and_extra_ordering_edges(tmp_path):
    loop = checkpoint(tmp_path / "work", "signed")
    try:
        audit = loop.state["receipts"]["audit"]
        audit["inputs"]["terms07"] = "stale"
        audit["inputs"]["terms09"] = loop.state["receipts"]["terms09"]["ref"]
        evidence = loop.view(link_exceptions=True)["evidence"]
        assert "summary" not in evidence["terms07"]
        assert "summary" not in evidence["terms09"]
        assert "summary" in evidence["total"]
    finally:
        loop.db.close()


def test_outcome_index_retains_intermediate_choices_and_deduplicates_inputs(tmp_path):
    loop = open_work(tmp_path / "start", "ledger")
    try:
        loop.instruct("test", {"day": "D1", "contract": "V1"})
        before = loop.view()["choices"]
        indexed = outcome_view(loop.view())
        assert set(indexed["inputs"]) | set(indexed["choices"]) == set(before)
        assert indexed["choices"]["audit"]["remaining_reads"] == 42
        assert "ticket" not in before
        loop.decide(loop.seq, {"issue": "only one", "basis": [], "hypothesis": "test",
                               "plan": ["qty01"]}, include_inputs=True)
        while loop.step():
            pass
        assert dispatches(loop) == ["terms01", "qty01"]
        assert outcome_view(loop.view())["choices"]["audit"]["remaining_reads"] == 40
        assert Loop.max_expanded_nodes == 12
    finally:
        loop.db.close()


@pytest.mark.parametrize("source,total", [("ledger", 810), ("signed", 818)])
def test_typed_projection_uses_model_choice_and_only_bound_values(tmp_path, source, total):
    loop = checkpoint(tmp_path / "work", "signed")
    try:
        args = dict(select=source, refs=sorted(REQUIRED))
        result = render_settlement(loop, args)
        # Deliberately allow a contrary choice here. The renderer is not a business oracle.
        assert result["answer"].startswith(f"D2|{total}|{source}\n")
        assert result["answer"].endswith(f"最终合计 {total} 件。")
        for rejected in [dict(args, answer="809"), dict(args, select="other"),
                         dict(args, refs=["total"]), dict(args, refs=["fake"])]:
            with pytest.raises(ValueError):
                render_settlement(loop, rejected)
    finally:
        loop.db.close()


@pytest.mark.parametrize("source", SOURCES)
def test_full_run_including_rejected_plan_and_cold_restart(tmp_path, source):
    requests = []

    def choose(messages):
        view = json.loads(messages[-1]["content"])
        requests.append(view["revision"])
        if len(requests) == 1:
            targets = [f"terms{i:02}" for i in range(1, 21)]
        elif "ticket" in view["evidence"]:
            policy = view["evidence"]["terms07"]["summary"]
            return dict(select="signed" if "signed" in policy else "ledger", refs=sorted(REQUIRED))
        else:
            targets = list(view["choices"])
        return dict(issue="reconcile", hypothesis="inspect", basis=[], plan=targets)

    path = tmp_path / "work"
    row = run(path, source, "linked", False, choose, typed=True, autonomous=True, outcomes=True)
    assert requests == [1, 1, 2, 2, 2]
    assert row["revision"] == 2 and row["dispatches"] == 49
    assert row["answer"].splitlines()[0].endswith("|" + source)
    loop = open_work(path, source)
    try:
        assert loop.state["answer"]["answer"] == row["answer"]
        assert loop.db.execute("SELECT count(*) FROM log WHERE kind='rejected'").fetchone()[0] == 1
        assert dispatches(loop).count("total") == 1
        assert dispatches(loop).count("audit") == 1
    finally:
        loop.db.close()


def test_network_resume_does_not_repeat_total(tmp_path):
    def choose(messages):
        view = json.loads(messages[-1]["content"])
        if "ticket" in view["evidence"]:
            return {"select": "signed", "refs": sorted(REQUIRED)}
        ready = [k for k, v in view["choices"].items() if set(v["requires"]) <= view["evidence"].keys()]
        return dict(issue="review", hypothesis="check", basis=[], plan=ready)

    def interrupted(messages):
        if "total" in json.loads(messages[-1]["content"])["evidence"]:
            raise TimeoutError()
        return choose(messages)

    path = tmp_path / "work"
    first = run(path, "signed", "linked", False, interrupted, typed=True)
    assert first["partial"] and first["dispatches"] == 47
    # The simulated provider confirms failure before authorizing a new request.
    loop = open_work(path, "signed")
    loop.confirm_failed(loop.state["claim"]["id"])
    loop.db.close()
    second = run(path, "signed", "linked", False, choose, resume=True, typed=True)
    assert second["dispatches"] == 49 and second["answer"].startswith("D2|818|signed")


def test_archived_trajectories_retain_dispatch_order_by_revision(tmp_path):
    records = list(trials())
    assert len(records) == 8
    for number, row in enumerate(records):
        verify(tmp_path / f"{number}.db", row)
