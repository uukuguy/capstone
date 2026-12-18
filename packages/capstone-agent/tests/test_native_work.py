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


def run_sdk(root, cfg, responses, gateway=None, *, poll=None):
    assert SDK.is_file(), "Run make install-pi first"
    node = shutil.which("node")
    assert node
    events, requests, failures = [], [], []
    class Observer:
        def __call__(self, event):
            events.append(event)

        def poll_instructions(self):
            return poll() if poll else []
    port = configure_work(root, REQUEST, cfg, gateway, lambda: False)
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
                        receipt = asyncio.run(gateway.resolve_contracts(REQUEST.task_id, body["names"]))
                    elif body.get("operation") == "validate_batch":
                        receipt = gateway.validate_batch(REQUEST.task_id, body["calls"])
                    else:
                        receipt = asyncio.run(gateway.call(REQUEST.task_id, body))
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
            workspace = root / "task"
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
    assert answer == "Ready."
    state = port.work.journal.load()
    assert state["status"] == "done"
    assert state["model_count"] == len(requests) == len(responses)
    assert all(e["type"] != "work_request" for e in events)
    return requests, events, state


def test_pinned_sdk_replaces_transcript_with_admitted_observations(tmp_path):
    requests, events, state = run_sdk(tmp_path, config(), [select("read", {"path": "input.txt"}), DONE])
    assert "agent_work" in [row["function"]["name"] for row in requests[0]["tools"]]
    turn = requests[1]["messages"]
    assert all(m["role"] in {"user", "developer", "system"} for m in turn)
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
                                              "version": 0, "status": "open"}]})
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
    port.exchange(dict(original, operation="choose", payload=proposal, seq=2))
    call, = port.exchange(dict(original, seq=3))["result"]["calls"]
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


def _prior(root):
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
    port = configure_work(root, req, cfg, None, lambda: False, storage=storage)
    assert port
    choice = port.work.claim()
    port.work.decide(choice["request"], {"changes": [
        {"id": "verify", "version": 0, "kind": "question", "text": "Verify the original unit", "status": "open"}]},
        external=[{"id": "actual", "tool": "read", "request": "call-original", "fingerprint": "abc"}])
    port.work.observe("call-original", status="ok", summary="prior secret observation", ref="call-original")
    port.work.deliver({"text": "Waiting on a decision", "outcome": "needs_input", "limits": ["verify"]})
    storage.save(original, {"status": "completed"})
    cfg = config()
    cfg["context"].update(business_context={"workspace_id": "new-thread"}, task_handoff_selected=True,
                           selected_task_source={"thread_id": "source-thread", "attempt_id": previous})
    return storage, port.work.journal.load(), cfg, SimpleNamespace(**vars(REQUEST), native_context=policy)


def test_selected_work_follows_its_owner_across_threads_without_transferring_evidence(tmp_path):
    from capstone_agent.general_pi_storage import GeneralPiStorage
    _, original, cfg, request = _prior(tmp_path)
    reopened = GeneralPiStorage(tmp_path / "receipts")
    port = configure_work(tmp_path, request, cfg, None, lambda: False, storage=reopened)
    assert port
    view = port.exchange({"type": "work_request", "operation": "next", "seq": 1, "payload": {}})["result"]["view"]
    assert view["reason"] == "handoff" and view["revision"] == 2
    assert view["historical_work"]["judgments"]["verify"]["text"] == "Verify the original unit"
    assert not view["observations"] and not view["eligible_refs"] and not view["index"]
    assert "prior secret observation" not in json.dumps(view)
    assert original["work_id"] == port.work.journal.load()["work_id"]
    assert port.work.journal.load()["binding"]["session"] == "new-thread"
    assert not cfg["context"]["messages"]


@pytest.mark.parametrize("change", ["no_selection", "other_workspace", "other_source", "permission", "revision",
                                   "expired", "bad_event"])
def test_no_transfer_on_missing_grant_or_changed_source(tmp_path, change):
    import os
    storage, state, cfg, req = _prior(tmp_path)
    task = state["binding"]["lease"]
    folder = storage.root / "work" / task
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


@pytest.mark.parametrize("old", [select("read", {"path": "input.txt"}), {"content": "<capstone-answer>Old.</capstone-answer>"}])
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
    assert key not in later["observations"]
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
    assert READ not in menu and READ in menu["agent_work"]["description"]
    assert '"required":["key"]' in menu["agent_work"]["description"]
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
    assert work_view(requests[3])["reason"] == "repair"
    assert list(state["nodes"]) == ["a"]


def test_progressive_publication_resolves_only_model_selected_read(tmp_path):
    calls, resolved = [], []

    async def upstream(name, arguments, catalog):
        calls.append((name, arguments["key"]))
        return {"structuredContent": {"status": "ok", "next": "observed"}}

    cfg = config()
    gateway_config(cfg, None)
    catalog = cfg["dataGateway"]["catalog"]
    exact = catalog["tools"][READ]
    exact.update(name="lookup", progressive={"tool_key": "entry", "tool_contract_revision": "r1"})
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
    requests, _, state = run_sdk(tmp_path, cfg, [load, plan, DONE], gateway)
    menus = [next(row["function"]["description"] for row in req["tools"]
                  if row["function"]["name"] == "agent_work") for req in requests]
    assert READ not in menus[0] and READ in menus[1]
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
