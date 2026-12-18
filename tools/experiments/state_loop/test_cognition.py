"""Exercise state edits through real decision, commit, restart and dispatch paths."""

from copy import deepcopy

import pytest

from .engine import encode
from .cases import anhui
from .replay_cognition import replay
from .test_engine import plan, reopen, settle, start


def item(key, kind="question", status="open", *, version=0, deps=(), refs=(), scope=(), text=None):
    return dict(id=key, kind=kind, status=status, version=version, depends=list(deps),
                refs=list(refs), scope=list(scope), text=text or key)


def test_recorded_decisions_replay_without_model_or_history(tmp_path):
    replay(tmp_path)
    assert len(list(tmp_path.glob("*.db"))) == 12


def propose(loop, target, *changes, focus=()):
    loop.decide(loop.seq, dict(plan(target), changes=list(changes), focus_on=list(focus)), include_inputs=True)
    settle(loop)


def seed(loop):
    propose(loop, "key", item("scope", "constraint", "active", text="禁止相加"),
            item("other", text="另一个独立问题"), focus=["other"])
    propose(loop, "count", item("zone", "concept", "matched", refs=["key"], scope=["zone"]),
            item("same", "hypothesis", "proposed", deps=["zone"], scope=["day"]),
            item("check", deps=["same"]), focus=["check"])


def test_decision_context_is_recovered_selective_and_expandable(tmp_path):
    loop = start(tmp_path)
    seed(loop)
    view = loop.view()
    req = view["decision_request"]
    assert set(req["objects"]) == {"scope", "check", "same", "zone"}
    assert req["open_questions"] == ["check", "other"]
    assert "另一个独立问题" not in encode(view)
    assert req["objects"]["zone"]["author"] == "model"
    assert req["objects"]["zone"]["refs"] == ["key"]
    assert view["evidence"]["key"]["summary"] == "北区"
    assert loop.state["decisions"][-1]["focus_versions"] == {"check": 1}
    loop = reopen(tmp_path, loop)
    assert loop.view() == view
    loop.decide(loop.seq, {"focus_on": ["other"]})
    projected = loop.view()
    assert set(projected["decision_request"]["objects"]) == {"scope", "other"}
    assert projected["evidence"]["count"] == {"status": "ok"}
    assert projected["evidence"]["key"] == {"status": "ok"}
    assert projected["boundary"]["cause"] == "requested_context"
    loop.decide(loop.seq, {"inspect": ["count"]})
    assert loop.view()["evidence"]["count"]["detail"] == {"n": 4}
    loop.db.close()


def test_new_evidence_refutes_and_replaces_branch_without_repeating_reads(tmp_path):
    loop = start(tmp_path)
    seed(loop)
    propose(loop, "audit", item("policy", "decision", "selected", deps=["check"], refs=["count"]),
            focus=["policy"])
    assert loop.boundary()["cause"] == "exceptions"
    propose(loop, "signed", item("same", "hypothesis", "refuted", version=1, refs=["audit"]),
            item("signature", deps=["zone"], refs=["audit"], text="签收记录能否解释差异？"), focus=["signature"])
    loop = reopen(tmp_path, loop)
    graph = loop.state["cognition"]
    assert graph["same"]["status"] == "refuted"
    assert graph["check"]["status"] == graph["policy"]["status"] == "invalidated"
    assert graph["zone"]["version"] == 1
    assert "same" in loop.view()["decision_request"]["objects"]
    assert loop.db.execute("select count(*) from log where kind='dispatch'").fetchone()[0] == 4
    loop.decide(loop.seq, dict(answer="签收量为 4 件，未相加。", refs=["signed", "audit"],
                              focus_on=[], changes=[item("signature", status="resolved", version=1,
                                                       refs=["signed", "audit"])]))
    loop = reopen(tmp_path, loop)
    assert loop.state["cognition"]["signature"]["status"] == "resolved"
    assert loop.route() == "idle"
    loop.db.close()


def test_date_change_revalidates_explicit_carry_and_rebuilds_only_dependent_data(tmp_path):
    loop = start(tmp_path)
    seed(loop)
    propose(loop, "audit", item("daily", "decision", "selected", refs=["count"]), focus=["daily"])
    retained = loop.state["receipts"]["key"]["ref"]
    loop.instruct("改查 D2，禁止相加", {"day": "D2", "zone": "north"}, expected_revision=1,
                  instruction_id="fix", carry=["scope", "zone", "daily", "same", "check"])
    loop = reopen(tmp_path, loop)
    req = loop.view()["decision_request"]
    assert set(req["objects"]) == {"zone", "scope"}
    for k in ("daily", "same", "check", "other"):
        assert req["index"][k]["status"] == "invalidated"
    assert "D1" not in encode(loop.view())
    assert loop.state["receipts"]["key"]["ref"] == retained
    propose(loop, "count", item("check", version=2, deps=["zone"], scope=["day"]), focus=["check"])
    assert loop.view()["evidence"]["count"]["summary"] == "在库 7 件。"
    assert loop.db.execute("select count(*) from log where kind='dispatch'").fetchone()[0] == 4
    loop.db.close()


@pytest.mark.parametrize("bad", [
    [item("bad", "fact", "verified")],
    [item("bad", "decision", "selected", refs=["fake"])],
    [item("bad", "concept", "matched")],
    [item("bad", scope=["foreign"])],
    [item("bad", deps=["other"]), item("other", deps=["bad"])],
    [item("bad", version=1)],
    [dict(item("bad"), author="user")],
    [item("bad"), item("bad")],
])
def test_invalid_patch_never_partially_commits(tmp_path, bad):
    loop = start(tmp_path)
    before = deepcopy(loop.state)
    with pytest.raises(ValueError):
        propose(loop, "key", *bad)
    assert loop.seq == 1 and loop.state == before
    with pytest.raises(ValueError):
        propose(loop, "unknown", item("valid"))
    loop = reopen(tmp_path, loop)
    assert loop.state == before
    loop.db.close()


def test_cannot_promote_conflict_or_reuse_changed_receipt(tmp_path):
    loop = start(tmp_path)
    seed(loop)
    propose(loop, "audit", focus=["check"])
    with pytest.raises(ValueError, match="positive basis"):
        propose(loop, "signed", item("new", "hypothesis", "supported", refs=["audit"]))
    loop.state["receipts"]["key"]["ref"] = "another"
    with pytest.raises(ValueError, match="stale decision evidence"):
        loop.view()
    loop.db.close()


def test_omitted_focus_keeps_new_judgment_and_plan_basis_visible(tmp_path):
    loop = start(tmp_path)
    loop.decide(loop.seq, dict(plan("count"), changes=[item("stock")]), include_inputs=True)
    settle(loop)
    assert loop.view()["decision_request"]["focus"] == ["stock"]
    loop.decide(loop.seq, dict(plan("audit", basis=["count"]), changes=[
        item("stock", version=1, refs=["key"])]))
    settle(loop)
    loop = reopen(tmp_path, loop)
    view = loop.view()
    assert view["evidence"]["count"]["summary"] == "在库 4 件。"
    assert view["decision_request"]["objects"]["stock"]["version"] == 2
    loop.db.close()


def test_unchanged_parent_keeps_versions_and_active_children(tmp_path):
    loop = start(tmp_path)
    seed(loop)
    propose(loop, "audit", item("same", "hypothesis", "proposed", version=1, deps=["zone"], scope=["day"]),
            item("zone", "concept", "matched", version=1, refs=["key"], scope=["zone"]), focus=["check"])
    assert loop.state["cognition"]["check"]["status"] == "open"
    assert all(v["version"] == 1 for v in loop.state["cognition"].values())
    loop.db.close()


def test_blocked_result_preserves_unchecked_sibling_without_granting_dispatch(tmp_path):
    loop = start(tmp_path, anhui)
    propose(loop, "mapping", item("availability"), focus=["availability"])
    view = loop.view()
    assert "series" not in view["choices"]
    assert view["decision_request"]["blocked_results"] == {
        "series": {"failed_inputs": ["mapping"], "independent_checks": ["partition"]}}
    with pytest.raises(ValueError):
        loop.decide(loop.seq, plan("series"))
    assert "partition" not in loop.state["receipts"]
    propose(loop, "partition", focus=["availability"])
    assert loop.view()["decision_request"]["blocked_results"] == {}
    loop.db.close()


def test_unexecuted_actions_are_not_displayed_as_evidence(tmp_path):
    loop = start(tmp_path, anhui)
    propose(loop, "series", item("coverage"), focus=["coverage"])
    view = loop.view()
    request = view["decision_request"]
    assert "series" not in view["evidence"]
    assert request["execution_limits"]["series"]["status"] == "blocked"
    assert request["eligible_refs"] == ["definitions", "mapping", "object", "partition"]
    with pytest.raises(ValueError, match="blocked"):
        loop.decide(loop.seq, {"answer": "wrong", "refs": ["series"]})
    loop.db.close()


def test_citation_boundary_does_not_depend_on_model_volunteering_changes(tmp_path):
    loop = start(tmp_path, anhui)
    assert loop.view(cognitive=True)["decision_request"]["eligible_refs"] == []
    loop.decide(loop.seq, plan("series"), include_inputs=True)
    settle(loop)
    view = loop.view(cognitive=True)
    assert not view["decision_request"]["objects"]
    assert "series" in view["decision_request"]["execution_limits"]
    assert "series" not in view["evidence"]
    loop.db.close()
