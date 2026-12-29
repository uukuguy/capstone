"""Read-only, owner-independent work status across the two application stores."""

from dataclasses import replace

import pytest

from test_thread_postgres import postgres_thread_service
from test_thread_work_execution import command, queue_store


def test_work_progress_does_not_rerun_change_or_steer_the_owner(queue_store):
    from capstone_agent.thread_protocol import ThreadProtocolError
    from capstone_agent.session_verification import verify_progress

    store, thread_id = queue_store
    assert store.submit_command(command(store, thread_id, "send_message", "first",
                                        payload={"text": "Inspect this file"})).status == "accepted"
    claim = store.claim_attempt("worker", 30)
    assert claim is not None

    def query(name="progress", **payload):
        work = store.snapshot(thread_id).works[0]
        return command(store, thread_id, "inspect_work", name, work_id=work["work_id"],
                       revision=work["revision"], payload={"text": "现在算到哪里了", **payload})

    before = store.snapshot(thread_id)
    current = query()
    receipt = store.submit_command(current)
    assert receipt.status == "accepted" and receipt.accepted_event_seq == before.last_event_seq + 1
    assert store.submit_command(current) == receipt
    assert store.submit_command(dict(current, payload={"text": "Another question"})).rejection == "idempotency_conflict"
    assert store.submit_command(dict(current, idempotency_key="new_key")).rejection == "command_id_conflict"
    assert store.submit_command(query("steer", action="start_work")).rejection == "invalid_work_query"
    assert store.submit_command(query("empty", text=" ")).rejection == "invalid_work_query"
    assert store.submit_command(query("long", text="x" * 513)).rejection == "invalid_work_query"
    assert store.peek_instructions(claim) == ()
    after = store.snapshot(thread_id)
    assert after == replace(before, last_event_seq=receipt.accepted_event_seq)
    event, = store.read_events(thread_id, before.last_event_seq).events
    assert event.event_type == "work_progress_reported" and event.attempt_id is None and event.turn_id is None
    status = event.payload
    assert status["phase"] == "running" and status["fulfillment"] is None
    assert status["source_attempt_id"] == claim.attempt.attempt_id and status["text"] == "现在算到哪里了"
    assert "正在执行" in status["answer"]
    assert store.read_history(thread_id, conversation=True)["events"][-1]["payload"] == status
    with pytest.raises(ThreadProtocolError):
        verify_progress(before, current, replace(after, current_attempt=None), status)
    for mutation in ({"phase": "completed"}, {"through": 0}, {"work_id": "foreign"},
                     {"fulfillment": {"outcome": "complete", "gap_count": 0}}, {"queue": {}}):
        with pytest.raises(ThreadProtocolError):
            verify_progress(before, current, after, dict(status, **mutation))
    store.finish_attempt(claim, phase="completed", payload={
        "answer": "Partial results", "work_fulfillment": {"outcome": "limited", "gap_count": 2}})
    saved = store.snapshot(thread_id)
    assert store.submit_command(current) == receipt
    assert store.submit_command(dict(current, command_id="cmd_stale", idempotency_key="stale")).rejection == "revision_conflict"
    assert store.submit_command(query("latest")).status == "accepted"
    terminal, = store.read_events(thread_id, saved.last_event_seq).events
    assert terminal.payload["fulfillment"] == {"outcome": "limited", "gap_count": 2}
    assert "仍未核实" in terminal.payload["answer"]
    assert store.claim_attempt("unused", 30) is None
    work = saved.works[0]
    follow = command(store, thread_id, "send_message", "follow", work_id=work["work_id"],
                     revision=work["revision"], payload={"text": "Explain the limitation"})
    assert store.submit_command(follow).status == "accepted"
    new = store.claim_attempt("worker", 30)
    assert "现在算到哪里了" not in str(new.conversation_context.messages)
    assert store.submit_command(query("follow_progress")).status == "accepted"
    current_state = store.read_history(thread_id, conversation=True)["events"][-1]["payload"]
    assert current_state["fulfillment"] is None and current_state["source_attempt_id"] == new.attempt.attempt_id
    store.finish_attempt(new, phase="completed", payload={"answer": "Explained"})


def test_work_progress_during_reservation_preserves_queue_and_survives_restart(queue_store):
    from capstone_agent.thread_service import PostgresThreadService

    store, tid = queue_store
    assert store.submit_command(command(store, tid, "send_message", "first", payload={"text": "Compute"})).status == "accepted"
    claim = store.claim_attempt("worker", 30)
    work = store.snapshot(tid).works[0]
    assert store.submit_command(command(store, tid, "queue_instruction", "change", work_id=work["work_id"],
        revision=work["revision"], payload={"text": "Only this interval"})).status == "accepted"
    assert store.reserve_instruction(claim, "cmd_change")
    before = store.snapshot(tid)
    current = command(store, tid, "inspect_work", "read", work_id=work["work_id"],
                      revision=before.works[0]["revision"], payload={"text": "/进度"})
    receipt = store.submit_command(current)
    assert receipt.status == "accepted"
    restored = PostgresThreadService(store.dsn) if hasattr(store, "dsn") else store
    assert restored.submit_command(current) == receipt
    assert restored.snapshot(tid).works == before.works
    event, = restored.read_events(tid, before.last_event_seq).events
    assert event.payload["queue"] == {"pending": 0, "delivery_unknown": 0, "delivering": 1}
    assert "1 条补充指令等待确认" in event.payload["answer"]
    update = restored.acknowledge_instruction(claim, "cmd_change")
    assert update and update["state"] == "admitted"


@pytest.mark.parametrize("gap_count", [0, 2])
def test_completed_attempt_exposes_limited_work_even_without_counted_gaps(queue_store, gap_count):
    store, thread_id = queue_store
    request = command(store, thread_id, "send_message", "first", payload={"text": "Check two sources"})
    assert store.submit_command(request).status == "accepted"
    claim = store.claim_attempt("worker", 30)
    before = store.snapshot(thread_id).last_event_seq
    status = {"outcome": "limited", "gap_count": gap_count}
    payload = {"answer": "Only one source confirmed.", "work_fulfillment": status}
    if gap_count:
        payload["limitation_code"] = "missing_required_primary_table"
    store.finish_attempt(claim, phase="completed", payload=payload)
    terminal = store.read_events(thread_id, before).events[-1]
    assert terminal.payload["delivery_status"] == "limited"
    assert terminal.payload["limitation_code"] == payload.get("limitation_code", "native_work_limited")
    assert terminal.payload["work"]["task_state"]["fulfillment"] == status
    assert terminal.payload["answer"] == payload["answer"]
    assert "delivery_status" not in payload


def test_an_answer_without_a_scoped_contract_is_not_reported_as_accepted(queue_store):
    store, thread_id = queue_store
    request = command(store, thread_id, "send_message", "first", payload={"text": "Inspect and advise"})
    assert store.submit_command(request).status == "accepted"
    claim = store.claim_attempt("worker", 30)
    status = {"outcome": "reported", "gap_count": 0}
    store.finish_attempt(claim, phase="completed", payload={"answer": "Here is a result.", "work_fulfillment": status})
    saved = store.snapshot(thread_id)
    work = saved.works[0]
    assert work["task_state"]["fulfillment"] == status
    assert not work["task_state"]["open_items"]
    query = command(store, thread_id, "inspect_work", "progress", work_id=work["work_id"], revision=work["revision"],
                    payload={"text": "现在算到哪里了"})
    assert store.submit_command(query).status == "accepted"
    event, = store.read_events(thread_id, saved.last_event_seq).events
    assert event.payload["fulfillment"] == status
    assert "尚未核实是否覆盖全部要求" in event.payload["answer"]
    assert "已完成" not in event.payload["answer"] and store.claim_attempt("unused", 30) is None


def test_job_progress_after_step_started_projects_without_omission():
    from capstone_agent.reader_update import ReaderProjection, ReaderUpdates

    updates = ReaderUpdates("task-p", "attempt-p", "查询长窗口数据", 1)
    proj = ReaderProjection("thr-p", "attempt-p", "task-p", "查询长窗口数据")
    updates.step_started(1, "核对查询任务进度", 5)
    # Simulate interleaved progress from two jobs where shard counts go 20 -> 10 -> 60 -> 120.
    updates.job_progress(20, 120, point_count=7200, through=5)
    updates.job_progress(10, 120, point_count=3600, through=5)
    updates.job_progress(60, 120, point_count=21600, through=5)
    updates.job_progress(120, 120, point_count=43200, through=6)
    projected = [proj.project(ev["reader_update"]) for ev in updates.drain()]
    assert all(item is not None for item in projected)
    assert len(projected) == 5
    assert "20/120" in projected[1]["text"]
    assert "10/120" in projected[2]["text"]
    assert "60/120" in projected[3]["text"]
    assert "120/120" in projected[4]["text"]
