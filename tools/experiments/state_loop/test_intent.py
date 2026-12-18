"""Check the recorded decisions separately from authority access."""

import json
from pathlib import Path
import sqlite3

import pytest

from . import replay_intent as replay
from .engine import Read
from .intent import admit, resolve
from .intent import review_mentions, review_pointers, review_roles
from .intent_cases import GRANTS, ORIGINAL, QUESTIONS


def test_source_mentions_keep_negative_results():
    lines = Path(__file__).with_name("mention-trials.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    assert len(rows) == 23
    short = "电网含低压分布发受电电力"
    full = "电网含低压分布式发受电电力"
    for i, row in enumerate(rows):
        q, pick = row["question"], row["proposal"]
        if i < 5:
            assert review_mentions(q, pick)["requires_equivalence_check"] == (i not in (0, 3))
        elif i < 10:
            assert "、" in pick["ratio"]["at_peak"]
        elif i < 15:
            assert review_roles(q, pick)["different_wording"] == (i in (10, 14))
        elif i < 22:
            request, delivery = review_pointers(q, pick)
            assert request["base"] == (full if i == 18 else short)
            assert delivery == ("全网用电负荷" if i == 19 else full)
        else:
            with pytest.raises(ValueError, match="separate"):
                review_pointers(q, pick)


@pytest.mark.parametrize("ref", [True, -1, 12345, "8", None, 3])
def test_invalid_pointer(ref):
    terms = next(replay.trials())[1]["ratio"]
    with pytest.raises(ValueError):
        review_pointers(ORIGINAL, {"ratio": dict(terms, base=3, delivery=ref)})


def test_blind_trials():
    rows = list(replay.trials())
    assert len(rows) == len(QUESTIONS) == 14
    results = []
    for question, proposal in rows:
        calls = []

        def choose(messages):
            calls.append(messages)
            return proposal

        results.append(resolve(question, choose, GRANTS))
        assert len(calls) == 1 and calls[0][-1]["content"] == question
    assert [a for a, _ in results] == [
        "review", "rank", "rank", "rank", "ask", "ask", "hold", "hold",
        "ask", "review", "hold", "rank", "review", "review"]
    assert [body for a, body in results if a == "rank"] == [
        ("case9", ("line", "trafo")), ("case14", ("line",)),
        ("case14", ("trafo",)), ("case14", ("trafo",))]
    assert results[0] == results[12] == results[13] == ("review", {
        "area": "安徽电网", "day": "2026-12-01",
        "terms": ["调度口径风电有功功率", "含低压分布式光伏发电电力"],
        "base": "电网含低压分布发受电电力",
        "outputs": ["peak", "time", "numerator", "denominator"]})
    assert results[9][1]["outputs"] == ["peak"] and results[9][1]["day"] == "2026-12-02"
    assert "日期" in results[8][1] and "case14" in results[4][1]


def test_reject_unbound_data_and_scope():
    ratio = next(replay.trials())[1]["ratio"]
    with pytest.raises(ValueError, match="quote"):
        admit(ORIGINAL, {"ratio": dict(ratio, base="其他口径")}, GRANTS)
    pick = {"rank": {"network": "case9", "kinds": ["trafo"]}}
    assert admit("case90", pick, GRANTS)[0] == "ask"
    assert admit("case9", pick, {})[0] == "hold"
    with pytest.raises(ValueError):
        admit("case9", pick, {"case9": ["line"]})
    with pytest.raises(ValueError):
        admit("case9", dict(pick, answer=123), GRANTS)


@pytest.mark.parametrize("fault", ["missing", "identity", "withdrawn", "revision", "source"])
def test_no_second_solve_on_recovery_failure(tmp_path, monkeypatch, fault):
    calls = []

    def solve(*_):
        calls.append("solve")
        return "ok", "done", {"revision_ref": "v1"}

    reads = {
        "network": Read("network", (), ("model",), lambda *_: ("ok", "case14", {"revision_ref": "v1"})),
        "solve": Read("AC", ("network",), (), solve),
        "line": Read("line", ("solve",), (), lambda *_: pytest.fail("unexpected read")),
    }
    monkeypatch.setattr(replay, "grid_reads", lambda _: reads)
    question, proposal = list(replay.trials())[2]
    replay.advance(tmp_path, question, proposal, GRANTS, start=True)
    saved = tmp_path / "completed.json"
    record = json.loads(saved.read_text())
    if fault == "missing":
        saved.rename(tmp_path / "unavailable")
    elif fault == "identity":
        record[2] = "wrong"
    elif fault == "revision":
        record[1] += 1
    elif fault == "source":
        record[4][2]["revision_ref"] = "v2"
    if fault != "missing":
        saved.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        replay.advance(tmp_path, question, proposal, {} if fault == "withdrawn" else GRANTS, start=False)
    assert calls == ["solve"]
    db = sqlite3.connect(tmp_path / "work.db")
    try:
        events = list(db.execute("SELECT kind, body FROM log ORDER BY seq"))
        assert not any(kind == "answer" for kind, _ in events)
        if fault != "withdrawn":
            assert json.loads(events[-1][1])["status"] == ("unknown" if fault == "missing" else "error")
    finally:
        db.close()
