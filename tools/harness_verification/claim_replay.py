"""Play TLC's claim schedules through the real in-memory Attempt ledger."""
from itertools import pairwise
import os
from unittest.mock import patch

from capstone_agent import instruction_queue
from capstone_agent.thread_protocol import ModelContextSnapshot
from capstone_agent.thread_service import AttemptClaim, ThreadExecutionError
from session_replay import THREAD, command, session


class PreparationFailed(Exception):
    pass


def _fail_without_writes(store, record, boundary, method, action):
    snapshot = store.snapshot(THREAD)
    journal = store.read_events(THREAD, 0)
    saved = dict(record)
    with patch.object(boundary, method, side_effect=PreparationFailed):
        try:
            action()
        except PreparationFailed:
            pass
        else:
            raise AssertionError("Fault did not reach the preparation boundary")
    assert record == saved and store.snapshot(THREAD) == snapshot
    assert store.read_events(THREAD, 0) == journal


def _replay(states):
    store = session()
    assert store.submit_command(command(store, "send_message", "first")).status == "accepted"
    record, = store._attempts.values()
    if not states[0]["valid"]:
        record["model_context"] = ModelContextSnapshot("ctx_1", "sample", "r1", "pandapower", "sel_1", ())
    owner = previous = None

    def acquire(worker):
        return store.claim_attempt(f"worker{worker}", 60, owner_node_id=f"node-{worker}")

    def finish(claim):
        return store.finish_attempt(claim, phase="completed", payload={"answer": "Done"})

    def starts():
        return sum(event.event_type == "attempt_started" for event in store.read_events(THREAD, 0).events)

    for before, after in pairwise(states):
        if after["epoch"] != before["epoch"]:
            store.release_attempt_for_domain(owner, "pandapower")
            assert all(record[key] is None for key in ("lease_token", "lease_deadline", "owner_node_id"))
            assert record["attempt"].phase == "accepted" and starts() == before["starts"]
            owner, previous = None, owner
        elif after["failed"] and not before["failed"]:
            _fail_without_writes(store, record, AttemptClaim, "__post_init__", lambda: acquire(1))
        elif after["closeFailed"] and not before["closeFailed"]:
            _fail_without_writes(store, record, instruction_queue, "prepare_replacement", lambda: finish(owner))
            assert store.renew_attempt(owner, 60)
        elif after["late"] and not before["late"]:
            saved = store.snapshot(THREAD)
            try:
                finish(previous)
            except ThreadExecutionError as error:
                assert "lease" in str(error)
            else:
                raise AssertionError("Retired lease committed a late result")
            assert store.snapshot(THREAD) == saved and store.renew_attempt(owner, 60)
        elif after["starts"] > before["starts"]:
            result = acquire(after["owner"])
            if not before["valid"]:
                assert result is None and record["attempt"].phase == "interrupted" and starts() == 0
                assert store.snapshot(THREAD).current_attempt is None
                return
            if before["phase"] == "running":
                assert result is None and record["lease_token"] == owner.lease_token
                assert starts() == before["starts"]
            else:
                owner = result
                assert owner and record["lease_token"] == owner.lease_token
                assert record["owner_node_id"] == f'node-{after["owner"]}'
                assert previous is None or owner.lease_token != previous.lease_token
                assert starts() == after["starts"]
        else:
            raise AssertionError(f"Unknown claim transition {before} -> {after}")

    # A transient fault must leave a retryable admission, including TLC's
    # stuttering counterexample. A re-delivered terminal write is idempotent.
    if owner is None:
        owner = acquire(1)
    assert owner is not None and starts() == 1 + states[-1]["epoch"]
    settled = finish(owner)
    assert settled.current_attempt is None and finish(owner) == settled
    assert sum(e.event_type == "attempt_completed" for e in store.read_events(THREAD, 0).events) == 1


def compare_claims(traces):
    # The synthetic executor advertises a configured provider but never runs.
    with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-test"}, clear=True):
        for fault, trace in traces.items():
            _replay(trace)
            print(f"Claim {fault} rejected by the live Attempt ledger")
