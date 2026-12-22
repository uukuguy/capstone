from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import sqlite3
import subprocess
import sys
from threading import Barrier

import pytest

from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import ConcurrentUpdate, WorkJournal
from capability_agent.runtime.work_runtime import Access, Work

GRANTS = {
    "lookup": Grant("v1", (), lambda args: type(args.get("q")) is str, reusable=True),
    "count": Grant("v1", ("day",), lambda args: type(args.get("q")) is str),
}
ACCESS = Access("session-1", "run-1", "lease-1", "scope-1", "catalog-1", GRANTS)


def read(key, tool="lookup", **values):
    return dict(id=key, tool=tool, arguments={"q": key}, version=0) | values


def question(key, **values):
    return dict(id=key, kind="question", text="Check " + key, version=0, status="open") | values


def open_work(path, access: Access | None = ACCESS, **kw):
    return Work(WorkJournal(path / "state.db", "ws", "work", checkpoint_every=3), lambda: access, **kw)


def start(path, **kw):
    w = open_work(path, **kw)
    w.instruct("first", "Verify selected records", scope={"day": "D1"}, expected=0)
    return w


def select(w, *changes):
    claimed = w.claim()
    w.decide(claimed["request"], {"changes": list(changes)})
    return claimed


def observe(w, call, status="ok", summary="found"):
    return w.observe(call["request"], status=status, summary=summary, ref="ref-" + call["request"])


def test_contract_survives_plan_replacement_restart_and_explicit_withdrawal(tmp_path):
    w = open_work(tmp_path)
    item = dict(id="need", version=0, start=2, quote="分析", required=True, read="a")
    w.instruct("first", "先🧭分析再报告", scope={}, expected=0, requirements=[item],
               read_plan=[read("a", required=True)])
    assert w.contract_view()["uncovered"] == [[0, 2], [4, 7]]
    observe(w, w.dispatch()[0])
    assert w.contract_view()["requirements"]["need"]["status"] == "resolved"
    w.instruct("second", "更换数据", scope={}, expected=1, read_plan=[])
    w = open_work(tmp_path)
    assert w.journal.load(replay=True) == w.journal.load()
    assert w.contract_view()["requirements"]["need"]["status"] == "open"
    with pytest.raises(InvalidPlan):
        w.deliver(dict(text="Done"))
    claim = w.claim()
    assert claim["view"]["open"] == ["need"]
    with pytest.raises(InvalidPlan):
        w.decide(claim["request"], {"changes": [dict(id="need", kind="commitment", text="Replace",
                 status="open", version=w.journal.load()["nodes"]["need"]["version"])]})
    w.decide(claim["request"], {"answer": dict(text="Pending", outcome="limited", limits=["need"])})
    change = dict(id="need", version=1, start=0, quote="取消分析", withdraw=True)
    w.instruct("third", "取消分析", scope={}, expected=2, requirements=[change])
    assert w.contract_view()["requirements"]["need"]["status"] == "withdrawn"
    w.deliver(dict(text="Done"))
    assert w.next()["result"]["outcome"] == "complete"


def test_proposal_coverage_cannot_confirm_a_requirement_or_survive_a_correction(tmp_path):
    w = open_work(tmp_path)
    w.instruct("first", "ABABA🧭CD", scope={}, expected=0)
    select(w, question("one", quote="🧭CD"), question("two", quote="ABA"),
           question("three", quote="unseen"), question("four"))
    view = open_work(tmp_path).contract_view()
    assert view["proposals"] == {"one": {"status": "matched", "start": 5, "end": 8},
                                 "two": {"status": "ambiguous"}, "three": {"status": "unmatched"},
                                 "four": {"status": "unspecified"}}
    assert view["requirements"] == {} and view["uncovered"] == [[0, 8]]
    assert view["unlinked"] == [[0, 5]]
    assert view["semantic_coverage"] == "unverified"
    w.instruct("second", "🧭CD", scope={}, expected=1)
    assert w.contract_view()["proposals"] == {}


def test_contract_span_union_and_instruction_identity(tmp_path):
    w = open_work(tmp_path)
    items = [dict(id=key, start=start, quote=quote, version=0, required=False, read=None)
             for key, start, quote in [("a", 0, "ABC"), ("b", 2, "CD")]]
    w.instruct("one", "ABCD", scope={}, expected=0, requirements=items)
    assert w.contract_view()["uncovered"] == []
    assert w.contract_view()["semantic_coverage"] == "unverified"
    w.instruct("two", "ABCD", scope={}, expected=1)
    assert w.contract_view()["uncovered"] == [[0, 4]]
    assert set(w.contract_view()["requirements"]) == {"a", "b"}


def test_contract_source_version_and_unbound_requirement(tmp_path):
    w = open_work(tmp_path)
    def submit(item):
        return w.instruct("first", "分析分析", scope={}, expected=0, requirements=[item])
    item = dict(id="need", version=0, start=2, quote="分析", required=True, read=None)
    for patch in [dict(version=1), dict(start=True), dict(quote="虚构"), dict(start=-1),
                  dict(required=1), dict(read="missing"), dict(status="resolved")]:
        with pytest.raises(InvalidPlan):
            submit({**item, **patch})
        assert not w.journal.load()
    assert submit(item) == submit(item) == 1
    with pytest.raises(InvalidPlan):
        submit(dict(item, required=False))
    with pytest.raises(InvalidPlan):
        w.instruct("changed", "分析分析", scope={}, expected=1, requirements=[item])
    assert w.contract_view()["uncovered"] == [[0, 2]]
    assert w.contract_view()["semantic_coverage"] == "unverified"
    with pytest.raises(InvalidPlan):
        w.deliver(dict(text="Done"))
    w.instruct("update", "分析分析", scope={}, expected=1, requirements=[dict(item, version=1, read="b")],
               read_plan=[read("b", required=True)])
    observe(w, w.dispatch()[0], "error")
    from capability_agent.runtime.work_runtime import delivery_limits
    assert delivery_limits(w.journal.load()["nodes"]) == ["need"]
    w.deliver(dict(text="Unavailable", limits=["need"], outcome="limited"))


@pytest.mark.parametrize("required", [(), ("a",), ("b",), ("a", "b")])
@pytest.mark.parametrize("failed", [(), ("a",), ("b",), ("a", "b")])
@pytest.mark.parametrize("order", ["ab", "ba"])
@pytest.mark.parametrize("restart", [None, 0, 1, 2])
def test_two_read_refinement(tmp_path, required, failed, order, restart):
    """Enumerate the two-read contract independently of the scheduler and its limit calculation."""
    work = open_work(tmp_path)
    plan = [read(key, required=key in required) for key in "ab"]
    work.instruct("first", "Check records", scope={}, expected=0, read_plan=plan)
    assert work.next(2)["action"] == "execute"
    calls = {call["id"]: call for call in work.dispatch(2)}
    assert set(calls) == {"a", "b"}
    for step in range(3):
        if restart == step:
            before = work.journal.load()
            work = open_work(tmp_path)
            assert before == work.journal.load(replay=True) == work.journal.load()
        if step == 2:
            break
        # An independent failure can open review before the other read returns.
        review = step == 1 and order[0] in failed
        assert work.next()["action"] == ("model" if review else "wait")
        with pytest.raises(InvalidPlan):
            work.deliver({"text": "Premature", "outcome": "complete"})
        assert not work.dispatch(2)
        key = order[step]
        status = "error" if key in failed else "ok"
        assert observe(work, calls[key], status)
        saved = work.journal.load()
        assert not observe(work, calls[key], status)
        assert work.journal.load() == saved
    assert work.snapshot()["model_count"] == 0
    missing = sorted(set(required) & set(failed))
    if missing:
        with pytest.raises(InvalidPlan):
            work.deliver({"text": "Done", "outcome": "complete"})
        work.deliver({"text": "Partial", "outcome": "limited", "limits": missing})
    else:
        work.deliver({"text": "Done", "outcome": "complete"})
    result = open_work(tmp_path).next()["result"]
    assert result["outcome"] == ("limited" if missing else "complete")
    assert sorted(result.get("limits", [])) == missing


def test_host_plan_dispatches_before_judgment_and_preserves_required_timeout(tmp_path):
    w = open_work(tmp_path)
    plan = [read("source", required=False), read("verify", depends=["source"], required=True),
            read("independent", required=True)]
    def submit():
        return w.instruct("first", "Check result", scope={}, expected=0, read_plan=plan)
    assert submit() == submit() == 1
    assert w.next(2)["action"] == "execute"
    with pytest.raises(InvalidPlan):
        w.claim()
    calls = {c["id"]: c for c in w.dispatch(2)}
    assert set(calls) == {"source", "independent"}
    observe(w, calls["source"], "error")
    observe(w, calls["independent"])
    w = open_work(tmp_path)
    assert w.snapshot()["model_count"] == 0
    assert w.journal.load() == w.journal.load(replay=True)
    with pytest.raises(InvalidPlan):
        w.deliver({"text": "Done"})
    claim = w.claim()
    assert claim["view"]["decision_need"]["required_reads"] == ["verify"]
    for edit in [read("verify", version=1), dict(id="verify", version=1, op="abandon", reason="skip")]:
        with pytest.raises(InvalidPlan):
            w.decide(claim["request"], {"changes": [edit]})
    with pytest.raises(InvalidPlan):
        w.decide(claim["request"], {"answer": {"text": "Done"}})
    w.decide(claim["request"], {"answer": dict(text="Partial", outcome="limited", limits=["verify"])})
    assert w.next()["result"]["limits"] == ["verify"]


@pytest.mark.parametrize("present", [True, False])
def test_host_plan_requires_typed_inputs_and_can_finish_without_a_model(tmp_path, present):
    source = replace(GRANTS["lookup"], outputs={"name": "str"})
    check = replace(GRANTS["lookup"], inputs={"q": "str"})
    w = open_work(tmp_path, replace(ACCESS, grants={"source": source, "check": check}))
    plan = [read("a", "source", required=False),
            read("b", "check", required=True, arguments={}, bind={"q": ["a", "name"]})]
    w.instruct("first", "Check", scope={}, expected=0, read_plan=plan)
    call, = w.dispatch()
    w.observe(call["request"], status="ok", summary="name=not-a-binding", ref="ref-a",
              fields={"name": "chosen"} if present else {})
    if present:
        bound, = w.dispatch()
        assert bound["arguments"] == {"q": "chosen"}
        observe(w, bound)
        w.deliver({"text": "Checked"})
    else:
        assert not w.dispatch()
        with pytest.raises(InvalidPlan):
            w.deliver({"text": "Checked"})
        w.deliver(dict(text="Field unavailable", outcome="limited", limits=["b"]))
    assert w.next()["result"]["outcome"] == ("complete" if present else "limited")
    assert w.snapshot()["model_count"] == 0


def test_host_plan_is_atomic_and_requires_explicit_revision(tmp_path):
    w = open_work(tmp_path)
    def submit(plan):
        return w.instruct("first", "Check result", scope={}, expected=0, read_plan=plan)
    for invalid in [[read("a")], [read("a", required=1)], [read("a", tool="unknown", required=True)],
                    [read("a", required=True, depends=["b"]), read("b", required=True, depends=["a"])]]:
        with pytest.raises(InvalidPlan):
            submit(invalid)
        assert not w.journal.load()
    submit([read("a", required=True)])
    with pytest.raises(InvalidPlan):
        submit([read("a", required=False)])
    old, = w.dispatch()
    w.instruct("update", "New scope", scope={}, expected=1)
    assert not observe(w, old)
    assert not w.dispatch()
    with pytest.raises(InvalidPlan):
        w.deliver({"text": "Done"})
    w.instruct("replacement", "Revised contract", scope={}, expected=2, read_plan=[read("b", required=True)])
    current, = w.dispatch()
    observe(w, current)
    w.deliver({"text": "Done"})
    assert w.next()["result"]["outcome"] == "complete"


def test_delivery_precheck_is_not_a_commit_and_explicit_assessments_cannot_be_omitted(tmp_path):
    w = start(tmp_path)
    select(w, read("a"))
    observe(w, w.dispatch()[0])
    request = w.claim()["request"]
    records = [dict(id="fact", version=0, kind="finding", status="supported", text="Found.", refs=["a"])]
    initial = w.journal.load()
    w.check_assessments(request, records)
    assert w.journal.load() == initial
    records[0]["refs"] = ["missing"]
    with pytest.raises(InvalidPlan):
        w.decide(request, {}, records=records, require_assessments=True,
                 build_answer=lambda nodes: dict(text="No basis.", outcome="complete", refs=[]))
    assert w.journal.load() == initial
    records[0]["refs"] = ["a"]
    w.decide(request, {}, records=records, require_assessments=True,
             build_answer=lambda nodes: dict(text="Found.", outcome="complete", refs=nodes["fact"]["refs"]))
    final = w.journal.load()
    assert final["status"] == "done" and set(final["result"]["references"]) == {"a"}
    with pytest.raises(InvalidPlan):
        w.check_assessments(request, records)


def test_navigation_is_frozen_in_the_decision_identity_but_carries_no_grant(tmp_path):
    from capability_agent.runtime.work_graph import digest

    work = start(tmp_path)
    published = {"groups": [{"names": ["unselected"]}]}
    claim = work.claim(capabilities=published)
    published["groups"].clear()
    packet = claim["view"]
    assert packet["capabilities"]["groups"] and "unselected" not in packet["grants"]
    assert digest(packet) == claim["digest"] == work.journal.load(replay=True)["claim"]["digest"]
    assert digest({k: v for k, v in packet.items() if k != "capabilities"}) != claim["digest"]
    with pytest.raises(InvalidPlan):
        work.decide(claim["request"], {"changes": [read("offer", tool="unselected")]})
    assert not work.journal.load()["nodes"] and not packet["eligible_refs"]
    work.decide(claim["request"], {"answer": {"text": "No read is required."}})
    assert not work.journal.load()["result"]["references"]


def test_one_decision_many_reads_cold_reopen_and_host_delivery(tmp_path):
    w = start(tmp_path)
    items = [read(f"item{i}", depends=[f"item{i - 1}"] if i else []) for i in range(40)]
    request = select(w, *items)
    assert request["view"]["reason"] == "instruction"
    for i in range(40):
        w = open_work(tmp_path)
        assert w.next()["action"] == "execute"
        call, = w.dispatch(4)
        assert call["id"] == f"item{i}"
        observe(w, call)
    assert w.snapshot()["model_count"] == 1
    assert w.next()["reason"] == "synthesis"
    w.deliver({"text": "Results available", "refs": ["item39"]})
    assert w.next()["action"] == "done"
    assert w.journal.load(replay=True) == w.journal.load()
    assert w.journal.load(at=1)["nodes"] == {}


def test_questions_bind_selected_reads_reviews_and_current_delivery_without_a_summary_turn(tmp_path):
    w = start(tmp_path)
    first = w.claim()
    w.decide(first["request"], {"changes": [read("item"), read("span")]}, records=[
        question("meaning"), question("coverage"),
        dict(id="choose", version=0, kind="decision", status="selected",
             text="Compare both sources", targets=["meaning", "coverage"])])
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["item"])
    observe(w, calls["span"], "partial")
    next_turn = open_work(tmp_path).claim()
    view = next_turn["view"]
    assert set(view["decision_need"]["questions"]) == {"meaning", "coverage"}
    assert view["decision_need"]["questions"]["meaning"]["unreviewed"] == ["item", "span"]
    assessment = dict(kind="finding", id="bound", version=0, text="The two labels refer to this item.",
                      status="supported", refs=["item"], targets=["meaning"])
    w.decide(next_turn["request"], {"changes": [read("window", targets=["coverage"])]}, records=[assessment])
    window, = w.dispatch(1)
    observe(w, window)
    final = open_work(tmp_path).claim()
    packet = final["view"]
    questions = packet["decision_need"]["questions"]
    assert questions["meaning"]["status"] == "answered" and questions["meaning"]["findings"] == ["bound"]
    assert questions["coverage"]["status"] == "open" and packet["open"] == ["coverage"]
    assert packet["findings"]["bound"]["targets"] == ["meaning"]
    assert "span" in packet["decision_need"]["counterevidence"]
    w.decide(final["request"], {"answer": {"text": "Only the item is confirmed.", "outcome": "limited",
             "limits": ["coverage", "span"], "refs": ["item"]}})
    state = w.journal.load(replay=True)
    assert state["model_count"] == 3 and state["result"]["limits"] == ["coverage", "span"]


@pytest.mark.parametrize("fault", ["missing", "promoted", "unlinked", "duplicate", "empty", "stale"])
def test_replay_checks_individual_questions_even_with_equal_finding_counts(tmp_path, fault):
    from capability_agent.runtime.work_journal import _verify_basis, changes

    work = start(tmp_path)
    keys = ["scope", "method", "tracking", "response"]
    select(work, *(question(k) for k in keys), read("source"))
    observe(work, work.dispatch()[0])
    claim = work.claim()
    before = work.journal.load()
    linked = fault not in {"missing", "promoted"}
    findings = [dict(id="f_" + k, version=0, kind="finding", status="supported",
                     text="Observed " + k, refs=["source"], targets=[k] if linked else []) for k in keys]
    answer = dict(text="Observed results", refs=["source"], outcome="complete" if linked else "limited",
                  limits=[] if linked else keys)
    work.decide(claim["request"], {}, records=findings, build_answer=lambda _: answer, require_assessments=True)
    after = work.journal.load(replay=True)
    patch = changes(before, after)
    _verify_basis(before, "decision", patch)
    last = patch["nodes"]["f_response"]
    if fault == "missing":
        patch["result"]["limits"].pop()
    elif fault == "promoted":
        patch["result"].update(limits=[], outcome="complete")
    elif fault == "unlinked":
        last["targets"] = []
    elif fault == "duplicate":
        last["targets"] = ["method"]
    elif fault == "empty":
        last["refs"] = []
    else:
        last["recorded_at"] = before["nodes"]["response"]["recorded_at"] - 1
    with pytest.raises(InvalidPlan, match="Unreported open work"):
        _verify_basis(before, "decision", patch)


def test_saved_checkpoint_cannot_omit_an_open_question_with_a_fresh_checksum(tmp_path):
    import json
    from capability_agent.runtime.work_graph import digest, encode

    journal = WorkJournal(tmp_path / "state.db", "ws", "work", checkpoint_every=1)
    work = Work(journal, lambda: ACCESS)
    work.instruct("first", "Verify", scope={}, expected=0)
    select(work, question("unresolved"), read("source"))
    observe(work, work.dispatch()[0])
    work.decide(work.claim()["request"], {"answer": dict(text="Needs review", outcome="limited",
                                                       refs=["source"], limits=["unresolved"])})
    assert journal.load()["result"]["limits"] == ["unresolved"]
    with sqlite3.connect(tmp_path / "state.db") as db:
        saved = json.loads(db.execute("SELECT body FROM work_snapshots").fetchone()[0])
        saved["state"]["result"]["limits"] = []
        db.execute("UPDATE work_snapshots SET body=?, checksum=?", (encode(saved), digest(saved)))
    with pytest.raises(InvalidPlan, match="Unreported open work"):
        journal.load()
    assert journal.load(replay=True)["result"]["limits"] == ["unresolved"]


def test_decision_scope_is_the_current_event_not_every_previous_unresolved_read(tmp_path):
    w = start(tmp_path, max_models=3)
    start_claim = select(w, question("a"), question("b"), read("one", targets=["a"]),
                         read("two", targets=["b"]), read("other"))
    assert start_claim["view"]["decision_need"]["remaining_decisions"] == 2
    for item in w.dispatch(3):
        observe(w, item, status="gap" if item["id"] == "one" else "ok")
    first = select(w, read("more", targets=["b"]))
    assert first["view"]["decision_need"]["review"] == {"a": ["one"], "b": ["two"]}
    observe(w, w.dispatch()[0])
    view = open_work(tmp_path).claim()["view"]
    assert view["decision_need"]["remaining_decisions"] == 0
    assert view["decision_need"]["review"] == {"b": ["more"]}
    assert view["decision_need"]["questions"]["a"]["unreviewed"] == ["one"]
    assert "one" in view["decision_need"]["counterevidence"]
    assert set(view["open"]) == {"a", "b"}


def test_changed_question_keeps_old_receipts_without_applying_the_old_review(tmp_path):
    w = start(tmp_path)
    select(w, question("q"), read("first", targets=["q"]))
    observe(w, w.dispatch()[0])
    select(w, dict(id="known", kind="finding", version=0, status="supported", text="First item",
                   targets=["q"], refs=["first"]), read("other"))
    observe(w, w.dispatch()[0])
    before = select(w, question("q", text="New scope", version=1), read("fresh", targets=["q"]))
    assert before["view"]["objects"]["q"]["coverage"] == "answered"
    observe(w, w.dispatch()[0])
    after = open_work(tmp_path).claim()["view"]
    assert "first" in after["eligible_refs"] and "known" not in after["findings"]
    assert after["decision_need"]["questions"]["q"]["unreviewed"] == ["fresh"]
    assert after["objects"]["q"]["coverage"] == "open"


def test_a_field_keeps_the_limit_of_its_source_and_a_repeat_does_not_reopen_other_work(tmp_path):
    w = start(tmp_path)
    select(w, question("q"), read("root"))
    source, = w.dispatch()
    w.observe(source["request"], status="partial", summary="sample", ref="root-ref",
              outline={"source_limits": {"/complete": False}})
    select(w, read("value", when={"root": "partial"}, targets=["q"]))
    window, = w.dispatch()
    w.observe(window["request"], status="ok", summary="one field", ref="value-ref",
              region=dict(source="root", ref="root-ref", digest="field"), outline={"relation": "inspection"})
    select(w, dict(id="item", kind="finding", version=0, status="supported", text="One field is present",
                   targets=["q"], refs=["value"]), read("again", targets=["q"], arguments={"q": "value"}))
    assert not w.dispatch()
    review = w.claim()["view"]
    q = review["decision_need"]["questions"]["q"]
    assert q["source_limits"] == ["root"] and q["status"] == "limited" and not q["unreviewed"]
    assert set(review["decision_need"]["coverage_limits"]) >= {"q", "root"}
    assert review["decision_need"]["evidence"] == {
        "restricted": {"root": "partial"}, "field_only": {"value": "root", "again": "root"}}


def test_evidence_use_is_frozen_and_recomputed_on_a_corrected_scope(tmp_path):
    w = start(tmp_path)
    select(w, read("gap"), *[read(key, "count") for key in ["ok", "partial", "conflict", "error"]])
    for call in w.dispatch(5):
        observe(w, call, call["id"])
    w = open_work(tmp_path)
    claim = w.claim()
    packet = claim["view"]
    restricted = {key: key for key in ("partial", "gap", "conflict")}
    assert packet["decision_need"]["evidence"] == {"restricted": restricted}
    assert set(packet["eligible_refs"]) == {"ok", *restricted} and packet["diagnostic_refs"] == ["error"]
    assert w.journal.load()["claim"]["evidence"] == packet["decision_need"]["evidence"]
    packet["decision_need"]["evidence"]["restricted"].clear()
    unsupported = dict(id="claim", kind="finding", version=0, status="supported", refs=["ok", "partial"], text="All done")
    with pytest.raises(InvalidPlan, match="Unverified"):
        w.decide(claim["request"], {"changes": [unsupported]})
    assert w.journal.load()["claim"]["evidence"]["restricted"] == restricted
    w.instruct("second", "Check another day", scope={"day": "D2"}, expected=1)
    corrected = w.claim()["view"]
    assert corrected["eligible_refs"] == ["gap"]  # Only the scope-independent lookup survives.
    assert corrected["decision_need"]["evidence"] == {"restricted": {"gap": "gap"}}


def test_linked_new_input_reopens_only_the_question_it_can_change(tmp_path):
    w = start(tmp_path)
    select(w, question("unit"), question("site"), read("record"))
    observe(w, w.dispatch(1)[0])
    claim = w.claim()
    w.decide(claim["request"], {"changes": [read("check", targets=["unit"])]}, records=[
        dict(id="old", kind="finding", status="supported", text="Verified on the record",
             version=0, refs=["record"], targets=["unit", "site"])])
    observe(w, w.dispatch(1)[0], "conflict")
    next_turn = w.claim()
    q = next_turn["view"]["decision_need"]["questions"]
    assert q["unit"]["status"] == "review" and q["unit"]["unreviewed"] == ["check"]
    assert q["site"]["status"] == "answered" and "site" not in next_turn["view"]["open"]
    with pytest.raises(InvalidPlan, match="Unreported open work"):
        w.decide(next_turn["request"], {"answer": {"text": "all good"}})
    w.decide(next_turn["request"], {"changes": [read("recheck", targets=["unit"])]},
             records=[dict(id="fake", kind="finding", status="supported", text="Guessed",
                           version=0, refs=["record"], targets=["record"])])
    assert "fake" not in w.journal.load()["nodes"]
    observe(w, w.dispatch(1)[0])
    final = w.claim()
    w.decide(final["request"], {"changes": [read("record", version=1, arguments={"q": "new"})]})
    assert w.journal.load()["nodes"]["old"]["status"] == "invalidated"
    observe(w, w.dispatch(1)[0])
    assert set(w.claim()["view"]["open"]) == {"unit", "site"}


def test_slow_sibling_does_not_block_local_decision_and_unrelated_receipt_merges(tmp_path):
    w = start(tmp_path)
    select(w, read("slow"), read("check"), read("count", "count", depends=["check"]))
    calls = {c["id"]: c for c in w.dispatch(2)}
    assert w.next()["action"] == "wait"
    observe(w, calls["check"], "conflict", "two conflicting sources")
    local = w.claim()
    assert local["view"]["reason"] == "exception"
    assert local["view"]["limits"]["count"]["status"] == "blocked"
    assert local["view"]["limits"]["slow"]["status"] == "running"
    observe(open_work(tmp_path), calls["slow"])
    w.decide(local["request"], {"changes": [
        question("why", refs=["check"]), read("other", targets=["why"])]})
    call, = w.dispatch(1)
    assert call["id"] == "other"
    observe(w, call)
    final = w.claim()
    assert {"other", "slow"} <= final["view"]["observations"].keys()
    with pytest.raises(InvalidPlan):
        w.decide(final["request"], {"answer": {"text": "Complete", "refs": ["other"]}})
    w.decide(final["request"], {"changes": [question("why", version=1, refs=["other"], status="resolved")],
                                "answer": {"text": "Reconciled", "refs": ["other", "slow"]}})
    assert w.next()["result"]["text"] == "Reconciled"


def test_coalesces_unhandled_issues_and_waits_for_automatic_repairs(tmp_path):
    w = start(tmp_path)
    select(w, read("root"), read("next", when={"root": "gap"}), read("slow"))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["root"], "gap")
    assert w.next(2)["action"] == "execute"
    fallback, = w.dispatch(2)
    assert fallback["id"] == "next"
    assert w.next()["action"] == "wait"
    observe(w, fallback, "conflict")
    observe(w, calls["slow"], "gap")
    req = w.claim()
    assert set(req["view"]["issues"]) == {"next", "slow"}
    assert "root" in req["view"]["observations"]


def test_unknown_model_is_not_reissued_and_session_transfer_fences_old_owner(tmp_path):
    w = start(tmp_path)
    claimed = w.claim()
    fresh = open_work(tmp_path)
    assert fresh.next() == {"action": "wait", "requests": [claimed["request"]]}
    seq = fresh.snapshot()["seq"]
    for _ in range(20):
        assert fresh.snapshot()["seq"] == seq
    moved = open_work(tmp_path, replace(ACCESS, session="session-2", lease="lease-2"))
    with pytest.raises(PermissionError):
        moved.snapshot()
    moved.attach(expected=seq)
    with pytest.raises(PermissionError):
        fresh.decide(claimed["request"], {"changes": [read("a")]})
    moved.decide(claimed["request"], {"changes": [read("a")]})
    assert moved.next()["action"] == "execute"
    with pytest.raises(InvalidPlan):
        moved.decide(claimed["request"], {"changes": [read("b")]})


def test_partial_correction_fences_late_model_and_tool_preserves_valid_receipts(tmp_path):
    w = start(tmp_path)
    select(w, read("key"), read("dated", "count"), read("problem"))
    calls = {c["id"]: c for c in w.dispatch(3)}
    observe(w, calls["key"])
    observe(w, calls["problem"], "gap")
    local = w.claim()
    w.instruct("second", "Use D2", scope={"day": "D2"}, expected=1)
    assert w.instruct("second", "Use D2", scope={"day": "D2"}, expected=1) == 2
    with pytest.raises(InvalidPlan):
        w.instruct("second", "Use D3", scope={"day": "D3"}, expected=2)
    with pytest.raises(InvalidPlan):
        w.decide(local["request"], {"changes": [read("bad")]})
    assert observe(w, calls["dated"]) is False
    new = w.claim()
    assert new["view"]["reason"] == "correction"
    assert new["view"]["index"]["dated"]["status"] == "invalidated"
    assert "key" in new["view"]["eligible_refs"]
    w.decide(new["request"], {"changes": [read("dated", "count", version=2)]})
    again, = w.dispatch(3)
    assert again["scope"] == {"day": "D2"}
    assert again["request"] != calls["dated"]["request"]


def test_changed_source_or_run_requires_new_admission_and_revocation_is_immediate(tmp_path):
    w = start(tmp_path)
    select(w, read("key"))
    observe(w, w.dispatch(1)[0])
    moved = open_work(tmp_path, replace(ACCESS, run="run-2", source="version-2"))
    with pytest.raises(PermissionError):
        moved.next()
    moved.attach(expected=w.snapshot()["seq"])
    assert not moved.claim()["view"]["eligible_refs"]
    revoked = open_work(tmp_path, None)
    for operation in (revoked.snapshot, revoked.claim, revoked.next, revoked.cancel):
        with pytest.raises(PermissionError):
            operation()


def test_equal_reusable_read_is_dispatched_once_no_cross_scope_merge(tmp_path):
    w = start(tmp_path)
    select(w, read("same"), read("copy", arguments={"q": "same"}),
           read("different", arguments={"q": "same"}, scope=["day"]))
    calls = w.dispatch(4)
    assert len(calls) == 2
    for call in calls:
        assert observe(w, call)
        assert observe(w, call) is False
        with pytest.raises(InvalidPlan):
            observe(w, call, "conflict")
    nodes = w.journal.load()["nodes"]
    assert nodes["same"]["receipt"] == nodes["copy"]["receipt"]
    assert nodes["same"]["receipt"] != nodes["different"]["receipt"]


def test_multiple_workers_only_one_model_request_and_snapshot_tamper_fails(tmp_path):
    w = start(tmp_path)
    barrier = Barrier(2)

    def contender():
        other = open_work(tmp_path)
        barrier.wait()
        try:
            return other.claim()["request"]
        except (ConcurrentUpdate, InvalidPlan):
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        winners = [r for r in executor.map(lambda _: contender(), range(2)) if r]
    assert len(winners) == 1
    w.fail_model(winners[0], "confirmed_not_sent")
    with sqlite3.connect(tmp_path / "state.db") as db:
        db.execute("UPDATE work_snapshots SET checksum='altered'")
    with pytest.raises(InvalidPlan):
        w.snapshot()
    assert w.journal.load(replay=True)["model_count"] == 1


def test_bounds_and_cancellation_cannot_be_answered_by_old_request(tmp_path):
    w = start(tmp_path, max_models=1)
    req = w.claim()
    w.fail_model(req["request"], "confirmed_failure")
    assert w.next()["action"] == "limited"
    w.cancel()
    assert w.next()["action"] == "cancelled"
    with pytest.raises(InvalidPlan):
        w.decide(req["request"], {"answer": {"text": "No"}})


def test_pending_identity_must_be_reconciled_before_equal_read(tmp_path):
    w = start(tmp_path)
    select(w, read("original"))
    first, = w.dispatch()
    observe(w, first, "unknown")
    select(w, read("retry", arguments={"q": "original"}), read("sibling"))
    sibling, = w.dispatch(2)
    assert sibling["id"] == "sibling"
    assert w.journal.load()["nodes"]["retry"]["status"] == "blocked"
    assert w.observe(first["request"], status="ok", summary="recovered",
                     ref="source-receipt", reconcile=True)
    observe(w, sibling)
    packet = w.claim()["view"]
    assert packet["observations"]["original"]["summary"] == "recovered"
    assert "retry" not in packet["eligible_refs"]


def test_local_decision_sees_new_evidence_if_same_target_changed(tmp_path):
    w = start(tmp_path)
    select(w, question("target"), read("a", targets=["target"]), read("b", targets=["target"]))
    a, b = w.dispatch(2)
    observe(w, a, "gap")
    claim = w.claim()
    assert claim["view"]["affected"] == ["target"]
    observe(w, b)
    with pytest.raises(InvalidPlan, match="Affected observations changed"):
        w.decide(claim["request"], {"changes": [read("wrong")]})
    w.reject(claim["request"], "Recheck the latest source")
    again = w.claim()
    assert {"a", "b"} == again["view"]["observations"].keys()
    assert again["view"]["reason"] == "repair"


def test_claim_cannot_use_concurrent_receipt_for_a_new_finding_or_final_reply(tmp_path):
    w = start(tmp_path)
    select(w, read("a"), read("b"))
    a, b = w.dispatch(2)
    observe(w, a, "error")
    claim = w.claim()
    observe(w, b)
    with pytest.raises(InvalidPlan, match="Unseen observation"):
        w.decide(claim["request"], {"changes": [question("why", refs=["b"])]})
    with pytest.raises(InvalidPlan, match="Recheck"):
        w.decide(claim["request"], {"answer": {"text": "done", "refs": ["b"]}})
    w.decide(claim["request"], {"wait": True})
    assert w.claim()["view"]["observations"]["b"]["status"] == "ok"


def test_limited_answer_reports_open_obligations_and_missing_input(tmp_path):
    w = start(tmp_path)
    select(w, question("coverage"), read("a"))
    observe(w, w.dispatch()[0], "gap")
    req = w.claim()["request"]
    answer = {"outcome": "limited", "text": "No record", "refs": ["a"]}
    with pytest.raises(InvalidPlan):
        w.decide(req, {"answer": answer})
    w.decide(req, {"answer": {**answer, "limits": ["coverage"]}})
    assert w.next()["result"]["outcome"] == "limited"


def test_before_dispatch_and_commit_both_check_live_lease(tmp_path):
    w = start(tmp_path)
    select(w, read("key"))
    grants = iter([ACCESS, None])
    expired = Work(w.journal, lambda: next(grants))
    with pytest.raises(PermissionError):
        expired.dispatch()
    assert w.next()["action"] == "execute"


def test_observations_are_not_shared_across_workspaces(tmp_path):
    w = start(tmp_path)
    select(w, read("one"))
    observe(w, w.dispatch()[0])
    assert WorkJournal(tmp_path / "state.db", "another", "work").load() == {}
    assert WorkJournal(tmp_path / "state.db", "ws", "another").load() == {}


def test_old_decision_is_readable_as_history_without_authorizing_execution(tmp_path):
    w = start(tmp_path)
    select(w, question("definition"), read("key"))
    before = w.snapshot()["seq"]
    observe(w, w.dispatch()[0])
    select(w, question("definition", text="Different scope", version=1))
    old = w.history("definition", before)
    assert old["historical"] and old["version"] == 1 and old["text"] == "Check definition"
    with pytest.raises(InvalidPlan):
        w.history("key", before)
    fresh = open_work(tmp_path, replace(ACCESS, authorization="different"))
    fresh.attach(expected=w.snapshot()["seq"])
    with pytest.raises(InvalidPlan):
        fresh.history("definition", before)


def test_related_receipts_use_the_owning_grant_once_per_decision_and_never_become_a_source(tmp_path):
    calls = []

    def relate(receipts):
        calls.append(receipts)
        return {"kind": "shape", "consistent": True}

    grant = replace(GRANTS["lookup"], relate=relate)
    access = replace(ACCESS, grants={**GRANTS, "lookup": grant})
    w = open_work(tmp_path, access)
    w.instruct("first", "Check the returned rows.", scope={"day": "D1"}, expected=0)
    select(w, read("a"), read("b"), read("separate", tool="count"))
    batch = {c["id"]: c for c in w.dispatch(3)}
    for key in ("b", "separate", "a"):
        observe(w, batch[key])
    assert not calls
    first = open_work(tmp_path, access).claim()
    summaries = first["view"]["decision_need"]["relations"]
    assert summaries == [{"refs": ["a", "b"], "check": {"kind": "shape", "consistent": True}}]
    assert calls == [("ref-" + batch["a"]["request"], "ref-" + batch["b"]["request"])]
    assert set(first["view"]["eligible_refs"]) == {"a", "b", "separate"}
    assert w.journal.load()["claim"]["relations"] == summaries
    with pytest.raises(InvalidPlan):
        w.decide(first["request"], {"answer": {"text": "Done.", "refs": ["shape"]}})
    w.decide(first["request"], {"changes": [read("a", version=1, arguments={"q": "changed"})]})
    observe(w, w.dispatch()[0])
    assert "relations" not in w.claim()["view"]["decision_need"]
    assert len(calls) == 1


@pytest.mark.parametrize("case", ["different_goals", "partial", "ambiguous", "oversize", "not_reusable"])
def test_no_relation_when_the_whole_group_cannot_be_admitted(tmp_path, case):
    calls = []

    def relate(receipts):
        calls.append(receipts)
        return None if case == "ambiguous" else {"summary": "L" * 9000}

    grant = replace(GRANTS["lookup"], relate=relate, reusable=case != "not_reusable")
    w = open_work(tmp_path, replace(ACCESS, grants={"lookup": grant}))
    w.instruct("initial", "Check permitted pairs.", scope={}, expected=0)
    select(w, question("q"), question("other"), read("a", targets=["q"]),
           read("b", targets=["other" if case == "different_goals" else "q"]))
    for call in w.dispatch(2):
        observe(w, call, "partial" if call["id"] == "b" and case == "partial" else "ok")
    assert "relations" not in w.claim()["view"]["decision_need"]
    assert len(calls) == (1 if case in {"ambiguous", "oversize"} else 0)


def test_large_successes_expand_on_demand_without_hiding_refutations(tmp_path):
    w = start(tmp_path)
    select(w, read("first"), read("second"), read("counterexample"))
    calls = w.dispatch(3)
    for call in calls:
        observe(w, call, "conflict" if call["id"] == "counterexample" else "ok", call["id"] * 2200)
    req = w.claim()
    observations = req["view"]["observations"]
    assert observations["counterexample"]["summary"] == "counterexample" * 2200
    assert any("expand_with_focus" in observations[k] for k in ("first", "second"))
    w.decide(req["request"], {"focus": ["second"]})
    focused = w.claim()
    assert focused["view"]["reason"] == "inspect"
    assert focused["view"]["observations"]["second"]["summary"] == "second" * 2200


def test_explicit_inspections_survive_competing_receipts_without_increasing_the_window(tmp_path):
    w = start(tmp_path)
    select(w, read("directory"), read("other"))
    for call in w.dispatch(2):
        observe(w, call, "partial", "p" * (8434 if call["id"] == "directory" else 14287))
    select(w, read("choices"), read("types"), read("background"))
    calls = {c["id"]: c for c in w.dispatch(3)}
    for key, size in (("choices", 12386), ("types", 11384), ("background", 6100)):
        outline = {"relation": "inspection"} if key != "background" else {}
        w.observe(calls[key]["request"], status="ok", summary=key.ljust(size), ref=key, outline=outline)
    first = w.claim()
    shown = first["view"]["observations"]
    assert all("summary" in shown[k] for k in ("choices", "types", "directory", "other"))
    assert sum(len(r.get("summary", "")) for r in shown.values()) <= 48000
    assert shown["background"]["expand_with_focus"] == "background"
    assert first["view"]["decision_need"]["deferred"] == ["background"]
    assert set(w.journal.load()["claim"]["presented"]) == {"directory", "other", "choices", "types"}
    w.fail_model(first["request"], "confirmed_not_sent")
    again = open_work(tmp_path).claim()
    assert again["view"]["decision_need"]["deferred"] == ["background"]
    w.decide(again["request"], {"changes": [read("new")]})
    observe(w, w.dispatch()[0])
    fresh = open_work(tmp_path)
    review = fresh.claim()["view"]
    assert set(review["decision_need"]["last_selection"]["seen"]) == {"choices", "types"}
    assert review["observations"]["background"]["summary"].startswith("background")
    assert "deferred" not in review["decision_need"]
    assert fresh.journal.load(replay=True) == fresh.journal.load()


def test_repeated_inspection_prioritizes_the_saved_result_without_duplicate_dispatch(tmp_path):
    w = start(tmp_path)
    select(w, read("source"), read("limit"))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["source"])
    observe(w, calls["limit"], "conflict", "c" * 24000)
    select(w, read("window", depends=["source"]))
    lookup, = w.dispatch()
    w.observe(lookup["request"], status="ok", summary="r" * 16000, ref="saved",
              region=dict(source="source", ref="ref-" + calls["source"]["request"], digest="page"),
              outline={"relation": "inspection"})
    select(w, read("copy", arguments={"q": "window"}, depends=["source"]), read("other"))
    other, = w.dispatch(2)
    assert other["id"] == "other"
    observe(w, other, summary="x" * 16000)
    packet = open_work(tmp_path).claim()["view"]
    assert packet["observations"]["window"]["summary"] == "r" * 16000
    assert "copy" not in packet["observations"]
    assert packet["decision_need"]["deferred"] == ["other"]
    assert packet["decision_need"]["counterevidence"] == ["limit"]
    assert packet["decision_need"]["seen_before"] == {"copy": "window"}


@pytest.mark.parametrize("case", ["independent", "linked", "source_gap", "missing_field", "source_limit"])
def test_only_an_old_unlinked_local_size_limit_can_fold_and_focus_restores_it(tmp_path, case):
    w = start(tmp_path)
    select(w, read("root"))
    source, = w.dispatch()
    observe(w, source, status="gap" if case == "source_gap" else "ok")
    select(w, read("page"))
    page, = w.dispatch()
    boundary = dict(complete=False, budget_trimmed=True, offset=0, returned=2, total=4, next_offset=2)
    region = dict(source="root", ref="ref-" + source["request"], digest="range")
    outline: dict = dict(relation="inspection")
    if case != "missing_field":
        outline["inspection_window"] = boundary
    w.observe(page["request"], status="partial", summary="i" * 19000, ref="local-page", outline=outline,
              region=None if case == "source_limit" else region)
    next_step = read("next", when={"page": "partial"}) if case == "linked" else read("next")
    inspected = select(w, next_step)
    assert "summary" in inspected["view"]["observations"]["page"]
    observe(w, w.dispatch()[0], summary="n" * 30000)
    packet = w.claim()
    view = packet["view"]
    assert "page" in view["decision_need"]["counterevidence"]
    assert "page" in view["decision_need"]["coverage_limits"]
    if case == "independent":
        assert view["observations"]["page"]["expand_with_focus"] == "page"
        assert view["index"]["page"]["outline"]["inspection_window"] == boundary
        assert view["observations"]["next"]["summary"] == "n" * 30000
        w.decide(packet["request"], {"focus": ["page"]})
        assert w.claim()["view"]["observations"]["page"]["summary"] == "i" * 19000
    else:
        assert view["observations"]["page"]["summary"] == "i" * 19000
        assert view["decision_need"]["deferred"] == ["next"]


def test_unshown_receipts_do_not_cross_corrections_or_count_as_seen(tmp_path):
    w = start(tmp_path)
    select(w, read("a"), read("b"))
    for call in w.dispatch(2):
        observe(w, call, summary=call["id"] * 30000)
    view = w.claim()
    hidden, = view["view"]["decision_need"]["deferred"]
    w.decide(view["request"], {"changes": [read("fresh")]})
    persisted = w.journal.load()
    assert persisted["deferred"] == [hidden]
    assert hidden not in persisted["selection"]["seen"]
    w.instruct("second", "Change period", scope={"day": "D2"}, expected=1)
    review = open_work(tmp_path).claim()["view"]
    assert hidden not in review["observations"] and "deferred" not in review["decision_need"]


def test_independent_interpreter_can_resume_saved_work_after_day_change(tmp_path, monkeypatch):
    # Use a synthetic clock jump, not a time-dependent sleep.
    monkeypatch.setattr("capability_agent.runtime.work_journal.time_ns", lambda: 1_700_000_000_000_000_000)
    w = start(tmp_path)
    select(w, read("definition"), read("daily", "count", depends=["definition"]))
    observe(w, w.dispatch()[0])
    old_seq = w.snapshot()["seq"]
    program = """
from pathlib import Path
from sys import argv
from capability_agent.runtime.work_graph import Grant
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
grants = {'lookup': Grant('v1', (), lambda args: type(args.get('q')) is str, reusable=True),
          'count': Grant('v1', ('day',), lambda args: type(args.get('q')) is str)}
access = Access('session-2', 'run-1', 'lease-2', 'scope-1', 'catalog-1', grants)
w = Work(WorkJournal(Path(argv[1]), 'ws', 'work'), lambda: access)
w.attach(expected=int(argv[2]))
call, = w.dispatch()
assert call['id'] == 'daily'
w.observe(call['request'], status='ok', summary='Available', ref='new-record')
"""
    subprocess.run([sys.executable, "-c", program, str(tmp_path / "state.db"), str(old_seq)],
                   check=True, timeout=20)
    with pytest.raises(PermissionError):
        w.snapshot()
    moved = open_work(tmp_path, replace(ACCESS, session="session-2", lease="lease-2"))
    req = moved.claim()
    assert set(req["view"]["eligible_refs"]) == {"definition", "daily"}
    assert moved.snapshot()["read_count"] == 2
    assert moved.journal.load(replay=True) == moved.journal.load()


def test_publication_can_resolve_frozen_contracts_only_and_queue_has_one_owner(tmp_path):
    published = {"lookup": "v1"}
    selected = {}
    w = start(tmp_path, access=replace(ACCESS, grants=selected, publication=published))
    req = w.claim(managed=True)
    assert not req["view"]["grants"]
    w.bind_dispatch(req["request"], "request-1")
    with pytest.raises(InvalidPlan, match="already queued"):
        w.bind_dispatch(req["request"], "request-2")
    assert w.permit_dispatch(req["request"], "request-1", req["digest"])
    selected["lookup"] = GRANTS["lookup"]
    w.decide(req["request"], {"changes": [read("a")]})
    selected["lookup"] = replace(selected["lookup"], version="v2")
    with pytest.raises(InvalidPlan, match="outside publication"):
        w.dispatch()
    selected["lookup"] = GRANTS["lookup"]
    assert w.dispatch()[0]["id"] == "a"


def test_judgment_revision_can_be_inspected_without_replaying_an_action(tmp_path):
    w = start(tmp_path)
    select(w, question("q"), read("x"))
    observe(w, w.dispatch()[0])
    select(w, question("q", version=1, status="resolved", text="Answered", refs=["x"]))
    current = w.claim()
    assert current["view"]["objects"]["q"]["text"] == "Answered"
    assert "x" in current["view"]["observations"]
    index = current["view"]["index"]["q"]
    w.decide(current["request"], {"history": {"key": "q", "through": index["previous_through"]}})
    old = open_work(tmp_path).claim()
    assert old["view"]["history"]["text"] == "Check q"
    assert old["view"]["history"]["version"] == 1
    assert old["view"]["index"]["q"]["version"] == 2
    assert not w.dispatch()
    with pytest.raises(InvalidPlan):
        w.decide(old["request"], {"history": {"key": "x", "through": index["previous_through"]}})
    w.decide(old["request"], {"answer": {"text": "Done", "refs": ["x"]}})


def test_folded_receipts_and_active_decisions_survive_cold_turns(tmp_path):
    w = start(tmp_path)
    select(w, read("source"), read("other"))
    calls = {item["id"]: item for item in w.dispatch(2)}
    locator = {"query_excerpt": "north", "result_excerpt": "confirmed object"}
    w.observe(calls["source"]["request"], status="ok", summary="original result", outline=locator, ref="issued")
    locator["query_excerpt"] = "edited"
    observe(w, calls["other"])
    select(w, question("choice", kind="decision", status="selected", text="Check the chosen site", refs=["source"]))
    select(w, read("more"))
    observe(w, w.dispatch()[0])
    fresh = open_work(tmp_path)
    req = fresh.claim()
    view = req["view"]
    assert view["objects"]["choice"]["refs"] == ["source"]
    assert view["index"]["source"]["outline"]["query_excerpt"] == "north"
    assert "other" not in view["observations"]
    entry = view["index"]["other"]
    assert entry["expand_with_focus"] == "other" and entry["tool"] == "lookup"
    assert entry["ref"] == "ref-" + calls["other"]["request"]
    fresh.decide(req["request"], {"focus": ["other"]})
    assert fresh.claim()["view"]["observations"]["other"]["summary"] == "found"


def test_outline_is_neither_a_bound_output_nor_a_repeatable_mutation(tmp_path):
    w = start(tmp_path)
    select(w, read("one"))
    call = w.dispatch()[0]
    def record(value):
        w.observe(call["request"], status="ok", summary="summary", ref="ref", outline={"value": value})

    with pytest.raises(InvalidPlan, match="outline"):
        record("oversized" * 4096)
    record("display only")
    with pytest.raises(InvalidPlan, match="Receipt identity"):
        record("other")
    assert not w.journal.load()["nodes"]["one"]["receipt"]["fields"]


def test_reused_requests_identify_original_receipt_without_reissuing_work(tmp_path):
    w = start(tmp_path)
    select(w, read("initial"))
    original, = w.dispatch()
    observe(w, original)
    select(w, read("copy", arguments={"q": "initial"}))
    assert w.dispatch() == []
    packet = open_work(tmp_path).claim()["view"]
    assert packet["reuse"]["originals"] == {"copy": original["request"]}
    assert packet["index"]["copy"]["reused_from"] == original["request"]
    assert packet["observations"]["copy"]["ref"] == "ref-" + original["request"]
    assert w.snapshot()["read_count"] == 1


def test_partial_receipt_without_target_joins_its_peers_before_wakeup(tmp_path):
    w = start(tmp_path)
    select(w, read("first"), read("slow"))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["first"], "partial")
    assert w.next(2)["action"] == "wait"
    observe(w, calls["slow"])
    view = w.claim(capacity=2)["view"]
    assert view["reason"] == "exception"
    assert set(view["observations"]) == {"first", "slow"}


@pytest.mark.parametrize("related", [True, False])
@pytest.mark.parametrize("status", ["partial", "error"])
def test_incomplete_result_joins_its_own_reads_without_serializing_other_questions(tmp_path, related, status):
    w = start(tmp_path)
    select(w, question("scope"), question("other"),
           read("probe", targets=["scope"]), read("fields", targets=["scope" if related else "other"]),
           read("independent", targets=["other"]))
    calls = {c["id"]: c for c in w.dispatch(3)}
    observe(w, calls["probe"], status)
    if related:
        assert w.next(3)["action"] == "wait"
        with pytest.raises(InvalidPlan, match="No model decision due"):
            w.claim(capacity=3)
        assert w.journal.load()["model_count"] == 1
        observe(open_work(tmp_path), calls["fields"])
    claim = w.claim(capacity=3)
    packet = claim["view"]
    assert packet["reason"] == "exception" and packet["affected"] == ["scope"]
    assert ("fields" in packet["observations"]) == related
    assert "independent" in packet["decision_need"]["pending"]
    observe(open_work(tmp_path), calls["independent"])
    w.decide(claim["request"], {"changes": [question("detail")]})
    assert w.journal.load()["model_count"] == 2


@pytest.mark.parametrize("shared", [True, False])
def test_unlabelled_field_failure_waits_only_for_checks_of_the_same_input(tmp_path, shared):
    w = start(tmp_path)
    select(w, read("source"), read("first", depends=["source"]),
           read("next", depends=["source"]) if shared else read("next", after=["source"]))
    source, = w.dispatch(2)
    observe(w, source)
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["first"], "error")
    assert w.next(2)["action"] == ("wait" if shared else "model")
    observe(w, calls["next"])
    assert w.claim()["view"]["issues"] == ["first"]


def test_conflict_can_wake_while_another_question_waits_for_partial_evidence(tmp_path):
    w = start(tmp_path)
    select(w, question("scope"), question("binding"), read("probe", targets=["scope"]),
           read("fields", targets=["scope"]), read("check", targets=["binding"]))
    calls = {c["id"]: c for c in w.dispatch(3)}
    observe(w, calls["probe"], "partial")
    observe(w, calls["check"], "conflict")
    assert w.next(3)["action"] == "model"
    packet = w.claim(capacity=3)["view"]
    assert set(packet["issues"]) == {"probe", "check"}
    assert packet["decision_need"]["awaiting_related"] == ["probe"]
    assert set(packet["decision_need"]["counterevidence"]) == {"check", "probe"}


@pytest.mark.parametrize("arrival", ["before", "during", "after"])
@pytest.mark.parametrize("status", ["partial", "error"])
def test_local_wake_does_not_consume_another_join_or_invalidate_unrelated_choice(tmp_path, arrival, status):
    w = start(tmp_path)
    select(w, question("scope"), question("binding"), question("slow"),
           read("probe", targets=["scope"]), read("fields", targets=["scope"]),
           read("check", targets=["binding"]), read("tail", targets=["slow"]))
    calls = {c["id"]: c for c in w.dispatch(4)}
    observe(w, calls["probe"], status)
    observe(w, calls["check"], "conflict")
    if arrival == "before":
        observe(w, calls["fields"])
    first = w.claim(capacity=4)
    if arrival == "during":
        observe(open_work(tmp_path), calls["fields"])
    # The choice is local to binding. The other source can finish on either
    # side of the commit. A cold reader must reach the same decision boundary.
    w = open_work(tmp_path)
    w.decide(first["request"], {"changes": [question("explain", refs=["check"])]})
    if arrival == "after":
        assert open_work(tmp_path).next(4)["action"] == "wait"
        observe(w, calls["fields"])
    w = open_work(tmp_path)
    if arrival == "before":
        assert first["view"]["affected"] == ["binding", "scope"]
        assert set(first["view"]["decision_need"]["ready_issues"]) == {"check", "probe"}
    else:
        assert w.next(4) == {"action": "model", "reason": "exception"}
        assert first["view"]["affected"] == ["binding"]
        assert first["view"]["decision_need"]["ready_issues"] == ["check"]
        review = w.claim(capacity=4)
        assert review["view"]["affected"] == ["scope"]
        assert review["view"]["issues"] == ["probe"]
        need = review["view"]["decision_need"]
        assert need["ready_issues"] == ["probe"] and need["awaiting_related"] == []
        assert need["new"] == ["fields"]
        assert review["view"]["index"]["probe"]["status"] == status
        w.decide(review["request"], {"wait": True})
    assert w.next(4) == {"action": "wait", "requests": [calls["tail"]["request"]]}
    assert not observe(w, calls["probe"], status)
    assert w.next(4)["action"] == "wait"
    observe(w, calls["tail"])
    final = open_work(tmp_path).claim(capacity=4)
    assert final["view"]["reason"] == "synthesis" and not final["view"]["issues"]


@pytest.mark.parametrize("action", ["link", "target", "resolve", "indirect"])
def test_changed_join_cannot_be_used_to_expand_a_local_decision(tmp_path, action):
    w = start(tmp_path)
    select(w, question("scope"), question("binding"), read("probe", targets=["scope"]),
           read("fields", targets=["scope"]), read("check", targets=["binding"]))
    calls = {c["id"]: c for c in w.dispatch(3)}
    observe(w, calls["probe"], "partial")
    observe(w, calls["check"], "conflict")
    claim = w.claim(capacity=3)
    observe(w, calls["fields"])
    edits = {"link": [question("based", refs=["probe"])],
             "target": [read("extra", targets=["scope"])],
             "resolve": [question("scope", version=1, status="resolved", refs=["check"])],
             "indirect": [read("extra", depends=["probe"])]}
    saved = w.journal.load()
    with pytest.raises(InvalidPlan, match="Affected observations changed"):
        w.decide(claim["request"], {"changes": edits[action]})
    assert w.journal.load() == saved
    w.reject(claim["request"], "Review changed sources")
    review = open_work(tmp_path).claim()
    assert review["view"]["affected"] == ["binding", "scope"]


def test_shared_running_alias_uses_one_capacity_slot_and_wait_identity(tmp_path):
    w = start(tmp_path)
    select(w, read("a"), read("b", arguments={"q": "a"}), read("c"))
    first, = w.dispatch(1)
    assert w.next(1) == {"action": "wait", "requests": [first["request"]]}
    assert w.next(2)["action"] == "execute"
    second, = open_work(tmp_path).dispatch(2)
    assert second["id"] == "c"
    assert w.next(2)["requests"] == sorted([first["request"], second["request"]])
    observe(w, first)
    assert w.next(2)["action"] == "wait"
    observe(w, second)
    assert w.snapshot()["read_count"] == 2
    assert set(w.claim()["view"]["observations"]) == {"a", "b", "c"}


@pytest.mark.parametrize("matches", [False, True])
def test_conditional_repair_must_be_viable_to_consume_an_issue(tmp_path, matches):
    w = start(tmp_path)
    select(w, question("goal"), question("other"), read("source", targets=["goal"]),
           read("gate"), read("urgent", targets=["other"]), read("tail"),
           read("repair", when={"source": "gap", "gate": "partial"}))
    calls = {c["id"]: c for c in w.dispatch(4)}
    observe(w, calls["source"], "gap")
    assert w.next(4)["action"] == "wait"
    observe(w, calls["urgent"], "conflict")
    first = w.claim(capacity=4)
    assert first["view"]["issues"] == ["urgent"]
    assert first["view"]["decision_need"]["awaiting_guard"] == ["source"]
    w.decide(first["request"], {"wait": True})
    observe(w, calls["gate"], "partial" if matches else "ok")
    w = open_work(tmp_path)
    if matches:
        assert w.next(4)["action"] == "execute"
        call, = w.dispatch(4)
        assert call["id"] == "repair"
        observe(w, call)
    else:
        assert w.next(4)["action"] == "model"
        review = w.claim(capacity=4)
        assert review["view"]["issues"] == ["source"]
        assert review["view"]["limits"]["repair"]["status"] == "blocked"
        assert review["view"]["decision_need"]["new"] == ["gate"]
        w.decide(review["request"], {"wait": True})
    assert w.next(4) == {"action": "wait", "requests": [calls["tail"]["request"]]}
    observe(w, calls["tail"])
    assert w.claim()["view"]["reason"] == "synthesis"


def test_final_available_decision_waits_until_delivery_is_legal(tmp_path):
    w = start(tmp_path, max_models=2)
    select(w, read("a"), read("b"))
    first, last = w.dispatch(2)
    observe(w, first, "conflict")
    assert w.next(2) == {"action": "wait", "requests": [last["request"]]}
    with pytest.raises(InvalidPlan, match="No model decision due"):
        w.claim(capacity=2)
    observe(w, last)
    final = w.claim()
    assert final["view"]["decision_need"]["remaining_decisions"] == 0
    w.decide(final["request"], {"answer": {"text": "Conflicting sources", "outcome": "limited",
                                           "refs": ["a", "b"]}})
    assert w.next()["action"] == "done"


@pytest.mark.parametrize("retry", ["confirmed_not_sent", "confirmed_failure", "rejected"])
def test_join_is_recoverable_until_consumed_and_correction_clears_it(tmp_path, retry):
    w = start(tmp_path)
    select(w, question("a"), question("b"), read("probe", targets=["a"]),
           read("peer", targets=["a"]), read("urgent", targets=["b"]), read("slow"))
    calls = {c["id"]: c for c in w.dispatch(4)}
    observe(w, calls["probe"], "partial")
    observe(w, calls["urgent"], "conflict")
    w.decide(w.claim(capacity=4)["request"], {"wait": True})
    observe(w, calls["peer"])
    review = open_work(tmp_path).claim(capacity=4)
    assert review["view"]["issues"] == ["probe"]
    if retry == "rejected":
        w.reject(review["request"], "Review again")
    else:
        w.fail_model(review["request"], retry)
    again = open_work(tmp_path).claim(capacity=4)
    assert again["view"]["issues"] == ["probe"]
    assert again["view"]["decision_need"]["new"] == ["peer"]
    assert again["request"] != review["request"]
    w.instruct("correct", "Check a different scope", scope={"day": "D2"}, expected=1)
    assert not observe(w, calls["slow"])
    with pytest.raises(InvalidPlan):
        w.decide(again["request"], {"wait": True})
    corrected = open_work(tmp_path).claim()
    assert corrected["view"]["reason"] == "correction"
    assert corrected["view"]["issues"] == corrected["view"]["decision_need"]["awaiting_related"] == []
    assert w.journal.load(replay=True) == w.journal.load()


def test_all_receipt_orders_release_each_ready_issue_once_even_after_reopening(tmp_path):
    from itertools import permutations

    outcomes = {"probe": "partial", "peer": "ok", "urgent": "gap", "tail": "ok"}
    for index, order in enumerate(permutations(outcomes)):
        path = tmp_path / str(index)
        path.mkdir()
        w = start(path)
        select(w, question("a"), question("b"), read("probe", targets=["a"]), read("peer", targets=["a"]),
               read("urgent", targets=["b"]), read("tail"))
        calls = {c["id"]: c for c in w.dispatch(4)}
        delivered, handled = set(), set()
        for key in order:
            w = open_work(path)
            assert observe(w, calls[key], outcomes[key])
            assert not observe(w, calls[key], outcomes[key])
            delivered.add(key)
            expected = delivered.intersection({"urgent"})
            if {"probe", "peer"} <= delivered:
                expected.add("probe")
            due = expected - handled
            before = w.snapshot()
            step = w.next(4)
            assert open_work(path).next(4) == step and w.snapshot() == before, order
            if not due and len(delivered) < 4:
                assert step["action"] == "wait", order
                continue
            assert step == {"action": "model", "reason": "exception" if due else "synthesis"}, order
            claim = open_work(path).claim(capacity=4)
            assert w.next(4) == {"action": "wait", "requests": [claim["request"]]}
            assert set(claim["view"]["decision_need"].get("ready_issues", [])) == due, order
            handled.update(due)
            if len(delivered) < 4:
                w.decide(claim["request"], {"wait": True})
            else:
                w.decide(claim["request"], {"answer": {"text": "Limited coverage", "outcome": "limited",
                                                       "limits": ["a", "b"], "refs": list(outcomes)}})
        assert handled == {"probe", "urgent"} and w.next(4)["action"] == "done"
        assert w.snapshot()["read_count"] == 4
        assert w.journal.load(replay=True) == w.journal.load()


def test_enqueued_response_needs_the_exact_durable_send_permission(tmp_path):
    w = start(tmp_path)
    claim = w.claim(managed=True)
    request = claim["request"]
    for stage in ("claimed", "queued"):
        if stage == "queued":
            w.bind_dispatch(request, "request-1")
        with pytest.raises(InvalidPlan, match="permission"):
            w.decide(request, {"changes": [read("early")]})
        with pytest.raises(InvalidPlan, match="permission"):
            w.reject(request, "Not an admitted response")
        saved = w.journal.load()
        for args in (("other", "request-1", claim["digest"]), (request, "wrong", claim["digest"]),
                     (request, "request-1", "0" * 64)):
            with pytest.raises(InvalidPlan):
                w.permit_dispatch(*args)
        assert w.journal.load() == saved
    cold = open_work(tmp_path)
    assert cold.permit_dispatch(request, "request-1", claim["digest"]) is True
    active = cold.journal.load(replay=True)["claim"]
    assert active["permitted"] and active["dispatch"] == "request-1"
    assert active["digest"] == claim["digest"] and active["through"] == claim["view"]["through"]
    # Lost reply or a second process must not create another send.
    with pytest.raises(InvalidPlan):
        w.permit_dispatch(request, "request-1", claim["digest"])
    assert w.next() == {"action": "wait", "requests": [request]}
    w.decide(request, {"changes": [read("once")]})
    assert len(w.dispatch()) == 1


@pytest.mark.parametrize("related", [True, False])
def test_dispatch_rechecks_only_affected_inputs_after_queueing(tmp_path, related):
    w = start(tmp_path)
    select(w, question("a"), question("b"), read("early", targets=["a"]),
           read("slow", targets=["a" if related else "b"]))
    early, late = w.dispatch(2)
    observe(w, early, "gap")
    claim = w.claim(managed=True)
    w.bind_dispatch(claim["request"], "request-1")
    observe(open_work(tmp_path), late)
    assert w.permit_dispatch(claim["request"], "request-1", claim["digest"]) is (not related)
    if related:
        with pytest.raises(InvalidPlan):
            w.decide(claim["request"], {"changes": [read("wrong")]})
        fresh = open_work(tmp_path).claim(managed=True)
        assert fresh["request"] != claim["request"]
        assert fresh["view"]["reason"] == "revalidate"
        assert set(fresh["view"]["decision_need"]["new"]) == {"early", "slow"}
    else:
        w.decide(claim["request"], {"changes": [question("detail", refs=["early"])]})
        assert w.claim()["view"]["decision_need"]["new"] == ["slow"]


@pytest.mark.parametrize("change", ["revoked", "correction", "cancel", "lease"])
def test_dispatch_rejects_lost_ownership_without_releasing_an_old_claim(tmp_path, change):
    w = start(tmp_path)
    claim = w.claim(managed=True)
    w.bind_dispatch(claim["request"], "request-1")
    if change == "revoked":
        w = open_work(tmp_path, None)
    elif change == "lease":
        other = open_work(tmp_path, replace(ACCESS, lease="new"))
        other.attach(expected=w.snapshot()["seq"])
    elif change == "cancel":
        w.cancel()
    else:
        w.instruct("changed", "Use another source", scope={"day": "D2"}, expected=1)
    saved = w.journal.load()
    with pytest.raises((InvalidPlan, PermissionError)):
        w.permit_dispatch(claim["request"], "request-1", claim["digest"])
    assert w.journal.load(replay=True) == saved


@pytest.mark.parametrize("after_permit", [True, False])
def test_confirmed_withdrawal_fences_old_view_until_the_instruction_is_admitted(tmp_path, after_permit):
    w = start(tmp_path)
    claim = w.claim(managed=True)
    args = claim["request"], "request-1", claim["digest"]
    w.bind_dispatch(*args[:2])
    if after_permit:
        w.permit_dispatch(*args)
    with pytest.raises(InvalidPlan):
        w.withdraw_dispatch(args[0], "other", args[2])
    w.withdraw_dispatch(*args)
    cold = open_work(tmp_path)
    assert cold.journal.load(replay=True)["claim"]["withdrawn"] is True
    assert cold.next() == {"action": "wait", "requests": [args[0]]}
    with pytest.raises(InvalidPlan):
        cold.permit_dispatch(*args)
    with pytest.raises(InvalidPlan):
        cold.fail_model(args[0], "confirmed_not_sent")
    with pytest.raises(InvalidPlan):
        cold.decide(args[0], {"changes": [read("old")]})
    cold.instruct("new", "Use revised scope", scope={"day": "D2"}, expected=1)
    fresh = w.claim(managed=True)
    assert fresh["request"] != args[0] and fresh["view"]["reason"] == "correction"


def start_local_choice(path, *extra, **limits):
    w = start(path, **limits)
    select(w, question("a"), question("b"),
           read("issue", targets=["a"]), read("source", targets=["b"]), *extra)
    calls = {item["id"]: item for item in w.dispatch(2)}
    observe(w, calls["issue"], "conflict")
    claim = w.claim(capacity=2, managed=True)
    w.bind_dispatch(claim["request"], "request-2")
    return w, claim, calls["source"]


def test_live_owner_alone_can_continue_an_already_selected_independent_path(tmp_path):
    w, claim, source = start_local_choice(tmp_path, read("then", depends=["source"], targets=["b"]),
                                         read("last", depends=["then"], targets=["b"]))
    req = claim["request"]
    assert claim["view"]["decision_need"]["continuing"] == ["last", "then"]
    observe(w, source)
    with pytest.raises(InvalidPlan):
        w.dispatch(2, during=req)
    assert w.permit_dispatch(req, "request-2", claim["digest"])
    assert w.next(2) == {"action": "wait", "requests": [req]}
    with pytest.raises(InvalidPlan):
        w.dispatch(2, during="other")
    assert w.next(2, during=req) == {"action": "execute", "ready": ["then"]}
    call, = w.dispatch(2, during=req)
    assert call["id"] == "then" and not w.dispatch(2, during=req)
    observe(w, call)
    last, = open_work(tmp_path).dispatch(2, during=req)
    assert last["id"] == "last"
    observe(w, last)
    assert w.snapshot()["model_count"] == 2
    assert w.snapshot()["read_count"] == 4
    # All three receipts arrived after the frozen view. No citations or
    # replacement of a running or completed read in that old decision.
    with pytest.raises(InvalidPlan, match="Unseen observation"):
        w.decide(req, {"changes": [question("unseen", refs=["last"])]})
    with pytest.raises(InvalidPlan, match="Cannot edit a concurrent read"):
        w.decide(req, {"changes": [read("then", version=1)]})
    w.decide(req, {"changes": [question("detail", refs=["issue"])]})
    with pytest.raises(InvalidPlan):
        w.dispatch(2, during=req)
    final = w.claim()
    assert final["view"]["decision_need"]["new"] == ["source", "then", "last"]
    assert w.journal.load(replay=True) == w.journal.load()


@pytest.mark.parametrize("case", ["overlap", "unlabelled", "shared_input", "unapproved", "ambiguous", "budget"])
def test_pending_model_cannot_expand_or_guess_the_authorized_path(tmp_path, case):
    item = read("later", targets=["b"], depends=["source"])
    if case == "overlap":
        item["targets"] = ["a", "b"]
    if case == "unlabelled":
        del item["targets"]
    extra = []
    if case == "shared_input":
        extra = [read("prerequisite", targets=["a"])]
        item["depends"].append("prerequisite")
    if case == "unapproved":
        item["tool"] = "count"
    w = start(tmp_path, max_reads=2 if case == "budget" else 10)
    select(w, question("a"), question("b"), read("issue", targets=[] if case == "ambiguous" else ["a"]),
           read("source", targets=["b"]), item, *extra)
    calls = {item["id"]: item for item in w.dispatch(3)}
    if extra:
        observe(w, calls["prerequisite"])
    observe(w, calls["issue"], "conflict")
    claim = w.claim(capacity=2, managed=True)
    req = claim["request"]
    w.bind_dispatch(req, "request-2")
    assert w.permit_dispatch(req, "request-2", claim["digest"])
    observe(w, calls["source"])
    assert "continuing" not in claim["view"]["decision_need"]
    assert not w.dispatch(2, during=req)
    assert w.snapshot()["read_count"] == len(calls)
    w.decide(req, {"changes": [question("detail", refs=["issue"])]})
    if case == "budget":
        assert not w.dispatch(2)
    else:
        assert w.dispatch(2)[0]["id"] == "later"


def test_concurrent_work_respects_capacity_revocation_and_supersession(tmp_path):
    w, claim, source = start_local_choice(tmp_path, read("first", depends=["source"], targets=["b"]),
                                         read("second", depends=["source"], targets=["b"]))
    req = claim["request"]
    assert w.permit_dispatch(req, "request-2", claim["digest"])
    observe(w, source)
    call, = w.dispatch(1, during=req)
    assert not w.dispatch(1, during=req)
    with pytest.raises(PermissionError):
        open_work(tmp_path, None).dispatch(2, during=req)
    other = open_work(tmp_path, replace(ACCESS, lease="new"))
    other.attach(expected=w.snapshot()["seq"])
    with pytest.raises(InvalidPlan):
        other.dispatch(2, during=req)
    other.instruct("replace", "Work on another day", scope={"day": "D2"}, expected=1)
    assert not observe(other, call)
    with pytest.raises(InvalidPlan):
        other.dispatch(2, during=req)
    assert other.snapshot()["read_count"] == 3 and other.next()["reason"] == "correction"


@pytest.mark.parametrize("changed", [True, False])
def test_independent_page_uses_current_bound_continuation_and_preserves_frozen_inputs(tmp_path, changed):
    from capability_agent.runtime.work_graph import BoundAction

    actions = {}
    grant = replace(GRANTS["lookup"], follow=lambda ref, pointer: actions.get(ref))
    access = replace(ACCESS, grants={"lookup": grant})
    w = start(tmp_path, access=access)
    select(w, question("a"), question("b"), read("issue", targets=["a"]),
           read("pages", targets=["b"], repeat={"pointer": "/next", "max_steps": 3}))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["issue"], "gap")
    claim = w.claim(managed=True)
    assert claim["view"]["decision_need"]["continuing"] == ["pages"]
    req = claim["request"]
    w.bind_dispatch(req, "request-2")
    assert w.permit_dispatch(req, "request-2", claim["digest"])
    key = "ref-" + calls["pages"]["request"]
    actions[key] = BoundAction({"q": "second"}, repeatable=True)
    observe(w, calls["pages"], "partial")
    if changed:
        actions[key] = BoundAction({"q": "different"}, repeatable=True)
        assert not w.dispatch(2, during=req)
        assert w.journal.load()["nodes"]["pages"]["status"] == "blocked"
    else:
        next_page, = w.dispatch(2, during=req)
        assert next_page["arguments"] == {"q": "second"}
        observe(w, next_page)
        assert not w.dispatch(2, during=req)
    w.decide(req, {"changes": [question("open", refs=["issue"])]})
    view = w.claim()["view"]
    assert len(view["eligible_refs"]) == (2 if changed else 3)
    assert view["reason"] == ("exception" if changed else "synthesis")
    assert w.snapshot()["read_count"] == (2 if changed else 3)


def test_local_decision_can_edit_unstarted_work_and_revoke_future_progress(tmp_path):
    w, claim, source = start_local_choice(tmp_path, read("planned", depends=["source"], targets=["b"]))
    req = claim["request"]
    assert w.permit_dispatch(req, "request-2", claim["digest"])
    assert w.next(2, during=req)["action"] == "wait"
    w.decide(req, {"changes": [{"id": "planned", "version": 1, "op": "suspend", "reason": "Await review"}]})
    observe(w, source)
    with pytest.raises(InvalidPlan):
        w.dispatch(2, during=req)
    assert not w.dispatch(2) and w.journal.load()["nodes"]["planned"]["status"] == "suspended"


def direct_call(key, identity, tool="ordinary", args="same-input"):
    return {"id": key, "request": identity, "tool": tool, "fingerprint": args}


def test_direct_request_survives_correction_but_its_old_result_cannot_be_cited(tmp_path):
    from capability_agent.runtime.work_runtime import direct_guards, recovery_view

    w = start(tmp_path)
    w.decide(w.claim()["request"], {}, external=[direct_call("original", "private-id")])
    before = w.journal.load()
    guard, = direct_guards(before)
    assert recovery_view(before)["direct"] == 1
    w.instruct("changed", "Update the task", scope={"day": "D2"}, expected=1)
    cold = open_work(tmp_path)
    claim = cold.claim()
    assert claim["view"]["decision_need"]["unconfirmed_direct"] == 1
    assert not any(token in str(claim["view"]) for token in ("same-input", "private-id", guard))
    assert not w.observe("private-id", status="ok", summary="obsolete", ref="old-ref")
    with pytest.raises(InvalidPlan, match="unconfirmed"):
        cold.decide(claim["request"], {}, external=[direct_call("retry", "fresh-id")])
    with pytest.raises(InvalidPlan):
        cold.confirm_retired("private-id", "ordinary", "another-input")
    # A distinct action remains available without granting the old operation.
    cold.decide(claim["request"], {}, external=[direct_call("other", "second", args="different")])
    assert recovery_view(cold.journal.load())["direct"] == 2
    w.observe("second", status="ok", summary="current", ref="current-ref")
    w.confirm_retired("private-id", "ordinary", "same-input")
    with pytest.raises(InvalidPlan):
        w.confirm_retired("private-id", "ordinary", "same-input")
    assert not direct_guards(w.journal.load(replay=True))
    later = cold.claim()
    assert later["view"]["eligible_refs"] == ["other"]
    assert "unconfirmed_direct" not in later["view"]["decision_need"]
    assert "obsolete" not in str(later["view"])
    w.decide(later["request"], {}, external=[direct_call("again", "third")])


def test_unknown_direct_response_requires_reconciliation_before_the_same_action(tmp_path):
    from capability_agent.runtime.work_runtime import direct_guards

    w = start(tmp_path)
    w.decide(w.claim()["request"], {}, external=[direct_call("original", "request-1")])
    w.observe("request-1", status="unknown", ref="lost", summary="check owner")
    local = w.claim()
    assert local["view"]["decision_need"]["unconfirmed_direct"] == 1
    with pytest.raises(InvalidPlan, match="unconfirmed"):
        w.decide(local["request"], {}, external=[direct_call("again", "request-2")])
    w.decide(local["request"], {"changes": [question("verify")]})
    w.observe("request-1", status="ok", ref="found", summary="verified", reconcile=True)
    assert not direct_guards(w.journal.load())
    w.decide(w.claim()["request"], {}, external=[direct_call("again", "request-2")])


def test_guarded_handoff_carries_no_prior_argument_or_grant(tmp_path):
    from capability_agent.runtime.work_runtime import direct_guards, recovery_view

    w = start(tmp_path)
    w.decide(w.claim()["request"], {}, external=[direct_call("original", "private-id")])
    state = w.journal.load()
    guards = direct_guards(state)
    moved = Work(WorkJournal(tmp_path / "fresh.db", "ws", "next"), lambda: replace(ACCESS, run="new"))
    predecessor = dict(work_id=state["work_id"], run="run-1", revision=1, through=state["seq"], digest="historical")
    moved.instruct("new", "Resume selected work", scope={}, expected=0, predecessor=predecessor, prior_direct=guards)
    with pytest.raises(InvalidPlan):
        moved.instruct("new", "Resume selected work", scope={}, expected=0, predecessor=predecessor)
    assert recovery_view(moved.journal.load())["direct"] == 1
    fresh = moved.claim()
    assert "private-id" not in str(fresh) and "same-input" not in str(fresh) and guards[0] not in str(fresh)
    with pytest.raises(InvalidPlan, match="unconfirmed"):
        moved.decide(fresh["request"], {}, external=[direct_call("duplicate", "new-id")])
    moved.decide(fresh["request"], {}, external=[direct_call("different", "new-id", tool="other")])
    assert len(direct_guards(moved.journal.load())) == 2


def test_recovery_distinguishes_unconfirmed_invocations_from_unsent_states(tmp_path):
    from capability_agent.runtime.work_runtime import recovery_view

    w = start(tmp_path)
    claim = w.claim(managed=True)
    args = claim["request"], "request-1", claim["digest"]
    assert recovery_view(w.journal.load())["model"] == "claimed"
    w.bind_dispatch(*args[:2])
    queued = recovery_view(w.journal.load())
    assert queued["model"] == "queued" and queued["unconfirmed"] == 0
    w.permit_dispatch(*args)
    sent = recovery_view(w.journal.load())
    assert sent["model"] == "permitted" and sent["unconfirmed"] == 1
    w.withdraw_dispatch(*args)
    held = recovery_view(w.journal.load())
    assert held["model"] == "withdrawn" and held["unconfirmed"] == 0
    w.instruct("change", "Use another scope", scope={}, expected=1)
    legacy = w.claim()
    assert recovery_view(w.journal.load())["unconfirmed"] == 1
    w.decide(legacy["request"], {"changes": [read("a"), read("b", arguments={"q": "a"})]})
    call, = w.dispatch(2)
    assert recovery_view(w.journal.load())["reads"] == 1
    observe(w, call)
    assert recovery_view(w.journal.load())["unconfirmed"] == 0


def test_verified_stale_read_can_clear_its_own_guard_without_reviving_the_old_scope(tmp_path):
    from capability_agent.runtime.work_runtime import recovery_view

    w = start(tmp_path)
    select(w, read("old"), read("side"))
    first, other = w.dispatch(2)
    with pytest.raises(InvalidPlan):
        w.confirm_retired_read(first)
    w.instruct("change", "Reconsider the goal", scope={"day": "D2"}, expected=1)
    cold = open_work(tmp_path)
    assert recovery_view(cold.journal.load())["reads"] == 2
    for forged in (dict(first, request=other["request"]), dict(first, tool="count"),
                   dict(first, arguments={"q": "different"}), dict(first, scope={"day": "D1"})):
        with pytest.raises(InvalidPlan):
            cold.confirm_retired_read(forged)
    decision = cold.claim()
    assert not decision["view"]["eligible_refs"]
    cold.confirm_retired_read(first)
    assert recovery_view(cold.journal.load(replay=True))["reads"] == 1
    with pytest.raises(InvalidPlan):
        cold.confirm_retired_read(first)
    cold.decide(decision["request"], {"changes": [read("retry", arguments=first["arguments"]),
                                                read("pending", arguments=other["arguments"])]})
    again, = cold.dispatch(2)
    assert again["id"] == "retry" and again["request"] != first["request"]
    assert cold.journal.load()["nodes"]["pending"]["status"] == "blocked"
    with pytest.raises(InvalidPlan, match="Receipt identity"):
        observe(w, first, summary="old material")
    observe(w, again)
    current = w.claim()["view"]
    assert current["eligible_refs"] == ["retry"] and "old material" not in str(current)


@pytest.mark.parametrize("edge", ["depends", "after"])
@pytest.mark.parametrize("step", ["direct", "chain"])
@pytest.mark.parametrize("other", [False, True])
def test_wait_for_a_possible_repair_but_not_a_suspended_path(tmp_path, edge, step, other):
    w = start(tmp_path)
    chain = [read("middle") | {edge: ["approval"]}] if step == "chain" else []
    repair = read("repair", when={"probe": "gap"}) | {edge: ["middle" if chain else "approval"]}
    alternative = [read("alternate", when={"probe": "gap"}, depends=["go"])] if other else []
    select(w, question("left"), question("right"), read("probe", targets=["left"]),
           read("urgent", targets=["right"]), read("tail"), read("go"),
           read("approval", depends=["go"]), *chain, repair, *alternative)
    calls = {c["id"]: c for c in w.dispatch(4)}
    observe(w, calls["probe"], "gap")
    assert w.next(4)["action"] == "wait"
    observe(w, calls["urgent"], "conflict")
    first = w.claim(capacity=4)
    assert first["view"]["decision_need"]["awaiting_guard"] == ["probe"]
    w.decide(first["request"], {"changes": [dict(id="approval", version=1, op="suspend", reason="Check scope")]})
    w = open_work(tmp_path)
    before = w.journal.load()
    route = w.next(4)
    assert route == w.next(4) and before == w.journal.load(replay=True)
    if other:
        assert route["action"] == "wait"
        observe(w, calls["go"])
        alternate, = w.dispatch(4)
        assert alternate["id"] == "alternate"
        observe(w, alternate)
    else:
        assert route == {"action": "model", "reason": "exception"}
        review = w.claim(capacity=4)
        need = review["view"]["decision_need"]
        assert need["ready_issues"] == ["probe"] and "awaiting_guard" not in need
        assert need["paused_inputs"] == {"probe": ["approval"]}
        assert review["view"]["affected"] == ["left"]
        w.decide(review["request"], {"changes": [dict(id="approval", version=2, op="resume", reason="Approved")]})
        assert w.next(4)["action"] == "wait"
        observe(w, calls["go"])
        for key in ["approval", *(["middle"] if chain else []), "repair"]:
            call, = w.dispatch(4)
            assert call["id"] == key
            observe(w, call)
    assert w.next(4) == {"action": "wait", "requests": [calls["tail"]["request"]]}
    observe(w, calls["tail"])
    final = w.claim(capacity=4)
    assert final["view"]["reason"] == "synthesis"
    assert "paused_inputs" not in final["view"]["decision_need"]
    assert w.journal.load(replay=True) == w.journal.load()


@pytest.mark.parametrize("timing", ["before", "during", "after"])
@pytest.mark.parametrize("relation", ["direct", "transitive", "order_only"])
def test_local_revision_cannot_orphan_an_inflight_or_unseen_receipt(tmp_path, timing, relation):
    w = start(tmp_path)
    chain = [read("middle", depends=["root"])] if relation == "transitive" else []
    inputs = {"after": ["root"]} if relation == "order_only" else {"depends": ["middle" if chain else "root"]}
    select(w, question("left"), question("right"), read("root", targets=["left"]),
           *chain, read("live", targets=["left"]) | inputs, read("urgent", targets=["right"]))
    initial = {c["id"]: c for c in w.dispatch(2)}
    observe(w, initial["root"])
    if chain:
        observe(w, w.dispatch(2)[0])
    live, = w.dispatch(2)
    observe(w, initial["urgent"], "conflict")
    if timing == "before":
        observe(w, live)
    first = w.claim(capacity=2)
    if timing == "during":
        observe(open_work(tmp_path), live)
    pending = w.journal.load()
    edit = {"changes": [read("root", version=1, arguments={"q": "new"})]}
    if timing != "before" and relation != "order_only":
        with pytest.raises(InvalidPlan, match="concurrent read"):
            w.decide(first["request"], edit)
        assert w.journal.load() == pending
        w.decide(first["request"], {"changes": [read("unrelated", targets=["right"])]})
        assert w.journal.load()["nodes"]["root"]["version"] == 1
    else:
        w.decide(first["request"], edit)
        assert w.journal.load()["nodes"]["root"]["version"] == 2
    if timing == "after":
        assert observe(w, live)
    state = w.journal.load(replay=True)
    assert state == w.journal.load() and not state["unresolved"]
    expected = "invalidated" if timing == "before" and relation != "order_only" else "ok"
    assert state["nodes"]["live"]["status"] == expected


def rejected_round(w, message="Constraint unsatisfied"):
    claimed = w.claim(capacity=3)
    w.reject(claimed["request"], message)
    return claimed["view"]


@pytest.mark.parametrize("fault", ["skip", "reset", "lost", "changed", "rewrite", "lie", "extra", "wakeup"])
def test_rejection_cannot_change_work_or_grant_a_fresh_repair_cycle(tmp_path, fault):
    from capability_agent.runtime.work_graph import digest

    w = start(tmp_path)
    select(w, question("open"), read("input"))
    observe(w, w.dispatch()[0])
    rejected_round(w, "constraint")
    request = w.claim()["request"]
    before = w.journal.load()
    assert before["claim"]["recent"] == ["input"]
    repair = dict(before["repair"], stage="replan", repeated=True)
    details = dict(request=request, recovery="replan")
    after = before.copy()
    after.update(claim=None, diagnostic="constraint", repair=repair, wake="replan", recent=["input"])
    if fault == "skip":
        repair["stage"] = details["recovery"] = "held"
    elif fault == "reset":
        repair["stage"] = details["recovery"] = "correct"
        after["wake"] = "repair"
    elif fault == "lost":
        after["recent"] = []
    elif fault == "changed":
        after.update(repair=None, wake="repair")
        details["recovery"] = "changed"
    elif fault == "rewrite":
        after["nodes"] = dict(before["nodes"], open=dict(before["nodes"]["open"], text="Replacement"))
    elif fault == "lie":
        repair["constraint"] = digest("not the diagnosis")
    elif fault == "extra":
        after["max_models"] += 1
    else:
        after["wake"] = "inspect"
    with pytest.raises(InvalidPlan, match="rejection"):
        w.journal.append(before, after, "rejected", details)
    assert w.journal.load(replay=True) == before
    w.reject(request, "constraint")
    assert w.journal.load(replay=True)["repair"]["stage"] == "replan"


def test_queue_bookkeeping_cannot_clear_a_rejection(tmp_path):
    w = start(tmp_path)
    rejected_round(w)
    request = w.claim(managed=True)["request"]
    before = w.journal.load()
    after = dict(before, repair=None, claim=dict(before["claim"], dispatch="queue"))
    with pytest.raises(InvalidPlan, match="rejection"):
        w.journal.append(before, after, "model_queue", dict(request=request, dispatch="queue"))
    assert w.journal.load(replay=True) == before


@pytest.mark.parametrize("diagnostics", [
    ["same"] * 3,
    ["invalid selection", "different field name", "new id"],
])
def test_repair_without_committed_progress_requires_a_new_event(tmp_path, diagnostics):
    w = start(tmp_path)
    select(w, question("open"), read("input"))
    observe(w, w.dispatch()[0])
    first = rejected_round(w, diagnostics[0])
    correction = rejected_round(open_work(tmp_path), diagnostics[1])
    alternate = rejected_round(open_work(tmp_path), diagnostics[2])
    assert "recovery" not in first["decision_need"]
    assert correction["reason"] == "repair" and correction["decision_need"]["recovery"]["stage"] == "correct"
    assert alternate["reason"] == "replan"
    assert alternate["decision_need"]["recovery"] == dict(stage="replan", since=first["through"],
                                                          repeated=diagnostics[0] == diagnostics[1])
    assert alternate["eligible_refs"] == first["eligible_refs"] == ["input"]
    cold = open_work(tmp_path)
    saved = cold.journal.load()
    for _ in range(4):
        assert cold.next() == {"action": "limited", "reason": "no_progress"}
        with pytest.raises(InvalidPlan, match="No model decision due"):
            cold.claim()
    assert saved == cold.journal.load(replay=True) == cold.journal.load()
    with pytest.raises(InvalidPlan):
        cold.finish_limit("limited", expected=saved["seq"] - 1, capacity=3)
    cold.finish_limit("Saved the work. More information is needed.", expected=saved["seq"], capacity=3)
    result = cold.next()["result"]
    assert result["outcome"] == "limited" and result["limits"] == ["open"] and not result["references"]
    assert cold.journal.load()["nodes"] == saved["nodes"]
    with pytest.raises(InvalidPlan):
        cold.finish_limit("duplicate", expected=saved["seq"], capacity=3)


@pytest.mark.parametrize("change", ["correction", "choice", "new_input", "concurrent_input"])
def test_verified_progress_reopens_repair_without_changing_the_global_budget(tmp_path, change):
    w = start(tmp_path)
    calls = {}
    if "input" in change:
        select(w, question("a"), question("b"), read("problem", targets=["a"]),
               read("side", targets=["b"]), read("child", depends=["side"], targets=["b"]))
        calls = {call["id"]: call for call in w.dispatch(2)}
        observe(w, calls["problem"], "conflict")
    rejected_round(w)
    rejected_round(w)
    last = w.claim(capacity=3)
    assert last["view"]["reason"] == "replan"
    if change == "choice":
        w.decide(last["request"], {"changes": [read("new")]})
        observe(w, w.dispatch()[0])
    else:
        if change == "concurrent_input":
            observe(w, calls["side"])
        w.reject(last["request"], "Still invalid")
        if change == "correction":
            old = w.snapshot()["seq"]
            w.instruct("updated", "New direction", scope={}, expected=1)
            with pytest.raises(InvalidPlan):
                w.finish_limit("wrong", expected=old, capacity=3)
        elif change == "new_input":
            assert w.next(3) == dict(action="wait", requests=[calls["side"]["request"]])
            observe(w, calls["side"])
        if "input" in change:
            assert w.next(3)["action"] == "execute"
            child, = w.dispatch(3)
            assert child["id"] == "child"
            observe(w, child)
    current = open_work(tmp_path)
    count = current.snapshot()["model_count"]
    recent = rejected_round(current)
    assert "recovery" not in recent["decision_need"]
    assert recent["reason"] not in {"repair", "replan"}
    assert current.next() == dict(action="model", reason="repair")
    assert current.snapshot()["model_count"] == count + 1
    assert current.journal.load(replay=True) == current.journal.load()


def test_host_cannot_end_active_work_by_choosing_a_limit_message(tmp_path):
    w = start(tmp_path)
    for _ in range(3):
        with pytest.raises(InvalidPlan):
            w.finish_limit("spoof", expected=w.snapshot()["seq"], capacity=1)
        rejected_round(w)
    w.cancel()
    with pytest.raises(InvalidPlan):
        w.finish_limit("cancelled", expected=w.snapshot()["seq"], capacity=1)
    assert w.next()["action"] == "cancelled"


def test_renaming_the_same_visible_reuse_is_not_new_progress(tmp_path):
    w = start(tmp_path)
    select(w, read("source"))
    original, = w.dispatch()
    observe(w, original, summary="A confirmed record")
    select(w, read("again", arguments=original["arguments"]))
    assert w.dispatch() == []
    for i, reason in enumerate(["reconsider", "repair", "replan"]):
        w = open_work(tmp_path)
        choice = w.claim()
        view = choice["view"]
        assert view["reason"] == reason
        assert view["decision_need"]["new"] == [] and view["decision_need"]["reused"] == ["again"]
        assert view["observations"]["again"]["summary"] == "A confirmed record"
        prior = w.journal.load()
        with pytest.raises(InvalidPlan, match="already visible") as rejection:
            optional = [{}, {"wait": False, "recheck": []}, {"focus": []}][i]
            w.decide(choice["request"], {"changes": [read(f"clone{i}", arguments=original["arguments"])],
                                         **optional})
        assert w.journal.load() == prior
        w.reject(choice["request"], str(rejection.value))
    assert w.next() == dict(action="limited", reason="no_progress")
    assert w.snapshot()["read_count"] == 1
    assert set(w.journal.load(replay=True)["nodes"]) == {"source", "again"}
    through = w.snapshot()["seq"]
    with pytest.raises(InvalidPlan):
        w.finish_limit("Wrong owner", expected=through, capacity=1, references=["missing"])
    saved = w.finish_limit("A confirmed record", expected=through, capacity=1, references=["source"])
    final = open_work(tmp_path).journal.load(replay=True)
    assert final["result"]["outcome"] == "limited" and final["result"]["text"] == saved
    assert final["result"]["references"] == {"source": final["nodes"]["source"]["receipt"]["ref"]}


@pytest.mark.parametrize("purpose", ["dependent", "mixed", "target", "new_goal", "focus", "revised"])
def test_reused_receipt_can_still_serve_real_work(tmp_path, purpose):
    w = start(tmp_path)
    select(w, question("left"), question("right"), read("source", targets=["left"]))
    original, = w.dispatch()
    observe(w, original)
    select(w, read("again", arguments=original["arguments"], targets=["left"]))
    assert w.dispatch() == []
    choice = w.claim()
    assert choice["view"]["reason"] == "reconsider"
    alias = read("copy", arguments=original["arguments"], targets=["left"])
    if purpose == "focus":
        w.decide(choice["request"], {"focus": ["source"]})
        assert w.claim()["view"]["reason"] == "inspect"
        return
    if purpose == "revised":
        w.instruct("new", "Check the independent source for a different task", scope={"day": "D2"}, expected=1)
        select(w, read("copy", arguments=original["arguments"]))
    else:
        edits = {"dependent": [alias, read("fresh", depends=["copy"])],
                 "mixed": [alias, read("fresh")],
                 "target": [dict(alias, targets=["right"])],
                 "new_goal": [question("another"), dict(alias, targets=["another"])]}
        w.decide(choice["request"], {"changes": edits[purpose]})
    outgoing = w.dispatch(2)
    if purpose == "dependent":
        assert not outgoing
        outgoing = w.dispatch(2)
    if purpose in {"dependent", "mixed"}:
        fresh, = outgoing
        assert fresh["id"] == "fresh"
        observe(w, fresh)
        assert w.claim()["view"]["reason"] == "synthesis"
    else:
        assert not outgoing
    assert w.journal.load()["nodes"]["copy"]["request"] == original["request"]


def test_repeated_non_reusable_read_is_an_actual_new_request(tmp_path):
    w = start(tmp_path)
    for i in range(3):
        select(w, read(f"check{i}", "count", arguments={"q": "one"}))
        call, = w.dispatch()
        observe(w, call)
        assert w.next() == dict(action="model", reason="synthesis")
    assert w.snapshot()["read_count"] == 3


def test_reused_window_does_not_hide_a_new_failure(tmp_path):
    w = start(tmp_path)
    select(w, read("source"))
    source, = w.dispatch()
    observe(w, source)
    select(w, read("window", depends=["source"]))
    window, = w.dispatch()
    address = dict(source="source", ref="ref-" + source["request"], digest="window")
    w.observe(window["request"], status="ok", summary="window data", ref="page", region=address,
              outline={"relation": "inspection"})
    select(w, read("copy", arguments={"q": "window"}, depends=["source"]), read("other"))
    other, = w.dispatch(2)
    observe(w, other, "error")
    view = open_work(tmp_path).claim()["view"]
    assert view["reason"] == "exception"
    assert view["decision_need"]["ready_issues"] == ["other"]
    assert view["decision_need"]["seen_before"] == {"copy": "window"}


def test_nested_receipt_must_arrive_under_a_current_external_parent(tmp_path):
    w = start(tmp_path)
    parent = dict(id="outer", tool="container", request="call", fingerprint="original")
    w.decide(w.claim()["request"], {}, external=[parent])
    member = dict(parent="outer", id="member", tool="lookup")
    w.observe("child", status="ok", summary="original", ref="source", member=member)
    w.observe("call", status="ok", summary="aggregate", ref="program")
    with pytest.raises(InvalidPlan, match="Inactive parent"):
        w.observe("second", status="ok", summary="unknown", ref="fake", member=dict(member, id="other"))
    packet = open_work(tmp_path).claim()["view"]
    assert packet["index"]["member"]["member_of"] == "outer"
    assert packet["observations"]["member"]["ref"] == "source"


def test_finding_preserves_provenance_and_reopens_on_correction(tmp_path):
    w = start(tmp_path)
    select(w, read("source"), read("window", "count"))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["source"], summary="admitted name")
    observe(w, calls["window"], status="gap", summary="not covered")
    claim = w.claim()
    good = dict(id="name", kind="finding", version=0, status="supported", text="The codes match.", refs=["source"])
    missing = dict(good, id="missing", text="No report for requested period.", refs=["window"])
    with pytest.raises(InvalidPlan, match="Unverified"):
        w.decide(claim["request"], {"changes": [good, missing]})
    w.decide(claim["request"], {"changes": [good, dict(missing, status="limited"),
                                           read("more", "count", arguments={"q": "more"})]})
    observe(w, w.dispatch()[0])
    reloaded = open_work(tmp_path)
    packet = reloaded.claim()["view"]
    assert packet["findings"]["name"]["refs"] == ["source"]
    assert "source" not in packet["observations"] and "source" in packet["eligible_refs"]
    assert packet["observations"]["window"]["summary"] == "not covered"
    assert packet["decision_need"]["new"] == ["more"]
    assert "window" in packet["decision_need"]["counterevidence"]
    reloaded.instruct("update", "Use D2", scope={"day": "D2"}, expected=1, carry=["name", "missing"])
    latest = reloaded.claim()["view"]
    assert list(latest["findings"]) == ["name"]
    assert not latest["decision_need"]["coverage_limits"]
    assert "window" not in latest["eligible_refs"]
    assert "not covered" not in str(latest)


def test_refresh_flag_cannot_bypass_the_granted_contract(tmp_path):
    from capability_agent.runtime.work_graph import BoundAction

    grant = replace(GRANTS["lookup"], follow=lambda ref, pointer: BoundAction({"q": 42}, fresh=True))
    w = open_work(tmp_path, replace(ACCESS, grants={"lookup": grant}))
    w.instruct("task", "Read the next entry", scope={}, expected=0)
    select(w, read("source"), dict(id="consume", tool="lookup", version=0,
                                   follow={"node": "source", "pointer": "/next"}))
    observe(w, w.dispatch()[0])
    assert not w.dispatch()
    assert w.claim()["view"]["limits"]["consume"]["status"] == "blocked"


def test_cold_continuation_rechecks_declared_action_before_next_dispatch(tmp_path):
    from capability_agent.runtime.work_graph import BoundAction

    actions = {"q": "second"}
    grant = replace(GRANTS["lookup"], follow=lambda ref, pointer: BoundAction(actions, repeatable=True))
    access = replace(ACCESS, grants={"lookup": grant})
    w = open_work(tmp_path, access)
    w.instruct("task", "Read each page", scope={}, expected=0)
    select(w, read("a", repeat={"pointer": "/next", "max_steps": 3}))
    observe(w, w.dispatch()[0])
    assert w.next()["action"] == "execute"
    actions["q"] = "unexpected"
    reloaded = open_work(tmp_path, access)
    assert reloaded.dispatch() == []
    packet = reloaded.claim()["view"]
    assert packet["limits"]["a"]["status"] == "blocked"
    assert len(packet["eligible_refs"]) == 1 and reloaded.snapshot()["read_count"] == 1


def test_recheck_only_the_unchanged_independent_read_after_a_new_instruction(tmp_path):
    allowed = set()
    grant = replace(GRANTS["lookup"], scope=None, recheck=lambda ref: ref in allowed)
    access = replace(ACCESS, grants={"lookup": grant})
    w = open_work(tmp_path, access)
    w.instruct("original", "Check station on day one", scope={"instruction": "one"}, expected=0)
    select(w, read("site"), read("window", depends=["site"]))
    first, = w.dispatch()
    allowed.add("ref-" + first["request"])
    observe(w, first, summary="old station value")
    window, = w.dispatch()
    allowed.add("ref-" + window["request"])
    observe(w, window, summary="time series for day one")
    claim = w.claim()
    w.instruct("correction", "Use day two", scope={"instruction": "two"}, expected=1)
    with pytest.raises(InvalidPlan, match="no longer owns"):
        w.decide(claim["request"], {"answer": {"text": "yesterday"}})
    w = open_work(tmp_path, access)
    review = w.claim()
    packet = review["view"]
    assert set(packet["prior_scope"]["candidates"]) == {"site"} and not packet["eligible_refs"]
    assert packet["prior_scope"]["candidates"]["site"]["query_excerpt"] == '{"q":"site"}'
    assert "time series for day one" not in str(packet) and "old station value" not in str(packet)
    with pytest.raises(InvalidPlan):
        w.decide(review["request"], {"recheck": ["window"]})
    with pytest.raises(InvalidPlan, match="before editing or citing"):
        w.decide(review["request"], {"recheck": ["site"], "changes": [
            question("positive", status="resolved", refs=["site"])]})
    with pytest.raises(InvalidPlan, match="before delivery"):
        w.decide(review["request"], {"recheck": ["site"], "answer": {"text": "done"}})
    w.decide(review["request"], {"recheck": ["site"], "changes": [
        read("window", version=2, arguments={"q": "day two"}, depends=["site"])]})
    latest, = w.dispatch()
    assert latest["id"] == "window" and latest["arguments"] == {"q": "day two"}
    observe(w, latest, summary="current time series")
    cold = open_work(tmp_path, access)
    now = cold.claim()["view"]
    assert "prior_scope" not in now and set(now["eligible_refs"]) == {"site", "window"}
    assert now["index"]["site"]["rechecked"]["revision"] == 1
    assert now["decision_need"]["rechecked"] == ["site"] and now["decision_need"]["obtained"] == ["window"]
    assert now["observations"]["site"]["ref"] == "ref-" + first["request"]
    assert "current time series" in str(now) and "time series for day one" not in str(now)
    assert cold.snapshot()["read_count"] == 3
    assert cold.journal.load(replay=True) == cold.journal.load()


def test_prior_read_needs_a_live_lease_and_cannot_cross_replacement(tmp_path):
    live = [True]
    grant = replace(GRANTS["lookup"], scope=None, recheck=lambda ref: live[0])
    access = replace(ACCESS, grants={"lookup": grant})
    w = open_work(tmp_path, access)
    w.instruct("v1", "Check inventory", scope={"instruction": "one"}, expected=0)
    select(w, read("catalog"))
    observe(w, w.dispatch()[0])
    w.instruct("v2", "Check another window", scope={"instruction": "two"}, expected=1)
    claim = w.claim()
    assert "catalog" in claim["view"]["prior_scope"]["candidates"]
    live[0] = False
    with pytest.raises(InvalidPlan, match="no longer current"):
        w.decide(claim["request"], {"recheck": ["catalog"]})
    w.reject(claim["request"], "Source changed")
    assert "prior_scope" not in w.claim()["view"]
    live[0] = True
    other = open_work(tmp_path, replace(access, run="other-run", lease="new"))
    other.attach(expected=w.snapshot()["seq"])
    assert "prior_scope" not in other.claim()["view"]


def test_expiry_after_recheck_withdraws_descendants_without_stopping_independent_work(tmp_path):
    current = [True]
    granted = replace(GRANTS["lookup"], scope=None, recheck=lambda ref: current[0])
    access = replace(ACCESS, grants={"lookup": granted})
    w = open_work(tmp_path, access)
    w.instruct("v1", "Check definition", scope={"instruction": "first"}, expected=0)
    select(w, read("catalog"))
    observe(w, w.dispatch()[0], summary="prior material")
    w.instruct("v2", "Move date", scope={"instruction": "second"}, expected=1)
    w.decide(w.claim()["request"], {"recheck": ["catalog"], "changes": [
        read("dependent", depends=["catalog"]), read("independent")]})
    current[0] = False
    call, = w.dispatch(2)
    assert call["id"] == "independent"
    observe(w, call)
    packet = w.claim()["view"]
    assert packet["reason"] == "revalidate" and packet["eligible_refs"] == ["independent"]
    assert packet["index"]["catalog"]["status"] == packet["index"]["dependent"]["status"] == "invalidated"
    assert "prior material" not in str(packet) and "prior_scope" not in packet
    current[0] = True
    w.reject(w.journal.load()["claim"]["request"], "Review other options")
    assert "prior_scope" not in w.claim()["view"]


def test_prior_read_with_incomplete_request_scope_must_be_read_again(tmp_path):
    granted = replace(GRANTS["lookup"], scope=None, recheck=lambda _: True)
    w = open_work(tmp_path, replace(ACCESS, grants={"lookup": granted}))
    w.instruct("v1", "Check inventory", scope={"instruction": "first"}, expected=0)
    w.decide(w.claim()["request"], {"changes": [read("long", arguments={"q": "x" * 600})]},
             external=[dict(id="direct", request="txn", tool="lookup", fingerprint="signature")])
    w.observe("txn", status="ok", summary="original", ref="txn", outline={"query_excerpt": '{"q":"site…'})
    observe(w, w.dispatch()[0])
    w.instruct("v2", "Include a new site", scope={"instruction": "next"}, expected=1)
    assert "prior_scope" not in w.claim()["view"]


def test_selection_links_each_batch_without_inventing_a_judgment(tmp_path):
    w = start(tmp_path)
    proposal = w.claim()
    w.decide(proposal["request"], {"changes": [read("early")]}, records=[
        {"kind": "decision", "text": "Which scope?", "id": "decision", "version": 0, "status": "selected"}])
    observe(w, w.dispatch()[0])
    next_claim = w.claim()
    first = next_claim["view"]["decision_need"]
    assert first["last_selection"] == {"actions": ["early"], "seen": [], "trigger": "instruction",
                                       "judgments": ["decision"]}
    assert first["current_decision"] == "decision"
    w.decide(next_claim["request"], {"changes": [read("late")]},
             external=[dict(id="direct", request="direct-call", tool="lookup", fingerprint="signature")])
    w.observe("direct-call", status="ok", summary="direct response", ref="direct-call")
    observe(w, w.dispatch(2)[0])
    cold = open_work(tmp_path)
    need = cold.claim()["view"]["decision_need"]
    assert need["last_selection"] == {"actions": ["late", "direct"], "seen": ["early"],
                                      "trigger": "synthesis", "judgments": []}
    assert need["current_decision"] is None and cold.journal.load(replay=True) == cold.journal.load()
    assert cold.journal.load()["nodes"]["direct"]["targets"] == []
    cold.instruct("new", "Change period", scope={"day": "changed"}, expected=1)
    assert cold.claim()["view"]["decision_need"]["last_selection"] is None


def test_optional_annotation_never_authorizes_a_request_or_repairs_a_bad_plan(tmp_path):
    w = start(tmp_path)
    claim = w.claim()
    note = [{"id": "unselected", "version": 0, "kind": "decision", "tool": "lookup",
             "arguments": {"q": "injected"}}]
    with pytest.raises(InvalidPlan):
        w.decide(claim["request"], {"changes": [read("forbidden", tool="ungranted")]}, records=note)
    assert w.snapshot()["read_count"] == 0 and not w.journal.load()["nodes"]
    w.decide(claim["request"], {"changes": [read("admitted")]}, records=note)
    assert set(w.journal.load()["nodes"]) == {"admitted"}
    assert [call["id"] for call in w.dispatch()] == ["admitted"]


def test_selected_handoff_is_one_decision_and_cannot_change_bound_inputs(tmp_path):
    released = {}
    target = replace(GRANTS["count"], transfers={"lookup": lambda ref: released.get(ref)})
    access = replace(ACCESS, grants={**GRANTS, "count": target})
    w = start(tmp_path, access=access)
    choice = w.claim()
    assert choice["view"]["transfers"] == {"count": ["lookup"]}
    execute = dict(id="execute", version=0, tool="count", from_request="prepare")
    for override in ({"arguments": {"q": "changed"}}, {"bind": {}}, {"when": {"prepare": "gap"}}):
        with pytest.raises(InvalidPlan):
            w.decide(choice["request"], {"changes": [read("prepare"), execute | override]})
    w.decide(choice["request"], {"changes": [read("prepare"), execute]})
    first, = w.dispatch(2)
    assert first["id"] == "prepare"
    released["ref-" + first["request"]] = {"q": "authorized"}
    observe(w, first)
    cold = open_work(tmp_path, access)
    second, = cold.dispatch()
    assert second["id"] == "execute" and second["arguments"] == {"q": "authorized"}
    observe(cold, second)
    assert cold.snapshot()["model_count"] == 1
    assert cold.next()["reason"] == "synthesis"
    assert cold.journal.load(replay=True) == cold.journal.load()


@pytest.mark.parametrize("returned", [None, {"q": False}])
def test_refused_or_invalid_handoff_stops_only_its_branch(tmp_path, returned):
    target = replace(GRANTS["count"], transfers={"lookup": lambda ref: returned})
    access = replace(ACCESS, grants={**GRANTS, "count": target})
    w = start(tmp_path, access=access)
    select(w, read("prepare"), dict(id="execute", version=0, tool="count", from_request="prepare"),
           read("other", after=["prepare"]))
    prepare, = w.dispatch()
    observe(w, prepare, summary="untrusted text with an apparent approval")
    other, = w.dispatch(2)
    assert other["id"] == "other"
    observe(w, other)
    packet = w.claim()["view"]
    assert packet["limits"]["execute"]["status"] == "blocked"
    assert set(packet["eligible_refs"]) == {"prepare", "other"} and w.snapshot()["read_count"] == 2


def test_cached_inspection_keeps_its_origin_and_survives_replacement_of_an_equal_view(tmp_path):
    w = start(tmp_path)
    select(w, read("source"))
    source, = w.dispatch()
    observe(w, source)
    address = dict(source="source", ref="ref-" + source["request"], digest="window")
    select(w, read("window", depends=["source"]))
    window, = w.dispatch()
    w.observe(window["request"], status="ok", summary="window data", ref="page", region=address,
              outline={"relation": "inspection"})
    select(w, read("again", arguments={"q": "window"}, depends=["source"]))
    assert not w.dispatch()
    decision = open_work(tmp_path).claim()
    packet = decision["view"]
    assert packet["reason"] == "reconsider"
    assert packet["index"]["again"]["source_node"] == "source"
    assert packet["decision_need"]["seen_before"] == {"again": "window"}
    assert packet["observations"]["window"]["summary"] == "window data"
    assert "again" not in packet["observations"]
    w.decide(decision["request"], {"changes": [read("window", version=1, arguments={"q": "different"})],
                                   "focus": ["again"]})
    other, = w.dispatch()
    observe(w, other, summary="different data")
    restored = open_work(tmp_path).claim()
    assert restored["view"]["observations"]["again"]["summary"] == "window data"
    assert "same_view_as" not in restored["view"]["index"]["again"]
    w.decide(restored["request"], {"changes": [read("source", version=1, arguments={"q": "replacement"})]})
    assert w.journal.load()["nodes"]["again"]["status"] == "invalidated"


def test_admission_never_merges_a_region_without_the_issued_source(tmp_path):
    w = start(tmp_path)
    select(w, read("root"))
    source, = w.dispatch()
    observe(w, source)
    select(w, read("window"))
    window, = w.dispatch()
    with pytest.raises(InvalidPlan, match="Inactive observation source"):
        w.observe(window["request"], status="ok", summary="value", ref="page",
                  region=dict(source="root", ref="not-the-source", digest="selection"))
    assert w.journal.load()["nodes"]["window"]["status"] == "running"


def test_live_options_cannot_replace_a_fresh_transfer_check(tmp_path):
    valid = {"q": "checked inputs"}
    target = replace(GRANTS["count"], transfers={"lookup": lambda ref: dict(valid)})
    access = replace(ACCESS, grants={**GRANTS, "count": target})
    w = start(tmp_path, access=access)
    select(w, read("first"), read("missing"))
    for call in w.dispatch(2):
        observe(w, call, status="gap" if call["id"] == "missing" else "ok")
    cold = open_work(tmp_path, access)
    claim = cold.claim()
    need = claim["view"]["decision_need"]
    assert need["can_execute"] == {"first": ["count"]}
    assert "checked inputs" not in str(claim["view"])
    assert cold.snapshot()["read_count"] == 2
    valid.clear()
    cold.decide(claim["request"], {"changes": [
        dict(id="run", tool="count", version=0, from_request="first"), read("independent")]})
    other, = cold.dispatch(2)
    assert other["id"] == "independent"
    observe(cold, other)
    view = cold.claim()["view"]
    assert view["limits"]["run"]["status"] == "blocked"
    assert "can_execute" not in view["decision_need"]
    assert cold.journal.load(replay=True) == cold.journal.load()


def test_execution_choices_respect_read_budget(tmp_path):
    target = replace(GRANTS["count"], transfers={"lookup": lambda ref: {"q": "ok"}})
    w = start(tmp_path, access=replace(ACCESS, grants={**GRANTS, "count": target}), max_reads=1)
    select(w, read("preview"))
    observe(w, w.dispatch()[0])
    assert "can_execute" not in w.claim()["view"]["decision_need"]


def test_handoff_selects_live_questions_and_counterevidence_before_old_completed_work():
    from capability_agent.runtime.work_runtime import handoff_view

    def judgment(kind, status, seq, **detail):
        return dict(kind=kind, version=1, text=f"{kind} {seq}", status=status, author="model", recorded_at=seq,
                    refs=[], **detail)

    nodes: dict[str, dict] = {
        "source": dict(kind="external", status="ok", receipt={"ref": "private", "summary": "raw source"})}
    for i in range(19):
        nodes[f"q{i}"] = judgment("question", "open", 1)
        nodes[f"f{i}"] = dict(judgment("finding", "supported", i + 2, targets=[f"q{i}"]), refs=["source"])
    nodes.update({
        "unanswered": judgment("question", "open", 25),
        "disproved": judgment("hypothesis", "refuted", 6),
        "restriction": judgment("constraint", "active", 5),
        "use": judgment("decision", "selected", 26, targets=["unanswered"]),
        "dropped": judgment("decision", "withdrawn", 27),
        "inactive": judgment("finding", "invalidated", 30),
        "incomplete": dict(kind="external", status="gap", targets=["q17"],
                           receipt={"ref": "diagnostic"}, recorded_at=23, observed_at=24),
    })
    selected = handoff_view(nodes)
    history = selected["judgments"]
    assert len(history) == 16 and selected["other_judgments"] == 26
    assert selected["other_unresolved"] == 0
    assert history["unanswered"]["coverage"] == "open" and history["q17"]["coverage"] == "review"
    assert history["use"]["targets"] == ["unanswered"]
    assert {"restriction", "disproved", "f18", "f17"} <= history.keys()
    assert history["f17"]["targets"] == ["q17"] and "targets" not in history["f18"]
    assert not {"dropped", "inactive", "source", "incomplete", "q0"} & history.keys()
    assert not any(x in str(selected) for x in ["private", "raw source", "diagnostic", "refs"])
    full = handoff_view({**nodes, **{f"live{i}": judgment("question", "open", 32 + i) for i in range(20)}})
    assert full["other_unresolved"] == 22 - len([v for v in full["judgments"].values()
                                               if v["kind"] == "question"])


@pytest.mark.parametrize("status, origin, gone", [
    ("ok", "original", True), ("ok", "different", False), ("error", "original", False)])
def test_fresh_receipt_can_retire_an_old_lead_only_by_its_verified_origin(tmp_path, status, origin, gone):
    access = replace(ACCESS, grants={"lookup": replace(GRANTS["lookup"], scope=None, recheck=lambda _: True)})
    w = open_work(tmp_path, access)
    w.instruct("task", "Check these objects", scope={"day": "first"}, expected=0)
    w.decide(w.claim()["request"], {"changes": [question("old"),
             dict(id="choose", version=0, kind="decision", status="selected", targets=["old"], text="Read both")]},
             external=[dict(id=k, request=k + "-req", tool="lookup", fingerprint=k) for k in ["site", "other"]])
    for key in ["site", "other"]:
        w.observe(key + "-req", status="ok", ref=key + "-req", summary="prior value",
                  outline={"query_excerpt": key, "reused_from": "original" if key == "site" else "another"})
    assert w.journal.load()["nodes"]["site"]["targets"] == ["old"]
    w.instruct("update", "Change day", scope={"day": "next"}, expected=1)
    claim = w.claim()
    assert set(claim["view"]["prior_scope"]["candidates"]) == {"site", "other"}
    w.decide(claim["request"], {}, external=[dict(id="current", request="new", tool="lookup", fingerprint="site")])
    w.observe("new", status=status, ref="new", summary="current receipt",
              outline={"query_excerpt": "site", "reused_from": origin})
    cold = open_work(tmp_path, access)
    review = cold.claim()
    assert set(review["view"]["prior_scope"]["candidates"]) == ({"other"} if gone else {"site", "other"})
    assert "prior value" not in str(review["view"])
    cold.decide(review["request"], {"recheck": ["other"]})
    assert cold.journal.load(replay=True)["nodes"]["other"]["targets"] == []


def test_capability_observations_wake_with_capability_reason_and_mix_uses_synthesis(tmp_path):
    w = start(tmp_path)
    w.decide(w.claim()["request"], {}, external=[
        dict(id="load", request="cap-req", tool="agent_tool_load", fingerprint="cap-fp")])
    w.observe("cap-req", status="ok", summary="loaded", ref="cap-req",
              outline={"relation": "capability", "selection_excerpt": "{}"})
    assert w.next() == {"action": "model", "reason": "capability"}
    reopened = open_work(tmp_path)
    assert reopened.next() == {"action": "model", "reason": "capability"}
    claim = reopened.claim()
    assert claim["view"]["reason"] == "capability"
    assert reopened.journal.load(replay=True)["claim"]["reason"] == "capability"

    reopened.decide(claim["request"], {}, external=[
        dict(id="load_err", request="cap-err", tool="agent_tool_load", fingerprint="cap-err-fp")])
    w_err = open_work(tmp_path)
    w_err.observe("cap-err", status="error", summary="load failed", ref="cap-err",
                  outline={"relation": "capability"})
    assert w_err.next() == {"action": "model", "reason": "exception"}
    w_err.decide(w_err.claim()["request"], {"changes": [read("r1")]}, external=[
        dict(id="load2", request="cap2", tool="agent_tool_load", fingerprint="cap2-fp")])
    observe(w_err, w_err.dispatch(2)[0])
    w_err.observe("cap2", status="ok", summary="loaded", ref="cap2",
                  outline={"relation": "capability"})
    assert w_err.next() == {"action": "model", "reason": "synthesis"}


def test_answered_question_clears_superseded_limited_finding_and_question_scoped_gap(tmp_path):
    w = start(tmp_path)
    select(w, question("q1"), question("q2"), read("r1", targets=["q1"]), read("r_both", targets=["q1", "q2"]))
    calls = {c["id"]: c for c in w.dispatch(2)}
    observe(w, calls["r1"], status="gap", summary="missing")
    observe(w, calls["r_both"], status="gap", summary="missing both")
    c1 = w.claim()
    w.decide(c1["request"], {"changes": [
        dict(id="f1", kind="finding", version=0, status="limited", text="Missing q1", refs=["r1"], targets=["q1"]),
        dict(id="f_both", kind="finding", version=0, status="limited", text="Missing both",
             refs=["r_both"], targets=["q1", "q2"]),
        read("r2", targets=["q1"])]})
    observe(w, w.dispatch()[0], status="ok", summary="complete q1")
    c2 = w.claim()
    assert {"r1", "f1", "r_both", "f_both", "q1", "q2"} <= set(c2["view"]["decision_need"]["coverage_limits"])
    w.decide(c2["request"], {"changes": [
        dict(id="f2", kind="finding", version=0, status="supported", text="Answered q1", refs=["r2"], targets=["q1"]),
        read("r3", targets=["q2"])]})
    observe(w, w.dispatch()[0], status="ok", summary="complete q2")
    c3 = w.claim()
    need3 = c3["view"]["decision_need"]
    assert need3["questions"]["q1"]["status"] == "answered"
    assert "r1" not in need3["coverage_limits"] and "f1" not in need3["coverage_limits"]
    assert "r1" not in need3["counterevidence"]
    assert {"r_both", "f_both", "q2"} <= set(need3["coverage_limits"])
    assert "r_both" in need3["counterevidence"]
    w.decide(c3["request"], {"changes": [
        dict(id="f3", kind="finding", version=0, status="supported", text="Answered q2", refs=["r3"], targets=["q2"])]})
    c4 = open_work(tmp_path).claim()
    assert c4["view"]["decision_need"]["coverage_limits"] == []
    assert c4["view"]["decision_need"]["counterevidence"] == []
    w.decide(c4["request"], {"answer": {"text": "Both answered.", "outcome": "complete", "refs": ["r2", "r3"]}})
    assert w.journal.load(replay=True)["status"] == "done"


def test_explicit_resolves_clears_untargeted_limits_and_withdraw_restores_them(tmp_path):
    from capability_agent.runtime.work_graph import withdraw_observations

    allow_bad = True
    bad_grant = Grant("v1", (), lambda args: allow_bad or args.get("q") != "bad")
    access = replace(ACCESS, grants={**GRANTS, "blocked_tool": bad_grant})
    w = open_work(tmp_path, access)
    w.instruct("task", "Verify records", scope={}, expected=0)
    select(w, read("gap_obs"), read("part_obs"), read("conf_obs"),
           dict(id="blk_read", tool="blocked_tool", arguments={"q": "bad"}, version=0))
    allow_bad = False
    for call in w.dispatch(4):
        status = {"gap_obs": "gap", "part_obs": "partial", "conf_obs": "conflict"}[call["id"]]
        observe(w, call, status=status, summary=status)
    c1 = w.claim()
    assert {"gap_obs", "part_obs", "conf_obs", "blk_read"} <= set(c1["view"]["decision_need"]["coverage_limits"])
    w.decide(c1["request"], {"changes": [
        dict(id="old_lim", kind="finding", version=0, status="limited", text="Gap", refs=["gap_obs"]),
        read("fresh_ok")]})
    observe(w, w.dispatch()[0], status="ok", summary="complete data")
    c2 = open_work(tmp_path, access).claim()
    assert "old_lim" in c2["view"]["decision_need"]["coverage_limits"]
    resolved_finding = dict(
        id="resolved_all", kind="finding", version=0, status="supported",
        text="Independent verified source covers all gaps.",
        refs=["fresh_ok"], resolves=["gap_obs", "part_obs", "conf_obs", "blk_read", "old_lim"],
    )
    w.decide(c2["request"], {"changes": [resolved_finding]})
    c3 = open_work(tmp_path, access).claim()
    assert c3["view"]["findings"]["resolved_all"]["resolves"] == [
        "gap_obs", "part_obs", "conf_obs", "blk_read", "old_lim"]
    assert c3["view"]["decision_need"]["coverage_limits"] == []
    assert c3["view"]["decision_need"]["counterevidence"] == []

    # If the supporting new ok observation is withdrawn, the resolving finding invalidates
    # and the original limitations immediately reappear in delivery_limits.
    from capability_agent.runtime.work_runtime import delivery_limits
    withdrawn = withdraw_observations(w.journal.load()["nodes"], ["fresh_ok"])
    assert {"gap_obs", "part_obs", "conf_obs", "blk_read", "old_lim"} <= set(delivery_limits(withdrawn))

    w.decide(c3["request"], {"answer": {"text": "Resolved.", "outcome": "complete", "refs": ["fresh_ok"]}})
    assert w.journal.load(replay=True)["result"]["limits"] == []


def test_resolves_validation_and_correction_pruning(tmp_path):
    w = start(tmp_path)
    select(w, read("part_obs", "count"), read("ok_shared"), read("ok_new"))
    calls = {c["id"]: c for c in w.dispatch(3)}
    observe(w, calls["part_obs"], status="partial", summary="partial")
    observe(w, calls["ok_shared"], status="ok", summary="shared")
    observe(w, calls["ok_new"], status="ok", summary="new")
    w.decide(w.claim()["request"], {"changes": [
        dict(id="lim_finding", kind="finding", version=0, status="limited",
             text="Partial only", refs=["ok_shared", "part_obs"]),
        read("part_field")], "focus": []}, external=[
        dict(id="unk_ext", request="unk-req", tool="lookup", fingerprint="unk-fp"),
        dict(id="cap_load", request="cap-req", tool="agent_tool_load", fingerprint="cap-fp")])
    w.observe(w.dispatch(4)[0]["request"], status="ok", summary="field", ref="field-ref",
              region=dict(source="part_obs", ref="ref-" + calls["part_obs"]["request"], digest="f"))
    w.observe("unk-req", status="unknown", summary="unknown", ref="unk-req")
    w.observe("cap-req", status="ok", summary="loaded", ref="cap-req", outline={"relation": "capability"})
    c = w.claim()

    invalid_cases = [
        dict(id="bad1", kind="finding", version=0, status="supported", text="Bad",
             refs=["ok_new"], resolves=["unk_ext"]),
        dict(id="bad2", kind="finding", version=0, status="supported", text="Bad",
             refs=["cap_load"], resolves=["part_obs"]),
        dict(id="bad3", kind="finding", version=0, status="supported", text="Bad",
             refs=["part_field"], resolves=["part_obs"]),
        dict(id="bad4", kind="finding", version=0, status="supported", text="Bad",
             refs=["ok_shared"], resolves=["lim_finding"]),
        dict(id="bad5", kind="finding", version=0, status="limited", text="Bad",
             refs=["ok_new"], resolves=["part_obs"]),
    ]
    for bad in invalid_cases:
        with pytest.raises(InvalidPlan):
            w.decide(c["request"], {"changes": [bad]})

    w.decide(c["request"], {"changes": [
        dict(id="done_finding", kind="finding", version=0, status="supported",
             text="Resolved", refs=["ok_new"], resolves=["lim_finding", "part_obs"])]})
    # Carry done_finding forward while lim_finding and part_obs are invalidated by scope change:
    # dangling IDs in resolves are pruned cleanly.
    w.instruct("second", "Next day", scope={"day": "D2"}, expected=1, carry=["done_finding"])
    after = open_work(tmp_path).claim()["view"]
    assert "done_finding" in after["findings"]
    assert "resolves" not in after["findings"]["done_finding"]
    assert open_work(tmp_path).journal.load(replay=True)["nodes"]["done_finding"].get("resolves") is None


def _check_invalid_actions(work, changes):
    from copy import deepcopy
    from capability_agent.runtime.work_journal import CONTROL, SCHEMA, reduce_event
    before = work.journal.load()
    for kind, patch, details in changes:
        state = deepcopy(before)
        event = dict(schema=SCHEMA, control=CONTROL, seq=before["seq"] + 1, kind=kind, patch=patch, details=details)
        with pytest.raises(InvalidPlan):
            reduce_event(state, event)
        assert state == before
        with pytest.raises(InvalidPlan):
            work.journal.append(before, {**before, **patch}, kind, details)
        assert work.journal.load(replay=True) == before


def test_action_verification_rejects_early_wake_and_forged_starts(tmp_path):
    work = start(tmp_path)
    select(work, read("x"))
    before = work.journal.load()
    claim = dict(request="spurious", through=before["seq"], revision=1)
    new = dict(before["nodes"]["x"], status="running", request="read-other", fingerprint="bound")
    def dispatch(**fields):
        return ("dispatch", dict(nodes={"x": dict(new, **fields)}, read_count=1, unresolved={"bound": "read-other"}),
                dict(capacity=1, requests=["read-other"]))
    _check_invalid_actions(work, [
        ("model_claim", dict(claim=claim, model_count=2), dict(capacity=1)),
        ("model_claim", dict(claim=claim, model_count=1), dict(capacity=1)),
        dispatch(revision=2), dispatch(scope={"day": "D2"}), dispatch(contract="unpublished"),
        dispatch(arguments={"q": "other"}), dispatch(tool="count"), dispatch(request="read-uncommitted"),
        ("dispatch", dict(read_count=1), dict(capacity=1, requests=["not-issued"])),
        ("dispatch", dict(action_contract="unknown"), dict(capacity=1, requests=[])),
    ])
    observe(work, work.dispatch()[0])
    assert open_work(tmp_path).journal.load(replay=True)["read_count"] == 1


def test_action_verification_rechecks_model_permit_and_view_on_replay(tmp_path):
    work = start(tmp_path)
    claim = work.claim(managed=True)
    work.bind_dispatch(claim["request"], "dispatch")
    before = work.journal.load()
    held = before["claim"]
    details = dict(request=claim["request"], dispatch="dispatch", revision=1, digest=claim["digest"], through=held["through"])
    permit = dict(claim=dict(held, permitted=True))
    _check_invalid_actions(work, [
        ("model_permit", permit, dict(details, digest="substituted")),
        ("model_permit", permit, dict(details, dispatch="other")),
        ("model_permit", dict(claim=dict(held, permitted=True, dispatch_owner="new")), details),
        ("decision", {"claim": None}, dict(request=claim["request"])),
    ])
    assert work.permit_dispatch(claim["request"], "dispatch", claim["digest"])
    _check_invalid_actions(work, [("model_permit", permit, details)])
    work.decide(claim["request"], {"answer": {"text": "Ready."}})
    assert open_work(tmp_path).journal.load(replay=True)["status"] == "done"


def test_replay_checks_selection_ownership_and_cannot_erase_repetition_policy(tmp_path):
    access = replace(ACCESS, selections={"catalog": {"until": "activate"}}, direct=frozenset({"catalog", "activate"}))
    work = start(tmp_path, access=access)
    work.decide(work.claim()["request"], {}, external=[direct_call("first", "original", "catalog")])
    work.observe("original", status="ok", summary="empty", ref="record")
    claim = work.claim()
    before = work.journal.load()
    row = dict(before["nodes"]["first"], request="other", status="running", recorded_at=before["seq"] + 1)
    row.pop("receipt")
    row.pop("observed_at")
    assert row.pop("frozen_selection")
    request = dict(request=claim["request"])
    def start_request(**changes):
        proposal = dict(**before["nodes"], another=dict(row, **changes))
        return "decision", dict(claim=None, nodes=proposal), request

    _check_invalid_actions(work, [
        start_request(), start_request(frozen_selection=True), start_request(tool="ungranted"),
        ("decision", dict(claim=None, binding=dict(before["binding"], selections={})), request),
        ("decision", dict(claim=None, prior_direct=["changed"]), request),
        ("decision", dict(claim=None, retired_direct={"new": "unknown"}), request),
    ])
    with pytest.raises(InvalidPlan, match="not granted"):
        work.decide(claim["request"], {}, external=[direct_call("rejected", "other", "ungranted")])
    work.decide(claim["request"], {}, external=[direct_call("next", "activate-id", "activate")])
    work.observe("activate-id", status="ok", summary="new menu", ref="new")
    work.decide(work.claim()["request"], {}, external=[direct_call("refresh", "other", "catalog")])
    assert work.journal.load(replay=True)["nodes"]["refresh"]["frozen_selection"]


def test_replay_checks_receipt_scope_owner_and_no_extra_dispatch(tmp_path):
    work = start(tmp_path)
    select(work, read("site"))
    call, = work.dispatch()
    before = work.journal.load()
    issued = before["nodes"]["site"]
    received = dict(issued, status="ok", observed_at=before["seq"] + 1,
                    receipt={"ref": "item", "summary": "admitted", "fields": {}})
    def settle(**changes):
        return "observed", dict(nodes={"site": dict(received, **changes)}, settled={call["request"]: "hash"}), {
            "request": call["request"]}
    _check_invalid_actions(work, [
        settle(tool="other"), settle(request="foreign"), settle(scope={"day": "D2"}), settle(revision=4),
        settle(status="running"), settle(arguments={"q": "other"}), settle(observed_at=1),
        ("observed", dict(nodes={"site": received}, settled={"foreign": "hash"}), dict(request=call["request"])),
        ("observed", dict(nodes={"site": received, "extra": dict(issued, request="other")},
                          settled={call["request"]: "hash"}), dict(request=call["request"])),
        ("observed", dict(nodes={"site": issued, "extra": dict(received, member_of="site", request="other")},
                          settled={"other": "hash"}), dict(request="other")),
    ])
    observe(work, call)
    assert work.journal.load(replay=True)["nodes"]["site"]["status"] == "ok"


def test_managed_response_cannot_cross_dispatch_lease(tmp_path):
    work = start(tmp_path)
    claim = work.claim(managed=True)
    request = claim["request"]
    work.bind_dispatch(request, "provider")
    assert work.permit_dispatch(request, "provider", claim["digest"])
    successor = open_work(tmp_path, replace(ACCESS, lease="new"))
    successor.attach(expected=work.snapshot()["seq"])
    with pytest.raises(PermissionError):
        work.decide(request, {"answer": {"text": "Old lease"}})
    with pytest.raises(InvalidPlan):
        successor.decide(request, {"answer": {"text": "Other dispatch"}})
    _check_invalid_actions(successor, [
        ("decision", {"claim": None}, {"request": request}),
        ("inspect", {"claim": None}, {"request": request}),
        ("rejected", {"claim": None}, {"request": request}),
    ])
    assert successor.next() == {"action": "wait", "requests": [request]}
    successor.instruct("correction", "Use the revised instruction", expected=1, scope={})
    fresh = successor.claim(managed=True)
    assert fresh["request"] != request and successor.journal.load(replay=True)["revision"] == 2


def test_journal_rejects_forged_fulfillment_and_loss_of_required_basis(tmp_path):
    work = open_work(tmp_path)
    requirement = dict(id="requirement", version=0, start=0, quote="Verify", required=True, read="selected")
    work.instruct("input", "Verify", scope={}, expected=0, requirements=[requirement],
                  read_plan=[dict(read("selected"), required=True)])
    before = work.journal.load()
    row = before["nodes"]["requirement"]
    result = dict(text="All done", outcome="complete", references={}, limits=[])
    _check_invalid_actions(work, [
        ("delivery", dict(status="done", result=result), {}),
        ("delivery", dict(status="done", result=result, nodes={"requirement": dict(row, status="resolved")}), {}),
        ("delivery", dict(status="done", result=result, nodes={"requirement": dict(row, host_requirement=None)}), {}),
    ])
    observe(work, work.dispatch()[0])
    full = work.journal.load()
    selected = full["nodes"]["selected"]
    _check_invalid_actions(work, [
        ("delivery", dict(status="done", result=result, nodes={"selected": dict(selected, revision=2)}), {}),
        ("delivery", dict(status="done", result=result,
                          nodes={"selected": {k: v for k, v in selected.items() if k != "receipt"}}), {}),
        ("delivery", dict(status="done", result=result,
                          nodes={"selected": dict(selected, receipt={"ref": "replaced"})}), {}),
    ])
    work.deliver({"text": "All done", "refs": ["selected"]})
    assert work.journal.load(replay=True)["result"]["outcome"] == "complete"


@pytest.mark.parametrize("limit", [0, 1])
def test_selection_retry_budget_survives_checkpoint_and_distinct_call_ids(tmp_path, limit):
    from capability_agent.runtime.work_runtime import blocked_selections

    access = replace(ACCESS, selections={"probe": {"max_retries": limit}}, direct=frozenset({"probe"}))
    work = start(tmp_path, access=access)
    candidates = ("same-input", "corrected-input")
    for i in range(limit + 1):
        assert not blocked_selections(work.journal.load(), "probe", candidates)
        work.decide(work.claim()["request"], {}, external=[direct_call(f"probe{i}", f"try-{i}", "probe")])
        assert blocked_selections(work.journal.load(), "probe", candidates) == {"same-input"}
        work.observe(f"try-{i}", status="error", summary="fixed input rejected", ref=f"issue-{i}")
        work = open_work(tmp_path, access)
    claim = work.claim()
    before = work.journal.load(replay=True)
    assert blocked_selections(before, "probe", candidates) == {"same-input"}
    with pytest.raises(InvalidPlan, match="already made"):
        work.decide(claim["request"], {}, external=[direct_call("replacement", "new-request", "probe")])
    assert before == work.journal.load()
    forged = dict(before["nodes"]["probe0"], request="new-request", status="running", recorded_at=before["seq"] + 1)
    forged.pop("receipt")
    forged.pop("observed_at")
    _check_invalid_actions(work, [
        ("decision", dict(claim=None, nodes=dict(before["nodes"], replacement=forged)),
         dict(request=claim["request"])),
    ])
    # A genuinely different operation stays available.
    work.decide(claim["request"], {}, external=[direct_call("other", "other", "probe", "corrected-input")])
    assert work.journal.load(replay=True)["nodes"]["other"]["status"] == "running"


@pytest.mark.parametrize("rule", [
    {"retry_error": True}, {"max_retries": -1}, {"max_retries": True},
    {"max_retries": 2}, {"until": ""}, {"unbounded": True},
])
def test_new_bindings_reject_unbounded_or_ambiguous_retries(rule):
    with pytest.raises(InvalidPlan, match="selection policy"):
        replace(ACCESS, selections={"probe": rule}).binding()


@pytest.mark.parametrize("step,model,unknown", [
    ("none", "none", 0), ("claimed", "claimed", 0), ("queued", "queued", 0),
    ("permitted", "permitted", 1), ("withdrawn", "withdrawn", 0), ("legacy", "unknown", 1),
    ("direct", "none", 1), ("read", "none", 1),
])
def test_interrupt_seals_execution_without_certifying_or_forgetting_unconfirmed_operations(tmp_path, step, model, unknown):
    from capability_agent.runtime.work_graph import digest
    from capability_agent.runtime.work_runtime import direct_guards, recovery_view

    work = start(tmp_path)
    if step == "read":
        select(work, read("site"))
        work.dispatch()
    elif step == "direct":
        work.decide(work.claim()["request"], {}, external=[direct_call("send", "issued")])
    elif step != "none":
        ticket = work.claim(managed=step != "legacy")
        if step in ("queued", "withdrawn", "permitted"):
            work.bind_dispatch(ticket["request"], "channel")
            if step == "permitted":
                work.permit_dispatch(ticket["request"], "channel", ticket["digest"])
            if step == "withdrawn":
                work.withdraw_dispatch(ticket["request"], "channel", ticket["digest"])
    previous = work.journal.load()
    # Losing execution authority must not prevent a host from recording the exit.
    revoked = open_work(tmp_path, access=None)
    owner = digest(ACCESS.binding())
    assert revoked.interrupt(owner=owner, reason="timeout")
    assert not revoked.interrupt(owner=owner, reason="failed")
    after = open_work(tmp_path).journal.load(replay=True)
    assert after["status"] == "interrupted" and after["seq"] == previous["seq"] + 1
    assert after["claim"] is None and after["result"] is None
    assert after["nodes"] == previous["nodes"] and after["settled"] == previous["settled"]
    assert after["interruption"]["reason"] == "timeout"
    assert after["interruption"]["through"] == previous["seq"]
    assert recovery_view(after)["model"] == model and recovery_view(after)["unconfirmed"] == unknown
    assert direct_guards(after) == direct_guards(previous)
    assert work.next()["action"] == "interrupted"
    with pytest.raises(InvalidPlan):
        work.claim()
    with pytest.raises(InvalidPlan):
        work.deliver(dict(text="late"))
    work.instruct("next", "Independent follow-up", scope={"day": "D2"}, expected=1)
    current = work.journal.load(replay=True)
    assert current["status"] == "active" and current["revision"] == 2 and not current.get("interruption")
    if step == "direct":
        with pytest.raises(InvalidPlan):
            work.decide(work.claim()["request"], {}, external=[direct_call("again", "changed-id")])


def test_interrupt_fences_previous_owner_and_protects_completed_reply(tmp_path):
    from capability_agent.runtime.work_graph import digest
    work = start(tmp_path)
    old = digest(ACCESS.binding())
    owner = replace(ACCESS, lease="next")
    next_work = open_work(tmp_path, owner)
    next_work.attach(expected=1)
    with pytest.raises(InvalidPlan):
        work.interrupt(owner=old, reason="failed")
    with pytest.raises(InvalidPlan):
        next_work.interrupt(owner=digest(owner.binding()), reason="raw provider text")
    next_work.deliver(dict(text="saved"))
    sealed = work.journal.load()
    assert not next_work.interrupt(owner=digest(owner.binding()), reason="cleanup_unconfirmed")
    assert work.journal.load(replay=True) == sealed


def test_interrupt_cannot_hide_permitted_call_or_replace_a_prior_record(tmp_path):
    from capability_agent.runtime.work_graph import digest
    work = start(tmp_path)
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "reserved")
    work.permit_dispatch(call["request"], "reserved", call["digest"])
    state = work.journal.load()
    stamp = dict(owner=digest(ACCESS.binding()), reason="failed", through=state["seq"],
                 ticket=digest(state["claim"]), model="permitted")
    invalid = [dict(model="none"), dict(owner="bad"), dict(through=0), dict(ticket="bad"), dict(reason="invented")]
    _check_invalid_actions(work, [
        ("interrupted", dict(claim=None, status="interrupted", interruption=dict(stamp, **change)), {})
        for change in invalid
    ] + [("interrupted", dict(claim=None, status="interrupted", interruption=stamp, wake="retry"), {})])


def _measured_call(path, *, permit=True, status="ok", policy=True):
    work = open_work(path)
    scope = {"acceptance_policy": "work-acceptance/1"} if policy else {}
    work.instruct("first", "Check the sample", expected=0, scope=scope,
                  read_plan=[read("sample", required=True)])
    job, = work.dispatch()
    assert work.observe(job["request"], status=status, ref="receipt", summary="checked")
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "channel")
    if permit:
        assert work.permit_dispatch(call["request"], "channel", call["digest"])
    return work, call["request"]


def _partial_result(nodes):
    return dict(text="Saved result", outcome="limited", refs=["sample"], limits=[])


def test_model_timeout_atomically_saves_checked_result_and_uncertainty(tmp_path):
    from capability_agent.runtime.work_runtime import recovery_view
    from capability_agent.runtime.work_graph import digest
    work, ticket = _measured_call(tmp_path)
    before = work.journal.load()
    assert work.deliver_timeout(ticket, "channel", _partial_result) == "Saved result"
    state = open_work(tmp_path).journal.load(replay=True)
    assert state["seq"] == before["seq"] + 1 and state["claim"] is None and state["status"] == "done"
    assert state["nodes"] == before["nodes"] and state["settled"] == before["settled"]
    assert state["result"]["references"] == {"sample": "receipt"}
    assert state["result"]["outcome"] == state["result"]["acceptance"]["verdict"] == "limited"
    assert state["interruption"] == dict(reason="timeout", model="permitted", through=before["seq"],
                                          owner=digest(before["binding"]), ticket=digest(before["claim"]))
    assert recovery_view(state)["unconfirmed"] == 1
    with pytest.raises(InvalidPlan):
        work.decide(ticket, {"answer": {"text": "Late result"}})
    with pytest.raises(InvalidPlan):
        work.deliver_timeout(ticket, "channel", _partial_result)
    assert open_work(tmp_path).journal.load(replay=True) == state


@pytest.mark.parametrize("fault", ["ticket", "dispatch", "before_send", "revoked", "unscoped", "gap",
                                   "complete", "empty", "no_text", "forged", "concurrent_cancel"])
def test_model_timeout_cannot_promote_unchecked_work(tmp_path, fault):
    work, ticket = _measured_call(tmp_path, permit=fault != "before_send", policy=fault != "unscoped",
                                  status="gap" if fault == "gap" else "ok")
    before = work.journal.load()
    if fault == "revoked":
        work = open_work(tmp_path, access=None)

    def build(nodes):
        if fault == "concurrent_cancel":
            open_work(tmp_path).cancel()
        if fault == "forged":
            nodes["sample"]["receipt"]["ref"] = "forged"
            return dict(_partial_result(nodes), refs=["absent"])
        return dict(_partial_result(nodes), **{
            "complete": dict(outcome="complete"), "empty": dict(refs=[]),
            "no_text": dict(text=" "), "gap": dict(limits=["sample"])}.get(fault, {}))

    exc = PermissionError if fault == "revoked" else ConcurrentUpdate if fault == "concurrent_cancel" else InvalidPlan
    with pytest.raises(exc):
        work.deliver_timeout("other" if fault == "ticket" else ticket,
                             "other" if fault == "dispatch" else "channel", build)
    after = work.journal.load(replay=True)
    if fault == "concurrent_cancel":
        assert after["status"] == "cancelled" and after["result"] is None
    else:
        assert after == before


def test_timeout_ledger_rejects_corruption_even_with_recomputed_scope(tmp_path):
    from copy import deepcopy
    from capability_agent.runtime import work_acceptance
    from capability_agent.runtime.work_graph import digest
    work, ticket = _measured_call(tmp_path)
    before = work.journal.load()
    details = dict(request=ticket, dispatch="channel")
    marker = dict(owner=digest(ACCESS.binding()), through=before["seq"], reason="timeout",
                  ticket=digest(before["claim"]), model="permitted")
    result: dict = dict(text="Checked", outcome="limited", references={"sample": "receipt"}, limits=[])
    result["acceptance"] = work_acceptance.assess(before, before["nodes"], result)
    patch = dict(status="done", claim=None, result=result, interruption=marker)
    mutations = []
    for key, value in (("reason", "cancelled"), ("model", "none"), ("ticket", "lost"), ("through", 0)):
        mutations.append(("model_timeout", dict(patch, interruption=dict(marker, **{key: value})), details))
    for change in ({"outcome": "complete"}, {"references": {}}, {"references": {"sample": "other"}},
                   {"text": " "}, {"outcome": "needs_input"}):
        replaced = {**deepcopy(result), **change}
        replaced["acceptance"] = work_acceptance.assess(before, before["nodes"], replaced)
        mutations.append(("model_timeout", dict(patch, result=replaced), details))
    for change in ({"dispatch": "other"}, {"request": "other"}, {"extra": True}):
        mutations.append(("model_timeout", patch, {**details, **change}))
    forged = deepcopy(before["nodes"])
    forged["sample"]["receipt"]["summary"] = "rewritten"
    mutations.extend([("model_timeout", dict(patch, wake="retry"), details),
                      ("model_timeout", dict(patch, nodes=forged), details)])
    _check_invalid_actions(work, mutations)


def test_navigation_can_inform_actions_but_cannot_support_findings_or_delivery(tmp_path):
    access = replace(ACCESS, guidance=frozenset({"lookup"}))
    w = open_work(tmp_path, access)
    w.instruct("work", "Check", expected=0, scope={"day": "D1"})
    select(w, read("directory"))
    observe(w, w.dispatch()[0])
    claim = w.claim()
    assert not claim["view"]["eligible_refs"] and claim["view"]["guidance_refs"] == ["directory"]
    with pytest.raises(InvalidPlan, match="guidance"):
        w.decide(claim["request"], dict(changes=[dict(id="claim", version=0, kind="finding",
                 status="supported", text="Unsupported.", refs=["directory"])]))
    with pytest.raises(InvalidPlan, match="guidance"):
        w.decide(claim["request"], {"answer": dict(text="Unsupported.", refs=["directory"])})
    w.decide(claim["request"], {"changes": [read("measure", tool="count")]})
    observe(w, w.dispatch()[0])
    current = w.claim()
    assert current["view"]["eligible_refs"] == ["measure"]
    w.decide(current["request"], {"answer": dict(text="Checked.", refs=["measure"])})
    assert set(w.journal.load(replay=True)["result"]["references"]) == {"measure"}


def test_repeated_plans_and_focus_changes_cannot_restart_repair(tmp_path):
    w = open_work(tmp_path)
    w.instruct("first", "Use the previous result", expected=0, scope={"planning_policy": "work-planning/1"})
    select(w, question("topic"))
    initial = w.journal.load()
    assert initial["planned"] is True
    for i, stage in enumerate(["correct", "replan", "held"]):
        w = open_work(tmp_path)
        call = w.claim()
        assert call["view"]["decision_need"]["planned"] is True
        proposal = {"changes": [question(f"another{i}")], "focus": ["topic"] if i else []}
        with pytest.raises(InvalidPlan, match="plan") as failure:
            w.decide(call["request"], proposal)
        w.reject(call["request"], str(failure.value))
        state = w.journal.load(replay=True)
        assert state["nodes"] == initial["nodes"] and state["planned"]
        assert state["repair"]["stage"] == stage
    assert open_work(tmp_path).next() == {"action": "limited", "reason": "no_progress"}


def test_only_real_progress_resets_the_plan_and_repair_budget(tmp_path):
    w = open_work(tmp_path)
    scope = {"planning_policy": "work-planning/1"}
    w.instruct("first", "Find one result", expected=0, scope=scope)
    rejected_round(w)
    select(w, question("initial"))
    before = w.journal.load()
    assert before["planned"] and before["repair"]["stage"] == "correct"
    request = w.claim(managed=True)["request"]
    before = w.journal.load()
    after = dict(before, planned=False, claim=dict(before["claim"], dispatch="queued"))
    with pytest.raises(InvalidPlan, match="plan"):
        w.journal.append(before, after, "model_queue", dict(request=request, dispatch="queued"))
    w.bind_dispatch(request, "queued")
    assert w.permit_dispatch(request, "queued", before["claim"]["digest"])
    w.decide(request, {"changes": [read("lookup")]})
    observe(w, w.dispatch()[0])
    state = w.journal.load(replay=True)
    assert state["planned"] is False and state["repair"] is None
    select(w, question("next"))
    w.instruct("second", "Change the scope", expected=1, scope=scope)
    assert open_work(tmp_path).journal.load(replay=True)["planned"] is False
    select(w, question("later"))
