"""The pinned Pi SDK and authenticated gateway receipt adapter run on loopback."""

import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

from capstone_agent import general_pi_executor
from capstone_agent.data_gateway_relay import DataGatewayAccess
from capstone_agent.general_pi_executor import GeneralPiProcess, native_pi_launch
from capstone_agent.native_work import configure_work, delivery_receipt

ROOT = Path(__file__).resolve().parents[3]
SDK = ROOT / ".grid-agent/runtime/pi/source/packages/coding-agent/dist/index.js"
EXTENSION = Path(general_pi_executor.__file__).parent / "resources/general-context.mjs"
READ = "data_gateway_lookup"
QUERY = "Inspect the selected source and report the result."
REQUEST = SimpleNamespace(task_id="task-1", parent_attempt_id="attempt-1", managed_workspace="workspace-1",
                          instruction=QUERY)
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


def test_applied_instruction_positions_survive_new_streams_and_restarts(tmp_path):
    from capability_agent.runtime.work_graph import digest
    from capstone_agent.native_work import delivery_receipt
    from capstone_agent.pi_delegation import PiTaskRequest, PiTaskResult

    request = PiTaskRequest("task-1", "attempt-1", "direct", QUERY, (), (), {"engine": "pi"}, 3)
    port = configure_work(tmp_path, request, config(), None, lambda: False)
    assert port
    port.supplement("update-1", "Use the corrected interval.")
    port.supplement("update-1", "Use the corrected interval.")
    port.supplement("update-2", "Retain the original report.")
    port.work.deliver({"text": "Done"})
    receipt = delivery_receipt(tmp_path, request, "Done")
    assert receipt["schema"] == "work-receipt/3"
    assert receipt["acceptance"] == dict(schema="work-acceptance/1", verdict="reported",
                                         required=0, resolved=0, cited=0, covered=False)
    assert receipt["applied"] == [
        dict(id=identity, revision=n, through=n, content=digest([identity, text]))
        for n, (identity, text) in enumerate([
            (request.task_id, QUERY), ("update-1", "Use the corrected interval."),
            ("update-2", "Retain the original report.")], 1)]
    assert "corrected" not in str(receipt)
    result = PiTaskResult("task-1", "attempt-1", request.executor_identity, "completed", "Done", (), (), {},
                          work_receipt=receipt)
    document = result.to_document()
    assert result.fulfillment() == {"outcome": "reported", "gap_count": 0}
    assert PiTaskResult.from_document(document, request).to_document() == document
    for change in (dict(verdict="complete"), dict(covered=True), dict(cited=1), dict(required=False),
                   dict(proposed=True), dict(schema="work-acceptance/2")):
        with pytest.raises(ValueError):
            invalid_review = dict(receipt, acceptance=receipt["acceptance"] | change)
            PiTaskResult.from_document(dict(document, work_receipt=invalid_review), request)
    with pytest.raises(ValueError):
        PiTaskResult.from_document(dict(document, work_receipt=dict(receipt, schema="work-receipt/2")), request)
    first, second, last = receipt["applied"]
    for invalid in ([], [first, second], [first, last, second], [first, dict(second, id=first["id"]), last],
                    [dict(first, content="a"*64), second, last], [first, dict(second, through=1), last],
                    [first, dict(second, revision=True), last], [first, second, dict(last, through=receipt["through"])],
                    [dict(first, id="unrelated"), second, last], [first, second, dict(last, extra=True)]):
        with pytest.raises(ValueError):
            PiTaskResult.from_document(dict(document, work_receipt=dict(receipt, applied=invalid)), request)
    application = result.applied_instructions()
    assert application and application["attempt_id"] == request.parent_attempt_id
    assert len(application["updates"]) == 2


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
            task=REQUEST, on_request=None, unsent=0, workspace=None, read_plan=None, requirements=None,
            storage=None, load_knowledge=None):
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
    port = configure_work(root, task, cfg, gateway, lambda: False, read_plan=read_plan, storage=storage,
                          requirements=requirements)
    if storage is not None:
        root = root / task.task_id
        root.mkdir()
    assert (port is None) == bool(cfg.get("answerOnly"))
    if load_knowledge:
        port.defer_gateway_knowledge(load_knowledge)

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
            options = {"required_tools": (), "answer_only": True} if cfg.get("answerOnly") else {}
            answer = GeneralPiProcess(argv, env, workspace, **options).run(
                cfg["input"]["text"] if cfg.get("answerOnly") else QUERY, timeout=20, cancelled=lambda: False,
                on_event=Observer(), work_port=port)
        finally:
            server.shutdown()
            thread.join(timeout=2)
    assert not failures
    if on_checkpoint:
        on_checkpoint(answer, events)
    else:
        assert answer == "Ready."
    if port is None:
        return requests, events, None
    state = port.work.journal.load()
    assert state["status"] == "done"
    assert state["model_count"] == len(requests) + unsent
    assert len(requests) == len(responses)
    assert all(e["type"] != "work_request" for e in events)
    return requests, events, state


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
    from capstone_agent.general_pi_server import GeneralPiHost, WorkReply, make_server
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

        run_sdk(tmp_path / "host", cfg, [select("agent_align_checkpoint", args)], on_checkpoint=forward, task=request)
        return WorkReply(output[0], {})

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
        saved = host.read(received[0].task_id)["result"]
        assert saved["work_receipt"]["outcome"] == "needs_input"
        restarted = GeneralPiHost(root=tmp_path / "host", identity=host.identity,
                                  run_task=lambda *_: pytest.fail("must not replay"))
        assert restarted.recover(received[0]) == saved
        terminal, = [e for e in store.read_events(tid, 0).events if e.event_type == "attempt_completed"]
        assert terminal.payload["alignment_checkpoint_id"] in first.answer
        state = terminal.payload["work"]["task_state"]
        assert state["instruction_application"]["through"] == saved["work_receipt"]["through"]
        assert state["instruction_command_id"] == "cmd_ask"
        assert state["fulfillment"]["outcome"] == "needs_input"
        assert state["open_items"] == [{"kind": "work_incomplete", "reason": "needs_input"}]
        assert state["acceptance"] == "undecided" and state["execution"]["phase"] == "completed"
        assert "work_receipt" not in str(terminal.payload) and "work_fulfillment" not in terminal.payload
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
        assert "fulfillment" not in store.snapshot(tid).works[0]["task_state"]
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


def test_new_decision_ids_do_not_allow_a_second_standalone_plan(tmp_path):
    first = select("agent_work", {"decision": "Prepare the analysis.",
                   "questions": [{"id": "topic", "text": "Which result?"}]}, "initial")
    repeat = [select("agent_work", {"decision": f"Consider result {i}.", "focus": ["topic"]},
                     f"retry{i}") for i in range(3)]
    returned = []
    requests, _, state = run_sdk(tmp_path, config(), [first, *repeat],
                                 on_checkpoint=lambda answer, events: returned.append(answer))
    assert len(requests) == state["model_count"] == 4
    assert all(work_view(r)["decision_need"]["planned"] for r in requests[1:])
    assert len([n for n in state["nodes"].values() if n["kind"] == "decision"]) == 1
    assert state["repair"]["stage"] == "held" and state["result"]["outcome"] == "limited"
    assert returned == [state["result"]["text"]]


def test_stalled_repair_ends_with_a_host_reply_and_no_extra_request(tmp_path):
    returned = []

    def verify(answer, events):
        returned.append(answer)
        assert answer.startswith("已保存本轮执行记录。")
        assert "已停止重复操作" in answer and "补充数据来源或调整范围后继续" in answer
        assert "未能确定" not in answer and "已完成" not in answer
        assert "Private" not in answer and "missing" not in answer
        assert not any(e.get("type") == "reader_update" and "Private" in str(e) for e in events)

    read = select("read", {"path": "input.txt"}, "original")
    requests, events, state = run_sdk(tmp_path, config(), [read, *(rejected_call(i) for i in range(3))],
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
    from capability_agent.runtime.work_graph import CITABLE
    contract = next(t["function"]["parameters"] for t in requests[0]["tools"] if t["function"]["name"] == "agent_work")
    edit = contract["properties"]["changes"]["items"]["properties"]
    assert edit["tool"]["enum"] == [READ]
    assert set(edit["when"]["additionalProperties"]["enum"]) == CITABLE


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


def assert_current_request_last(request, instruction):
    messages = request["messages"]
    assert messages[-1]["role"] == "user"
    last = messages[-1]["content"]
    text = last if isinstance(last, str) else last[-1]["text"]
    assert text == instruction
    assert any('"work_view":' in str(m["content"]) for m in messages[:-1])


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
    assert "Stale" in work_view(requests[2])["diagnostic"] and "expected 1" in work_view(requests[2])["diagnostic"]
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
    assert "Activated tool contracts" in str(requests[1]["messages"][:-1])
    assert_current_request_last(requests[1], QUERY)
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
    assert READ in menu and "advance" in menu["agent_work"]["parameters"]["properties"]
    assert READ in menu["agent_work"]["description"]
    if advance:
        assert not work_view(requests[-1])["decision_need"]["can_advance"]
        assert READ in {t["function"]["name"] for t in requests[-1]["tools"]}


@pytest.mark.parametrize("signal", ["choice", "blocked", "different", "multiple", "approval", "duplicate",
                                    "incomplete", "no_next", "closed", "invalid"])
def test_advance_rechecks_all_offers_on_later_pages(tmp_path, signal):
    calls = []

    def page(number):
        return {"tool": READ, "arguments": {"key": str(number)}}

    async def upstream(name, arguments, catalog):
        index = int(arguments["key"])
        calls.append(index)
        data, provenance = {"has_more": index < 3}, {}
        if index < 3:
            data["next_action"] = page(index + 1)
        if index == 2:
            if signal == "choice":
                data["choice_points"] = [{"kind": "scope"}]
            elif signal == "blocked":
                provenance["source_access_policy"] = {"schema": "gateway-source-access/1", "retryable": False}
            elif signal == "incomplete":
                data["window_check"] = {"state": "no_common_source"}
            elif signal == "no_next":
                data.pop("next_action")
                data["retry_same_request"] = False
            elif signal in ("closed", "invalid"):
                provenance.update(navigation={"schema": "gateway-navigation/1", "decision": "stop",
                    "repeat_same_input": False, "action_count": 0, "requires_choice": False},
                    next_actions=[page(3)] if signal == "invalid" else [])
            elif signal == "different":
                provenance["next_actions"] = [page(4)]
            elif signal == "multiple":
                provenance["next_actions"] = [page(3), page(4)]
            elif signal == "approval":
                provenance["agent_guidance"] = {"next_actions": [dict(page(3), approval_required=True)]}
            else:
                provenance["next_actions"] = [page(3)]
        return {"structuredContent": {"status": "ok", "data": data, "provenance": provenance}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    responses = [select(READ, {"key": "1"}), select("agent_work", {"advance": ["t1_0"]}, "more"), DONE]
    requests, _, state = run_sdk(tmp_path, cfg, responses, gateway)
    assert work_view(requests[1])["decision_need"]["can_advance"]
    assert calls == ([1, 2, 3] if signal == "duplicate" else [1, 2])
    assert state["result"]["outcome"] == ("complete" if signal == "duplicate" else "limited")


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


def test_sdk_question_links_a_quote_without_promoting_it_to_a_requirement(tmp_path):
    from capability_agent.runtime.work_contract import project
    first = with_record(select("read", {"path": "input.txt"}), {
        "questions": [{"id": "unit", "text": "Which unit?", "quote": "selected source"}],
        "decision": "Check the source.", "addresses": ["unit"]})
    requests, _, state = run_sdk(tmp_path, config(), [first, DONE])
    view = project(state)
    assert isinstance(view["proposals"], dict)
    assert view["proposals"]["unit"] == {"status": "matched", "start": 12, "end": 27}
    assert not view["requirements"] and view["semantic_coverage"] == "unverified"
    assert state["result"]["outcome"] == "limited" and len(requests) == 2


@pytest.mark.parametrize("required", [False, True])
def test_unbound_host_requirement_is_not_lost_in_sdk_delivery(tmp_path, required):
    from capstone_agent.native_work import delivery_receipt
    rule = dict(id="inspection", start=0, quote="Inspect", required=required, read=None, version=0)
    requests, _, state = run_sdk(tmp_path, config(), [DONE], requirements=[rule])
    receipt = delivery_receipt(tmp_path, REQUEST, state["result"]["text"])
    assert receipt["outcome"] == ("limited" if required else "complete")
    assert receipt["gaps"] == ({"commitment": 1} if required else {})
    assert len(requests) == 1
    assert work_view(requests[0])["decision_need"]["confirmed_requirements"] == {
        "inspection": {"required": required, "read": None}}


@pytest.mark.parametrize("fail", [False, True])
def test_host_selected_reads_run_before_first_sdk_decision(tmp_path, fail):
    calls = []

    async def upstream(name, arguments, catalog):
        key = arguments["key"]
        calls.append(key)
        if fail:
            return {"isError": True, "content": [{"type": "text", "text": "No data"}]}
        return {"structuredContent": {"status": "ok", "data": {"value": key}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    plan = [dict(id="source", version=0, tool=READ, arguments={"key": "source"}, required=False),
            dict(id="check", version=0, tool=READ, arguments={"key": "check"}, required=True,
                 depends=["source"])]
    requests, _, state = run_sdk(tmp_path, cfg, [DONE], gateway, read_plan=plan)
    assert calls == (["source"] if fail else ["source", "check"])
    assert state["model_count"] == len(requests) == 1
    assert state["result"]["outcome"] == ("limited" if fail else "complete")
    assert state["result"]["limits"] == (["check"] if fail else [])
    assert work_view(requests[0])["decision_need"].get("required_reads", []) == state["result"]["limits"]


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
    finish = select("agent_work", {"deliver": body, "changes": [], "focus": [], "wait": False, "findings": [
        {"text": "The specification uses kV.", "refs": ["t1_0"], "answers": ["unit"]}]}, "answer")
    requests, events, state = run_sdk(tmp_path, cfg, [decide, finish], gateway)
    assert calls == ["spec"] and len(requests) == state["model_count"] == 2
    assert work_view(requests[-1])["decision_need"]["questions"]["unit"]["unreviewed"] == ["t1_0"]
    assert state["result"]["text"] == "Ready." and state["result"]["outcome"] == "complete"
    assert set(state["result"]["references"]) == {"t1_0"}
    assert all(not e.get("args") for e in events if e.get("toolName") == "agent_work")
    assert sum(e.get("type") == "model_request_pool" and e.get("status") == "queued" for e in events) == 2
    assert [e["reader_update"]["kind"] for e in events if e["type"] == "reader_update"] == ["intent", "step", "step"]


@pytest.mark.parametrize("links", [["unit", "extent"], ["unit"], [], None])
def test_findings_offer_an_explicit_choice_for_open_questions_without_forcing_a_resolution(tmp_path, links):
    first = with_record(select("read", {"path": "input.txt"}), {
        "questions": [{"id": "unit", "text": "What is the unit?"},
                      {"id": "extent", "text": "What is the scope?"}],
        "decision": "Check the source.", "addresses": ["unit", "extent"]})
    statement = ("The record identifies both the unit and the interval." if links and len(links) == 2 else
                 "The record identifies the unit." if links else "The source was read.")
    item = dict(text=statement, refs=["t1_0"])
    if links is not None:
        item["answers"] = links
    final = select("agent_work", {"deliver": "Ready.", "findings": [item]}, "answer")
    requests, _, state = run_sdk(tmp_path, config(), [first, final])
    assert state["model_count"] == len(requests) == 2
    fields = next(t["function"]["parameters"]["properties"] for t in requests[-1]["tools"]
                  if t["function"]["name"] == "agent_work")
    finding = fields["findings"]["items"]
    assert set(finding["required"]) == {"text", "refs"} and "answers" in finding["properties"]
    assert finding["properties"]["answers"].get("minItems", 0) == 0
    assert set(state["result"]["limits"]) == {"unit", "extent"} - set(links or [])
    assert state["result"]["outcome"] == ("complete" if links and len(links) == 2 else "limited")
    saved, = [n for n in state["nodes"].values() if n["kind"] == "finding"]
    assert saved.get("targets", []) == (links or [])
    assert state["result"]["text"] == "Ready."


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
    fields = next(t["function"]["parameters"]["properties"] for t in requests[-1]["tools"]
                  if t["function"]["name"] == "agent_work")
    assert "answers" not in fields["findings"]["items"]["required"]
    assert not any(e["type"] == "reader_update" for e in events)
    finding, = [row for row in state["nodes"].values() if row["kind"] == "finding"]
    if declared:
        assert finding["targets"] == ["which"] and state["nodes"]["which"]["text"] == question["text"]
        assert state["result"]["outcome"] == "complete"
    else:
        assert "targets" not in finding and "which" not in state["nodes"]
        assert finding["status"] == state["result"]["outcome"] == "limited"


@pytest.mark.parametrize("direction", [
    {"changes": [{"id": "next", "tool": "write"}]}, {"wait": True}, {"wait": 0}, {"focus": ["t1_0"]},
])
def test_delivery_with_evidence_cannot_discard_a_substantive_or_malformed_direction(tmp_path, direction):
    first = select("read", {"path": "input.txt"}, "original")
    answer = {"deliver": "Ready.", "basis": ["t1_0"]}
    bad = select("agent_work", dict(answer, **direction), "bad")
    requests, _, state = run_sdk(tmp_path, config(), [first, bad, select("agent_work", answer, "corrected")])
    assert work_view(requests[-1])["reason"] == "repair"
    assert list(state["nodes"]) == ["t1_0"] and set(state["result"]["references"]) == {"t1_0"}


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


@pytest.mark.parametrize("bad", [{"basis": ["unseen"]}, {"addresses": ["missing"]}])
def test_invalid_advisory_keeps_independent_questions_without_an_extra_call(tmp_path, bad):
    first = with_record(select("read", {"path": "input.txt"}), {
        "questions": [{"id": "unit", "text": "Which unit?"}],
        "decision": "Inspect the source.", **bad})
    requests, _, state = run_sdk(tmp_path, config(), [first, DONE])
    assert work_view(requests[1])["open"] == ["unit"]
    assert state["result"]["outcome"] == "limited" and state["result"]["limits"] == ["unit"]
    assert not state["result"]["references"]
    assert len(requests) == 2 and sum(n["kind"] == "external" for n in state["nodes"].values()) == 1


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
    assert state["result"] == {"text": "Ready.", "limits": ["source"], "outcome": "limited", "references": {},
        "acceptance": dict(schema="work-acceptance/1", verdict="limited", required=0, resolved=0, cited=0, covered=False)}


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


@pytest.mark.parametrize("with_write", [False, True])
def test_basis_or_addresses_defaults_decision_but_writes_need_separate_admission(tmp_path, with_write):
    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"value": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    first = select("read", {"path": "input.txt"}, "first")
    with_work = select("agent_work", {"changes": [{"id": "q1", "kind": "question", "text": "Verify", "version": 0, "status": "open"}],
                                       "basis": ["t1_0"], "addresses": ["q1"]}, "work-only")
    sibling = (select("write", {"path": "note.txt", "content": "ok"}, "write-1") if with_write
               else select(READ, {"key": "alpha"}, "lookup-1"))
    with_work["tool_calls"].append({**sibling["tool_calls"][0], "index": 1})
    final = {"content": '<capstone-work>{"findings":[{"text":"Verified.","refs":["t1_0"],"answers":["q1"]}]}</capstone-work>\n' + DONE["content"]}
    requests, _, state = run_sdk(tmp_path, cfg, [first, with_work, DONE if with_write else final], gateway)
    if with_write:
        assert work_view(requests[2])["reason"] == "repair"
        assert not (tmp_path / "note.txt").exists()
        assert all(node.get("tool") != "write" for node in state["nodes"].values())
        return
    assert state["result"]["outcome"] == "complete"
    assert any(node.get("kind") == "decision" and node.get("text") == "Record current work step"
               for node in state["nodes"].values())
    assert any(node.get("receipt", {}).get("ref") == "lookup-1" for node in state["nodes"].values())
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
    assert second_end["isError"] is True
    assert "already made" in second_end["result"]["content"][0]["text"]
    assert READ in work_view(requests[2])["activation"]["active_tools"]
    assert any(node.get("receipt", {}).get("ref") == "call-gateway" for node in state["nodes"].values())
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
        return SimpleNamespace(task_id=task_id, parent_attempt_id=attempt_id, instruction=QUERY,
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
    assert any(obs["tool"] == READ and obs["node"] == "t1_0" and "64.79" in json.dumps(obs["summary"])
               for obs in projected["observations"])
    assert "catalog_changed_shards" not in json.dumps(projected)
    assert "service_bus_calls" not in json.dumps(projected)
    assert_current_request_last(requests2[0], req2.instruction)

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
    boundaries: tuple[dict[str, Any], ...] = (
        {"thread_id": "other-session"},
        {"workspace": "ws-other"},
        {"gateway_binding": {"connection_id": "other-gw"}},
        {"catalog_rev": "c" * 64},
        {"allowed_tools": ("read",)},
    )
    for idx, kw in enumerate(boundaries):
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


INPUT_RECORD = dict(resource_id="source-1", file_name="测量.csv", version=3, sha256="d" * 64,
                    size_bytes=5100, media_type="text/csv", thread_id="thread")


def material_port(tmp_path, *, permitted=True, ranges=False):
    cfg = config()
    if ranges:
        cfg["applicationPolicy"]["allowed_tools"].append("agent_resource_read")
        cfg.update(resourceReadBytes=1024, resourceAttemptId="attempt-local")
    if permitted:
        cfg["applicationPolicy"]["allowed_tools"].extend([
            "agent_resource_open", "agent_tool_search", "agent_runtime_tools", "agent_tool_load"])
    cfg.update(resourceReferences=[INPUT_RECORD], resourceReferencePath=str(tmp_path / "rpc"),
               resourceInputRoot=str(tmp_path / "inputs"))
    port = configure_work(tmp_path, REQUEST, cfg, None, lambda: False)
    assert port
    return port


def work_step(port, step, name=None, args=None, details=None, *, failed=False):
    from capability_agent.runtime.work_graph import digest

    seq = 3 * step + 1
    claim = port.exchange(dict(type="work_request", seq=seq, operation="next", payload={}))["result"]
    permit(port, seq + 1, claim)
    if name:
        key = f"call-{step}"
        calls: list[dict] = [dict(tool=name, id=key, fingerprint=digest(args))]
        if name == "agent_series_analyze":
            calls[0]["selection"] = args
        payload = dict(request=claim["request"], calls=calls, proposal={})
        port.event(dict(type="tool_execution_start", toolName=name, toolCallId=key, args=args))
        accepted = port.exchange(dict(type="work_request", seq=seq + 2, operation="choose", payload=payload))
        assert accepted["result"]["accepted"]
        port.event(dict(type="tool_execution_end", toolName=name, toolCallId=key, isError=failed,
                        result=dict(content=[dict(type="text", text="failed" if failed else "output")],
                                    details=details or {})))
    return claim["view"]


@pytest.mark.parametrize("tool", ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"])
def test_directory_receipt_cannot_be_measurement_evidence_or_release_a_draft(tmp_path, tool):
    from copy import deepcopy
    from capability_agent.runtime.work_graph import InvalidPlan
    from capstone_agent.native_series_report import verify_report

    port = material_port(tmp_path)
    work_step(port, 0, tool, {})
    packet = work_step(port, 1)
    assert "t1_0" in packet["index"] and packet["guidance_refs"] == ["t1_0"]
    assert not packet["eligible_refs"]
    proposed = dict(deliver="无依据 10.2 Hz", findings=[dict(text="无依据", refs=["t1_0"])])
    reply = port.exchange(dict(type="work_request", seq=6, operation="choose", payload=dict(
        request=port.claim, calls=[], delivery_call="cite", proposal=proposed)))
    assert reply["result"]["accepted"] is False
    work_step(port, 2)
    saved = port.finish("无依据 10.2 Hz，阻尼比 0.72")
    state = port.work.journal.load(replay=True)
    assert "10.2" not in saved and "0.72" not in saved and "No data result was verified" in saved
    assert state["result"]["outcome"] == "limited" and not state["result"]["references"]
    assert list(state["nodes"]) == ["t1_0"] and state["result"]["limits"] == ["t1_0"]
    assert delivery_receipt(tmp_path, REQUEST, saved)
    tampered = deepcopy(state["result"])
    tampered["text"] = "无依据 10.2 Hz"
    with pytest.raises(InvalidPlan):
        verify_report(state["nodes"], tampered, port.input)


def input_observation(port, **changes):
    result = dict(resource=INPUT_RECORD, ok=True, path=str(Path(port.config["resourceInputRoot"]) /
                  "resources" / "source-1" / "测量.csv"),
                  preview=dict(encoding="gb18030", text="时刻,数值", truncated=True, bytes_read=4096))
    result.update(changes)
    return dict(event="tool_result", capability="agent_resource_open", ok=True, result=result)


@pytest.mark.parametrize("permitted", [True, False])
def test_material_availability_creates_no_action_or_obligation(tmp_path, permitted):
    port = material_port(tmp_path, permitted=permitted)
    view = work_step(port, 0)
    assert bool(view.get("inputs")) == permitted
    if permitted:
        assert view["inputs"]["available"][0]["resource_id"] == "source-1"
        assert "thread" not in json.dumps(view["inputs"])
    assert not view["open"] and not port.calls
    port.finish("An independent explanation.")
    assert port.work.journal.load()["result"]["outcome"] == "complete"


@pytest.mark.parametrize("operation", ["none", "search", "unrelated", "failed", "bound"])
def test_limited_preview_cannot_certify_material_processing(tmp_path, operation):
    from capstone_agent.native_work import delivery_receipt

    port = material_port(tmp_path)
    work_step(port, 0, "agent_resource_open", dict(resource_id="source-1"), input_observation(port))
    if operation == "search":
        work_step(port, 1, "agent_tool_search", {"name": "missing"}, failed=True)
    elif operation != "none":
        args = dict(command="date" if operation == "unrelated" else 'wc -l "$CAPSTONE_INPUT_1"')
        work_step(port, 1, "bash", args, failed=operation == "failed")
    view = work_step(port, 1 if operation == "none" else 2)
    assert "t1_0" in view["index"]
    source = view["index"]["t1_0"]["outline"]["material"]
    assert source["coverage"] == "preview" and source["bytes"] == 4096
    assert source["id"] == "source-1" and source["version"] == 3
    assert source["sha256"] == INPUT_RECORD["sha256"] and source["variable"] == "CAPSTONE_INPUT_1"
    assert str(tmp_path) not in json.dumps(view)
    output = port.finish("Result.")
    state = port.work.journal.load()
    receipt = delivery_receipt(tmp_path, REQUEST, output)
    assert state["result"]["outcome"] == receipt["outcome"] == ("complete" if operation == "bound" else "limited")
    assert ("t1_0" in state["result"]["limits"]) == (operation != "bound")
    assert (output == "Result.") == (operation == "bound")


def test_unprocessed_preview_cannot_publish_full_file_claims_even_with_limited_status(tmp_path):
    from copy import deepcopy
    from capstone_agent.native_work import _bound_receipt

    port = material_port(tmp_path)
    work_step(port, 0, "agent_resource_open", dict(resource_id="source-1"), input_observation(port))
    work_step(port, 1)
    claim = "The last 60 seconds are fully processed. The first 0.6 seconds cover 60 seconds."
    answer = port.finish(claim)
    state = port.work.journal.load(replay=True)
    assert claim not in answer and "preview" in answer and "4096" in answer
    assert delivery_receipt(tmp_path, REQUEST, answer)["outcome"] == "limited"
    forged = deepcopy(state)
    forged["result"]["text"] = claim
    with pytest.raises(ValueError):
        _bound_receipt(forged, REQUEST.task_id, REQUEST.managed_workspace, REQUEST.parent_attempt_id, QUERY, claim)
    # Older journals retain their historical meaning.
    forged["scope"]["material_policy"] = "material-receipt/1"
    with pytest.raises(ValueError):
        _bound_receipt(forged, REQUEST.task_id, REQUEST.managed_workspace, REQUEST.parent_attempt_id, QUERY, claim)
    forged["nodes"]["t1_0"]["scope"]["material_policy"] = "material-receipt/1"
    assert _bound_receipt(forged, REQUEST.task_id, REQUEST.managed_workspace,
                          REQUEST.parent_attempt_id, QUERY, claim)["outcome"] == "limited"


@pytest.mark.parametrize("change", [
    {"resource": dict(INPUT_RECORD, version=2)}, {"path": "/other"},
    {"preview": dict(bytes_read=4096, truncated=False, text="not the full document")},
])
def test_reject_substituted_material_receipts(tmp_path, change):
    from capability_agent.runtime.work_graph import InvalidPlan

    port = material_port(tmp_path)
    with pytest.raises(InvalidPlan, match="material"):
        work_step(port, 0, "agent_resource_open", dict(resource_id="source-1"), input_observation(port, **change))
    assert not any("receipt" in row for row in port.work.journal.load()["nodes"].values())


def sdk_material(tmp_path, data, *, resource_id="source-1"):
    from hashlib import sha256
    from capability_agent.runtime.work_graph import digest

    cfg = config()
    resource = dict(INPUT_RECORD, resource_id=resource_id, file_name="测'量.csv",
                    size_bytes=len(data), sha256=sha256(data).hexdigest())
    rpc = tmp_path / "rpc"
    for folder in ("requests", "responses"):
        (rpc / folder).mkdir(parents=True)
    inputs = tmp_path / "inputs"
    path = inputs / "resources" / resource["resource_id"] / resource["file_name"]
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    key = digest(["openfile", resource["resource_id"]]) + ".json"
    (rpc / "responses" / key).write_text(json.dumps(dict(ok=True, path=str(path), resource=resource)))
    cfg.update(thinInitialContext=True, resourceReferences=[resource], resourceReferencePath=str(rpc),
               resourceInputRoot=str(inputs))
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_resource_open", "agent_runtime_tools", "agent_tool_load"]
    first = select("agent_resource_open", {"resource_id": resource_id}, "openfile")
    return cfg, first, resource, path


def test_sdk_work_inputs_are_versioned_and_bound_without_private_paths(tmp_path):
    cfg, first, resource, path = sdk_material(tmp_path, "时刻,数值\n".encode("gbk") + b"0,1\n" * 2000)
    second = select("bash", {"command": 'wc -l < "$CAPSTONE_INPUT_1"'}, "process")
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, DONE])
    assert all(str(path) not in json.dumps(item, ensure_ascii=False) for item in requests)
    assert work_view(requests[0])["inputs"]["available"][0]["resource_id"] == "source-1"
    menu = {row["function"]["name"]: row["function"] for row in requests[0]["tools"]}
    assert "agent_resource_open" in menu and "bash" in menu and "agent_tool_search" not in menu
    assert "findings" not in menu["agent_work"]["parameters"]["properties"]
    inspection = work_view(requests[1])
    next_menu = {row["function"]["name"] for row in requests[1]["tools"]}
    assert "agent_resource_open" not in next_menu and "bash" in next_menu
    assert "时刻,数值" in json.dumps(inspection, ensure_ascii=False)
    assert inspection["file_access"]["opened"][0]["variable"] == "CAPSTONE_INPUT_1"
    command = next(r for r in state["nodes"].values() if r.get("tool") == "bash")
    assert "2001" in command["receipt"]["summary"]
    assert command["receipt"]["outline"]["program_inputs"][0]["sha256"] == resource["sha256"]
    assert state["result"]["outcome"] == "complete"


@pytest.fixture
def numeric_python(monkeypatch):
    import sys

    numeric_bin = ROOT / "packages/pandapower-application/.venv/bin"
    assert (numeric_bin / "python3").exists(), "Run make setup first"
    launch = native_pi_launch

    def local_python(**kwargs):
        argv, env = launch(**kwargs)
        env["PATH"] = str(numeric_bin) + ":" + env["PATH"]
        if kwargs["sdk_config"].get("researchChannelPath"):
            # Exercise the real graph observation wrapper without connecting
            # the standalone research extension to an enterprise service.
            config_path = Path(argv[-1])
            body = json.loads(config_path.read_text())
            body["extensions"] = [p for p in body["extensions"] if not p.endswith("/general-research.mjs")]
            fixture = config_path.parent.parent / "graph-sdk.json"
            body["configPath"] = str(fixture)
            fixture.write_text(json.dumps(body))
            fixture.chmod(0o400)
            argv = (*argv[:-1], str(fixture))
        return argv, env

    monkeypatch.setattr(sys.modules[__name__], "native_pi_launch", local_python)


def test_measurement_assessment_follows_inspected_fields_without_changing_the_previous_journal():
    from copy import deepcopy
    from capstone_agent.native_series_report import REVIEW_NOTES, assessment_view

    nodes = {"source": {"tool": "agent_series_analyze"},
             "field": {"tool": "inspect", "source_node": "source"},
             "ordinary": {"tool": "lookup"},
             "f": dict(kind="finding", status="refuted", refs=["field"], targets=["quality"], text="58 Hz"),
             "g": dict(kind="finding", status="supported", refs=["ordinary"], text="Version 3")}
    original = deepcopy(nodes)
    corrected = assessment_view(nodes, "继续")
    assert nodes == original
    assert corrected["f"] == dict(nodes["f"], status="limited", text=REVIEW_NOTES[0])
    assert corrected["g"] == nodes["g"]
    assert assessment_view(corrected, "继续") == corrected


@pytest.mark.parametrize("claim,restricted", [
    ("No low frequency oscillation. There is a 58 Hz harmonic.", True),
    ("A peak at ０.５８ Hz.", True),
    ("The amplitude is 1.25 Hz.", True),
    ("The repeating peak warrants a second window.", False),
])
def test_measurement_finding_cannot_certify_its_own_number(tmp_path, numeric_python, claim, restricted):
    from copy import deepcopy
    from math import sin, pi
    from capstone_agent.native_series_report import verify_report

    data = ("s,A\n" + "".join(f"{i/40},{2*sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode()
    cfg, first, _, _ = sdk_material(tmp_path, data)
    second = select("agent_series_analyze", {"time_column": 1, "band_hz": [.3, 4]}, "measure")
    sent = []

    def finish():
        packet = work_view(sent[-1])
        key, = [k for k in packet["eligible_refs"] if packet["index"][k]["tool"] == "agent_series_analyze"]
        return select("agent_work", {"deliver": "Check the trend in a separate window.",
            "questions": [{"id": "peak", "text": "What repeats?"}],
            "findings": [{"id": "f", "text": claim, "refs": [key], "answers": ["peak"], "status": "supported"}]},
            "final")

    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, finish], on_request=sent.append,
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    row, result = state["nodes"]["f"], state["result"]
    assert answers == [result["text"]]
    assert len(requests) == 3 and row["targets"] == ["peak"]
    assert len(row["refs"]) == 1 and row["refs"][0] in result["references"]
    assert "1.25 Hz" in result["text"] and "58 Hz" not in result["text"]
    assert delivery_receipt(tmp_path, REQUEST, result["text"])["outcome"] == result["outcome"]
    from capstone_agent.native_work import _bound_receipt
    previous = deepcopy(state)
    previous["scope"]["product_policy"] = "measurement-delivery/6"
    with pytest.raises(ValueError, match="Measurement policy"):
        _bound_receipt(previous, REQUEST.task_id, REQUEST.managed_workspace, REQUEST.parent_attempt_id,
                       REQUEST.instruction, result["text"])
    if not restricted:
        assert row["text"] == claim and row["status"] == "supported" and result["outcome"] == "complete"
        return
    assert claim not in row["text"] and "measurement" in row["text"]
    assert row["status"] == result["outcome"] == "limited" and set(result["limits"]) == {"peak", "f"}
    for status, content in [("supported", claim), ("limited", claim), ("supported", row["text"])]:
        forged = deepcopy(state["nodes"])
        forged["f"].update(text=content, status=status)
        with pytest.raises(ValueError, match="measurement assessment"):
            verify_report(forged, result, REQUEST.instruction)


def test_measurement_fields_are_bound_to_one_checked_result_and_replayed(tmp_path, numeric_python):
    from copy import deepcopy
    from math import sin, pi
    from capstone_agent.native_series_report import verify_report

    data = ("s,A\n" + "".join(f"{i/40},{2*sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode()
    cfg, first, _, _ = sdk_material(tmp_path, data)
    second = select("agent_series_analyze", {"time_column": 1, "band_hz": [.3, 4]}, "measure")
    sent = []

    def finish():
        packet = work_view(sent[-1])
        key, = [k for k in packet["eligible_refs"] if packet["index"][k]["tool"] == "agent_series_analyze"]
        return select("agent_work", {"deliver": "Compare adjacent windows.",
            "questions": [{"id": "peak", "text": "What repeats?"}],
            "findings": [{"id": "f", "field": "signal.2", "refs": [key], "answers": ["peak"]},
                         {"id": "g", "field": "repeating", "refs": [key], "answers": []}]}, "final")

    requests, _, state = run_sdk(tmp_path, cfg, [first, second, finish], on_request=sent.append,
                                 on_checkpoint=lambda answer, events: None)
    nodes, result = state["nodes"], state["result"]
    assert len(requests) == 3 and result["outcome"] == "complete"
    for key in ("f", "g"):
        assert nodes[key]["status"] == "supported" and "1.25 Hz" in nodes[key]["text"]
        assert nodes[key]["refs"] == list(result["references"])
    assert "Column 2" in nodes["f"]["text"] and nodes["f"]["targets"] == ["peak"]
    params = next(t["function"]["parameters"] for t in requests[-1]["tools"]
                  if t["function"]["name"] == "agent_work")
    offered = params["properties"]["findings"]["items"]["properties"]["field"]["enum"]
    assert "signal.2" in offered and "signal.1" not in offered and "repeating" in offered
    assert delivery_receipt(tmp_path, REQUEST, result["text"])["outcome"] == "complete"
    for before, after in (("1.25 Hz", "125 Hz"), ("Column 2", "Column 1"), ("Hz", "kHz")):
        forged = deepcopy(nodes)
        forged["f"]["text"] = nodes["f"]["text"].replace(before, after)
        with pytest.raises(ValueError, match="measurement assessment"):
            verify_report(forged, result, REQUEST.instruction)
    with pytest.raises(ValueError, match="measurement assessment"):
        verify_report(nodes, result, REQUEST.instruction, policy="measurement-delivery/7")


@pytest.mark.parametrize("with_graph", [False, True])
def test_sdk_series_calculation_is_an_optional_read_of_an_opened_version(tmp_path, numeric_python, with_graph):
    from math import sin, pi
    from capstone_agent.native_materials import _verify_series, material_limits

    name = "agent_series_analyze"
    data = ("秒,振幅\n" + "".join(f"{i/40},{2*sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode("gbk")
    cfg, first, resource, path = sdk_material(tmp_path, data)
    if with_graph:
        cfg.update(researchChannelPath=str(tmp_path / "channel"), researchTaskId=REQUEST.task_id)
        cfg["researchRuntime"]["graphSchema"] = "capstone-enterprise-graph/2"
    second = select(name, {"time_column": 1, "band_hz": [.3, 4]}, "measure")
    draft = "Frequency was 31 Hz.\n\nUse an independent window to confirm the trend."
    final = {"content": "<capstone-answer>" + draft + "</capstone-answer>"}
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, final],
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    body, = answers
    assert body == state["result"]["text"]
    assert "31 Hz" not in body and "1.25 Hz" in body and "independent window" in body
    assert "Prony" in body and "Matrix pencil" in body and "offline example" in body
    assert "agent_series_analyze" not in body and str(path) not in body
    assert delivery_receipt(tmp_path, REQUEST, body)["outcome"] == "complete"
    from capstone_agent.native_work import _bound_receipt
    from capstone_agent.native_series_report import bind_report, verify_report
    from copy import deepcopy

    def check(updated):
        return _bound_receipt(updated, REQUEST.task_id, REQUEST.managed_workspace, REQUEST.parent_attempt_id,
                              REQUEST.instruction, updated["result"]["text"])
    assert "Proposed live feed" in body and "unconfirmed" in body and "no live feed" in body
    assert state["scope"]["product_policy"] == "measurement-delivery/9"
    assert f"File version {resource['version']}." in body
    assert f"Content fingerprint `{str(resource['sha256'])[:12]}`" in body and len(body.split("#### Next step")) == 2
    assert "maximum window amplitude" in body and "different frequencies" in body
    for mutation in ("reference", "measure", "prose", "owner", "policy", "version", "channel", "threshold"):
        changed = deepcopy(state)
        delivery = changed["result"]
        if mutation == "reference":
            delivery["references"] = {}
        elif mutation == "measure":
            delivery["text"] = body.replace("1.25", "31")
        elif mutation == "owner":
            delivery["references"] = dict.fromkeys(delivery["references"], "foreign")
        elif mutation == "policy":
            changed["scope"].pop("product_policy")
        elif mutation == "version":
            changed["scope"]["product_policy"] = "measurement-delivery/1"
        elif mutation == "channel":
            delivery["text"] = body.replace("no live feed", "a live feed")
        elif mutation == "threshold":
            delivery["text"] = body.replace("consecutive exceedances", "missed observations")
        else:
            delivery["text"] += "\n\nIt was 31 Hz."
        with pytest.raises(ValueError):
            check(changed)
    for raw in ('{"answer": "bad"}', '估计结果为 31 Hz。', "### 标题", "agent_series_analyze"):
        delivery = bind_report(state["nodes"], dict(text=raw, refs=[], outcome="complete"), "分析本轮数据")
        assert delivery["outcome"] == "limited" and "重复分量" in delivery["text"]
        assert "离线示例" in delivery["text"] and raw not in delivery["text"]
        assert "实时接入与通知建议" in delivery["text"] and "同一事件号" in delivery["text"]
        basis = f"附件第 {resource['version']} 版"
        public_text = delivery["text"]
        assert isinstance(public_text, str)
        assert basis in public_text and "还有要求或说明未能核实" not in public_text
        head, step = public_text.split("\n\n#### 下一步\n\n")
        assert "已知事件" in step
        published = dict(delivery, references=state["result"]["references"])
        verify_report(state["nodes"], published, "分析本轮数据")
        for bad in (head, head.replace(basis, "附件第 99 版") + "\n\n#### 下一步\n\n" + step,
                    head + "\n\n#### 下一步\n\n已开启在线监控。"):
            with pytest.raises(ValueError, match="handoff"):
                verify_report(state["nodes"], dict(published, text=bad), "分析本轮数据")
    from capstone_agent.native_series_report import _assemblies, _compose, LEGACY_POLICY, timeout_report
    mixed = deepcopy(state["nodes"])
    extra = deepcopy(next(r for r in mixed.values() if r.get("tool") == "agent_resource_open"))
    extra["receipt"]["outline"]["material"].update(id="other", variable="CAPSTONE_INPUT_2")
    mixed["other"] = extra
    partial = bind_report(mixed, dict(text=draft, refs=[], outcome="complete"), QUERY)
    assert partial["outcome"] == "limited" and partial["limits"] == ["other"]
    assert "1.25 Hz" in partial["text"] and "preview" in partial["text"] and "31 Hz" not in partial["text"]
    for timeout in (False, True):
        keys, text = timeout_report(mixed, QUERY) if timeout else (partial["refs"], partial["text"])
        assert "preview" in text and "1.25 Hz" in text
        verify_report(mixed, dict(outcome="limited", text=text,
                                  references={key: mixed[key]["receipt"]["ref"] for key in keys}), QUERY,
                      timed_out=timeout)
        with pytest.raises(ValueError):
            verify_report(mixed, dict(state["result"], outcome="limited"), QUERY, timed_out=timeout)
    legacy = deepcopy(state)
    legacy["scope"]["product_policy"] = LEGACY_POLICY
    for row in legacy["nodes"].values():
        if "product_policy" in row["scope"]:
            row["scope"]["product_policy"] = LEGACY_POLICY
    _, panel = _assemblies(state["nodes"], state["result"]["references"], False, policy=LEGACY_POLICY)
    legacy["result"]["text"] = _compose(panel, "Retain the original interpretation.", False, False)
    assert "Proposed live feed" not in legacy["result"]["text"]
    assert check(legacy)["outcome"] == "complete"
    old = "measurement-delivery/5"
    _, old_panel = _assemblies(state["nodes"], state["result"]["references"], False, policy=old)
    previous = dict(state["result"], outcome="limited", text=_compose(old_panel, "", False, True, policy=old))
    assert "Some requirements" in previous["text"] and "#### Next step" not in previous["text"]
    verify_report(state["nodes"], previous, REQUEST.instruction, policy=old)
    with pytest.raises(ValueError):
        verify_report(state["nodes"], previous, REQUEST.instruction)
    assert all(str(path) not in json.dumps(r, ensure_ascii=False) for r in requests)
    assert name not in {t["function"]["name"] for t in requests[0]["tools"]}
    assert name in {t["function"]["name"] for t in requests[1]["tools"]}
    assert "agent_tool_load" not in {t["function"]["name"] for t in requests[1]["tools"]}
    nodes = state["nodes"]
    record = next(r for r in nodes.values() if r.get("tool") == name)
    result = json.loads(record["receipt"]["summary"])
    assert result["signals"][0]["fft_hz"] == pytest.approx(1.25)
    assert result["samples"] == 3200 and result["sha256"] == resource["sha256"]
    source = {"sha256": resource["sha256"]}
    assert result["band_hz"] == [0, 20]
    options = {"time_column": 1}
    for invalid in (
        dict(result, signals=[dict(result["signals"][0], repeated_peak_hz=2.5, repeated_amplitude=1)]),
        dict(result, signals=[dict(result["signals"][0], fft_hz=1.251)]),
        dict(result, signals=[dict(result["signals"][0], label="signal | **not a table**")]),
        dict(result, modes=dict(result["modes"], column=1)),
        dict(result, modes=dict(result["modes"], target_hz=2.5)),
        dict(result, modes=dict(result["modes"], narrow_rms=[0, -1, 2])),
        dict(result, modes=dict(result["modes"], fit_start_s=99)),
        dict(result, replay=dict(result["replay"], column=1)),
        dict(result, replay=dict(result["replay"], first_clear_s=9)),
        dict(result, replay=dict(result["replay"], first_candidate_s=13.5)),
        dict(result, replay=dict(result["replay"], confirm_above=.5)),
    ):
        with pytest.raises(ValueError):
            _verify_series(invalid, source, options)
    old = dict(result, schema="sampled-series/1")
    old.pop("auxiliary_time_columns")
    old["modes"] = {k: v for k, v in result["modes"].items() if k != "column"}
    old["replay"] = {k: v for k, v in result["replay"].items() if k != "column"}
    _verify_series(old, source, options, history=True)
    with pytest.raises(ValueError):
        _verify_series(old, source, options)
    assert "1.25" in json.dumps(work_view(requests[-1]))
    assert not material_limits(nodes, [])
    assert state["result"]["outcome"] == "complete"
    record["receipt"]["summary"] = json.dumps(dict(result, samples=120))
    with pytest.raises(ValueError):
        material_limits(nodes, [])


def test_range_retry_reuses_unchanged_coverage_and_allows_another_interval(tmp_path):
    from capability_agent.runtime.work_graph import digest

    port = material_port(tmp_path, ranges=True)
    name = "agent_resource_read"

    def segment(offset, step):
        args = dict(resource_id=INPUT_RECORD["resource_id"], offset=offset, length=128)
        receipt = dict(resource=INPUT_RECORD, offset=offset, length=128)
        details = dict(ok=True, capability=name, result=dict(ok=True, path="fragment", receipt=receipt))
        work_step(port, step, name, args, details)
        return args

    args = segment(0, 0)
    work_step(port, 1, "agent_tool_load", {})
    before = work_step(port, 2)
    assert "t1_0" in before["eligible_refs"]
    repeat = dict(tool=name, id="changed-request", fingerprint=digest(dict(reversed(list(args.items())))))
    reply = port.exchange(dict(type="work_request", seq=9, operation="choose",
                               payload=dict(request=port.claim, proposal={}, calls=[repeat])))
    assert not reply["result"]["accepted"] and not port.calls
    segment(128, 3)
    state = port.work.journal.load(replay=True)
    assert [r["receipt"]["outline"]["material"]["offset"] for r in state["nodes"].values()
            if r.get("tool") == name] == [0, 128]


def test_failed_discovery_cannot_be_dispatched_again_in_the_same_revision(tmp_path):
    from capability_agent.runtime.work_graph import digest

    port = material_port(tmp_path)
    args = {"query": "not-an-admitted-name", "exact_contract": True}
    work_step(port, 0, "agent_tool_search", args, failed=True)
    work_step(port, 1)
    repeat = dict(tool="agent_tool_search", id="retry", fingerprint=digest(dict(reversed(list(args.items())))))
    response = port.exchange(dict(type="work_request", seq=6, operation="choose",
                                  payload=dict(request=port.claim, proposal={}, calls=[repeat])))
    assert response["result"]["accepted"] is False
    assert "catalog selection" in response["result"]["diagnostic"]
    assert not port.calls
    work_step(port, 2, "agent_resource_open", dict(resource_id="source-1"), input_observation(port))
    assert port.work.journal.load()["settled"].keys() == {"call-0", "call-2"}


def same_work_request(number, previous=None, *, work_id="work-a", thread="thread-a"):
    from hashlib import sha256
    attempt = f"attempt-{number}"
    task = "pi-" + sha256((attempt + "\0conversation").encode()).hexdigest()
    source = dict(attempt_id=previous, thread_id=thread) if previous else None
    session = dict(schema="session-work/1", thread_id=thread, work_id=work_id, research_id="research",
                   attempt_id=attempt, goal_revision=1, previous=previous)
    native = dict(work_mode="aligned", session_work=session, selected_task_source=source,
                  policy=dict(allowed_tools=["read", "bash"]), records_truncated=False,
                  selected_task_records=[dict(source, historical_only=True, instruction=QUERY)] if source else [])
    cfg = config()
    cfg["context"].update(business_context={"workspace_id": thread}, selected_task_source=source)
    req = SimpleNamespace(task_id=task, instruction=QUERY, parent_attempt_id=attempt, managed_workspace="workspace-1",
                          native_context=native, business_context=cfg["context"]["business_context"])
    return cfg, req


def test_recover_verified_measurement_after_grant_loss_without_replaying_model_or_file(
        tmp_path, numeric_python, monkeypatch):
    from math import sin, pi
    from capstone_agent.general_pi_server import GeneralPiStorage
    from capstone_agent.native_work import NativeWork

    data = ("s,A\n" + "".join(f"{i/40},{2*sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode()
    storage = GeneralPiStorage(tmp_path / "receipts")
    runtime = dict(executor_revision="a"*64, runtime_lock_sha256="b"*64)

    def prepare(index, previous):
        session, request = same_work_request(index, previous)
        request.executor_identity = runtime
        request.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": [] if previous else ["source-1"]}
        cfg, first, _, path = sdk_material(tmp_path / f"resources{index}", data)
        cfg.update(context=session["context"], taskId=request.task_id)
        cfg["alignment"]["attemptId"] = request.parent_attempt_id
        cfg["input"]["text"] = request.instruction
        return request, cfg, first, path

    original, cfg, first, _ = prepare(1, None)
    second = select("agent_series_analyze", {"time_column": 1}, "measure")
    captured = []

    def interrupted(port, *args, **kwargs):
        port.interrupt(InterruptedError())
        captured.append(port.work.journal.load(replay=True))
        raise InterruptedError()

    with monkeypatch.context() as patch:
        patch.setattr(NativeWork, "finish", interrupted)
        with pytest.raises(InterruptedError):
            run_sdk(tmp_path, cfg, [first, second, DONE], storage=storage, task=original)
    prior, = captured
    assert prior["interruption"]["model"] == "permitted" and prior["result"] is None
    assert prior["status"] == "interrupted"
    failed = dict(task_id=original.task_id, parent_attempt_id=original.parent_attempt_id,
                  status="failed", answer="", failure=dict(code="native_execution_interrupted", phase="execution"))
    storage.save(vars(original), failed)
    current, cfg, _, path = prepare(2, original.parent_attempt_id)
    path.unlink()
    sent, answers = [], []
    replies = [select("agent_show_saved_result", {}, "recover")]
    requests, _, state = run_sdk(tmp_path, cfg, replies, storage=storage, task=current, on_request=sent.append,
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    packet = work_view(requests[0])
    assert packet["historical_work"]["recovery"]["model"] == "permitted"
    assert "judgments" not in packet["historical_work"]
    assert packet["inputs"]["results"][0]["show"] == "agent_show_saved_result"
    assert len(requests) == 1 and "1.25 Hz" in answers[0]
    assert not list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())
    assert state["status"] == "done" and state["result"]["outcome"] == "complete"
    assert delivery_receipt(tmp_path, current, answers[0])["outcome"] == "complete"
    retained = storage.load(original.task_id)
    assert retained and retained["result"] == failed
    from capstone_agent.native_work import _exit_products
    from copy import deepcopy
    checked = dict(same=True, allowed=True)
    source, = _exit_products(prior, failed, **checked)
    assert prior["nodes"][source]["tool"] == "agent_series_analyze"
    for terminal in [dict(failed, status="cancelled"), dict(failed, failure={}),
                     dict(failed, failure={"phase": "persistence", "code": "native_execution_interrupted"})]:
        assert not _exit_products(prior, terminal, **checked)
    for flag in checked:
        assert not _exit_products(prior, failed, **{**checked, flag: False})
    for mutation in ("pending_read", "pending_action", "cleanup", "late", "wrong_revision", "unknown", "owner"):
        changed = deepcopy(prior)
        if mutation == "pending_read":
            changed["unresolved"]["pending"] = "unchanged"
        elif mutation == "pending_action":
            changed["prior_direct"] = ["pending"]
        elif mutation == "cleanup":
            changed["interruption"]["reason"] = "cleanup_unconfirmed"
        elif mutation == "late":
            changed["nodes"][source]["observed_at"] = prior["seq"]
        elif mutation == "wrong_revision":
            changed["nodes"][source]["revision"] += 1
        elif mutation == "unknown":
            changed["interruption"]["model"] = "unknown"
        else:
            changed["interruption"]["owner"] = "wrong"
        assert not _exit_products(changed, failed, **checked)


def save_work(root, storage, number, previous=None, **options):
    from capstone_agent.native_work import delivery_receipt
    cfg, req = same_work_request(number, previous, **options)
    port = configure_work(root, req, cfg, None, lambda: False, storage=storage)
    assert port
    work_step(port, 0, "read", dict(path="confidential"))
    view = work_step(port, 1)
    port.finish("Saved.")
    receipt = delivery_receipt(root, req, "Saved.")
    storage.save(vars(req), dict(task_id=req.task_id, parent_attempt_id=req.parent_attempt_id, status="completed",
                                 answer="Saved.", work_receipt=receipt))
    return view, port.work.journal.load(), req


def test_session_log_retains_work_and_never_treats_history_as_evidence(tmp_path):
    from capstone_agent.general_pi_storage import GeneralPiStorage
    storage = GeneralPiStorage(tmp_path / "receipts")
    identity = None
    previous = None
    for revision in range(1, 8):
        _, state, req = save_work(tmp_path, storage, revision, previous)
        identity = identity or state["work_id"]
        assert (state["work_id"], state["revision"]) == (identity, revision)
        if revision > 1:
            assert state["predecessor"]["run"] == previous
            assert state["predecessor"]["revision"] == revision - 1
        assert len(state["nodes"]) == 1 and not state["result"]["references"]
        previous = req.parent_attempt_id


@pytest.mark.parametrize("change", ["none", "version", "grant", "owner", "attempt", "thread", "work", "research",
                                   "previous", "rollback", "receipt", "answer", "record", "pages", "unselected"])
def test_session_source_requires_current_binding_and_verified_delivery(tmp_path, change):
    from capstone_agent.general_pi_storage import GeneralPiStorage
    storage = GeneralPiStorage(tmp_path / "receipts")
    _, prior, original = save_work(tmp_path, storage, 1)
    cfg, req = same_work_request(2, original.parent_attempt_id)
    native = req.native_context
    link = native["session_work"]
    if change == "version":
        cfg["resourceReferences"] = [INPUT_RECORD]
    if change == "grant":
        native["policy"]["allowed_tools"] = ["read"]
    if change == "owner":
        req.managed_workspace = "workspace-2"
    if change == "attempt":
        link["attempt_id"] = "not-this-attempt"
    if change == "thread":
        link["thread_id"] = "thread-b"
    if change == "work":
        link["work_id"] = "other"
    if change == "research":
        link["research_id"] = "other"
    if change == "previous":
        link["previous"] = "attempt-0"
    if change == "rollback":
        link["goal_revision"] = 0
    if change in {"receipt", "answer", "record"}:
        record = storage.load(original.task_id)
        assert record
        if change == "receipt":
            record["result"]["work_receipt"]["through"] += 1
        elif change == "answer":
            record["result"]["answer"] = "replaced"
        else:
            record["request"]["instruction"] = "replacement"
        storage.save(record["request"], record["result"])
    if change == "pages":
        native["selected_task_records"][0]["attempt_id"] = "another"
    if change == "unselected":
        native["selected_task_source"] = None
    port = configure_work(tmp_path, req, cfg, None, lambda: False, storage=storage)
    assert port
    view = work_step(port, 0)
    assert not view["index"] and not view["eligible_refs"] and not view["observations"]
    if change in {"none", "version", "grant"}:
        assert view["revision"] == 2 and port.work.journal.load()["work_id"] == prior["work_id"]
        history = view["historical_work"]
        assert history["historical_only"] and history["source_attempt"] == original.parent_attempt_id
        assert history["source_compatible"] == (change == "none")
        if change != "none":
            assert not ({"judgments", "instruction"} & history.keys())
    else:
        assert view["revision"] == 1 and "historical_work" not in view


def test_aligned_context_links_only_the_selected_revision_of_the_current_work():
    from capstone_agent.enterprise_context import WorkBinding
    from capstone_agent.native_task_context import checked_native_context, native_context_for
    from test_research_policy_compatibility import registered_binding

    binding = registered_binding("1.2.0")
    task = SimpleNamespace(binding=WorkBinding("thread-A", "work-B", "case"), goal_revision=2,
                           task_state_ref="attempt-1")
    source = {"thread_id": "thread-A", "attempt_id": "attempt-1"}

    def read(**kwargs):
        return dict(**source, schema="capstone-selected-task-records/1", events=[], historical_only=True,
                    instruction="prior request", next_after=0, has_more=False)

    claim = SimpleNamespace(submission={"work_mode": "aligned"}, thread_id="thread-A",
                            attempt=SimpleNamespace(attempt_id="attempt-2"),
                            task_context=task, selected_task_reader=SimpleNamespace(read=read))
    context = native_context_for(claim, binding)
    link = context["session_work"]
    assert link == dict(schema="session-work/1", attempt_id="attempt-2", thread_id="thread-A",
                        work_id="work-B", research_id="case", goal_revision=2, previous="attempt-1")
    for change in (dict(schema="session-work/2"), dict(thread_id="elsewhere"), dict(attempt_id="attempt-1"),
                   dict(unknown=True), dict(previous="unselected"), dict(goal_revision=True), dict(work_id="../")):
        with pytest.raises(ValueError):
            checked_native_context(dict(context, session_work={**link, **change}))
    with pytest.raises(ValueError):
        checked_native_context({k: v for k, v in context.items() if k != "work_mode"})
    for different in (None, "older-attempt"):
        task.task_state_ref = different
        assert native_context_for(claim, binding)["session_work"]["previous"] is None
    claim.submission = {}
    assert "session_work" not in native_context_for(claim, binding)


def test_no_match_is_observed_once_and_recovery_retains_the_open_material(tmp_path):
    from capstone_agent.native_work import delivery_receipt
    from capability_agent.runtime.work_graph import digest

    port = material_port(tmp_path)
    work_step(port, 0, "agent_resource_open", dict(resource_id="source-1"), input_observation(port))
    args = {"query": "no such selection"}
    work_step(port, 1, "agent_tool_search", args)
    for step in range(2, 5):
        work_step(port, step)
        call = dict(tool="agent_tool_search", id=f"retry-{step}", fingerprint=digest(args))
        rejected = port.exchange(dict(type="work_request", seq=3*step+3, operation="choose",
                                      payload=dict(request=port.claim, proposal={}, calls=[call])))
        assert rejected["result"]["accepted"] is False and not port.calls
    route = port.exchange(dict(type="work_request", seq=16, operation="next", payload={}))["result"]
    assert route["action"] == "limited" and route["reason"] == "no_progress"
    answer = port.finish_limit(route)
    saved = port.work.journal.load(replay=True)
    assert len(saved["nodes"]) == 2
    assert saved["result"]["limits"] == ["t1_0"]
    assert delivery_receipt(tmp_path, REQUEST, answer)["outcome"] == "limited"


def test_closed_directory_requires_a_new_selection_until_a_tool_load(tmp_path):
    cfg = config()
    cfg.update(thinInitialContext=True, contextFiles=[
        {"path": "verified-programming-environment", "content": "runtime guide"}])
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    gateway = gateway_config(cfg, None)
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["dataGateway"]["catalog"]["entry_tools"] = []
    requests, _, _ = run_sdk(tmp_path, cfg, [
        select("agent_runtime_tools", {}, "list"),
        select("agent_runtime_tools", {"section": "environment"}, "guide"),
        select("agent_tool_load", {"names": ["agent_tool_search"]}, "load"),
        select("agent_runtime_tools", {}, "updated"), DONE], gateway)
    def directory(index):
        return next(tool["function"]["parameters"] for tool in requests[index]["tools"]
                    if tool["function"]["name"] == "agent_runtime_tools")
    assert "anyOf" not in directory(0)
    for index in (1, 2):
        params = directory(index)
        assert params["properties"]["guide"]["enum"] == [True]
        assert {"required": ["section"]} in params["anyOf"]
        assert all(row["required"] and "include_tools" not in row["required"] for row in params["anyOf"])
    assert "anyOf" not in directory(3)


def test_work_menu_loads_deferred_search_without_a_second_answer_format(tmp_path):
    cfg = config()
    cfg.update(thinInitialContext=True, contextFiles=[
        {"path": "answer-format", "content": "legacy-envelope-example"},
        {"path": "verified-programming-environment", "content": "installed-runtime-description"},
    ])
    gateway = gateway_config(cfg, None)
    cfg["dataGateway"]["onDemandTools"] = True
    cfg["dataGateway"]["catalog"]["entry_tools"] = []
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    requests, _, state = run_sdk(tmp_path, cfg, [
        select("agent_runtime_tools", {"guide": True, "include_tools": True}, "catalog"),
        select("agent_runtime_tools", {"section": "environment"}, "environment"),
        select("agent_tool_load", {"names": ["agent_tool_search"]}, "load"),
        select("agent_tool_search", {"query": "missing"}, "search"), DONE,
    ], gateway)
    def menu(index):
        return {row["function"]["name"] for row in requests[index]["tools"]}
    assert "agent_tool_search" not in menu(0)
    assert "agent_tool_load" not in menu(0) and "agent_tool_load" in menu(1)
    offered = next(t["function"] for t in requests[1]["tools"] if t["function"]["name"] == "agent_tool_load")
    names = offered["parameters"]["properties"]["names"]["items"]["enum"]
    assert "agent_tool_search" in names and "bash" not in names
    assert "agent_tool_search" in menu(3)
    assert "legacy-envelope-example" not in json.dumps(requests)
    assert "installed-runtime-description" not in json.dumps(requests[:2])
    assert "installed-runtime-description" in json.dumps(requests[2])
    assert state["result"]["outcome"] == "limited"


@pytest.mark.parametrize("tool,args", [
    ("agent_resource_open", {"resource_id": "source-1"}),
    ("agent_tool_load", {"names": ["bash"]}),
    ("agent_runtime_tools", {"guide": True}),
])
def test_host_selection_is_stable_even_when_unrelated_work_runs(tmp_path, tool, args):
    from capability_agent.runtime.work_graph import digest

    port = material_port(tmp_path)
    work_step(port, 0, tool, args, input_observation(port) if tool == "agent_resource_open" else None)
    work_step(port, 1, "bash", {"command": "pwd"})
    work_step(port, 2)
    call = dict(id="again", tool=tool, fingerprint=digest(args))
    result = port.exchange(dict(type="work_request", seq=9, operation="choose",
                                payload=dict(request=port.claim, proposal={}, calls=[call])))
    assert result["result"]["accepted"] is False and not port.calls
    assert len(port.work.journal.load(replay=True)["nodes"]) == 2
    if tool != "agent_resource_open":
        work_step(port, 3, "agent_tool_load", {"names": ["read"], "replace": True})
        work_step(port, 4, tool, args)
        assert len(port.work.journal.load(replay=True)["nodes"]) == 4


def test_transient_failure_does_not_consume_the_open_file_selection(tmp_path):
    port = material_port(tmp_path)
    args = {"resource_id": "source-1"}
    work_step(port, 0, "agent_resource_open", args, failed=True)
    work_step(port, 1, "agent_resource_open", args, input_observation(port))
    assert port.work.journal.load(replay=True)["nodes"]["t6_0"]["status"] == "ok"


def _selected_material(tmp_path, monkeypatch, *, unavailable=False):
    from math import sin, pi
    from uuid import UUID
    from itertools import count
    from capability_agent.runtime import work_runtime
    from capability_agent.runtime.work_graph import digest

    data = ("秒,振幅\n" + "".join(f"{i/40},{sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode("gbk")
    cfg, _, resource, path = sdk_material(tmp_path, data)
    ids = count(1)
    monkeypatch.setattr(work_runtime, "uuid4", lambda: UUID(int=next(ids)))
    for num in range(1, 5):
        key = digest(["read-" + UUID(int=num).hex, resource["resource_id"]]) + ".json"
        record = dict(ok=True, path=str(path), resource=resource)
        if unavailable:
            record = dict(ok=False, error="File unavailable")
        (tmp_path / "rpc" / "responses" / key).write_text(json.dumps(record))
    return cfg, resource, path, data


@pytest.mark.parametrize("corrupt", [False, True])
def test_application_selection_runs_the_checked_graph_before_any_model(tmp_path, numeric_python, monkeypatch, corrupt):
    cfg, resource, path, data = _selected_material(tmp_path, monkeypatch)
    if corrupt:
        path.write_bytes(data.replace(b"0.0,", b"0.9,", 1))
    item = {key: resource[key] for key in ("resource_id", "version", "sha256")}
    selection = {"schema": "work-selection/1", "requirements": [
        dict(item, id="a", quote="Inspect", start=0, operation="preview", parameters={}),
        dict(item, id="b", quote="selected source", start=12, operation="series",
             parameters=dict(time_column=1, columns=[2], last_seconds=30)),
    ]}
    task = SimpleNamespace(**vars(REQUEST), native_context={"work_selection": selection, "work_mode": "aligned"})
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [DONE], task=task,
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    assert answers == [state["result"]["text"]]
    assert ("1.25 Hz" in answers[0]) != corrupt
    assert delivery_receipt(tmp_path, task, answers[0])["outcome"] == state["result"]["outcome"]
    assert len(requests) == 1 and state["model_count"] == 1
    assert state["read_count"] == 2
    actions = [row for row in state["nodes"].values() if row["kind"] == "read"]
    assert {r["tool"] for r in actions} == {"agent_resource_open", "agent_series_analyze"}
    assert all("host_required" in row for row in actions)
    rules = [row for row in state["nodes"].values() if row.get("host_requirement")]
    assert len(rules) == 2
    assert state["result"]["outcome"] == ("limited" if corrupt else "complete")
    if not corrupt:
        assert all(row["status"] == "resolved" for row in rules)
        report = json.loads(next(row["receipt"]["summary"] for row in actions if row["tool"] == "agent_series_analyze"))
        assert report["samples"] == 1200 and report["source_rows"] == 3200
        assert "1.25" in json.dumps(work_view(requests[0]))
        assert str(path) not in json.dumps(requests, ensure_ascii=False)


@pytest.mark.parametrize("outcome", ["measured", "short", "tiny", "unavailable", "corrupt"])
def test_selected_report_never_starts_a_model_or_substitutes_a_preview(tmp_path, numeric_python, monkeypatch, outcome):
    from copy import deepcopy
    from capstone_agent.native_materials import verify_predecessor
    cfg, resource, path, data = _selected_material(tmp_path, monkeypatch, unavailable=outcome == "unavailable")
    session, task = same_work_request(1)
    cfg.update(context=session["context"], taskId=task.task_id)
    seconds = {"short": 90, "tiny": 0.5}.get(outcome, 30)
    task.instruction = cfg["input"]["text"] = f"取最后 {seconds} 秒。"
    item = {key: resource[key] for key in ("resource_id", "version", "sha256")}
    chosen: dict[str, Any] = dict(item, id="calculation", start=0, quote=task.instruction, operation="series",
                  parameters=dict(time_column=1, columns=[2], last_seconds=seconds))
    selection = dict(schema="work-selection/2", delivery="report", requirements=[chosen])
    task.native_context.update(work_selection=selection,
                               work_inputs={"schema": "work-inputs/1", "attached": [resource["resource_id"]]})
    if outcome == "corrupt":
        path.write_bytes(data.replace(b"0.0,", b"0.9,", 1))
    answers = []
    requests, events, state = run_sdk(tmp_path, cfg, [], task=task,
                                      on_checkpoint=lambda answer, events: answers.append(answer))
    assert not requests and not any(event["type"] == "turn_start" for event in events)
    assert state["read_count"] == (1 if outcome == "unavailable" else 2)
    key = state["scope"]["output_read"]
    measured = state["nodes"][key]
    assert measured["tool"] == "agent_series_analyze" and measured["arguments"]["last_seconds"] == seconds
    assert answers == [state["result"]["text"]] and str(path) not in answers[0]
    receipt = delivery_receipt(tmp_path, task, answers[0])
    expected = "complete" if outcome == "measured" else "limited"
    assert receipt["acceptance"]["verdict"] == receipt["outcome"] == expected
    assert ("1.25 Hz" in answers[0]) == (outcome == "measured")
    if outcome == "measured":
        assert "1200" in answers[0] and state["result"]["references"] == {key: measured["receipt"]["ref"]}
        copy = deepcopy(state)
        copy["scope"]["output_selection"] = "0" * 64
        for row in copy["nodes"].values():
            if "scope" in row:
                row["scope"]["output_selection"] = "0" * 64
        with pytest.raises(ValueError):
            verify_predecessor(copy)
    else:
        assert not state["result"]["references"] and state["result"]["limits"]
        expected = {"short": "未缩短", "unavailable": "尚未开始", "corrupt": "所选版本", "tiny": "更长的时窗"}
        assert "模型" not in answers[0] and "已" in answers[0] and expected[outcome] in answers[0]
    chosen["parameters"]["columns"] = [3]
    with pytest.raises(ValueError):
        delivery_receipt(tmp_path, task, answers[0])


def test_invalid_calculation_is_local_to_the_action_and_does_not_hide_other_work(tmp_path):
    port = material_port(tmp_path)
    work_step(port, 0, "agent_resource_open", dict(resource_id="source-1"), input_observation(port))
    work_step(port, 1, "agent_series_analyze", {}, {"capability": "unverified", "selection": {}})
    work_step(port, 2, "write", {"path": "independent.txt", "content": "available"})
    state = port.work.journal.load()
    failed = next(row for row in state["nodes"].values() if row.get("tool") == "agent_series_analyze")
    assert failed["status"] == "error" and failed["receipt"]["outline"]["rejected"] == "calculation_receipt"
    assert any(row.get("tool") == "write" and row["status"] == "ok" for row in state["nodes"].values())


def _source_transition(tmp_path, timestamped):
    from datetime import datetime, timedelta
    from math import sin, pi
    from capstone_agent.general_pi_storage import GeneralPiStorage

    storage = GeneralPiStorage(tmp_path / "receipts")
    executor = dict(executor_revision="a"*64, runtime_lock_sha256="b"*64)

    def series(rate, hz):
        def coordinate(i):
            if timestamped and rate == 50:
                return (datetime(2026, 1, 1) + timedelta(seconds=i/rate)).isoformat()
            return i/rate
        return ("time,channel\n" + "".join(f"{coordinate(i)},{sin(2*pi*hz*i/rate)}\n" for i in range(rate*90))).encode()

    def setup(index, old=None, *, goal=1, previous="attempt-1"):
        session, request = same_work_request(index, previous if old else None)
        request.instruction = "换成文件 B，告警设计先保留。" if old else "只看最后 60 秒。"
        if previous != "attempt-1":
            request.instruction = "继续。"
        request.executor_identity = executor
        request.native_context["session_work"]["goal_revision"] = goal
        data = series(50, 1.25) if old else series(40, .75)
        cfg, first, resource, path = sdk_material(tmp_path / f"case{index}", data, resource_id="B" if old else "A")
        cfg.update(taskId=request.task_id, context=session["context"])
        cfg["alignment"]["attemptId"] = request.parent_attempt_id
        cfg["input"]["text"] = request.instruction
        if old:
            cfg["resourceReferences"].insert(0, old)
        request.native_context.update(resource_manifests=cfg["resourceReferences"],
                                      work_inputs={"schema": "work-inputs/1", "attached": [resource["resource_id"]]})
        if previous != "attempt-1":
            request.native_context["work_inputs"]["attached"] = []
        return cfg, request, first, resource, path

    cfg, original, first, a, _ = setup(1)
    replies = []
    def save(answer, events):
        replies.append(answer)

    _, _, prior = run_sdk(tmp_path, cfg, [first, select("agent_series_analyze", {"time_column": 1}, "measure"), DONE],
                          task=original, storage=storage, on_checkpoint=save)
    text = prior["result"]["text"]
    assert replies == [text] and "2400" in text and "0.75 Hz" in text
    storage.save(vars(original), dict(task_id=original.task_id, parent_attempt_id=original.parent_attempt_id,
                 status="completed", answer=text, work_receipt=delivery_receipt(tmp_path, original, text)))
    return storage, setup, a, executor


@pytest.mark.parametrize("timestamped", [True, False])
def test_new_attachment_can_take_the_previous_window_but_never_its_results(tmp_path, numeric_python, timestamped):
    from copy import deepcopy
    from capability_agent.runtime.work_graph import InvalidPlan, digest
    from capstone_agent.native_materials import verify_predecessor

    storage, setup, a, executor = _source_transition(tmp_path, timestamped)
    replies = []
    def save(answer, events):
        replies.append(answer)

    cfg, second, _, b, path = setup(2, a)
    root = Path(cfg["resourceReferencePath"])
    name = digest(["new-analysis", "B"]) + ".json"
    (root / "responses" / name).write_text(json.dumps(dict(ok=True, path=str(path), resource=b)))
    sent = []

    axis = {} if timestamped else {"time_column": 1}

    def select_scope():
        assert_current_request_last(sent[0], second.instruction)
        inputs = work_view(sent[0])["inputs"]
        assert "results" not in inputs
        offer = inputs["previous_scope"]
        assert offer["resource_id"] == "B" and offer["variable"] == "CAPSTONE_INPUT_2"
        assert offer["file_name"] == b["file_name"] and offer["version"] == b["version"]
        assert offer["attached_here"] is True and offer["tool"] == "agent_series_analyze"
        assert offer["parameters"] == {"last_seconds": 60}
        assert "result_digest" not in str(offer) and "0.75 Hz" not in str(offer)
        tools = {t["function"]["name"]: t["function"] for t in sent[0]["tools"]}
        assert not {"agent_work", "agent_resource_open", "agent_tool_load", "agent_resource_read"} & tools.keys()
        assert not {"bash", "write"} & tools.keys()
        assert "agent_runtime_tools" in tools
        schema = next(t["function"] for t in sent[0]["tools"] if t["function"]["name"] == "agent_series_analyze")
        assert "result_ref" not in schema["parameters"]["properties"]
        assert schema["parameters"]["properties"]["scope_ref"]["enum"] == [offer["scope_ref"]]
        assert "delivery" in schema["parameters"]["required"]
        params = dict(axis, scope_ref=offer["scope_ref"], delivery="report" if timestamped else "inspect")
        return select("agent_series_analyze", params, "new-analysis")

    steps = [select_scope] if timestamped else [select_scope, DONE]
    _, _, state = run_sdk(tmp_path, cfg, steps, task=second, storage=storage,
                          on_request=sent.append, on_checkpoint=save)
    assert len(sent) == len(steps) and ("reported_from" in state["result"]) == timestamped
    assert state["result"]["acceptance"]["verdict"] == "reported"
    assert replies[-1] == state["result"]["text"]
    assert len(list((root / "requests").iterdir())) == 1 and (root / "requests" / name).is_file()
    measured, = state["nodes"].values()
    assert measured["status"] == "ok", measured["receipt"].get("summary")
    outline = measured["receipt"]["outline"]
    assert outline["program_inputs"] == [dict(id="B", version=b["version"], sha256=b["sha256"])]
    proof = outline["calculation"]
    assert "revalidation" not in proof and "repetition" not in proof and "reference" not in proof
    assert proof["replacement"]["effects"] == ["bind", "run"]
    assert proof["scope_choice"] == dict(route="carried", ticket=state["scope"]["replacement"])
    assert proof["options"] == dict(axis, last_seconds=60, input="CAPSTONE_INPUT_2")
    assert "沿用前次选定的分析范围" in state["result"]["text"]
    assert "3000" in state["result"]["text"] and "1.25 Hz" in state["result"]["text"]
    assert delivery_receipt(tmp_path, second, state["result"]["text"])["revision"] == 2
    for tamper in ("source", "scope", "effects", "parent", "grant", "choice", "removed"):
        copied = deepcopy(state)
        row, = copied["nodes"].values()
        receipt = row["receipt"]["outline"]
        if tamper == "source":
            receipt["program_inputs"][0]["id"] = "A"
        elif tamper == "scope":
            receipt["calculation"]["options"]["last_seconds"] = 30
        elif tamper == "effects":
            receipt["calculation"]["replacement"]["effects"] = ["lookup"]
        elif tamper == "parent":
            copied["predecessor"]["revision"] += 1
        elif tamper == "choice":
            receipt["calculation"]["scope_choice"]["route"] = "independent"
        elif tamper == "removed":
            receipt["calculation"].pop("scope_choice")
        else:
            copied["scope"]["work_inputs"] = "a"*64
        with pytest.raises(InvalidPlan):
            verify_predecessor(copied)

    for i, case in enumerate(("declined", "changed_goal", "changed_method", "different_catalog", "ambiguous"), 3):
        cfg, request, _, _, _ = setup(i, a, goal=2 if case == "changed_goal" else 1)
        if case == "changed_method":
            request.executor_identity = dict(executor, executor_revision="c"*64)
        elif case == "different_catalog":
            cfg["resourceReferences"][0] = dict(a, version=int(a["version"]) + 1)
        elif case == "ambiguous":
            request.native_context["work_inputs"]["attached"].append("A")
        requests, _, passive = run_sdk(tmp_path, cfg, [DONE], task=request, storage=storage)
        assert ("previous_scope" in work_view(requests[0])["inputs"]) == (case == "declined")
        assert not passive["nodes"] and not list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())

    # Replay the same failed route as the local service. The B preview did
    # not settle the pending choice, even if the request names B exactly.
    for number, carry in ((8, True), (9, False)):
        cfg, request, open_b, b, _ = setup(number, a)
        sent = []
        directory = select("agent_runtime_tools", {}, "catalog")
        menu = select("agent_tool_load", dict(names=["agent_resource_open"]), "load")
        unselected = select("agent_series_analyze", dict(input="CAPSTONE_INPUT_2", **axis), "unselected")

        def choose_after_open():
            offer = work_view(sent[0])["inputs"]["previous_scope"]
            assert all(work_view(r)["inputs"]["previous_scope"] == offer for r in sent)
            loader = next(t["function"]["parameters"] for t in sent[1]["tools"]
                          if t["function"]["name"] == "agent_tool_load")
            assert "agent_resource_open" in loader["properties"]["names"]["items"]["enum"]
            assert "bash" in loader["properties"]["names"]["items"]["enum"]
            for step in sent[3:]:
                options = {t["function"]["name"]: t["function"]["parameters"] for t in step["tools"]}
                assert "bash" in options
                assert options["agent_resource_open"]["properties"]["resource_id"]["enum"] == ["A"]
                entries = {item["resource_id"]: item for item in work_view(step)["inputs"]["available"]}
                assert entries["B"]["opened_as"] == "CAPSTONE_INPUT_2" and "opened_as" not in entries["A"]
                assert "closed_opens" not in work_view(step)["inputs"]
            assert work_view(sent[-1])["decision_need"]["recovery"]["stage"] == "correct"
            schema = next(t["function"]["parameters"] for t in sent[-1]["tools"]
                          if t["function"]["name"] == "agent_series_analyze")
            assert schema["properties"]["scope_ref"]["enum"] == [offer["scope_ref"], "current"]
            assert ("time_column" in schema["properties"]) is not timestamped
            assert "input" not in schema["properties"]
            assert schema["required"] == ["scope_ref"]
            params = dict(axis, scope_ref=offer["scope_ref"] if carry else "current", input="CAPSTONE_INPUT_2")
            return select("agent_series_analyze", params, "on-opened-input")

        _, _, current = run_sdk(tmp_path, cfg, [directory, menu, open_b, unselected, choose_after_open, DONE],
                                task=request, storage=storage, on_request=sent.append, on_checkpoint=save)
        assert len(sent) == 6 and len(list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())) == 1
        assert "previous_scope" not in work_view(sent[-1])["inputs"]
        measurement, = [r for r in current["nodes"].values() if r.get("tool") == "agent_series_analyze"]
        assert measurement["status"] == "ok"
        record = measurement["receipt"]["outline"]["calculation"]
        assert record["scope_choice"]["route"] == ("carried" if carry else "independent")
        assert record["options"].get("last_seconds") == (60 if carry else None)
        assert record["options"]["time_column"] == 1
        assert ("3000" if carry else "4500") in current["result"]["text"]
        assert ("replacement" in record) == carry
        assert "1.25 Hz" in current["result"]["text"] and "0.75 Hz" not in current["result"]["text"]
        assert delivery_receipt(tmp_path, request, current["result"]["text"])["revision"] == 2
        record.pop("scope_choice")
        with pytest.raises(InvalidPlan):
            verify_predecessor(current)


def test_resume_an_unresolved_replacement_requires_a_new_choice(tmp_path, numeric_python):
    from copy import deepcopy
    from capability_agent.runtime.work_graph import InvalidPlan, digest
    from capstone_agent.general_pi_storage import GeneralPiStorage
    from capstone_agent.native_materials import verify_predecessor
    from capstone_agent.native_work import _selected_work, _source_revision

    storage, setup, a, executor = _source_transition(tmp_path, True)
    previous = "attempt-1"
    tickets = []
    previous_ticket = None
    replies = []
    def save(answer, events):
        replies.append(answer)

    for index in (2, 3):
        cfg, request, _, _, _ = setup(index, a, previous=previous)
        sent, _, stopped = run_sdk(tmp_path, cfg, [rejected_call(i) for i in range(3)],
                                   task=request, storage=storage, on_checkpoint=save)
        view = work_view(sent[0])["inputs"]
        assert "results" not in view and view["previous_scope"]["resource_id"] == "B"
        assert stopped["repair"]["stage"] == "held" and stopped["result"]["outcome"] == "limited"
        assert not list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())
        tickets.append(view["previous_scope"]["scope_ref"])
        previous_ticket = stopped["scope"]["replacement"]
        reply = stopped["result"]["text"]
        assert "换入的附件" in reply and "继续" in reply and "重新核对" in reply
        assert not stopped["result"]["references"] and "0.75 Hz" not in reply
        assert "已重新计算" not in reply and "Private invalid" not in reply
        from capstone_agent.native_work import _bound_receipt
        forged = deepcopy(stopped)
        wrong = "已完成计算。"
        forged["result"]["text"] = wrong
        with pytest.raises(InvalidPlan):
            _bound_receipt(forged, request.task_id, request.managed_workspace, request.parent_attempt_id,
                           request.instruction, wrong, native=request.native_context)
        previous = request.parent_attempt_id
        storage.save(vars(request), dict(task_id=request.task_id, parent_attempt_id=previous,
                     status="completed", answer=reply, work_receipt=delivery_receipt(tmp_path, request, reply)))
        storage = GeneralPiStorage(tmp_path / "receipts")

    cfg, request, _, b, path = setup(4, a, previous=previous)
    for change in ("method", "goal", "attached", "revised", "bounds", "revoked"):
        other, clone = deepcopy(cfg), deepcopy(request)
        if change == "method":
            clone.executor_identity = dict(executor, executor_revision="c"*64)
        elif change == "goal":
            clone.native_context["session_work"]["goal_revision"] += 1
        elif change == "attached":
            clone.native_context["work_inputs"]["attached"] = ["A"]
        elif change == "revised":
            other["resourceReferences"][-1]["version"] += 1
        elif change == "bounds":
            other["input"]["text"] = clone.instruction = "只看最后 30 秒。"
        else:
            clone.native_context["policy"]["allowed_tools"] = ["read"]
        decision = _selected_work(storage, clone, other, _source_revision(other, other["resourceReferences"]))
        assert not decision or not decision.products and not decision.replacement
    root = Path(cfg["resourceReferencePath"])
    name = digest(["new-analysis", "B"]) + ".json"
    (root / "responses" / name).write_text(json.dumps(dict(ok=True, path=str(path), resource=b)))
    sent = []

    def choose_again():
        view = work_view(sent[-1])["inputs"]
        assert "results" not in view and all(not f["attached_here"] for f in view["available"])
        offer = view["previous_scope"]
        assert offer["resource_id"] == "B" and offer["parameters"] == {"last_seconds": 60}
        assert offer["attached_here"] is False and offer["file_name"] == b["file_name"]
        assert len(set([*tickets, offer["scope_ref"]])) == 3
        assert not list((root / "requests").iterdir())
        return select("agent_series_analyze", dict(scope_ref=offer["scope_ref"], delivery="report"), "new-analysis")

    stale = select("agent_series_analyze", dict(scope_ref=tickets[-1], delivery="report"), "stale")
    _, _, state = run_sdk(tmp_path, cfg, [stale, choose_again], task=request, storage=storage,
                          on_request=sent.append, on_checkpoint=save)
    assert len(replies) == 3 and replies[-1] == state["result"]["text"]
    assert len(sent) == 2 and [p.name for p in (root / "requests").iterdir()] == [name]
    assert state["scope"]["resume_scope"] == previous_ticket
    assert state["scope"]["work_inputs"] == digest({"schema": "work-inputs/1", "attached": []})
    assert "3000" in state["result"]["text"] and "1.25 Hz" in state["result"]["text"]
    assert "0.75 Hz" not in state["result"]["text"]
    assert "上次换入的附件" in state["result"]["text"] and "本轮新附件" not in state["result"]["text"]
    from capstone_agent.native_series_report import measurement_reply, verify_report
    old = "measurement-delivery/4"
    selected = state["result"]["reported_from"]
    legacy = measurement_reply(state["nodes"], request.instruction, policy=old, selected=selected)
    assert "本轮新附件" in legacy["text"]
    previous = dict(state["result"], text=legacy["text"])
    verify_report(state["nodes"], previous, request.instruction, policy=old)
    with pytest.raises(InvalidPlan):
        verify_report(state["nodes"], previous, request.instruction)
    english = measurement_reply(state["nodes"], "Continue.", selected=selected)
    assert "previously selected file" in english["text"]
    verify_predecessor(state)
    for field in ("resume_scope", "resume_target", "via", "binding", "missing"):
        clone = deepcopy(state)
        item, = clone["nodes"].values()
        origin = item["receipt"]["outline"]["calculation"]["replacement"]["origin"]
        assert len(origin["via"]) == 2
        if field == "via":
            origin["via"].reverse()
        elif field == "missing":
            clone["nodes"].clear()
            clone["scope"].pop("resume_target")
        else:
            key = "work_inputs" if field == "binding" else field
            clone["scope"][key] = item["scope"][key] = "a"*64
        with pytest.raises(InvalidPlan):
            verify_predecessor(clone)


def test_series_recheck_requires_same_selection_bytes_method_and_current_open(tmp_path, numeric_python, monkeypatch):
    from copy import deepcopy
    from math import sin, pi
    from capability_agent.runtime.work_graph import InvalidPlan
    from capstone_agent.general_pi_storage import GeneralPiStorage
    from capstone_agent.native_materials import current_citation, verify_predecessor, material_limits

    data = ("time,channel\n" + "".join(f"{i/40},{2*sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode()
    storage = GeneralPiStorage(tmp_path / "receipts")
    opts = dict(time_column=1, band_hz=[.1, 4])
    runtime = dict(executor_revision="a"*64, runtime_lock_sha256="b"*64)
    previous = None

    def execute(index, args, *, body=data, executor=runtime, tamper=False, goal=1, protected=False,
                amendment=False, passive=None, lookup: bool | str = False, program=False,
                report=False, premature=False, show=False):
        nonlocal previous
        session, request = same_work_request(index, previous)
        request.instruction += "\nBand 0.1–4 Hz"
        if "last_seconds" in args:
            request.instruction += "\nLast 40 seconds"
        request.native_context["session_work"]["goal_revision"] = goal
        if amendment:
            request.instruction = "只看最后 60 秒。"
            request.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": []}
        if passive or lookup or program:
            request.instruction = "What is damping?" if passive == "concept" else "Check the previous result."
            if lookup == "refresh":
                request.instruction = "Repeat the original measurement and compare."
            elif show:
                request.instruction = "Show the prior result without recalculating."
            request.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": []}
        request.executor_identity = executor
        cfg, first, resource, path = sdk_material(tmp_path / f"resources{index}", body)
        cfg["resourceReadBytes"] = 1024
        cfg["applicationPolicy"]["allowed_tools"].append("agent_resource_read")
        cfg["input"]["text"] = request.instruction
        cfg.update(context=session["context"], taskId=request.task_id)
        cfg["alignment"]["attemptId"] = request.parent_attempt_id
        if tamper:
            path.write_bytes(b"x" * len(body))
        answers = []
        choice = select("agent_series_analyze", args, "analyze")
        if protected or amendment:
            from uuid import UUID
            from itertools import count
            from capability_agent.runtime import work_runtime
            from capability_agent.runtime.work_graph import digest
            ids = count(1)
            monkeypatch.setattr(work_runtime, "uuid4", lambda: UUID(int=next(ids)))
            for num in range(1, 5):
                key = digest(["read-" + UUID(int=num).hex, resource["resource_id"]]) + ".json"
                record = dict(ok=True, path=str(path), resource=resource)
                (Path(cfg["resourceReferencePath"]) / "responses" / key).write_text(json.dumps(record))
        if protected:
            item = {key: resource[key] for key in ("resource_id", "version", "sha256")}
            request.native_context["work_selection"] = dict(schema="work-selection/1", requirements=[
                dict(item, id="selection", quote="Inspect", start=0, operation="series", parameters=args)])
            if report:
                request.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": []}
                request.native_context["work_selection"].update(schema="work-selection/2", delivery="report")
                request.native_context["work_selection"]["requirements"][0].update(quote=request.instruction)
        responses: list[Any] = [] if amendment or protected and report else [DONE] if protected else [first, choice, DONE]
        sent = []
        if passive:
            responses = [DONE] if passive == "concept" else [first, DONE]
            if passive == "declined":
                responses = [select("agent_work", {"decision": "Check the most recent calculation."}, "decide"),
                             *(rejected_call(i) for i in range(3))]
            if passive == "raw":
                cfg["resourceAttemptId"] = request.parent_attempt_id
                fragment = staged_fragment(cfg, resource, body)
                responses = [select("agent_runtime_tools", {}, "catalog"),
                             select("agent_tool_load", {"names": ["agent_resource_read"]}, "range"),
                             fragment, *(rejected_call(i) for i in range(3))]
            if passive == "directory":
                responses = [select("agent_runtime_tools", {}, "catalog"), DONE]
        if program:
            from capability_agent.runtime.work_graph import digest
            key = digest(["program", resource["resource_id"]]) + ".json"
            (Path(cfg["resourceReferencePath"]) / "responses" / key).write_text(
                json.dumps(dict(ok=True, path=str(path), resource=resource)))
            responses = [select("bash", dict(command='wc -l < "$CAPSTONE_INPUT_1"'), "program"), DONE]
        if lookup:
            if lookup == "refresh":
                from capability_agent.runtime.work_graph import digest
                key = digest(["lookup", resource["resource_id"]]) + ".json"
                (Path(cfg["resourceReferencePath"]) / "responses" / key).write_text(
                    json.dumps(dict(ok=True, path=str(path), resource=resource)))
            else:
                # A result lookup has no staged bytes and no materialization response for its call.
                path.unlink()
            def recall():
                assert_current_request_last(sent[-1], request.instruction)
                ref, = work_view(sent[0])["inputs"]["results"]
                tools = {t["function"]["name"]: t["function"] for t in sent[0]["tools"]}
                props = tools["agent_series_analyze"]["parameters"]["properties"]
                shortcut = tools["agent_show_saved_result"]["parameters"]
                assert set(shortcut["properties"]) == {"result_ref"}
                assert shortcut["properties"]["result_ref"]["enum"] == [ref["result_ref"]]
                assert not shortcut.get("required")
                assert ref["show"] == "agent_show_saved_result" and ref["available"] is True
                assert props["result_ref"]["enum"] == [ref["result_ref"]]
                assert set(props) == {"result_ref", "fresh", "delivery"}
                assert props["delivery"]["enum"] == ["report", "inspect"]
                assert "delivery" in tools["agent_series_analyze"]["parameters"]["required"]
                assert "fresh" in tools["agent_series_analyze"]["parameters"]["required"]
                assert not {"agent_resource_open", "agent_resource_read"}.intersection(tools)
                assert "agent_work" not in tools
                assert work_view(sent[0])["file_access"]["referenced"][0]["variable"] == "CAPSTONE_INPUT_1"
                assert "bind_recheck_0" not in work_view(sent[0])["scope"]
                assert "source-1" == ref["resource_id"] and ref["parameters"]["last_seconds"] == 60
                assert "proof" not in ref and "body" not in ref
                args: dict[str, Any] = dict(fresh=True) if lookup == "refresh" else dict(result_ref=ref["result_ref"], fresh=False)
                if report:
                    args.update(delivery="report")
                if show:
                    return select("agent_show_saved_result", {}, "lookup")
                return select("agent_series_analyze", args, "lookup")
            def cite():
                product, = work_view(sent[0])["inputs"]["results"]
                return select("agent_work", dict(deliver="The checked measurement is available.",
                                                   basis=[product["result_ref"]]), "cite")
            responses = [recall] if report else [recall, cite]
            if show:
                responses.insert(0, select("agent_show_saved_result", {"result_ref": "result_" + "b" * 32}, "forged"))
            if report and not show:
                responses.insert(0, select("agent_series_analyze", dict(delivery="report"), "missing-intent"))
            if premature:
                responses.insert(0, {"content": "<capstone-answer>1.234 Hz, ０.７８９</capstone-answer>"})
        _, observed_events, state = run_sdk(tmp_path, cfg, responses, task=request, storage=storage, on_request=sent.append,
                                            on_checkpoint=lambda answer, events: answers.append(answer))
        starts = [i for i, event in enumerate(observed_events) if event["type"] == "turn_start"]
        assert len(starts) == len(responses)
        for i in starts:
            queued = observed_events[i - 1]
            assert i > 0 and queued["type"] == "model_request_pool" and queued["kind"] == "main"
            assert queued["status"] == "queued"
        receipt = delivery_receipt(tmp_path, request, answers[0])
        assert state["revision"] == index and receipt["revision"] == index
        storage.save(vars(request), dict(task_id=request.task_id, parent_attempt_id=request.parent_attempt_id,
                     status="completed", answer=answers[0], work_receipt=receipt))
        previous = request.parent_attempt_id
        if program:
            row, = state["nodes"].values()
            assert row["tool"] == "bash" and row["status"] == "ok" and "3201" in row["receipt"]["summary"]
            assert row["receipt"]["outline"]["program_inputs"] == [
                dict(id=resource["resource_id"], version=resource["version"], sha256=resource["sha256"])]
            assert len(list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())) == 1
            assert str(path) not in json.dumps(sent, ensure_ascii=False)
            return state, {}
        if passive:
            assert "recheck_0" in state["scope"]
            assert not any(r.get("tool") == "agent_series_analyze" for r in state["nodes"].values())
            if passive == "declined":
                assert state["repair"]["stage"] == "held"
                assert "previous checked answer" in answers[0] and "recalculate" in answers[0]
                assert "1.25 Hz" not in answers[0] and not state["result"]["references"]
                assert "Private invalid" not in answers[0]
            if passive == "raw":
                assert ["agent_resource_read" in [item["function"]["name"] for item in req["tools"]]
                        for req in sent[:3]] == [False, False, True]
                assert state["repair"]["stage"] == "held"
                assert "previous checked answer" in answers[0] and "1.25 Hz" not in answers[0]
                assert "Private invalid" not in answers[0] and len(state["result"]["limits"]) == 1
            if passive in {"directory", "raw"}:
                tools = {item["function"]["name"]: item["function"] for item in sent[0]["tools"]}
                assert "agent_runtime_tools" in tools and "agent_series_analyze" in tools
                assert not {"agent_resource_read", "agent_resource_open", "agent_tool_load"} & tools.keys()
                loader = next(t["function"]["parameters"] for t in sent[1]["tools"]
                              if t["function"]["name"] == "agent_tool_load")
                names = loader["properties"]["names"]["items"]["enum"]
                assert "agent_resource_read" in names and "agent_runtime_tools" not in names
                assert "agent_tool_load" not in names and "agent_series_analyze" not in names
                assert not state["result"]["references"] and state["result"]["outcome"] == "limited"
                assert not list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())
                if passive == "directory":
                    assert "agent_runtime_tools" in [i["function"]["name"] for i in sent[1]["tools"]]
                    assert len(state["result"]["limits"]) == 1
                    assert not work_view(sent[-1])["eligible_refs"]
            return state, {}
        if lookup or amendment or protected:
            requests = list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())
            assert len(requests) == (1 if lookup == "refresh" or amendment or protected and args.get("fresh") else 0)
            assert [r["tool"] for r in state["nodes"].values() if r.get("tool")] == [
                "agent_show_saved_result" if show else "agent_series_analyze"]
        if lookup:
            assert state["model_count"] == (1 if report else 2) + int(premature) + int(report)
            if premature or report:
                assert work_view(sent[1])["decision_need"]["recovery"]["stage"] == "correct"
                assert work_view(sent[1])["inputs"]["results"] == work_view(sent[0])["inputs"]["results"]
                assert "1.234" not in json.dumps([sent[1:], answers])
            assert list(state["result"]["references"].values()) == ["lookup"]
            assert ("reported_from" in state["result"]) == report
            assert state["result"]["acceptance"]["verdict"] == "reported"
            assert state["result"]["text"].count("1.25 Hz") >= 1
        if lookup == "refresh" and not report:
            assert not work_view(sent[-1])["inputs"].get("results")
            assert "agent_series_analyze" not in [item["function"]["name"] for item in sent[-1]["tools"]]
            view, = [r["outline"]["calculation"] for r in work_view(sent[-1])["index"].values()
                     if "calculation" in r.get("outline", {})]
            assert view["comparison"] == "equal" and "repetition" not in view
        calc, = [r for r in state["nodes"].values() if r.get("tool") in {"agent_series_analyze", "agent_show_saved_result"}]
        if tamper:
            assert calc["status"] == "error" and "1.25 Hz" not in answers[0]
            return state, {}
        assert "1.25 Hz" in answers[0] and calc["status"] == "ok"
        return state, calc["receipt"]["outline"]["calculation"]

    first, original = execute(1, opts)
    assert "revalidation" not in original
    second, verified = execute(2, dict(opts, input="CAPSTONE_INPUT_1"))
    assert verified["revalidation"]["result_digest"] == original["result_digest"] == verified["result_digest"]
    assert "reused" in second["result"]["text"] and "recomputed" not in second["result"]["text"]
    assert "recheck_0" in second["scope"]
    assert second["work_id"] == first["work_id"] and second["predecessor"]["run"] == "attempt-1"
    forged = deepcopy(second)
    forged["predecessor"]["revision"] += 1
    with pytest.raises(ValueError):
        verify_predecessor(forged)
    forged = deepcopy(second["nodes"])
    calculation = next(r for r in forged.values() if r.get("tool") == "agent_series_analyze")
    calculation["receipt"]["outline"]["calculation"]["revalidation"]["method"] = "foreign"
    with pytest.raises(ValueError):
        material_limits(forged, [])
    window, changed = execute(3, dict(opts, last_seconds=40))
    assert "revalidation" not in changed and changed["result_digest"] != original["result_digest"]
    forced = dict(opts, last_seconds=40, fresh=True)
    fresh, repeated = execute(4, forced)
    assert "revalidation" not in repeated and repeated["repetition"]["result_digest"] == changed["result_digest"]
    assert "recomputed" in fresh["result"]["text"] and "matches" in fresh["result"]["text"]
    assert "reused" not in fresh["result"]["text"]
    for key in ("predecessor", "method", "result_digest", "slot"):
        forged = deepcopy(fresh["nodes"])
        row = next(r for r in forged.values() if r.get("tool") == "agent_series_analyze")
        row["receipt"]["outline"]["calculation"]["repetition"][key] = "foreign"
        with pytest.raises(ValueError):
            material_limits(forged, [])
    upgraded = dict(runtime, executor_revision="c"*64)
    _, migrated = execute(5, dict(opts, last_seconds=40), executor=upgraded)
    assert "revalidation" not in migrated and "repetition" not in migrated
    replacement = data.replace(b"channel", b"value")
    _, replaced = execute(6, dict(opts, last_seconds=40), body=replacement, executor=upgraded)
    assert "revalidation" not in replaced
    _, retargeted = execute(7, dict(opts, last_seconds=40), body=replacement, executor=upgraded, goal=2)
    assert "revalidation" not in retargeted
    selected, loaded = execute(8, dict(opts, last_seconds=40), body=replacement,
                               executor=upgraded, goal=2, protected=True)
    assert loaded["revalidation"]["result_digest"] == retargeted["result_digest"]
    assert selected["model_count"] == 1 and selected["read_count"] == 1
    assert loaded["reference"]["effects"] == ["lookup"]
    amended, actual = execute(9, {}, body=replacement, executor=upgraded, goal=2, amendment=True)
    assert actual["options"] == dict(opts, last_seconds=60, input="CAPSTONE_INPUT_1")
    assert "revalidation" not in actual and actual["result_digest"] != loaded["result_digest"]
    assert amended["model_count"] == 0 and amended["read_count"] == 1
    assert actual["reference"]["effects"] == ["bind", "run"]
    assert amended["result"]["acceptance"] == dict(schema="work-acceptance/1", covered=True, required=1,
                                                    resolved=1, cited=1, verdict="complete")
    assert "2400" in amended["result"]["text"]
    from capstone_agent.native_work import _bound_receipt
    for mutation in ("method", "input", "origin", "result"):
        forged = deepcopy(amended)
        if mutation == "method":
            forged["scope"]["recheck_0"] = "a"*64
        elif mutation == "input":
            forged["scope"]["work_inputs"] = "b"*64
        elif mutation == "origin":
            forged["scope"].pop("parameter_edit")
        else:
            forged["result"]["text"] += "\n\n已核实上轮全部结论。"
        with pytest.raises(ValueError):
            _bound_receipt(forged, forged["scope"]["instruction"], "workspace-1", "attempt-9",
                           "只看最后 60 秒。", forged["result"]["text"])
    execute(10, {}, body=replacement, executor=upgraded, goal=2, passive="preview")
    concept, _ = execute(11, {}, body=replacement, executor=upgraded, goal=2, passive="concept")
    assert not concept["nodes"]
    carried, saved = execute(12, {}, body=replacement, executor=upgraded, goal=2, lookup=True, premature=True)
    assert saved["revalidation"]["via"] == 2 and saved["result_digest"] == actual["result_digest"]
    assert saved["reference"]["effects"] == ["lookup"]
    assert carried["predecessor"]["run"] == "attempt-11"
    assert "without reopening" in carried["result"]["text"] and "file contents" not in carried["result"]["text"]
    for origin in (carried, amended):
        for key, value in (("effects", ["bind", "run", "preview"]), ("route", "blocked"),
                           ("operation", "refresh"), ("result_ref", "result_fake")):
            forged = deepcopy(origin)
            calc = next(r for r in forged["nodes"].values() if r.get("tool") == "agent_series_analyze")
            calc["receipt"]["outline"]["calculation"]["reference"][key] = value
            with pytest.raises(ValueError):
                verify_predecessor(forged)
    refreshed, again = execute(13, {}, body=replacement, executor=upgraded, goal=2, lookup="refresh")
    assert again["repetition"]["result_digest"] == saved["result_digest"] == again["result_digest"]
    assert again["reference"]["effects"] == ["bind", "run"] and "revalidation" not in again
    assert "recomputed" in refreshed["result"]["text"]
    key, = refreshed["result"]["references"]
    row = refreshed["nodes"][key]
    product = dict(proof=again["repetition"], source=row["receipt"]["outline"]["program_inputs"][0],
                   options=dict(opts, last_seconds=60))
    assert current_citation(product, refreshed, [key]) == key
    for mutation in ("hidden", "other", "version", "ambiguous", "changed"):
        foreign = deepcopy(refreshed)
        item = foreign["nodes"][key]
        if mutation == "other":
            item["scope"] = {}
        elif mutation == "version":
            item["revision"] -= 1
        elif mutation == "ambiguous":
            foreign["nodes"]["copy"] = deepcopy(item)
        elif mutation == "changed":
            item["receipt"]["outline"]["calculation"]["result_digest"] = "c"*64
        with pytest.raises(InvalidPlan):
            current_citation(product, foreign, [] if mutation == "hidden" else [key])
    execute(14, {}, body=replacement, executor=upgraded, goal=2, passive="declined")
    _, carried_again = execute(15, {}, body=replacement, executor=upgraded, goal=2, lookup=True)
    assert carried_again["revalidation"]["via"] == 1
    assert carried_again["options"]["fresh"] is False
    staged, _ = execute(16, {}, body=replacement, executor=upgraded, goal=2, passive="raw")
    from capstone_agent.native_materials import passive_revision
    assert passive_revision(staged, 0, upgraded, upgraded)
    for mutation in ("version", "owner", "cited", "limit", "binding"):
        modified = deepcopy(staged)
        item = next(r for r in modified["nodes"].values() if r.get("tool") == "agent_resource_read")
        if mutation == "version":
            item["receipt"]["outline"]["material"]["version"] += 1
        elif mutation == "owner":
            item["revision"] -= 1
        elif mutation == "cited":
            modified["result"]["references"] = {"foreign": "result"}
        elif mutation == "limit":
            modified["result"]["limits"].clear()
        else:
            item["scope"]["staged_source"] = "c" * 64
        assert not passive_revision(modified, 0, upgraded, upgraded)
    directory, _ = execute(17, {}, body=replacement, executor=upgraded, goal=2, passive="directory")
    assert passive_revision(directory, 0, upgraded, upgraded)
    for mutation in ("error", "program", "cited", "missing_limit", "legacy", "instruction"):
        changed = deepcopy(directory)
        row = next(iter(changed["nodes"].values()))
        if mutation == "error":
            row["status"] = "error"
        elif mutation == "program":
            row["tool"] = "bash"
        elif mutation == "cited":
            changed["result"]["references"] = {"node": "catalog"}
        elif mutation == "missing_limit":
            changed["result"]["limits"].pop()
        elif mutation == "legacy":
            row["scope"]["material_policy"] = "material-receipt/2"
        else:
            changed["instructions"]["another"] = {}
        assert not passive_revision(changed, 0, upgraded, upgraded)
    selected, retained = execute(18, {}, body=replacement, executor=upgraded, goal=2, lookup=True, report=True, show=True)
    assert retained["reference"]["effects"] == ["lookup"]
    assert retained["revalidation"]["via"] == 2 and retained["result_digest"] == saved["result_digest"]
    repeated, measured = execute(19, {}, body=replacement, executor=upgraded, goal=2, lookup="refresh", report=True)
    assert measured["repetition"]["result_digest"] == retained["result_digest"] == measured["result_digest"]
    assert "recomputed" in repeated["result"]["text"] and "without reopening" in selected["result"]["text"]
    for mutation in ("claim", "answer", "extra", "grant", "choice", "cited", "stripped", "stale", "legacy"):
        forged = deepcopy(selected)
        key = forged["result"]["reported_from"]
        if mutation == "claim":
            forged["result"]["acceptance"]["verdict"] = "complete"
        elif mutation == "answer":
            forged["result"]["text"] += "\n\nIncorrect"
        elif mutation == "extra":
            forged["nodes"]["extra"] = deepcopy(forged["nodes"][key])
        elif mutation == "grant":
            forged["binding"].pop("reports")
        elif mutation == "choice":
            forged["nodes"][key].pop("report")
        elif mutation == "cited":
            forged["result"]["references"] = {}
        elif mutation == "stripped":
            forged["result"].pop("reported_from")
        elif mutation == "legacy":
            forged["scope"].pop("product_policy")
        else:
            forged["seq"] += 1
        with pytest.raises(ValueError):
            _bound_receipt(forged, forged["scope"]["instruction"], "workspace-1", "attempt-18",
                           "Show the prior result without recalculating.", forged["result"]["text"])
    execute(20, dict(opts, last_seconds=40), body=replacement, executor=upgraded, goal=2)
    for index, options, effects in ((21, dict(opts, last_seconds=40), ["lookup"]), (22, forced, ["bind", "run"])):
        state, checked = execute(index, options, body=replacement, executor=upgraded, goal=2, protected=True, report=True)
        assert state["model_count"] == 0 and state["read_count"] == 1 and len(state["nodes"]) == 2
        assert state["result"]["acceptance"]["verdict"] == "complete"
        assert checked["reference"]["effects"] == effects
    execute(23, {}, body=replacement, executor=upgraded, goal=2, program=True)
    invalidated, _ = execute(24, dict(opts, last_seconds=40), body=replacement, executor=upgraded, tamper=True, goal=2)
    assert "recheck_0" not in invalidated["scope"]


@pytest.mark.parametrize("scoped", [False, True])
def test_series_reference_keeps_the_instruction_scope_beside_a_narrow_comparison(tmp_path, numeric_python, scoped):
    from copy import deepcopy
    from math import sin, pi
    from capstone_agent.native_work import _bound_receipt

    name = "agent_series_analyze"
    data = ("time,channel\n" + "".join(
        f"{i/40},{2*sin(2*pi*1.25*i/40) + sin(2*pi*.1*i/40)}\n" for i in range(4800))).encode()
    cfg, first, _, _ = sdk_material(tmp_path, data)
    query = "只看最后 60 秒。" if scoped else QUERY
    request = SimpleNamespace(**dict(vars(REQUEST), instruction=query))
    cfg["input"]["text"] = query
    proposed = dict(time_column=1, last_seconds=30, columns=[2], band_hz=[.05, .2])
    # A valid proposal may be narrower than the confirmed scope.
    sent = []
    def only_comparison():
        view = work_view(sent[-1])
        keys = [k for k in view["eligible_refs"]
                if view["index"][k].get("outline", {}).get("calculation", {}).get("role") == "comparison"]
        return select("agent_work", {"deliver": "Check the trend.", "basis": keys}, "finish")

    responses = [first, select(name, proposed, "primary"), select(name, proposed, "compare"), only_comparison]
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, responses, task=request, on_request=sent.append,
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    assert len(requests) == 4
    selections = [next(x["function"]["parameters"]["properties"] for x in r["tools"]
                       if x["function"]["name"] == name) for r in requests[1:3]]
    assert "last_seconds" not in selections[0] and "last_seconds" in selections[1]
    kept = [(k, r["receipt"]) for k, r in state["nodes"].items() if r.get("tool") == name]
    assert len(kept) == 2
    (key, primary), (second, comparison) = sorted(kept, key=lambda pair: pair[1]["outline"]["calculation"]["role"],
                                                reverse=True)
    p, c = [json.loads(x["summary"]) for x in (primary, comparison)]
    assert p["band_hz"] == [0, 20] and p["coverage_seconds"] == (60 if scoped else 120)
    assert c["band_hz"] == [.05, .2] and c["coverage_seconds"] == (60 if scoped else 30)
    assert set(state["result"]["references"]) >= {key, second}
    body = state["result"]["text"]
    assert "1.25 Hz" in body and ("补充比较" if scoped else "Additional comparison") in body
    assert answers == [body]
    assert delivery_receipt(tmp_path, request, body)["outcome"] == "complete"
    forged = deepcopy(state)
    forged["scope"]["series_reference"] = '{"last_seconds":30}'
    with pytest.raises(ValueError):
        _bound_receipt(forged, request.task_id, request.managed_workspace,
                       request.parent_attempt_id, query, body)
    for target in (key, second):
        changed = deepcopy(state)
        proof = changed["nodes"][target]["receipt"]["outline"]["calculation"]
        proof["role"] = "comparison" if target == key else "reference"
        with pytest.raises(ValueError):
            _bound_receipt(changed, request.task_id, request.managed_workspace,
                           request.parent_attempt_id, query, body)


@pytest.mark.parametrize("preview,expected", [
    ("日期,数值\n2026/10/21_01:00:00.980,1\n2026/10/21_01:00:01.000,2\n"
     "2026/10/21_01:00:01.020,3\n2026/10/21_01:00:01.040,4\n5", 1),
    ("n\twhen\n0\t2025-10-30T01:00:01\n1\t2025-10-30T01:00:02\n"
     "2\t2025-10-30T01:00:03\n3\t2025-10-30T01:00:04\n", 2),
    ("n,s\n0,1\n1,2\n2,3\n3,4\n", None),
    ("n,s\n0,2025-01-01\n1,2025-01-02\n2,2025-01-03\n3,2025-01-04\n", None),
    ("x;y\n2025-01-01T00:00:01;1\n2025-01-01T00:00:02;2\n"
     "2025-01-01T00:00:03;3\n2025-01-01T00:00:05;4\n", None),
    ("x,y\n" + "".join(f"2025-01-01T00:00:0{i},2025-01-01T00:00:0{i}\n" for i in range(5)), None),
])
def test_sampling_clock_is_only_a_unique_regular_preview_hint(preview, expected):
    from capstone_agent.native_materials import preview_clock
    result = preview_clock({"text": preview, "truncated": True})
    if expected is None:
        assert result is None
    else:
        assert result == dict(source="preview", time_column=expected, intervals=3,
                              step_us=20000 if expected == 1 else 1000000)


@pytest.mark.parametrize("proposal", ["text", "tool", "held"])
def test_actionable_preview_goes_back_to_work_before_accepting_an_answer(tmp_path, numeric_python, proposal):
    from math import sin, pi
    body = "Timestamp,Signal\n" + "".join(
        f"2026-01-01T14:00:{i//50:02d}.{i%50*20:03d},{sin(2*pi*1.25*i/50)}\n" for i in range(2000))
    cfg, first, _, _ = sdk_material(tmp_path, body.encode())
    draft = {"content": "<capstone-answer>It is 9.876 Hz.</capstone-answer>"}
    step = select("agent_series_analyze", {}, "measure")
    premature = select("agent_work", dict(deliver="It is 9.876 Hz.", basis=["t1_0"]), "premature")
    responses = ([first, draft, draft, draft] if proposal == "held" else
                 [first, draft if proposal == "text" else premature, step, DONE])
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, responses, on_checkpoint=lambda answer, events: answers.append(answer))
    assert answers == [state["result"]["text"]]
    assert work_view(requests[1])["inputs"]["draft"] == "advance"
    assert all("9.876" not in json.dumps(item) for item in requests[2:])
    assert "9.876" not in state["result"]["text"]
    assert state["model_count"] == 4
    assert len([r for r in state["nodes"].values() if r.get("tool") == "agent_resource_open"]) == 1
    if proposal == "held":
        assert state["result"]["outcome"] == "limited"
        assert "4096" in state["result"]["text"] and state["repair"]["stage"] == "held"
    else:
        assert "1.25 Hz" in state["result"]["text"]
        assert work_view(requests[2])["decision_need"]["recovery"]["stage"] == "correct"
        assert "draft" not in work_view(requests[-1])["inputs"]


@pytest.mark.parametrize("body,expected", [
    ("1. A list\n2. No readings", False),
    (r"2 ≤ t < 10, t = 2, t = 10. $$s=\frac{a}{3\sin{t}}$$", False),
    (r"2 ≤ t < 10, t = 8", True),
    (r"ζ = 0 时，0 < ζ < 1 时，ζ = 1 时，ζ > 1 时。$$ζ=\frac{c}{2\sqrt{mk}}$$", False),
    (r"$\zeta > 1$、$\zeta = 1$、$0 < \zeta < 1$、$\zeta = 0$。", False),
    (r"$2 < \theta < 9$, $\theta = 2$.", False),
    (r"$0 < \eta < 1$, $\zeta = 1$.", True),
    (r"$0 < \zeta < 1$, $\zeta = 0.789$.", True),
    (r"$0 < \zeta < 1$, $\zeta = 1 Hz$.", True),
    (r"0 < \example < 1", True),
    (r"0 < \zeta < 1, \zeta = 0.1234 Hz", True),
    ("x = 0", True), ("x = 1 Hz", True), ("0 < x < 1, y = 0", True),
    ("0 < x < 1, x = 1 Hz", True), ("0 < x < 1, x = 0.789", True),
    ("0 < x < 1, x = 1e-3", True), ("0 < x < 1, x = 100%", True),
    ("1. ０.７８９", True), ("1.234 Hz", True), (r"$$x=\frac{c}{2.5\sqrt{mk}}$$", True),
])
def test_file_draft_numeric_literal(body, expected):
    from capstone_agent.native_series_report import unbound_number
    assert unbound_number(body) is expected


@pytest.mark.parametrize("definition", [
    r"\ddot{x} + 2\zeta\omega_n\dot{x} + \omega_n^2 x = 0",
    r"$$\ddot{y} + 3\alpha\dot{y} + \beta^{2} y = 0$$",
    "- 当参数为 0：静止。\n- 当参数在 0 和 1 之间：变动。\n- 当参数等于 1：临界。\n- 当参数大于 1：另一种情况。",
    "- **ξ 小于 0**：逆向。\n- **0 < ξ < 1**：正向。\n- **ξ = 1**：临界。\n- **ξ > 1**：超出。",
])
def test_independent_definitions_do_not_authorize_file_values(definition):
    from capstone_agent.native_series_report import unbound_number

    assert not unbound_number(definition, independent=True)
    assert unbound_number(definition, independent=False)
    for value in (" 1.234 Hz", " ０.７８９", " 1e-3", " 50%", " f = 1 Hz"):
        assert unbound_number(value + "\n" + definition, independent=True)
        assert unbound_number(definition + "\n" + value, independent=True)


@pytest.mark.parametrize("body", [
    r"$$f = 2$$", r"$$x^2 + 5 = 0$$", r"$$x + 1.25y = 0$$", r"$$x + 2Hz = 0$$",
    r"\ddot{x} + 2\zeta\dot{x} + \omega_n^2 x = 0.2",
    r"$$\ddot{x}+2\zeta\dot{x}+\omega_n^2 x = 0$$ 0.2 Hz",
    "- 指标为 0：甲\n- 指标在 0 和 1 之间：乙\n- 另一项为 1：丙\n- 指标大于 1：丁",
    "- 指标为 0：甲\n- 指标在 0 和 1 之间：乙\n- 指标为 1：丙\n- 指标大于 1：测得 1.2。",
    "- 指标为 0：甲\n- 指标在 0 和 1 之间：乙\n- 指标为 1 Hz：丙\n- 指标大于 1：丁",
    "- 指标等于 1：甲", "- 0 < x < 1：乙\n- x = 0.789：丙",
])
def test_incomplete_or_mixed_definition_still_needs_a_source(body):
    from capstone_agent.native_series_report import unbound_number

    assert unbound_number(body, independent=True)


def staged_fragment(cfg, resource, body):
    from hashlib import sha256
    from capability_agent.runtime.work_graph import digest
    rpc = Path(cfg["resourceReferencePath"])
    (rpc / "range-requests").mkdir()
    (rpc / "range-responses").mkdir()
    key = digest(["range", "partial"])
    path = Path(cfg["resourceInputRoot"]) / "ranges" / key
    path.parent.mkdir()
    path.write_bytes(body[:128])
    path.chmod(0o400)
    receipt = dict(schema="capstone-resource-read/1", request_id=key, task_id=cfg["taskId"],
                   attempt_id=cfg["resourceAttemptId"], resource=resource, thread_id=resource["thread_id"],
                   offset=0, length=128, sha256=sha256(body[:128]).hexdigest())
    (rpc / "range-responses" / (key + ".json")).write_text(
        json.dumps(dict(ok=True, path=str(path), receipt=receipt)))
    return select("agent_resource_read", dict(resource_id=resource["resource_id"], offset=0, length=128), "partial")


def test_materialized_fragment_is_not_a_measurement_or_an_escape_from_preview(tmp_path, numeric_python):
    from math import pi, sin
    from capstone_agent.native_series_report import draft_route

    body = ("Timestamp,Signal\n" + "".join(
        f"2026-01-01T14:00:{i//50:02d}.{i%50*20:03d},{sin(2*pi*1.25*i/50)}\n" for i in range(2000))).encode()
    cfg, first, resource, _ = sdk_material(tmp_path, body)
    cfg.update(resourceReadBytes=1024, resourceAttemptId="attempt-local")
    cfg["applicationPolicy"]["allowed_tools"].append("agent_resource_read")
    rpc = Path(cfg["resourceReferencePath"])
    fragment = staged_fragment(cfg, resource, body)
    answers = []
    unsupported = {"content": "<capstone-answer>It is 9.876 Hz.</capstone-answer>"}
    duplicate = select("agent_resource_read", dict(offset=0, length=128, resource_id=resource["resource_id"]), "dup")
    requests, _, state = run_sdk(tmp_path, cfg, [fragment, duplicate, unsupported, first, unsupported,
                                 select("agent_series_analyze", {}, "measure"), DONE],
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    assert work_view(requests[2])["decision_need"]["recovery"]["stage"] == "correct"
    assert [work_view(requests[i])["inputs"]["draft"] for i in (1, 2, 4)] == ["bind", "bind", "advance"]
    assert len(answers) == 1 and "1.25 Hz" in answers[0] and "9.876" not in answers[0]
    assert len(list((rpc / "requests").iterdir())) == len(list((rpc / "range-requests").iterdir())) == 1
    assert [n["status"] for n in state["nodes"].values() if n.get("tool")] == ["ok"] * 3
    before = dict(state, nodes={k: r for k, r in state["nodes"].items() if r.get("tool") != "agent_series_analyze"})
    assert draft_route(before, "Done") == "advance"
    legacy: dict[str, Any] = dict(before, scope=dict(state["scope"], draft_policy="file-draft/1"))
    legacy["nodes"] = {k: dict(row, scope=legacy["scope"]) for k, row in before["nodes"].items()}
    assert draft_route(legacy, "Done") == "review"


def test_attached_input_does_not_support_values_without_a_read(tmp_path):
    from copy import deepcopy
    from capstone_agent.native_work import _bound_receipt
    session, task = same_work_request(1)
    cfg, _, resource, _ = sdk_material(tmp_path, b"one,another\n" * 200)
    task.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": [resource["resource_id"]]}
    cfg.update(taskId=task.task_id, context=session["context"])
    cfg["alignment"]["attemptId"] = task.parent_attempt_id
    draft = {"content": "<capstone-answer>主频 1.234 Hz，阻尼比 ０.７８９。</capstone-answer>"}
    explanation = "1. 阻尼描述振荡衰减的快慢。\n2. 需要实测信号才能估计阻尼。"
    accepted = {"content": "<capstone-answer>" + explanation + "</capstone-answer>"}
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [draft, accepted], task=task,
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    assert answers == [explanation]
    assert len(requests) == 2 and work_view(requests[0])["inputs"]["draft"] == "bind"
    assert not state["nodes"] and state["result"]["text"] == explanation
    assert "1.234" not in json.dumps(requests[1])
    assert not list((Path(cfg["resourceReferencePath"]) / "requests").iterdir())
    assert delivery_receipt(tmp_path, task, explanation)
    for unsupported in ("1.234 Hz", "０.７８９", "1. 1.234 Hz", "x = 1e-3"):
        forged = deepcopy(state)
        forged["result"]["text"] = unsupported
        with pytest.raises(ValueError, match="No current data"):
            _bound_receipt(forged, task.task_id, task.managed_workspace, task.parent_attempt_id,
                           task.instruction, unsupported)


def test_open_timestamp_bound_to_reference_and_checked_again_after_series_completion(tmp_path, numeric_python):
    from math import sin, pi
    from copy import deepcopy
    from capstone_agent.native_materials import material_limits

    body = "时刻,秒,毫秒,信号\n" + "".join(
        f"2026/12/01_14:00:{i//50:02d}.{i%50*20:03d},{i//50},{i%50*20},{sin(2*pi*1.25*i/50)}\n"
        for i in range(2000))
    cfg, first, _, _ = sdk_material(tmp_path, body.encode("gbk"))
    wrong = select("agent_series_analyze", {"time_column": 3, "sample_rate_hz": 100}, "measure")
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [first, wrong, DONE],
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    assert answers == [state["result"]["text"]] and "1.25 Hz" in answers[0]
    assert len(requests) == 3
    assert all(t["function"]["name"] != "agent_series_analyze" for t in requests[0]["tools"])
    params = next(t["function"]["parameters"]["properties"] for t in requests[1]["tools"]
                  if t["function"]["name"] == "agent_series_analyze")
    assert not {"time_column", "sample_rate_hz"}.intersection(params)
    nodes = state["nodes"]
    opened, = [r for r in nodes.values() if r.get("tool") == "agent_resource_open"]
    clock = opened["receipt"]["outline"]["material"]["clock"]
    assert clock["time_column"] == 1 and clock["step_us"] == 20_000
    result, = [r for r in nodes.values() if r.get("tool") == "agent_series_analyze"]
    assert result["status"] == "ok"
    proof = result["receipt"]["outline"]["calculation"]
    assert proof["options"] == dict(input="CAPSTONE_INPUT_1", time_column=1)
    assert proof["clock"] == clock
    summary = json.loads(result["receipt"]["summary"])
    assert summary["sample_rate_hz"] == 50 and summary["samples"] == 2000
    assert summary["auxiliary_time_columns"] == [2, 3]
    assert summary["signals"][0]["fft_hz"] == 1.25
    assert not material_limits(nodes, [])
    modified = deepcopy(nodes)
    forged = next(r for r in modified.values() if r.get("tool") == "agent_resource_open")
    forged["receipt"]["outline"]["material"]["clock"]["step_us"] = 10_000
    with pytest.raises(ValueError):
        material_limits(modified, [])


@pytest.mark.parametrize("case", ["timeout", "cancelled", "failed", "cleanup", "unsealed", "wrong_attempt",
                                  "changed_instruction", "success", "published", "receipt"])
def test_interrupted_predecessor_needs_original_failed_attempt_and_exit_marker(tmp_path, case):
    from capstone_agent.general_pi_executor import NativeProcessCleanupUnconfirmed
    from capstone_agent.general_pi_storage import GeneralPiStorage

    storage = GeneralPiStorage(tmp_path / "receipts")
    cfg, req = same_work_request(1)
    port = configure_work(tmp_path, req, cfg, None, lambda: False, storage=storage)
    assert port
    work_step(port, 0)
    errors = {"timeout": TimeoutError(), "cancelled": InterruptedError(), "cleanup": NativeProcessCleanupUnconfirmed()}
    if case != "unsealed":
        port.interrupt(errors.get(case, RuntimeError("do not persist details")))
        exited = port.work.journal.load(replay=True)
        assert port.claim is None and exited["status"] == "interrupted"
        assert exited["interruption"]["reason"] == (
            "cleanup_unconfirmed" if case == "cleanup" else case if case in errors else "failed")
        assert "do not persist details" not in str(exited)
    record = dict(task_id=req.task_id, parent_attempt_id=req.parent_attempt_id,
                  status="cancelled" if case == "cancelled" else "failed", answer="")
    if case == "wrong_attempt":
        record["parent_attempt_id"] = "unrelated"
    if case == "changed_instruction":
        req.instruction = "A different task."
    if case == "success":
        record["status"] = "completed"
    if case == "published":
        record["answer"] = "Done"
    if case == "receipt":
        record["work_receipt"] = {"schema": "work-receipt/2"}
    storage.save(vars(req), record)
    cfg2, req2 = same_work_request(2, req.parent_attempt_id)
    successor = configure_work(tmp_path, req2, cfg2, None, lambda: False, storage=storage)
    assert successor
    view = work_step(successor, 0)
    if case in {"timeout", "cancelled", "failed", "cleanup"}:
        assert view["revision"] == 2
        history = view["historical_work"]
        assert history["historical_only"] and history["prior_stage"] == "interrupted"
        assert history["unconfirmed_requests"] == 1
        assert history["recovery"] == dict(model="permitted", reads=0, direct=0, unconfirmed=1)
        assert not {"judgments", "refs", "evidence", "results"} & history.keys()
        assert not view.get("prior_calculations")
    else:
        assert view["revision"] == 1 and "historical_work" not in view


@pytest.mark.parametrize("journal_available", [True, False])
def test_runner_records_abnormal_exit_before_failure_and_preserves_original_error(tmp_path, monkeypatch, journal_available):
    from capstone_agent import general_pi_server as server
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_network_policy import NativeNetworkPolicy
    from capstone_agent.pi_delegation import PiTaskRequest

    monkeypatch.setattr(server.os, "geteuid", lambda: 0)
    monkeypatch.setattr(server.os, "chown", lambda *_: None)
    root = tmp_path / "private"
    (root / "receipts").mkdir(parents=True)
    network = NativeNetworkPolicy(apply_rules=lambda _: None)
    network.start()
    runner = server.NativeTaskRunner(root=root, config_root=tmp_path, command=("node", "/opt/pi/dist/cli.js"),
        model="fixture", relay_origin="http://127.0.0.1:8790", network_policy=network, autonomous_work=True)
    request = PiTaskRequest("task", "attempt", "direct", QUERY, (), (), {"engine": "pi"}, 2,
        business_context=BusinessContext.empty("workspace", 0),
        resource_profile={"profile_id": "direct_pi", "revision": "test"}, input={"kind": "text", "text": QUERY})
    def aligned(_request, cfg, *, autonomous):
        assert autonomous
        cfg.update(config())
    def launch(**kwargs):
        workspace = kwargs["workspace"]
        workspace.mkdir(parents=True)
        (workspace.parent / (".inputs-" + workspace.name)).mkdir()
        return ("pi",), {}
    error = TimeoutError("private detail")
    ports = []
    class Process:
        def __init__(self, *_args, **_kwargs):
            self.usage = {}
        def run(self, *_args, work_port, **_kwargs):
            ports.append(work_port)
            work_step(work_port, 0)
            if not journal_available:
                def unavailable(*_args, **_kwargs):
                    raise OSError("offline")
                monkeypatch.setattr(work_port.work.journal, "append", unavailable)
            raise error
        def stop(self):
            pass
    monkeypatch.setattr(server, "_configure_alignment", aligned)
    monkeypatch.setattr(server, "native_pi_launch", launch)
    monkeypatch.setattr(server, "GeneralPiProcess", Process)
    with pytest.raises(TimeoutError) as exc:
        runner(request, lambda: False, lambda _: None)
    assert exc.value is error
    state = ports[0].work.journal.load(replay=True)
    if journal_available:
        assert state["status"] == "interrupted" and state["interruption"]["model"] == "permitted"
    else:
        assert state["status"] == "active" and state["claim"]["permitted"]


def test_measurement_peak_and_state_must_agree_with_first_events():
    from capstone_agent.native_materials import _check_replay
    from capstone_agent.native_series_report import _replay, POLICY

    valid = dict(window_s=10, hop_s=1, windows=21, confirm_windows=3, clear_windows=5,
                 first_candidate_s=12, first_confirmed_s=14, first_clear_s=25, max_at_s=18,
                 final_state="watch", max_amplitude=8, reference=1, confirm_above=3, clear_below=1.5, column=2)
    _check_replay(valid, 20, 600)
    for changes in (dict(max_at_s=11), dict(first_candidate_s=10), dict(first_clear_s=None),
                    dict(max_at_s=10), dict(final_state="baseline")):
        with pytest.raises(ValueError):
            _check_replay(valid | changes, 20, 600)
    body = "\n".join(_replay(dict(replay=valid, band_hz=[0.1, 2]), True, POLICY))
    assert all(fragment in body for fragment in (
        "首次候选 12 s", "首次确认 14 s", "首次解除 25 s", "最大值为 **8**，出现在 18 s", "0.1–2 Hz", "未接入实时流"))
    assert "建议" not in "\n".join(_replay({"replay": None}, True, POLICY))


@pytest.mark.parametrize("thin", [False, True])
def test_aligned_followup_does_not_receive_an_old_answer_from_word_overlap(tmp_path, thin):
    cfg, req = same_work_request(2, "attempt-1")
    cfg["thinInitialContext"] = thin
    if thin:
        cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load"]
    cfg["context"]["messages"] = [
        dict(role="user", message_id="u1", content=QUERY),
        dict(role="assistant", message_id="a1", content=QUERY + " Obsolete computed value 91.87."),
    ]
    requests, _, _ = run_sdk(tmp_path, cfg, [select("agent_runtime_tools", {"history_index": 1}), DONE], task=req)
    assert cfg["workRuntime"]["history"] == "index"
    assert "earlier_record_count" in json.dumps(requests[0]["messages"])
    assert "91.87" not in json.dumps(requests[0]["messages"])
    assert "91.87" in json.dumps(requests[1]["messages"])


def test_reference_binding_requires_one_current_grant_and_no_new_attachment():
    from capstone_agent.native_materials import NativeMaterials, OPEN

    source = dict(id=INPUT_RECORD["resource_id"], version=INPUT_RECORD["version"], sha256=INPUT_RECORD["sha256"])
    product = dict(source=source)
    empty = {"schema": "work-inputs/1", "attached": []}

    def candidates(*, records=(INPUT_RECORD,), products=(product,), tools=("bash", OPEN), inputs=empty, origins=()):
        cfg = dict(resourceReferences=records, resourceOrigins=origins, applicationPolicy=dict(allowed_tools=tools))
        return NativeMaterials(cfg, {t: None for t in tools if t == OPEN}, inputs).referenced(products)

    assert candidates() == [dict(source, variable="CAPSTONE_INPUT_1")]
    assert not candidates(records=[dict(INPUT_RECORD, sha256="f"*64)])
    assert not candidates(records=[INPUT_RECORD, dict(INPUT_RECORD, resource_id="source-2")])
    assert not candidates(products=[product, product])
    assert not candidates(tools=(OPEN,))
    assert not candidates(tools=("bash",))
    assert not candidates(inputs=None)
    assert not candidates(inputs=dict(empty, attached=[source["id"]]))
    assert not candidates(origins=[dict(resource_id=source["id"])])


def test_current_attachments_have_priority_in_the_view_without_rebinding_prior_files(tmp_path):
    cfg, req = same_work_request(2, "attempt-1")
    rows = [dict(INPUT_RECORD, resource_id=f"source-{i}") for i in range(1, 22)]
    req.native_context["work_inputs"] = {"schema": "work-inputs/1", "attached": ["source-21", "source-18"]}
    cfg["applicationPolicy"]["allowed_tools"].append("agent_resource_open")
    cfg.update(resourceReferences=rows, resourceReferencePath=str(tmp_path / "rpc"),
               resourceInputRoot=str(tmp_path / "inputs"))
    port = configure_work(tmp_path, req, cfg, None, lambda: False)
    assert port
    view = work_step(port, 0)
    directory = view["inputs"]["available"]
    assert len(directory) == 16 and view["inputs"]["total"] == len(rows)
    assert [(r["resource_id"], r["attached_here"]) for r in directory[:3]] == [
        ("source-21", True), ("source-18", True), ("source-1", False)]
    assert port.materials.variables["source-1"] == "CAPSTONE_INPUT_1"
    assert port.materials.variables["source-21"] == "CAPSTONE_INPUT_21"
    assert not view["open"] and not view["eligible_refs"] and not port.calls
    assert not port.work.journal.load()["nodes"]


def test_timeout_preserves_only_verified_measurements_and_rejects_late_text(tmp_path, numeric_python, monkeypatch):
    from copy import deepcopy
    from math import sin, pi
    from capstone_agent.native_work import NativeWork, _bound_receipt

    data = ("秒,振幅\n" + "".join(f"{i/40},{sin(2*pi*1.25*i/40)}\n" for i in range(3200))).encode("gbk")
    cfg, first, _, _ = sdk_material(tmp_path, data)
    second = select("agent_series_analyze", dict(time_column=1, columns=[2]), "analysis")
    original = NativeWork.event
    expired = []

    def expire_final_request(self, event, **kw):
        if (event.get("type") == "model_request_pool" and event.get("kind") == "main"
                and event["status"] == "completed" and self.work.journal.load()["model_count"] == 3):
            expired.append(event["request_id"])
            event = dict(event, cancel_reason="timeout", status="cancelled")
        return original(self, event, **kw)

    monkeypatch.setattr(NativeWork, "event", expire_final_request)
    answers = []
    requests, _, state = run_sdk(tmp_path, cfg, [first, second, DONE],
                                 on_checkpoint=lambda answer, events: answers.append(answer))
    body, = answers
    assert len(expired) == 1 and len(requests) == 3
    assert "1.25 Hz" in body and "timed out" in body and "Ready." not in body
    assert state["interruption"]["model"] == "permitted" and state["interruption"]["reason"] == "timeout"
    receipt = delivery_receipt(tmp_path, REQUEST, body)
    assert receipt["outcome"] == receipt["acceptance"]["verdict"] == "limited"
    assert len(state["result"]["references"]) == 1

    for change in ("note", "source", "cause", "marker", "policy", "added_ref"):
        forged = deepcopy(state)
        result = forged["result"]
        if change == "note":
            result["text"] += "\n\nLate message"
        elif change == "source":
            result["text"] = result["text"].replace("1.25 Hz", "2.25 Hz")
        elif change == "cause":
            forged["interruption"]["reason"] = "cancelled"
        elif change == "marker":
            del forged["interruption"]
        elif change == "policy":
            forged["scope"]["product_policy"] = "measurement-delivery/2"
        else:
            key, node = next((k, v) for k, v in forged["nodes"].items() if v.get("tool") == "agent_resource_open")
            result["references"][key] = node["receipt"]["ref"]
        with pytest.raises(ValueError):
            _bound_receipt(forged, REQUEST.task_id, REQUEST.managed_workspace, REQUEST.parent_attempt_id,
                           REQUEST.instruction, result["text"])


def test_timeout_cannot_publish_without_a_product_or_use_a_late_model_permit(tmp_path):
    port = configure_work(tmp_path, REQUEST, config(), None, lambda: False)
    assert port is not None
    claimed = port.exchange(dict(type="work_request", operation="next", seq=1, payload={}))["result"]
    permit(port, 2, claimed)
    previous = port.work.journal.load()
    for kind, reason in (("child", "timeout"), ("main", "cancelled"), ("main", "closed")):
        port.event(dict(type="model_request_pool", kind=kind, status="cancelled",
                        request_id="request-2", cancel_reason=reason))
        assert port.timeout_dispatch is None
    port.event(dict(type="model_request_pool", kind="main", status="cancelling",
                    request_id="request-2", cancel_reason="timeout"))
    assert port.timeout_dispatch == "request-2"
    assert port.finish_timeout() is None
    with pytest.raises(ValueError, match="permit has timed out"):
        port.finish("Late answer")
    with pytest.raises(ValueError, match="permit has timed out"):
        port.exchange(dict(type="work_request", operation="choose", seq=3,
                           payload=dict(request=claimed["request"], calls=[], proposal={})))
    assert port.work.journal.load() == previous
    port.interrupt(RuntimeError("General Pi did not complete"))
    state = port.work.journal.load(replay=True)
    assert state["status"] == "interrupted" and state["result"] is None
    assert state["interruption"]["reason"] == "timeout"


@pytest.mark.parametrize("other,opposed", [(0.00393, False), (-0.00393, True), (0., False)])
def test_measurement_fit_comparison_discloses_method_spread_without_claiming_a_cause(other, opposed):
    from capstone_agent.native_series_report import _fits, TIMEOUT_POLICY
    record: dict[str, Any] = dict(signals=[dict(column=2, label="sensor")], modes=dict(
        prony=dict(frequency_hz=.599, damping_ratio=.05335),
        matrix_pencil=dict(frequency_hz=.586, damping_ratio=other)))
    cn = "\n".join(_fits(record, True))
    en = "\n".join(_fits(record, False))
    assert "0.013 Hz" in cn and f"{100 * abs(.05335 - other):.6g} 个百分点" in cn
    assert ("符号相反" in cn) == opposed and ("opposite signs" in en) == opposed
    assert "风险等级" in cn and "risk level" in en
    assert "百分点" not in "\n".join(_fits(record, True, policy=TIMEOUT_POLICY))
    record["modes"]["prony"] = None
    assert "百分点" not in "\n".join(_fits(record, True))

def test_measurement_interpretation_cannot_be_formed_from_formatting_debris():
    from capstone_agent.native_series_report import _commentary

    for text in ("---", "——", " * * * ", "…", "_ _ _", "### 标题\n\n---", "1. ---\n2. ***"):
        assert _commentary(text) == ""
    assert _commentary("建议复核趋势。\n\n---\n\n---\n\n98 Hz") == "建议复核趋势。"
    assert _commentary("Recheck the trend.\n---\n保留有效说明。") == "Recheck the trend.\n保留有效说明。"
    assert _commentary("---", policy="measurement-delivery/8") == "---"


@pytest.mark.parametrize("case", ["offline", "no_tools", "revoked", "unbound", "revision_changed",
                                  "instance_changed", "inventory", "wrong_profile", "admitted"])
def test_gateway_knowledge_needs_matching_publication_and_final_grant(tmp_path, monkeypatch, case):
    from capstone_agent import general_pi_server as server

    calls = []
    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace())
    catalog = cfg["dataGateway"]["catalog"]
    catalog["instance"] = {"instance_id": "i"}
    binding = {"connection_id": "c", "instance_id": "i", "catalog_revision": catalog["revision"]}
    if case == "offline":
        gateway = None
    if case == "no_tools":
        catalog["tools"] = {}
    if case == "revoked":
        cfg["applicationPolicy"]["allowed_tools"].remove(READ)
    if case == "unbound":
        binding["catalog_revision"] = None
    if case == "revision_changed":
        catalog["revision"] = "c" * 64
    if case == "instance_changed":
        catalog["instance"]["instance_id"] = "other"
    cfg["inventoryOnly"] = case == "inventory"

    def profile(client, instance_id):
        calls.append(("profile", instance_id))
        return {"instance_id": "other" if case == "wrong_profile" else "i",
                "catalog_revision": "business-v1", "source_instance": "source"}

    def prior(root, ws, frozen, query, **scope):
        calls.append(("memory", scope))
        return "known", server._EMPTY_ALIGNMENT_SNAPSHOT, None

    monkeypatch.setattr(server, "_read_gateway_instance_profile_sync", profile)
    monkeypatch.setattr(server, "_alignment_prior", prior)
    runner = object.__new__(server.NativeTaskRunner)
    runner._lock = threading.Lock()
    runner.root, runner.autonomous_work = tmp_path, False
    req = SimpleNamespace(**vars(REQUEST), native_context={})
    assert runner._prepare_gateway_knowledge(req, cfg, binding, gateway, None, SimpleNamespace(mark=lambda _: None)) is None
    if case == "admitted":
        assert calls == [("profile", "i"), ("memory", {"catalog_revision": "a" * 64,
                         "data_catalog_revision": "business-v1", "source_instance": "source"})]
        assert "known" in cfg["gatewayKnowledge"]["prior"]
    else:
        assert "gatewayKnowledge" not in cfg
        assert calls == ([("profile", "i")] if case == "wrong_profile" else [])
        assert not getattr(runner, "_instance_profile_cache", {})


@pytest.mark.parametrize("route", ["answer", "direct", "memory", "miss", "failure"])
def test_silent_work_defers_instance_knowledge_until_authorized_use(tmp_path, monkeypatch, route):
    from capstone_agent import general_pi_server as server

    calls, provider_calls = [], []
    async def read(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"value": arguments["key"]}}}

    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=read))
    cfg["dataGateway"].update(onDemandTools=True, silentDiscovery=True)
    cfg["applicationPolicy"]["allowed_tools"] += ["agent_runtime_tools", "agent_tool_load", "agent_tool_search"]
    cfg["thinInitialContext"] = True
    req = SimpleNamespace(**vars(REQUEST), native_context={"work_mode": "aligned"})
    runner = object.__new__(server.NativeTaskRunner)
    runner._lock = threading.Lock()
    runner.root, runner.autonomous_work = tmp_path, True
    binding = {"connection_id": "c", "instance_id": "i", "catalog_revision": cfg["dataGateway"]["catalog"]["revision"]}
    phases = []
    def profile(client, instance_id):
        assert instance_id == binding["instance_id"]
        calls.append(("profile", len(provider_calls)))
        return None
    def prior(root, ws, frozen, query, **scope):
        calls.append((frozen, ws, scope))
        if route == "failure":
            raise RuntimeError("private failure detail")
        if route == "miss":
            return "", server._EMPTY_ALIGNMENT_SNAPSHOT, None
        return "PRIOR-MARKER", {"nodes": [{"id": "n", "kind": "object", "label": "alpine station"}]}, None

    monkeypatch.setattr(server, "_read_gateway_instance_profile_sync", profile)
    monkeypatch.setattr(server, "_alignment_prior", prior)
    loader = runner._prepare_gateway_knowledge(req, cfg, binding, gateway, None, SimpleNamespace(mark=phases.append))
    server._configure_alignment(req, cfg, autonomous=True)
    assert callable(loader) and calls == [] and phases == []
    selections = [select("agent_tool_load", {"names": [READ]}, "load"), select(READ, {"key": "public"}, "get")]
    if route == "answer":
        selections = []
    if route == "memory":
        selections.insert(0, select("agent_workspace_memory", {"operation": "search", "query": "alpine"}, "lookup"))
    requests, _, _ = run_sdk(tmp_path, cfg, selections + [DONE], gateway, task=req, load_knowledge=loader,
                              on_request=lambda _: provider_calls.append(1))
    messages = [json.dumps(item["messages"]) for item in requests]
    assert len(messages) == len(selections) + 1
    assert "PRIOR-MARKER" not in messages[0] and "alpine station" not in messages[0]
    assert "private failure detail" not in str(requests)
    if route == "answer":
        assert calls == [] and phases == []
    else:
        assert calls == [("profile", 1), ({"connection_id": "c", "instance_id": "i"}, req.managed_workspace,
                                        {"catalog_revision": binding["catalog_revision"], "source_instance": None})]
        assert phases == ["gateway_profile_started", "gateway_profile_finished", "gateway_knowledge_finished"]
        assert messages[-1].count("PRIOR-MARKER") == int(route in {"memory", "direct"})
        if route == "memory":
            assert "alpine station" in messages[1]


def test_pinned_answer_only_answer_and_hostile_call_have_no_execution(tmp_path, monkeypatch):
    from capstone_agent import general_pi_server as server
    from capstone_agent.business_context import BusinessContext
    from capstone_agent.native_task_context import native_context_for
    from capstone_agent.pi_delegation import PiTaskRequest

    class Captured(Exception):
        pass
    captured = []
    def launch(**kwargs):
        captured.append(kwargs["sdk_config"])
        raise Captured()
    def forbidden(*args, **kwargs):
        pytest.fail("answer-only must not prepare tools, guidance, skills, memory or the gateway")
    text = "Explain the last sentence in this conversation."
    monkeypatch.setattr(server, "native_pi_launch", launch)
    monkeypatch.setattr(server.os, "geteuid", lambda: 0)
    monkeypatch.setattr(server, "_alignment_prior", forbidden)
    monkeypatch.setattr(server.NativeTaskRunner, "_configure_guides", forbidden)
    monkeypatch.setenv("CAPSTONE_THIN_INITIAL_CONTEXT", "1")
    root = tmp_path / "private"
    (root / "receipts").mkdir(parents=True)
    runner = server.NativeTaskRunner(root=root, config_root=tmp_path, command=("node", str(SDK)),
        model="fixture", relay_origin="http://127.0.0.1:8790", experimental_llm_pool=True, autonomous_work=True)
    runner.gateway = SimpleNamespace(publication=forbidden, bind=forbidden, revoke=forbidden)
    runner.resources = SimpleNamespace(task_config=forbidden)
    runner.network_policy = SimpleNamespace(state=lambda: {"enforced": True, "external_access": True})
    user_input = {"kind": "text", "text": text}
    claim = SimpleNamespace(submission={"work_mode": "answer_only", "input": user_input})
    native = native_context_for(claim, {"application_profile": {"profile_id": "general-chat"}})
    request = PiTaskRequest("test-answer", "answer-attempt", "direct", text, (), (), {"engine": "pi"}, 30,
        business_context=BusinessContext.empty("workspace", 0),
        resource_profile={"profile_id": "direct_pi", "revision": "test"}, input=user_input, native_context=native)
    with pytest.raises(Captured):
        runner(request, lambda: False, lambda _: None)
    cfg, = captured
    assert cfg["answerOnly"] and cfg["applicationPolicy"]["allowed_tools"] == []
    assert cfg["applicationPolicy"]["external_lookup_enabled"] is False
    assert not cfg["contextFiles"] and not cfg["mcp"]
    assert not {"gatewayKnowledge", "researchRuntime", "workRuntime", "modelRequestPool", "dataGateway"} & cfg.keys()
    cfg["context"]["messages"] = [{"role": "assistant", "content": "earlier-fixture"}]
    requests, events, _ = run_sdk(tmp_path, cfg, [DONE])
    assert len(requests) == 1 and not requests[0].get("tools")
    messages = str(requests[0]["messages"])
    assert text in messages and "earlier-fixture" in messages and "agent_tool_load" not in messages
    assert not any(e.get("type") == "tool_execution_start" for e in events)
    marker = tmp_path / "widened"
    hostile = select("bash", {"command": "touch " + str(marker)}, "ungranted")
    attempt = tmp_path / "hostile"
    attempt.mkdir()
    sent = []
    try:
        run_sdk(attempt, cfg, [hostile, DONE], on_request=sent.append)
    except (ValueError, RuntimeError):
        pass  # Rejection after the first provider reply is allowed.
    assert len(sent) == 1 and not sent[0].get("tools")
    assert not marker.exists()


def test_denoise_gateway_value_strips_recent_attempts_and_keeps_count():
    from capstone_agent.native_work import _denoise_gateway_value

    raw = {
        "status": "partial",
        "data": {
            "job_id": "j1",
            "state": "running",
            "completed_shards": 79,
            "total_shards": 120,
            "recent_attempts": [{"id": f"a{i}", "shard": i} for i in range(20)],
            "attempts_truncated": True,
        },
        "provenance": {"request_id": "req-1", "service_bus_calls": {"attempt_count": 20}},
    }
    cleaned = _denoise_gateway_value(raw)
    assert "recent_attempts" not in cleaned["data"]
    assert "attempts_truncated" not in cleaned["data"]
    assert cleaned["data"]["recent_attempts_count"] == 20
    assert cleaned["data"]["completed_shards"] == 79
    assert "service_bus_calls" not in cleaned["provenance"]


def test_selected_gateway_observation_summary_preserves_admitted_calls_shape():
    from capstone_agent.general_pi_server import _summarize_historical_gateway_observation

    job_raw = json.dumps({
        "structuredContent": {
            "status": "partial",
            "data": {"job_id": "job-99", "state": "running", "completed_shards": 40, "total_shards": 120, "point_count": 14400},
        }
    })
    assert _summarize_historical_gateway_observation(job_raw) == {
        "status": "partial", "state": "running", "job_id": "job-99",
        "completed_shards": 40, "total_shards": 120, "point_count": 14400,
    }
    empty_raw = json.dumps({"structuredContent": {"status": "ok", "data": {"rows": []}}})
    assert _summarize_historical_gateway_observation(empty_raw) == {"status": "ok", "empty_rows": True}
    rows_raw = json.dumps({"structuredContent": {"status": "ok", "data": {"rows": [{"ID": "1"}, {"ID": "2"}]}}})
    assert _summarize_historical_gateway_observation(rows_raw) == {"status": "ok", "rows_count": 2}


def test_structured_answer_view_instruction_kept_for_work_mode_and_renders(tmp_path):
    from capstone_agent.answer_layout import STRUCTURED_ANSWER_VIEW_INSTRUCTION, reader_payload
    from capstone_agent.native_work import _enforce_commit_gate

    cfg = config()
    cfg.update(thinInitialContext=True, contextFiles=[
        {"path": "answer-format", "content": STRUCTURED_ANSWER_VIEW_INSTRUCTION},
    ])
    requests, _, _ = run_sdk(tmp_path, cfg, [DONE])
    assert "capstone-answer-view/1" in json.dumps(requests[0], ensure_ascii=False)

    view_json = json.dumps({
        "schema": "capstone-answer-view/1",
        "verdict": "已完成两项指标核对。",
        "metrics": [
            {"label": "总发电均值", "value": "14,047.94 MW", "note": "全月 43,200 点", "primary": True},
        ],
        "limits": ["示例限制说明。"],
    }, ensure_ascii=False)
    _enforce_commit_gate({"nodes": {}, "recent": [], "unresolved": [], "revision": 1, "scope": {}}, view_json, "formal-and-core/1")
    projected = reader_payload({"answer": view_json}, terminal=True)
    assert projected["answer_view"]["schema"] == "capstone-answer-view/1"
    assert projected["answer_core_summary"]
    assert "| 总发电均值 |" in projected["answer"] or "总发电均值" in projected["answer"]


def test_review_and_finish_graph_accept_answer_view_and_enforce_material_notice(tmp_path):
    from capstone_agent.answer_layout import reader_payload
    from capstone_agent.native_work import NativeWork

    class _Journal:
        def __init__(self, state):
            self._state = state
        def load(self):
            return self._state

    class _Work:
        def __init__(self, state):
            self.journal = _Journal(state)
            self.delivered = None
        def deliver(self, answer):
            self.delivered = answer
            self.journal._state = {**self.journal._state, "result": answer}

    view_json = json.dumps({
        "schema": "capstone-answer-view/1",
        "verdict": "两项指标核对完成。",
        "metrics": [{"label": "指标甲", "value": "123 MW", "note": "合成样例", "primary": True}],
        "limits": ["仅合成验证。"],
    }, ensure_ascii=False)

    # 1. Ordinary graph finish preserves canonical capstone-answer-view/1 JSON
    # and renders answer_view + answer_core_summary downstream.
    port = NativeWork.__new__(NativeWork)
    port.sequence = 0
    port.last_reply = None
    port.last_hash = None
    port.timeout_dispatch = None
    port.activate_research = None
    port.verify_graph_delivery = lambda d: None
    port.calls = {"call-finish-1": {"tool": "agent_research_finish"}}
    port.claim = None
    port.terminal = None
    port._knowledge_loader = None
    port.input = "合成研究指令"
    port.work = _Work({
        "revision": 1,
        "nodes": {
            "f1": {
                "kind": "external", "tool": "agent_research_finish", "status": "ok",
                "revision": 1, "receipt": {"ref": "call-finish-1", "outline": {}},
                "scope": {},
            }
        },
    })
    review = port.exchange({
        "type": "work_request", "seq": 1, "operation": "review_graph_answer",
        "payload": {"id": "call-finish-1", "summary": view_json},
    })["result"]
    assert review["accepted"] is True
    assert json.loads(review["summary"])["schema"] == "capstone-answer-view/1"
    port.calls = {}
    final_text = port.finish_graph({"summary": review["summary"], "outcome": "success"}, "call-finish-1")
    projected = reader_payload({"answer": final_text}, terminal=True)
    assert projected["answer_view"]["schema"] == "capstone-answer-view/1"
    assert projected["answer_core_summary"]

    # 2. Unprocessed agent_resource_open preview forces bind_report limited
    # coverage notice (satisfying WorkTrace.tla Material(e) invariant).
    port.work = _Work({
        "revision": 1,
        "nodes": {
            "p1": {
                "kind": "read", "tool": "agent_resource_open", "status": "ok",
                "revision": 1, "author": "model", "scope": {},
                "receipt": {"ref": "open-1", "outline": {
                    "material": {"id": "res_1", "version": 1, "sha256": "a" * 64, "coverage": "preview", "bytes": 4096},
                }},
            },
            "f1": {
                "kind": "external", "tool": "agent_research_finish", "status": "ok",
                "revision": 1, "receipt": {"ref": "call-finish-1", "outline": {}},
                "scope": {},
            },
        },
    })
    limited_text = port.finish_graph({"summary": "声称已完成全部计算", "outcome": "success"}, "call-finish-1")
    assert "4096" in limited_text
    assert port.work.delivered["outcome"] == "limited"
    assert "p1" in port.work.delivered["limits"]


def test_capstone_work_record_with_deliver_and_async_gateway_together(tmp_path):
    from copy import deepcopy

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok", "data": {"state": "succeeded"}}}

    fetch_tool = "data_gateway_fetch_national_measurements"
    cfg = config()
    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    tool_schema = {
        "name": "fetch_national_measurements",
        "annotations": {"readOnlyHint": False, "idempotentHint": False, "destructiveHint": False},
        "inputSchema": {"type": "object", "properties": {"job_id": {"type": "string"}}, "additionalProperties": True},
    }
    gateway.catalog["tools"][fetch_tool] = tool_schema
    gateway.catalog["tool_hashes"][fetch_tool] = "3" * 64
    bound = gateway._tasks[REQUEST.task_id]
    bound["catalog"]["tools"][fetch_tool] = deepcopy(tool_schema)
    bound["catalog"]["tool_hashes"][fetch_tool] = "3" * 64
    bound["allowed_tools"] = bound["allowed_tools"] | {fetch_tool}
    cfg["dataGateway"]["catalog"] = gateway.catalog
    cfg["applicationPolicy"]["allowed_tools"].append(fetch_tool)

    # 1. agent_work alongside non-idempotent admitted gateway tool must succeed.
    step1 = with_record(
        select("agent_work", {"decision": "继续拉取失败分片", "questions": [{"id": "q1", "text": "是否完成"}]}, "w1"),
        {"decision": "继续拉取失败分片"},
    )
    step1["tool_calls"].append({**select(fetch_tool, {"job_id": "j1"}, "fetch1")["tool_calls"][0], "index": 1})
    # Remove duplicate record inside step1 so pure proposal+calls path is exercised directly.
    step1["content"] = ""
    # 2. <capstone-work> line before agent_work(deliver=...) must NOT reject delivery.
    step2 = {
        "content": '<capstone-work>{"decision":"交付核验结果"}</capstone-work>',
        "tool_calls": [{
            "index": 0, "id": "del1", "type": "function",
            "function": {"name": "agent_work", "arguments": json.dumps({
                "deliver": "Ready.",
                "basis": ["t1_0"],
                "findings": [{"text": "已核实完成。", "refs": ["t1_0"], "answers": ["q1"]}],
            })},
        }],
    }
    requests, _, state = run_sdk(tmp_path, cfg, [step1, step2], gateway)
    assert state["result"]["outcome"] == "complete"
    assert state["result"]["text"] == "Ready."
    assert "repair" not in [work_view(r)["reason"] for r in requests]


def test_nested_findings_ajv_diagnostic_explains_schema_without_root_noise(tmp_path):
    bad = {"findings": ["not-an-object-private-Z99"]}
    requests, _, _ = run_sdk(tmp_path, config(), [
        select("read", {"path": "input.txt"}, "source"),
        select("agent_work", bad, "bad_findings"),
        DONE,
    ])
    repair = work_view(requests[2])
    assert repair["reason"] == "repair"
    diag = repair["diagnostic"]
    assert "findings[]" in diag
    assert "not-an-object-private-Z99" not in diag
    assert "Disallowed key(s)" not in diag
    assert "Allowed keys right now" not in diag


def test_failed_gateway_preview_truncated_surfaces_job_progress(tmp_path):
    poll_tool = "data_gateway_get_national_measurement_query"
    cfg = config()

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "error"}}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    port.gateway_names.add(poll_tool)
    truncated_line = json.dumps({
        "preview_truncated": True,
        "full_result": {"path": "/tmp/secret-path.json", "sha256": "0" * 64},
        "instruction": "Read full_result",
        "status": "error",
    })
    progress_line = json.dumps({
        "observation_ref": "poll1",
        "job_progress": {"job_id": "job-54", "state": "paused", "completed_shards": 54, "total_shards": 120},
    })
    source_body = {
        "status": "error",
        "data": {"job_id": "job-54", "state": "paused", "completed_shards": 54, "total_shards": 120},
        "gaps": [{"reason": "measurement_coverage_unverified", "scope": {"detail": "partial shards"}}],
    }
    captured = {}

    class FakeWork:
        def observe(self, call_id, **kwargs):
            captured["call_id"] = call_id
            captured.update(kwargs)
            return True

        def snapshot(self):
            return {"seq": 1}

    port.work = FakeWork()
    port.calls = {"poll1": {"id": "t1_0", "tool": poll_tool}}
    port.event({
        "type": "tool_execution_end",
        "toolName": poll_tool,
        "toolCallId": "poll1",
        "isError": True,
        "result": {
            "isError": True,
            "content": [{"type": "text", "text": truncated_line}, {"type": "text", "text": progress_line}],
            "structuredContent": source_body,
        },
    }, preview=[truncated_line, progress_line])
    assert captured["call_id"] == "poll1"
    outline = captured["outline"]
    assert outline["job_progress"]["completed_shards"] == 54
    assert outline["job_progress"]["state"] == "paused"
    assert "full_result" not in outline["result_excerpt"]
    assert "completed_shards" in outline["result_excerpt"] or "job_progress" in outline["result_excerpt"]
    assert "measurement_coverage_unverified" in outline["gaps_excerpt"]


def test_agent_tool_search_start_activates_gateway_knowledge(tmp_path):
    cfg = config()

    async def upstream(name, arguments, catalog):
        return {"structuredContent": {"status": "ok"}}

    gateway = gateway_config(cfg, SimpleNamespace(call=upstream))
    cfg["dataGateway"]["silentDiscovery"] = True
    port = configure_work(tmp_path, REQUEST, cfg, gateway, lambda: False)
    assert port is not None
    port.gateway_names.add("data_gateway_search")
    port._gateway_activated = False
    port.event({"type": "tool_execution_start", "toolCallId": "s1", "toolName": "agent_tool_search", "args": {"query": "metrics"}})
    assert port._gateway_activated is True
