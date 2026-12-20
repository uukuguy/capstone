"""The pinned Pi SDK and authenticated gateway receipt adapter run on loopback."""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading
import time
from types import SimpleNamespace

import pytest

from capstone_agent import general_pi_executor
from capstone_agent.data_gateway_relay import DataGatewayAccess
from capstone_agent.general_pi_executor import GeneralPiProcess, native_pi_launch
from capstone_agent.native_work import configure_work

ROOT = Path(__file__).resolve().parents[3]
SDK = ROOT / ".grid-agent/runtime/pi/source/packages/coding-agent/dist/index.js"
EXTENSION = Path(general_pi_executor.__file__).parent / "resources/general-context.mjs"
READ = "data_gateway_lookup"
QUERY = "Inspect the selected source and report the result."
REQUEST = SimpleNamespace(task_id="task-1", parent_attempt_id="attempt-1", managed_workspace="workspace-1")
DONE = {"content": "<capstone-answer>Ready.</capstone-answer>"}


def config():
    return {"sdk": str(SDK), "settings": {}, "contextFiles": [], "allowedSkills": [], "mcp": None,
            "input": {"kind": "text", "text": QUERY}, "taskId": REQUEST.task_id,
            "context": {"messages": [], "dependency_results": []},
            "alignment": {"mode": "aligned", "attemptId": REQUEST.parent_attempt_id,
                          "prior": "", "snapshot": {"nodes": [], "edges": [], "cards": []}},
            "applicationPolicy": {"allowed_tools": ["read", "bash", "write", "edit",
                                                    "agent_workspace_memory", "agent_align_checkpoint"]},
            "researchRuntime": {"deepResearch": False, "adaptiveAgentLoop": True},
            "deadlineAt": int(time.time() * 1000) + 30000}


def select(name, args, call_id="call_one"):
    return {"content": "// assistant detail for earlier turn", "tool_calls": [
        {"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def gateway_config(cfg, client):
    tool = {"description": "Retrieve a public identifier.",
            "inputSchema": {"type": "object", "required": ["key"], "properties": {"key": {"type": "string"}},
                            "additionalProperties": False},
            "outputSchema": {"type": "object", "properties": {"next": {"type": "string"}}},
            "annotations": {"readOnlyHint": True, "idempotentHint": True, "destructiveHint": False}}
    catalog = {"tools": {READ: tool}, "tool_hashes": {READ: "b" * 64}, "revision": "a" * 64}
    cfg["applicationPolicy"]["allowed_tools"].append(READ)
    cfg["dataGateway"] = {"catalog": catalog, "grant": "loopback-only", "taskId": REQUEST.task_id}
    gateway = DataGatewayAccess(client, catalog)
    gateway.bind(REQUEST.task_id, REQUEST.parent_attempt_id, {READ})
    return gateway


def run_sdk(root, cfg, responses, gateway=None, *, poll=None, on_progress=None, on_checkpoint=None,
            task=REQUEST, on_request=None, unsent=0, workspace=None, storage=None):
    assert SDK.is_file(), "Run make install-pi first"
    node = shutil.which("node")
    assert node
    events, requests, failures = [], [], []
    class Observer:
        def __call__(self, event):
            events.append(event)
            if event.get("type") == "reader_update" and on_progress:
                on_progress(event)

        def poll_instructions(self):
            return poll() if poll else []
    port = configure_work(root, task, cfg, gateway, lambda: False, storage=storage)
    assert port

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/gateway":
                assert gateway
                try:
                    if body.get("operation") == "resolve_contracts":
                        receipt = asyncio.run(gateway.resolve_contracts(task.task_id, body["names"]))
                    elif body.get("operation") == "validate_batch":
                        receipt = gateway.validate_batch(task.task_id, body["calls"])
                    else:
                        receipt = asyncio.run(gateway.call(task.task_id, body))
                except Exception as error:
                    failures.append(error)
                    self.send_error(400)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(receipt).encode())
                return
            index = len(requests)
            requests.append(body)
            if on_request:
                on_request(body)
            if index >= len(responses):
                self.send_error(400)
                return
            answer = responses[index]
            if callable(answer):
                answer = answer()
            assert isinstance(answer, dict)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            reason = "tool_calls" if "tool_calls" in answer else "stop"
            for delta, stop in [({"role": "assistant"}, None), (answer, None), ({}, reason)]:
                chunk = {"id": "loopback", "object": "chat.completion.chunk", "created": 1,
                         "model": "local-test", "choices": [{"index": 0, "delta": delta, "finish_reason": stop}]}
                self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .02}, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            if gateway:
                cfg["dataGateway"]["url"] = origin + "/gateway"
            workspace = workspace or root / "task"
            argv, env = native_pi_launch(command=(node, "unused"), workspace=workspace, config_root=root,
                model="local-test", relay_url=origin + "/v1", relay_token="loopback-only",
                model_reasoning=False, context_extension=EXTENSION, sdk_config=cfg)
            (workspace / "input.txt").write_text("selected file result")
            answer = GeneralPiProcess(argv, env, workspace).run(QUERY, timeout=20, cancelled=lambda: False,
                on_event=Observer(), work_port=port)
        finally:
            server.shutdown()
            thread.join(timeout=2)
    assert not failures
    if on_checkpoint:
        on_checkpoint(answer, events)
    else:
        assert answer == "Ready."
    state = port.work.journal.load()
    assert state["status"] == "done"
    assert state["model_count"] == len(requests) + unsent
    assert len(requests) == len(responses)
    assert all(e["type"] != "work_request" for e in events)
    return requests, events, state


@pytest.mark.parametrize("kind", ["empty", "coarse", "english", "empty_ok", "analysis"])
def test_delivery_review_uses_current_receipt_and_retries_once(tmp_path, kind):
    cfg = config()
    cfg["input"]["text"] = "请核对这一天的最大值。"
    data = {"temporal_semantics": {"kind": "raw_samples", "sample_minutes": 15},
            "point_count": 96, "data_coverage": "verified"}
    source = {"status": "ok", "data": data}
    if kind == "empty":
        source = {"status": "partial", "data": {"state": "succeeded", "data_status": "empty_unverified",
                  "point_count": 0, "data_coverage": "unknown"}, "gaps": [{"reason": "empty_measurement_result"}]}
    if kind == "english":
        source = {"status": "ok", "data": {"unit": "MW"}}
    if kind == "empty_ok":
        source = {"status": "ok", "data": {"state": "succeeded", "data_status": "empty_unverified",
                                            "point_count": 0}}
    if kind == "analysis":
        source = {"status": "ok", "data": {"inputs": [{"job_id": "j", "sample_minutes": 15}],
                  "results": [{"aligned_valid_count": 96, "max": "10"}]}}

    async def upstream(name, arguments, catalog):
        return {"structuredContent": source}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    draft = "The selected data source does not have any samples in the requested time range." if kind == "english" else "已完成。"
    answer = "已复核。"
    responses = [select(READ, {"key": "series"}), {"content": f"<capstone-answer>{draft}</capstone-answer>"},
                 {"content": f"<capstone-answer>{answer}</capstone-answer>"}]
    delivered = []
    requests, _, state = run_sdk(tmp_path, cfg, responses, gateway,
                                on_checkpoint=lambda text, _: delivered.append(text))
    assert len(requests) == 3
    assert state["result"]["text"] == delivered[0] and delivered[0].endswith(answer)
    expected = "覆盖" if kind.startswith("empty") else "中文" if kind == "english" else "15 分钟"
    assert expected in work_view(requests[-1])["diagnostic"]
    if kind.startswith("empty"):
        assert state["result"]["outcome"] == "limited" and "不能据此" in delivered[0]
    if kind in {"analysis", "coarse"}:
        assert "采样时刻" in delivered[0]


def test_delivery_review_checks_explicit_work_delivery_without_repeating_the_query(tmp_path):
    cfg = config()
    cfg["input"]["text"] = "请说明返回结果。"
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments)
        return {"structuredContent": {"status": "ok", "data": {"unit": "MW"}}}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    draft = select("agent_work", {"deliver": "The received value has a power unit of MW.", "basis": ["t1_0"]}, "draft")
    run_sdk(tmp_path, cfg, [select(READ, {"key": "series"}), draft, DONE], gateway)
    assert calls == [{"key": "series"}]


def test_delivery_review_preserves_requested_interval(tmp_path):
    cfg = config()
    cfg["input"]["text"] = "按15分钟采样，计算最高值。"

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {
            "temporal_semantics": {"kind": "raw_samples", "sample_minutes": 15}, "point_count": 96}}}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    run_sdk(tmp_path, cfg, [select(READ, {"key": "series"}), DONE], gateway)


def test_delivery_review_accepts_finer_recheck_and_does_not_repeat_reads(tmp_path):
    cfg = config()
    cfg["input"]["text"] = "求全天峰值"
    reads = []

    async def upstream(name, arguments, catalog):
        reads.append(arguments["key"])
        minutes = 15 if len(reads) == 1 else 1
        return {"structuredContent": {"status": "ok", "data": {
            "temporal_semantics": {"kind": "raw_samples", "sample_minutes": minutes},
            "point_count": 1440 // minutes}}}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    run_sdk(tmp_path, cfg, [select(READ, {"key": "coarse"}), DONE,
                            select(READ, {"key": "original"}, "again"), DONE], gateway)
    assert reads == ["coarse", "original"]


def test_pinned_sdk_checkpoint_stops_on_one_decision_and_binds_the_exact_question(tmp_path):
    from capstone_agent.alignment_memory import bind_checkpoint
    claim = SimpleNamespace(attempt=SimpleNamespace(attempt_id=REQUEST.parent_attempt_id),
                            submission={"work_mode": "aligned"})
    args = {"reason": "ambiguity", "summary": "两种归属口径会导致统计范围不同。",
            "decisions": [{"id": "scope", "title": "归属口径", "options": [
                {"id": "dispatch", "label": "调度归属"}, {"id": "admin", "label": "行政归属"}]}]}

    def verify(answer, events):
        end, = [e for e in events if e.get("type") == "tool_execution_end"]
        assert end["toolName"] == "agent_align_checkpoint" and end["isError"] is False
        receipt = {"native_type": end["type"], "task_id": REQUEST.task_id, "is_error": end["isError"],
                   "tool_name": end["toolName"], "tool_call_id": end["toolCallId"]}
        value = {"answer": answer}
        bind_checkpoint(value, claim, "completed", lambda: receipt)
        assert value["alignment_checkpoint_id"] in answer
        assert '"recommended":[]' in answer
        for changed in [None, {**receipt, "is_error": True}, {**receipt, "task_id": "other"},
                        {**receipt, "tool_call_id": "different"}]:
            rejected = dict(value)
            bind_checkpoint(rejected, claim, "completed", lambda: changed)
            assert "alignment_checkpoint_id" not in rejected
        for invalid in [answer.replace("行政归属", "其他口径"), answer + "\n" + answer]:
            rejected = {**value, "answer": invalid}
            bind_checkpoint(rejected, claim, "completed", lambda: receipt)
            assert "alignment_checkpoint_id" not in rejected

    run_sdk(tmp_path, config(), [select("agent_align_checkpoint", args)], on_checkpoint=verify)


def test_sdk_question_crosses_host_http_worker_and_thread_before_continuation(tmp_path, monkeypatch):
    from dataclasses import replace
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.native_hosted_worker import native_runtime_factory
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor
    from capstone_agent.thread_service import InMemoryThreadService
    from capstone_agent.thread_worker import run_pending_attempt
    from test_enterprise_normal_chat import native_executor
    from test_thread_postgres import _snapshot
    from test_thread_work_execution import command

    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    fixture = native_executor()
    received = []

    def run(request, cancelled, emit):
        if received:
            received.append(request)
            return "按新选择继续。", {}
        received.append(request)
        cfg = config()
        cfg["taskId"] = request.task_id
        cfg["alignment"]["attemptId"] = request.parent_attempt_id
        args = {"reason": "ambiguity", "summary": "两种时间窗口会改变分析的覆盖范围。",
                "decisions": [{"id": "window", "title": "范围", "recommended": ["week"], "options": [
                    {"id": "week", "label": "自然周"}, {"id": "day", "label": "当日"}]}]}
        output = []

        def forward(answer, events):
            output.append(answer)
            for event in events:
                if event["type"] in {"tool_execution_start", "tool_execution_end"}:
                    emit(event)

        run_sdk(tmp_path / "sdk", cfg, [select("agent_align_checkpoint", args)], on_checkpoint=forward, task=request)
        return output[0], {}

    host = GeneralPiHost(root=tmp_path / "host", identity=fixture.identity, run_task=run)
    host.capability = fixture.capability
    server = make_server(host, control_token="test-control", address=("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        executor = HttpGeneralPiExecutor(f"http://127.0.0.1:{server.server_port}", identity=host.identity,
            capability=host.capability, control_token="test-control")
        tid = "thr_sdk_question"
        store = InMemoryThreadService(replace(_snapshot(tid), active_model_context=None,
            active_grid_page_id=None, minimum_protocol_version=2))
        store.set_native_executor(executor)
        runtime = native_runtime_factory(executor, research_root=tmp_path / "research", environment={})
        receipt = store.submit_command(command(store, tid, "send_message", "ask",
            payload={"text": QUERY, "work_mode": "aligned"}))
        assert receipt.status == "accepted"
        first = run_pending_attempt(store, runtime, worker_id="native", implementation_family="native")
        assert first and first.status == "completed"
        terminal, = [e for e in store.read_events(tid, 0).events if e.event_type == "attempt_completed"]
        assert terminal.payload["alignment_checkpoint_id"] in first.answer
        selected = {"checkpoint_id": terminal.payload["alignment_checkpoint_id"], "decisions": [
            {"decision_id": "window", "title": "范围", "option_ids": ["day"], "option_labels": ["当日"]}]}
        work = store.snapshot(tid).works[0]
        continued = store.submit_command(command(store, tid, "send_message", "choose",
            work_id=work["work_id"], revision=work["revision"],
            payload={"text": "当日", "work_mode": "aligned", "alignment_response": selected,
                     "source_attempt_id": terminal.attempt_id}))
        assert continued.status == "accepted"
        second = run_pending_attempt(store, runtime, worker_id="native", implementation_family="native")
        assert second and second.answer == "按新选择继续。"
        from capstone_agent.native_task_context import public_document
        continuation = public_document(received[1].native_context)
        assert isinstance(continuation, dict) and continuation["alignment_response"] == selected
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_pinned_sdk_replaces_transcript_with_admitted_observations(tmp_path):
    requests, events, state = run_sdk(tmp_path, config(), [select("read", {"path": "input.txt"}), DONE])
    assert "agent_work" in [row["function"]["name"] for row in requests[0]["tools"]]
    turn = requests[1]["messages"]
    assert all(m["role"] in {"user", "developer", "system", "assistant", "tool"} for m in turn)
    assistants = [m for m in turn if m["role"] == "assistant"]
    assert len(assistants) == 1 and not assistants[0].get("content")
    assert assistants[0]["tool_calls"][0]["function"]["name"] == "read"
    assert json.loads(assistants[0]["tool_calls"][0]["function"]["arguments"]) == {"path": "input.txt"}
    tool_msgs = [m for m in turn if m["role"] == "tool"]
    assert len(tool_msgs) == 1 and "selected file result" in tool_msgs[0]["content"]
    prompt = json.dumps(turn)
    assert "assistant detail for earlier turn" not in prompt
    assert QUERY in prompt and "work_view" in prompt and "selected file result" in prompt
    assert [e["status"] for e in events if e["type"] == "model_request_pool"].count("queued") == 2
    assert len(state["nodes"]) == 1


def test_pinned_sdk_one_decision_drives_three_verified_reads(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "next": "from-" + arguments["key"]}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "first", "version": 0, "tool": READ, "arguments": {"key": "alpha"}},
            {"id": "side", "version": 0, "tool": READ, "arguments": {"key": "beta"}},
            {"id": "follow", "version": 0, "tool": READ, "arguments": {}, "bind": {"key": ["first", "next"]}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert sorted(calls) == ["alpha", "beta", "from-alpha"]
    assert state["read_count"] == 3
    assert all(node["status"] == "ok" for node in state["nodes"].values())
    prompt = json.dumps(requests[1]["messages"])
    assert "from-from-alpha" in prompt and "from-beta" in prompt
    assert "loopback-only" not in prompt


@pytest.mark.parametrize("thin", [True, False])
def test_prior_conversation_is_indexed_with_on_demand_original(tmp_path, thin):
    cfg = config()
    cfg["thinInitialContext"] = thin
    if thin:
        cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load"]
    cfg["context"]["messages"] = [{"role": "assistant", "message_id": "m1",
                                    "content": "Earlier background " * 300 + "distinctive historical detail"}]
    requests, _, _ = run_sdk(tmp_path, cfg, [select("agent_runtime_tools", {"history_index": 0}), DONE])
    assert "earlier_record_count" in json.dumps(requests[0]["messages"])
    assert "distinctive historical detail" not in json.dumps(requests[0]["messages"])
    assert "distinctive historical detail" in json.dumps(requests[1]["messages"])


def test_invalid_graph_and_sibling_tool_are_rejected_together(tmp_path):
    model = select("agent_work", {"changes": [{"id": "q", "kind": "question", "text": "why",
                                              "version": 99, "status": "open"}]})
    model["tool_calls"].append({**select("read", {"path": "input.txt"}, "other")["tool_calls"][0], "index": 1})
    requests, _, state = run_sdk(tmp_path, config(), [model, DONE])
    assert not state["nodes"]
    assert "repair" in json.dumps(requests[1]["messages"])
    assert "selected file result" not in json.dumps(requests[1]["messages"])


def test_missing_typed_output_blocks_only_its_dependent_branch(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "next": 9007199254740993}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "first", "version": 0, "tool": READ, "arguments": {"key": "alpha"}},
            {"id": "other", "version": 0, "tool": READ, "arguments": {"key": "beta"}},
            {"id": "skip", "version": 0, "tool": READ, "arguments": {}, "bind": {"key": ["first", "next"]}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert sorted(calls) == ["alpha", "beta"]
    assert state["nodes"]["skip"]["status"] == "blocked"
    assert "Required output unavailable" in json.dumps(requests[1]["messages"])


def permit(port, seq, claim):
    dispatch = f"request-{seq}"
    port.event(dict(type="model_request_pool", kind="main", status="queued", request_id=dispatch))
    frame = dict(type="work_request", operation="permit", seq=seq,
                 payload=dict(request=claim["request"], digest=claim["digest"], dispatch=dispatch))
    response = port.exchange(frame)
    assert response["result"] == dict(status="permitted", request=claim["request"], dispatch=dispatch)
    saved = port.work.snapshot()
    assert port.exchange(frame) == response and port.work.snapshot() == saved


def test_published_read_permissions_and_tampered_receipt(tmp_path):
    from capstone_agent.data_gateway_mcp import GatewayError
    from capability_agent.runtime.work_graph import InvalidPlan
    cfg = config()
    gateway = gateway_config(cfg, None)
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port
    original = {"type": "work_request", "operation": "next", "payload": {}, "seq": 1}
    result = port.exchange(original)
    assert port.exchange(original) == result
    with pytest.raises(InvalidPlan):
        port.exchange(dict(original, payload={"other": "request"}))
    changes = [{"id": "check", "version": 0, "tool": READ, "arguments": {"key": "root"}}]
    proposal = {"request": result["result"]["request"], "calls": [], "proposal": {"changes": changes}}
    permit(port, 2, result["result"])
    port.exchange(dict(original, operation="choose", payload=proposal, seq=3))
    call, = port.exchange(dict(original, seq=4))["result"]["calls"]
    with pytest.raises(GatewayError):
        port.event({"type": "tool_execution_end", "toolName": READ, "toolCallId": call["request"],
                    "result": {"content": [{"text": "{}"}], "details": {"tool": READ}}})
    assert not port.work.journal.load()["settled"]
    gateway.revoke(REQUEST.task_id)
    active = port.access()
    assert active and not active.grants


@pytest.mark.parametrize("key,value", [("alignment", None), ("inventoryOnly", True),
    ("researchRuntime", {"deepResearch": True}), ("debugTools", {"active": True}),
    ("missionTools", {"active": True}), ("input", {"kind": "image"})])
def test_non_interactive_and_standard_modes_keep_original_runtime(tmp_path, key, value):
    cfg = {**config(), key: value}
    assert configure_work(tmp_path, REQUEST, cfg, None, lambda: False) is None
    assert "workRuntime" not in cfg and "agent_work" not in cfg["applicationPolicy"]["allowed_tools"]
    assert not (tmp_path / "receipts").exists()


def _prior(root, *, checkpoint=False, interrupted=False):
    from hashlib import sha256
    from capstone_agent.general_pi_storage import GeneralPiStorage
    storage = GeneralPiStorage(root / "receipts")
    previous = "case-18"
    task = "pi-" + sha256((previous + "\0conversation").encode()).hexdigest()
    cfg = config()
    cfg["context"]["business_context"] = {"workspace_id": "source-thread"}
    policy = {"work_mode": "aligned", "policy": {"allowed_tools": ["read"]}}
    req = SimpleNamespace(task_id=task, parent_attempt_id=previous, managed_workspace="workspace-1",
                          native_context=policy)
    original = {**vars(req), "business_context": cfg["context"]["business_context"]}
    answer = "Waiting on a decision"
    if checkpoint:
        card = {"schema": "capstone-alignment-checkpoint/2", "source_attempt_id": previous,
                "reason": "ambiguity", "summary": "两种时间窗口会改变分析的覆盖范围。",
                "decisions": [{"id": "window", "title": "范围", "multi_select": False,
                    "recommended": [], "options": [{"id": "day", "label": "当日"}, {"id": "week", "label": "自然周"}]}]}
        material = json.dumps([task, "call-original", card], ensure_ascii=False, separators=(",", ":")).encode()
        card["checkpoint_id"] = "acp_" + sha256(material).hexdigest()[:20]
        answer = "```capstone-alignment-checkpoint\n" + json.dumps(card, ensure_ascii=False) + "\n```"
    port = configure_work(root, req, cfg, None, lambda: False, storage=storage)
    assert port
    choice = port.work.claim()
    port.work.decide(choice["request"], {"changes": [
        {"id": "verify", "version": 0, "kind": "question", "text": "Verify the original unit", "status": "open"}]},
        external=[{"id": "actual", "tool": "agent_align_checkpoint" if checkpoint else "read",
                   "request": "call-original", "fingerprint": "abc"}])
    if interrupted:
        storage.save(original, {"status": "failed", "task_id": task, "parent_attempt_id": previous})
    else:
        port.work.observe("call-original", status="ok", summary="prior secret observation", ref="call-original")
        port.work.deliver({"text": answer, "outcome": "needs_input", "limits": ["verify"]})
        storage.save(original, {"status": "completed", "answer": answer, "task_id": task, "parent_attempt_id": previous})
    cfg = config()
    cfg["context"].update(business_context={"workspace_id": "new-thread"}, task_handoff_selected=True,
                           selected_task_source={"thread_id": "source-thread", "attempt_id": previous})
    if checkpoint:
        cfg["context"]["business_context"]["workspace_id"] = "source-thread"
        cfg["context"].pop("task_handoff_selected")
        response = {"checkpoint_id": json.loads(answer.splitlines()[1])["checkpoint_id"], "decisions": [
            {"decision_id": "window", "title": "范围", "option_ids": ["day"], "option_labels": ["当日"]}]}
        cfg["alignment"]["response"] = response
        policy = {**policy, "selected_task_source": cfg["context"]["selected_task_source"], "alignment_response": response}
    else:
        source = dict(cfg["context"]["selected_task_source"])
        page = {**source, "schema": "capstone-selected-task-records/1", "historical_only": True,
                "events": [], "has_more": False, "next_after": 5, "task_handoff": {
                    "thread_id": source["thread_id"], "work_id": "public-work", "work_revision": 3,
                    "revision_ref": previous, "state": {"revision_ref": previous}, "through_event_seq": 7}}
        policy = {**policy, "selected_task_source": source, "selected_task_records": [page]}
    return storage, port.work.journal.load(), cfg, SimpleNamespace(**vars(REQUEST), native_context=policy)


@pytest.mark.parametrize("change", ["none", "clarification", "different_thread", "wrong_answer", "fake_option",
                                    "missing_selection", "changed_id", "no_response"])
def test_link_admitted_checkpoint_reply_to_the_same_work_without_a_forged_source_field(tmp_path, change):
    storage, original, cfg, request = _prior(tmp_path, checkpoint=True)
    reply = cfg["alignment"]["response"]
    assert "source_attempt_id" not in reply
    if change == "clarification":
        reply.update(decisions=[], note="什么是自然周？")
    if change == "different_thread":
        cfg["context"]["business_context"]["workspace_id"] = "another"
    if change == "wrong_answer":
        reply["decisions"][0]["option_labels"] = ["自然周"]
    if change == "fake_option":
        reply["decisions"][0]["option_ids"] = ["new"]
    if change == "missing_selection":
        request.native_context.pop("selected_task_source")
    if change == "changed_id":
        reply["checkpoint_id"] = "acp_" + "b" * 20
    if change == "no_response":
        cfg["alignment"].pop("response")
    port = configure_work(tmp_path, request, cfg, None, lambda: False, storage=storage)
    assert port
    view = port.exchange({"type": "work_request", "operation": "next", "seq": 1, "payload": {}})["result"]["view"]
    if change in {"none", "clarification"}:
        assert view["reason"] == "handoff" and view["revision"] == 2
        assert view["historical_work"]["response_kind"] == ("selection" if change == "none" else "clarification")
        assert view["historical_work"]["instruction"] == QUERY
        assert view["historical_work"]["judgments"]["verify"]["text"] == "Verify the original unit"
        assert port.work.journal.load()["work_id"] == original["work_id"]
        assert not view["observations"] and not view["eligible_refs"] and "prior secret observation" not in json.dumps(view)
    else:
        assert view["reason"] == "instruction" and "historical_work" not in view
        assert port.work.journal.load()["work_id"] != original["work_id"]


@pytest.mark.parametrize("mission", [False, True])
def test_selected_work_follows_its_owner_across_threads_without_transferring_evidence(tmp_path, monkeypatch, mission):
    import sys
    from capstone_agent.general_pi_storage import GeneralPiStorage
    # The isolated executor cannot import the API or its database entrypoints.
    for module in ("task_handoff", "thread_protocol", "thread_service"):
        monkeypatch.setitem(sys.modules, "capstone_agent." + module, None)
    _, original, cfg, request = _prior(tmp_path)
    if mission:
        request.native_context["selected_task_records"][0]["task_handoff"].update(
            mission_id="mission-8", mission_revision=3)
    reopened = GeneralPiStorage(tmp_path / "receipts")
    port = configure_work(tmp_path, request, cfg, None, lambda: False, storage=reopened)
    assert port
    view = port.exchange({"type": "work_request", "operation": "next", "seq": 1, "payload": {}})["result"]["view"]
    assert view["reason"] == "handoff" and view["revision"] == 2
    assert view["historical_work"]["access"] == dict(records_only=True, transferred_files=False,
                                                   current_resource_count=0, record_pages=1, records_truncated=False)
    assert view["historical_work"]["judgments"]["verify"]["text"] == "Verify the original unit"
    assert not view["observations"] and not view["eligible_refs"] and not view["index"]
    assert "prior secret observation" not in json.dumps(view)
    assert original["work_id"] == port.work.journal.load()["work_id"]
    assert port.work.journal.load()["binding"]["session"] == "new-thread"
    assert not cfg["context"]["messages"]


@pytest.mark.parametrize("change", ["no_selection", "other_workspace", "other_source", "permission", "revision",
                                   "expired", "bad_event", "same_thread", "absent_source", "unselected", "pages",
                                   "page_thread", "attempt", "frozen_thread", "wrong_ref", "state_ref", "work_version",
                                   "watermark", "duplicate", "not_historical", "mode", "work_id", "mission",
                                   "mission_version", "unpaired"])
def test_no_transfer_on_missing_grant_or_changed_source(tmp_path, change):
    import os
    storage, state, cfg, req = _prior(tmp_path)
    task = state["binding"]["lease"]
    folder = storage.root / "work" / task
    native = req.native_context
    page = native["selected_task_records"][0]
    frozen = page["task_handoff"]
    if change == "mode":
        native["work_mode"] = "standard"
    if change == "same_thread":
        cfg["context"]["business_context"]["workspace_id"] = "source-thread"
    if change == "absent_source":
        native.pop("selected_task_source")
    if change == "unselected":
        page.pop("task_handoff")
    if change == "pages":
        native["selected_task_records"] = []
    if change == "page_thread":
        page["thread_id"] = "other"
    if change == "not_historical":
        page["historical_only"] = False
    if change == "attempt":
        page["attempt_id"] = "other"
    if change == "frozen_thread":
        frozen["thread_id"] = "other"
    if change == "wrong_ref":
        frozen["revision_ref"] = "other"
    if change == "state_ref":
        frozen["state"]["revision_ref"] = "other"
    if change == "work_version":
        frozen["work_revision"] = True
    if change == "work_id":
        frozen["work_id"] = "NotValid"
    if change == "mission":
        frozen.update(mission_id="bad id", mission_revision=7)
    if change == "mission_version":
        frozen.update(mission_id="ok", mission_revision=False)
    if change == "unpaired":
        frozen["mission_revision"] = 3
    if change == "watermark":
        frozen["through_event_seq"] = -1
    if change == "duplicate":
        native["selected_task_records"].append(dict(page))
    if change == "no_selection":
        cfg["context"]["task_handoff_selected"] = False
    if change == "other_workspace":
        req.managed_workspace = "other"
    if change == "other_source":
        cfg["context"]["selected_task_source"]["thread_id"] = "changed"
    if change == "permission":
        req.native_context["policy"]["allowed_tools"] = []
    if change == "revision":
        cfg["resourceReferences"] = [{"resource_id": "new"}]
    if change == "expired":
        os.utime(storage.root / "records" / (task + ".json"), (0, 0))
        assert storage.sweep(set()) == {task}
        assert not folder.exists()
    if change == "bad_event":
        (folder / "events.sqlite3").write_bytes(b"invalid")
    port = configure_work(tmp_path, req, cfg, None, lambda: False, storage=storage)
    assert port
    view = port.exchange({"type": "work_request", "operation": "next", "seq": 1, "payload": {}})["result"]["view"]
    assert view["reason"] == "instruction" and not view.get("historical_work")
    assert port.work.journal.load()["work_id"] != state["work_id"]


def test_private_work_storage_quota_rolls_back_before_dispatch(tmp_path):
    from capstone_agent.application_capacity import CapacityExceeded
    from capstone_agent.general_pi_storage import GeneralPiStorage
    storage = GeneralPiStorage(tmp_path / "receipts")
    port = configure_work(tmp_path, REQUEST, config(), None, lambda: False, storage=storage)
    assert port
    state = port.work.snapshot()
    storage.max_bytes = port.work.journal.path.stat().st_size
    with pytest.raises(CapacityExceeded):
        port.supplement("large", "x" * 65536)
    assert port.work.snapshot() == state
    assert not port.supplements
    assert port.work.journal.load(replay=True)["instruction"] == QUERY


@pytest.mark.parametrize("old", [select("read", {"path": "input.txt"}), {"content": "<capstone-answer>Old.</capstone-answer>"},
                                  select("agent_work", {"deliver": "Old.", "basis": ["stale"]})])
def test_user_correction_fences_an_inflight_response_before_dispatch_or_delivery(tmp_path, old):
    streaming, queued = threading.Event(), threading.Event()

    def first():
        streaming.set()
        assert queued.wait(3)
        return old

    def poll():
        if not streaming.is_set() or queued.is_set():
            return []
        queued.set()
        return [{"type": "steer", "instruction_id": "change-1", "text": "Use the revised date."}]

    requests, events, state = run_sdk(tmp_path, config(), [first, DONE], poll=poll)
    assert state["revision"] == 2 and state["result"]["text"] == "Ready."
    assert not state["nodes"]
    assert len([e for e in events if e["type"] == "general_pi_instruction_consumed"]) == 1
    assert not any(e["type"] == "tool_execution_end" and e["isError"] is False for e in events)
    assert "Use the revised date" in json.dumps(requests[1]["messages"])
    followup = json.dumps(requests[1]["messages"])
    assert "progress question" in followup and "continue the original task" in followup
    assert "only affected work" in followup and "ask for confirmation" in followup
    assert "Apply the latest user correction" not in followup
    assert "Old." not in json.dumps(requests[1]["messages"])


def test_unexpected_gap_wakes_decision_before_slow_sibling_and_fences_early_answer(tmp_path):
    cfg = config()
    slow_started, early = threading.Event(), threading.Event()

    async def upstream(name, arguments, catalog):
        if arguments["key"] == "slow":
            slow_started.set()
            assert early.wait(4)
            return {"structuredContent": {"status": "ok", "next": "late observation"}}
        assert slow_started.wait(4)
        return {"structuredContent": {"status": "unavailable", "gaps": ["missing partition"]}}

    def early_answer():
        early.set()
        return {"content": "<capstone-answer>Premature.</capstone-answer>"}

    plan = [{"id": name, "version": 0, "tool": READ, "arguments": {"key": name}} for name in ["slow", "fast"]]
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    requests, events, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), early_answer, DONE], gateway)
    middle, final = [json.dumps(r["messages"]) for r in requests[1:]]
    assert "missing partition" in middle and "late observation" not in middle and "running" in middle
    assert "late observation" in final and "missing partition" in final and "Premature" not in final
    assert state["nodes"]["fast"]["status"] == "gap"
    assert state["nodes"]["slow"]["status"] == "ok"


@pytest.mark.parametrize("late_wait", [False, True])
def test_local_decision_survives_an_independent_join_and_a_late_wait_reply(tmp_path, monkeypatch, late_wait):
    from capability_agent.runtime.work_runtime import Work

    # Use barriers, not sampling delays. The early wait can reach the SDK
    # after the very receipt it was waiting for.
    issued, partial, release, admitted, finish = [threading.Event() for _ in range(5)]
    observed, route = Work.observe, Work.next
    previous, delayed, reads = [], [], []

    def next_step(self, capacity=1):
        step = route(self, capacity)
        if step["action"] == "wait" and not previous:
            previous.append(step)
            issued.set()
        if late_wait and step.get("reason") == "exception" and not delayed:
            delayed.append(previous[0])
            return previous[0]
        return step

    def accept(self, request, **kwargs):
        saved = observed(self, request, **kwargs)
        nodes = self.journal.load()["nodes"]
        if nodes["probe"]["status"] == "partial":
            partial.set()
        if nodes["fields"]["status"] == "ok":
            admitted.set()
        return saved

    monkeypatch.setattr(Work, "next", next_step)
    monkeypatch.setattr(Work, "observe", accept)

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        reads.append(key)
        event = {"probe": issued, "urgent": partial, "fields": release, "tail": finish}[key]
        assert event.wait(5), key
        status = {"probe": "partial", "urgent": "unavailable"}.get(key, "ok")
        return {"structuredContent": {"status": status, "data": {"value": key}}}

    def choose_local():
        release.set()
        assert admitted.wait(5)
        return select("agent_work", {"changes": [{"id": "local", "kind": "hypothesis", "status": "proposed",
                      "text": "The second source may be missing.", "refs": ["urgent"]}]}, "local-choice")

    def review_join():
        finish.set()
        return select("agent_work", {"wait": True}, "wait-tail")

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    targets = {"probe": "a", "fields": "a", "urgent": "b", "tail": "c"}
    decision = select("agent_work", {
        "questions": [{"id": key, "text": "Check " + key} for key in ("a", "b", "c")],
        "changes": [{"id": key, "tool": READ, "arguments": {"key": key}, "targets": [target]}
                    for key, target in targets.items()]})
    requests, _, state = run_sdk(tmp_path, cfg, [decision, choose_local, review_join, DONE], gateway)
    first, second, final = [work_view(r) for r in requests[1:]]
    assert bool(delayed) == late_wait and sorted(reads) == sorted(targets)
    assert first["affected"] == ["b"] and first["decision_need"]["awaiting_related"] == ["probe"]
    assert first["decision_need"]["ready_issues"] == ["urgent"]
    assert second["reason"] == "exception" and second["affected"] == ["a"]
    assert second["decision_need"]["ready_issues"] == ["probe"]
    assert second["decision_need"]["new"] == ["fields"]
    assert second["decision_need"]["pending"] == ["tail"]
    assert final["reason"] == "synthesis" and not final["issues"]
    assert state["nodes"]["local"]["refs"] == ["urgent"] and state["read_count"] == 4


def test_provider_only_sees_decisions_with_durable_permits(tmp_path, monkeypatch):
    from capability_agent.runtime.work_journal import WorkJournal

    sent, committed = [], []
    append = WorkJournal.append

    def record(self, before, after, kind, details):
        seq = append(self, before, after, kind, details)
        if kind == "model_permit":
            committed.append(self)
        return seq

    def received(body):
        # Read from a separate connection while the HTTP request is active.
        state = committed[-1].load(replay=True)
        item = state["claim"]
        assert item["permitted"] is True and item["through"] == work_view(body)["through"]
        sent.append((item["request"], item["dispatch"], item["revision"]))

    monkeypatch.setattr(WorkJournal, "append", record)
    first = select("read", {"path": "input.txt"})
    _, events, state = run_sdk(tmp_path, config(), [first, DONE], on_request=received)
    queued = [e["request_id"] for e in events if e["type"] == "model_request_pool" and e["status"] == "queued"]
    assert len(committed) == len(sent) == len(set(k for k, _, _ in sent)) == 2
    assert [d for _, d, _ in sent] == queued and all(rev == state["revision"] for _, _, rev in sent)


@pytest.mark.parametrize("failure", ["model_queue", "model_permit"])
def test_provider_is_not_called_if_dispatch_persistence_fails(tmp_path, monkeypatch, failure):
    from capability_agent.runtime.work_journal import WorkJournal

    sent, stopped = [], []
    append = WorkJournal.append

    def interrupt(self, before, after, kind, details):
        if kind == failure:
            stopped.append(self)
            raise OSError("Cannot persist dispatch")
        return append(self, before, after, kind, details)

    monkeypatch.setattr(WorkJournal, "append", interrupt)
    with pytest.raises(OSError, match="Cannot persist dispatch"):
        run_sdk(tmp_path, config(), [DONE], on_request=sent.append)
    assert not sent and len(stopped) == 1
    current = stopped[0].load(replay=True)
    assert current["model_count"] == 1 and current["status"] == "active"
    assert "permitted" not in current["claim"]


def test_only_confirmed_unsent_work_reenters_the_sdk_without_a_provider_retry(tmp_path, monkeypatch):
    from capability_agent.runtime.work_runtime import Work

    authorizations = []
    original = Work.permit_dispatch

    def changed(self, request, dispatch, view_digest):
        authorizations.append((request, dispatch))
        if len(authorizations) == 1:
            # Simulate the host retiring a queued view. The Kernel tests
            # exercise concurrent inputs and actual ownership checks.
            self.fail_model(request, "confirmed_not_sent")
            return False
        return original(self, request, dispatch, view_digest)

    monkeypatch.setattr(Work, "permit_dispatch", changed)
    requests, _, state = run_sdk(tmp_path, config(), [DONE], unsent=1)
    assert len(requests) == 1 and work_view(requests[0])["reason"] == "retry"
    assert len({r for r, _ in authorizations}) == len({d for _, d in authorizations}) == 2
    assert state["result"]["text"] == "Ready."


def test_pending_user_correction_supersedes_permitted_but_unsent_request(tmp_path, monkeypatch):
    from capability_agent.runtime.work_runtime import Work

    # Make the next instruction poll due immediately after queue registration.
    # The real instruction frame must reach Pi before the permit reply.
    original, clock = Work.bind_dispatch, general_pi_executor.time
    queued, sent = [], []

    class PollClock:
        def monotonic(self):
            return clock.monotonic() + (1 if queued else 0)

        def __getattr__(self, key):
            return getattr(clock, key)

    def register(self, request, dispatch):
        original(self, request, dispatch)
        queued.append(dispatch)

    def poll():
        if len(queued) != 1 or sent:
            return []
        sent.append("new-instruction")
        return [{"type": "steer", "instruction_id": sent[0], "text": "Use the revised period."}]

    monkeypatch.setattr(general_pi_executor, "time", PollClock())
    monkeypatch.setattr(Work, "bind_dispatch", register)
    requests, events, state = run_sdk(tmp_path, config(), [DONE], poll=poll, unsent=1)
    assert len(queued) == len(set(queued)) == 2 and state["revision"] == 2
    assert len(requests) == 1 and work_view(requests[0])["reason"] == "correction"
    assert "revised period" in json.dumps(requests[0]["messages"])
    assert [e["instruction_id"] for e in events if e["type"] == "general_pi_instruction_consumed"] == sent


def test_provider_failure_after_dispatch_cannot_take_the_unsent_path(tmp_path, monkeypatch):
    from capability_agent.runtime.work_runtime import Work

    sent, work = [], []
    original = Work.permit_dispatch

    def authorize(self, request, dispatch, view_digest):
        result = original(self, request, dispatch, view_digest)
        work.append(self)
        return result

    monkeypatch.setattr(Work, "permit_dispatch", authorize)
    # The loopback provider rejects any request beyond its registered replies.
    with pytest.raises(RuntimeError):
        run_sdk(tmp_path, config(), [], on_request=sent.append)
    assert len(sent) == len(work) == 1
    state = work[0].journal.load(replay=True)
    assert state["model_count"] == 1 and state["claim"]["permitted"]
    assert work[0].next() == {"action": "wait", "requests": [state["claim"]["request"]]}


@pytest.mark.parametrize("guard", [False, True])
def test_selected_independent_reads_progress_during_local_model_call(tmp_path, monkeypatch, guard):
    from capability_agent.runtime.work_runtime import Work

    started, complete = threading.Event(), threading.Event()
    reads, dispatches, observed = [], [], Work.observe

    def admitted(self, request, **kwargs):
        result = observed(self, request, **kwargs)
        state = self.journal.load()
        if state["nodes"]["last"]["status"] == "ok" and state["claim"]:
            dispatches.append((state["claim"]["dispatch"], state["model_count"]))
            complete.set()
        return result

    monkeypatch.setattr(Work, "observe", admitted)

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        if key == "source":
            assert started.wait(5)
        reads.append(key)
        missing = key == "issue" or guard and key == "source"
        return {"structuredContent": {"status": "unavailable" if missing else "ok",
                                      "data": {"value": key}, "gaps": ["missing"] if missing else []}}

    def decide():
        started.set()
        assert complete.wait(5), "The preselected reads are waiting for an independent model decision"
        return select("agent_work", {"changes": [{"id": "detail", "kind": "hypothesis", "status": "proposed",
                      "text": "The first scope may be incomplete.", "refs": ["issue"]}]}, "local")

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    actions = [{"id": key, "tool": READ, "arguments": {"key": key}, "targets": ["a" if key == "issue" else "b"]}
               for key in ("issue", "source", "then", "last")]
    if guard:
        actions[2]["when"] = {"source": "gap"}
    else:
        actions[2]["depends"] = ["source"]
    actions[3]["depends"] = ["then"]
    choose = select("agent_work", {"questions": [{"id": k, "text": "Check " + k} for k in ("a", "b")],
                                   "changes": actions})
    requests, _, state = run_sdk(tmp_path, cfg, [choose, decide, DONE], gateway)
    local, final = [work_view(item) for item in requests[1:]]
    assert local["decision_need"]["continuing"] == ["last", "then"]
    assert local["affected"] == ["a"] and local["decision_need"]["pending"] == ["source"]
    assert set(local["eligible_refs"]) == {"issue"}
    assert dispatches == [("request-2", 2)]
    assert reads == ["issue", "source", "then", "last"]
    assert state["read_count"] == 4 and state["model_count"] == 3
    assert state["nodes"]["detail"]["refs"] == ["issue"]
    assert final["reason"] == "synthesis" and final["decision_need"]["new"] == ["source", "then", "last"]


def test_steering_during_local_model_call_stops_independent_dispatch(tmp_path, monkeypatch):
    from capability_agent.runtime.work_runtime import Work

    started, submitted, release, settled = [threading.Event() for _ in range(4)]
    reads, observe = [], Work.observe

    def admitted(self, request, **kwargs):
        result = observe(self, request, **kwargs)
        if self.journal.load()["nodes"]["source"]["status"] == "ok":
            settled.set()
        return result

    def poll():
        if not started.is_set():
            return []
        if submitted.is_set():
            # The previous poll has already written the instruction to Pi.
            release.set()
            return []
        submitted.set()
        return [{"type": "steer", "instruction_id": "stop-early", "text": "Use the new scope only."}]

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        if key == "source":
            assert release.wait(5)
        reads.append(key)
        if key == "issue":
            return {"structuredContent": {"status": "unavailable", "gaps": ["missing"]}}
        return {"structuredContent": {"status": "ok", "data": {"value": key}}}

    def original():
        started.set()
        assert settled.wait(5)
        return select("agent_work", {"changes": [{"id": "stale", "tool": READ, "arguments": {"key": "old"}}]})

    monkeypatch.setattr(Work, "observe", admitted)
    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    choose = select("agent_work", {"questions": [{"id": k, "text": "Check " + k} for k in ("a", "b")],
        "changes": [{"id": "issue", "tool": READ, "arguments": {"key": "issue"}, "targets": ["a"]},
                    {"id": "source", "tool": READ, "arguments": {"key": "source"}, "targets": ["b"]},
                    {"id": "later", "tool": READ, "arguments": {"key": "later"}, "targets": ["b"],
                     "depends": ["source"]}]})
    requests, events, state = run_sdk(tmp_path, cfg, [choose, original, DONE], gateway, poll=poll)
    assert work_view(requests[1])["decision_need"]["continuing"] == ["later"]
    assert reads == ["issue", "source"] and "stale" not in state["nodes"]
    assert state["read_count"] == 2 and state["nodes"]["later"]["status"] == "invalidated"
    assert work_view(requests[-1])["reason"] == "correction" and state["revision"] == 2
    assert sum(e.get("type") == "general_pi_instruction_consumed" for e in events) == 1


def test_correction_blocks_only_unconfirmed_action_until_trusted_late_receipt(tmp_path):
    port = configure_work(tmp_path, REQUEST, config(), None, lambda: False)
    assert port

    def exchange(seq, operation, **payload):
        return port.exchange(dict(type="work_request", seq=seq, operation=operation, payload=payload))["result"]

    call = dict(tool="write", id="first-write", fingerprint="write-args")
    first = exchange(1, "next")
    permit(port, 2, first)
    assert exchange(3, "choose", request=first["request"], calls=[call], proposal={})["accepted"]
    port.supplement("change", "Check the inputs before doing anything else.")
    second = exchange(4, "next")
    assert second["view"]["decision_need"]["unconfirmed_direct"] == 1
    assert "write-args" not in json.dumps(second["view"])
    permit(port, 5, second)
    blocked = exchange(6, "choose", request=second["request"], calls=[dict(call, id="duplicate")], proposal={})
    assert not blocked["accepted"] and "unconfirmed" in blocked["diagnostic"]
    assert not port.calls
    old = dict(type="tool_execution_end", toolName="write", toolCallId=call["id"], isError=False,
               result={"content": [{"type": "text", "text": "old private result"}]})
    for wrong in (dict(old, toolName="read"), dict(old, isError=True), dict(old, result={})):
        port.event(wrong)
        assert port.work.journal.load()["retired_direct"]
    third = exchange(7, "next")
    permit(port, 8, third)
    assert exchange(9, "choose", request=third["request"], proposal={},
                    calls=[dict(id="check", tool="read", fingerprint="independent")])["accepted"]
    port.event(old)
    port.event(old)
    port.event(dict(old, toolName="read", toolCallId="check", result={"content": [{"type": "text", "text": "ok"}]}))
    assert not port.work.journal.load()["retired_direct"]
    last = exchange(10, "next")
    assert "unconfirmed_direct" not in last["view"]["decision_need"]
    assert "old private result" not in json.dumps(port.work.journal.load())
    assert list(last["view"]["eligible_refs"]) == [next(key for key, node in port.work.journal.load()["nodes"].items()
                                                     if node.get("request") == "check")]
    permit(port, 11, last)
    assert exchange(12, "choose", request=last["request"], calls=[dict(call, id="verified")], proposal={})["accepted"]


@pytest.mark.parametrize("legacy_order", [False, True])
def test_selected_interrupted_work_keeps_only_a_host_guard(tmp_path, legacy_order):
    storage, old, cfg, req = _prior(tmp_path, interrupted=True)
    port = configure_work(tmp_path, req, cfg, None, lambda: False, storage=storage)
    assert port
    first = port.exchange(dict(type="work_request", seq=1, operation="next", payload={}))["result"]
    view = first["view"]
    assert view["reason"] == "handoff" and view["historical_work"]["unconfirmed_requests"] == 1
    assert view["historical_work"]["recovery"] == dict(reads=0, direct=1, model="none", unconfirmed=1)
    assert not view["eligible_refs"] and not view["observations"]
    assert old["work_id"] == port.work.journal.load()["work_id"]
    [guard] = port.work.journal.load()["prior_direct"]
    assert not any(hidden in json.dumps(view) for hidden in (guard, "call-original", '"abc"'))
    permit(port, 2, first)
    call = dict(tool="read", id="retry", fingerprint="abc")
    if legacy_order:
        call.update(fingerprint="ordered", original_fingerprint="abc")
    refused = port.exchange(dict(type="work_request", seq=3, operation="choose",
                            payload=dict(request=first["request"], calls=[call], proposal={})))["result"]
    assert not refused["accepted"] and "unconfirmed" in refused["diagnostic"]
    assert not port.calls


def test_sdk_direct_argument_guard_ignores_object_order_after_confirmation(tmp_path):
    calls = [select("read", {"path": "input.txt", "offset": 1, "limit": 1}, "one"),
             select("read", {"limit": 1, "offset": 1, "path": "input.txt"}, "two")]
    _, _, state = run_sdk(tmp_path, config(), [*calls, DONE])
    rows = [node for node in state["nodes"].values() if node["kind"] == "external"]
    assert len(rows) == 2 and all(row["status"] == "ok" for row in rows)
    assert rows[0]["fingerprint"] == rows[1]["fingerprint"]
    assert all("original_fingerprint" not in row for row in rows)


@pytest.mark.parametrize("path", ["direct", "read"])
@pytest.mark.parametrize("condition", ["verified", "altered", "revoked", "failed"])
def test_superseded_gateway_action_requires_an_admitted_success(tmp_path, condition, path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "failed" if condition == "failed" else "ok", "next": "private"}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port
    first = port.exchange(dict(type="work_request", seq=1, operation="next", payload={}))["result"]
    permit(port, 2, first)
    action = dict(tool=READ, id="original", fingerprint="immutable")
    args = {"key": "a"}
    plan = {"changes": [dict(id="check", version=0, tool=READ, arguments=args)]}
    payload = dict(request=first["request"], calls=[action] if path == "direct" else [],
                   proposal={} if path == "direct" else plan)
    assert port.exchange(dict(type="work_request", seq=3, operation="choose", payload=payload))["result"]["accepted"]
    call_id = "original"
    if path == "read":
        dispatched = port.exchange(dict(type="work_request", seq=4, operation="next", payload={}))
        call_id = dispatched["result"]["calls"][0]["request"]
    packet = asyncio.run(gateway.call(REQUEST.task_id, dict(name=READ, call_id=call_id, arguments=args)))
    port.supplement("new", "Review the updated requirements.")
    if condition == "revoked":
        gateway.revoke(REQUEST.task_id)
    text = packet["result_json"] if condition != "altered" else "{}"
    port.event(dict(type="tool_execution_end", toolName=READ, toolCallId=call_id, isError=False,
                    result={"content": [{"type": "text", "text": text}], "details": packet["observation"]}))
    state = port.work.journal.load(replay=True)
    assert bool(state["retired_direct"] if path == "direct" else state["unresolved"]) == (condition != "verified")
    assert "private" not in json.dumps(state)
    current = port.exchange(dict(type="work_request", seq=port.sequence + 1, operation="next", payload={}))["result"]["view"]
    assert not current["observations"] and not current["eligible_refs"]
    assert current["decision_need"].get("unconfirmed_direct", 0) == int(path == "direct" and condition != "verified")


def rejected_call(i):
    return select("agent_work", {"deliver": "Private invalid draft", "basis": ["missing"]}, f"bad-{i}")


def test_stalled_repair_ends_with_a_host_reply_and_no_extra_request(tmp_path, monkeypatch):
    from capstone_agent import native_work as nw

    read = select("read", {"path": "input.txt"}, "original")
    unblocked_requests, _, unblocked_state = run_sdk(
        tmp_path / "unblocked", config(), [read, *(rejected_call(i) for i in range(3)), DONE])
    assert unblocked_state["result"]["outcome"] == "complete"
    assert [work_view(r)["reason"] for r in unblocked_requests] == [
        "instruction", "synthesis", "repair", "replan", "replan"]
    assert work_view(unblocked_requests[-1])["decision_need"]["recovery"]["attempts"] == 3
    assert "Private invalid draft" not in json.dumps(unblocked_state)

    real_work = nw.Work
    monkeypatch.setattr(nw, "Work", lambda journal, access, **kw: real_work(journal, access, **{**kw, "max_models": 4}))
    returned = []

    def verify(answer, events):
        returned.append(answer)
        assert "模型调用上限" in answer and "已保存" in answer and "继续" in answer
        assert "Private" not in answer and "missing" not in answer
        assert not any(e.get("type") == "reader_update" and "Private" in str(e) for e in events)

    requests, events, state = run_sdk(tmp_path / "budget", config(), [read, *(rejected_call(i) for i in range(3))],
                                      on_checkpoint=verify)
    assert state["result"]["outcome"] == "limited" and not state["result"]["references"]
    assert returned == [state["result"]["text"]]
    assert state["nodes"]["t1_0"]["receipt"]["ref"] == "original"
    assert "Private invalid draft" not in json.dumps(state)
    assert [work_view(r)["reason"] for r in requests] == ["instruction", "synthesis", "repair", "replan"]
    assert work_view(requests[-1])["decision_need"]["recovery"]["repeated"] is True
    assert sum(e.get("type") == "model_request_pool" and e.get("status") == "queued" for e in events) == 4


def test_alternative_can_make_progress_after_rejection_without_publishing_the_draft(tmp_path):
    read = select("read", {"path": "input.txt"}, "another")
    requests, _, state = run_sdk(tmp_path, config(), [rejected_call(1), rejected_call(2), read, rejected_call(3), DONE])
    views = [work_view(r) for r in requests]
    assert [v["reason"] for v in views] == ["instruction", "repair", "replan", "synthesis", "repair"]
    assert views[-1]["decision_need"]["recovery"]["stage"] == "correct"
    assert views[-1]["eligible_refs"] == list(state["nodes"])
    assert len(state["nodes"]) == 1
    assert state["result"]["outcome"] == "complete"
    assert "Private invalid draft" not in json.dumps(views)


def test_work_inspection_menu_tracks_admitted_originals_instead_of_all_tools(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"key": "registered"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    read = select("read", {"path": "input.txt"}, "local")
    inspect = select("agent_work", {"inspect": [{"node": "t1_0", "pointer": "/data"}]}, "wrong")
    requests, _, state = run_sdk(tmp_path, cfg, [read, inspect, select(READ, {"key": "ok"}, "remote"), DONE], gateway)
    options = [next(t["function"]["parameters"]["properties"] for t in r["tools"]
                    if t["function"]["name"] == "agent_work") for r in requests]
    assert all("inspect" not in properties for properties in options[:-1])
    assert "inspect" in options[-1]
    assert "not an issued field source" in work_view(requests[2])["diagnostic"]
    assert state["read_count"] == 0 and len(state["nodes"]) == 2


def test_pending_user_update_wins_at_the_host_limit_boundary(tmp_path, monkeypatch):
    from capstone_agent.native_work import NativeWork

    original = NativeWork._next
    ready = False
    sent = False

    def limited(self):
        nonlocal ready
        snap = self.work.snapshot()
        if not ready and snap["model_count"] >= 3:
            ready = True
            return {"action": "limited", "reason": "model_budget", "through": snap["seq"]}
        return original(self)

    def poll():
        nonlocal sent
        if not ready or sent:
            return []
        sent = True
        return [{"type": "steer", "instruction_id": "updated", "text": "Use the updated scope."}]

    monkeypatch.setattr(NativeWork, "_next", limited)
    requests, _, state = run_sdk(tmp_path, config(), [*(rejected_call(i) for i in range(3)), DONE], poll=poll)
    assert sent and state["revision"] == 2 and state["result"]["outcome"] == "complete"
    assert work_view(requests[-1])["reason"] == "correction"
    assert state["instruction"].endswith("Use the updated scope.")
    assert "recovery" not in work_view(requests[-1])["decision_need"]


@pytest.mark.parametrize("follow", ["reuse", "consumer", "another_input"])
def test_previously_seen_plan_cannot_generate_new_work_by_renaming_a_read(tmp_path, follow):
    outgoing = []

    async def upstream(name, arguments, catalog):
        outgoing.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"key": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))

    def plan(node, key="original", *rest):
        row = dict(id=node, tool=READ, arguments={"key": key})
        return select("agent_work", {"changes": [row, *rest]}, node)

    next_choice = {"reuse": plan("another"),
                   "consumer": plan("another", "original", dict(id="next", tool=READ,
                                                              arguments={"key": "other"}, depends=["another"])),
                   "another_input": plan("another", "other")}
    requests, _, state = run_sdk(tmp_path, cfg, [plan("first"), plan("second"), next_choice[follow], DONE], gateway)
    review = work_view(requests[2])
    assert review["reason"] == "reconsider"
    assert review["decision_need"]["new"] == [] and review["decision_need"]["reused"] == ["second"]
    assert "agent_observation_read" in [t["function"]["name"] for t in requests[2]["tools"]]
    after = work_view(requests[-1])
    if follow == "reuse":
        assert outgoing == ["original"] and set(state["nodes"]) == {"first", "second"}
        assert after["reason"] == "repair" and "already visible" in after["diagnostic"]
    else:
        assert outgoing == ["original", "other"] and "another" in state["nodes"]
        assert after["reason"] == "synthesis" and "recovery" not in after["decision_need"]
    assert state["read_count"] == len(outgoing)


@pytest.mark.parametrize("stage,left", [("investigating", 2), ("exhausted", 0)])
def test_workspace_diagnosis_is_a_limit_not_a_new_instruction(tmp_path, stage, left):
    port = configure_work(tmp_path, REQUEST, config(), None, lambda: False)
    assert port

    def exchange(seq, operation, **payload):
        return port.exchange(dict(type="work_request", seq=seq, operation=operation, payload=payload))["result"]

    first = exchange(1, "next")
    permit(port, 2, first)
    calls = [dict(tool=tool, id=call, fingerprint=call) for tool, call in
             (("read", "missing"), ("bash", "independent"), ("read", "document"))]
    assert exchange(3, "choose", request=first["request"], calls=calls, proposal={})["accepted"]
    workspace = tmp_path.resolve() / "tasks" / REQUEST.task_id
    diagnostic = dict(status=stage, remaining_probes=left, scope_ref="host-private",
                      reason="Legacy advice to diagnose again.")
    error = f"ENOENT: no such file or directory, access '{workspace}/materials/input.txt'"
    original = dict(type="tool_execution_end", toolName="read", toolCallId="missing", isError=True,
                    result={"content": [{"type": "text", "text": error}, {"type": "text", "text": diagnostic["reason"]}],
                            "details": {"diagnosis": diagnostic}})
    saved = json.dumps(original)
    port.event(original)
    assert json.dumps(original) == saved
    assert port.work.next() == {"action": "model", "reason": "exception"}
    # Do not rewrite a matching literal in a user document or a different path.
    other = str(workspace.parent) + "-archive"
    body = f"ENOENT appears in this document. {workspace}\n{diagnostic['reason']}"
    for call, content in ((calls[1], f"{workspace}/report.txt\n{workspace.parent}\n{other}"), (calls[2], body)):
        port.event(dict(type="tool_execution_end", toolName=call["tool"], toolCallId=call["id"], isError=False,
                        result={"content": [{"type": "text", "text": content}]}))
    view = exchange(4, "next")["view"]
    assert view["reason"] == "exception"
    bad, = view["diagnostic_refs"]
    assert set(view["eligible_refs"]) == {"t1_1", "t1_2"}
    limit = view["limits"][bad]["diagnostic"]
    assert "materials/input.txt" in limit and "not found" in limit
    assert all(term not in limit for term in ("ENOENT", str(workspace), diagnostic["reason"], "host-private"))
    assert view["index"][bad]["outline"]["diagnosis"] == {"status": stage, "remaining_probes": left}
    assert view["index"][bad]["outline"]["file_access"] == {"scope": "current_workspace", "status": "not_found"}
    shell = view["observations"]["t1_1"]["summary"]
    assert "./report.txt" in shell and other in shell and str(workspace.parent) not in shell.splitlines()
    assert view["observations"]["t1_2"]["summary"] == body
    assert port.work.journal.load(replay=True) == port.work.journal.load()


def test_sdk_exposes_a_workspace_limit_and_keeps_the_original_diagnostic(tmp_path):
    workspace = tmp_path / "tasks" / REQUEST.task_id
    requests, events, state = run_sdk(tmp_path, config(), [
        select("read", {"path": "missing-file.md"}, "no-file"),
        select("read", {"path": "input.txt"}, "actual-file"), DONE], workspace=workspace)
    event, = [e for e in events if e["type"] == "tool_execution_end" and e["toolCallId"] == "no-file"]
    assert event["isError"] and "ENOENT" in json.dumps(event)
    assert str(workspace.resolve()) in json.dumps(event)
    view = work_view(requests[1])
    assert view["reason"] == "exception" and not view["eligible_refs"]
    key, = view["diagnostic_refs"]
    assert "missing-file.md" in view["limits"][key]["diagnostic"]
    assert view["index"][key]["outline"]["file_access"]["scope"] == "current_workspace"
    assert all(term not in json.dumps(view) for term in ("ENOENT", str(workspace.resolve())))
    final = work_view(requests[-1])
    assert final["reason"] == "synthesis" and "selected file result" in json.dumps(final["observations"])
    assert key not in final["eligible_refs"] and state["nodes"][key]["status"] == "error"


@pytest.mark.parametrize("tool,code,expected", [
    ("read", "EACCES", "denied"), ("read", "EPERM", "denied"), ("read", "ENOENT", "not_found"),
    ("read", "EIO", None), ("bash", "ENOENT", None),
])
def test_only_a_native_workspace_read_can_report_a_local_access_limit(tmp_path, tool, code, expected):
    from capstone_agent.native_work import _workspace_preview
    workspace = tmp_path / "tasks" / "active"
    message = f"{code}: operation failed, open '{workspace}/file.txt'"
    parts, outline = _workspace_preview({}, [message], workspace, failed=True, tool=tool)
    assert str(workspace) not in parts[0]
    if expected:
        assert outline == {"file_access": {"scope": "current_workspace", "status": expected}}
        assert code not in parts[0]
    else:
        assert outline is None and code in parts[0]
    for path in (workspace.parent / "other", workspace / "..", workspace.parent.parent / "tasks-archive"):
        outside = message.replace(str(workspace), str(path))
        _, outline = _workspace_preview({}, [outside], workspace, failed=True, tool=tool)
        assert outline is None


def test_unmatched_diagnostic_or_unknown_effect_does_not_remove_native_output(tmp_path):
    from capstone_agent.native_work import _workspace_preview
    notes = ["An independent result", "The effect has not been confirmed."]
    for details in (None, {"diagnosis": {"reason": notes[-1], "status": "unknown", "remaining_probes": 0}},
                    {"diagnosis": {"reason": "Other text", "status": "investigating", "remaining_probes": 1}},
                    {"diagnosis": {"reason": notes[-1], "status": "exhausted", "remaining_probes": False}}):
        parts, outline = _workspace_preview({"details": details}, notes, tmp_path, failed=True, tool="bash")
        assert parts == notes and outline is None


def test_conditional_fallback_and_reuse_do_not_wake_model(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        calls.append(key)
        return {"structuredContent": {"status": "unavailable" if key == "main" else "ok", "next": key}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "check", "version": 0, "tool": READ, "arguments": {"key": "main"}},
            {"id": "fallback", "version": 0, "tool": READ, "arguments": {"key": "alternate"},
             "when": {"check": "gap"}},
            {"id": "also", "version": 0, "tool": READ, "arguments": {"key": "alternate"},
             "when": {"check": "gap"}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert calls == ["main", "alternate"] and state["read_count"] == 2
    assert state["nodes"]["fallback"]["request"] == state["nodes"]["also"]["request"]
    assert "alternate" in json.dumps(requests[1]["messages"])


def work_view(body):
    for message in body["messages"]:
        if message["role"] != "user":
            continue
        content = message["content"]
        for part in ([{"text": content}] if isinstance(content, str) else content):
            value = part.get("text", "")
            if value.startswith('{"work_view":'):
                return json.JSONDecoder().raw_decode(value)[0]["work_view"]
    raise AssertionError("Missing decision view")


def test_original_is_verified_but_only_the_issued_projection_reaches_decisions(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        source = {"status": "ok", "data": {"catalog_id": "observed-id", "entries": ["payload" * 5000],
                                          "end_marker": "only-in-original"}}
        return {"content": [{"type": "text", "text": json.dumps(source)}], "structuredContent": source}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    responses = [select(READ, {"key": "exact-query"}, "known_source"),
                 select("agent_work", {"decision": "Check the last field"}, "another"),
                 select("agent_observation_read", {"observation_ref": "known_source",
                                                    "pointer": "/data/end_marker"}, "saved_field"), DONE]
    requests, events, state = run_sdk(tmp_path, cfg, responses, gateway)
    assert calls == ["exact-query"]
    assert not any("work_preview" in event for event in events)
    original = next(e for e in events if e["type"] == "tool_execution_end" and e["toolName"] == READ)
    assert "only-in-original" in original["result"]["content"][0]["text"]
    first = work_view(requests[1])
    key, = first["observations"]
    body = first["observations"][key]["summary"]
    assert body["observation_ref"] == "known_source"
    assert body["result"]["preview_truncated"] and "full_result" not in body["result"]
    assert "payload" * 5000 not in json.dumps(first)
    later = work_view(requests[2])
    assert key in later["observations"]  # A new question has not reviewed the original.
    entry = later["index"][key]
    assert entry["tool"] == READ and "exact-query" in entry["outline"]["query_excerpt"]
    assert "observed-id" in entry["outline"]["result_excerpt"]
    assert entry["outline"]["observation_ref"] == "known_source"
    assert "only-in-original" in json.dumps(work_view(requests[3])["observations"])
    assert state["nodes"][key]["receipt"]["ref"] == "known_source"


@pytest.mark.parametrize("thin", [False, True])
def test_active_reads_use_the_work_catalog_and_retain_model_choices(tmp_path, thin):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "next": "next-" + arguments["key"]}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["thinInitialContext"] = thin
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["dataGateway"]["catalog"]["entry_tools"] = [READ]
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    initial = select("agent_work", {"decision": "Check two candidates", "changes": [
        {"id": "a", "tool": READ, "arguments": {"key": "north"}},
        {"id": "b", "tool": READ, "arguments": {"key": "south"}}]})
    follow = select("agent_work", {"decision": "Select north", "basis": ["a"], "changes": [
        {"id": "c", "tool": READ, "arguments": {}, "bind": {"key": ["a", "next"]}}]}, "call_two")
    requests, _, state = run_sdk(tmp_path, cfg, [initial, follow, DONE], gateway)
    menu = {row["function"]["name"]: row["function"] for row in requests[0]["tools"]}
    assert READ in menu and READ in menu["agent_work"]["description"]
    assert menu[READ]["parameters"]["required"] == ["key"]
    assert '"required":["key"]' not in menu["agent_work"]["description"]
    assert "agent_tool_search" in menu and "agent_tool_load" in menu and "agent_align_checkpoint" in menu
    assert sorted(calls) == ["next-north", "north", "south"]
    assert state["read_count"] == 3
    final = work_view(requests[-1])
    assert any(item["text"] == "Select north" and item["refs"] == ["a"] for item in final["objects"].values())
    assert "next-next-north" in json.dumps(final["observations"])


def test_planned_reads_cannot_assume_old_versions_or_unverified_findings(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok"}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    original = {"id": "a", "tool": READ, "arguments": {"key": "first"}}
    first = select("agent_work", {"changes": [original]})
    stale = select("agent_work", {"changes": [dict(original, arguments={"key": "second"})]}, "call_two")
    forged = select("agent_work", {"decision": "Unverified", "basis": ["absent"],
                                   "changes": [{**original, "id": "b"}]}, "call_three")
    requests, _, state = run_sdk(tmp_path, cfg, [first, stale, forged, DONE], gateway)
    assert calls == ["first"]
    assert work_view(requests[2])["diagnostic"] == "Stale node version"
    assert work_view(requests[3])["reason"] == "replan"
    assert work_view(requests[3])["decision_need"]["recovery"]["repeated"] is False
    assert list(state["nodes"]) == ["a"]


def test_decision_options_are_publication_data_only_and_never_authorize_a_read():
    from capstone_agent.data_gateway_relay import work_capability_options

    def tool(owner, purpose):
        return {"description": purpose, "progressive": {"provider_id": owner, "toolset_id": "records"},
                "inputSchema": {"private_schema_field": "hidden"}, "usage": {"unpublished": "hidden"}}
    tools = {"b": tool("second", "List available records. Check releases first."),
             "a": tool("first", "按业务对象读取记录。必须先核对版本。"),
             "z": tool("withheld", "Outside the task.")}
    catalog = {"tools": tools, "revision": "snapshot-10", "providers": [
        {"id": "first", "preference": ["current"], "fallback": [{"order": 1, "tools": ["a"]}],
         "self_description": {"runtime_rules": {"scope": "Use the approved period only."}}},
        {"id": "withheld", "self_description": {"runtime_rules": {"scope": "hidden"}}}]}
    view = work_capability_options(catalog, {"a", "b"})
    assert view and view["revision"] == "snapshot-10"
    assert view["providers"] == [catalog["providers"][0]]
    assert view["groups"] == [
        {"provider": "first", "toolset": "records", "purposes": {"a": "按业务对象读取记录。"}},
        {"provider": "second", "toolset": "records", "purposes": {"b": "List available records."}}]
    assert "hidden" not in str(view) and "withheld" not in str(view)
    assert "private_schema_field" not in str(view) and "unpublished" not in str(view)
    assert not work_capability_options(catalog, set())
    assert work_capability_options({**catalog, "tools": dict(reversed(tools.items()))}, {"a", "b"}) == view
    assert "必须先核对版本" in tools["a"]["description"]


def test_decision_options_fold_by_whole_index_without_cherry_picking_or_guessing_scope():
    from capstone_agent.data_gateway_relay import work_capability_options
    tools = {f"item{i}": {"description": "业务" * 75 + "。", "progressive": {"provider_id": "catalog"}}
             for i in range(500)}
    catalog = {"tools": tools, "revision": "v1", "providers": [{"id": "catalog"}]}
    compact = work_capability_options(catalog, set(tools))
    assert compact and compact["groups"] == [{"provider": "catalog", "names": sorted(tools)}]
    assert len(json.dumps(compact, ensure_ascii=False).encode()) <= 24576
    catalog["providers"][0]["self_description"] = {"runtime_rules": {"contract": "X" * 30000}}
    compact = work_capability_options(catalog, set(tools))
    assert compact and compact["rules_omitted"] and "providers" not in compact
    assert "X" not in str(compact) and "item499" in str(compact)
    huge = {f"item{i}": {"description": "record"} for i in range(3000)}
    last = work_capability_options({"tools": huge, "revision": "v2"}, set(huge))
    assert last == {"revision": "v2", "count": 3000, "index_omitted": True}


def test_revoked_publication_cannot_supply_navigation_to_a_later_decision(tmp_path):
    cfg = config()
    gateway = gateway_config(cfg, None)
    cfg["thinInitialContext"] = True
    cfg["dataGateway"]["onDemandTools"] = True
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port
    initial = port.exchange({"type": "work_request", "operation": "next", "seq": 1, "payload": {}})["result"]
    assert initial["view"]["capabilities"]["count"] == 1
    permit(port, 2, initial)
    port.work.reject(initial["request"], "Review available paths")
    gateway.revoke(REQUEST.task_id)
    later = port.exchange({"type": "work_request", "operation": "next", "seq": 3, "payload": {}})["result"]
    assert "capabilities" not in later["view"] and READ not in later["view"]["grants"]


@pytest.mark.parametrize("finish", ["read", "plain", "catalog"])
def test_progressive_publication_resolves_only_model_selected_read(tmp_path, finish):
    calls, resolved = [], []

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments["key"]))
        return {"structuredContent": {"status": "ok", "next": "observed"}}

    cfg = config()
    gateway_config(cfg, None)
    catalog = cfg["dataGateway"]["catalog"]
    exact = catalog["tools"][READ]
    exact.update(name="lookup", progressive={"tool_key": "entry", "tool_contract_revision": "r1"})
    exact["progressive"]["provider_id"] = "lookup-owner"
    catalog["providers"] = [{"id": "lookup-owner", "self_description": {
        "runtime_rules": {"scope": "Look up issued records only."}}}]
    catalog["tools"][READ] = {k: v for k, v in exact.items() if k not in {"inputSchema", "outputSchema"}}
    catalog["progressive"] = {"revision": "r1"}
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["thinInitialContext"] = True
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]

    async def resolve(names, frozen):
        resolved.append(names)
        return {READ: exact}

    gateway = DataGatewayAccess(SimpleNamespace(call=upstream, exact_contracts=resolve), catalog)
    gateway.bind(REQUEST.task_id, REQUEST.parent_attempt_id, {READ})
    load = select("agent_tool_load", {"names": [READ]})
    plan = select("agent_work", {"changes": [{"id": "a", "tool": READ, "arguments": {"key": "choice"}}]}, "second")
    replies = {"read": [plan, DONE], "plain": [DONE],
               "catalog": [select("agent_work", {"deliver": "Ready.", "basis": ["t1_0"]}, "catalog")]}
    requests, _, state = run_sdk(tmp_path, cfg, [load, *replies[finish]], gateway)
    activated = work_view(requests[1])
    assert activated["reason"] == "capability"
    assert activated["activation"]["active_tools"] == [READ]
    assert activated["activation"]["plannable_reads"] == [READ]
    assert "Activated tool contracts" in str(requests[1]["messages"][-1]["content"])
    for req in requests:
        schema = next(t["function"]["parameters"] for t in req["tools"] if t["function"]["name"] == "agent_work")
        assert not {"advance", "execute"}.intersection(schema["properties"])
    if finish != "read":
        assert not calls
        assert state["result"]["outcome"] == ("limited" if finish == "plain" else "complete")
        assert state["result"]["limits"] == (["t1_0"] if finish == "plain" else [])
        return
    assert state["result"]["outcome"] == "complete"
    menus = [next(row["function"]["description"] for row in req["tools"]
                  if row["function"]["name"] == "agent_work") for req in requests]
    assert READ not in menus[0] and READ in menus[1]
    for req in requests:
        assert sum("Look up issued records only." in str(m["content"]) for m in req["messages"]) == 1
        visible = [str(m["content"]) for m in req["messages"] if "work_capabilities" in str(m["content"])]
        assert len(visible) == 1 and READ in visible[0] and "Retrieve a public identifier." in visible[0]
        assert "loopback-only" not in visible[0]
    assert READ not in work_view(requests[0])["grants"] and READ in work_view(requests[1])["grants"]
    assert resolved == [[READ]] and calls == [(READ, "choice")]
    assert state["nodes"]["a"]["status"] == "ok"


def test_nested_gateway_receipts_are_recoverable_without_promoting_program_text(tmp_path):
    from capstone_agent.native_tool_composition import COMPOSITION_POLICY
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"label": "verified-" + arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["toolComposition"] = COMPOSITION_POLICY
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_tools_execute", "agent_runtime_tools", "agent_tool_load"]
    cfg["thinInitialContext"] = True
    load = select("agent_tool_load", {"names": ["agent_tools_execute"]}, "activate")
    batch = select("agent_tools_execute", {"calls": [
        {"id": "first", "tool": READ, "arguments": {"key": "north"}},
        {"id": "second", "tool": READ, "arguments": {"key": "south"}}]})
    requests, _, state = run_sdk(tmp_path, cfg, [load, batch, DONE], gateway)
    assert "agent_tools_execute" not in {x["function"]["name"] for x in requests[0]["tools"]}
    assert "agent_tools_execute" in {x["function"]["name"] for x in requests[1]["tools"]}
    assert sorted(calls) == ["north", "south"]
    view = work_view(requests[-1])
    members = {k: v for k, v in view["index"].items() if "member_of" in v}
    assert len(members) == 2
    for key, entry in members.items():
        assert entry["tool"] == READ
        assert state["nodes"][entry["member_of"]]["tool"] == "agent_tools_execute"
        assert entry["outline"]["observation_ref"] == view["observations"][key]["ref"]
        assert "verified-" in entry["outline"]["result_excerpt"]


def test_field_selections_and_recent_observations_survive_unrelated_tools(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"label": "verified-north"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "north"}, "start")
    inspect = select("agent_observation_read", {"observation_ref": "start", "pointer": "/data/label"}, "detail")
    inspect_again = select("read", {"path": "input.txt"}, "local")
    requests, _, _ = run_sdk(tmp_path, cfg, [first, inspect, inspect_again, DONE], gateway)
    final = work_view(requests[-1])
    assert {o["ref"] for o in final["observations"].values()} == {"start", "detail", "local"}
    entry, = [e for e in final["index"].values() if e.get("tool") == "agent_observation_read"]
    assert "/data/label" in entry["outline"]["selection_excerpt"]
    assert "verified-north" in entry["outline"]["result_excerpt"]


def test_one_decision_can_inspect_existing_nodes_and_schedule_new_work(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"label": "verified-" + arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select("agent_work", {"changes": [{"id": "a", "tool": READ, "arguments": {"key": "north"}}]})
    more = select("agent_work", {"decision": "Compare a second candidate", "basis": ["a"], "changes": [
        {"id": "b", "tool": READ, "arguments": {"key": "south"}}]}, "more")
    inspect = select("agent_observation_read", {"work_node": "a", "pointer": "/data/label"}, "detail")
    more["tool_calls"].append({**inspect["tool_calls"][0], "index": 1})
    requests, _, _ = run_sdk(tmp_path, cfg, [first, more, DONE], gateway)
    assert calls == ["north", "south"]
    final = work_view(requests[-1])
    field, = [o for o in final["observations"].values() if o["ref"] == "detail"]
    assert field["summary"]["value"] == "verified-north"
    assert final["observations"]["b"]["summary"]["result"]["data"]["label"] == "verified-south"
    reader, = [f["function"] for f in requests[0]["tools"] if f["function"]["name"] == "agent_observation_read"]
    assert "historical_call_id" not in reader["parameters"]["properties"]


def test_work_node_alias_must_be_current_and_must_not_mix_identifiers(tmp_path):
    cfg = config()
    responses = [select("agent_observation_read", {"work_node": "missing", "observation_ref": "invented"}), DONE]
    requests, _, _ = run_sdk(tmp_path, cfg, responses)
    packet = work_view(requests[1])
    assert not packet["eligible_refs"]
    assert "Select exactly one current" in json.dumps(packet["limits"])


def test_decision_follows_issued_action_only_with_selected_contract(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        if arguments["key"] == "initial":
            return {"structuredContent": {"status": "partial", "data": {},
                "provenance": {"next_actions": [{"tool": READ, "arguments": {"key": "from-source"}}]}}}
        return {"structuredContent": {"status": "ok", "next": "resolved"}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "start", "tool": READ, "arguments": {"key": "initial"}},
            {"id": "selected", "tool": READ, "follow": {"node": "start", "pointer": "/provenance/next_actions/0"}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert calls == ["initial", "from-source"]
    assert state["nodes"]["selected"]["depends"] == ["start"]
    assert "resolved" in json.dumps(work_view(requests[-1])["observations"])


@pytest.mark.parametrize("case", ["missing", "terminal", "row", "tool", "handle", "negative", "schema", "tampered"])
def test_arbitrary_payloads_never_authorize_continuations(tmp_path, case):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        action = {"tool": READ, "arguments": {"key": "next"}}
        source = {"status": "ok", "data": {"next_action": action, "row": action}}
        if case == "missing":
            source["data"].pop("next_action")
        if case == "terminal":
            source["data"]["state"] = "succeeded"
        if case == "tool":
            action["tool"] = "unpublished"
        if case == "handle":
            action["arguments"]["job_ref"] = "unissued"
        if case == "negative":
            action["not_before_seconds"] = -1
        if case == "schema":
            action["arguments"]["key"] = False
        return {"structuredContent": source}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    pointer = "/data/row" if case == "row" else "/data/next_action"
    next_step = {"id": "next", "tool": READ, "follow": {"node": "first", "pointer": pointer}}
    if case == "tampered":
        next_step["arguments"] = {"key": "changed"}
    plan = [{"id": "first", "tool": READ, "arguments": {"key": "initial"}}, next_step]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    if case == "tampered":
        assert not calls and work_view(requests[-1])["reason"] == "repair"
    else:
        assert calls == ["initial"] and state["nodes"]["next"]["status"] == "blocked"


@pytest.mark.parametrize("thin", [True, False])
def test_one_question_inspects_two_sources_and_keeps_the_limit_at_delivery(tmp_path, thin):
    calls = []

    async def upstream(name, arguments, catalog):
        k = arguments["key"]
        calls.append(k)
        return {"structuredContent": {"status": "ok" if k != "window" else "partial",
                                      "data": {"rows": [{"code": k, "description": "private-extra"}],
                                               "label": "source-" + k}}}

    cfg = config()
    cfg["thinInitialContext"] = thin
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    if thin:
        cfg["dataGateway"]["onDemandTools"] = True
        cfg["dataGateway"]["catalog"]["entry_tools"] = [READ]
        cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    first = select("agent_work", {"changes": [
        {"id": k, "tool": READ, "arguments": {"key": k}} for k in ("code", "window")]})
    inspect = select("agent_work", {"decision": "Are both sources for the same series?",
        "findings": [{"text": "Coverage remains unresolved.", "refs": ["window"]}],
        "inspect": [{"node": "code", "pointer": "/data/rows", "fields": ["code"]},
                    {"node": "window", "pointers": ["/data/label", "/data/rows/0/code"]}]}, "inspect")
    review = select("agent_work", {"decision": "Can a third source supply the missing series?",
        "findings": [{"text": "The identifier is code.", "refs": ["code"]}],
        "changes": [{"id": "alternate", "tool": READ, "arguments": {"key": "alternate"}}]}, "review")
    requests, events, state = run_sdk(tmp_path, cfg, [first, inspect, review, DONE], gateway)
    assert sorted(calls) == ["alternate", "code", "window"]
    assert state["read_count"] == 5 and len(requests) == 4
    packet = work_view(requests[2])
    inspected = [packet["observations"][k] for k in packet["decision_need"]["new"]]
    assert sorted(o["depends"] for o in inspected) == [["code"], ["window"]]
    assert all(o["tool"] == "agent_observation_read" for o in inspected)
    assert next(o for o in inspected if o["depends"] == ["code"])["summary"]["value"] == [{"code": "code"}]
    assert "source-window" in json.dumps(inspected) and "private-extra" not in json.dumps(inspected)
    assert [e["toolName"] for e in events if e["type"] == "tool_execution_start"].count("agent_observation_read") == 2
    final = work_view(requests[-1])
    assert "window" in final["decision_need"]["counterevidence"] and "window" in final["observations"]
    assert "code" not in final["observations"] and "code" in final["eligible_refs"]
    assert {row["status"] for row in final["findings"].values()} == {"limited", "supported"}
    assert state["result"]["outcome"] == "limited"
    assert set(state["result"]["references"]) == {"code", "window"}
    assert set(state["result"]["limits"]) == {"window"} | {
        k for k, row in final["findings"].items() if row["status"] == "limited"}


def test_inspection_is_reused_and_missing_fields_do_not_become_positive_findings(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"label": "source-name"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select("agent_work", {"changes": [{"id": "series", "tool": READ, "arguments": {"key": "id"}}]})
    proposal = {"decision": "Which labels are published?",
                "inspect": [{"node": "series", "pointers": ["/data/label", "/data/absent"]}]}
    requests, _, state = run_sdk(tmp_path, cfg, [first, select("agent_work", proposal, "obs"),
                                              select("agent_work", proposal, "again"), DONE], gateway)
    assert state["read_count"] == 2
    final = work_view(requests[-1])
    repeated, = final["reuse"]["originals"]
    assert final["decision_need"]["new"] == []
    assert state["result"]["outcome"] == "limited"
    assert final["reason"] == "reconsider"
    assert final["index"][repeated]["source_node"] == "series"
    assert final["index"][repeated]["status"] == "partial"
    assert final["observations"][repeated]["summary"]["missing_pointers"] == ["/data/absent"]


@pytest.mark.parametrize("case", range(7))
def test_unknown_and_superseded_inspection_or_finding_leave_the_decision_unchanged(tmp_path, case):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "partial", "data": {"label": "source-name"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    read = {"id": "series", "tool": READ, "arguments": {"key": "id"}}
    first = select("agent_work", {"changes": [read]})
    invalid = [
        {"inspect": [{"node": "series", "observation_ref": "forged"}]},
        {"inspect": [{"node": "series", "pointer": "invalid"}]},
        {"inspect": [{"node": "series", "limit": 0}]},
        {"inspect": [{"node": "series", "fields": ["one", "one"]}]},
        {"inspect": [{"node": "series", "pointer": "/data"}], "changes": [
            {**read, "version": 1, "arguments": {"key": "replaced"}}]},
        {"findings": [{"text": "Coverage established", "refs": ["series"], "status": "supported"}]},
        {"findings": [{"text": "Unknown source", "refs": ["unseen"]}]},
    ]
    attempt = select("agent_work", {"decision": "Check identity", **invalid[case]}, f"test{case}")
    requests, _, state = run_sdk(tmp_path, cfg, [first, attempt, DONE], gateway)
    assert work_view(requests[-1])["reason"] == "repair"
    assert list(state["nodes"]) == ["series"] and state["read_count"] == 1


@pytest.mark.parametrize("case", ["complete", "cycle", "choice", "bound", "wait", "schema"])
def test_host_drains_only_the_selected_unambiguous_pages_before_downstream_reads(tmp_path, case):
    calls = []

    async def upstream(name, arguments, catalog):
        page = arguments["key"]
        calls.append(page)
        source = {"status": "ok", "next": "consume-" + page}
        if page in ("initial", "one", "two"):
            target = {"initial": "one", "one": "two", "two": "three"}[page]
            if page == "initial":
                source["status"] = "partial"
            if page == "two" and case == "cycle":
                target = "one"
            action = {"tool": READ, "arguments": {"key": target}}
            actions = [action]
            if page == "one":
                if case == "choice":
                    actions.append({"tool": READ, "arguments": {"key": "other"}})
                if case == "wait":
                    action["not_before_seconds"] = 50
                if case == "schema":
                    action["arguments"]["key"] = False
            source["provenance"] = {"next_actions": actions}
        return {"structuredContent": source}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    follow = {"node": "start", "pointer": "/provenance/next_actions/0",
              "max_steps": 2 if case == "bound" else 5, "max_wait_ms": 10}
    plan = [{"id": "start", "tool": READ, "arguments": {"key": "initial"}},
            {"id": "pages", "tool": READ, "follow": follow},
            {"id": "finish", "tool": READ, "bind": {"key": ["pages", "next"]}, "arguments": {}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    final = work_view(requests[-1])
    assert state["model_count"] == 2 and state["read_count"] == len(calls)
    if case == "complete":
        assert calls == ["initial", "one", "two", "three", "consume-three"]
        assert state["nodes"]["pages"]["status"] == "ok"
        assert state["result"]["outcome"] == "complete"
        parts = final["index"]["pages"]["continuation"]["parts"]
        assert len(parts) == 2 and all(final["index"][k]["part_of"] == "pages" for k in parts)
        assert all(k in final["eligible_refs"] for k in [*parts, "start", "finish", "pages"])
    else:
        assert calls == (["initial", "one", "two"] if case in ("bound", "cycle") else ["initial", "one"])
        assert final["index"]["pages"]["status"] == "partial"
        assert final["index"]["pages"]["continuation"]["stopped"]
        assert final["limits"]["finish"]["status"] == "blocked"


def test_follow_cannot_change_a_selected_read_or_bypass_live_contracts(tmp_path):
    from capability_agent.runtime.work_graph import InvalidPlan

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"next_action": {
            "tool": READ, "arguments": {"key": "issued"}}}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port
    proposal = {"changes": [{"id": "a", "version": 0, "tool": READ, "arguments": {"key": "initial"}},
                            {"id": "b", "version": 0, "tool": READ,
                             "follow": {"node": "a", "pointer": "/data/next_action", "max_steps": 17}}]}
    claim = port.work.claim()
    with pytest.raises(InvalidPlan):
        port.work.decide(claim["request"], proposal)
    assert not port.work.journal.load()["nodes"]


def test_initial_read_can_elect_pagination_and_keep_each_receipt_without_model_copy(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        page = arguments["key"]
        calls.append(page)
        data: dict = {"count": {"start": 15, "a": 17, "b": 19, "c": 23}[page]}
        if page != "c":
            data["next_action"] = {"tool": READ, "arguments": {"key": {"start": "a", "a": "b", "b": "c"}[page]}}
        return {"structuredContent": {"status": "ok", "data": data}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "register", "tool": READ, "arguments": {"key": "start"},
             "repeat": {"pointer": "/data/next_action", "max_steps": 16}}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert calls == ["start", "a", "b", "c"] and state["model_count"] == 2
    final = work_view(requests[-1])
    seq = final["index"]["register"]["continuation"]["parts"] + ["register"]
    assert [final["observations"][k]["summary"]["result"]["data"]["count"] for k in seq] == [15, 17, 19, 23]
    assert len({state["nodes"][k]["request"] for k in seq}) == 4


def test_elected_poll_waits_for_live_receipts_while_an_independent_branch_completes(tmp_path):
    calls = []
    poll = "data_gateway_progress"

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments, time.monotonic()))
        job = "job-78"
        if arguments.get("key") == "separate":
            return {"structuredContent": {"status": "ok", "data": {"independent": True}}}
        finished = sum(1 for t, _, _ in calls if t == poll) == 2
        data = {"job_ref": job, "state": "succeeded" if finished else "running",
                "next_action": {"tool": poll, "arguments": {"job_ref": job}}}
        return {"structuredContent": {"status": "ok", "data": data}}

    cfg = config()
    client = SimpleNamespace(call=upstream)
    gateway_config(cfg, client)
    catalog = cfg["dataGateway"]["catalog"]
    catalog["tools"][poll] = {"description": "Read current job status.",
                              "inputSchema": {"type": "object", "required": ["job_ref"],
                                  "properties": {"job_ref": {"type": "string"}}, "additionalProperties": False},
                              "annotations": catalog["tools"][READ]["annotations"]}
    catalog["tool_hashes"][poll] = "c" * 64
    cfg["applicationPolicy"]["allowed_tools"].append(poll)
    gateway = DataGatewayAccess(client, catalog)
    gateway.bind(REQUEST.task_id, REQUEST.parent_attempt_id, {READ, poll})
    plan = [{"id": "first", "tool": READ, "arguments": {"key": "selected"}},
            {"id": "waiter", "tool": poll, "follow": {
                "node": "first", "pointer": "/data/next_action", "max_steps": 4}},
            {"id": "side", "tool": READ, "arguments": {"key": "separate"}, "depends": ["first"]}]
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert [c[0] for c in calls] == [READ, READ, poll, poll]
    assert all(c[1] == {"job_ref": "job-78"} for c in calls[2:])
    assert calls[2][2] - calls[0][2] >= 1.45 and calls[3][2] - calls[2][2] >= 1.45
    assert state["model_count"] == 2 and state["read_count"] == 4
    assert work_view(requests[-1])["observations"]["waiter"]["summary"]["result"]["data"]["state"] == "succeeded"


def _job_gateway(cfg, upstream, *, owner="operations", readable=True):
    poll = "data_gateway_job_state"
    client = SimpleNamespace(call=upstream)
    gateway_config(cfg, client)
    catalog = cfg["dataGateway"]["catalog"]
    catalog["tools"][READ]["_meta"] = {"data-gateway/capability": {"provider_id": "operations"}}
    catalog["tools"][poll] = {"name": "job_state", "description": "Read one registered job.",
        "_meta": {"data-gateway/capability": {"provider_id": owner}},
        "inputSchema": {"type": "object", "required": ["job_ref"], "additionalProperties": False,
                        "properties": {"job_ref": {"type": "string"}}},
        "annotations": {"readOnlyHint": readable, "idempotentHint": True, "destructiveHint": False}}
    catalog["tool_hashes"][poll] = "c" * 64
    cfg["applicationPolicy"]["allowed_tools"].append(poll)
    gateway = DataGatewayAccess(client, catalog)
    gateway.bind(REQUEST.task_id, REQUEST.parent_attempt_id, {READ, poll})
    return gateway, poll


@pytest.mark.parametrize("mode", ["advance", "preview", "direct"])
def test_job_offer_binds_another_read_contract_without_selecting_it_for_the_user(tmp_path, mode):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments))
        done = len(calls) == 3 or mode == "direct" and name == poll
        return {"structuredContent": {"status": "ok", "data": {"job_ref": "run-Z", "state":
            "succeeded" if done else "running", "next_action": {
                "tool": "job_state", "arguments": {"job_ref": "run-Z"}}}}}

    cfg = config()
    gateway, poll = _job_gateway(cfg, upstream)
    responses = [select(READ, {"key": "current-job"})]
    if mode == "advance":
        responses.append(select("agent_work", {"advance": ["t1_0"]}, "continue"))
    if mode == "direct":
        responses.append(select(poll, {"job_ref": "run-Z"}, "state"))
    requests, _, state = run_sdk(tmp_path, cfg, [*responses, DONE], gateway)
    offer = work_view(requests[1])["decision_need"]["can_advance"]
    assert offer == {"t1_0": {"tool": poll, "pointer": "/data/next_action"}}
    assert [n for n, _ in calls] == [READ] + [poll] * {"preview": 0, "direct": 1, "advance": 2}[mode]
    assert all(args == {"job_ref": "run-Z"} for _, args in calls[1:])
    assert state["model_count"] == (2 if mode == "preview" else 3)
    if mode != "preview":
        assert not work_view(requests[-1])["decision_need"]["can_advance"]
        assert not gateway._work_action(REQUEST.task_id, poll, "call_one", "/data/next_action")


@pytest.mark.parametrize("case", ["other_provider", "other_job", "action_approval", "cost", "expired",
                                  "unclear_owner", "unknown_alternative", "ambiguous_actions",
                                  "unreadable", "other_action", "out_of_scope", "invalid_wait", "terminal"])
def test_cross_operation_offer_requires_an_unambiguous_live_read_only_job(tmp_path, case):
    async def upstream(name, arguments, catalog):
        assert name == READ
        action = {"tool": "job_state", "arguments": {"job_ref": "run-Z"}}
        data = {"state": "running", "job_ref": "run-Z", "next_action": action}
        if case == "other_job":
            action["arguments"]["job_ref"] = "other"
        if case == "action_approval":
            action["requires_confirmation"] = True
        if case == "cost":
            data["cost_exceeded"] = True
        if case == "expired":
            data["state"] = "expired"
        if case == "terminal":
            data["complete"] = True
        if case == "other_action":
            data["next"] = {"tool": READ, "arguments": {"key": "invalid-alternative"}}
        if case == "unknown_alternative":
            data["next"] = {"tool": "not_registered", "arguments": {}}
        if case == "ambiguous_actions":
            return {"structuredContent": {"status": "ok", "data": data,
                "provenance": {"next_actions": [action, {"tool": "other", "arguments": {}}]}}}
        if case == "out_of_scope":
            action["arguments"]["site"] = "another"
        if case == "invalid_wait":
            data["poll_after_seconds"] = -1
        return {"structuredContent": {"status": "ok", "data": data}}

    cfg = config()
    gateway, poll = _job_gateway(cfg, upstream, owner="third-party" if case == "other_provider" else "operations",
                                 readable=case != "unreadable")
    if case == "unclear_owner":
        for tool in gateway._tasks[REQUEST.task_id]["catalog"]["tools"].values():
            tool.pop("_meta", None)
    requests, _, state = run_sdk(tmp_path, cfg, [select(READ, {"key": "current-job"}), DONE], gateway)
    assert not work_view(requests[1])["decision_need"]["can_advance"]
    assert len(state["nodes"]) == 1
    if case not in {"unreadable", "other_action", "unclear_owner", "unknown_alternative", "ambiguous_actions"}:
        assert not gateway._work_action(REQUEST.task_id, poll, "call_one", "/data/next_action")


@pytest.mark.parametrize("latest", ["succeeded", "running", "lost"])
def test_late_job_reply_never_replaces_a_fresher_decision_or_a_lost_response(latest):
    task = REQUEST.task_id
    started, release = asyncio.Event(), asyncio.Event()

    async def upstream(name, arguments, catalog):
        state = "running"
        if name == poll:
            if not started.is_set():
                started.set()
                await release.wait()
            elif latest == "lost":
                raise TimeoutError("response lost")
            else:
                state = latest
        return {"structuredContent": {"status": "ok", "data": {"job_ref": "run-Z", "state": state,
            "next_action": {"tool": poll, "arguments": {"job_ref": "run-Z"}}}}}

    gateway, poll = _job_gateway(config(), upstream)

    def available(ref):
        return bool(gateway._work_action(task, poll, ref, "/data/next_action"))

    async def exercise():
        await gateway.call(task, {"call_id": "initial", "name": READ, "arguments": {"key": "current"}})
        assert available("initial")
        request = {"name": poll, "arguments": {"job_ref": "run-Z"}}
        old = asyncio.create_task(gateway.call(task, {**request, "call_id": "old"}))
        await asyncio.wait_for(started.wait(), 3)
        assert not available("initial")
        try:
            fresh = gateway.call(task, {**request, "call_id": "latest"})
            if latest == "lost":
                with pytest.raises(TimeoutError, match="response lost"):
                    await fresh
            else:
                await asyncio.wait_for(fresh, 3)
        finally:
            release.set()
            await old
        assert not available("old") and not available("initial")
        assert available("latest") is (latest == "running")

    asyncio.run(exercise())


@pytest.mark.parametrize("advance", [True, False])
def test_typed_read_can_offer_continuation_without_extending_a_preview(tmp_path, advance):
    calls = []

    async def upstream(name, arguments, catalog):
        index = int(arguments["key"])
        calls.append(index)
        data: dict = {"page": index, "complete": index == 4}
        if index < 4:
            data["next_action"] = {"tool": READ, "arguments": {"key": str(index + 1)}}
        return {"structuredContent": {"status": "ok", "data": data}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    responses = [select(READ, {"key": "1"})]
    if advance:
        responses.append(select("agent_work", {"advance": ["t1_0"]}, "more"))
    requests, _, state = run_sdk(tmp_path, cfg, [*responses, DONE], gateway)
    assert calls == ([1, 2, 3, 4] if advance else [1])
    for req in requests:
        schema = next(t["function"]["parameters"] for t in req["tools"] if t["function"]["name"] == "agent_work")
        assert ("advance" in schema["properties"]) == bool(work_view(req)["decision_need"]["can_advance"])
    assert state["result"]["outcome"] == "complete"
    assert state["model_count"] == (3 if advance else 2)
    assert READ in {t["function"]["name"] for t in requests[0]["tools"]}
    assert work_view(requests[1])["decision_need"]["can_advance"] == {
        "t1_0": {"tool": READ, "pointer": "/data/next_action"}}
    menu = {t["function"]["name"]: t["function"] for t in requests[1]["tools"]}
    assert READ not in menu and READ in menu["agent_work"]["description"]
    if advance:
        assert not work_view(requests[-1])["decision_need"]["can_advance"]
        assert READ in {t["function"]["name"] for t in requests[-1]["tools"]}


def test_failed_attempt_guides_a_new_read_but_cannot_create_evidence(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        k = arguments["key"]
        calls.append(k)
        if k == "first":
            return {"structuredContent": {"status": "error", "error": {"message": "No such kind"}}}
        return {"structuredContent": {"status": "ok", "data": {"key": k}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    invalid = select("agent_work", {"findings": [{"text": "The site does not exist", "status": "supported",
                                                  "refs": ["t1_0"]}]}, "wrong")
    change = select("agent_work", {"decision": "Check the registered object types", "basis": ["t1_0"],
        "findings": [{"text": "The first search failed", "refs": ["t1_0"]}]}, "change")
    change["tool_calls"].append({**select(READ, {"key": "second"}, "sibling")["tool_calls"][0], "index": 1})
    requests, _, state = run_sdk(tmp_path, cfg, [select(READ, {"key": "first"}), invalid, change, DONE], gateway)
    assert calls == ["first", "second"]
    first = work_view(requests[1])
    assert first["diagnostic_refs"] == ["t1_0"] and not first["eligible_refs"]
    assert work_view(requests[2])["reason"] == "repair"
    final = work_view(requests[-1])
    assert len(final["eligible_refs"]) == 1
    finding, = final["findings"].values()
    assert finding["status"] == "limited" and finding["diagnostics"] == ["t1_0"]
    assert finding["refs"] == [] and state["result"]["references"] == {}
    decision = final["objects"][final["decision_need"]["current_decision"]]
    assert decision["diagnostics"] == ["t1_0"] and not decision["refs"]


@pytest.mark.parametrize(("left", "right", "same_set", "same_counts", "same_order", "shared"), [
    (["r-1", "r-2"], ["r-1", "r-2"], True, True, True, 2),
    (["r-1", "r-2", "r-2"], ["r-2", "r-1", "r-2"], True, True, False, 2),
    (["r-1", "r-2", "r-2"], ["r-1", "r-1", "r-2"], True, False, False, 2),
    (["r-1", "r-1"], ["r-1"], True, False, False, 1),
    (["r-1", "r-2", "r-3"], ["r-2", "R-1"], False, False, False, 1),
    ([7, 5], [7, 5, 8], False, False, False, 2)])
def test_one_decision_gets_checked_returned_columns_without_another_query_or_model_turn(
        tmp_path, left, right, same_set, same_counts, same_order, shared):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        items = left if arguments["key"] == "left" else right
        return {"structuredContent": {"status": "ok", "provenance": {"transaction_snapshot_verified": False},
            "data": {"source_revision": "active",
            "a/b~": [{"code": key, "note": None, "flag": False} for key in items],
            "next_offset": None}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "left"}, "L")
    first["tool_calls"].append({**select(READ, {"key": "right"}, "R")["tool_calls"][0], "index": 1})
    verdict = select("agent_work", {"deliver": "Ready.", "basis": ["t1_0", "t1_1"]}, "final")
    requests, _, state = run_sdk(tmp_path, cfg, [first, verdict], gateway)
    assert sorted(calls) == ["left", "right"] and len(requests) == state["model_count"] == 2
    relation, = work_view(requests[1])["decision_need"]["relations"]
    assert relation["refs"] == ["t1_0", "t1_1"]
    assert relation["check"]["kind"] == "returned_columns/1"
    assert relation["check"]["unverified_provenance"] == [["transaction_snapshot_verified"]] * 2
    rows, = relation["check"]["arrays"]
    assert rows["path"] == "/data/a~1b~0" and rows["rows"] == [len(left), len(right)]
    unique = [{k for k in items if items.count(k) == 1} for items in [left, right]]
    assert rows["fields"] == {"code": {"type": "string" if isinstance(left[0], str) else "integer",
        "distinct": [len(set(left)), len(set(right))], "shared": shared, "same_set": same_set,
        "once": [len(s) for s in unique], "once_in_each": len(unique[0] & unique[1]),
        "repeated": [len(set(items) - s) for items, s in zip([left, right], unique)],
        "outside_common": [len(set(left)) - shared, len(set(right)) - shared],
        "same_counts": same_counts, "same_order": same_order}}
    assert set(state["result"]["references"]) == {"t1_0", "t1_1"}


@pytest.mark.parametrize("case", ["changed", "error", "partial", "gaps", "next", "more", "different_field",
    "missing", "mixed", "null", "bool", "number", "empty", "large_int", "scope", "duplicate", "beyond",
    "revoked", "forged", "foreign", "refresh", "unissued", "unverified", "truncated_field", "partial_field",
    "continuation", "missing_revision"])
def test_local_column_checks_never_guess_missing_types_pages_or_ownership(case):
    async def upstream(name, arguments, catalog):
        rows = [{"key": "01"}, {"key": "02"}]
        data: dict = {"source_revision": "R", "rows": rows}
        body = {"status": "ok", "data": data, "provenance": {"source_instance": "first"}}
        if arguments["key"] == "right":
            if case == "changed":
                data["source_revision"] = "S"
            if case == "scope":
                body["provenance"] = {"source_instance": "second"}
            if case in ("error", "partial"):
                body["status"] = case
            if case == "gaps":
                body["gaps"] = [{"code": "incomplete"}]
            if case == "next":
                data["next_offset"] = 2
            if case == "more":
                data["has_more"] = True
            if case == "different_field":
                data["rows"] = [{"id": "01"}, {"id": "02"}]
            if case == "missing":
                data["rows"] = [{"key": "01"}, {}]
            if case == "unverified":
                data["complete"] = False
            if case == "truncated_field":
                data["items_truncated"] = True
            if case == "partial_field":
                data["keys_verified"] = False
            if case == "continuation":
                data["next_actions"] = [{"pointer": "more"}]
            if case == "missing_revision":
                data.pop("source_revision")
            if case == "beyond":
                data["rows"] = [{"key": str(i)} for i in range(5000)]
            values = {"mixed": 2, "null": None, "bool": True, "number": 2.5, "empty": "", "large_int": 2 ** 62}
            if case in values:
                data["rows"] = [{"key": "01"}, {"key": values[case]}]
        return {"structuredContent": body}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    task = REQUEST.task_id
    relate = gateway.work_grants(task, {READ})[READ].relate
    assert relate
    for ref in ["left", "right"]:
        asyncio.run(gateway.call(task, {"name": READ, "call_id": ref, "arguments": {"key": ref}}))
    if case == "revoked":
        gateway.revoke(task)
    if case == "forged":
        gateway._tasks[task]["issued"]["right"]["arguments"]["key"] = "other"
    if case == "foreign":
        gateway._tasks[task]["issued"]["right"]["response"]["observation"]["task_id"] = "another"
    if case == "refresh":
        asyncio.run(gateway.call(task, {"name": READ, "call_id": "new", "arguments": {"key": "right"},
            "observation_policy": {"refresh_reason": "Check source change."}}))
    ref = {"duplicate": "left", "unissued": "absent"}.get(case, "right")
    assert relate(("left", ref)) is None


def test_direct_parallel_actions_are_one_decision_and_keep_their_exact_basis(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"label": "unit-" + arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "left"})
    first["tool_calls"].append({**select(READ, {"key": "right"}, "two")["tool_calls"][0], "index": 1})
    second = select("agent_work", {"findings": [{"text": "Different units", "refs": ["t1_0", "t1_1"]}],
                                  "decision": "Which rule applies?", "inspect": [{"node": "t1_1", "pointer": "/data/label"}]}, "plan")
    sent = []

    def third():
        finding, = work_view(sent[-1])["findings"]
        return select("agent_work", {"decision": "Verify the site rule", "basis": [finding],
                                   "changes": [{"id": "rule", "tool": READ, "kind": "read", "status": "planned",
                                                "text": "Find applicable rule", "arguments": {"key": "rule"}}]}, "plan2")
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, third, DONE], gateway, on_request=sent.append)
    assert sorted(calls) == ["left", "right", "rule"]
    assert state["model_count"] == 4
    assert set(work_view(requests[1])["decision_need"]["obtained"]) == {"t1_0", "t1_1"}
    assert len(work_view(requests[2])["decision_need"]["expanded"]) == 1
    final = work_view(requests[-1])
    current = final["objects"][final["decision_need"]["current_decision"]]
    assert current["refs"] == ["t1_0", "t1_1"] and current["text"] == "Verify the site rule"
    assert state["nodes"]["rule"]["text"] == "Find applicable rule"
    assert set(state["result"]["references"]) == {"t1_0", "t1_1"}


def test_repeated_direct_read_adds_no_new_material_and_identifies_original(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"label": "shared"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    reads = [select(READ, {"key": "site"}, key) for key in ("a", "b")]
    requests, _, _ = run_sdk(tmp_path, cfg, [*reads, DONE], gateway)
    assert calls == ["site"]
    view = work_view(requests[-1])
    assert not view["decision_need"]["new"]
    assert list(view["reuse"]["originals"].values()) == ["a"]


def test_implicit_gateway_reuse_consumes_only_the_reissued_lead_after_correction(tmp_path):
    calls = []
    streaming, queued = threading.Event(), threading.Event()

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"value": "verified-" + arguments["key"]}}}

    def correction():
        streaming.set()
        assert queued.wait(4)
        return {"content": "<capstone-answer>Old reply must not win</capstone-answer>"}

    def poll():
        if not streaming.is_set() or queued.is_set():
            return []
        queued.set()
        return [{"type": "steer", "instruction_id": "update-date", "text": "Keep this site. Use day two."}]

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "site"}, "site-before")
    first["tool_calls"].append({**select(READ, {"key": "day-one"}, "old")["tool_calls"][0], "index": 1})
    again = select(READ, {"key": "site"}, "site-after")
    new = select(READ, {"key": "day-two"}, "new")
    requests, events, state = run_sdk(tmp_path, cfg, [first, correction, again, new, DONE], gateway, poll=poll)
    assert sorted(calls) == ["day-one", "day-two", "site"]
    revised = work_view(requests[2])
    assert set(revised["prior_scope"]["candidates"]) == {"t1_0", "t1_1"}
    assert not revised["eligible_refs"]
    for item in requests[3:]:
        packet = work_view(item)
        assert list(packet["prior_scope"]["candidates"]) == ["t1_1"]
        assert not {"t1_0", "t1_1"} & set(packet["eligible_refs"])
        assert "verified-day-one" not in json.dumps(packet)
    renewed, = [n for n in state["nodes"].values() if n.get("request") == "site-after"]
    assert renewed["receipt"]["outline"]["reused_from"] == "site-before"
    updates = [e["reader_update"] for e in events if e["type"] == "reader_update"]
    assert any(u["kind"] == "step" and u["revision"] == 1 and u["phase"] == "done" for u in updates)
    assert any(u["kind"] == "applied" and u["revision"] == 2 for u in updates)


@pytest.mark.parametrize("direct", [False, True])
def test_real_steering_rechecks_site_and_replaces_only_the_affected_period(tmp_path, direct):
    calls = []
    streaming, queued = threading.Event(), threading.Event()

    async def upstream(name, arguments, catalog):
        k = arguments["key"]
        calls.append(k)
        return {"structuredContent": {"status": "ok", "data": {"value": "verified-" + k}}}

    def correction():
        streaming.set()
        assert queued.wait(4)
        return {"content": "<capstone-answer>Old reply must not win</capstone-answer>"}

    def poll():
        if not streaming.is_set() or queued.is_set():
            return []
        queued.set()
        return [{"type": "steer", "instruction_id": "update-date", "text": "Use day two. Keep the same site."}]

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    if direct:
        first = select(READ, {"key": "site"})
        first["tool_calls"].append({**select(READ, {"key": "day-one"}, "also")["tool_calls"][0], "index": 1})
        site, old = "t1_0", "t1_1"
    else:
        first = select("agent_work", {"changes": [
            {"id": "site", "tool": READ, "arguments": {"key": "site"}},
            {"id": "dated", "tool": READ, "arguments": {"key": "day-one"}, "depends": ["site"]}]})
        site, old = "site", "dated"
    again = select("agent_work", {"recheck": [site], "decision": "Check the changed period", "changes": [
        {"id": "today", "tool": READ, "arguments": {"key": "day-two"}, "depends": [site]}]}, "revised")
    stale_read = select("agent_observation_read", {"observation_ref": "also",
                                                   "pointer": "/data/value"}, "stale")
    current_read = select("agent_observation_read", {"work_node": site, "pointer": "/data/value"}, "valid")
    steps = [first, correction, again, *([stale_read] if direct else []), current_read, DONE]
    requests, events, state = run_sdk(tmp_path, cfg, steps, gateway, poll=poll)
    updates = [e["reader_update"] for e in events if e["type"] == "reader_update"]
    initial = next(u for u in updates if u["kind"] == "step" and u["revision"] == 1 and u["phase"] == "done")
    applied = next(u for u in updates if u["kind"] == "applied")
    assert initial["step"] == 1 and initial["revision"] == 1
    assert initial["through"] < applied["through"]
    assert applied["kind"] == "applied" and applied["revision"] == 2
    assert applied["instruction_id"] == "update-date"
    assert sorted(calls) == ["day-one", "day-two", "site"]
    review = work_view(requests[2])
    assert not review["eligible_refs"] and site in review["prior_scope"]["candidates"]
    if not direct:
        assert old not in review["prior_scope"]["candidates"]
    assert "verified-site" not in json.dumps(review)
    assert "verified-day-one" not in json.dumps(requests[2:]) and "Old reply" not in json.dumps(requests[2:])
    packet = work_view(requests[-1])
    if direct:
        assert "outside the current work revision" in json.dumps(work_view(requests[-2])["limits"])
    assert "verified-site" in json.dumps(packet) and "verified-day-two" in json.dumps(packet)
    assert state["nodes"][old]["status"] == "invalidated" and state["nodes"][site]["revision"] == 2
    inspected, = packet["decision_need"]["expanded"]
    assert packet["observations"][inspected]["summary"]["value"] == "verified-site"
    assert set(packet["eligible_refs"]) == {"today", site, inspected}
    assert packet["index"][site]["rechecked"]["revision"] == 1
    assert work_view(requests[3])["decision_need"]["rechecked"] == [site]


@pytest.mark.parametrize("change", ["refresh", "tamper", "revoke"])
def test_correction_rechecks_exact_original_again_after_selection(tmp_path, change):
    from capability_agent.runtime.work_graph import InvalidPlan

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"value": "fixed"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port
    w = port.work
    w.decide(w.claim()["request"], {"changes": [
        {"id": "site", "version": 0, "tool": READ, "arguments": {"key": "stable"}}]})
    call, = w.dispatch()
    body = {"call_id": call["request"], "name": READ, "arguments": call["arguments"]}
    issued = asyncio.run(gateway.call(REQUEST.task_id, body))
    w.observe(call["request"], status="ok", summary=issued["result_json"], ref=call["request"])
    port.supplement("new", "Use a different period.")
    claim = w.claim()
    assert list(claim["view"]["prior_scope"]["candidates"]) == ["site"]
    if change == "refresh":
        asyncio.run(gateway.call(REQUEST.task_id, {**body, "call_id": "new-read",
            "observation_policy": {"refresh_reason": "Check current version"}}))
    elif change == "tamper":
        gateway._tasks[REQUEST.task_id]["issued"][call["request"]]["arguments"]["key"] = "changed"
    else:
        gateway.revoke(REQUEST.task_id)
    with pytest.raises(InvalidPlan, match="no longer current"):
        w.decide(claim["request"], {"recheck": ["site"]})
    assert w.journal.load()["nodes"]["site"]["status"] == "invalidated"


def with_record(call, record):
    raw = record if isinstance(record, str) else json.dumps(record)
    return {**call, "content": "// private action description\n<capstone-work>" + raw + "</capstone-work>"}


@pytest.mark.parametrize("status", ["partial", "error"])
def test_same_decision_waits_for_an_issued_read_before_reviewing_incomplete_input(tmp_path, status):
    received = []

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        if key == "later":
            await asyncio.sleep(.15)
        received.append(key)
        if key == "probe" and status == "error":
            return {"isError": True, "content": [{"type": "text", "text": "Missing requested field"}]}
        return {"structuredContent": {"status": status if key == "probe" else "ok", "data": {"value": key}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    decision = select("agent_work", {"decision": "Check whether the current scope is covered.", "changes": [
        {"id": key, "tool": READ, "arguments": {"key": key}} for key in ("probe", "later")]})
    requests, _, state = run_sdk(tmp_path, cfg, [decision, DONE], gateway)
    assert received == ["probe", "later"]
    final = work_view(requests[-1])
    assert final["decision_need"]["pending"] == [] and final["issues"] == ["probe"]
    assert final["observations"]["later"]["status"] == "ok"
    assert state["model_count"] == 2


@pytest.mark.parametrize("body", ["Ready.", "\n<capstone-answer> Ready. </capstone-answer> "])
def test_business_choice_and_delivery_use_two_model_calls_and_no_separate_plan_or_summary(tmp_path, body):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"unit": "kV"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    decide = select("agent_work", {"decision": "Check the declared unit.", "addresses": ["unit"],
        "reader": {"action": "check", "terms": ["selected source"]},
        "questions": [{"id": "unit", "text": "Which unit?"}]}, "choose")
    decide["tool_calls"].append({**select(READ, {"key": "spec"}, "source")["tool_calls"][0], "index": 1})
    finish = select("agent_work", {"deliver": body, "findings": [
        {"text": "The specification uses kV.", "refs": ["t1_0"], "answers": ["unit"]}]}, "answer")
    requests, events, state = run_sdk(tmp_path, cfg, [decide, finish], gateway)
    assert calls == ["spec"] and len(requests) == state["model_count"] == 2
    assert work_view(requests[-1])["decision_need"]["questions"]["unit"]["unreviewed"] == ["t1_0"]
    assert state["result"]["text"] == "Ready." and state["result"]["outcome"] == "complete"
    assert set(state["result"]["references"]) == {"t1_0"}
    assert all(not e.get("args") for e in events if e.get("toolName") == "agent_work")
    assert sum(e.get("type") == "model_request_pool" and e.get("status") == "queued" for e in events) == 2
    assert [e["reader_update"]["kind"] for e in events if e["type"] == "reader_update"] == ["intent", "step", "step"]


@pytest.mark.parametrize("declared", [True, False])
def test_final_assessment_can_name_the_question_with_its_basis_but_cannot_invent_a_resolution(tmp_path, declared):
    question = {"id": "which", "text": "Which item is in the selected source?"}
    final = {"deliver": "Ready.", "findings": [
        {"text": "The item was found.", "refs": ["t1_0"], "answers": ["which"]}]}
    if declared:
        final.update(questions=[question], addresses=["which"],
                     decision="The inspection is complete.",
                     reader={"action": "check", "terms": ["selected source"]})
    requests, events, state = run_sdk(tmp_path, config(), [
        select("read", {"path": "input.txt"}, "a"), select("agent_work", final, "b")])
    assert len(requests) == 2 and set(state["result"]["references"]) == {"t1_0"}
    assert not any(e["type"] == "reader_update" for e in events)
    finding, = [row for row in state["nodes"].values() if row["kind"] == "finding"]
    if declared:
        assert finding["targets"] == ["which"] and state["nodes"]["which"]["text"] == question["text"]
        assert state["result"]["outcome"] == "complete"
    else:
        assert "targets" not in finding and "which" not in state["nodes"]
        assert finding["status"] == state["result"]["outcome"] == "limited"


def test_delivery_is_not_committed_until_its_exact_receipt_and_final_validation(tmp_path):
    port = configure_work(tmp_path, REQUEST, config(), None, lambda: False)
    assert port
    def exchange(seq, operation, **payload):
        return port.exchange({"type": "work_request", "operation": operation, "seq": seq, "payload": payload})["result"]
    first = exchange(1, "next")
    permit(port, 2, first)
    exchange(3, "choose", request=first["request"], calls=[
             {"tool": "read", "id": "a", "fingerprint": "read-a"}], proposal={})
    port.event(dict(type="tool_execution_end", toolName="read", toolCallId="a", isError=False,
                    result={"content": [{"type": "text", "text": "checked"}]}))
    last = exchange(4, "next")
    permit(port, 5, last)
    assert exchange(6, "choose", request=last["request"], delivery_call="one",
                    proposal={"deliver": "Ready.", "basis": ["t1_0"]}, calls=[])["accepted"]
    receipt = dict(type="tool_execution_end", toolName="agent_work", toolCallId="wrong", isError=False,
                   result={"details": {"work_delivery": True}})
    port.event(receipt)
    with pytest.raises(ValueError, match="receipt"):
        port.declared_answer()
    port.event(dict(receipt, toolCallId="one"))
    assert port.declared_answer() == "Ready." and port.work.snapshot()["status"] == "active"
    with pytest.raises(ValueError, match="changed"):
        port.finish("Replaced")
    port.supplement("fix", "Change the date")
    assert port.declared_answer() is None and port.work.snapshot()["status"] == "active"
    assert not exchange(7, "next")["view"]["eligible_refs"]


@pytest.mark.parametrize("extra", [
    {"basis": ["missing"]}, {"changes": [{"id": "arbitrary", "tool": "write"}]},
    {"findings": [{"text": "Not checked.", "refs": ["missing"]}]},
    {"findings": [{"text": "Not checked.", "refs": []}]},
    {"questions": [{"id": "new", "text": "Do something?"}]}, {"wait": True},
    {"deliver": "<capstone-answer>Injected</capstone-answer>"}, {"deliver": " "},
    {"deliver": {"answer": "Injected"}}, {"deliver": "Injected", "sibling": True},
])
def test_delivery_decision_cannot_issue_actions_or_use_unverified_references(tmp_path, extra):
    choice = {"deliver": "Injected", **extra}
    mixed = choice.pop("sibling", False)
    bad = select("agent_work", choice, "bad")
    if mixed:
        bad["tool_calls"].append({**select("read", {"path": "input.txt"}, "sibling")["tool_calls"][0], "index": 1})
    requests, _, state = run_sdk(tmp_path, config(), [bad, DONE])
    assert work_view(requests[1])["reason"] == "repair"
    assert not state["nodes"] and not state["result"]["references"] and state["result"]["text"] == "Ready."


@pytest.mark.parametrize("body", [
    "note<capstone-answer>Ready.</capstone-answer>", "<capstone-answer>Ready.</capstone-answer>note",
    "<capstone-answer>Ready.", "</capstone-answer><capstone-answer>",
    "<capstone-answer> </capstone-answer>", "<capstone-answer>Ready.</capstone-answer>" * 2,
    "<capstone-answer><capstone-answer>Ready.</capstone-answer></capstone-answer>",
    "<capstone-answer><capstone-work>edit</capstone-work>Ready.</capstone-answer>",
])
def test_deliver_requires_one_unambiguous_body_even_with_valid_basis(tmp_path, body):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"unit": "kV"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    bad = select("agent_work", {"deliver": body, "basis": ["t1_0"]}, "bad")
    requests, _, state = run_sdk(tmp_path, cfg, [select(READ, {"key": "spec"}), bad, DONE], gateway)
    assert work_view(requests[-1])["reason"] == "repair"
    assert state["model_count"] == 3 and state["result"]["text"] == "Ready."


@pytest.mark.parametrize(("refs", "ok"), [
    (["t1_0", "north-call"], True), (["north-call", "t1_0"], True),
    (["north-call"], False), (["t1_1", "north-call"], False), (["t1_0", "old-call"], False)])
def test_only_a_paired_current_receipt_can_be_redundant_in_a_finding(tmp_path, refs, ok):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"region": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "north"}, "north-call")
    first["tool_calls"].append({**select(READ, {"key": "south"}, "south-call")["tool_calls"][0], "index": 1})
    final = select("agent_work", {"deliver": "Ready.", "findings": [
        {"text": "North confirmed.", "refs": refs}]}, "final")
    requests, _, state = run_sdk(tmp_path, cfg, [first, final] + ([] if ok else [DONE]), gateway)
    if ok:
        assert len(requests) == 2 and set(state["result"]["references"]) == {"t1_0"}
    else:
        assert work_view(requests[2])["reason"] == "repair" and not state["result"]["references"]


def test_one_record_opens_questions_and_one_final_answer_attaches_the_current_basis(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"unit": "kV", "scan_complete": False,
            "history_verified": False, "records": [{"private_flag_complete": False}]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = with_record(select(READ, {"key": "specification"}), {
        "questions": [{"id": "unit", "text": "Which unit is declared?"},
                      {"id": "extent", "text": "Has the whole interval been checked?"}],
        "decision": "Check the specification.", "addresses": ["unit", "extent"]})
    conclusions = {"findings": [
        {"answers": ["unit"], "text": "Declared in kV.", "refs": ["t1_0"]},
        {"answers": ["extent"], "text": "Scan is incomplete.", "refs": ["t1_0"], "status": "limited"}]}
    last = {"content": "<capstone-work>" + json.dumps(conclusions) + "</capstone-work>\n" + DONE["content"]}
    requests, events, state = run_sdk(tmp_path, cfg, [first, last], gateway)
    packet = work_view(requests[1])
    assert set(packet["open"]) == {"extent", "unit"}
    assert packet["decision_need"]["questions"]["unit"]["unreviewed"] == ["t1_0"]
    assert packet["decision_need"]["source_limits"] == {
        "t1_0": {"/data/scan_complete": False, "/data/history_verified": False}}
    assert state["result"]["outcome"] == "limited" and "unit" not in state["result"]["limits"]
    assert "extent" in state["result"]["limits"] and set(state["result"]["references"]) == {"t1_0"}
    assert state["model_count"] == 2 and len(requests) == 2
    assert len([e for e in events if e.get("type") == "model_request_pool" and e["status"] == "queued"]) == 2


def test_new_questions_can_follow_a_previous_read_without_issuing_a_planning_request(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"id": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "owner"})
    follow = select("agent_work", {"decision": "Check the newly found route.", "addresses": ["route"],
        "questions": [{"id": "route", "text": "Does the new link change the boundary?"}],
        "changes": [{"id": "link", "tool": READ, "arguments": {"key": "connection"}}]}, "follow")
    final = {"content": '<capstone-work>{"findings":[{"text":"The link is present.",'
                        '"answers":["route"],"refs":["link"]}]}</capstone-work>\n' + DONE["content"]}
    requests, _, state = run_sdk(tmp_path, cfg, [first, follow, final], gateway)
    assert work_view(requests[-1])["decision_need"]["questions"]["route"]["unreviewed"] == ["link"]
    assert state["result"]["outcome"] == "complete" and state["result"]["limits"] == []
    assert set(state["result"]["references"]) == {"link"}


@pytest.mark.parametrize("second, expected", [
    ({"id": "item", "text": "Which site?"}, 2),
    ({"id": "item", "text": "A different question"}, 1),
    ({"id": {}, "text": "A malformed question"}, 1),
])
def test_repeated_question_is_idempotent_but_never_replaced_by_an_advisory(tmp_path, second, expected):
    question = {"id": "item", "text": "Which site?"}
    def ask(key, q):
        return with_record(select("read", {"path": "input.txt"}, key), {
            "questions": [q], "decision": "Check this source.", "addresses": ["item"]})
    requests, _, state = run_sdk(tmp_path, config(), [ask("first", question), ask("second", second), DONE])
    current = work_view(requests[-1])["decision_need"]["questions"]["item"]
    assert len(current["unreviewed"]) == expected
    assert state["nodes"]["item"]["version"] == 1 and state["nodes"]["item"]["text"] == question["text"]
    assert sum(n["kind"] == "external" for n in state["nodes"].values()) == 2


@pytest.mark.parametrize("note", [
    '{"answer":"new"}', '{"changes":[{"tool":"write"}]}',
    '{"findings":[{"text":"Unverified","refs":["future"]}]}',
    '{"findings":[{"text":"Wrong target","refs":["t1_0"],"answers":["t1_0"]}]}',
    '{"findings":[{"text":"Wrong type","refs":["t1_0"],"answers":[{}]}]}',
    '{"findings":[],"findings":[{"text":"Repeated","refs":["t1_0"],"answers":["source"]}]}',
    '{"findings":[{"text":"Duplicate field","refs":["future"],"refs":["t1_0"],"answers":["source"]}]}',
    '{"findings":[{"text":"Forged","refs":["t1_0"],"status":"resolved"}]}',
    r'{"findings":[{"text":"\ud800","refs":["t1_0"]}]}',
    '{"findings": [{"text":"One","refs":["t1_0"]}]}\n<capstone-work>{}',
])
def test_invalid_final_work_record_never_changes_delivery_or_grants_an_action(tmp_path, note):
    read = with_record(select("read", {"path": "input.txt"}), {
        "questions": [{"id": "source", "text": "Which source can support a claim?"}]})
    last = {"content": "<capstone-work>" + note + "</capstone-work>\n" + DONE["content"]}
    _, _, state = run_sdk(tmp_path, config(), [read, last])
    assert set(state["nodes"]) == {"t1_0", "source"}
    assert state["result"] == {"text": "Ready.", "limits": ["source"], "outcome": "limited", "references": {}}


def test_final_record_is_never_extracted_from_cited_text_or_an_unfinished_answer():
    from capstone_agent.native_work import final_record
    from capstone_agent.answer_presentation import AnswerPresentationError
    note = '<capstone-work>{"findings":[]}</capstone-work>'
    assert final_record("<capstone-answer>" + note + "</capstone-answer>") is None
    assert final_record("Example: " + note + DONE["content"]) is None
    assert final_record(note + "<capstone-answer>cut off") == {}
    with pytest.raises(AnswerPresentationError):
        final_record(note)


def test_model_hands_off_business_choices_alongside_ordinary_tools(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"value": "basis-" + calls[-1]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = with_record(select(READ, {"key": "definition"}), {"decision": "Check two possible meanings."})
    next_read = select(READ, {"key": "coverage"}, "second")
    next_read["tool_calls"].append({**select(READ, {"key": "units"}, "third")["tool_calls"][0], "index": 1})
    second = with_record(next_read, {"decision": "Verify scope and units.", "basis": ["t1_0"],
        "unused": "", "findings": [{"text": "The definition is a candidate.", "refs": ["t1_0"]}]})
    requests, events, state = run_sdk(tmp_path, cfg, [first, second, DONE], gateway)
    assert len(requests) == 3 and sorted(calls) == ["coverage", "definition", "units"]
    assert "single-line // comment" not in json.dumps(requests[0]["messages"])
    assert len([e for e in events if e.get("type") == "model_request_pool" and e["status"] == "queued"]) == 3
    first_packet, packet = map(work_view, requests[1:])
    assert first_packet["objects"]["d_1"]["text"] == "Check two possible meanings."
    assert first_packet["observations"]["t1_0"]["targets"] == ["d_1"]
    decision = packet["decision_need"]["current_decision"]
    assert packet["objects"][decision]["text"] == "Verify scope and units."
    assert packet["objects"][decision]["refs"] == ["t1_0"]
    assert packet["decision_need"]["last_selection"]["seen"] == ["t1_0"]
    assert all(packet["observations"][k]["targets"] == [decision] for k in packet["decision_need"]["obtained"])
    assert packet["index"]["t1_0"]["expand_with_focus"] == "t1_0"
    finding, = packet["findings"].values()
    assert finding["refs"] == ["t1_0"] and finding["text"] == "The definition is a candidate."
    assert "private action description" not in json.dumps(packet)
    assert set(state["result"]["references"]) == {"t1_0"}


@pytest.mark.parametrize("note", [
    "no json", {"changes": [{"id": "added", "tool": "write"}]}, {"decision": "Check", "basis": ["future"]},
    {"findings": [{"text": "Unsupported", "refs": ["unknown"]}]},
    {"decision": "Check", "findings": [{"text": "Unsupported", "refs": [], "status": "supported"}]},
    {"decision": "x" * 1025}, {"decision": "A", "answer": {"text": "invented"}},
    '{"decision":"A"}</capstone-work><capstone-work>{"decision":"B"}',
    r'{"decision":"\ud800"}',
])
def test_advisory_record_cannot_inject_actions_or_block_valid_reads(tmp_path, note):
    read = with_record(select("read", {"path": "input.txt"}), note)
    requests, _, state = run_sdk(tmp_path, config(), [read, DONE])
    packet = work_view(requests[1])
    assert packet["reason"] != "repair"
    assert not packet["findings"] and packet["decision_need"]["current_decision"] is None
    assert not packet["diagnostic"] and "selected file result" in json.dumps(packet)
    assert list(state["nodes"]) == ["t1_0"] and state["result"]["text"] == "Ready."


def test_ordinary_read_does_not_promote_comments_or_quoted_tags(tmp_path):
    read = select("read", {"path": "input.txt"})
    read["content"] = '// <capstone-work>{"decision":"secret comment"}</capstone-work>'
    read["reasoning_content"] = '<capstone-work>{"decision":"hidden thought"}</capstone-work>'
    requests, _, state = run_sdk(tmp_path, config(), [read, DONE])
    assert list(state["nodes"]) == ["t1_0"]
    assert all(s not in json.dumps(work_view(requests[-1])) for s in ("secret comment", "hidden thought"))


CHECK = "data_gateway_check_rows"
FETCH = "data_gateway_fetch_rows"


def checked_catalog(cfg, upstream, *, same_owner=True):
    def descriptor(checking):
        props: dict[str, dict] = {"request": {"type": "object"}, "expected_source_revision": {"type": "string"}}
        if not checking:
            props["expected_query_ref"] = {"anyOf": [{"type": "string"}, {"type": "null"}]}
        return {"description": "Preflight a request." if checking else "Retrieve the checked rows.",
                "inputSchema": {"type": "object", "required": ["request"], "properties": props,
                                "additionalProperties": False},
                "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
                "progressive": {"provider_id": "sample" if same_owner or checking else "other",
                                "registration_id": "reads", "toolset_id": "verified"}}

    catalog = {"tools": {CHECK: descriptor(True), FETCH: descriptor(False)},
               "tool_hashes": {CHECK: "b" * 64, FETCH: "c" * 64}, "revision": "a" * 64}
    cfg["applicationPolicy"]["allowed_tools"] += [CHECK, FETCH]
    cfg["dataGateway"] = {"catalog": catalog, "grant": "loopback-only", "taskId": REQUEST.task_id}
    gateway = DataGatewayAccess(SimpleNamespace(call=upstream), catalog)
    gateway.bind(REQUEST.task_id, REQUEST.parent_attempt_id, {CHECK, FETCH})
    return gateway


def checked_result(args):
    from hashlib import sha256
    original = json.dumps(args["request"], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return {"status": "ok", "data": {"query_ref": "d" * 64, "request_sha256": sha256(original.encode()).hexdigest(),
            "source_revision": "version-1", "scan_risk": "bounded_or_indexed",
            "execution_allowed": True, "query_executed": False}}


def test_step_progress_uses_bounded_instruction_terms_without_protocol_prose():
    from capstone_agent.native_work import _step_action_label
    config = {'dataGateway': {'catalog': {'tools': {'x': {'description': '读取入口：use raw_field 查询'}}}}}
    scope = {'kind': 'metrics', 'queries': ['风电', '光伏', 'secret', '未授权']}
    label = _step_action_label(config, ['x'], None, scopes=[scope], instruction='核对风电与光伏')
    assert label == '检索指标（风电、光伏等共 4 个检索词）'
    assert 'raw_field' not in _step_action_label(config, ['x'], 'Check the records')
    assert _step_action_label(config, ['x'], '核对出力口径') == '核对出力口径'
    from capstone_agent.reader_update import clean_label
    terms = ['调度口径风电有功功率', '含低压分布式光伏发电电力', '总出力']
    scope = {'kind': 'metrics', 'queries': terms}
    long = _step_action_label(config, ['x'], None, scopes=[scope], instruction='与'.join(terms))
    assert clean_label(long) == long and long.endswith('）')
    assert _step_action_label(config, ['x'], None, scopes=[{'job': True}]) == '核对查询任务进度'
    assert _step_action_label(config, ['x'], None, scopes=[{'metric': True}]) == '查询指定指标的量测数据'


def test_an_unbound_decision_label_cannot_block_a_validated_execution_choice(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(name)
        if name == CHECK:
            return {"structuredContent": checked_result(arguments)}
        return {"structuredContent": {"status": "ok", "data": {"count": 4}}}

    cfg = config()
    gateway = checked_catalog(cfg, upstream)
    first = select(CHECK, {"request": {"key": "selected"}, "expected_source_revision": "version-1"}, "first")
    second = select("agent_work", {"decision": "Use the approved read.", "addresses": ["undeclared"],
                                   "execute": [{"node": "t1_0"}]}, "second")
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, DONE], gateway)
    assert calls == [CHECK, FETCH] and work_view(requests[2])["reason"] == "synthesis"
    assert "undeclared" not in state["nodes"]
    assert not any("undeclared" in row.get("targets", []) for row in state["nodes"].values())


@pytest.mark.parametrize("execute", [True, False])
def test_same_model_choice_can_preflight_and_read_an_unchanged_request(tmp_path, execute):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments))
        if name == CHECK:
            return {"structuredContent": checked_result(arguments)}
        return {"structuredContent": {"status": "ok", "data": {"count": 4}}}

    cfg = config()
    gateway = checked_catalog(cfg, upstream)
    arguments = {"request": {"table": "records", "fields": ["area", "code"], "value": "一区", "unused": None},
                 "expected_source_revision": "version-1"}
    plan = [{"id": "preview", "tool": CHECK, "arguments": arguments}]
    if execute:
        plan.append({"id": "rows", "tool": FETCH, "from_request": "preview"})
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}), DONE], gateway)
    assert work_view(requests[0])["transfers"] == {FETCH: [CHECK]}
    for req in requests:
        schema = next(t["function"]["parameters"] for t in req["tools"] if t["function"]["name"] == "agent_work")
        assert ("execute" in schema["properties"]) == bool(work_view(req)["decision_need"].get("can_execute"))
    expected = [(CHECK, arguments)]
    if execute:
        expected.append((FETCH, {**arguments, "expected_query_ref": "d" * 64}))
    assert calls == expected and state["model_count"] == 2
    assert set(work_view(requests[1])["eligible_refs"]) == ({"preview", "rows"} if execute else {"preview"})


@pytest.mark.parametrize("change", ["digest", "revision", "permission", "risk", "issued", "approval", "partial",
                                    "revoked", "refresh", "changed", "owner", "reference", "contract"])
def test_bound_gateway_request_never_uses_unverified_preflight(tmp_path, change):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(name)
        source = checked_result(arguments)
        altered = {"digest": {"request_sha256": "a" * 64}, "revision": {"source_revision": "another"},
                   "permission": {"execution_allowed": False}, "risk": {"scan_risk": "unbounded"},
                   "issued": {"query_executed": True}, "approval": {"approval_required": True},
                   "reference": {"query_ref": 2}}
        source["data"].update(altered.get(change, {}))
        if change == "partial":
            source["status"] = "partial"
        return {"structuredContent": source}

    cfg = config()
    gateway = checked_catalog(cfg, upstream, same_owner=change != "owner")
    task = REQUEST.task_id
    grant = gateway.work_grants(task, {CHECK, FETCH})[FETCH]
    if change == "owner":
        assert not grant.transfers
        return
    args = {"request": {"table": "items"}, "expected_source_revision": "version-1"}
    call = {"call_id": "check1", "name": CHECK, "arguments": args}
    asyncio.run(gateway.call(task, call))
    if change == "revoked":
        gateway.revoke(task)
    if change == "refresh":
        asyncio.run(gateway.call(task, {**call, "call_id": "refresh",
                                      "observation_policy": {"refresh_reason": "Verify revision"}}))
    if change == "changed":
        gateway._tasks[task]["issued"]["check1"]["arguments"]["request"]["table"] = "other"
    if change == "contract":
        gateway._tasks[task]["catalog"]["tools"][FETCH]["inputSchema"]["properties"]["extra"] = {"type": "string"}
    assert grant.transfers[CHECK]("check1") is None and set(calls) == {CHECK}


@pytest.mark.parametrize("dependent", [True, False])
def test_preflight_denied_is_a_limit_even_if_the_transport_succeeded(tmp_path, dependent):
    called = []

    async def upstream(name, arguments, catalog):
        called.append(name)
        result = checked_result(arguments)
        result["data"].update(execution_allowed=False, approval_required=True)
        return {"structuredContent": result}

    cfg = config()
    gateway = checked_catalog(cfg, upstream)
    args = {"request": {"table": "areas"}}
    first = (select("agent_work", {"changes": [{"id": "review", "tool": CHECK, "arguments": args},
                                             {"id": "guarded", "tool": FETCH, "from_request": "review"}]})
             if dependent else select(CHECK, args))
    requests, _, state = run_sdk(tmp_path, cfg, [first, DONE], gateway)
    key = "review" if dependent else "t1_0"
    view = work_view(requests[1])
    assert called == [CHECK] and state["result"]["outcome"] == "limited"
    assert key in view["decision_need"]["coverage_limits"] and view["index"][key]["status"] == "gap"
    if dependent:
        assert view["limits"]["guarded"]["status"] == "blocked"


def test_rereading_a_verified_region_changes_the_decision_and_keeps_other_fields_available(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        return {"structuredContent": {"status": "ok", "data": {"count": 7, "unit": "kg", "other": 9}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "site"}, "root")
    see = select("agent_observation_read", {"work_node": "t1_0", "pointers": ["/data/count", "/data/unit"]}, "a")
    again = select("agent_observation_read", {"observation_ref": "root",
                                              "pointers": ["/data/unit", "/data/count"]}, "b")
    sent = []

    def fresh():
        node, = work_view(sent[-1])["decision_need"]["seen_before"].values()
        return select("agent_work", {"inspect": [{"node": node, "pointer": "/data/other"}]}, "c")

    requests, _, state = run_sdk(tmp_path, cfg, [first, see, again, fresh, DONE], gateway, on_request=sent.append)
    assert calls == ["site"]
    repeat = work_view(requests[3])
    assert repeat["reason"] == "reconsider"
    assert repeat["decision_need"]["new"] == []
    original, = work_view(requests[2])["decision_need"]["expanded"]
    duplicate, = repeat["decision_need"]["reused"]
    assert repeat["decision_need"]["seen_before"] == {duplicate: original}
    assert repeat["index"][duplicate]["source_node"] == "t1_0"
    assert duplicate not in repeat["observations"] and original in repeat["observations"]
    assert "agent_observation_read" not in [t["function"]["name"] for t in requests[3]["tools"]]
    latest = work_view(requests[4])
    assert "agent_observation_read" in [t["function"]["name"] for t in requests[4]["tools"]]
    assert latest["reason"] == "synthesis" and latest["decision_need"]["seen_before"] == {}
    key, = latest["decision_need"]["expanded"]
    assert latest["observations"][key]["summary"]["value"] == 9
    assert state["nodes"][key]["depends"] == ["t1_0"]


def test_equal_values_from_other_origins_or_different_offsets_are_distinct_material(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"items": [4, 4]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "north"}, "north")
    first["tool_calls"].append({**select(READ, {"key": "south"}, "south")["tool_calls"][0], "index": 1})

    def inspect(ref, offset, size, call):
        return select("agent_observation_read", {"observation_ref": ref, "pointer": "/data/items",
                                                 "offset": offset, "limit": size}, call)

    requests, _, state = run_sdk(tmp_path, cfg, [first, inspect("north", 0, 1, "p1"),
        inspect("north", 1, 1, "p2"), inspect("south", 1, 1, "p3"), inspect("south", 1, 5, "p4"), DONE], gateway)
    for request in requests[2:5]:
        assert not work_view(request)["decision_need"]["seen_before"]
    assert len(work_view(requests[-1])["decision_need"]["seen_before"]) == 1
    assert work_view(requests[-1])["reason"] == "reconsider"
    assert len(state["nodes"]) == 6


def test_accepted_same_turn_update_precedes_execution_without_inference_or_feedback(tmp_path):
    cfg = config()
    first = with_record(select("write", {"path": "receipt.txt", "content": "test"}), {
        "decision": "Private decision note", "reader": {"action": "scope", "terms": ["selected source"]}})
    again = with_record(select("read", {"path": "input.txt"}, "duplicate"), {
        "decision": "Recheck internally", "reader": {"action": "scope", "terms": ["selected source"]}})
    receipt = tmp_path / "task" / "receipt.txt"
    before = []
    requests, events, state = run_sdk(tmp_path, cfg, [first, again, DONE],
                                      on_progress=lambda _: before.append(receipt.exists()))
    progress, = [e for e in events if e.get("type") == "reader_update"]
    update = progress["reader_update"]
    assert update["action"] == "scope" and update["terms"] == ["selected source"]
    assert update["kind"] == "intent" and update["revision"] == 1 and update["through"] == 1
    # Pi announces the tool before the admission hook. The operation itself
    # must still wait until the host has published the accepted choice.
    assert before == [False] and receipt.read_text() == "test"
    assert events.index(progress) < next(i for i, e in enumerate(events) if e["type"] == "tool_execution_end")
    assert "Private decision" not in json.dumps(update) and "private action" not in json.dumps(update)
    assert "selected file result" not in json.dumps(update) and update["id"] not in json.dumps(requests)
    assert len(requests) == state["model_count"] == 3


@pytest.mark.parametrize("bad", [
    {"action": "scope", "terms": ["invented"]}, {"action": "complete", "terms": ["selected source"]},
    {"action": "compare", "terms": ["selected source"]},
    {"action": "scope", "terms": ["selected source"], "text": "I have verified all results."},
    {"action": "scope", "terms": [{"text": "selected source"}]}, "publish raw process text"])
def test_invalid_reader_note_omits_only_the_update(tmp_path, bad):
    first = with_record(select("read", {"path": "input.txt"}), {"decision": "Read the file", "reader": bad})
    requests, events, state = run_sdk(tmp_path, config(), [first, DONE])
    assert not [e for e in events if e.get("type") == "reader_update"]
    assert any(e.get("type") == "reader_update_omitted" for e in events)
    assert work_view(requests[-1])["decision_need"]["current_decision"]
    assert "selected file result" in json.dumps(work_view(requests[-1]))
    assert len(requests) == state["model_count"] == 2


@pytest.mark.parametrize("case", range(4))
def test_an_accepted_preflight_offers_an_optional_unchanged_execution(tmp_path, case):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments))
        data = checked_result(arguments)
        if name == FETCH:
            return {"structuredContent": {"status": "ok", "data": {"items": [2, 3]}}}
        if arguments["request"]["key"] == "rejected":
            data["data"]["approval_required"] = True
        return {"structuredContent": data}

    cfg = config()
    gateway = checked_catalog(cfg, upstream)
    arguments = {"request": {"key": "first", "code": "abc"}, "expected_source_revision": "version-1"}
    preview = select(CHECK, arguments, "checked")
    preview["tool_calls"].append({**select(CHECK, {"request": {"key": "rejected"}}, "denied")["tool_calls"][0],
                                  "index": 1})
    invalid = [
        [{"node": "t1_1"}],
        [{"node": "t1_0", "tool": "unpublished"}],
        [{"node": "t1_0", "arguments": {"request": {"key": "tampered"}}}],
        [{"node": "t1_0"}, {"node": "t1_0", "tool": FETCH}],
    ]
    attempt = select("agent_work", {"execute": invalid[case]}, f"bad{case}")
    execute = select("agent_work", {"execute": [{"node": "t1_0"}]}, "ok")
    requests, _, state = run_sdk(tmp_path, cfg, [preview, attempt, execute, DONE], gateway)
    for request in requests[1:-1]:
        view = work_view(request)
        assert view["decision_need"]["can_execute"] == {"t1_0": [FETCH]}
    assert work_view(requests[2])["reason"] == "repair"
    final = work_view(requests[-1])
    assert "can_execute" not in final["decision_need"]
    assert len(calls) == 3 and calls[-1] == (FETCH, {**arguments, "expected_query_ref": "d" * 64})
    key, = final["decision_need"]["obtained"]
    assert final["observations"][key]["summary"]["result"]["data"]["items"] == [2, 3]
    assert state["model_count"] == len(requests)


def test_gateway_view_counts_only_issued_arrays_and_preserves_original_labels():
    from copy import deepcopy
    from capstone_agent.native_work import _gateway_view

    args = {"expected_service_sha256": "b" * 64, "expected_source_revision": "r" * 220,
            "request": {"selected": "identity", "omitted": None}}
    original = deepcopy(args)
    source = {"status": "partial", "data": {"a/b~c": list(range(43)), "empty": [],
              "total": 108, "next_offset": 43, "complete": False, "has_more": True}}
    preview = [json.dumps({"preview_truncated": True, "full_result": {"path": "private"},
                           "preview": {"data": {"a/b~c": [1, 2]}}})]
    text, outline = _gateway_view(source, args, "issued", preview)
    assert outline["returned_items"] == {"/data/a~1b~0c": 43, "/data/empty": 0}
    assert outline["page"] == {"next_offset": 43, "complete": False, "has_more": True}
    assert outline["source_limits"] == {"/data/complete": False, "/data/has_more": True}
    assert outline["query_excerpt"].startswith('{"request":{"selected":"identity"')
    assert outline["query_excerpt"].endswith("…") and args == original
    assert "private" not in text and "private" not in json.dumps(outline)
    for data in ({"next_offset": -1, "has_more": 1, "complete": "yes", "total": 342},
                 {str(i) + "水" * 80: [i] for i in range(300)}, {}, [1, 2]):
        _, other = _gateway_view({"status": "ok", "data": data}, args, "issued", [])
        assert "page" not in other and len(json.dumps(other, ensure_ascii=False).encode()) < 4096
        if isinstance(data, list):
            assert other["returned_items"] == {"/data": 2}
        if len(data) > 64:
            assert other["index_partial"] is True


@pytest.mark.parametrize("planned", [False, True])
def test_reader_alias_and_object_fields_use_the_actual_issued_root(tmp_path, planned):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(name)
        return {"structuredContent": {"status": "ok", "data": {"object": {"key": "north"}, "a/b": "found",
                                      "items": [{"n": i} for i in range(43)], "next_offset": None}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "north"}, "north")
    selections = [{"pointer": "/summary/result/data/items", "fields": ["n"], "offset": 42, "limit": 10},
                  {"fields": ["object", "a/b", "next_offset"]},
                  {"pointers": ["/result/data/object/key", "/structuredContent/data/items/3/n"]}]
    if planned:
        reads = [select("agent_work", {"inspect": [{"node": "t1_0", **s} for s in selections]}, "inspect")]
    else:
        reads = [select("agent_observation_read", {"work_node": "t1_0", **s}, f"call_{i}")
                 for i, s in enumerate(selections)]
    requests, _, state = run_sdk(tmp_path, cfg, [first, *reads, DONE], gateway)
    start = work_view(requests[1])["index"]["t1_0"]["outline"]
    assert start["returned_items"] == {"/data/items": 43} and start["page"] == {"next_offset": None}
    assert "view_prefixes" not in start
    views = [json.loads(row["receipt"]["summary"]) for row in state["nodes"].values()
             if row.get("tool") == "agent_observation_read"]
    assert len(views) == 3 and calls == [READ]
    assert all(row["complete"] is True for row in views)
    assert any(s["value"] == [{"n": 42}] and s["total"] == 43 for s in views)
    assert any(s["value"] == {"/data/object": {"key": "north"}, "/data/a~1b": "found",
                              "/data/next_offset": None} for s in views)
    assert any(s["value"] == {"/data/object/key": "north", "/data/items/3/n": 3} for s in views)


@pytest.mark.parametrize("extra", [{"next_offset": 0}, {"value": "not an array"}, {"total": True},
    {"complete": True}, {"missing_pointers": ["/amount"]}, {"budget_trimmed": False}, {"gaps": ["field"]}])
def test_missing_fields_and_unclear_limits_are_not_ordinary_reader_windows(extra):
    from capstone_agent.native_work import _page_boundary
    page = dict(value=[1, 2], next_offset=4, total=12, complete=False, budget_trimmed=True)
    assert _page_boundary({**page, **extra}) is None


def test_reader_marks_only_its_own_trimmed_page_and_keeps_the_exact_window(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {
            "items": [{"id": i, "body": "k" * 2000} for i in range(18)]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "site"}, "root")
    see = select("agent_work", {"inspect": [{"node": "t1_0", "pointer": "/data/items",
                   "offset": 2, "limit": 16}]}, "page")
    requests, _, state = run_sdk(tmp_path, cfg, [first, see, DONE], gateway)
    view = work_view(requests[2])
    page, = view["decision_need"]["expanded"]
    observed = view["observations"][page]["summary"]
    assert observed["budget_trimmed"] and 0 < len(observed["value"]) < 16
    assert view["index"][page]["outline"]["inspection_window"] == {
        "total": 18, "next_offset": 2 + len(observed["value"]), "offset": 2,
        "returned": len(observed["value"]), "budget_trimmed": True, "complete": False}
    assert view["index"][page]["source_node"] == "t1_0"
    assert state["nodes"][page]["status"] == "partial"


def test_reader_alias_never_replaces_a_real_root_or_drops_explicit_paging(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "result": {"label": "top"},
                                      "data": {"label": "inner", "other": "value"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    requests, _, state = run_sdk(tmp_path, cfg, [
        select(READ, {"key": "north"}, "north"),
        select("agent_work", {"inspect": [{"node": "t1_0", "pointer": "/result/label"},
                                            {"node": "t1_0", "fields": ["label"], "offset": 10}]}, "inspect"), DONE], gateway)
    results = [row for row in state["nodes"].values() if row.get("tool") == "agent_observation_read"]
    assert sorted(r["status"] for r in results) == ["error", "ok"]
    row, = [r for r in results if r["status"] == "ok"]
    assert json.loads(row["receipt"]["summary"])["value"] == "top"
    assert len(work_view(requests[-1])["diagnostic_refs"]) == 1


def test_preflight_not_offered_again_after_a_matching_direct_read(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(name)
        if name == CHECK:
            return {"structuredContent": checked_result(arguments)}
        return {"structuredContent": {"status": "ok", "data": {"result": "verified"}}}

    cfg = config()
    gateway = checked_catalog(cfg, upstream)
    args = {"request": {"key": "same"}, "expected_source_revision": "version-1"}
    requests, _, _ = run_sdk(tmp_path, cfg, [select(CHECK, args, "check"),
        select(FETCH, {**args, "expected_query_ref": "d" * 64}, "execute"), DONE], gateway)
    assert work_view(requests[1])["decision_need"]["can_execute"] == {"t1_0": [FETCH]}
    assert "can_execute" not in work_view(requests[-1])["decision_need"]
    assert calls == [CHECK, FETCH]


def test_reader_alias_is_not_an_independent_observation(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"key": "source"}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    requests, _, _ = run_sdk(tmp_path, cfg, [
        select(READ, {"key": "north"}, "north"),
        select("agent_observation_read", {"work_node": "t1_0", "pointer": "/summary/result/data/key"}, "alias"),
        select("agent_work", {"inspect": [{"node": "t1_0", "pointer": "/data/key"}]}, "exact"), DONE], gateway)
    final = work_view(requests[-1])
    assert final["reason"] == "reconsider"
    assert len(final["decision_need"]["seen_before"]) == 1
    assert not final["decision_need"]["new"]


@pytest.mark.parametrize("count", [4, 16])
def test_delivery_preserves_named_judgments_without_a_repair_turn(tmp_path, count):
    questions = [{"id": f"q{i}", "text": f"Which item {i}?"} for i in range(4)]
    rows = [{"id": f"result-{i}", "text": f"Item {i} is listed.", "status": "supported",
             "answers": [f"q{i % 4}"], "refs": ["t1_0"]} for i in range(count)]
    final = {"deliver": "Ready.", "questions": questions, "findings": rows}
    requests, events, state = run_sdk(tmp_path, config(), [
        select("read", {"path": "input.txt"}, "source"), select("agent_work", final, "deliver")])
    assert len(requests) == 2 and state["result"]["outcome"] == "complete"
    assert state["result"]["references"] == {"t1_0": "source"}
    assert not any(e.get("isError") for e in events if e["type"] == "tool_execution_end")
    for row in rows:
        saved = state["nodes"][row["id"]]
        assert saved["kind"] == "finding" and saved["targets"] == row["answers"]
        assert saved["refs"] == ["t1_0"] and saved["version"] == 1


@pytest.mark.parametrize("problem", ["same", "source", "receipt", "question", "missing", "unknown", "invalid_id",
                                     "unassessed", "text_id"])
def test_invalid_delivery_cannot_drop_judgments_or_publish_a_rejected_draft(tmp_path, problem):
    rows = [{"id": "f1", "text": "Private assessment X914", "refs": ["t1_0"], "answers": ["q"]},
            {"id": "f2", "text": "Private assessment Y752", "refs": ["t1_0"], "answers": ["q"]}]
    final = {"deliver": "Private draft W488", "basis": ["t1_0"],
             "questions": [{"id": "q", "text": "Is it listed?"}], "findings": rows}
    if problem == "missing":
        rows[1]["answers"] = ["missing_question"]
    elif problem == "unassessed":
        final["questions"].append({"id": "extra", "text": "Unanswered?"})
    elif problem == "unknown":
        rows[1]["unexpected"] = "Private field A814"
    elif problem == "text_id":
        rows[1]["id"] = "Private field A814"
    else:
        rows[1]["id"] = {"same": "f1", "source": "t1_0", "receipt": "source",
                         "question": "q", "invalid_id": "1illegal"}[problem]
    requests, events, state = run_sdk(tmp_path, config(), [
        select("read", {"path": "input.txt"}, "source"), select("agent_work", final, "failed"), DONE])
    rejected, = [e for e in events if e["type"] == "tool_execution_end" and e.get("toolName") == "agent_work"]
    assert rejected["isError"]
    repair = work_view(requests[2])
    assert repair["reason"] == "repair" and repair["diagnostic"] and "t1_0" in repair["eligible_refs"]
    assert set(state["nodes"]) == {"t1_0"} and not state["result"]["references"]
    assert "Private" not in json.dumps([events, requests[2]["messages"]])
    assert "Received arguments" not in json.dumps([events, repair])


def test_delivery_cannot_change_an_existing_named_judgment(tmp_path):
    finding = {"id": "kept", "text": "The first entry.", "refs": ["t1_0"]}
    second = with_record(select("read", {"path": "input.txt"}, "again"), {"findings": [finding]})
    bad = {"deliver": "Private draft", "findings": [{**finding, "text": "A changed entry."}]}
    good = {"deliver": "Ready.", "findings": [finding]}
    requests, _, state = run_sdk(tmp_path, config(), [
        select("read", {"path": "input.txt"}, "source"), second, select("agent_work", bad, "bad"),
        select("agent_work", good, "good")])
    assert work_view(requests[2])["findings"]["kept"]["text"] == finding["text"]
    assert work_view(requests[3])["reason"] == "repair"
    assert state["nodes"]["kept"]["version"] == 1
    assert state["result"]["references"] == {"t1_0": "source"} and state["result"]["outcome"] == "complete"


@pytest.mark.parametrize("kind", ["partial", "gap", "conflict"])
def test_host_bounds_mixed_finding_status_without_a_separate_model_decision(tmp_path, kind):
    calls = []

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        calls.append(key)
        limited = key == "second"
        return {"structuredContent": {"status": (kind if kind != "gap" else "ok") if limited else "ok",
                                      "data": {"key": key},
                                      "gaps": [{"code": "no_records"}] if limited and kind == "gap" else []}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "first"}, "a")
    first["tool_calls"].append({**select(READ, {"key": "second"}, "b")["tool_calls"][0], "index": 1})
    finish = select("agent_work", {"deliver": "Ready.", "findings": [
        {"id": "confirmed", "text": "The first entry is present.", "refs": ["t1_0"]},
        {"id": "uncertain", "text": "The second entry requires review.", "refs": ["t1_0", "t1_1"]}]}, "done")
    requests, _, state = run_sdk(tmp_path, cfg, [first, finish], gateway)
    assert len(requests) == 2 and sorted(calls) == ["first", "second"]
    assert "evidence" not in work_view(requests[0])["decision_need"]
    assert work_view(requests[1])["decision_need"]["evidence"] == {"restricted": {"t1_1": kind}}
    assert state["nodes"]["confirmed"]["status"] == "supported"
    assert state["nodes"]["uncertain"]["status"] == state["result"]["outcome"] == "limited"
    assert set(state["result"]["references"]) == {"t1_0", "t1_1"}


def test_repair_retains_the_evidence_boundary_and_cites_only_the_corrected_choice(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "partial", "data": {"part": 2}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    bad = select("agent_work", {"deliver": "Unverified draft", "findings": [
        {"text": "All data are present", "status": "supported", "refs": ["t1_0"]}]}, "bad")
    fixed = select("agent_work", {"deliver": "Ready.", "findings": [
        {"text": "Only one part is available.", "refs": ["t1_0"]}]}, "fixed")
    requests, _, state = run_sdk(tmp_path, cfg, [select(READ, {"key": "second"}, "a"), bad, fixed], gateway)
    original, repair = map(work_view, requests[1:])
    assert repair["reason"] == "repair" and "Unverified observation" in repair["diagnostic"]
    assert original["decision_need"]["evidence"] == repair["decision_need"]["evidence"]
    assert "Unverified draft" not in json.dumps(repair)
    assert state["result"]["references"] == {"t1_0": "a"} and state["result"]["outcome"] == "limited"


def test_delivery_resolves_prior_limitations_only_with_new_verified_evidence(tmp_path):
    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        if key == "first":
            return {"structuredContent": {"status": "ok", "data": {}, "gaps": [{"code": "missing"}]}}
        return {"structuredContent": {"status": "ok", "data": {"value": 42}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "first"}, "call-first")
    second = select("agent_work", {"changes": [{"id": "second", "tool": READ, "arguments": {"key": "second"}}]}, "plan-second")
    bad_resolve = select("agent_work", {"deliver": "Bad.", "findings": [
        {"text": "Invalid resolve.", "refs": ["second"], "resolves": ["second"]}]}, "bad")
    good_resolve = select("agent_work", {"deliver": "Ready.", "findings": [
        {"text": "Verified from second source.", "refs": ["second"], "resolves": ["t1_0"]}]}, "good")
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, bad_resolve, good_resolve], gateway)
    assert work_view(requests[2])["reason"] == "synthesis"
    assert work_view(requests[3])["reason"] == "repair"
    assert state["result"]["outcome"] == "complete"
    assert state["result"]["limits"] == []
    assert set(state["result"]["references"]) == {"second"}


def test_delivery_keeps_unresolved_second_limit_and_rejects_capability_resolve(tmp_path):
    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        if key in {"first", "extra"}:
            return {"structuredContent": {"status": "partial", "data": {"key": key}}}
        return {"structuredContent": {"status": "ok", "data": {"value": 99}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load"]
    cfg["thinInitialContext"] = True
    load = select("agent_tool_load", {"names": [READ]}, "load")
    pair = select("agent_work", {"changes": [
        {"id": "first", "tool": READ, "arguments": {"key": "first"}},
        {"id": "extra", "tool": READ, "arguments": {"key": "extra"}}]}, "pair")
    bad_cap_resolve = select("agent_work", {"deliver": "Bad.", "findings": [
        {"text": "Load cannot resolve.", "refs": ["t1_0"], "resolves": ["first"]}]}, "bad-cap")
    third = select("agent_work", {"changes": [
        {"id": "third", "tool": READ, "arguments": {"key": "third"}}]}, "third")
    partial_resolve = select("agent_work", {"deliver": "Ready.", "findings": [
        {"text": "Resolved first only.", "refs": ["third"], "resolves": ["first"]}]}, "partial")
    requests, _, state = run_sdk(tmp_path, cfg, [load, pair, bad_cap_resolve, third, partial_resolve], gateway)
    assert work_view(requests[3])["reason"] == "repair"
    assert state["result"]["outcome"] == "limited"
    assert state["result"]["limits"] == ["extra"]


@pytest.mark.parametrize("valid", [True, False])
def test_final_work_record_supports_valid_resolves_and_omits_invalid_resolves(tmp_path, valid):
    async def upstream(name, arguments, catalog):
        if arguments["key"] == "first":
            return {"structuredContent": {"status": "ok", "data": {}, "gaps": [{"code": "missing"}]}}
        return {"structuredContent": {"status": "ok", "data": {"value": 7}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select(READ, {"key": "first"}, "call-first")
    second = select("agent_work", {"changes": [
        {"id": "second", "tool": READ, "arguments": {"key": "second"}}]}, "call-second")
    resolves = ["t1_0"] if valid else ["missing_node"]
    final = {"content": "<capstone-work>" + json.dumps({
        "findings": [{"text": "Checked.", "refs": ["second"], "resolves": resolves}]
    }) + "</capstone-work>\n" + DONE["content"]}
    _, _, state = run_sdk(tmp_path, cfg, [first, second, final], gateway)
    if valid:
        assert state["result"]["outcome"] == "complete"
        assert state["result"]["limits"] == []
        assert set(state["result"]["references"]) == {"second"}
    else:
        assert state["result"]["outcome"] == "limited"
        assert state["result"]["limits"] == ["t1_0"]


def test_basis_or_addresses_defaults_decision_and_active_tools_run_with_work(tmp_path):
    first = select("read", {"path": "input.txt"}, "first")
    with_work = select("agent_work", {"changes": [{"id": "q1", "kind": "question", "text": "Verify", "version": 0, "status": "open"}],
                                       "basis": ["t1_0"], "addresses": ["q1"]}, "work-only")
    with_work["tool_calls"].append({**select("write", {"path": "note.txt", "content": "ok"}, "write-1")["tool_calls"][0], "index": 1})
    final = {"content": '<capstone-work>{"findings":[{"text":"Verified.","refs":["t1_0"],"answers":["q1"]}]}</capstone-work>\n' + DONE["content"]}
    requests, _, state = run_sdk(tmp_path, config(), [first, with_work, final])
    assert state["result"]["outcome"] == "complete"
    assert any(node.get("kind") == "decision" and node.get("text") == "Record current work step"
               for node in state["nodes"].values())
    assert any(node.get("receipt", {}).get("ref") == "write-1" for node in state["nodes"].values())
    assert "repair" not in [work_view(r)["reason"] for r in requests]


def test_thin_tool_view_repeated_gateway_load_and_truncated_preview_preserve_activation(tmp_path):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"value": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["dataGateway"]["catalog"]["tools"][READ]["outputSchema"] = {
        "type": "object",
        "properties": {f"col_{i}": {"type": "string", "description": "x" * 180} for i in range(40)},
    }
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    cfg["thinInitialContext"] = True

    first_load = select("agent_tool_load", {"names": [READ]}, "load-1")
    second_load = select("agent_tool_load", {"names": [READ]}, "load-2")
    call_gateway = select(READ, {"key": "alpha"}, "call-gateway")
    requests, events, state = run_sdk(tmp_path, cfg, [first_load, second_load, call_gateway, DONE], gateway)
    assert state["result"]["outcome"] == "complete"
    first_payload = work_view(requests[1])["observations"]["t1_0"]["summary"]
    assert first_payload["preview_truncated"] is True
    assert first_payload["activation"] == "next_turn"
    assert first_payload["loaded"] == [READ]
    assert READ in first_payload["active_tools"]
    second_end = next(e for e in events if e.get("type") == "tool_execution_end" and e.get("toolCallId") == "load-2")
    second_payload = json.loads(second_end["result"]["content"][0]["text"])
    assert second_payload["activation"] == "already_active"
    assert READ in second_payload["active_tools"]
    assert work_view(requests[1])["reason"] == "capability"
    assert READ in work_view(requests[1])["activation"]["active_tools"]


def test_work_continuation_ignores_string_next_action_and_follows_provenance(tmp_path):
    calls = []

    async def upstream(name, arguments, catalog):
        calls.append(arguments["key"])
        if arguments["key"] == "initial":
            return {"structuredContent": {
                "status": "partial",
                "data": {"has_more": True, "next_action": "fetch_next_page"},
                "provenance": {"next_actions": [{"tool": READ, "arguments": {"key": "from-source"}}]},
            }}
        return {"structuredContent": {"status": "ok", "next": "resolved"}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [{"id": "start", "tool": READ, "arguments": {"key": "initial"}}]
    follow = {"id": "selected", "tool": READ, "follow": {"node": "start", "pointer": "/provenance/next_actions/0"}}
    requests, _, state = run_sdk(tmp_path, cfg, [select("agent_work", {"changes": plan}),
                                                  select("agent_work", {"changes": [follow]}), DONE], gateway)
    assert work_view(requests[1])["decision_need"]["can_advance"]
    assert calls == ["initial", "from-source"]
    assert state["result"]["outcome"] == "complete"


def test_deliver_rejects_json_metadata_envelope_and_allows_prose_retry(tmp_path):
    read = select("read", {"path": "input.txt"}, "first")
    meta_deliver = select("agent_work", {
        "deliver": '{"basis": ["t1_0"]}',
        "findings": [{"text": "Checked input.", "refs": ["t1_0"]}],
    }, "meta-deliver")
    good_deliver = select("agent_work", {
        "deliver": "Ready.",
        "findings": [{"text": "Checked input.", "refs": ["t1_0"]}],
    }, "good-deliver")
    requests, _, state = run_sdk(tmp_path, config(), [read, meta_deliver, good_deliver])
    repair = work_view(requests[2])
    assert repair["reason"] == "repair"
    assert "reader-facing answer text" in repair["diagnostic"]
    assert state["result"]["outcome"] == "complete"
    assert state["result"]["text"] == "Ready."


def test_causal_state_view_projects_arguments_denoises_telemetry_and_persists_active_tools(tmp_path):
    async def upstream(name, arguments, catalog):
        if arguments["key"] == "bad":
            return {"isError": True, "content": [{"type": "text", "text": json.dumps({
                "status": "error",
                "data": None,
                "gaps": [{"reason": "invalid_query", "message": "Provide data_source_id"}],
                "provenance": {"provider_id": "test-bus", "service_bus_calls": {"attempt_count": 3, "details": [1, 2, 3]}},
            })}]}
        return {"structuredContent": {
            "status": "ok",
            "data": {"value": arguments["key"], "catalog_changed_shards": 88, "excluded_unfresh_shards": 200},
            "provenance": {"provider_id": "test-bus", "service_bus_calls": {"attempt_count": 1}},
        }}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    cfg["thinInitialContext"] = True

    load = select("agent_tool_load", {"names": [READ]}, "load-1")
    bad_call = select(READ, {"key": "bad"}, "call-bad")
    good_call = select(READ, {"key": "good"}, "call-good")
    good_call_2 = select(READ, {"key": "good2"}, "call-good-2")
    requests, _, state = run_sdk(tmp_path, cfg, [load, bad_call, good_call, good_call_2, DONE], gateway)
    assert state["result"]["outcome"] == "complete"
    assert state["result"]["text"] == "Ready."

    # Request 2 sees active_tools + compacted load + failed call with its exact {"key": "bad"} arguments & denoised output
    view2 = work_view(requests[2])
    assert READ in view2["active_tools"]
    assert view2["observations"]["t1_0"]["projected_above"] is True
    assert "service_bus_calls" not in json.dumps(requests[2]["messages"])
    r2_assistants = [m for m in requests[2]["messages"] if m["role"] == "assistant"]
    assert len(r2_assistants) == 1
    assert r2_assistants[0]["tool_calls"][0]["function"]["name"] == READ
    assert json.loads(r2_assistants[0]["tool_calls"][0]["function"]["arguments"]) == {"key": "bad"}

    # Request 4 sees active_tools, prior ok observations compacted in work_view, and all prior calls in causal turns without telemetry boilerplate
    view4 = work_view(requests[4])
    assert READ in view4["active_tools"]
    good_node, = view4["decision_need"]["new"]
    older = [k for k in view4["observations"] if k != good_node]
    assert len(older) >= 2 and all(view4["observations"][k]["projected_above"] is True for k in older)
    assert view4["limits"]["t6_0"]["status"] == "error"
    assert "catalog_changed_shards" not in json.dumps(requests[4]["messages"])
    assert "excluded_unfresh_shards" not in json.dumps(requests[4]["messages"])
    r4_assistants = [m for m in requests[4]["messages"] if m["role"] == "assistant"]
    assert [m["tool_calls"][0]["function"]["name"] for m in r4_assistants] == [READ, READ, READ]


def test_same_session_verified_work_projects_prior_observations_and_enforces_boundaries(tmp_path):
    from hashlib import sha256
    from capstone_agent.general_pi_storage import GeneralPiStorage

    storage = GeneralPiStorage(tmp_path / "receipts")

    def make_req(attempt_id, *, workspace="ws-1", thread_id="session-1", gateway_binding=None,
                 source_attempt=None, allowed_tools=None):
        task_id = "pi-" + sha256((attempt_id + "\0conversation").encode()).hexdigest()
        base_tools = list(allowed_tools) if allowed_tools is not None else [
            "read", "bash", "write", "edit", "agent_workspace_memory", "agent_align_checkpoint", READ]
        native = {
            "work_mode": "aligned",
            "policy": {"allowed_tools": base_tools},
            **({"gateway_binding": gateway_binding} if gateway_binding is not None else {}),
            **({"selected_task_source": {"thread_id": thread_id, "attempt_id": source_attempt}}
               if source_attempt is not None else {}),
        }
        return SimpleNamespace(task_id=task_id, parent_attempt_id=attempt_id,
                               managed_workspace=workspace, native_context=native)

    def make_cfg(*, attempt_id, req, thread_id="session-1", source_attempt=None, allowed_tools=None,
                 catalog_rev="a" * 64):
        cfg = config()
        cfg["taskId"] = req.task_id
        cfg["alignment"]["attemptId"] = attempt_id
        if allowed_tools is not None:
            cfg["applicationPolicy"]["allowed_tools"] = list(allowed_tools)
        cfg["dataGateway"] = {"catalog": {"tools": {}, "tool_hashes": {}, "revision": catalog_rev}, "taskId": req.task_id}
        cfg["context"]["business_context"] = {"workspace_id": thread_id}
        if source_attempt is not None:
            cfg["context"]["selected_task_source"] = {"thread_id": thread_id, "attempt_id": source_attempt}
        return cfg

    # 1. Complete Attempt 1 in session-1 with a verified gateway observation and denoised payload.
    attempt1 = "attempt-session-1"
    req1 = make_req(attempt1, gateway_binding={"connection_id": "dky3-trial"})
    cfg1 = make_cfg(attempt_id=attempt1, req=req1)
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {
            "status": "ok",
            "data": {"peak_pct": 64.79, "catalog_changed_shards": ["ignored"]},
            "provenance": {"service_bus_calls": [{"n": 1}]},
        }}
    gw1 = gateway_config(cfg1, SimpleNamespace(call=upstream))
    cfg1["dataGateway"]["taskId"] = req1.task_id
    gw1.bind(req1.task_id, attempt1, {READ})
    req1 = SimpleNamespace(**{**vars(req1), "native_context": {
        **req1.native_context,
        "policy": {"allowed_tools": list(cfg1["applicationPolicy"]["allowed_tools"])},
    }})
    _, _, state1 = run_sdk(
        tmp_path, cfg1,
        [select(READ, {"key": "anhui-2026-12-01"}, "call-obs-1"),
         {"content": "<capstone-answer>Ready.</capstone-answer>"}],
        gw1, task=req1, storage=storage,
    )
    orig1 = {**vars(req1), "business_context": cfg1["context"]["business_context"]}
    storage.save(orig1, {"status": "completed", "answer": "Ready.", "task_id": req1.task_id, "parent_attempt_id": attempt1})

    # 2. Attempt 2 in the SAME session runs through run_sdk and answers in 1 turn without repeating tools.
    attempt2 = "attempt-session-2"
    req2 = make_req(attempt2, gateway_binding={"connection_id": "dky3-trial"}, source_attempt=attempt1)
    cfg2 = make_cfg(attempt_id=attempt2, req=req2, source_attempt=attempt1)
    gw2 = gateway_config(cfg2, SimpleNamespace(call=upstream))
    cfg2["dataGateway"]["taskId"] = req2.task_id
    gw2.bind(req2.task_id, attempt2, {READ})
    req2 = SimpleNamespace(**{**vars(req2), "native_context": {
        **req2.native_context,
        "policy": {"allowed_tools": list(cfg2["applicationPolicy"]["allowed_tools"])},
    }})
    reused_answer = {"content": "<capstone-answer>Ready.</capstone-answer>"}
    requests2, events2, state2 = run_sdk(tmp_path / "run2", cfg2, [reused_answer], gw2, task=req2, storage=storage)
    assert len(requests2) == 1
    assert state2["work_id"] != state1["work_id"]
    assert state2["result"]["outcome"] == "complete"
    reused_updates = [e["reader_update"] for e in events2 if e.get("type") == "reader_update"]
    assert len(reused_updates) == 1 and reused_updates[0]["kind"] == "step"
    assert reused_updates[0]["outcome"] == {"reused": True} and reused_updates[0]["wake_reason"] == "reuse"
    view2 = work_view(requests2[0])
    assert view2["observations"] == {} and view2["eligible_refs"] == []
    prior_frames = [
        json.loads(part["text"])["same_session_verified_work"]
        for m in requests2[0]["messages"] if m["role"] == "user"
        for part in (m["content"] if isinstance(m["content"], list) else [])
        if isinstance(part, dict) and isinstance(part.get("text"), str)
        and part["text"].lstrip().startswith("{") and "same_session_verified_work" in part["text"]
    ]
    assert len(prior_frames) == 1
    projected = prior_frames[0]
    assert projected["source_attempts"] == [attempt1]
    assert isinstance(projected["prior_turns"][0]["completed_at"], str) and projected["prior_turns"][0]["completed_at"]
    assert isinstance(projected["prior_turns"][0]["age_seconds"], int) and projected["prior_turns"][0]["age_seconds"] >= 0
    assert projected["prior_turns"][0]["limits"] == []
    assert "answer_excerpt" not in projected["prior_turns"][0]
    assert any(obs["tool"] == READ and obs["node"] == "t1_0" and "64.79" in json.dumps(obs["summary"])
               for obs in projected["observations"])
    assert "catalog_changed_shards" not in json.dumps(projected)
    assert "service_bus_calls" not in json.dumps(projected)
    assert "same_session_verified_work" in requests2[0]["messages"][-1]["content"][0]["text"]

    # Save Attempt 2 (0 reads) to verify multi-turn chain inheritance in Attempt 3.
    orig2 = {**vars(req2), "business_context": cfg2["context"]["business_context"]}
    # Copy Attempt 2 journal path under storage.root / "work" so _same_session_work walks Attempt 2 -> Attempt 1
    storage.save(orig2, {"status": "completed", "answer": "Ready.", "task_id": req2.task_id, "parent_attempt_id": attempt2})
    from capability_agent.runtime.work_journal import WorkJournal
    attempt2_journal_src = (tmp_path / "run2" / "receipts" / "work" / req2.task_id / "events.sqlite3")
    assert WorkJournal(attempt2_journal_src, req2.managed_workspace, attempt2, read_only=True).load(replay=True) == state2
    attempt2_journal_dst = (tmp_path / "receipts" / "work" / req2.task_id / "events.sqlite3")
    attempt2_journal_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(attempt2_journal_src, attempt2_journal_dst)

    attempt3 = "attempt-session-3"
    req3 = make_req(attempt3, gateway_binding={"connection_id": "dky3-trial"}, source_attempt=attempt2,
                    allowed_tools=cfg2["applicationPolicy"]["allowed_tools"])
    cfg3 = make_cfg(attempt_id=attempt3, req=req3, source_attempt=attempt2,
                    allowed_tools=cfg2["applicationPolicy"]["allowed_tools"])
    port3 = configure_work(tmp_path, req3, cfg3, None, lambda: False, storage=storage)
    assert port3
    assert port3.session_work is not None
    assert port3.session_work["source_attempts"] == [attempt1, attempt2]
    assert any(obs["attempt_id"] == attempt1 and obs["node"] == "t1_0" for obs in port3.session_work["observations"])

    # 3. Verify isolation boundaries: any mismatch must disable session_work.
    for idx, kw in enumerate((
        {"thread_id": "other-session"},
        {"workspace": "ws-other"},
        {"gateway_binding": {"connection_id": "other-gw"}},
        {"catalog_rev": "c" * 64},
        {"allowed_tools": ("read",)},
    )):
        bad_req = make_req(
            "attempt-bad",
            workspace=kw.get("workspace", "ws-1"),
            thread_id=kw.get("thread_id", "session-1"),
            gateway_binding=kw.get("gateway_binding", {"connection_id": "dky3-trial"}),
            source_attempt=attempt1,
            allowed_tools=kw.get("allowed_tools", cfg2["applicationPolicy"]["allowed_tools"]),
        )
        # Keep selected_task_source referencing session-1 unless thread_id itself changed; both mismatch cases must block.
        bad_cfg = make_cfg(
            attempt_id="attempt-bad",
            req=bad_req,
            thread_id=kw.get("thread_id", "session-1"),
            source_attempt=attempt1,
            allowed_tools=kw.get("allowed_tools", cfg2["applicationPolicy"]["allowed_tools"]),
            catalog_rev=kw.get("catalog_rev", "a" * 64),
        )
        bad_req = SimpleNamespace(**{**vars(bad_req), "native_context": {
            **bad_req.native_context,
            "selected_task_source": {"thread_id": "session-1", "attempt_id": attempt1},
        }})
        bad_cfg["context"]["selected_task_source"] = {"thread_id": "session-1", "attempt_id": attempt1}
        if "allowed_tools" in kw:
            bad_cfg.pop("dataGateway", None)
            gw_bad = None
        else:
            if "catalog_rev" not in kw:
                bad_cfg["dataGateway"]["catalog"] = cfg1["dataGateway"]["catalog"]
            gw_bad = gateway_config(bad_cfg, SimpleNamespace(call=upstream))
            if "catalog_rev" in kw:
                bad_cfg["dataGateway"]["catalog"]["revision"] = kw["catalog_rev"]
        bad_port = configure_work(tmp_path / f"bad-{idx}", bad_req, bad_cfg, gw_bad, lambda: False, storage=storage)
        assert bad_port is not None
        assert bad_port.session_work is None, kw
