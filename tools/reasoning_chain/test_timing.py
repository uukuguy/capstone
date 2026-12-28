import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from capstone_agent.debug_session_handoff import HandoffMember, json_lines, write_handoff, write_session_handoff
from timing import EVENTS, report, summarize


def event(seq, *, attempt="private-attempt", **kwargs):
    return dict(event_seq=seq, event_type="runtime_event", attempt_id=attempt, **kwargs)


def pool(num, start, first, finish):
    return {"request_id": f"request-{num}", "status": "completed", "queued_at_ms": start-3,
            "started_at_ms": start, "first_content_at_ms": first, "finished_at_ms": finish}


def test_overlapping_intervals_and_same_id_in_separate_attempts():
    a = pool(1, 100, 125, 200)
    rows = [event(1, model_request_pool=dict(request_id="request-1", status="queued", queued_at_ms=97)),
            event(2, model_request_pool=a), event(3, model_request_pool=pool(2, 150, 160, 225)),
            event(4, model_request_pool=pool(3, 250, 251, 260)), event(5, native_stage="tool_execution_start"),
            event(6, native_stage="tool_execution_end", is_error=True),
            event(7, model_request_pool=a, attempt="other")]
    first, second = summarize(rows)
    assert (first["started"], first["timed"], first["queue_sum_ms"]) == (3, 3, 9)
    assert (first["request_sum_ms"], first["busy_ms"]) == (185, 135)
    assert (first["to_first_delta_sum_ms"], first["after_first_delta_sum_ms"]) == (36, 149)
    assert (first["tool_starts"], first["tool_errors"]) == (1, 1)
    assert second["busy_ms"] == 100
    assert second["tokens"]["input"]["sum"] is None
    assert second["attempt_ms"] is None


def test_real_export_uses_only_projected_member_and_never_outputs_input(tmp_path, monkeypatch):
    usage = {"request_id": "ctx-1", "dispatch_id": "request-1", "kind": "main",
             "state": "completed", "usage": {"input": 5, "output": 7, "cacheRead": 0},
             "prefix_fingerprint": "a"*64}
    items = [("attempt_started", {}), ("runtime_event", {"native_type": "model_context_usage",
             "model_context_usage": dict(usage, state="started")}),
             ("runtime_event", {"native_type": "model_request_pool", "model_request_pool": pool(1, 50, 123, 301)}),
             ("runtime_event", {"native_type": "model_context_usage", "model_context_usage": usage}),
             ("attempt_completed", {})]
    events = [dict(thread_id="private-thread", visibility="public", event_type=kind, payload=payload,
                   attempt_id="private-attempt", occurred_at=f"2025-10-10T00:00:0{i}+00:00", event_seq=i)
              for i, (kind, payload) in enumerate(items, 1)]
    service = SimpleNamespace(read_history=lambda thread, before: {
        "thread_id": thread, "has_more": False, "events": events})
    package = tmp_path / "private-name.zip"
    with package.open("wb") as out:
        write_session_handoff(out, service, "private-thread", len(events), uploads=None, capstone_revision=None)
    original = ZipFile.open
    def checked(archive, name, *args, **kwargs):
        assert name in ("manifest.json", EVENTS)
        return original(archive, name, *args, **kwargs)
    monkeypatch.setattr(ZipFile, "open", checked)
    data = report([package])
    summary = data["sessions"][0][0]
    assert summary["attempt_ms"] == 4000
    assert summary["tokens"]["input"] == {"n": 1, "sum": 5, "max": 5}
    assert summary["tokens"]["cacheRead"]["sum"] == 0
    slow = summary["slowest_timed_request"]
    assert (slow["duration_ms"], slow["to_first_delta_ms"], slow["after_first_delta_ms"]) == (251, 73, 178)
    assert slow["kind"] == "main" and slow["tokens"]["output"] == 7 and slow["tokens"]["cacheWrite"] is None
    assert data["nearest_rank"]["busy_ms"] == {"n": 1, "p50": 251, "p95": 251}
    text = json.dumps(data)
    assert all(s not in text for s in ["private", "2025-10", "request-1", "a"*64, "ctx-1"])
    with pytest.raises(ValueError):
        report([package, package])


def test_incomplete_and_pre_dispatch_cancellation_do_not_fabricate_runtime(tmp_path):
    rows = [event(1, model_request_pool=dict(request_id="request-1", status="running", started_at_ms=12)),
            event(2, model_request_pool=dict(request_id="request-2", status="cancelled", finished_at_ms=13))]
    package = tmp_path / "fixture.zip"
    with package.open("wb") as out:
        write_handoff(out, thread_id="fixture", start_seq=1, through_seq=2, revisions={}, gaps=[],
                      members=[HandoffMember(EVENTS, json_lines(rows))])
    data = report([package])
    result = data["sessions"][0][0]
    assert result["started"] == 1 and result["terminal"]["cancelled"] == 1
    assert result["busy_ms"] is None and data["nearest_rank"]["busy_ms"]["n"] == 0
    with ZipFile(package) as original:
        manifest = original.read("manifest.json")
    with ZipFile(package, "w") as altered:
        altered.writestr("manifest.json", manifest)
        altered.writestr(EVENTS, b"{}\n")
    with pytest.raises(ValueError):
        report([package])


def test_invalid_time_or_reused_identity_is_rejected():
    with pytest.raises(ValueError):
        summarize([event(1, model_request_pool=pool(1, 10, 5, 25))])
    with pytest.raises(ValueError):
        summarize([event(i, model_request_pool=pool(1, 10, 11, 25)) for i in [1, 2]])


def test_prefix_change_keeps_missing_boundaries_and_slowest_request_needs_a_unique_link():
    def context(n, prefix):
        return event(n, model_context_usage={"request_id": f"ctx-{n}", "kind": "main",
                     "dispatch_id": "request-1", "state": "completed", "estimated_input": {"tools": n},
                     **({"prefix_fingerprint": prefix} if prefix else {})})
    rows = [context(i, p) for i, p in enumerate(["a"*64, "b"*64, None, "c"*64, "c"*64], 1)]
    rows.append(event(6, model_request_pool=pool(1, 100, 125, 200)))
    seen = set()
    summary, = summarize(rows, prior_attempts=seen)
    assert summary["estimated_input"]["tools"] == {"n": 5, "sum": 15, "max": 5}
    assert summary["main_prefix"] == {"observed": 4, "adjacent": 2, "changes": 1}
    assert "tokens" not in summary["slowest_timed_request"]
    assert "a"*64 not in json.dumps(summary)
    with pytest.raises(ValueError):
        summarize(rows[:2], prior_attempts=seen)


def test_multi_epoch_attempt_keeps_first_attempt_started_clock():
    rows = [
        {"event_type": "attempt_started", "attempt_id": "a1", "occurred_at": "2026-12-27T00:00:00Z", "event_seq": 1},
        {"event_type": "attempt_started", "attempt_id": "a1", "occurred_at": "2026-12-27T00:00:10Z", "event_seq": 2},
        {"event_type": "attempt_completed", "attempt_id": "a1", "occurred_at": "2026-12-27T00:00:25Z", "event_seq": 3},
    ]
    summary, = summarize(rows)
    assert summary["attempt_ms"] == 25000
