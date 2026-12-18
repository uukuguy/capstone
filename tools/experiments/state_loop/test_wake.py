"""State-driven scheduling, with no service dependencies."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import permutations
import json
from threading import Barrier

import pytest

from .cases import anhui
from .engine import Loop, encode
from .test_engine import plan, reopen, start


def never(*_):
    pytest.fail("unnecessary model or tool invocation")


def test_replayed_instruction_does_not_reopen_or_displace_newer_work(tmp_path):
    loop = start(tmp_path)
    scopes = {"zone": "north", "day": "D2"}
    assert loop.instruct("second", scopes, instruction_id="a", expected_revision=1) == 2
    loop.instruct("third", scopes, instruction_id="b", expected_revision=2)
    ref, _ = loop.claim_model()
    loop = reopen(tmp_path, loop)
    before = loop.snapshot()
    assert loop.instruct("second", scopes, instruction_id="a", expected_revision=1) == 2
    with pytest.raises(ValueError, match="identity reused"):
        loop.instruct("changed", scopes, instruction_id="a")
    with pytest.raises(ValueError, match="superseded instruction"):
        loop.instruct("late", scopes, instruction_id="c", expected_revision=2)
    assert loop.snapshot() == before and loop.drive(never)["request"] == ref
    assert loop.snapshot()["instruction_id"] == "b"
    loop.db.close()


def test_observation_does_not_advance_or_expose_model_material(tmp_path):
    loop = start(tmp_path)
    loop.drive(lambda _: plan("key"), submit=lambda *_: None)
    snapshot = loop.snapshot()
    assert snapshot["pending_reads"] == 1
    snapshot["receipts"]["fake"] = 123
    for _ in range(100):
        assert loop.snapshot()["watermark"] == snapshot["watermark"]
        assert not loop.snapshot()["receipts"]
    assert "north" not in encode(snapshot) and "goal" not in snapshot
    assert loop.drive(never)["pending"] == loop.state["pending"]
    loop.db.close()


def test_contending_workers_fence_before_model_dispatch(tmp_path):
    loop = start(tmp_path)
    loop.db.close()
    barrier = Barrier(2)
    calls = []

    def worker():
        current = Loop(tmp_path / "work.db", "work", "v1", loop.reads)
        try:
            barrier.wait(timeout=5)
            def model(view):
                calls.append(view)
                return {"answer": "done", "refs": []}
            try:
                return current.drive(model)["answer"]
            except ValueError as error:
                assert str(error) == "stale writer"
                return "superseded"
        finally:
            current.db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(worker) for _ in range(2)]
        assert sorted(t.result(timeout=10) for t in tasks) == ["done", "superseded"]
    assert len(calls) == 1
    loop = reopen(tmp_path, loop)
    assert loop.route() == "idle" and loop.drive(never)["answer"] == "done"
    claim, = [json.loads(v) for v, in loop.db.execute("SELECT body FROM log WHERE kind='model_claim'")]
    assert claim["digest"] == sha256(encode(calls[0]).encode()).hexdigest()
    assert (claim["revision"], claim["watermark"], claim["boundary"]["cause"]) == (1, 1, "new_instruction")
    loop.db.close()


@pytest.mark.parametrize("change", ["cancel", "correct", "recover", "fail"])
def test_model_claim_survives_restart_and_only_accepts_current_identity(tmp_path, change):
    loop = start(tmp_path)
    identity, _ = loop.claim_model(include_inputs=True)
    loop = reopen(tmp_path, loop)
    assert loop.drive(never)["request"] == identity
    with pytest.raises(ValueError):
        loop.accept_model("unrelated", plan("key"))
    if change == "cancel":
        loop.cancel()
        assert loop.route() == "idle"
    elif change == "correct":
        loop.instruct("改日期", {"zone": "north", "day": "D2"})
        assert loop.view()["boundary"]["cause"] == "revised_instruction"
    elif change == "recover":
        loop.accept_model(identity, plan("audit"))
        assert loop.route() == "execute"
        assert set(loop.state["nodes"]) == {"audit", "count", "key"}
    else:
        loop.confirm_failed(identity)
        retry, _ = loop.claim_model()
        assert retry != identity
    with pytest.raises(ValueError):
        loop.accept_model(identity, {"answer": "late", "refs": []})
    assert not loop.state["answer"]
    loop.db.close()


@pytest.mark.parametrize("order", list(permutations(("mapping", "partition", "alternate"))))
def test_parallel_completion_permutations_coalesce_at_one_frontier(tmp_path, order):
    loop = start(tmp_path, anhui)
    jobs, calls = {}, []
    def submit(ref, fn, scope, args):
        assert ref not in jobs
        jobs[ref] = fn(scope, args)

    def choose(view):
        calls.append(view["boundary"])
        if len(calls) == 1:
            return plan("series", "alternate")
        assert not loop.state["pending"] and not loop.state["nodes"]
        return {"answer": "无法核实", "refs": ["mapping", "partition", "alternate"]}

    def tick():
        return loop.drive(choose, include_inputs=True, submit=submit, capacity=3)

    result = tick()
    assert set(result["pending"]) == {"definitions", "object"}
    assert tick() == result and len(jobs) == 2
    # Alternate depends on definitions. Exercise all three independent reads after both parents.
    for key in ("definitions", "object"):
        ref = result["pending"][key]
        loop.step(collect=jobs.pop, completed_ref=ref)
    result = tick()
    assert set(result["pending"]) == {"mapping", "partition", "alternate"}
    for key in order:
        loop = reopen(tmp_path, loop)
        assert len(calls) == 1
        ref = result["pending"][key]
        loop.step(collect=jobs.pop, completed_ref=ref)
        if loop.state["nodes"]:
            with pytest.raises(ValueError, match="unknown dispatch"):
                loop.step(collect=never, completed_ref=ref)
        result = tick()
    assert not jobs and len(calls) == 2 and result["answer"] == "无法核实"
    assert calls[-1] == {"cause": "exceptions", "targets": ["series", "alternate"],
                         "exceptions": {"gap": ["alternate", "mapping", "partition"], "blocked": ["series"]}}
    assert loop.db.execute("SELECT count(*) FROM log WHERE kind='dispatch'").fetchone()[0] == 5
    loop.db.close()


def test_host_delivery_is_fenced_and_does_not_consume_a_turn(tmp_path):
    loop = start(tmp_path)
    def render(current):
        return {"answer": current.state["receipts"]["count"]["summary"], "refs": ["count"]}

    def ready(rows):
        return rows.get("count", {}).get("status") == "ok"

    assert loop.drive(lambda _: plan("count"), include_inputs=True, ready=ready,
                      render=render)["origin"] == "host"
    assert loop.state["turns"] == 1
    loop = reopen(tmp_path, loop)
    assert loop.drive(never)["origin"] == "host"
    loop.db.close()


def test_new_instruction_while_model_runs_never_accepts_late_result(tmp_path):
    loop = start(tmp_path)
    def delayed(_):
        other = Loop(tmp_path / "work.db", "work", "v1", loop.reads)
        other.instruct("改日期", {"zone": "north", "day": "D2"})
        other.db.close()
        return {"answer": "stale", "refs": []}

    with pytest.raises(ValueError, match="stale writer"):
        loop.drive(delayed)
    loop = reopen(tmp_path, loop)
    assert loop.view()["revision"] == 2 and not loop.state["answer"]
    loop.db.close()
