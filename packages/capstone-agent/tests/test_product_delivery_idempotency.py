"""Idempotent single-seal publication and running-preview isolation (PD2, PD3, PD4)."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import threading
import time
from types import SimpleNamespace

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.delegated_runtime import DelegatedRuntime
from capstone_agent.native_artifact_projection import project_native_artifact_capture
from capstone_agent.native_product_roles import file_artifact_id
from capstone_agent.pi_delegation import PiArtifactTransportUnavailable, PiTaskRequest
from capstone_agent.request_intent import NodeControl
from capstone_agent.thread_service import InMemoryThreadService, PostgresThreadService
from test_native_artifact_projection import claim as projection_claim
from test_thread_postgres import _snapshot
from test_thread_work_execution import command


def _memory_service_with_running_claim(thread_id: str = "thr_pd_idem"):
    from test_enterprise_normal_chat import native_executor

    snapshot = replace(
        _snapshot(thread_id),
        active_model_context=None,
        active_grid_page_id=None,
        minimum_protocol_version=2,
    )
    service = InMemoryThreadService(snapshot)
    service.set_native_executor(native_executor())
    service.set_material_store(MemoryObjectStore())
    receipt = service.submit_command(
        command(service, thread_id, "send_message", "pd_idem_1", payload={"text": "Generate outputs"})
    )
    assert receipt.status == "accepted"
    claim = service.claim_attempt("pd-worker", 60, "native")
    return service, thread_id, claim


def _artifact_descriptor(
    *,
    thread_id: str,
    run_id: str,
    turn_id: str,
    attempt_id: str,
    file_name: str,
    content: bytes,
    source_status: str,
    presentation_role: str | None = None,
    task_id: str = "pi-task-idem",
) -> dict:
    digest = sha256(content).hexdigest()
    host_id = file_artifact_id(file_name, digest)
    public_id = "file-" + sha256((task_id + "\0" + host_id).encode()).hexdigest()[:16] + "-" + digest
    descriptor = {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": thread_id,
        "run_id": run_id,
        "turn_id": turn_id,
        "attempt_id": attempt_id,
        "work_id": "work_idem",
        "producer_attempt_id": attempt_id,
        "task_snapshot_id": "snap_idem",
        "goal_revision": 1,
        "task_id": task_id,
        "artifact_id": public_id,
        "host_artifact_id": host_id,
        "executor_identity_sha256": "0" * 64,
        "source_status": source_status,
        "file_name": file_name,
        "media_type": "text/csv" if file_name.endswith(".csv") else "text/markdown",
        "sha256": digest,
        "size_bytes": len(content),
        "download_url": f"/api/v1/threads/{thread_id}/attempts/{attempt_id}/artifacts/{public_id}",
    }
    if presentation_role is not None:
        descriptor["presentation_role"] = presentation_role
    return descriptor


def test_running_capture_projection_strips_primary_role_pd3():
    request = PiTaskRequest("task_pd3", "attempt_files", "direct", "Report", (), (), {"engine": "pi"}, 10)
    digest = sha256(b"running preview bytes").hexdigest()
    primary_event = {
        "type": "native_artifact_captured",
        "schema": "capstone-pi-artifact-capture/1",
        "task_id": request.task_id,
        "parent_attempt_id": request.parent_attempt_id,
        "executor_identity": {"engine": "pi"},
        "artifact": {
            "artifact_id": file_artifact_id("ranking.csv", digest),
            "task_id": request.task_id,
            "parent_attempt_id": request.parent_attempt_id,
            "kind": "workspace_file",
            "metadata": {
                "path": "ranking.csv",
                "sha256": digest,
                "size_bytes": len(b"running preview bytes"),
                "presentation_role": "primary",
            },
        },
    }
    projected = project_native_artifact_capture(projection_claim(), request, primary_event)[0]
    assert projected["source_status"] == "running"
    assert "presentation_role" not in projected
    assert projected.get("presentation_role") is None

    support_event = {
        **primary_event,
        "artifact": {
            **primary_event["artifact"],
            "metadata": {
                **primary_event["artifact"]["metadata"],
                "presentation_role": "support",
            },
        },
    }
    projected_support = project_native_artifact_capture(projection_claim(), request, support_event)[0]
    assert projected_support["source_status"] == "running"
    assert projected_support["presentation_role"] == "support"


def test_append_runtime_event_dedupes_identical_completed_artifact_pd4():
    service, thread_id, claim = _memory_service_with_running_claim()
    artifact = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    first = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": artifact}
    )
    second = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": dict(artifact)}
    )
    assert second == first
    assert second.event_id == first.event_id
    assert second.event_seq == first.event_seq
    public_artifacts = [
        event
        for event in service.read_events(thread_id, 0).events
        if event.event_type == "native_artifact_published" and event.visibility == "public"
    ]
    assert len(public_artifacts) == 1
    assert public_artifacts[0].payload["artifact"]["presentation_role"] == "primary"


def test_running_then_completed_then_duplicate_completed_emits_two_events():
    service, thread_id, claim = _memory_service_with_running_claim("thr_pd_run_done")
    running_artifact = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="running",
        presentation_role="primary",
    )
    completed_artifact = {
        **running_artifact,
        "source_status": "completed",
        "presentation_role": "primary",
    }

    ev_running = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": running_artifact}
    )
    assert ev_running.payload["artifact"]["source_status"] == "running"
    assert ev_running.payload["artifact"].get("presentation_role") is None
    assert "presentation_role" not in ev_running.payload["artifact"]

    ev_completed = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": completed_artifact}
    )
    assert ev_completed.event_seq > ev_running.event_seq
    assert ev_completed.payload["artifact"]["source_status"] == "completed"
    assert ev_completed.payload["artifact"]["presentation_role"] == "primary"

    ev_duplicate = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": dict(completed_artifact)}
    )
    assert ev_duplicate == ev_completed

    public_artifacts = [
        event
        for event in service.read_events(thread_id, 0).events
        if event.event_type == "native_artifact_published" and event.visibility == "public"
    ]
    assert len(public_artifacts) == 2
    assert [
        (ev.payload["artifact"]["source_status"], ev.payload["artifact"].get("presentation_role"))
        for ev in public_artifacts
    ] == [
        ("running", None),
        ("completed", "primary"),
    ]


def test_second_distinct_terminal_primary_demoted_to_support_pd2():
    service, thread_id, claim = _memory_service_with_running_claim("thr_pd_demote")
    first_primary = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    second_primary = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="report.md",
        content=b"# Summary Report\n",
        source_status="completed",
        presentation_role="primary",
    )

    ev1 = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": first_primary}
    )
    ev2 = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": second_primary}
    )
    assert ev1.payload["artifact"]["presentation_role"] == "primary"
    assert ev2.payload["artifact"]["presentation_role"] == "support"

    # Replaying the 2nd primary must return the already-demoted event (PD4 + PD2).
    ev2_replay = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": dict(second_primary)}
    )
    assert ev2_replay == ev2

    public_artifacts = [
        event
        for event in service.read_events(thread_id, 0).events
        if event.event_type == "native_artifact_published" and event.visibility == "public"
    ]
    assert len(public_artifacts) == 2
    assert [
        (ev.payload["artifact"]["file_name"], ev.payload["artifact"].get("presentation_role"))
        for ev in public_artifacts
    ] == [
        ("ranking.csv", "primary"),
        ("report.md", "support"),
    ]


def test_delegated_runtime_publish_artifact_descriptors_dedupes_in_memory(monkeypatch):
    from capstone_agent import native_artifact_projection as projection

    publish_calls = []

    def fake_publish(store, executor, artifact, **kwargs):
        publish_calls.append(artifact["artifact_id"])
        return {"size_bytes": artifact["size_bytes"], "sha256": artifact["sha256"]}

    monkeypatch.setattr(projection, "publish_native_artifact", fake_publish)

    runtime = DelegatedRuntime.__new__(DelegatedRuntime)
    runtime._claim = object()
    runtime._artifact_store = object()
    runtime._executor = object()
    runtime.runtime_mode = "capstone"
    runtime._emit = lambda callback, payload: callback(payload)

    desc_primary = _artifact_descriptor(
        thread_id="thr_dr",
        run_id="run_dr",
        turn_id="turn_dr",
        attempt_id="attempt_dr",
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    desc_dup = dict(desc_primary)
    desc_support = _artifact_descriptor(
        thread_id="thr_dr",
        run_id="run_dr",
        turn_id="turn_dr",
        attempt_id="attempt_dr",
        file_name="power_long.csv",
        content=b"ts,mw\n0,1.0\n",
        source_status="completed",
        presentation_role="support",
    )

    events = []
    runtime._publish_artifact_descriptors(
        [desc_primary, desc_dup, desc_support],
        "pi-task-idem",
        events.append,
        NodeControl(lambda: None, time.monotonic() + 5),
    )
    # Calling again with identical descriptors must also be skipped in memory.
    runtime._publish_artifact_descriptors(
        [dict(desc_primary), dict(desc_support)],
        "pi-task-idem",
        events.append,
        NodeControl(lambda: None, time.monotonic() + 5),
    )

    assert len(events) == 2
    assert publish_calls == [desc_primary["artifact_id"], desc_support["artifact_id"]]
    assert [e["payload"]["artifact"]["file_name"] for e in events] == ["ranking.csv", "power_long.csv"]


def test_delegated_runtime_transient_retry_still_publishes_once(monkeypatch):
    from capstone_agent import native_artifact_projection as projection

    attempts = []

    def flaky_publish(store, executor, artifact, **kwargs):
        attempts.append(artifact["artifact_id"])
        if len(attempts) == 1:
            raise PiArtifactTransportUnavailable("temporary drop")
        return {"size_bytes": artifact["size_bytes"], "sha256": artifact["sha256"]}

    monkeypatch.setattr(projection, "publish_native_artifact", flaky_publish)

    runtime = DelegatedRuntime.__new__(DelegatedRuntime)
    runtime._claim = object()
    runtime._artifact_store = object()
    runtime._executor = object()
    runtime.runtime_mode = "capstone"
    runtime._emit = lambda callback, payload: callback(payload)

    desc = _artifact_descriptor(
        thread_id="thr_retry",
        run_id="run_retry",
        turn_id="turn_retry",
        attempt_id="attempt_retry",
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    events = []
    runtime._publish_artifact_descriptors(
        [desc, dict(desc)],
        "pi-task-idem",
        events.append,
        NodeControl(lambda: None, time.monotonic() + 5),
    )
    published = [e for e in events if e.get("event_type") == "native_artifact_published"]
    assert len(published) == 1
    assert len(attempts) == 2


def test_delegated_runtime_incremental_transfers_dedupes_identical_running_captures(monkeypatch):
    from capstone_agent import native_artifact_projection as projection

    publish_calls = []

    def fake_publish(store, executor, artifact, **kwargs):
        publish_calls.append(artifact["artifact_id"])
        return {"size_bytes": artifact["size_bytes"], "sha256": artifact["sha256"]}

    monkeypatch.setattr(projection, "publish_native_artifact", fake_publish)

    runtime = DelegatedRuntime.__new__(DelegatedRuntime)
    runtime._claim = object()
    runtime._artifact_store = object()
    runtime._executor = object()
    runtime.runtime_mode = "capstone"

    events = []
    first_done = threading.Event()

    def on_event(event):
        events.append(event)
        first_done.set()

    desc = _artifact_descriptor(
        thread_id="thr_inc",
        run_id="run_inc",
        turn_id="turn_inc",
        attempt_id="attempt_inc",
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="running",
        presentation_role=None,
    )
    control = NodeControl(lambda: None, time.monotonic() + 5)
    transfers = runtime._incremental_artifact_transfers(on_event, control)
    try:
        transfers.submit(desc)
        assert first_done.wait(timeout=3)
        transfers.submit(dict(desc))
        time.sleep(0.1)
    finally:
        transfers.close()

    assert len(events) == 1
    assert publish_calls == [desc["artifact_id"]]


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakePostgresConnection:
    """In-process fake connection for transactional PostgresThreadService parity testing."""

    def __init__(self, thread_row: dict, attempt_row: dict):
        self.thread_row = dict(thread_row)
        self.attempt_row = dict(attempt_row)
        self.event_rows: list[dict] = []

    def execute(self, sql: str, params=()):
        normalized = " ".join(sql.split())
        if normalized.startswith("SELECT * FROM capstone_threads WHERE thread_id = %s FOR UPDATE"):
            return _FakeCursor([self.thread_row] if params[0] == self.thread_row["thread_id"] else [])
        if normalized.startswith("SELECT * FROM capstone_thread_attempts WHERE attempt_id = %s"):
            match = (
                params[0] == self.attempt_row["attempt_id"]
                and params[1] == self.attempt_row["thread_id"]
                and params[2] == self.attempt_row["lease_token"]
                and self.attempt_row["phase"] == "running"
            )
            return _FakeCursor([self.attempt_row] if match else [])
        if (
            "FROM capstone_thread_events" in normalized
            and "native_artifact_published" in normalized
        ):
            tid, aid = params[0], params[1]
            rows = [
                row
                for row in self.event_rows
                if row["thread_id"] == tid
                and row["attempt_id"] == aid
                and row["event_type"] == "native_artifact_published"
                and row["visibility"] == "public"
            ]
            rows.sort(key=lambda r: r["event_seq"])
            return _FakeCursor(rows)
        if normalized.startswith("UPDATE capstone_threads SET last_event_seq = %s WHERE thread_id = %s"):
            self.thread_row["last_event_seq"] = params[0]
            return _FakeCursor([])
        raise AssertionError(f"Unexpected SQL in fake connection: {normalized}")


def test_postgres_append_runtime_event_enforces_pd2_pd3_pd4():
    service, thread_id, claim = _memory_service_with_running_claim("thr_pg_parity")
    snapshot = service.snapshot(thread_id)
    attempt_doc = snapshot.current_attempt.to_document()
    thread_row = {
        "thread_id": thread_id,
        "run_id": claim.run_id,
        "model_context_id": None,
        "selection_revision": 0,
        "last_event_seq": 10,
        "current_attempt": attempt_doc,
        "gateway_binding": None,
    }
    attempt_row = {
        "attempt_id": claim.attempt.attempt_id,
        "thread_id": thread_id,
        "lease_token": claim.lease_token,
        "phase": "running",
        "submission_snapshot": {},
    }
    fake_conn = _FakePostgresConnection(thread_row, attempt_row)

    pg = PostgresThreadService.__new__(PostgresThreadService)

    @contextmanager
    def fake_connect():
        yield fake_conn

    def fake_insert(connection, event):
        connection.event_rows.append(
            {
                "event_id": event.event_id,
                "event_seq": event.event_seq,
                "event_type": event.event_type,
                "event_version": event.event_version,
                "thread_id": event.thread_id,
                "run_id": event.run_id,
                "turn_id": event.turn_id,
                "attempt_id": event.attempt_id,
                "model_context_id": event.model_context_id,
                "selection_revision": event.selection_revision,
                "occurred_at": datetime.fromisoformat(event.occurred_at.replace("Z", "+00:00"))
                if isinstance(event.occurred_at, str)
                else datetime.now(timezone.utc),
                "visibility": event.visibility,
                "payload": event.payload,
            }
        )

    pg._connect = fake_connect
    pg._insert_event = fake_insert

    running_primary = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"a,1\n",
        source_status="running",
        presentation_role="primary",
    )
    completed_primary_1 = {**running_primary, "source_status": "completed", "presentation_role": "primary"}
    completed_primary_2 = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="summary.md",
        content=b"# Summary\n",
        source_status="completed",
        presentation_role="primary",
    )

    # PD3: running primary is stripped.
    ev_run = pg.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": running_primary}
    )
    assert ev_run.payload["artifact"].get("presentation_role") is None

    # Completed primary succeeds.
    ev_p1 = pg.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": completed_primary_1}
    )
    assert ev_p1.payload["artifact"]["presentation_role"] == "primary"

    # PD4: duplicate completed primary returns existing EventEnvelope without writing a row.
    ev_p1_dup = pg.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": dict(completed_primary_1)}
    )
    assert ev_p1_dup == ev_p1
    assert len(fake_conn.event_rows) == 2

    # PD2: 2nd distinct terminal primary demoted to support.
    ev_p2 = pg.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": completed_primary_2}
    )
    assert ev_p2.payload["artifact"]["presentation_role"] == "support"
    assert len(fake_conn.event_rows) == 3

    # PD4 + PD2: replaying 2nd primary returns the existing demoted support event.
    ev_p2_dup = pg.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": dict(completed_primary_2)}
    )
    assert ev_p2_dup == ev_p2
    assert len(fake_conn.event_rows) == 3


def test_second_attempt_in_same_thread_admits_own_terminal_primary():
    service, thread_id, claim1 = _memory_service_with_running_claim("thr_pd_two_attempts")
    art1 = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim1.run_id,
        turn_id=claim1.attempt.turn_id,
        attempt_id=claim1.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    ev1 = service.append_runtime_event(
        claim1, event_type="native_artifact_published", payload={"artifact": art1}
    )
    assert ev1.payload["artifact"]["presentation_role"] == "primary"
    service.finish_attempt(claim1, phase="completed", payload={"answer": "Turn 1 complete."})

    work = service.snapshot(thread_id).works[0]
    receipt2 = service.submit_command(
        command(
            service,
            thread_id,
            "send_message",
            "pd_idem_2",
            work_id=work["work_id"],
            revision=work["revision"],
            payload={"text": "Generate updated table"},
        )
    )
    assert receipt2.status == "accepted"
    claim2 = service.claim_attempt("pd-worker", 60, "native")
    art2 = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim2.run_id,
        turn_id=claim2.attempt.turn_id,
        attempt_id=claim2.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,20\n",
        source_status="completed",
        presentation_role="primary",
        task_id="pi-task-idem-2",
    )
    ev2 = service.append_runtime_event(
        claim2, event_type="native_artifact_published", payload={"artifact": art2}
    )
    assert ev2.payload["artifact"]["presentation_role"] == "primary"


def test_admit_or_dedupe_shared_helper_handles_recovery_and_trace_invariants():
    from pathlib import Path
    import sys

    from capstone_agent.thread_service import _admit_or_dedupe_native_artifact

    harness_dir = Path(__file__).resolve().parents[3] / "tools" / "harness_verification"
    if str(harness_dir) not in sys.path:
        sys.path.insert(0, str(harness_dir))
    from trace_check import check_product_delivery_events

    service, thread_id, claim = _memory_service_with_running_claim("thr_pd_trace")
    running_art = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="station_ranking.csv",
        content=b"station,value\nA,1\n",
        source_status="running",
        presentation_role="primary",
    )
    done_primary = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="station_ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    done_second_primary = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="summary.md",
        content=b"# Summary\n",
        source_status="completed",
        presentation_role="primary",
    )

    service.append_runtime_event(claim, event_type="native_artifact_published", payload={"artifact": running_art})
    ev_p1 = service.append_runtime_event(claim, event_type="native_artifact_published", payload={"artifact": done_primary})
    ev_p1_dup = service.append_runtime_event(claim, event_type="native_artifact_published", payload={"artifact": dict(done_primary)})
    ev_p2 = service.append_runtime_event(claim, event_type="native_artifact_published", payload={"artifact": done_second_primary})
    ev_p2_dup = service.append_runtime_event(claim, event_type="native_artifact_published", payload={"artifact": dict(done_second_primary)})
    assert ev_p1_dup == ev_p1
    assert ev_p2_dup == ev_p2

    # Direct helper check for recovery dict entries as well.
    existing_dicts = [ev_p1.payload["artifact"], ev_p2.payload["artifact"]]
    admitted, matched = _admit_or_dedupe_native_artifact(
        existing_dicts, {"artifact": dict(done_primary)}, attempt_id=claim.attempt.attempt_id
    )
    assert admitted is None and matched == ev_p1.payload["artifact"]

    events = [ev.to_document() for ev in service.read_events(thread_id, 0).events]
    violations = check_product_delivery_events(events)
    assert [v for v in violations if v["rule"] in {"PD2", "PD3", "PD4"}] == []


@pytest.mark.parametrize(
    ("initial_role", "resubmit_role"),
    [("primary", "support"), ("support", "primary")],
)
def test_terminal_seal_dedupes_across_presentation_role_changes_pd4(initial_role, resubmit_role):
    from pathlib import Path
    import sys

    harness_dir = Path(__file__).resolve().parents[3] / "tools" / "harness_verification"
    if str(harness_dir) not in sys.path:
        sys.path.insert(0, str(harness_dir))
    from trace_check import check_product_delivery_events

    service, thread_id, claim = _memory_service_with_running_claim(
        f"thr_pd_role_flip_{initial_role}_{resubmit_role}"
    )
    first_artifact = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=claim.attempt.turn_id,
        attempt_id=claim.attempt.attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role=initial_role,
    )
    flipped_artifact = {**first_artifact, "presentation_role": resubmit_role}

    first_event = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": first_artifact}
    )
    second_event = service.append_runtime_event(
        claim, event_type="native_artifact_published", payload={"artifact": flipped_artifact}
    )

    assert second_event == first_event
    assert second_event.event_id == first_event.event_id
    assert second_event.event_seq == first_event.event_seq
    assert second_event.payload["artifact"]["presentation_role"] == initial_role

    public_artifacts = [
        ev
        for ev in service.read_events(thread_id, 0).events
        if ev.event_type == "native_artifact_published" and ev.visibility == "public"
    ]
    assert len(public_artifacts) == 1

    events = [ev.to_document() for ev in service.read_events(thread_id, 0).events]
    violations = check_product_delivery_events(events)
    assert [v for v in violations if v["rule"] in {"PD2", "PD3", "PD4"}] == []


def test_delegated_runtime_dedupes_terminal_artifact_across_role_change(monkeypatch):
    from capstone_agent import native_artifact_projection as projection

    publish_calls = []

    def fake_publish(store, executor, artifact, **kwargs):
        publish_calls.append((artifact["artifact_id"], artifact.get("presentation_role")))
        return {"size_bytes": artifact["size_bytes"], "sha256": artifact["sha256"]}

    monkeypatch.setattr(projection, "publish_native_artifact", fake_publish)

    runtime = DelegatedRuntime.__new__(DelegatedRuntime)
    runtime._claim = object()
    runtime._artifact_store = object()
    runtime._executor = object()
    runtime.runtime_mode = "capstone"
    runtime._emit = lambda callback, payload: callback(payload)

    primary_desc = _artifact_descriptor(
        thread_id="thr_dr_role",
        run_id="run_dr_role",
        turn_id="turn_dr_role",
        attempt_id="attempt_dr_role",
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    support_same_file = {**primary_desc, "presentation_role": "support"}
    support_first = _artifact_descriptor(
        thread_id="thr_dr_role",
        run_id="run_dr_role",
        turn_id="turn_dr_role",
        attempt_id="attempt_dr_role",
        file_name="notes.md",
        content=b"# Notes\n",
        source_status="completed",
        presentation_role="support",
    )
    primary_same_notes = {**support_first, "presentation_role": "primary"}

    events = []
    runtime._publish_artifact_descriptors(
        [primary_desc, support_same_file, support_first, primary_same_notes],
        "pi-task-idem",
        events.append,
        NodeControl(lambda: None, time.monotonic() + 5),
    )

    assert len(events) == 2
    assert publish_calls == [
        (primary_desc["artifact_id"], "primary"),
        (support_first["artifact_id"], "support"),
    ]


class _FakeRecoveryPostgresConnection(_FakePostgresConnection):
    """Fake connection extending parity testing to record_native_delivery_recovery."""

    def execute(self, sql: str, params=()):
        normalized = " ".join(sql.split())
        if normalized.startswith(
            "SELECT 1 FROM capstone_thread_attempts WHERE thread_id=%s AND attempt_id=%s FOR UPDATE"
        ):
            match = (
                params[0] == self.attempt_row["thread_id"]
                and params[1] == self.attempt_row["attempt_id"]
            )
            return _FakeCursor([{"?column?": 1}] if match else [])
        if normalized.startswith(
            "SELECT * FROM capstone_threads WHERE thread_id=%s FOR UPDATE"
        ):
            return _FakeCursor(
                [self.thread_row] if params[0] == self.thread_row["thread_id"] else []
            )
        if normalized.startswith(
            "UPDATE capstone_threads SET last_event_seq=%s, works=%s WHERE thread_id=%s RETURNING *"
        ):
            self.thread_row["last_event_seq"] = params[0]
            self.thread_row["works"] = getattr(params[1], "obj", params[1])
            return _FakeCursor([dict(self.thread_row)])
        return super().execute(sql, params)


def test_postgres_record_native_delivery_recovery_dedupes_and_tracks_event_seq():
    from pathlib import Path
    import sys

    harness_dir = Path(__file__).resolve().parents[3] / "tools" / "harness_verification"
    if str(harness_dir) not in sys.path:
        sys.path.insert(0, str(harness_dir))
    from trace_check import check_product_delivery_events

    service, thread_id, claim = _memory_service_with_running_claim("thr_pg_recovery")
    attempt_id = claim.attempt.attempt_id
    turn_id = claim.attempt.turn_id
    binding = {"task_id": "pi-task-recovery", "parent_attempt_id": attempt_id}

    thread_row = {
        "thread_id": thread_id,
        "run_id": claim.run_id,
        "run_state": "running",
        "model_context_id": None,
        "selection_revision": 0,
        "active_grid_page_id": None,
        "current_attempt": None,
        "last_event_seq": 10,
        "base_event_seq": 0,
        "pending_selection": None,
        "pending_model_switch": None,
        "enabled_profiles": [],
        "result_projections": [],
        "application_state": None,
        "runtime_mode": "capstone",
        "minimum_protocol_version": 2,
        "works": [],
        "archived": True,
        "session_title": None,
        "session_type": None,
        "session_skills": None,
        "mission_refs": [],
    }
    attempt_row = {
        "attempt_id": attempt_id,
        "thread_id": thread_id,
        "lease_token": claim.lease_token,
        "phase": "interrupted",
        "submission_snapshot": {},
    }
    fake_conn = _FakeRecoveryPostgresConnection(thread_row, attempt_row)

    pg = PostgresThreadService.__new__(PostgresThreadService)
    pg._native_binding = None

    @contextmanager
    def fake_connect():
        yield fake_conn

    def fake_insert(connection, event):
        connection.event_rows.append(
            {
                "event_id": event.event_id,
                "event_seq": event.event_seq,
                "event_type": event.event_type,
                "event_version": event.event_version,
                "thread_id": event.thread_id,
                "run_id": event.run_id,
                "turn_id": event.turn_id,
                "attempt_id": event.attempt_id,
                "model_context_id": event.model_context_id,
                "selection_revision": event.selection_revision,
                "occurred_at": datetime.fromisoformat(event.occurred_at.replace("Z", "+00:00"))
                if isinstance(event.occurred_at, str)
                else datetime.now(timezone.utc),
                "visibility": event.visibility,
                "payload": event.payload,
            }
        )

    original_row = {
        "thread_id": thread_id,
        "attempt_id": attempt_id,
        "turn_id": turn_id,
        "phase": "interrupted",
        "model_context_id": None,
        "selection_revision": 0,
        "runtime_mode": "capstone",
        "binding": binding,
        "submission_snapshot": {},
    }
    pg._connect = fake_connect
    pg._insert_event = fake_insert
    pg._native_delivery_recovery_rows = lambda connection, aid=None, limit=2: [original_row]

    preexisting_support = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=turn_id,
        attempt_id=attempt_id,
        file_name="already_saved.csv",
        content=b"k,v\n0,1\n",
        source_status="completed",
        presentation_role="support",
    )
    fake_conn.event_rows.append(
        {
            "event_id": "evt_preexisting_10",
            "event_seq": 10,
            "event_type": "native_artifact_published",
            "event_version": 1,
            "thread_id": thread_id,
            "run_id": claim.run_id,
            "turn_id": turn_id,
            "attempt_id": attempt_id,
            "model_context_id": None,
            "selection_revision": 0,
            "occurred_at": datetime.now(timezone.utc),
            "visibility": "public",
            "payload": {"artifact": preexisting_support},
        }
    )

    primary_one = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=turn_id,
        attempt_id=attempt_id,
        file_name="ranking.csv",
        content=b"station,value\nA,10\n",
        source_status="completed",
        presentation_role="primary",
    )
    primary_two = _artifact_descriptor(
        thread_id=thread_id,
        run_id=claim.run_id,
        turn_id=turn_id,
        attempt_id=attempt_id,
        file_name="summary.md",
        content=b"# Summary\n",
        source_status="completed",
        presentation_role="primary",
    )

    recovery_batch = [
        # Pre-existing support re-submitted as primary must dedupe via 4-tuple (PD4).
        {**preexisting_support, "presentation_role": "primary"},
        # 1st distinct primary admitted at event_seq=11.
        primary_one,
        # Exact duplicate of 1st primary in same loop must dedupe via accumulated existing_events.
        dict(primary_one),
        # Role-flipped duplicate of 1st primary in same loop must also dedupe (PD4).
        {**primary_one, "presentation_role": "support"},
        # 2nd distinct primary must see 1st primary in existing_events and demote to support at event_seq=12 (PD2).
        primary_two,
        # Duplicate of 2nd primary in same loop must dedupe against demoted entry in existing_events.
        dict(primary_two),
    ]

    recovered = pg.record_native_delivery_recovery(
        {"thread_id": thread_id, "attempt_id": attempt_id, "binding": binding},
        "recovered",
        {"answer": "Recovered outputs."},
        recovery_batch,
    )

    assert recovered is True
    assert fake_conn.thread_row["last_event_seq"] == 13
    assert [row["event_seq"] for row in fake_conn.event_rows] == [10, 11, 12, 13]
    assert [row["event_type"] for row in fake_conn.event_rows] == [
        "native_artifact_published",
        "native_artifact_published",
        "native_artifact_published",
        "attempt_delivery_recovered",
    ]
    published_summary = [
        (
            row["payload"]["artifact"]["file_name"],
            row["payload"]["artifact"].get("presentation_role"),
        )
        for row in fake_conn.event_rows
        if row["event_type"] == "native_artifact_published"
    ]
    assert published_summary == [
        ("already_saved.csv", "support"),
        ("ranking.csv", "primary"),
        ("summary.md", "support"),
    ]

    envelopes = [pg._event_from_row(row).to_document() for row in fake_conn.event_rows]
    violations = check_product_delivery_events(envelopes)
    assert [v for v in violations if v["rule"] in {"PD2", "PD3", "PD4"}] == []
