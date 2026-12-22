import copy
import json
import threading
import time
from dataclasses import FrozenInstanceError
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import pytest

from capstone_agent.pi_delegation import HttpGeneralPiExecutor, PiTaskRequest, PiTaskResult
from capstone_agent.request_intent import NodeControl


@pytest.mark.parametrize('expected', [b'abcdef', b'abcdefg', b'abcde', b'abcdef'[::-1]])
def test_copy_artifact_checks_length_and_digest(monkeypatch, expected):
    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            return self

        def raise_for_status(self):
            pass

        async def aiter_bytes(self, *, chunk_size):
            yield b'abc'
            yield b'def'

    monkeypatch.setattr('capstone_agent.pi_delegation.httpx.AsyncClient', lambda **_: Stream())
    executor = HttpGeneralPiExecutor.__new__(HttpGeneralPiExecutor)
    executor._origin = 'http://127.0.0.1'
    executor._headers = {}
    destination = BytesIO()
    args = dict(expected_sha256=sha256(expected).hexdigest(), expected_size=len(expected))
    if expected == b'abcdef':
        executor.copy_artifact('task', 'file', destination, **args)
        assert destination.getvalue() == expected
    else:
        with pytest.raises(OSError, match='identity changed|accepted byte count'):
            executor.copy_artifact('task', 'file', destination, **args)


def request_document(entrypoint="delegated"):
    return {"schema": "capstone-pi-task/1", "task_id": "task-1", "parent_attempt_id": "attempt-1",
            "entrypoint": entrypoint, "instruction": "Explain this text.", "messages": [],
            "dependency_results": [], "executor_identity": {"engine": "pi", "config_revision": "v1"},
            "timeout_seconds": 2}


def result_document(request):
    return {"schema": "capstone-pi-task-result/1", "task_id": request.task_id,
            "parent_attempt_id": request.parent_attempt_id, "executor_identity": dict(request.executor_identity),
            "status": "completed", "answer": "Done.", "sources": [], "artifacts": [], "usage": {"tokens": 1}}


def test_documents_are_defensive_and_immutable():
    document = request_document()
    request = PiTaskRequest.from_document(document)
    document["executor_identity"]["engine"] = "other"
    request.to_document()["executor_identity"]["engine"] = "other"
    assert request.executor_identity["engine"] == "pi"
    with pytest.raises(TypeError):
        request.executor_identity["engine"] = "other"
    with pytest.raises(FrozenInstanceError):
        request.task_id = "other"
    result = PiTaskResult.from_document(result_document(request), request)
    result.to_document()["usage"]["tokens"] = 99
    assert result.usage["tokens"] == 1


def v2_document(kind='text'):
    from capstone_agent.business_context import BusinessContext
    document = request_document()
    document.update(schema='capstone-pi-task/2', business_context=BusinessContext.empty('thread1', 12).to_document(),
                    resource_profile={'profile_id': 'general', 'revision': 'sha256:' + 'b' * 64},
                    input={'kind': kind, 'text': document['instruction']})
    if kind == 'skill_invocation':
        document['input'].update(skill_id='explain', skill_version='v1')
    return document


def test_legacy_positional_constructor_preserves_exact_v1_document():
    document = request_document()
    request = PiTaskRequest(*(document[field] for field in
        ('task_id', 'parent_attempt_id', 'entrypoint', 'instruction', 'messages',
         'dependency_results', 'executor_identity', 'timeout_seconds')))
    assert request.to_document() == document


@pytest.mark.parametrize('kind', ['text', 'skill_invocation'])
def test_v2_round_trip_freezes_context_profile_and_typed_input(kind):
    document = v2_document(kind)
    original = copy.deepcopy(document)
    request = PiTaskRequest.from_document(document)
    document['resource_profile']['revision'] = 'changed'
    request.to_document()['input']['text'] = 'changed'
    assert request.to_document() == original
    assert request.business_context.to_document() == original['business_context']
    with pytest.raises(TypeError):
        request.resource_profile['revision'] = 'changed'
    constructed = PiTaskRequest(**{k: v for k, v in original.items() if k != 'schema'})
    assert constructed.to_document() == original
    assert PiTaskResult.from_document(result_document(request), request).status == 'completed'


@pytest.mark.parametrize('field', ['business_context', 'resource_profile', 'input'])
def test_v2_rejects_partial_fields_and_v1_downgrade(field):
    document = v2_document()
    document.pop(field)
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)
    with pytest.raises(ValueError):
        PiTaskRequest(**{k: v for k, v in document.items() if k != 'schema'})
    document = v2_document()
    document['schema'] = 'capstone-pi-task/1'
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)


@pytest.mark.parametrize('mutation', [
    lambda d: d['input'].update(text='different'),
    lambda d: d['input'].update(kind='shell'),
    lambda d: d['input'].update(skill_id='not-typed'),
    lambda d: d['input'].update(token='secret'),
    lambda d: d['input'].update(kind='skill_invocation'),
    lambda d: d['resource_profile'].update(revision=''),
    lambda d: d['resource_profile'].update(extra='private'),
    lambda d: d['resource_profile'].update(profile_id='x' * 257),
    lambda d: d['business_context'].update(snapshot_id='sha256:' + '0' * 64),
    lambda d: d['executor_identity'].update(model_revision='private'),
    lambda d: d.update(extra=True),
])
def test_v2_rejects_invalid_inputs_and_retains_generic_protected_fields(mutation):
    document = v2_document()
    mutation(document)
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)


@pytest.fixture
def small_control_capacity():
    from capstone_agent.application_capacity import initialize_capacity
    initialize_capacity({'control_document_bytes': 262144})
    yield
    initialize_capacity()


def test_v2_enforces_total_envelope_bounds_and_rejects_forged_result_evidence(small_control_capacity):
    document = v2_document()
    document['executor_identity'].update({f'field{i}': 'x' * 65536 for i in range(4)})
    with pytest.raises(ValueError, match='byte bounds'):
        PiTaskRequest.from_document(document)
    request = PiTaskRequest.from_document(v2_document())
    result = result_document(request)
    result['usage']['evidence_refs'] = ['forged']
    with pytest.raises(ValueError, match='protected'):
        PiTaskResult.from_document(result, request)


def test_v2_combined_envelope_budget_includes_input_and_context(small_control_capacity):
    document = v2_document()
    document['instruction'] = 'x' * 65536
    document['input']['text'] = document['instruction']
    document['executor_identity'].update({f'field{i}': 'x' * 45000 for i in range(3)})
    # Each part and the v1 request fit, but their v2 combination does not.
    legacy = {k: v for k, v in document.items() if k not in {'business_context', 'resource_profile', 'input'}}
    legacy['schema'] = 'capstone-pi-task/1'
    PiTaskRequest.from_document(legacy)
    with pytest.raises(ValueError, match='byte bounds'):
        PiTaskRequest.from_document(document)


@pytest.mark.parametrize("field,value", [("extra", 1), ("timeout_seconds", 0), ("timeout_seconds", float("nan")),
    ("timeout_seconds", True), ("timeout_seconds", float("inf")), ("instruction", "x" * 262145),
    ("entrypoint", "shell"), ("executor_identity", {}), ("dependency_results", [{"evidence_refs": []}])])
def test_request_rejects_invalid_fields(field, value):
    document = request_document()
    document[field] = value
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)


def test_history_uses_conversation_contract_and_unique_ids():
    document = request_document()
    message = {"message_id": "m", "role": "user", "content": "hello", "turn_id": "t",
               "attempt_id": "a", "model_context_id": "c", "status": "completed"}
    document["messages"] = [message]
    assert PiTaskRequest.from_document(document).messages[0]["content"] == "hello"
    document["messages"].append(copy.deepcopy(message))
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)
    document["messages"] = [{"role": "system", "content": "secret"}]
    with pytest.raises(ValueError):
        PiTaskRequest.from_document(document)


@pytest.mark.parametrize("field,value", [("task_id", "other"), ("parent_attempt_id", "other"),
    ("executor_identity", {"engine": "other"}), ("status", "running"), ("usage", {"tokens": float("inf")}),
    ("extra", 1), ("sources", [{"source_id": "s", "task_id": "other", "parent_attempt_id": "attempt-1", "kind": "web", "metadata": {}}])])
def test_result_is_bound_to_host_request(field, value):
    request = PiTaskRequest.from_document(request_document())
    document = result_document(request)
    document[field] = value
    with pytest.raises(ValueError):
        PiTaskResult.from_document(document, request)


def test_sources_and_artifacts_require_unique_host_identity():
    request = PiTaskRequest.from_document(request_document())
    document = result_document(request)
    source = {"source_id": "s", "task_id": request.task_id, "parent_attempt_id": request.parent_attempt_id,
              "kind": "web", "metadata": {"url": "https://example.org"}}
    document["sources"] = [source]
    assert PiTaskResult.from_document(document, request).sources[0]["source_id"] == "s"
    document["sources"].append(copy.deepcopy(source))
    with pytest.raises(ValueError):
        PiTaskResult.from_document(document, request)
    document["sources"] = []
    document["artifacts"] = [{"artifact_id": "f", "task_id": request.task_id,
        "parent_attempt_id": request.parent_attempt_id, "kind": "text", "metadata": {"result_refs": ["fake"]}}]
    with pytest.raises(ValueError):
        PiTaskResult.from_document(document, request)


@pytest.fixture
def service():
    state = {"requests": [], "cancelled": [], "running": False, "headers": [], "polls": 0}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, document, status=200):
            body = json.dumps(document).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            state["headers"].append(self.headers.get("Authorization"))
            document = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"].append(document)
            if state.get("admission_delay"):
                time.sleep(state["admission_delay"])
            self.send({"task_id": document["task_id"]})

        def do_GET(self):
            state["polls"] += 1
            if state.get('poll_delays'):
                time.sleep(state['poll_delays'].pop(0))
            if state.get("delay"):
                time.sleep(state["delay"])
            request = PiTaskRequest.from_document(state["requests"][-1] if state["requests"] else request_document())
            if state["cancelled"] and not state.get("cancel_running"):
                result = result_document(request)
                result["status"] = "cancelled"
                self.send(state.get("cancel_response", {"status": "cancelled", "events": [], "result": result}))
                return
            if 'http_error' in state:
                self.send(state['http_error'], status=400)
                return
            if "response" in state:
                self.send(state["response"])
                return
            self.send({"status": "running" if state["running"] else "completed",
                       "events": [{"event_id": "e1", "type": "progress", "text": "Working."}],
                       "result": None if state["running"] else result_document(request)})

        def do_DELETE(self):
            state["cancelled"].append(self.path)
            if state.get("slow_delete_headers"):
                body = json.dumps({"task_id": "task-1", "status": "cancellation_requested"}).encode()
                headers = b"X-Slow: " + b"x" * 40 + b"\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n"
                try:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                    self.wfile.flush()
                    for byte in headers:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(0.03)
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            if state.get("slow_delete"):
                body = json.dumps({"task_id": "task-1", "status": "cancellation_requested"}).encode()
                body += b" " * 40
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body[:-40])
                    self.wfile.flush()
                    for _ in range(40):
                        time.sleep(0.025)
                        self.wfile.write(b" ")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            self.send(state.get("delete_response", {"task_id": "task-1", "status": "cancellation_requested"}))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", state
    server.shutdown()
    thread.join()
    server.server_close()


def executor(origin, *, exchange_timeout_seconds=None, cancellation_timeout_seconds=0.5):
    return HttpGeneralPiExecutor(origin, identity=request_document()["executor_identity"],
                                 capability={"capability_id": "general_pi", "available": True},
                                 poll_interval_seconds=0.001, cancellation_timeout_seconds=cancellation_timeout_seconds,
                                 exchange_timeout_seconds=exchange_timeout_seconds)


def test_durable_admission_can_exceed_poll_timeout(service):
    origin, state = service
    state["admission_delay"] = 0.4
    result = executor(origin).execute(PiTaskRequest.from_document(request_document()),
        NodeControl(lambda: None, time.monotonic() + 2), lambda event: None)
    assert result.status == "completed"
    assert not state["cancelled"]


@pytest.mark.parametrize('code,expected', [('invalid_task', 'invalid_task'), ('SECRET_RAW_BODY', 'unrecognized_response')])
def test_http_rejection_keeps_safe_status_operation_and_code_without_retry(service, code, expected):
    from capstone_agent.pi_delegation import PiHTTPFailure
    origin, state = service
    state['http_error'] = {'error': code, 'message': 'SECRET_RAW_BODY'}
    with pytest.raises(PiHTTPFailure) as caught:
        executor(origin).execute(PiTaskRequest.from_document(request_document()),
            NodeControl(lambda: None, time.monotonic() + 2), lambda event: None)
    assert caught.value.diagnostic == {'operation': 'task_status', 'http_status': 400, 'protocol_code': expected}
    assert 'SECRET_RAW_BODY' not in str(caught.value)
    assert len(state['requests']) == 1
    assert state['cancelled']


def test_slow_valid_status_does_not_cancel_healthy_task(service):
    origin, state = service
    state["delay"] = 0.4
    result = executor(origin).execute(PiTaskRequest.from_document(request_document()),
        NodeControl(lambda: None, time.monotonic() + 2), lambda event: None)
    assert result.status == "completed"
    assert not state["cancelled"]


def test_status_connection_timeout_reconnects_without_cancelling_task(service, monkeypatch):
    origin, state = service
    state['poll_delays'] = [.15, .15]
    events = []
    result = executor(origin, exchange_timeout_seconds=.05).execute(PiTaskRequest.from_document(request_document()),
        NodeControl(lambda: None, time.monotonic()+2), events.append)
    assert result.status == 'completed'
    assert not state['cancelled']
    assert len(state['requests']) == 1  # Never repeat the research task.
    assert [e['type'] for e in events] == ['transport_interrupted', 'transport_restored', 'progress']
    assert events[0]['operation'] == 'task_status'
    assert events[0]['transport_phase'] in {'ConnectTimeout', 'ReadTimeout'}


def test_user_can_cancel_while_connection_is_unavailable(service, monkeypatch):
    origin, state = service
    state['poll_delays'] = [.15] * 5
    stopped = False
    def checkpoint():
        if stopped:
            raise InterruptedError('user stopped')
    def event(value):
        nonlocal stopped
        if value['type'] == 'transport_interrupted':
            stopped = True
    with pytest.raises(InterruptedError, match='user stopped'):
        executor(origin, exchange_timeout_seconds=.05).execute(PiTaskRequest.from_document(request_document()),
            NodeControl(checkpoint, time.monotonic()+2), event)
    assert state['cancelled']


def test_direct_and_delegated_share_executor_identity(service):
    origin, state = service
    client = executor(origin)
    events = []
    for entrypoint in ("direct", "delegated"):
        request = PiTaskRequest.from_document(request_document(entrypoint))
        result = client.execute(request, NodeControl(lambda: None, time.monotonic() + 2), events.append)
        assert result.executor_identity == client.identity
        assert result.status == "completed"
    assert [r["entrypoint"] for r in state["requests"]] == ["direct", "delegated"]
    assert state["requests"][0]["executor_identity"] == state["requests"][1]["executor_identity"]
    assert len(events) == 2
    assert not state["cancelled"]


@pytest.mark.parametrize('cursor,events', [
    (2, [{'event_id': 'event-2', 'type': 'progress'}]),
    (10**12, []), (True, []),
])
def test_invalid_event_page_is_rejected_before_publication(service, cursor, events):
    origin, state = service
    state['response'] = {'status': 'running', 'events': events, 'result': None, 'event_cursor': cursor}
    published = []
    with pytest.raises(ValueError, match='Pi event'):
        executor(origin).execute(PiTaskRequest.from_document(request_document()),
            NodeControl(lambda: None, time.monotonic()+2), published.append)
    assert published == []


@pytest.mark.parametrize('version', [1, 2])
@pytest.mark.parametrize('event_type', ['tool_execution_end', 'enterprise_graph_child_tool'])
@pytest.mark.parametrize('host_verified', [False, True])
def test_http_event_stream_keeps_checked_electrical_presentation_descriptor(service, version, event_type, host_verified):
    from capstone_agent.grid_electrical_view import electrical_descriptor
    from test_grid_electrical_view import manifest, v2_manifest
    origin, state = service
    request = PiTaskRequest.from_document(request_document())
    descriptor = electrical_descriptor(v2_manifest() if version == 2 else manifest())
    event = {'event_id': 'event-1', 'type': event_type,
        'tool_name': 'data_gateway_renamed_view', 'tool_call_id': 'open-one',
        'is_error': False, 'source_view': descriptor}
    if host_verified:
        event.update(tool_name='registered_view', gateway_event_provenance='host_verified')
    if event_type == 'enterprise_graph_child_tool':event['activity'] = 'end'
    state['response'] = {'status': 'completed', 'events': [event], 'event_cursor': 1,
        'result': result_document(request)}
    published = []
    result = executor(origin).execute(request, NodeControl(lambda: None, time.monotonic()+2), published.append)
    assert result.status == 'completed'
    assert published == [event]
    assert not state['cancelled']


@pytest.mark.parametrize('mutation', ['event_revision', 'extra_credentials', 'evidence_refs', 'wrong_tool', 'wrong_type'])
def test_http_event_descriptor_exception_does_not_admit_protected_metadata(service, mutation):
    from capstone_agent.grid_electrical_view import electrical_descriptor
    from test_grid_electrical_view import v2_manifest
    origin, state = service
    request = PiTaskRequest.from_document(request_document())
    event = {'event_id': 'event-1', 'type': 'tool_execution_end',
        'tool_name': 'data_gateway_renamed_view', 'tool_call_id': 'open-one',
        'source_view': electrical_descriptor(v2_manifest())}
    if mutation == 'event_revision':event['model_revision'] = 'forged'
    elif mutation == 'extra_credentials':event['source_view']['credentials'] = {'api_key': 'private'}
    elif mutation == 'evidence_refs':event['source_view']['evidence_refs'] = []
    elif mutation == 'wrong_tool':event['tool_name'] = 'bash'
    else:event['type'] = 'progress'
    state['response'] = {'status': 'completed', 'events': [event], 'event_cursor': 1,
        'result': result_document(request)}
    published = []
    with pytest.raises(ValueError):
        executor(origin).execute(request, NodeControl(lambda: None, time.monotonic()+2), published.append)
    assert not published


def test_electrical_presentation_revision_remains_forbidden_in_generic_pi_json():
    from capstone_agent.grid_electrical_view import electrical_descriptor
    from capstone_agent.pi_delegation import _json_document
    from test_grid_electrical_view import v2_manifest
    event = {'type': 'tool_execution_end', 'tool_name': 'data_gateway_renamed_view',
        'tool_call_id': 'open-one', 'source_view': electrical_descriptor(v2_manifest())}
    with pytest.raises(ValueError, match='protected fields'):
        _json_document(event)
    with pytest.raises(ValueError, match='protected fields'):
        _json_document({'model_revision': 'arbitrary'}, native_events=True)


def test_failed_result_preserves_typed_reason_and_rejects_raw_details():
    request = PiTaskRequest.from_document(request_document())
    document = result_document(request)
    document.update(schema='capstone-pi-task-result/2', status='failed', failure={'code': 'native_model_rate_limit', 'phase': 'execution'})
    assert PiTaskResult.from_document(document, request).to_document() == document
    document['failure']['raw_error'] = 'private details'
    with pytest.raises(ValueError, match='Pi failure'):
        PiTaskResult.from_document(document, request)


@pytest.mark.parametrize("reason", ["cancel", "timeout"])
def test_parent_stop_cancels_remote_task(service, reason):
    origin, state = service
    state["running"] = True
    checks = 0

    def check():
        nonlocal checks
        checks += 1
        if reason == "cancel" and checks >= 3:
            raise RuntimeError("parent cancelled")

    request = PiTaskRequest.from_document(request_document())
    with pytest.raises(RuntimeError if reason == "cancel" else TimeoutError):
        executor(origin).execute(request, NodeControl(check, time.monotonic() + 0.08), lambda _: None)
    assert state["cancelled"] == ["/tasks/task-1"]


def test_request_budget_cancels_and_deduplicates_events(service):
    origin, state = service
    state["running"] = True
    document = request_document()
    document["timeout_seconds"] = 0.08
    events = []
    with pytest.raises(TimeoutError):
        executor(origin).execute(PiTaskRequest.from_document(document),
                                 NodeControl(lambda: None, time.monotonic() + 2), events.append)
    assert len(events) <= 1  # Deadline may arrive before the first poll on a loaded host.
    assert state["cancelled"] == ["/tasks/task-1"]


@pytest.mark.parametrize("field,value", [("status", []), ("entrypoint", []),
    ("executor_identity", {"credentials": "no"}), ("usage", {"depth": [[[[[[[[[[[[[[1]]]]]]]]]]]]]]})])
def test_malformed_shapes_fail_with_validation_error(field, value, small_control_capacity):
    from capstone_agent.application_capacity import initialize_capacity
    initialize_capacity({'control_document_bytes': 262144, 'json_depth': 12})
    request = PiTaskRequest.from_document(request_document())
    document = result_document(request) if field in {"status", "usage"} else request_document()
    document[field] = value
    with pytest.raises(ValueError):
        if field in {"status", "usage"}:
            PiTaskResult.from_document(document, request)
        else:
            PiTaskRequest.from_document(document)


def test_response_bounds_cancel_remote_task(service, small_control_capacity):
    origin, state = service
    state["response"] = {"status": "running", "events": [], "result": None, "extra": "x" * 300000}
    with pytest.raises(ValueError, match="byte bounds"):
        executor(origin).execute(PiTaskRequest.from_document(request_document()),
                                 NodeControl(lambda: None, time.monotonic() + 2), lambda _: None)
    assert state["cancelled"] == ["/tasks/task-1"]


def test_control_token_stays_in_transport_header(service):
    origin, state = service
    client = HttpGeneralPiExecutor(origin, identity=request_document()["executor_identity"],
                                  capability={"capability_id": "general_pi"}, control_token="private-test-token")
    result = client.execute(PiTaskRequest.from_document(request_document()),
                            NodeControl(lambda: None, time.monotonic() + 2), lambda _: None)
    assert state["headers"] == ["Bearer private-test-token"]
    assert "private-test-token" not in repr(client)
    assert "private-test-token" not in json.dumps(result.to_document())


def test_cancellation_failure_keeps_original_parent_stop(service, caplog):
    origin, state = service
    state["running"] = True
    client = executor(origin)
    checks = 0

    def check():
        nonlocal checks
        checks += 1
        if checks >= 3:
            raise TimeoutError("parent deadline")

    def cancel(_):
        raise RuntimeError("service unreachable")

    client.cancel = cancel
    with pytest.raises(TimeoutError, match="parent deadline") as caught:
        client.execute(PiTaskRequest.from_document(request_document()),
                       NodeControl(check, time.monotonic() + 2), lambda _: None)
    assert any("unknown" in note for note in caught.value.__notes__)
    assert "Pi cancellation failed" in caplog.text
    assert "service unreachable" not in caplog.text


def test_slow_response_obeys_parent_deadline(service):
    origin, state = service
    state["delay"] = 0.12
    # This checks the parent's short deadline, not cleanup transport speed.
    # Use the configured cleanup budget; separate tests retain a tight budget
    # for slow headers/body and remote tasks that never stop.
    with pytest.raises(TimeoutError):
        executor(origin, cancellation_timeout_seconds=None).execute(PiTaskRequest.from_document(request_document()),
                                 NodeControl(lambda: None, time.monotonic() + 0.06), lambda _: None)
    assert state["cancelled"] == ["/tasks/task-1"]


@pytest.mark.parametrize("receipt", [{}, {"task_id": "other", "status": "cancellation_requested"},
    {"task_id": "task-1", "status": "completed"},
    {"task_id": "task-1", "status": "cancellation_requested", "extra": True}])
def test_cancel_requires_bound_exact_receipt(service, receipt):
    origin, state = service
    state["delete_response"] = receipt
    with pytest.raises(ValueError, match="cancellation receipt"):
        executor(origin).cancel("task-1")


def test_cancel_has_total_budget_for_continuous_slow_body(service):
    origin, state = service
    state["slow_delete"] = True
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        executor(origin).cancel("task-1")
    assert time.monotonic() - start < 0.85


@pytest.mark.parametrize("timeout_kind", ["ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout"])
def test_cancel_preserves_transport_timeout_classification(monkeypatch, timeout_kind):
    import httpx

    original_client = httpx.AsyncClient

    def fail(request):
        raise getattr(httpx, timeout_kind)("transport timeout", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original_client(
        transport=httpx.MockTransport(fail), **kwargs))
    with pytest.raises(TimeoutError, match="task state is unknown"):
        executor("http://127.0.0.1:8790").cancel("task-1")


@pytest.mark.parametrize("reason", ["cancel", "deadline"])
def test_event_callback_parent_stop_prevents_completed_return(service, reason):
    origin, state = service
    stopped = False

    def check():
        if stopped:
            raise RuntimeError("parent stopped during event")

    def on_event(_):
        nonlocal stopped
        if reason == "cancel":
            stopped = True
        else:
            time.sleep(0.09)

    # Cancellation is driven by the callback, independent of the HTTP setup time.
    budget = 1 if reason == "cancel" else 0.07
    with pytest.raises(RuntimeError if reason == "cancel" else TimeoutError):
        executor(origin).execute(PiTaskRequest.from_document(request_document()),
                                 NodeControl(check, time.monotonic() + budget), on_event)
    assert state["cancelled"] == ["/tasks/task-1"]


def test_cancel_waits_for_stopped_state_and_reports_unknown(service):
    origin, state = service
    state["running"] = True
    state["cancel_running"] = True
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        executor(origin).cancel("task-1")
    assert state["polls"] > 1
    assert time.monotonic() - start < 0.85


def test_cancel_rejects_terminal_result_for_other_task(service):
    origin, state = service
    request = PiTaskRequest.from_document(request_document())
    result = result_document(request)
    result["task_id"] = "other"
    state["cancel_response"] = {"status": "completed", "events": [], "result": result}
    with pytest.raises(ValueError):
        executor(origin).cancel("task-1")


def test_cancel_accepts_already_completed_bound_task(service):
    origin, state = service
    request = PiTaskRequest.from_document(request_document())
    state["cancel_response"] = {"status": "completed", "events": [], "result": result_document(request)}
    executor(origin).cancel("task-1")
    assert state["polls"] == 1


def test_cancel_does_not_confirm_an_unverified_process_cleanup(service):
    origin, state = service
    request = PiTaskRequest.from_document(request_document())
    result = {**result_document(request), 'schema':'capstone-pi-task-result/2', 'status':'failed',
        'failure':{'code':'native_process_cleanup_unconfirmed','phase':'execution'}}
    state['cancel_response'] = {'status':'failed','events':[],'result':result}
    with pytest.raises(RuntimeError, match='cleanup unconfirmed'):
        executor(origin).cancel('task-1')


@pytest.mark.parametrize('receipt_present', [True,False])
def test_lost_executor_state_uses_receipt_only_recovery_without_readmission(monkeypatch, receipt_present):
    from capstone_agent.pi_delegation import PiHTTPFailure
    request=PiTaskRequest.from_document(request_document())
    client=HttpGeneralPiExecutor('http://executor.invalid',identity=request.executor_identity,
        capability={'task_recovery_schemas':['capstone-pi-task-recovery/1']})
    calls=[]
    def call(method,path,**kwargs):
        calls.append((method,path))
        if method=='POST' and path=='/tasks':return {'task_id':request.task_id}
        if method=='GET':raise PiHTTPFailure(404,'task_not_found')
        if path.endswith('/recover'):
            assert kwargs['document']=={'request':request.to_document()}
            if not receipt_present:raise PiHTTPFailure(404,'task_receipt_missing')
            return {'task_id':request.task_id,'result':{**result_document(request),
                'schema':'capstone-pi-task-result/2','status':'failed',
                'failure':{'code':'native_execution_outcome_unknown','phase':'execution'}}}
        if method=='DELETE':raise PiHTTPFailure(404,'task_not_found')
        pytest.fail('unexpected execution request')
    monkeypatch.setattr(client,'_call',call)
    control=NodeControl(lambda:None,time.monotonic()+2)
    if receipt_present:
        result=client.execute(request,control,lambda _:None)
        assert result.failure['code']=='native_execution_outcome_unknown'
    else:
        with pytest.raises(RuntimeError,match='outcome unknown'):
            client.execute(request,control,lambda _:None)
    assert calls.count(('POST','/tasks'))==1
    assert ('POST','/tasks/task-1/recover') in calls


def test_cancel_total_budget_includes_dripped_response_headers(service):
    origin, state = service
    state["slow_delete_headers"] = True
    start = time.monotonic()
    with pytest.raises((TimeoutError, RuntimeError)):
        executor(origin).cancel("task-1")
    assert time.monotonic() - start < 0.75


def test_repeated_status_events_are_deduplicated_before_parent_cancellation(service):
    origin,state=service
    state['running']=True
    events=[]
    def check():
        if state['polls']>=3:
            raise TimeoutError('controlled parent deadline')
    with pytest.raises(TimeoutError):
        executor(origin).execute(PiTaskRequest.from_document(request_document()),NodeControl(check,time.monotonic()+5),events.append)
    assert state['polls']>=3
    assert len(events)==1
    assert events[0]['event_id']=='e1'
    assert state['cancelled']==['/tasks/task-1']


def test_native_result_persists_typed_versioned_gateway_view_receipt():
    from capstone_agent.structural_context import GATEWAY_OPERATION_SOURCE

    request = PiTaskRequest.from_document(request_document())
    value = result_document(request)
    receipt = {'binding': {'connection_id': 'conn', 'instance_id': 'instance', 'catalog_revision': 'rev'},
        'operations': [{'kind': 'view_ref', 'ref': 'view-one',
            'view_identity': {'model_ref': 'model-one', 'model_revision': 'revision-one'}}]}
    source = {'source_id': 'gateway-operation-references', 'task_id': request.task_id,
              'parent_attempt_id': request.parent_attempt_id, 'kind': GATEWAY_OPERATION_SOURCE,
              'metadata': receipt}
    value['sources'] = [source]
    assert PiTaskResult.from_document(value, request).to_document() == value

    with pytest.raises(ValueError, match='protected fields'):
        PiTaskResult.from_document({**value, 'sources': [{**source, 'kind': 'note'}]}, request)
    receipt['operations'][0]['view_identity']['other'] = 'forged'
    with pytest.raises(ValueError, match='gateway view identity'):
        PiTaskResult.from_document(value, request)


def test_recovery_observation_reads_only_the_bound_native_task(monkeypatch):
    request = PiTaskRequest.from_document(request_document(entrypoint='direct'))
    executor = HttpGeneralPiExecutor('http://executor.invalid',
        identity=request.executor_identity, capability={})
    calls = []

    def status(method, path, **kwargs):
        calls.append((method, path))
        return {'status': 'completed', 'events': [], 'result': result_document(request)}

    monkeypatch.setattr(executor, '_call', status)
    result = executor.observe_terminal_task(request.task_id, request.parent_attempt_id,
                                           request.executor_identity)
    assert result is not None and result.status == 'completed'
    assert calls == [('GET', '/tasks/task-1')]
    with pytest.raises(ValueError, match='host task identity'):
        executor.observe_terminal_task(request.task_id, 'another-attempt', request.executor_identity)
    assert executor.observe_terminal_task(request.task_id, request.parent_attempt_id,
                                          {'engine': 'pi', 'config_revision': 'different'}) is None
    assert len(calls) == 3
    assert calls[-1][1].startswith('/tasks/task-1/contact?')


@pytest.mark.parametrize('status,code,missing', [
    (404, 'task_not_found', True), (404, 'unrecognized_response', False), (503, 'executor_capacity', False),
])
def test_terminal_receipt_lookup_distinguishes_missing_task_from_transport_failure(monkeypatch, status, code, missing):
    from capstone_agent.pi_delegation import PiHTTPFailure
    request = PiTaskRequest.from_document(request_document(entrypoint='direct'))
    executor = HttpGeneralPiExecutor('http://127.0.0.1:8790', identity=request.executor_identity, capability={})

    def lookup(*_, **__):
        raise PiHTTPFailure(status, code)

    monkeypatch.setattr(executor, '_call', lookup)
    if missing:
        assert executor.observe_terminal_task(request.task_id, request.parent_attempt_id, request.executor_identity) is None
    else:
        with pytest.raises(PiHTTPFailure):
            executor.observe_terminal_task(request.task_id, request.parent_attempt_id, request.executor_identity)


def test_recovery_observation_does_not_infer_exit_from_an_active_task(monkeypatch):
    request = PiTaskRequest.from_document(request_document(entrypoint='direct'))
    executor = HttpGeneralPiExecutor('http://executor.invalid',
        identity=request.executor_identity, capability={})
    monkeypatch.setattr(executor, '_call',
        lambda *_args, **_kwargs: {'status': 'running', 'events': [], 'result': None})
    assert executor.observe_terminal_task(request.task_id, request.parent_attempt_id,
                                         request.executor_identity) is None


def test_json_document_case_execution_model_revision_guard():
    from capstone_agent.pi_delegation import _json_document

    base = {
        'schema': 'capstone-grid-case-execution/1',
        'status': 'delivered',
        'model_revision': 'b' * 64,
        'metrics': {'internal_line_active_loss_mw': 19.699},
    }
    admitted_str = _json_document(base, allow_case_execution=True)
    assert admitted_str['model_revision'] == 'b' * 64

    admitted_none = _json_document({**base, 'model_revision': None}, allow_case_execution=True)
    assert admitted_none['model_revision'] is None

    # Rejected when allow_case_execution is False.
    with pytest.raises(ValueError, match='protected fields'):
        _json_document(base, allow_case_execution=False)

    # Rejected when schema differs.
    with pytest.raises(ValueError, match='protected fields'):
        _json_document({**base, 'schema': 'other-schema/1'}, allow_case_execution=True)

    # Rejected when model_revision is nested inside metrics or baseline_review.
    for nested_field in ('metrics', 'baseline_review'):
        with pytest.raises(ValueError, match='protected fields'):
            _json_document(
                {**base, nested_field: {'model_revision': 'c' * 64}},
                allow_case_execution=True,
            )

    # Rejected when root model_revision is not str or None.
    for bad_rev in ({'nested': 1}, 123, ['rev'], True):
        with pytest.raises(ValueError, match='protected fields'):
            _json_document({**base, 'model_revision': bad_rev}, allow_case_execution=True)

    # Rejected when any other _FORBIDDEN key accompanies model_revision.
    for extra_key in ('endpoint', 'authority', 'token', 'result_refs'):
        with pytest.raises(ValueError, match='protected fields'):
            _json_document({**base, extra_key: 'bad'}, allow_case_execution=True)
