"""Replay bounded races against Thread, WorkJournal and the published native receipt.

An executor descriptor grants the normal conversation queue. No model, provider,
gateway or external user data is used. All identities come from the actual ledger.
"""
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
from capstone_agent.continuation_resources import resource_reader_for
from capstone_agent.native_work import delivery_receipt
from capstone_agent.pi_delegation import PiTaskResult
from capstone_agent.thread_protocol import RunSnapshot, ThreadProtocolError, ThreadSnapshot
from capstone_agent.thread_service import InMemoryThreadService, ThreadExecutionError, _prepare_terminal_transition

THREAD = "thr_session_verify"
EXECUTOR = {"engine": "pi", "config_revision": "general-v1"}


def session():
    profiles = {}
    for role in ("direct_pi", "delegated_pi"):
        profiles[role] = dict(schema="capstone-resource-profile/1", profile_id=role, revision="a" * 64,
            role=role, resources=[], load_receipt=dict(schema="capstone-resource-adapter-check/1",
                status="passed", role=role, adapter_id="native-pi-resources/1", source_sha256="b" * 64,
                published_tool_ids=[], skills={}, tool_schema_hashes={}, descriptor_sha256=None))
    executor = SimpleNamespace(identity=EXECUTOR, capability=dict(
        capability_id="general-pi", enabled=True, available=True, operations=["answer"],
        task_schemas=["capstone-pi-task/1", "capstone-pi-task/2"], resource_profiles=profiles,
        native_tools=[], native_builtin_tools=[], native_context_schemas=["capstone-native-context/1"],
        instruction_schemas=["capstone-native-instruction/1"], instruction_limit=2,
        execution_authority_schemas=["capstone-execution-authority/1"]))
    service = InMemoryThreadService(ThreadSnapshot(THREAD, RunSnapshot("run_session", "open"),
                                                   None, None, None, 0, 0, minimum_protocol_version=2))
    service.set_native_executor(executor)
    return service


def command(service, kind, name):
    works = service.snapshot(THREAD).works
    work = works[0] if works else {"work_id": "new", "revision": 0}
    return dict(schema="capstone-command/2", command_id="cmd_" + name, idempotency_key="key_" + name,
                thread_id=THREAD, kind=kind, payload={"text": name},
                target=dict(kind="work", id=work["work_id"], expected_revision=work["revision"]))


def proof(root, first, committed):
    attempt = first.attempt.attempt_id
    task = "pi-" + sha256((attempt + "\0conversation").encode()).hexdigest()
    directory = root / "receipts" / "work" / task
    directory.mkdir(parents=True)
    journal = WorkJournal(directory / "events.sqlite3", THREAD, attempt)
    work = Work(journal, lambda: Access(THREAD, attempt, task, "granted", "version", {}))
    work.instruct(task, "first", scope={}, expected=0, source_text="first")
    if committed:
        work.instruct("cmd_change", "first\nchange", scope={}, expected=1, source_text="change")
    work.deliver(dict(text="Saved", outcome="complete", limits=[], refs=[]))
    assert journal.load() == journal.load(replay=True)
    req = SimpleNamespace(managed_workspace=THREAD, task_id=task, parent_attempt_id=attempt, instruction="first")
    result = PiTaskResult(task, attempt, EXECUTOR, "completed", "Saved", (), (), {},
                          work_receipt=delivery_receipt(root, req, "Saved"))
    return dict(answer=result.answer, work_application=result.applied_instructions(),
                work_fulfillment=result.fulfillment())


def readback(service):
    events = service.read_events(THREAD, 0).events
    return [(row.attempt_id, row.payload["answer"]) for row in events if row.event_type == "attempt_completed"]


def reject_old_resource(second, current):
    original = dict(schema="capstone-resource/1", resource_id="resource_" + "1" * 32, version=1,
                    thread_id=THREAD, file_name="input.csv", size_bytes=1, sha256="a" * 64)
    manifests = [dict(original, version=current["source"])] if current["granted"] else []
    claim = replace(second, submission={**second.submission, "_resource_manifests": manifests})
    reader = resource_reader_for(None, claim)
    try:
        list(reader(original))
    except ValueError as error:
        assert "not admitted" in str(error)
        return
    raise AssertionError("Historical resource was admitted despite changed scope")


def replay_session(states, root):
    service = session()
    assert service.submit_command(command(service, "send_message", "first")).status == "accepted"
    first = service.claim_attempt("worker_first", 60)
    assert first is not None
    initial = first.attempt.attempt_id
    submitted = receipt = second = None
    committed = False
    result = None

    for before, state in zip(states, states[1:]):
        if state["online"] != before["online"]:
            current = service.snapshot(THREAD)
            assert ThreadSnapshot.from_document(current.to_document()).works == current.works
        if state["submissions"] > before["submissions"]:
            if submitted is not None:
                prev = service.snapshot(THREAD)
                assert service.submit_command(submitted) == receipt and service.snapshot(THREAD) == prev
                return "replayed receipt"
            kind = "queue_instruction" if before["owner"] == 1 else "send_message"
            submitted = command(service, kind, "change")
            receipt = service.submit_command(submitted)
            assert receipt.status == "accepted"
        if state["row"] == "sending" and before["row"] != "sending":
            reservation = service.reserve_instruction(first, "cmd_change")
            assert reservation and reservation["state"] == "delivering"
        if state["committed"] and not before["committed"]:
            committed = True
        if state["applied"] and not state["committed"]:
            service.acknowledge_instruction(first, "cmd_change")
            prev = service.snapshot(THREAD)
            try:
                _prepare_terminal_transition(prev, first, "completed", proof(root, first, False))
            except ThreadProtocolError:
                assert prev == service.snapshot(THREAD)
                return "refused uncommitted update"
            raise AssertionError("Transport substituted for work acceptance")
        if state["other"] != before["other"]:
            prev = service.snapshot(THREAD)
            query = command(service, "inspect_work", "progress")
            observation = service.submit_command(query)
            assert observation.status == "accepted" and service.submit_command(query) == observation
            assert replace(prev, last_event_seq=prev.last_event_seq + 1) == service.snapshot(THREAD)
            event, = service.read_events(THREAD, prev.last_event_seq).events
            assert event.event_type == "work_progress_reported" and not event.attempt_id
            assert event.payload["through"] == prev.last_event_seq and event.payload["source_attempt_id"] == initial
            assert event.payload["phase"] == first.attempt.phase and event.payload["answer"]
            return "read left owner unchanged"
        if state["saved"] == 1 and before["saved"] == 0:
            service.finish_attempt(first, phase="completed", payload=proof(root, first, committed))
            snap = service.snapshot(THREAD)
            work = ThreadSnapshot.from_document(snap.to_document()).works[0]
            assert work["task_state"]["revision_ref"] == initial
            updates = work["task_state"]["instruction_application"]["updates"]
            assert readback(service) == [(initial, "Saved")] == readback(service)
            if committed:
                assert updates == [dict(id="cmd_change", revision=2, through=2)]
                result = "recovered committed update"
            else:
                assert updates == []
                result = "read original delivery twice"
            if before["row"] == "pending" and state["row"] == "absent":
                next_owner = service.claim_attempt("worker_second", 60)
                assert next_owner and next_owner.submission
                assert next_owner.submission["_instruction_command_id"] == "cmd_change"
                return "preserved successor"
        if state["owner"] == 2 and before["owner"] != 2:
            second = service.claim_attempt("worker_second", 60)
            assert second is not None and second.instruction == "change"
            assert second.attempt.attempt_id != initial
        if state["reused"] and (state["source"] != 1 or not state["granted"]):
            reject_old_resource(second, state)
            return "rejected old resource"
        if state["staleDispatch"]:
            prev = service.snapshot(THREAD)
            try:
                service.reserve_instruction(first, "cmd_change")
            except ThreadExecutionError:
                assert prev == service.snapshot(THREAD)
                return "denied expired lease"
            raise AssertionError("Retired owner remained active")
    if second is not None:
        service.finish_attempt(second, phase="completed", payload={"answer": "Changed"})
        assert service.snapshot(THREAD).current_attempt is None
        assert readback(service) == [(initial, "Saved"), (second.attempt.attempt_id, "Changed")]
        return "finished pending instruction"
    return result


def compare_session(traces):
    expected = {"retry": "replayed receipt", "drop": "preserved successor",
                "ack": "refused uncommitted update", "scope": "read left owner unchanged",
                "lease": "denied expired lease", "old": "recovered committed update",
                "reuse": "rejected old resource", "reply": "read original delivery twice",
                "strand": "finished pending instruction"}
    assert set(expected) == set(traces)
    for fault, states in traces.items():
        # The Thread freezes a profile, even though there is no model dispatch.
        # Do not depend on or propagate operator credentials or configuration.
        with TemporaryDirectory() as name, patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-test"}, clear=True):
            actual = replay_session(states, Path(name))
            assert actual == expected[fault], (fault, actual)
            print(f"Session {fault} -> {actual}")
