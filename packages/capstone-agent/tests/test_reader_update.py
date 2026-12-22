"""Reader progress is a bounded projection of an admitted selection or receipt."""

from dataclasses import replace
import threading

import pytest

from capstone_agent.reader_update import ReaderProjection, ReaderUpdates
from capstone_agent.thread_service import InMemoryThreadService
from capstone_agent.thread_worker import run_pending_attempt
from test_enterprise_normal_chat import native_executor
from test_thread_postgres import _command, _snapshot, postgres_thread_service
from test_thread_work_execution import command

QUERY = "核对调度口径风电与调度风电是否同义，再查一月。"
INTENT = {"action": "compare", "terms": ["调度口径风电", "调度风电"]}


def select(notes, intent=INTENT, through=1):
    notes.selected(intent, {"revision": notes.revision, "through": through, "actions": ["read1"]})
    return [event["reader_update"] for event in notes.drain() if event["type"] == "reader_update"]


def test_restored_revision_replay_and_steering_need_the_admitted_instruction():
    notes = ReaderUpdates("task", "attempt", QUERY, 6)
    view = ReaderProjection("thread", "attempt", "task", QUERY)
    first, = select(notes)
    assert not view.project({**first, "text": "unchecked"})
    assert not view.project({**first, "attempt_id": "other"})
    assert not view.project({**first, "task_id": "other"})
    assert not view.project({**first, "revision": 7})
    assert not ReaderProjection("thread", "attempt", "task", "unrelated").project(first)
    opening = view.project(first)
    assert opening and opening["revision"] == 6 and opening["thread_id"] == "thread"
    assert opening["text"] == "我会核对「调度口径风电」和「调度风电」是否指同一项，再决定能否合并。"
    assert not view.project(first)
    assert not select(notes, {"action": "compare", "terms": INTENT["terms"][::-1]}, 3)
    old, = select(notes, {"action": "coverage", "terms": ["一月"]}, 5)
    notes.applied("update", "只看二月。", {"revision": 7, "seq": 7})
    applied = notes.drain()[0]["reader_update"]
    receipt = dict(id="update", attempt_id="attempt", state="admitted", text="只看二月。")
    view.acknowledge({**receipt, "state": "delivering"})
    view.acknowledge({**receipt, "attempt_id": "other"})
    assert not view.project(applied)
    view.acknowledge(receipt)
    view.acknowledge(receipt)
    assert not view.project(old)
    current = view.project(applied)
    assert current and current["instruction_id"] == "update" and current["author"] == "host"
    assert not select(notes, {"action": "check", "terms": ["一月"]}, 8)
    fresh, = select(notes, {"action": "coverage", "terms": ["二月"]}, 8)
    updated = view.project(fresh)
    assert updated and "二月" in updated["text"]
    assert not view.project(applied)


@pytest.mark.parametrize("source, fragment", [(QUERY, "首份读取结果"), ("Check the source", "first read result")])
def test_quiet_task_reports_first_success_before_the_next_batch(source, fragment):
    notes = ReaderUpdates("task", "attempt", source, 3)
    view = ReaderProjection("thread", "attempt", "task", source)
    for n in range(16):
        for status in ["partial", "error", "ok", "ok"]:
            notes.observed(str(n), status, lambda: {"seq": n + 1})
    first, eight, sixteen = [e["reader_update"] for e in notes.drain()]
    assert [first["count"], eight["count"], sixteen["count"]] == [1, 8, 16]
    assert first["through"] == 1
    progress = view.project(first)
    assert progress and fragment in progress["text"] and progress["author"] == "host"
    assert not view.project(first) and view.project(eight) and view.project(sixteen)


def test_intent_or_correction_already_gives_the_reader_an_initial_update():
    notes = ReaderUpdates("task", "attempt", QUERY, 1)
    assert select(notes)
    notes.observed("new", "ok", lambda: {"seq": 2})
    assert not notes.drain()
    notes.applied("update", "只看二月。", {"revision": 2, "seq": 3})
    notes.observed("new", "ok", lambda: {"seq": 4})
    assert [e["reader_update"]["kind"] for e in notes.drain()] == ["applied"]


def test_progress_counts_only_new_successes_and_coalesces_limits():
    notes = ReaderUpdates("task", "attempt", QUERY, 1)
    view = ReaderProjection("thread", "attempt", "task", QUERY)
    for n in range(16):
        for status in ["gap", "error", "partial", "ok", "ok"]:
            notes.observed(str(n), status, lambda: {"seq": n + 1})
    limit, eight, sixteen = [e["reader_update"] for e in notes.drain()]
    issue = view.project(limit)
    assert issue and issue["kind"] == "limit"
    assert [eight["count"], sixteen["count"]] == [8, 16]
    progress = view.project(sixteen)
    assert progress and "16" in progress["text"]
    assert not view.project(eight)


@pytest.mark.parametrize("term", ["无依据", " ", "A\nB", "A\u202eB", "A"*57, "https://example.org", "「A」", "@B"])
def test_an_unsafe_or_unselected_term_never_becomes_a_public_statement(term):
    notes = ReaderUpdates("task", "attempt", QUERY + (term if term != "无依据" else ""), 1)
    assert not select(notes, {"action": "check", "terms": [term]})
    notes.selected(INTENT, None)
    assert notes.drain() == [{"type": "reader_update_omitted"}]


@pytest.mark.parametrize("aligned", [True, False])
def test_host_http_worker_and_thread_publish_only_aligned_admitted_intent(tmp_path, monkeypatch, aligned):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.native_hosted_worker import native_runtime_factory

    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    fixture = native_executor()
    received = []

    def run(request, cancelled, emit):
        received.append(request)
        notes = ReaderUpdates(request.task_id, request.parent_attempt_id, QUERY, 1)
        intent, = select(notes)
        for value in (intent, intent, {**intent, "text": "PRIVATE"}, {**intent, "task_id": "other"}):
            emit({"type": "reader_update", "reader_update": value})
        emit({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": "PRIVATE"}})
        return "最终答复", {}

    host = GeneralPiHost(root=tmp_path / "host", identity=fixture.identity, run_task=run)
    host.capability = fixture.capability
    server = make_server(host, control_token="test-only-control", address=("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        executor = HttpGeneralPiExecutor(f"http://127.0.0.1:{server.server_port}",
            identity=host.identity, capability=host.capability, control_token="test-only-control")
        thread_id = "thr_reader"
        store = InMemoryThreadService(replace(_snapshot(thread_id), active_model_context=None,
            active_grid_page_id=None, minimum_protocol_version=2))
        store.set_native_executor(executor)
        payload = {"text": QUERY}
        if aligned:
            payload["work_mode"] = "aligned"
        receipt = store.submit_command(command(store, thread_id, "send_message", "update", payload=payload))
        assert receipt.status == "accepted", receipt
        result = run_pending_attempt(store, native_runtime_factory(executor, research_root=tmp_path / "research",
            environment={}), worker_id="native", implementation_family="native")
        assert result and result.status == "completed" and result.answer == "最终答复"
        events = store.read_events(thread_id, 0).events
        visible = [e for e in events if e.visibility == "public"]
        assert "PRIVATE" not in str([e.payload for e in visible])
        assert not result.result_refs and not result.evidence_refs
        updates = [e for e in visible if e.payload.get("native_type") == "reader_update"]
        assert len(updates) == int(aligned)
        if aligned:
            event, = updates
            update = event.payload["reader_update"]
            assert event.event_type == "runtime_event" and update["author"] == "model"
            assert update["thread_id"] == thread_id and update["attempt_id"] == received[0].parent_attempt_id
            assert "调度口径风电" in update["text"]
            assert not {"terms", "action", "through", "task_id"}.intersection(update)
            assert event.event_seq < next(e.event_seq for e in events if e.event_type == "attempt_completed")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize("postgres", [False, True])
def test_history_keeps_only_bound_public_updates_before_applying_the_cursor(request, postgres):
    if postgres:
        service, thread_id = request.getfixturevalue("postgres_thread_service")
        service.create_thread(_snapshot(thread_id))
    else:
        thread_id = "thr_reader_history"
        service = InMemoryThreadService(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt("reader", 30)
    assert claim
    attempt = claim.attempt.attempt_id
    view = ReaderProjection(thread_id, attempt, "task", QUERY)
    note, = select(ReaderUpdates("task", attempt, QUERY, 1))
    update = view.project(note)
    assert update
    for payload, visibility in [
        ({"native_type": "reader_update", "reader_update": update}, "public"),
        ({"native_type": "reader_update", "reader_update": update}, "diagnostic"),
        ({"native_type": "reader_update", "reader_update": {**update, "attempt_id": "other"}}, "public"),
        ({"native_type": "reader_update", "reader_update": {**update, "thread_id": "other"}}, "public"),
        ({"native_type": "reader_update", "reader_update": {**update, "schema": "unknown"}}, "public"),
        ({"native_type": "tool_execution_end", "reader_update": update}, "public"),
        ({"native_type": "reader_update_omitted"}, "public"),
    ]:
        service.append_runtime_event(claim, event_type="runtime_event", payload=payload, visibility=visibility)
    service.finish_attempt(claim, phase="completed", payload={"answer": "done"})
    events = []
    cursor = None
    for _ in range(12):
        page = service.read_history(thread_id, before=cursor, limit=1, conversation=True)
        assert len(page["events"]) == 1
        events.extend(page["events"])
        if not page["has_more"]:
            break
        cursor = page["next_before_event_seq"]
    assert [e["event_type"] for e in events] == [
        "attempt_completed", "runtime_event", "attempt_started", "command_accepted"]
    assert events[1]["payload"]["reader_update"] == update
    raw = service.read_history(thread_id)["events"]
    assert sum(row["event_type"] == "runtime_event" and "native_type" in row["payload"] for row in raw) == 6
    assert all(row["visibility"] == "public" for row in raw)


def test_stage_labeled_progress_limits_and_session_reuse_projection():
    from capstone_agent.reader_update import checked_update, clean_label

    assert clean_label("准备国调原始量测任务。附带详细说明") == "准备国调原始量测任务"
    assert clean_label("https://example.org/evil") is None

    notes = ReaderUpdates("task", "attempt", QUERY, 1)
    view = ReaderProjection("thread", "attempt", "task", QUERY)
    notes.observed("c1", "ok", lambda: {"seq": 2}, label="国调电网运行业务地图入口。详细说明")
    notes.observed("c2", "ok", lambda: {"seq": 3}, label="准备国调原始量测任务", items=1440)
    # Repeated call to the same stage does not spam a duplicate update before count % 8 == 0.
    notes.observed("c3", "ok", lambda: {"seq": 4}, label="准备国调原始量测任务", items=1440)
    notes.observed("c4", "gap", lambda: {"seq": 5}, label="准备国调原始量测任务")
    notes.observed("c5", "ok", lambda: {"seq": 6}, label="纯本地只读多序列对齐派生计算（零总线请求）", items=1440)
    emitted = [e["reader_update"] for e in notes.drain()]
    assert len(emitted) == 4
    p1 = view.project(emitted[0])
    p2 = view.project(emitted[1])
    lim = view.project(emitted[2])
    p3 = view.project(emitted[3])
    assert p1 and p1["text"] == "已完成第 1 项读取：国调电网运行业务地图入口。"
    assert p2 and p2["text"] == "已完成第 2 项读取：准备国调原始量测任务（返回 1440 项）。"
    assert lim and lim["kind"] == "limit" and lim["text"] == "「准备国调原始量测任务」未取得可用结果，已转入影响核验。"
    assert p3 and p3["text"] == "已完成第 4 项读取：本地多序列对齐派生计算（返回 1440 项）。"
    # Wire check rejects unsafe injected labels or forged fields.
    assert checked_update({**emitted[0], "label": "<script>"}, task="task", attempt="attempt",
                          revision=1, instruction_id="task", source=QUERY) is None

    reused_notes = ReaderUpdates("task2", "attempt2", QUERY, 1)
    reused_view = ReaderProjection("thread", "attempt2", "task2", QUERY)
    reused_notes.reused_session(1)
    reused_event, = [e["reader_update"] for e in reused_notes.drain()]
    projected = reused_view.project(reused_event)
    assert projected and projected["kind"] == "progress"
    assert projected["text"] == "已复用本会话稍早核验的读取结果，无需重复拉取源端。"


def test_state_view_step_lifecycle_shared_prefix_and_snapshot_contract():
    from capstone_agent.native_work import _shared_catalog_prefixes, _step_action_label
    from capstone_agent.reader_update import STEP_SNAPSHOT_SCHEMA, checked_step_snapshot, checked_update

    config = {
        "dataGateway": {
            "catalog": {
                "tools": {
                    "t1": {"description": "仅查询本机历史回放。国调电网运行业务地图入口。详细说明"},
                    "t2": {"description": "仅查询本机历史回放。准备国调原始量测任务。详细说明"},
                    "t3": {"description": "仅查询本机历史回放。纯本地只读多序列对齐派生计算（零总线请求）。"},
                }
            }
        }
    }
    shared = _shared_catalog_prefixes(config)
    assert shared == frozenset({"仅查询本机历史回放"})
    assert _step_action_label(config, ["t1"], None, shared_prefixes=shared, zh=True) == "国调电网运行业务地图入口"
    assert _step_action_label(config, ["t2"], None, shared_prefixes=shared, zh=True) == "准备国调原始量测任务"
    assert _step_action_label(config, ["t3"], None, shared_prefixes=shared, zh=True) == "本地多序列对齐派生计算"
    assert _step_action_label(config, ["t2"], "定位风电与光伏量测编码", shared_prefixes=shared, zh=True) == "定位风电与光伏量测编码"

    notes = ReaderUpdates("task", "attempt", QUERY, 1)
    view = ReaderProjection("thread", "attempt", "task", QUERY)
    notes.step_started(1, "检索已验证切片视图（slice views）", 1, wake_reason="instruction")
    notes.step_settled(1, "检索已验证切片视图（slice views）", {"ok": 1, "partial": 1}, 2, wake_reason="instruction")
    notes.step_started(2, "准备国调原始量测任务", 3, wake_reason="repair", parent_step=1)
    notes.step_settled(2, "准备国调原始量测任务", {"ok": 1, "points": 1440}, 4, wake_reason="repair", parent_step=1)
    notes.step_snapshot(
        step=2, phase="done", action="准备国调原始量测任务", wake_reason="repair",
        depends_on_steps=[1], node_ids=["t3_0"],
        operations=[{"call_id": "c1", "tool": "t2", "status": "ok", "points": 1440, "reused": False, "duration_ms": 1200}],
        limits=[], started_at_ms=1000, settled_at_ms=2200,
    )
    drained = notes.drain()
    updates = [e["reader_update"] for e in drained if e["type"] == "reader_update"]
    snaps = [e["work_step_snapshot"] for e in drained if e["type"] == "work_step_snapshot"]
    assert len(updates) == 4 and len(snaps) == 1
    assert checked_step_snapshot(snaps[0], task="task", attempt="attempt") is not None
    assert snaps[0]["schema"] == STEP_SNAPSHOT_SCHEMA

    p1_start = view.project(updates[0])
    p1_done = view.project(updates[1])
    p2_start = view.project(updates[2])
    p2_done = view.project(updates[3])
    assert p1_start and p1_start["kind"] == "step" and p1_start["phase"] == "active"
    assert p1_start["action"] == "检索已验证切片视图"
    assert p1_done and p1_done["phase"] == "done" and p1_done["outcome"] == "1 项完成 · 1 项部分就绪"
    assert p2_start and p2_start["parent_step"] == 1 and p2_start["wake_reason"] == "repair"
    assert p2_done and p2_done["outcome"] == "1440 点就绪"
    # Wire check rejects active step with forged outcome or unsafe action.
    assert checked_update({**updates[0], "outcome": {"ok": 1}}, task="task", attempt="attempt",
                          revision=1, instruction_id="task", source=QUERY) is None
    assert checked_update({**updates[1], "outcome": {"free_text": "forged"}}, task="task", attempt="attempt",
                          revision=1, instruction_id="task", source=QUERY) is None


def test_domain_tool_outline_preserves_handles_and_non_convergence_as_valid_finding():
    import json
    from capstone_agent.native_work import _domain_tool_outline

    result = {
        "content": [{
            "type": "text",
            "text": json.dumps({
                "context_ref": "context:sha256:abc123",
                "revision_ref": "revision:sha256:def456",
                "model_id": "case11_iwamoto",
                "converged": False,
                "operations": [{"id": "powerflow.ac"}, {"id": "diagnostic.run"}],
                "large_payload": "x" * 20000,
            }),
        }]
    }
    outline = _domain_tool_outline(result)
    assert outline is not None
    assert outline["context_ref"] == "context:sha256:abc123"
    assert outline["revision_ref"] == "revision:sha256:def456"
    assert outline["model_id"] == "case11_iwamoto"
    assert outline["converged"] is False
    assert outline["returned_items"] == {"operations": 2}
    assert "large_payload" not in str(outline) or len(json.dumps(outline)) <= 1600


def test_non_converged_domain_error_is_recognized_as_valid_finding():
    from capstone_agent.native_work import _is_non_converged_observation

    err_result = {
        "content": [{"type": "text", "text": "Pandapower AC power flow did not converge；code=powerflow_non_converged"}],
    }
    assert _is_non_converged_observation(
        "grid_analysis_powerflow_ac",
        {"grid_analysis_powerflow_ac"},
        err_result,
        None,
    ) is True
    assert _is_non_converged_observation(
        "grid_analysis_powerflow_ac",
        {"grid_analysis_powerflow_ac"},
        {"content": [{"type": "text", "text": "Validation failed: max_iteration"}]},
        None,
    ) is False


def test_external_call_purpose_preserved_in_work_view_limits_and_index(tmp_path):
    from capability_agent.runtime.work_journal import WorkJournal
    from capability_agent.runtime.work_runtime import Access, Work

    access = Access("session-1", "run-1", "lease-1", "scope-1", "catalog-1", {})
    work = Work(WorkJournal(tmp_path / "state.db", "ws", "work"), lambda: access)
    work.instruct("first", "复现病态11节点算例", scope={"workspace": "default"}, expected=0)
    claimed = work.claim()
    work.decide(
        claimed["request"],
        {},
        external=[{
            "id": "t1_0",
            "tool": "grid_analysis_powerflow_ac",
            "request": "call-1",
            "fingerprint": "fp-1",
            "purpose": "grid_analysis_powerflow_ac(algorithm=iwamoto_nr, init=flat, max_iteration=100)",
        }],
    )
    work.observe(
        "call-1",
        status="error",
        summary="Pandapower AC power flow did not converge; code=powerflow_non_converged",
        ref="call-1",
        fields={},
    )
    view = work.claim()["view"]
    assert view["limits"]["t1_0"]["purpose"] == "grid_analysis_powerflow_ac(algorithm=iwamoto_nr, init=flat, max_iteration=100)"
    assert view["index"]["t1_0"]["tool"] == "grid_analysis_powerflow_ac"
    assert view["index"]["t1_0"]["purpose"] == "grid_analysis_powerflow_ac(algorithm=iwamoto_nr, init=flat, max_iteration=100)"
