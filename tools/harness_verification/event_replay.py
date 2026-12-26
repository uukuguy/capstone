"""Replay each TLC event-buffer schedule against the real serialized queue."""
import json

from capstone_agent.application_capacity import CapacityExceeded
from capstone_agent.stream_progress import TaskEventBuffer


def offer(queue, state):
    item = state["pending"][-1]
    cost = item["cost"] * 64
    empty = {"value": "", "event_id": f"event-{item['id']}"}
    return queue.publish({"value": "x" * (cost - len(json.dumps([empty])))}, 2, 3 * 64)


def matches(queue, state):
    frames = queue.page(None)
    assert queue.cursor == state["issued"] == state["floor"] + len(frames)
    assert len(frames) == len(state["pending"])
    for frame, event in zip(frames, state["pending"], strict=True):
        assert json.loads(frame)["event_id"] == f"event-{event['id']}"
        assert len(frame) + 2 == event["cost"] * 64
    assert queue.byte_size == len(json.dumps([json.loads(frame) for frame in frames]).encode())


def compare_events(counterexamples):
    for fault, trace in counterexamples.items():
        queue = TaskEventBuffer()
        matches(queue, trace[0])
        valid = trace if fault == "stuck" else trace[:-1]
        for before, after in zip(valid, valid[1:]):
            if after["issued"] != before["issued"]:
                assert offer(queue, after)
            elif after["closed"] != before["closed"]:
                queue.close()
            else:
                queue.page(after["floor"])
            matches(queue, after)
        if fault == "stuck":
            assert valid[-1]["closed"] and valid[-1]["pending"]
            assert queue.page(queue.cursor) == () and queue.byte_size == 2
            continue
        bad = trace[-1]
        if fault in ("count", "overflow"):
            assert not offer(queue, bad)
        else:
            error = {"oversize": CapacityExceeded, "late": InterruptedError,
                     "stale": ValueError, "future": ValueError}[fault]
            try:
                if fault in ("stale", "future"):
                    queue.page(bad["floor"])
                else:
                    offer(queue, bad)
            except error:
                pass
            else:
                raise AssertionError(f"Queue admitted {fault}")
        matches(queue, valid[-1])
        if fault in ("count", "overflow"):
            queue.page(queue.cursor)
            assert offer(queue, bad) and queue.cursor == bad["issued"]
    print(f"Event buffer rejected {len(counterexamples)} TLC counterexamples.")
