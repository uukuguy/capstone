"""Neutral recovery, declared lineage and isolated grid delivery tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from .engine import Loop, Read
from .grid import complete, deliver, scoped_reads
from .cases import observation
from .replay_grid import records


def test_live_read_is_collected_once_by_original_dispatch_identity(tmp_path):
    entered, release = Event(), Event()
    calls = []

    def read(scope, inputs):
        calls.append(scope)
        entered.set()
        assert release.wait(5)
        return "ok", "done", {}

    def reopen():
        return Loop(tmp_path / "job", "job", "1", {"read": Read("read", (), (), read)})

    jobs = {}
    with ThreadPoolExecutor(max_workers=1) as pool:
        loop = reopen()
        loop.instruct("test", {})
        loop.decide(loop.seq, dict(plan=["read"], issue="read", hypothesis="check", basis=[]))
        loop.step(submit=lambda ref, fn, *args: jobs.update({ref: pool.submit(fn, *args)}))
        try:
            assert entered.wait(3)
            loop.db.close()
            loop = reopen()
            assert set(loop.state["pending"].values()) == set(jobs)
            assert not loop.state["wake"]
        finally:
            release.set()
        loop.step(collect=lambda ref: jobs.pop(ref).result())
        assert loop.state["receipts"]["read"]["status"] == "ok"
        assert not jobs and calls == [{}] and not loop.step()
        loop.db.close()


def test_cancel_prevents_late_result_and_dispatch(tmp_path):
    loop = Loop(tmp_path / "cancel", "work", "1", {"r": observation("read", "ignored")})
    loop.instruct("cancel", {})
    loop.decide(loop.seq, dict(plan=["r"], issue="read", hypothesis="check", basis=[]))
    loop.step(submit=lambda *_: None)
    loop.cancel()
    assert not loop.step(collect=lambda ref: pytest.fail(ref))
    assert not loop.state["receipts"]
    loop.db.close()


def test_scope_and_lineage_exclude_unrequested_and_stale_ancestors(tmp_path):
    reads = {
        "network": observation("network", "test"),
        "solve": observation("solve", "test", inputs=("network",)),
        "line_coverage": observation("coverage", "test", inputs=("solve",)),
        "line": observation("rank", "test", inputs=("line_coverage",)),
        "trafo": observation("outside", "outside"),
    }
    loop = Loop(tmp_path / "graph", "work", "1", scoped_reads(reads, ["line"]))
    loop.instruct("test", {})
    assert "trafo" not in loop.available()
    loop.decide(loop.seq, dict(plan=["line"], issue="read", hypothesis="check", basis=[]),
                include_inputs=True)
    while loop.step():
        pass
    assert loop.support(["line"], depth=2) == {"line_coverage", "solve"}
    assert loop.support(["line"], depth=3) == {"line_coverage", "solve", "network"}
    loop.state["receipts"]["solve"]["inputs"]["network"] = "superseded"
    with pytest.raises(ValueError, match="broken lineage"):
        deliver(loop, ["line"], ["line"])
    loop.db.close()


def test_only_confirmed_empty_coverage_can_replace_a_rank():
    rows = {"line": {"status": "ok"}}
    for status in ("error", "unknown", "blocked", "conflict", "ok"):
        rows["trafo_coverage"] = {"status": status}
        assert not complete(rows, ["line", "trafo"])
    rows["trafo_coverage"] = {"status": "gap"}
    assert complete(rows, ["line", "trafo"])


def test_lost_job_is_unknown_not_a_gap(tmp_path):
    loop = Loop(tmp_path / "work", "work", "1", {"read": observation("read", "unused")})
    loop.instruct("test", {})
    loop.decide(loop.seq, dict(plan=["read"], issue="read", hypothesis="check", basis=[]))
    loop.step(submit=lambda *_: None)

    def lost(ref):
        raise TimeoutError(ref)

    loop.step(collect=lost)
    assert loop.state["receipts"]["read"]["status"] == "unknown"
    assert not loop.step()
    loop.db.close()


def test_archived_grid_experiment_has_identical_outputs_within_scope():
    data = records()
    assert len(data) == 12
    for case, targets in (("case9", ["line", "trafo"]), ("case14", ["line", "trafo"]),
                          ("case14", ["line"])):
        group = [r for r in data if r["model"] == case and r["required"] == targets]
        assert {(r["indexed"], r["auto_finish"]) for r in group} == {
            (False, False), (False, True), (True, False), (True, True)}
        assert len({r["answer"] for r in group}) == 1
        for row in group:
            assert row["evidence_refs"] and row["result_ref"]
            assert row["dispatched"].count("solve") == 1
            assert ("trafo" in row["dispatched"]) == (case == "case14" and "trafo" in targets)
            assert ("trafo_coverage" in row["dispatched"]) == ("trafo" in targets)
            assert len(row["usage"]) == len(row["choices"])
