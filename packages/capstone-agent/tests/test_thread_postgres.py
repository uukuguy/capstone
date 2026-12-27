from __future__ import annotations

import os
import uuid
import json
from collections.abc import Generator
from unittest.mock import MagicMock

import psycopg
import pytest

from capstone_agent.thread_service import PostgresThreadService, ThreadResyncRequired, ThreadModelDescriptor
from capstone_model_capability_spi import ModelCapabilitySelection
from capstone_agent.thread_protocol import CommandReceipt, ThreadSnapshot
from capstone_agent.network_diagram import MAX_EVENT_PAGE_BYTES, normalize_network_diagram
from capstone_agent.thread_application_transition import (
    ApplicationEvent,
    ThreadApplicationTransition,
    application_transition_hash,
)


@pytest.fixture
def postgres_thread_service() -> Generator[tuple[PostgresThreadService, str], None, None]:
    dsn = os.environ.get("CAPSTONE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("CAPSTONE_TEST_DATABASE_URL is required")
    service = PostgresThreadService(dsn)
    thread_id = "thr_test_" + uuid.uuid4().hex[:16]
    try:
        service.initialize()
        try:
            yield service, thread_id
        finally:
            # Use this fixture's own session even under connection pressure.
            # A leaked run_id would invalidate every subsequent admission.
            with service._pool.connection() as connection:
                connection.execute("DELETE FROM capstone_threads WHERE thread_id = %s", (thread_id,))
    finally:
        service._pool.close()


def _snapshot(thread_id: str) -> ThreadSnapshot:
    return ThreadSnapshot.from_document({
        "schema": "capstone-thread-snapshot/1", "thread_id": thread_id,
        "run": {"run_id": "run_test_001", "state": "open"},
        "active_model_context": {
            "id": "ctx_ieee39_7", "model_id": "ieee39", "model_revision": "7",
            "implementation_family": "pandapower", "selection_revision": "sel_2",
        },
        "active_grid_page_id": "page_ieee39", "current_attempt": None,
        "last_event_seq": 0, "base_event_seq": 0,
    })


def _command(thread_id: str) -> dict[str, object]:
    return {
        "schema": "capstone-command/1", "command_id": "cmd_test_001",
        "idempotency_key": "idem_test_001", "thread_id": thread_id,
        "run_id": "run_test_001", "kind": "send_ordinary",
        "expected_event_seq": 0, "payload": {"text": "hello"},
    }


def test_postgres_runtime_switch_persists_and_retry_keeps_mode(postgres_thread_service):
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    def submit(kind, payload, name):
        command = {**_command(thread_id), "kind": kind, "payload": payload,
                   "command_id": name, "idempotency_key": "idem_" + name,
                   "expected_event_seq": service.snapshot(thread_id).last_event_seq}
        receipt = service.submit_command(command)
        assert service.submit_command(command) == receipt
        return receipt
    assert submit("switch_runtime", {"runtime_mode": "pi_reference"}, "cmd_direct").status == "accepted"
    assert service.snapshot(thread_id).runtime_mode == "pi_reference"
    assert submit("send_auto", {"text": "hello"}, "cmd_send").status == "accepted"
    assert submit("switch_runtime", {"runtime_mode": "capstone"}, "cmd_blocked").rejection == "attempt_in_progress"
    claim = service.claim_attempt("runtime-test", lease_seconds=30)
    assert claim.attempt.runtime_mode == "pi_reference"
    service.finish_attempt(claim, phase="failed", payload={"error_code": "test_failure"})
    assert submit("switch_runtime", {"runtime_mode": "capstone"}, "cmd_back").status == "accepted"
    assert submit("retry_new_attempt", {"attempt_id": claim.attempt.attempt_id}, "cmd_retry").status == "accepted"
    retried = service.claim_attempt("runtime-test", lease_seconds=30)
    assert retried.attempt.runtime_mode == "pi_reference"
    assert retried.instruction == "hello"
def test_postgres_claim_restores_persisted_research_generation(postgres_thread_service):
    service, thread_id = postgres_thread_service
    snapshot = _snapshot(thread_id)
    service.create_thread(snapshot)
    reset_id = "evt_reset_" + uuid.uuid4().hex[:16]
    with psycopg.connect(service.dsn) as connection:
        connection.execute("""INSERT INTO capstone_thread_events
            (thread_id,event_seq,event_id,event_type,event_version,run_id,occurred_at,visibility,payload)
            VALUES (%s,1,%s,'model_context_reopened',1,%s,now(),'public',%s)""",
            (thread_id, reset_id, snapshot.run.run_id,
             psycopg.types.json.Jsonb({"model_context": snapshot.active_model_context.to_document()})))
        connection.execute("UPDATE capstone_threads SET last_event_seq=1 WHERE thread_id=%s", (thread_id,))
    reopened = PostgresThreadService(service.dsn)
    receipt = reopened.submit_command({**_command(thread_id), "expected_event_seq": 1})
    assert receipt.status == "accepted"
    claim = reopened.claim_attempt("generation-test", 30)
    assert claim is not None
    assert claim.research_generation == reset_id


def test_postgres_work_reset_commits_atomically_without_a_task(postgres_thread_service):
    from types import SimpleNamespace
    service, thread_id = postgres_thread_service
    snapshot = _snapshot(thread_id)
    service.create_thread(snapshot)
    catalog = SimpleNamespace(resolve=lambda _: ThreadModelDescriptor("ieee39", "7", "pandapower"))
    service = PostgresThreadService(service.dsn, model_catalog=catalog)
    command = {**_command(thread_id), "kind": "reopen_model_context",
               "payload": {"model_id": "ieee39", "reason": "user_requested_work_reset"}}
    receipt = service.submit_command(command)
    assert receipt.status == "accepted"
    assert service.submit_command(command) == receipt
    reset = service.snapshot(thread_id)
    assert reset.active_model_context.id != snapshot.active_model_context.id
    assert reset.pending_model_switch is None and reset.current_attempt is None
    assert reset.active_model_context.model_revision == "7"
    events = service.read_events(thread_id, 0).events
    assert sum(event.event_type == "model_context_reopened" for event in events) == 1
    assert not any(event.event_type == "attempt_started" for event in events)


def test_postgres_explicit_followup_binds_selected_persisted_task(postgres_thread_service):
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    ids = []
    for index in range(2):
        receipt = service.submit_command({**_command(thread_id), "command_id": f"cmd_source_{index}",
            "idempotency_key": f"idem_source_{index}", "expected_event_seq": service.snapshot(thread_id).last_event_seq,
            "payload": {"text": f"Question {index}"}})
        assert receipt.status == "accepted"
        claim = service.claim_attempt("source-test", 30)
        ids.append(claim.attempt.attempt_id)
        service.finish_attempt(claim, phase="completed", payload={"answer": f"Answer {index}"})
    restarted = PostgresThreadService(service.dsn)
    receipt = restarted.submit_command({**_command(thread_id), "command_id": "cmd_followup",
        "idempotency_key": "idem_followup", "expected_event_seq": restarted.snapshot(thread_id).last_event_seq,
        "payload": {"text": "Explain", "source_attempt_id": ids[0]}})
    assert receipt.status == "accepted"
    claim = restarted.claim_attempt("source-test", 30)
    assert claim.previous_instruction.attempt_id == ids[0]
    assert claim.previous_instruction.answer == "Answer 0"
    assert claim.previous_instruction.model_context == _snapshot(thread_id).active_model_context
    restarted.finish_attempt(claim, phase="failed", payload={"answer": "Recorded failure"})
    receipt = restarted.submit_command({**_command(thread_id), "command_id": "cmd_retry_followup",
        "idempotency_key": "idem_retry_followup", "kind": "retry_new_attempt",
        "expected_event_seq": restarted.snapshot(thread_id).last_event_seq,
        "payload": {"attempt_id": claim.attempt.attempt_id}})
    assert receipt.status == "accepted"
    retry = restarted.claim_attempt("source-test", 30)
    assert retry.previous_instruction.attempt_id == ids[0]


def test_attempt_records_keep_failed_and_diagnostic_events_in_original_context(postgres_thread_service):
    service, thread_id = postgres_thread_service
    snapshot = _snapshot(thread_id)
    service.create_thread(snapshot)
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt("records-test", 30)
    assert claim is not None
    service.append_runtime_event(claim, event_type="validation_observation", payload={"status": "failed"})
    service.append_runtime_event(claim, event_type="unverified_answer_recorded", payload={"text": "original"}, visibility="diagnostic")
    service.finish_attempt(claim, phase="failed", payload={"answer": "Recorded outcome"})
    first = service.read_attempt_records(thread_id, claim.attempt.attempt_id, limit=1)
    assert first["has_more"] and len(first["events"]) == 1
    remaining = service.read_attempt_records(thread_id, claim.attempt.attempt_id, after=first["next_after"])
    assert remaining["model_context"] == snapshot.active_model_context.to_document()
    assert any(item["event_type"] == "unverified_answer_recorded" for item in remaining["events"])
    from capstone_agent.thread_service import ThreadNotFound
    with pytest.raises(ThreadNotFound):
        service.read_attempt_records(thread_id, "attempt-not-owned")
    observations = service.read_attempt_records(thread_id, claim.attempt.attempt_id,
                                               observations_only=True, limit=1)
    assert observations["events"][0]["event_type"] == "validation_observation"
    assert observations["has_more"] is True
    terminal = service.read_attempt_records(thread_id, claim.attempt.attempt_id,
        observations_only=True, after=observations["next_after"], limit=1)
    assert terminal["events"][0]["event_type"] == "attempt_failed"
    assert terminal["has_more"] is False


def test_postgres_conversation_cursor_skips_execution_without_skipping_messages(postgres_thread_service):
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt('conversation-reader-test', 30)
    assert claim is not None
    for index in range(40):
        service.append_runtime_event(claim, event_type='runtime_event', payload={'index': index})
    service.finish_attempt(claim, phase='completed', payload={'answer': 'Stored answer.'})
    first = service.read_history(thread_id, limit=1, conversation=True)
    assert first['schema'] == 'capstone-conversation-history/1'
    assert first['events'][0]['event_type'] == 'attempt_completed'
    assert first['has_more']
    older = service.read_history(thread_id, before=first['next_before_event_seq'], conversation=True)
    assert not older['has_more']
    assert {row['event_type'] for row in older['events']} == {'command_accepted', 'attempt_started'}
    raw = service.read_history(thread_id)['events']
    assert sum(row['event_type'] == 'runtime_event' for row in raw) == 40



class _ToolsCatalog:
    def resolve(self, model, selection=None):
        if selection is None:
            return ModelCapabilitySelection.empty()
        expected = "static-analysis" if model.implementation_family == "pandapower" else "operations"
        if any(profile_id != expected or version != "1.0.0" for profile_id, version in selection.enabled_profiles):
            raise ValueError("selection is incompatible")
        return selection


class _ToolsModelCatalog:
    def resolve(self, model_id):
        return ThreadModelDescriptor(model_id, "revision:sha256:" + "a" * 64, "pypsa")


def test_postgres_claim_preparation_preserves_a_full_lease(postgres_thread_service) -> None:
    import time

    class SlowCatalog:
        def resolve(self, _model_id):
            raise AssertionError("claim must retain its already accepted context")

        def list_entries(self):
            time.sleep(1.2)
            return ()

    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    service.set_model_catalog(SlowCatalog())
    claim = service.claim_attempt("slow-catalog-worker", lease_seconds=1)
    assert claim is not None
    assert service.renew_attempt(claim, lease_seconds=1)


@pytest.mark.parametrize("reader", ["_selected_task_from_postgres", "_previous_instruction_from_postgres"])
def test_postgres_claim_finishes_slow_history_reads_before_minting_lease(
    postgres_thread_service, monkeypatch, reader,
) -> None:
    import time
    import capstone_agent.thread_service as thread_service

    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    original = getattr(thread_service, reader)
    reads = []

    def slow_read(connection, *args, **kwargs):
        lease = connection.execute(
            "SELECT phase, lease_deadline FROM capstone_thread_attempts WHERE thread_id=%s",
            (thread_id,),
        ).fetchone()
        assert lease == {"phase": "accepted", "lease_deadline": None}
        time.sleep(1.2)
        reads.append(reader)
        return original(connection, *args, **kwargs)

    monkeypatch.setattr(thread_service, reader, slow_read)
    claim = service.claim_attempt("slow-history-worker", lease_seconds=1)
    assert claim is not None
    assert reads == [reader]
    assert service.renew_attempt(claim, lease_seconds=1)

    # A missed heartbeat does not change ownership.
    with psycopg.connect(service.dsn) as connection:
        connection.execute(
            "UPDATE capstone_thread_attempts SET lease_deadline=clock_timestamp()-interval '1 second' WHERE attempt_id=%s",
            (claim.attempt.attempt_id,),
        )
    assert service.renew_attempt(claim, lease_seconds=1)


@pytest.mark.parametrize("switch", [False, True])
def test_postgres_message_tools_activate_atomically_for_current_or_pending_model(postgres_thread_service, switch) -> None:
    service, thread_id = postgres_thread_service
    service.set_capability_catalog(_ToolsCatalog())
    service.set_model_catalog(_ToolsModelCatalog())
    service.create_thread(_snapshot(thread_id))
    cursor = 0
    if switch:
        service.submit_command({**_command(thread_id), "kind": "switch_model", "payload": {"model_id": "pypsa39"}})
        cursor = service.snapshot(thread_id).last_event_seq
    selection = [{"profile_id": "operations" if switch else "static-analysis", "profile_version": "1.0.0"}]
    command = {**_command(thread_id), "command_id": "cmd_tools", "idempotency_key": "idem_tools", "expected_event_seq": cursor,
        "payload": {"text": "inspect", "enabled_profiles": selection}}
    receipt = service.submit_command(command)
    assert receipt.status == "accepted"
    assert service.submit_command(command) == receipt
    claim = service.claim_attempt("tools-test", lease_seconds=30)
    assert claim is not None
    assert claim.model_context.enabled_profiles == ((selection[0]["profile_id"], "1.0.0"),)
    assert claim.model_context.implementation_family == ("pypsa" if switch else "pandapower")
    assert service.snapshot(thread_id).active_model_context == claim.model_context


def test_postgres_incompatible_message_tools_create_no_turn_or_selection(postgres_thread_service) -> None:
    service, thread_id = postgres_thread_service
    service.set_capability_catalog(_ToolsCatalog())
    service.create_thread(_snapshot(thread_id))
    before = service.snapshot(thread_id)
    receipt = service.submit_command({**_command(thread_id), "payload": {"text": "hello", "enabled_profiles": [
        {"profile_id": "operations", "profile_version": "1.0.0"},
    ]}})
    assert receipt.status == "rejected" and receipt.rejection == "selection_unavailable"
    assert service.snapshot(thread_id) == before


def test_postgres_large_diagram_replay_is_byte_bounded_and_complete(postgres_thread_service) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt("thread-worker", lease_seconds=120)
    assert claim is not None
    diagram = normalize_network_diagram({
        "schema": "capstone-network-diagram/1.0",
        "model": {"id": "ieee39", "revision": "7", "source": "gridctl"},
        "coordinate_system": "schematic",
        "buses": [{"id": str(i), "label": "x" * 190, "x": None, "y": None, "vn_kv": 220}
                  for i in range(9241)], "branches": [],
    })
    for _ in range(3):
        service.append_runtime_event(claim, event_type="network_diagram", payload={"diagram": diagram})
    cursor, sequences, diagrams = 0, [], 0
    while True:
        page = service.read_events(thread_id, cursor)
        assert len(json.dumps(page.to_document(), ensure_ascii=False).encode()) <= MAX_EVENT_PAGE_BYTES
        assert page.next_event_seq > cursor
        sequences.extend(item.event_seq for item in page.events)
        diagrams += sum(item.event_type == "network_diagram" for item in page.events)
        cursor = page.next_event_seq
        if not page.has_more:
            break
    assert diagrams == 3 and sequences == list(range(1, cursor + 1))


@pytest.mark.parametrize("same_hash", [True, False])
def test_postgres_application_transition_rechecks_idempotency_under_thread_lock(
    monkeypatch: pytest.MonkeyPatch, same_hash: bool,
) -> None:
    thread_id = "thr_fake_transition"
    transition = ThreadApplicationTransition(
        command={
            "schema": "capstone-command/1", "command_id": "cmd_fake_transition",
            "idempotency_key": "idem_fake_transition", "thread_id": thread_id,
            "run_id": "run_fake_transition", "kind": "case_execution_created",
            "expected_event_seq": 0, "payload": {"case_id": "demo"},
        },
        state={"case_execution": {"case_id": "demo", "status": "running"}},
        events=(),
    )
    stored_receipt = CommandReceipt(
        command_id="cmd_fake_transition", idempotency_key="idem_fake_transition",
        thread_id=thread_id, run_id="run_fake_transition", status="accepted",
        accepted_event_seq=None, rejection=None, target=None,
    )
    existing_row = {
        "request_hash": application_transition_hash(transition) if same_hash else "different",
        "receipt": stored_receipt.to_document(),
    }

    def result(row: object) -> MagicMock:
        cursor = MagicMock()
        cursor.fetchone.return_value = row
        return cursor

    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = [
        result(None),
        result({"thread_id": thread_id}),
        result(existing_row),
    ]
    service = PostgresThreadService("fake-dsn")
    monkeypatch.setattr(service, "_connect", lambda: connection)
    monkeypatch.setattr(
        service, "_snapshot_from_row",
        lambda _row: pytest.fail("admission ran after the locked idempotency hit"),
    )

    receipt = service.apply_application_transition(transition)
    expected = stored_receipt if same_hash else service._receipt(
        transition.command, status="rejected", rejection="idempotency_conflict",
    )
    assert receipt == expected
    calls = connection.execute.call_args_list
    assert len(calls) == 3
    assert "FOR UPDATE" in calls[1][0][0]
    assert "idempotency_key" in calls[2][0][0]


def test_postgres_application_transition_rejects_existing_command_without_duplicate_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread_id = "thr_fake_command_conflict"
    transition = ThreadApplicationTransition(
        command={
            "schema": "capstone-command/1", "command_id": "cmd_existing",
            "idempotency_key": "idem_new", "thread_id": thread_id,
            "run_id": "run_fake", "kind": "case_execution_created",
            "expected_event_seq": 0, "payload": {"case_id": "demo"},
        },
        state={"case_execution": {"case_id": "demo", "status": "running"}},
        events=(),
    )

    def result(row: object) -> MagicMock:
        cursor = MagicMock()
        cursor.fetchone.return_value = row
        return cursor

    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = [
        result(None), result({"thread_id": thread_id}), result(None), result({"exists": 1}),
    ]
    service = PostgresThreadService("fake-dsn")
    monkeypatch.setattr(service, "_connect", lambda: connection)
    monkeypatch.setattr(service, "_snapshot_from_row", lambda _row: _snapshot(thread_id))

    receipt = service.apply_application_transition(transition)
    assert receipt.rejection == "command_id_conflict"
    assert len(connection.execute.call_args_list) == 4


def test_postgres_thread_store_persists_snapshot_events_and_receipts(
    postgres_thread_service: tuple[PostgresThreadService, str], monkeypatch,
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))

    accepted = service.submit_command(_command(thread_id))
    assert accepted.status == "accepted"
    assert service.submit_command(_command(thread_id)) == accepted
    assert service.snapshot(thread_id).last_event_seq == 1
    from unittest.mock import Mock
    with monkeypatch.context() as scope:
        projection = Mock(side_effect=AssertionError('normal event read built a snapshot'))
        scope.setattr(service, '_snapshot_from_row', projection)
        page = service.read_events(thread_id, 0)
        assert service.read_events(thread_id, 1).events == ()
        projection.assert_not_called()
    assert page.next_event_seq == 1
    assert page.events[0].event_type == "command_accepted"

    service.compact_before(thread_id, 1)
    with pytest.raises(ThreadResyncRequired):
        service.read_events(thread_id, 0)


def test_postgres_rejected_receipt_and_command_id_survive_service_restart(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    command = _command(thread_id)

    first = service.record_rejected_command(command, rejection="case_model_mismatch")
    restarted = PostgresThreadService(service.dsn)
    second = restarted.record_rejected_command(command, rejection="case_model_mismatch")
    reused_id = dict(command)
    reused_id["idempotency_key"] = "idem_rejected_retry"

    assert first.status == "rejected"
    assert first.rejection == "case_model_mismatch"
    assert second == first
    assert restarted.record_rejected_command(
        reused_id, rejection="case_model_mismatch",
    ).rejection == "command_id_conflict"


def test_postgres_thread_store_leases_and_completes_one_attempt(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))

    accepted = service.submit_command(_command(thread_id))
    assert accepted.target is not None
    claim = service.claim_attempt("thread-worker", lease_seconds=30)
    assert claim is not None
    assert claim.attempt.phase == "running"
    assert claim.model_context == _snapshot(thread_id).active_model_context

    event = service.append_runtime_event(
        claim, event_type="assistant_text_delta", payload={"text": "running"},
    )
    assert event.event_seq == 3
    completed = service.finish_attempt(
        claim, phase="completed", payload={"answer": "done"},
    )

    assert completed.current_attempt is None
    assert completed.last_event_seq == 4
    assert [item.event_type for item in service.read_events(thread_id, 0).events] == [
        "command_accepted", "attempt_started", "assistant_text_delta", "attempt_completed",
    ]


@pytest.mark.parametrize("rollback", [False, True])
def test_large_result_delivery_is_atomic_and_survives_restart(postgres_thread_service, monkeypatch, rollback, request):
    from capstone_agent.application_capacity import current_capacity, initialize_capacity
    previous = current_capacity()
    request.addfinalizer(lambda: initialize_capacity(previous))
    initialize_capacity({'event_bytes': 65536})
    service, thread_id = postgres_thread_service
    revision = "revision:sha256:" + "a" * 64
    snapshot = _snapshot(thread_id).to_document()
    snapshot["active_model_context"]["model_revision"] = revision
    service.create_thread(ThreadSnapshot.from_document(snapshot))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt("projection-test", 30)
    assert claim is not None
    result_ref, evidence_ref = "result:sha256:" + "b" * 64, "evidence:sha256:" + "c" * 64
    projection = {
        "schema": "capstone-result-projection/1.0", "result_id": "projection_large",
        "result_ref": result_ref, "evidence_refs": [evidence_ref], "thread_id": thread_id,
        "run_id": claim.run_id, "turn_id": claim.attempt.turn_id, "attempt_id": claim.attempt.attempt_id,
        "model_context_id": claim.model_context.id, "model_id": "ieee39", "model_revision": revision,
        "source": {"capability_id": "analysis.run", "domain_pack_id": "pandapower-static-analysis",
                   "implementation_family": "pandapower"},
        "status": "partial", "summary": [], "element_refs": [], "overlay": None,
        "tables": [{"table_id": "details", "title": "Details",
                    "columns": [{"column_id": "value", "label": "Value"}],
                    "rows": [{"row_id": f"row:{index}", "cells": {"value": "测量" * 120}}
                             for index in range(128)]}],
    }
    payload = {"answer": "Verified partial results and failed computation are retained.",
               "result_refs": [result_ref], "evidence_refs": [evidence_ref],
               "result_projections": [projection],
               "admission": {"mode": "authority_backed", "assurance": "lineage_verified"}}
    if rollback:
        insert = service._insert_event
        def fail_after_part(connection, event):
            insert(connection, event)
            if event.event_type == "result_projection_part":
                raise RuntimeError("injected persistence failure")
        monkeypatch.setattr(service, "_insert_event", fail_after_part)
        with pytest.raises(RuntimeError, match="injected"):
            service.finish_attempt(claim, phase="failed", payload=payload)
        restored = PostgresThreadService(service.dsn).snapshot(thread_id)
        assert restored.current_attempt.phase == "running"
        assert restored.last_event_seq == 2 and not restored.result_projections
        assert len(service.read_events(thread_id, 0).events) == 2
        return
    service.finish_attempt(claim, phase="failed", payload=payload)
    restarted = PostgresThreadService(service.dsn)
    stored = restarted.snapshot(thread_id)
    assert stored.result_projections[0].to_document() == projection
    assert stored.current_attempt is None
    events = []
    after = 0
    while True:
        page = restarted.read_attempt_records(thread_id, claim.attempt.attempt_id, after=after, limit=1)
        events.extend(page["events"])
        if not page["has_more"]:
            break
        after = page["next_after"]
    parts = [e["payload"]["data"] for e in events if e["event_type"] == "result_projection_part"]
    assert json.loads("".join(parts)) == projection
    assert "result_projections" not in events[-1]["payload"]
    assert events[-1]["event_type"] == "attempt_failed"
    assert all(len(json.dumps(e, ensure_ascii=False).encode()) < 64 * 1024 for e in events)


def test_postgres_family_filter_claims_only_matching_threads(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    service, thread_id = postgres_thread_service
    pypsa_id = thread_id + "_pypsa"
    pypsa_snapshot = _snapshot(pypsa_id).to_document()
    pypsa_snapshot["active_model_context"]["implementation_family"] = "pypsa"
    pypsa_snapshot["active_model_context"]["model_id"] = "pypsa39"
    pypsa_snapshot["active_model_context"]["id"] = "ctx_pypsa39"
    pypsa_snapshot["run"]["run_id"] = "run_pypsa_001"
    pypsa_snapshot["active_grid_page_id"] = "page_pypsa39"
    try:
        with psycopg.connect(service.dsn) as connection:
            connection.execute("DELETE FROM capstone_threads WHERE thread_id = %s", (pypsa_id,))
        service.create_thread(_snapshot(thread_id))
        service.create_thread(ThreadSnapshot.from_document(pypsa_snapshot))
        service.submit_command(_command(thread_id))
        pypsa_command = {**_command(pypsa_id), "run_id": "run_pypsa_001", "command_id": "cmd_pypsa_001", "idempotency_key": "idem_pypsa_001"}
        service.submit_command(pypsa_command)
        assert service.claim_attempt("pypsa-worker", 30, implementation_family="pypsa").thread_id == pypsa_id
        assert service.claim_attempt("grid-worker", 30, implementation_family="pandapower").thread_id == thread_id
    finally:
        with psycopg.connect(service.dsn) as connection:
            connection.execute("DELETE FROM capstone_threads WHERE thread_id = %s", (pypsa_id,))


def test_postgres_thread_store_allows_owner_to_commit_after_missed_heartbeat(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt("thread-worker", lease_seconds=30)
    assert claim is not None

    with psycopg.connect(service.dsn) as connection:
        connection.execute(
            "UPDATE capstone_thread_attempts SET lease_deadline = clock_timestamp() - interval '1 second' WHERE attempt_id = %s",
            (claim.attempt.attempt_id,),
        )

    assert service.interrupt_expired_attempts() == 0
    assert service.snapshot(thread_id).current_attempt.attempt_id == claim.attempt.attempt_id
    assert service.read_events(thread_id, 0).events[-1].event_type == "attempt_contact_delayed"

    def row_versions():
        with psycopg.connect(service.dsn) as connection:
            return connection.execute(
                "SELECT t.xmin::text, a.xmin::text, t.last_event_seq "
                "FROM capstone_threads t JOIN capstone_thread_attempts a USING (thread_id) "
                "WHERE t.thread_id=%s AND a.attempt_id=%s",
                (thread_id, claim.attempt.attempt_id),
            ).fetchone()

    settled = row_versions()
    for _ in range(3):
        assert service.snapshot(thread_id).current_attempt.attempt_id == claim.attempt.attempt_id
    assert row_versions() == settled
    assert sum(event.event_type == "attempt_contact_delayed"
               for event in service.read_events(thread_id, 0).events) == 1

    service.append_runtime_event(claim, event_type='assistant_text_delta', payload={'text': 'late'})
    service.finish_attempt(claim, phase="completed", payload={"answer": "late but owned"})
    assert service.read_events(thread_id, 0).events[-1].event_type == "attempt_completed"


@pytest.mark.parametrize("damage", ["missing", "drift"])
def test_postgres_context_integrity_fails_closed_before_runtime_claim(
    postgres_thread_service: tuple[PostgresThreadService, str], damage: str,
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    with psycopg.connect(service.dsn) as connection:
        if damage == "missing":
            connection.execute(
                "UPDATE capstone_thread_attempts SET model_context_snapshot = NULL WHERE thread_id = %s",
                (thread_id,),
            )
        else:
            connection.execute(
                "UPDATE capstone_threads SET model_revision = 'changed' WHERE thread_id = %s",
                (thread_id,),
            )
    fresh = PostgresThreadService(service.dsn)
    assert fresh.claim_attempt("thread-worker", lease_seconds=30) is None
    assert fresh.snapshot(thread_id).current_attempt is None
    event = fresh.read_events(thread_id, 0).events[-1]
    assert event.event_type == "attempt_interrupted"
    assert event.payload["reason"] == "model_context_snapshot_unavailable"


@pytest.mark.parametrize("damage", ["object", "json_null", "context_id", "selection"])
def test_native_claim_never_treats_corrupt_model_metadata_as_an_empty_selection(
    postgres_thread_service, damage,
):
    from dataclasses import replace
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command

    service, thread_id = postgres_thread_service
    service.create_thread(replace(_snapshot(thread_id), active_model_context=None,
                                  active_grid_page_id=None, minimum_protocol_version=2))
    service.set_native_executor(native_executor())
    submission = command(service, thread_id, "send_message", "first", payload={"text": "Hello"})
    assert service.submit_command(submission).status == "accepted"
    with psycopg.connect(service.dsn) as connection:
        if damage in {"object", "json_null"}:
            connection.execute(
                "UPDATE capstone_thread_attempts SET model_context_snapshot = %s::jsonb WHERE thread_id = %s",
                ("{}" if damage == "object" else "null", thread_id),
            )
        elif damage == "context_id":
            connection.execute(
                "UPDATE capstone_thread_attempts SET model_context_id = 'ctx_stale' WHERE thread_id = %s",
                (thread_id,),
            )
        else:
            connection.execute(
                "UPDATE capstone_thread_attempts SET selection_revision = 'sel_stale' WHERE thread_id = %s",
                (thread_id,),
            )
    assert service.claim_attempt("worker", 30, implementation_family="native") is None
    assert service.snapshot(thread_id).current_attempt is None
    events = service.read_events(thread_id, 0).events
    assert all(event.event_type != "attempt_started" for event in events)
    assert events[-1].event_type == "attempt_interrupted"
    assert events[-1].payload["reason"] == "model_context_snapshot_unavailable"
    assert service.claim_attempt("worker", 30, implementation_family="native") is None
    work, = service.snapshot(thread_id).works
    following = command(service, thread_id, "send_message", "second", work_id=work["work_id"],
                        revision=work["revision"], payload={"text": "Continue"})
    assert service.submit_command(following).status == "accepted"
    successor = service.claim_attempt("worker", 30, implementation_family="native")
    assert successor is not None and successor.attempt.attempt_id != events[-1].attempt_id
    assert successor.instruction == "Continue"
    service.finish_attempt(successor, phase="completed", payload={"answer": "Ready"})


def test_postgres_application_transition_reconstructs_state_and_is_idempotent(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    transition = ThreadApplicationTransition(
        command={
            "schema": "capstone-command/1", "command_id": "cmd_case_1",
            "idempotency_key": "idem_case_1", "thread_id": thread_id,
            "run_id": "run_test_001", "kind": "case_execution_created",
            "expected_event_seq": 0, "payload": {"case_id": "demo"},
        },
        state={"case_execution": {"case_id": "demo", "status": "running"}},
        events=(ApplicationEvent("case_execution_created", {"case_id": "demo"}),),
    )
    accepted = service.apply_application_transition(transition)
    assert accepted.status == "accepted"
    assert service.apply_application_transition(transition) == accepted

    state_conflict = ThreadApplicationTransition(
        command=transition.command,
        state={"case_execution": {"case_id": "demo", "status": "completed"}},
        events=transition.events,
    )
    assert service.apply_application_transition(state_conflict).rejection == "idempotency_conflict"

    events_conflict = ThreadApplicationTransition(
        command=transition.command,
        state=transition.state,
        events=(ApplicationEvent("case_execution_changed", {"case_id": "demo"}),),
    )
    assert service.apply_application_transition(events_conflict).rejection == "idempotency_conflict"

    fresh = PostgresThreadService(service.dsn)
    assert fresh.snapshot(thread_id).application_state == transition.state
    assert fresh.read_events(thread_id, 0).events[-1].event_type == "case_execution_created"


def test_postgres_serializes_terminal_writes_and_rejects_former_owner(postgres_thread_service):
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import replace
    from threading import Barrier

    from capstone_agent.thread_service import ThreadExecutionError

    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    former = service.claim_attempt('worker-a', 30)
    service.append_runtime_event(former, event_type='attempt_worker_diagnostic',
        payload={'stage': 'worker_execution'}, visibility='diagnostic')
    with service._connect() as connection:
        connection.execute(
            'UPDATE capstone_thread_attempts SET lease_token=%s WHERE attempt_id=%s',
            ('replacement-owner', former.attempt.attempt_id))
    owner = replace(former, lease_token='replacement-owner')
    assert service.interrupt_expired_attempts() == 0

    with pytest.raises(ThreadExecutionError):
        service.finish_attempt(former, phase='completed', payload={'answer': 'Former owner'})

    barrier = Barrier(2)

    def settle(answer):
        barrier.wait(timeout=5)
        try:
            service.finish_attempt(owner, phase='completed', payload={'answer': answer})
        except ThreadExecutionError:
            return None
        return answer

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(settle, ['First result', 'Second result']))
    winner, = [result for result in results if result is not None]
    terminal, = [event for event in service.read_events(thread_id, 0).events
                 if event.event_type == 'attempt_completed']
    assert terminal.payload['answer'] == winner
    replayed = service.finish_attempt(owner, phase='completed', payload={'answer': winner})
    assert replayed.current_attempt is None
    assert len([event for event in service.read_events(thread_id, 0).events
                if event.event_type == 'attempt_completed']) == 1


@pytest.mark.parametrize('worker_returns', [True, False])
def test_native_recovery_observes_bound_result_without_settling_attempt(postgres_thread_service, worker_returns):
    from hashlib import sha256
    from types import SimpleNamespace

    from capstone_agent.native_owner_recovery import observe_lost_contact

    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt('native-owner', 30)
    attempt_id = claim.attempt.attempt_id
    task_id = 'pi-' + sha256((attempt_id + '\0conversation').encode()).hexdigest()
    identity = {'engine': 'pi', 'config_revision': 'test'}
    service.append_runtime_event(claim, event_type='runtime_event', payload={
        'task_id': task_id, 'parent_attempt_id': attempt_id, 'entrypoint': 'delegated',
        'goal_id': 'conversation', 'child_status': 'started', 'executor_identity': identity,
        'route_source': 'native_conversation',
    }, visibility='diagnostic')

    def expire():
        with service._connect() as connection:
            connection.execute('UPDATE capstone_thread_attempts SET lease_deadline=clock_timestamp() '
                               "- interval '1 second' WHERE attempt_id=%s", (attempt_id,))

    def read(task, parent, executor):
        assert (task, parent, executor) == (task_id, attempt_id, identity)
        return SimpleNamespace(status='completed')

    def contacted(*args):
        assert service.renew_attempt(claim, 30)
        return read(*args)

    expire()
    assert observe_lost_contact(service, SimpleNamespace(observe_terminal_task=contacted)) == 0
    expire()
    unknown = SimpleNamespace(observe_terminal_task=lambda *_: None)
    assert observe_lost_contact(service, unknown) == 1
    assert service.interrupt_expired_attempts() == 0
    assert service.snapshot(thread_id).current_attempt.attempt_id == attempt_id
    with service._connect() as connection:
        connection.execute("""UPDATE capstone_thread_events SET occurred_at=clock_timestamp() - interval '61 seconds'
                              WHERE thread_id=%s AND event_type='attempt_native_recovery_checked'""", (thread_id,))
    missing_status = SimpleNamespace(observe_terminal_task=lambda *_: SimpleNamespace())
    assert observe_lost_contact(service, missing_status) == 1
    with service._connect() as connection:
        connection.execute("""UPDATE capstone_thread_events SET occurred_at=clock_timestamp() - interval '61 seconds'
                              WHERE thread_id=%s AND event_type='attempt_native_recovery_checked'""", (thread_id,))
    confirmed = SimpleNamespace(observe_task_contact=lambda *_: 'admitted', observe_terminal_task=read)
    assert observe_lost_contact(service, confirmed) == 1
    assert service.interrupt_expired_attempts() == 0
    with service._connect() as connection:
        connection.execute("""UPDATE capstone_thread_events SET occurred_at=clock_timestamp() - interval '61 seconds'
                              WHERE thread_id=%s AND event_type='attempt_native_recovery_checked'""", (thread_id,))
    assert observe_lost_contact(service, SimpleNamespace(observe_terminal_task=read)) == 1
    assert observe_lost_contact(service, SimpleNamespace(observe_terminal_task=read)) == 0
    public = [event.payload for event in service.read_events(thread_id, 0).events
              if event.event_type == 'attempt_native_result_observed']
    assert public == [{'status': 'unknown'}, {'status': 'admitted'}, {'status': 'completed'}]
    if worker_returns:
        assert service.renew_attempt(claim, 30)
        assert service.interrupt_expired_attempts() == 0
        service.finish_attempt(claim, phase='completed', payload={'answer': 'Original context verified'})
    else:
        assert service.interrupt_expired_attempts() == 1
        assert service.snapshot(thread_id).current_attempt is None
        assert service.interrupt_expired_attempts() == 0
        settled = [event for event in service.read_events(thread_id, 0).events
                   if event.event_type == 'attempt_interrupted']
        assert settled[-1].payload['reason'] == 'native_terminal_confirmed'
    assert service.native_recovery_candidates() == []


@pytest.mark.parametrize('confirmation', ['worker_exit', 'native_receipt'])
@pytest.mark.parametrize('delivery_format, damaged', [
    ('plain', False), ('plain', True), ('formal-and-core/1', True), ('formal-and-core/1', False)])
def test_recover_native_delivery_after_confirmed_worker_exit(postgres_thread_service, confirmation, delivery_format, damaged):
    from hashlib import sha256
    from types import SimpleNamespace
    from concurrent.futures import ThreadPoolExecutor

    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.native_artifact_projection import artifact_object_key, native_artifact_page
    from capstone_agent.native_owner_recovery import observe_lost_contact, recover_exited_native_deliveries
    from capstone_agent.pi_delegation import PiTaskResult

    service, thread_id = postgres_thread_service
    service._material_objects = MemoryObjectStore()
    service.create_thread(_snapshot(thread_id))
    service.submit_command(_command(thread_id))
    claim = service.claim_attempt('native-owner', 30)
    attempt_id = claim.attempt.attempt_id
    task_id = 'pi-' + sha256((attempt_id + '\0conversation').encode()).hexdigest()
    identity = {'engine': 'pi', 'config_revision': 'test'}
    service.append_runtime_event(claim, event_type='runtime_event', payload={
        'task_id': task_id, 'parent_attempt_id': attempt_id, 'entrypoint': 'delegated',
        'goal_id': 'conversation', 'child_status': 'started', 'executor_identity': identity,
        'route_source': 'native_conversation', 'delivery_recovery_format': delivery_format,
    }, visibility='diagnostic')
    digest = sha256(b'report').hexdigest()
    file_id = 'file-' + sha256(b'report.md').hexdigest()[:16] + '-' + digest
    sibling_id = 'file-' + sha256(b'appendix.md').hexdigest()[:16] + '-' + digest
    artifact = {'artifact_id': file_id, 'task_id': task_id, 'parent_attempt_id': attempt_id,
                'kind': 'workspace_file', 'metadata': {'path': 'report.md', 'sha256': digest, 'size_bytes': 6}}
    sibling = {**artifact, 'artifact_id': sibling_id, 'metadata': {**artifact['metadata'], 'path': 'appendix.md'}}
    raw = '{"summary":"unfinished","answer":' if damaged else 'Recovered delivery'
    if not damaged and delivery_format == 'formal-and-core/1':
        raw = '<capstone-answer>Recovered delivery</capstone-answer>'
    result = PiTaskResult(task_id, attempt_id, identity, 'completed', raw, (), (artifact, sibling), {})
    def read_file(task, artifact_id, *, expected_sha256, expected_size):
        assert artifact_id in {file_id, sibling_id}
        assert (task, expected_sha256, expected_size) == (task_id, digest, 6)
        return b'report'

    executor = SimpleNamespace(observe_terminal_task=lambda *_: result, read_artifact=read_file)

    assert recover_exited_native_deliveries(service, executor) == 0
    if confirmation == 'worker_exit':
        service.append_runtime_event(claim, event_type='attempt_worker_diagnostic',
                                     payload={'error_code': 'worker_execution_failed'}, visibility='diagnostic')
    else:
        with service._connect() as connection:
            connection.execute("""UPDATE capstone_thread_attempts SET lease_deadline=clock_timestamp() - interval '1 second'
                                  WHERE attempt_id=%s""", (attempt_id,))
        assert observe_lost_contact(service, executor) == 1
    assert service.interrupt_expired_attempts() == 1
    invalid_transfer = SimpleNamespace(observe_terminal_task=lambda *_: result,
        read_artifact=lambda task, artifact_id, **kwargs: b'broken' if artifact_id == file_id else b'report')
    assert recover_exited_native_deliveries(service, invalid_transfer) == 0
    retained, = native_artifact_page(service, thread_id, attempt_id)['artifacts']
    assert retained['file_name'] == 'appendix.md'
    assert all(event.event_type != 'attempt_delivery_recovered' for event in service.read_events(thread_id, 0).events)
    with service._connect() as connection:
        connection.execute("""UPDATE capstone_thread_events SET occurred_at=clock_timestamp() - interval '61 seconds'
                              WHERE thread_id=%s AND event_type='attempt_native_delivery_checked'""", (thread_id,))
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(lambda _: recover_exited_native_deliveries(service, executor), range(2))) == [0, 1]
    assert recover_exited_native_deliveries(service, executor) == 0
    events = service.read_events(thread_id, 0).events
    assert [event.event_type for event in events if event.event_type in {
        'attempt_interrupted', 'attempt_completed', 'attempt_delivery_recovered',
    }] == ['attempt_interrupted', 'attempt_delivery_recovered']
    public = events[-1].payload
    # Recovery persisted and verified both files. An unreadable answer may
    # report those files but must not certify completion or expose the envelope.
    expected = '本次已保存过程文件。请打开本条回复下方的文件卡片查看。最终结果仍需确认。'
    assert public['answer'] == (expected if damaged else 'Recovered delivery')
    if damaged:
        assert raw not in public['answer']
        assert public['admission']['mode'] == 'limited'
        assert 'answer_core_summary' not in public and 'work_fulfillment' not in public
    published = native_artifact_page(service, thread_id, attempt_id, include_presentation=False)['artifacts']
    assert {item['file_name'] for item in published} == {'report.md', 'appendix.md'}
    assert all(service._material_objects.get(artifact_object_key(item), 6) == b'report' for item in published)


@pytest.mark.parametrize("observation", ["delivered", "unrelated"])
def test_prior_table_reuse_checks_this_attempt_in_postgres(postgres_thread_service, observation):
    from test_product_delivery_gate import _check_continuation_delivery
    service, thread_id = postgres_thread_service
    _check_continuation_delivery(observation, thread_id, service)


def test_native_delivery_scan_prioritizes_unchecked_attempts(postgres_thread_service, request):
    from hashlib import sha256

    service, thread_id = postgres_thread_service
    children = []

    def remove_recovery_fixtures():
        with service._connect() as connection:
            connection.execute("DELETE FROM capstone_threads WHERE thread_id = ANY(%s)", (children,))

    request.addfinalizer(remove_recovery_fixtures)

    def lose_contact(suffix):
        thread = thread_id + '_' + suffix
        run_id = 'run_recovery_' + thread
        document = _snapshot(thread).to_document()
        document['run']['run_id'] = run_id
        service.create_thread(ThreadSnapshot.from_document(document))
        children.append(thread)
        assert service.submit_command({**_command(thread), 'run_id': run_id,
                                       'command_id': 'cmd_' + suffix}).status == 'accepted'
        claim = service.claim_attempt('native-owner', 30)
        attempt = claim.attempt.attempt_id
        service.append_runtime_event(claim, event_type='runtime_event', visibility='diagnostic', payload={
            'task_id': 'pi-' + sha256((attempt + '\0conversation').encode()).hexdigest(),
            'parent_attempt_id': attempt, 'goal_id': 'conversation', 'child_status': 'started',
            'executor_identity': {'engine': 'pi'}, 'route_source': 'native_conversation',
            'delivery_recovery_format': 'plain',
        })
        service.finish_attempt(claim, phase='failed', payload={
            'error_code': 'native_transport_timeout', 'outcome': {'execution_state': 'unknown'}})
        return attempt

    first = lose_contact('first')
    second = lose_contact('second')
    candidates = service.native_delivery_recovery_candidates()
    assert [item['attempt_id'] for item in candidates] == [first, second]
    for item in candidates:
        service.record_native_delivery_recovery(item, 'unavailable', None, [])
    third = lose_contact('third')
    assert [item['attempt_id'] for item in service.native_delivery_recovery_candidates()] == [third]
    with service._connect() as connection:
        connection.execute("""UPDATE capstone_thread_events
            SET occurred_at=clock_timestamp() - interval '61 seconds'
            WHERE attempt_id IN (%s, %s) AND event_type='attempt_native_delivery_checked'""", (first, second))
    selected = service.native_delivery_recovery_candidates()
    assert selected[0]['attempt_id'] == third
    assert len(selected) == 2


@pytest.mark.parametrize('workflow', ['goal', 'paused_goal', 'mission', 'conversation', 'changed_conversation'])
@pytest.mark.parametrize('phase', ['interrupted', 'failed'])
@pytest.mark.parametrize('terminal', ['completed', 'failed', 'cancelled'])
def test_recovered_native_delivery_restores_only_the_exact_workflow(postgres_thread_service, workflow, phase, terminal):
    _recover_native_workflow(postgres_thread_service, workflow, phase, terminal)


@pytest.mark.parametrize("phase", ["interrupted", "failed"])
def test_unconfirmed_native_recovery_keeps_applied_instructions_and_open_work(postgres_thread_service, phase):
    _recover_native_workflow(postgres_thread_service, "conversation", phase, "completed", malformed=True)


def _recover_native_workflow(postgres_thread_service, workflow, phase, terminal, *, malformed=False):
    from dataclasses import replace
    from hashlib import sha256
    from types import SimpleNamespace

    from capstone_agent.goal_continuation import drain_goal_continuations
    from capstone_agent.native_owner_recovery import recover_exited_native_deliveries
    from capstone_agent.pi_delegation import PiTaskResult
    from capstone_agent.session_goal_plan import drain_goal_step_reviews, drain_initial_goal_plans
    from capstone_agent.workspace_scope import DEFAULT_WORKSPACE
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command, save_work

    service, thread_id = postgres_thread_service
    service.create_thread(replace(_snapshot(thread_id), active_model_context=None,
                                  active_grid_page_id=None, minimum_protocol_version=2))
    native = native_executor()
    native.capability.update(instruction_schemas=['capstone-native-instruction/1'],
                             execution_authority_schemas=['capstone-execution-authority/1'], instruction_limit=128)
    service.set_native_executor(native)
    if workflow in {'mission', 'conversation', 'changed_conversation'}:
        if workflow == 'mission':
            service.attach_mission(DEFAULT_WORKSPACE, 'mission_test', {'thread_id': thread_id})
        receipt = service.submit_command(command(service, thread_id, 'send_message', 'mission_origin',
                                                  payload={'text': 'Organize the mission'}))
    else:
        work = save_work(service, thread_id)
        receipt = service.submit_command(command(service, thread_id, 'start_goal', 'goal_start',
            work_id=work['work_id'], revision=work['revision'], payload={
                'objective': work['goal'], 'max_attempts': 2, 'deadline_at': '2099-01-01T00:00:00Z'}))
        assert drain_initial_goal_plans(service, planner=lambda _: {
            'schema': 'capstone-session-goal-plan/1',
            'criteria': ['Verified report'],
            'steps': [{'instruction': 'Check source', 'expected_result': 'Source receipt'},
                      {'instruction': 'Write report', 'expected_result': 'Saved report', 'depends_on': []}],
        }) == 1
    assert receipt.status == 'accepted'
    claim = service.claim_attempt('native-owner', 30)
    if workflow in {'conversation', 'changed_conversation'}:
        work, = service.snapshot(thread_id).works
        assert service.submit_command(command(service, thread_id, 'queue_instruction', 'after_exit',
            work_id=work['work_id'], revision=work['revision'], payload={'text': 'Independent follow-up'})).status == 'accepted'
    attempt_id = claim.attempt.attempt_id
    task_id = 'pi-' + sha256((attempt_id + '\0conversation').encode()).hexdigest()
    identity = {'engine': 'pi'}
    from capability_agent.runtime.work_graph import digest
    owner = digest([DEFAULT_WORKSPACE, attempt_id, task_id])
    content = digest([task_id, claim.instruction])
    service.append_runtime_event(claim, event_type='runtime_event', payload={
        'task_id': task_id, 'parent_attempt_id': attempt_id, 'entrypoint': 'delegated',
        'goal_id': 'conversation', 'child_status': 'started', 'executor_identity': identity,
        'route_source': 'native_conversation', 'delivery_recovery_format': 'plain',
        'instruction_digest': content, 'work_owner': owner,
    }, visibility='diagnostic')
    if phase == 'interrupted':
        service.append_runtime_event(claim, event_type='attempt_worker_diagnostic',
                                     payload={'error_code': 'worker_execution_failed'}, visibility='diagnostic')
        assert service.interrupt_expired_attempts() == 1
    else:
        service.finish_attempt(claim, phase='failed', payload={
            'error_code': 'native_transport_timeout', 'answer': 'The executor connection was lost',
            'outcome': {'execution_state': 'unknown'}})
    if workflow == 'paused_goal':
        work, = service.snapshot(thread_id).works
        assert service.submit_command(command(service, thread_id, 'pause_goal', 'pause_after_exit',
            work_id=work['work_id'], revision=work['revision'])).status == 'accepted'
    if workflow == 'changed_conversation':
        work, = service.snapshot(thread_id).works
        receipt = service.submit_command(command(service, thread_id, 'send_message', 'explicit_followup',
            work_id=work['work_id'], revision=work['revision'], payload={'text': 'New user instruction'}))
        assert receipt.status == 'accepted'
    failure = {'code': 'runtime_failed', 'phase': 'execution'} if terminal == 'failed' else None
    work_receipt = None
    body = '{"answer":"UNPUBLISHED"' if malformed else 'Source checked'
    if workflow in {'conversation', 'changed_conversation'} and terminal == 'completed':
        work_receipt = dict(schema='work-receipt/1', owner=owner,
                       revision=1, through=127, answer=digest(body), outcome='limited',
                       limits=digest(['a', 'b', 'c']), gaps={'question': 3})
        if malformed:
            work_receipt.update(outcome='complete', limits=digest([]), gaps={})
        if phase == 'interrupted':
            work_receipt.update(schema='work-receipt/2',
                                applied=[dict(id=task_id, revision=1, through=1, content=content)])
    result = PiTaskResult(task_id, attempt_id, identity, terminal,
                          body if terminal == 'completed' else '', (), (), {}, failure=failure,
                          work_receipt=work_receipt)
    executor = SimpleNamespace(observe_terminal_task=lambda *_: result)
    assert recover_exited_native_deliveries(service, executor) == 1
    assert recover_exited_native_deliveries(service, executor) == 0
    if work_receipt:
        recovered, = [e for e in service.read_events(thread_id, 0).events
                      if e.event_type == 'attempt_delivery_recovered']
        assert 'work_fulfillment' not in recovered.payload and 'work_receipt' not in str(recovered.payload)
        if workflow == 'conversation':
            state = recovered.payload['work']['task_state']
            if phase == 'interrupted':
                assert state['instruction_application']['through'] == 127
            assert 'work_application' not in recovered.payload and content not in str(recovered.payload)
            if malformed:
                assert 'UNPUBLISHED' not in str(recovered.payload)
                assert recovered.payload['delivery_status'] == 'limited'
                assert recovered.payload['limitation_code'] == 'reader_answer_unconfirmed'
            assert state['fulfillment'] == {'outcome': 'limited', 'gap_count': 1 if malformed else 3}
            assert state['open_items'] == [{'kind': 'work_incomplete', 'reason': 'limited'}]
            assert state['execution']['phase'] == 'completed' and state['acceptance'] == 'undecided'
        else:
            assert 'work' not in recovered.payload
    if workflow == 'conversation':
        successor = service.claim_attempt('native-owner', 30)
        assert successor is not None
        assert successor.instruction == 'Independent follow-up'
        return
    if workflow == 'changed_conversation':
        successor = service.claim_attempt('native-owner', 30)
        assert successor.instruction == 'New user instruction'
        assert successor.attempt.attempt_id == receipt.target['attempt_id']
        return
    work, = service.snapshot(thread_id).works
    if terminal != 'completed':
        events = service.read_events(thread_id, 0).events
        observed, = [event for event in events if event.event_type == 'attempt_native_terminal_observed']
        assert observed.payload['status'] == terminal
        if workflow == 'goal':
            assert work['goal_mode']['state'] == 'ready'
            assert drain_goal_continuations(service) == 1
            assert service.claim_attempt('native-owner', 30).instruction == 'Write report'
        elif workflow == 'paused_goal':
            assert work['goal_mode']['reason'] == 'user_pause'
        else:
            assert work['status'] == phase
        return
    if workflow == 'mission':
        assert work['status'] == 'completed'
        assert work['latest_attempt_id'] == attempt_id
    elif workflow == 'paused_goal':
        assert work['goal_mode']['reason'] == 'user_pause'
        assert 'goal_step_review' not in work
    else:
        assert work['goal_mode']['reason'] == 'goal_review_pending'
        assert drain_goal_continuations(service) == 0

        def review(goal, plan, delivery):
            assert delivery['attempt_id'] == attempt_id and delivery['answer'] == 'Source checked'
            return {'schema': 'capstone-work-goal-proposal/1', 'disposition': 'continue',
                    'summary': 'Source checked', 'next_instruction': 'Write report',
                    'waiting_reason': None, 'product_refs': []}

        assert drain_goal_step_reviews(service, reviewer=review) == 1
        assert drain_goal_step_reviews(service, reviewer=review) == 0
        assert drain_goal_continuations(service) == 1
        assert service.claim_attempt('native-owner', 30).instruction == 'Write report'


def test_postgres_initialize_acquires_advisory_lock_and_creates_hot_indexes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    statements: list[str] = []

    class FakeConn:
        def __enter__(self) -> FakeConn:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def execute(self, sql: str, *_args: object) -> MagicMock:
            statements.append(sql)
            return MagicMock()

    service = PostgresThreadService("fake-dsn")
    monkeypatch.setattr(service, "_connect", lambda: FakeConn())
    service.initialize()

    assert any("pg_advisory_xact_lock" in sql for sql in statements)
    joined = "\n".join(statements)
    assert "capstone_thread_events_attempt_seq_idx" in joined
    assert "capstone_thread_attempts_phase_lease_idx" in joined
    assert "capstone_thread_attempts_thread_id_idx" in joined


def test_postgres_attempt_mutations_lock_threads_before_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from capstone_agent.thread_protocol import AttemptSnapshot, ModelContextSnapshot
    from capstone_agent.thread_service import AttemptClaim

    def _claim() -> AttemptClaim:
        model_context = ModelContextSnapshot(
            id="ctx_1",
            model_id="ieee39",
            model_revision="rev1",
            implementation_family="native",
            selection_revision="sel1",
        )
        attempt = AttemptSnapshot(
            turn_id="turn_1",
            attempt_id="att_1",
            phase="running",
            target_model_context_id="ctx_1",
        )
        return AttemptClaim(
            thread_id="thr_lock_order",
            run_id="run_lock",
            attempt=attempt,
            kind="send_auto",
            instruction="hi",
            model_context_id="ctx_1",
            selection_revision="sel1",
            lease_token="lease_tok",
            model_context=model_context,
        )

    def _run_and_collect_lock_order(action: str) -> list[str]:
        lock_queries: list[str] = []

        class FakeConn:
            def __enter__(self) -> FakeConn:
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def execute(self, sql: str, *_args: object) -> MagicMock:
                if "FOR UPDATE" in sql:
                    lock_queries.append(sql)
                cur = MagicMock()
                cur.fetchone.return_value = None
                return cur

        service = PostgresThreadService("fake-dsn")
        monkeypatch.setattr(service, "_connect", lambda: FakeConn())
        with pytest.raises(Exception):
            if action == "append":
                service.append_runtime_event(_claim(), event_type="model_delta", payload={"text": "x"})
            elif action == "finish":
                service.finish_attempt(_claim(), phase="completed", payload={"answer": "ok"})
            else:
                service.release_attempt_for_domain(_claim(), "pandapower")
        return lock_queries

    for action in ("append", "finish", "release"):
        queries = _run_and_collect_lock_order(action)
        assert queries and "capstone_threads" in queries[0]
        assert "capstone_thread_attempts" not in queries[0]


def test_postgres_concurrent_claim_and_attempt_finish_do_not_deadlock(
    postgres_thread_service: tuple[PostgresThreadService, str],
) -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    service, thread_id = postgres_thread_service
    service.create_thread(_snapshot(thread_id))
    assert service.submit_command(_command(thread_id)).status == "accepted"
    claim = service.claim_attempt("worker-a", 30)
    assert claim is not None

    svc_a = PostgresThreadService(service.dsn)
    svc_b = PostgresThreadService(service.dsn)
    barrier = threading.Barrier(2)

    def worker_finish() -> None:
        barrier.wait(timeout=5)
        svc_a.append_runtime_event(claim, event_type="model_delta", payload={"text": "delta"})
        svc_a.finish_attempt(claim, phase="completed", payload={"answer": "done"})

    def worker_submit_and_claim() -> None:
        barrier.wait(timeout=5)
        svc_b.submit_command({
            **_command(thread_id),
            "command_id": "cmd_concurrent_next",
            "idempotency_key": "idem_concurrent_next",
            "kind": "cancel_live_attempt",
            "expected_event_seq": 2,
            "payload": {},
        })
        svc_b.claim_attempt("worker-b", 30)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_a = pool.submit(worker_finish)
        f_b = pool.submit(worker_submit_and_claim)
        f_a.result(timeout=10)
        f_b.result(timeout=10)
