from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from capstone_agent.thread_service import ThreadNotFound
from test_harness import _thread_service
from test_attempt_failure_delivery import claim_attempt
from test_thread_http_api import _app


def completed_task():
    service = _thread_service()
    claim = claim_attempt(service)
    service.append_runtime_event(claim, event_type="validation_observation",
        payload={"status": "failed", "message": "Input check failed"}, visibility="public")
    service.append_runtime_event(claim, event_type="unverified_answer_recorded",
        payload={"text": "Unverified product", "status": "not_admitted"}, visibility="diagnostic")
    service.finish_attempt(claim, phase="completed", payload={"answer": "The check remains unresolved."})
    return service, claim


def test_attempt_records_page_preserves_identity_failures_and_diagnostic_products():
    service, claim = completed_task()
    seen = []
    after = 0
    while True:
        page = service.read_attempt_records("thr_harness", claim.attempt.attempt_id, after=after, limit=2)
        assert page["model_context"] == claim.model_context.to_document()
        assert page["instruction"] == claim.instruction
        assert len(page["events"]) <= 2
        seen.extend(page["events"])
        if not page["has_more"]:
            break
        assert page["next_after"] > after
        after = page["next_after"]
    assert any(e["event_type"] == "validation_observation" for e in seen)
    assert any(e["event_type"] == "unverified_answer_recorded" for e in seen)
    assert all(e["attempt_id"] == claim.attempt.attempt_id for e in seen)
    assert len({e["event_seq"] for e in seen}) == len(seen)
    with pytest.raises(ThreadNotFound):
        service.read_attempt_records("thr_harness", "other_attempt")


def test_attempt_records_http_requires_access_and_does_not_start_work():
    service, claim = completed_task()
    before = service.snapshot("thr_harness").last_event_seq
    client = TestClient(_app(service), base_url="http://localhost")
    path = f"/api/v1/threads/thr_harness/attempts/{claim.attempt.attempt_id}/records"
    assert client.get(path).status_code == 401
    response = client.get(path, headers={"Authorization": "Bearer hosted-secret"})
    assert response.status_code == 200
    assert response.json()["attempt_id"] == claim.attempt.attempt_id
    assert service.snapshot("thr_harness").last_event_seq == before


def test_conversation_view_pages_messages_without_loading_execution_records():
    service, claim = completed_task()
    client = TestClient(_app(service), base_url="http://localhost")
    path = "/api/v1/threads/thr_harness/history"
    headers = {"Authorization": "Bearer hosted-secret"}
    assert client.get(path, params={"view": "conversation"}).status_code == 401
    assert client.get(path, params={"view": "unknown"}, headers=headers).status_code == 422
    raw = client.get(path, headers=headers).json()
    assert any(row['event_type'] == 'validation_observation' for row in raw['events'])
    assert not any(row['event_type'] == 'unverified_answer_recorded' for row in raw['events'])
    events = []
    params = {"view": "conversation", "limit": "2"}
    while True:
        response = client.get(path, params=params, headers=headers)
        assert response.status_code == 200
        page = response.json()
        assert page['schema'] == 'capstone-conversation-history/1'
        assert len(page['events']) <= 2
        events[0:0] = page['events']
        if not page['has_more']:
            break
        assert page['next_before_event_seq'] < page['before_event_seq']
        params['before'] = str(page['next_before_event_seq'])
    assert [event['event_seq'] for event in events] == sorted({event['event_seq'] for event in events})
    assert {'command_accepted', 'attempt_completed'} <= {event['event_type'] for event in events}
    assert not {'validation_observation', 'unverified_answer_recorded'} & {event['event_type'] for event in events}
    assert events[-1]['payload']['answer'] == 'The check remains unresolved.'
    assert {row['attempt_id'] for row in events if 'attempt_id' in row} == {claim.attempt.attempt_id}


def test_selected_history_includes_only_public_native_tool_events():
    from capstone_agent.task_record_reader import SelectedTaskRecordReader

    service = _thread_service()
    claim = claim_attempt(service)
    for native_type, visibility in [
        ("tool_execution_start", "public"),
        ("tool_execution_end", "public"),
        ("tool_execution_end", "diagnostic"),
        ("model_request_pool", "public"),
    ]:
        service.append_runtime_event(claim, event_type="runtime_event",
            payload={"native_type": native_type}, visibility=visibility)
    service.finish_attempt(claim, phase="completed", payload={"answer": "Finished."})
    reader = SelectedTaskRecordReader(service, claim.thread_id, claim.attempt.attempt_id)
    events = reader.read()["events"]
    assert [e["payload"]["native_type"] for e in events if e["event_type"] == "runtime_event"] == [
        "tool_execution_start", "tool_execution_end",
    ]


def test_request_context_is_scoped_and_reads_one_redacted_entry(monkeypatch):
    from types import SimpleNamespace
    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.host_api import create_host_app
    from capstone_agent.model_context_diagnostics import checked_snapshot, save_snapshot
    from test_thread_http_api import _Ledger, WorkerRegistry

    monkeypatch.setenv('CAPSTONE_CONTEXT_DIAGNOSTICS', '1')
    service, claim = completed_task()
    objects = MemoryObjectStore()
    snapshot = checked_snapshot({
        'request_id': 'ctx-1', 'dispatch_id': 'request-1', 'kind': 'main', 'total_entries': 3,
        'entries': [
            {'index': 1, 'carrier': 'system', 'role': 'system', 'text': 'Retained instruction', 'truncated': False},
            {'index': 2, 'carrier': 'tool_results', 'role': 'toolResult', 'text': 'api_key: example-secret',
             'truncated': False, 'source_id': 'call-real',
             'origin': {'kind': 'file', 'id': 'resource_test', 'revision': '2', 'delivery': 'reference',
                        'digest': '1' * 64, 'offset': 256, 'length': 64}},
            {'index': 3, 'carrier': 'messages', 'role': 'user', 'text': '旧记录', 'truncated': False,
             'origin': {'kind': 'history', 'id': 'historical-conversation', 'revision': 'admitted',
                        'delivery': 'text', 'selection': {'reason': 'bounded_recent_records',
                            'inline_records': 2, 'indexed_records': 19, 'omitted_previews': 7,
                            'private_label': 'withhold-this'}}},
        ],
    })
    attempt = claim.attempt.attempt_id
    ref = save_snapshot(objects, claim.thread_id, attempt, snapshot)
    app = create_host_app(_Ledger(), WorkerRegistry(()), operator_token='hosted-secret',
        allowed_hosts={'localhost'}, allowed_origins={'http://localhost:5173'}, thread_open_access=True,
        thread_service=service, artifacts=SimpleNamespace(store=objects))
    auth = {'Authorization': 'Bearer hosted-secret'}
    path = f'/api/v1/threads/{claim.thread_id}/attempts/{attempt}/context-snapshots/{ref}'
    with TestClient(app, base_url='http://localhost') as client:
        assert client.get(path).status_code == 403
        listing = client.get(path, headers=auth)
        assert listing.status_code == 200
        assert listing.headers['Cache-Control'] == 'no-store'
        assert all('text' not in item for item in listing.json()['entries'])
        assert client.get(path, params={'index': 1}, headers=auth).json()['entry']['text'] == 'Retained instruction'
        tool = client.get(path, params={'index': 2}, headers=auth).json()['entry']
        assert tool['source_id'] == 'call-real'
        assert tool['origin']['offset'] == 256 and tool['origin']['length'] == 64
        assert tool['redacted'] is True and 'example-secret' not in tool['text']
        assert client.get(path.replace(f'/attempts/{attempt}/', '/attempts/other_attempt/'), headers=auth).status_code == 404
        history = listing.json()['entries'][2]
        assert history['projected_bytes'] == 9
        assert history['origin']['selection'] == {'reason': 'bounded_recent_records',
            'inline_records': 2, 'indexed_records': 19, 'omitted_previews': 7}
        assert client.get(path, params={'index': 4}, headers=auth).status_code == 404
