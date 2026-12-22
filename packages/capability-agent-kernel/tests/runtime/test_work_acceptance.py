"""Cross-check delivery, journal replay and the formal scope boundary."""

from copy import deepcopy
from itertools import product

import pytest

from capability_agent.runtime.work_acceptance import POLICY, reach, verify_counts
from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work

TEXT = "🧭查数据，给出方案"
SCOPE = {"acceptance_policy": POLICY}
ACCESS = Access("session", "run", "owner", "grant", "revision", {"fetch": Grant("v1", (), lambda x: not x)})


def opened(root, spans, *, hard=True, status="ok"):
    work = Work(WorkJournal(root / "events.sqlite3", "workspace", "work", checkpoint_every=2), lambda: ACCESS)
    plan = [dict(id="source", tool="fetch", version=0, arguments={}, required=hard)] if spans else []
    inputs = [dict(id=f"need{i}", version=0, required=hard, read="source", start=lo, quote=TEXT[lo:hi])
              for i, (lo, hi) in enumerate(spans)]
    work.instruct("initial", TEXT, scope=SCOPE, expected=0, requirements=inputs, read_plan=plan)
    if plan:
        call, = work.dispatch()
        assert work.observe(call["request"], status=status, ref="receipt", summary="Checked.")
    return work


@pytest.mark.parametrize("spans,hard,cite,covered,verdict", [
    ([], True, False, False, "reported"),
    ([(0, 4)], True, True, False, "reported"),
    ([(0, 4), (5, len(TEXT))], True, True, False, "reported"),
    ([(0, len(TEXT))], False, True, False, "reported"),
    ([(0, len(TEXT))], True, False, True, "reported"),
    ([(0, len(TEXT))], True, True, True, "complete"),
    ([(3, len(TEXT)), (0, 5)], True, True, True, "complete"),
    ([(0, 4), (4, len(TEXT))], True, True, True, "complete"),
])
def test_acceptance_counts_only_current_explicit_cited_obligations(tmp_path, spans, hard, cite, covered, verdict):
    work = opened(tmp_path, spans, hard=hard)
    work.deliver(dict(text="Answer", refs=["source"] if cite else []))
    state = work.journal.load()
    assert state == work.journal.load(replay=True)
    assert state["result"]["outcome"] == "complete"
    expected = len(spans) if hard else 0
    assert state["result"]["acceptance"] == dict(schema=POLICY, required=expected, resolved=expected,
        cited=expected if cite else 0, covered=covered, verdict=verdict)


@pytest.mark.parametrize("phase", ["limited", "needs_input"])
def test_successful_operations_cannot_hide_an_open_question_or_a_limit(tmp_path, phase):
    work = opened(tmp_path, [(0, len(TEXT))])
    work.deliver(dict(text="See the result", refs=["source"], outcome=phase))
    result = work.journal.load(replay=True)["result"]
    assert result["acceptance"]["verdict"] == phase


def test_unsatisfied_requirement_blocks_success_even_if_all_positions_are_covered(tmp_path):
    work = opened(tmp_path, [(0, len(TEXT))], status="error")
    with pytest.raises(InvalidPlan):
        work.deliver(dict(text="Answer"))
    work.deliver(dict(text="See limitation", outcome="limited", limits=["need0"]))
    result = work.journal.load(replay=True)["result"]
    assert result["acceptance"] == dict(schema=POLICY, required=1, resolved=0, cited=0, covered=True, verdict="limited")


def test_scope_is_not_a_model_field_and_replay_rejects_a_forged_success(tmp_path):
    work = opened(tmp_path, [(0, 4)])
    fake = dict(schema=POLICY, required=1, resolved=1, cited=1, covered=True, verdict="complete")
    with pytest.raises(InvalidPlan):
        work.deliver(dict(text="Answer", refs=["source"], acceptance=fake))
    before = work.journal.load()
    result = dict(text="Answer", references={"source": "receipt"}, outcome="complete", limits=[])
    for change in (dict(acceptance=fake), {}, dict(acceptance=dict(fake, covered=False, verdict="complete")),
                   dict(acceptance=dict(fake, covered=False, verdict="reported", required=True))):
        with pytest.raises(InvalidPlan):
            after = dict(before, status="done", result=result | change)
            work.journal.append(before, after, "delivery", {})
    with pytest.raises(InvalidPlan):
        work.instruct("update", "New instruction", scope={}, expected=1)
    assert work.journal.load(replay=True) == before
    work.deliver(dict(text="Answer", refs=["source"]))
    assert work.journal.load(replay=True)["result"]["acceptance"]["verdict"] == "reported"


def test_new_instruction_cannot_reuse_prior_spans_even_when_the_text_is_identical(tmp_path):
    work = opened(tmp_path, [(0, len(TEXT))])
    work.deliver(dict(text="First", refs=["source"]))
    work.instruct("next", TEXT, scope=deepcopy(SCOPE), expected=1)
    work.deliver(dict(text="Again", refs=["source"]))
    assert work.journal.load(replay=True)["result"]["acceptance"]["verdict"] == "reported"


def test_bad_counts_never_authorize_receipt_publication():
    ok = dict(schema=POLICY, required=1, resolved=1, cited=1, covered=True, verdict="complete")
    verify_counts(ok, "complete")
    for change in [dict(required=False), dict(resolved=2), dict(cited=2), dict(required=0, resolved=0, cited=0),
                   dict(cited=0), dict(covered=False), dict(extra=True), dict(required=0.0), dict(covered=1)]:
        with pytest.raises(InvalidPlan):
            verify_counts(ok | change, "complete")


def test_contiguous_coverage_agrees_with_enumerating_all_positions():
    spans = [(a, b) for a in range(6) for b in range(a + 1, 7)]
    for choice in product(spans, repeat=3):
        points = set().union(*(set(range(a, b)) for a, b in choice))
        assert reach(sorted(choice)) == next(k for k in range(7) if k not in points)


def test_generated_controls_cover_every_amendment_and_direct_reply():
    from capability_agent.runtime.work_acceptance import can_amend, direct_reply

    for flags in product((False, True), repeat=5):
        planned, current, settled, unique, edit = flags
        assert can_amend(planned=planned, current=current, settled=settled, unique=unique,
                         edit=edit) is (flags == (False, True, True, True, True))
    assert not can_amend(planned=False, current=True, settled=1, unique=True, edit=True)
    for closed, verdict in product((False, True), ("complete", "reported", "limited", "needs_input")):
        assert direct_reply(closed=closed, verdict=verdict) is (closed and verdict == "complete")


def test_direct_reply_requires_current_checked_obligations_and_the_same_event_position(tmp_path):
    work = opened(tmp_path, [(0, len(TEXT))])
    before = work.journal.load()
    seq = before["seq"]
    ok = dict(text="Checked", refs=["source"])
    for answer, position in ((ok, seq - 1), (ok, True), (dict(text="No evidence"), seq),
                             (dict(ok, outcome="limited"), seq), (dict(ok, outcome="needs_input"), seq)):
        with pytest.raises(InvalidPlan):
            work.deliver(answer, expected=position)
        assert work.journal.load(replay=True) == before
    work.deliver(ok, expected=seq)
    state = work.journal.load(replay=True)
    assert state["result"]["acceptance"]["verdict"] == "complete" and state["model_count"] == 0


@pytest.mark.parametrize("spans", [[], [(0, len(TEXT) - 1)]])
def test_direct_reply_requires_a_nonempty_contract_covering_the_entire_request(tmp_path, spans):
    work = opened(tmp_path, spans)
    with pytest.raises(InvalidPlan):
        work.deliver(dict(text="Unchecked", refs=["source"] if spans else []), expected=work.snapshot()["seq"])
    assert work.snapshot()["status"] == "active"


def test_selected_report_policy_checks_all_conditions():
    from capability_agent.runtime.work_acceptance import can_report

    for inputs in product((False, True), repeat=5):
        requested, authorized, isolated, current, verified = inputs
        assert can_report(requested=requested, authorized=authorized, isolated=isolated,
                          current=current, verified=verified) is all(inputs)
    assert not can_report(requested=1, authorized=True, isolated=True, current=True, verified=True)


def reporting_work(root, *, allowed=True, requested=True, status="ok", another=False, budget=2):
    from dataclasses import replace
    access = replace(ACCESS, direct=frozenset({"measure"}), reports=frozenset({"measure"}) if allowed else frozenset())
    work = Work(WorkJournal(root / "report.sqlite3", "workspace", "work", checkpoint_every=2),
                lambda: access, max_models=budget)
    work.instruct("initial", TEXT, scope=SCOPE, expected=0)
    actions = [dict(id="signal", tool="measure", request="a", fingerprint="input")]
    if requested:
        actions[0]["report"] = True
    if another:
        actions.append(dict(id="other", tool="measure", request="b", fingerprint="other"))
    work.decide(work.claim()["request"], {}, external=actions)
    assert work.next()["action"] == "wait"
    work.observe("a", status=status, ref="evidence", summary="Checked.")
    if another:
        work.observe("b", status="ok", ref="different", summary="Other.")
    return work


def test_selected_report_does_not_consume_a_second_permit_or_assert_unregistered_success(tmp_path):
    work = reporting_work(tmp_path, budget=1)
    before = work.journal.load(replay=True)
    seq = before["seq"]
    assert work.next() == dict(action="report", target="signal", through=seq)
    answer = dict(text="Checked.", refs=["signal"])
    with pytest.raises(InvalidPlan):
        work.claim()
    with pytest.raises(InvalidPlan):
        work.deliver(answer)
    for payload, target, pos in [(answer, "other", seq), (answer, "signal", seq - 1),
                                 (dict(answer, refs=[]), "signal", seq),
                                 (dict(answer, outcome="limited"), "signal", seq)]:
        with pytest.raises(InvalidPlan):
            work.report(payload, target=target, expected=pos)
        assert work.journal.load() == before
    work.report(answer, target="signal", expected=seq)
    final = work.journal.load(replay=True)
    assert final["model_count"] == 1 and final["result"]["reported_from"] == "signal"
    assert final["result"]["references"] == {"signal": "evidence"}
    assert final["result"]["acceptance"]["verdict"] == "reported"
    with pytest.raises(InvalidPlan):
        work.report(answer, target="signal", expected=seq)


@pytest.mark.parametrize("case", ["declined", "missing", "error", "multiple", "correction", "cancelled"])
def test_report_is_not_a_fallback_for_other_work(tmp_path, case):
    if case == "declined":
        with pytest.raises(InvalidPlan, match="not granted"):
            reporting_work(tmp_path, allowed=False)
        return
    work = reporting_work(tmp_path, requested=case != "missing", status="error" if case == "error" else "ok",
                          another=case == "multiple")
    if case == "correction":
        work.instruct("update", "Explain this.", scope=SCOPE, expected=1)
    if case == "cancelled":
        work.cancel()
    assert work.next()["action"] != "report"
    with pytest.raises(InvalidPlan):
        work.report(dict(text="Unchecked", refs=["signal"]), target="signal", expected=work.snapshot()["seq"])
