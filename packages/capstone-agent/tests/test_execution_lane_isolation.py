from __future__ import annotations

import json
import os
import time
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from capstone_agent.control_host import ControlHost
from capstone_agent.host_api import create_host_app
from capstone_agent.hosting import load_host_settings
from capstone_agent.product_index_jobs import ProductIndexJobs
from capstone_agent.session import WorkerRegistry
from capstone_agent.thread_protocol import ThreadSnapshot
from capstone_agent.thread_service import InMemoryThreadService, PostgresThreadService
from capstone_control.service import ControlService
from capstone_control.store import MemoryStore, PostgresStore
from test_product_block_identity import selection
from test_thread_http_api import _Ledger, _service


def _base_env() -> dict[str, str]:
    return {
        "DATABASE_URL": "postgresql://operator:password@db/capstone",
        "CAPSTONE_OPERATOR_TOKEN": "top-secret-token",
        "CAPSTONE_ALLOWED_HOSTS": "localhost",
        "CAPSTONE_ALLOWED_ORIGINS": "http://localhost:5173",
        "CAPSTONE_ARTIFACT_BACKEND": "s3",
        "CAPSTONE_ARTIFACT_BUCKET": "capstone-private",
        "CAPSTONE_S3_ENDPOINT": "http://objects:9000",
        "PORT": "8766",
    }


def _snapshot(thread_id: str) -> ThreadSnapshot:
    return ThreadSnapshot.from_document({
        "schema": "capstone-thread-snapshot/1",
        "thread_id": thread_id,
        "run": {"run_id": "run_" + thread_id, "state": "open"},
        "active_model_context": {
            "id": "ctx_ieee39_7",
            "model_id": "ieee39",
            "model_revision": "7",
            "implementation_family": "pandapower",
            "selection_revision": "sel_2",
        },
        "active_grid_page_id": "page_ieee39",
        "current_attempt": None,
        "last_event_seq": 0,
        "base_event_seq": 0,
    })


def _ordinary_command(thread_id: str, command_id: str, text: str = "hello") -> dict[str, object]:
    return {
        "schema": "capstone-command/1",
        "command_id": command_id,
        "idempotency_key": "idem_" + command_id,
        "thread_id": thread_id,
        "run_id": "run_" + thread_id,
        "kind": "send_ordinary",
        "expected_event_seq": 0,
        "payload": {"text": text},
    }


def _goal_request(operation_id: str) -> dict[str, object]:
    return {
        "schema": "capstone-control-goal-create/1",
        "operation_id": operation_id,
        "objective": "Produce report",
        "acceptance_criteria": ["Check output"],
        "max_delegations": 1,
        "deadline_at": "2099-01-01T00:00:00Z",
        "tasks": [
            {
                "task_id": "draft",
                "objective": "Draft",
                "delivery_requirements": ["Save draft"],
                "required_products": ["draft.txt"],
                "depends_on": [],
                "agent_id": "capstone",
                "mode": "single",
                "max_attempts": 1,
            }
        ],
    }


def test_host_settings_validate_execution_lane_node_and_companion_lanes() -> None:
    defaults = load_host_settings(_base_env())
    assert defaults.execution_lane == "default"
    assert defaults.executor_node_id is None
    assert defaults.companion_lanes == ()

    env = _base_env()
    env["CAPSTONE_EXECUTION_LANE"] = "stable"
    env["CAPSTONE_EXECUTOR_NODE_ID"] = "stable-1"
    env["CAPSTONE_COMPANION_LANES_JSON"] = json.dumps([
        {"lane": "canary", "label": "切换到灰度版", "origin": "http://192.168.72.66:5175"},
    ])
    configured = load_host_settings(env)
    assert configured.execution_lane == "stable"
    assert configured.executor_node_id == "stable-1"
    assert configured.companion_lanes == (
        {"lane": "canary", "label": "切换到灰度版", "origin": "http://192.168.72.66:5175"},
    )

    for bad_lane in ("UPPER", "bad lane", "-leading", "a" * 33):
        bad = _base_env()
        bad["CAPSTONE_EXECUTION_LANE"] = bad_lane
        with pytest.raises(ValueError, match="CAPSTONE_EXECUTION_LANE"):
            load_host_settings(bad)

    for bad_node in ("bad node", "node/1", "a" * 65):
        bad = _base_env()
        bad["CAPSTONE_EXECUTOR_NODE_ID"] = bad_node
        with pytest.raises(ValueError, match="CAPSTONE_EXECUTOR_NODE_ID"):
            load_host_settings(bad)

    for bad_companions in (
        "not-json",
        "{}",
        json.dumps([{"lane": "canary", "label": "灰度"}]),
        json.dumps([{"lane": "canary", "label": "灰度", "origin": "ftp://example.com"}]),
        json.dumps([{"lane": "canary", "label": "灰度", "origin": "http://example.com/path"}]),
        json.dumps([
            {"lane": "canary", "label": "A", "origin": "http://127.0.0.1:5175"},
            {"lane": "canary", "label": "B", "origin": "http://127.0.0.1:5176"},
        ]),
    ):
        bad = _base_env()
        bad["CAPSTONE_COMPANION_LANES_JSON"] = bad_companions
        with pytest.raises(ValueError, match="CAPSTONE_COMPANION_LANES_JSON"):
            load_host_settings(bad)


def test_in_memory_thread_service_isolates_claims_and_expiry_by_lane() -> None:
    stable = InMemoryThreadService(_snapshot("thr_mem_lane"), execution_lane="stable", executor_node_id="stable-1")
    receipt = stable.submit_command(_ordinary_command("thr_mem_lane", "cmd_1"))
    assert receipt.status == "accepted"

    assert stable.has_pending_attempts("pandapower", execution_lane="canary") is False
    assert stable.has_pending_attempts("pandapower", execution_lane="stable") is True
    assert stable.claim_attempt("worker-canary", 60, "pandapower", execution_lane="canary", owner_node_id="canary-1") is None

    claim = stable.claim_attempt("worker-stable", 60, "pandapower")
    assert claim is not None
    stable._attempts[claim.attempt.attempt_id]["lease_deadline"] = time.monotonic() - 10
    stable._attempts[claim.attempt.attempt_id]["execution_lane"] = "canary"
    assert stable.interrupt_expired_attempts() == 0

    stable._attempts[claim.attempt.attempt_id]["execution_lane"] = "stable"
    assert stable.interrupt_expired_attempts() == 0  # records contact_delayed first


def test_memory_control_host_tick_only_drives_own_lane_while_listing_shows_all() -> None:
    store = MemoryStore(execution_lane="stable")
    stable_service = ControlService(store)
    stable_service.create("enterprise", _goal_request("op_stable"))

    canary_store = MemoryStore(execution_lane="canary")
    canary_store._values = store._values
    canary_store._events = store._events
    canary_store._lanes = store._lanes
    canary_service = ControlService(canary_store)
    canary_service.create("enterprise", _goal_request("op_canary"))

    class _Agent:
        def __init__(self) -> None:
            self.delegated: list[str] = []

        def delegate(self, workspace: str, request: dict[str, object]) -> dict[str, str]:
            self.delegated.append(str(request["goal_id"]))
            return {"thread_id": "thr_" + str(request["goal_id"]), "work_id": "work_1"}

        def observe(self, workspace: str, request: dict[str, object]) -> dict[str, object]:
            return {"sequence": 1, "state": "running"}

    stable_agent = _Agent()
    canary_agent = _Agent()
    stable_host = ControlHost(stable_service, stable_agent, verify_product=lambda *_: None, execution_lane="stable")
    canary_host = ControlHost(canary_service, canary_agent, verify_product=lambda *_: None, execution_lane="canary")
    for _ in range(3):
        stable_host.tick()
    assert len(stable_agent.delegated) == 1
    assert len(store.list("enterprise")) == 2

    for _ in range(3):
        canary_host.tick()
    assert len(canary_agent.delegated) == 1
    assert canary_agent.delegated != stable_agent.delegated


def test_host_api_exposes_execution_lane_and_companion_lanes() -> None:
    app = create_host_app(
        _Ledger(),
        WorkerRegistry(()),
        operator_token="hosted-secret",
        allowed_hosts={"localhost"},
        allowed_origins={"http://localhost:5173"},
        thread_service=_service(),
        thread_open_access=True,
        execution_lane="stable",
        companion_lanes=({"lane": "canary", "label": "切换到灰度版", "origin": "http://192.168.72.66:5175"},),
    )
    with TestClient(app, base_url="http://localhost") as client:
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ready", "execution_lane": "stable"}

        access = client.get("/api/v1/thread-access")
        assert access.status_code == 200
        body = access.json()
        assert body["execution_lane"] == "stable"
        assert body["companion_lanes"] == [
            {"lane": "canary", "label": "切换到灰度版", "origin": "http://192.168.72.66:5175"}
        ]


def _pg_dsn() -> str:
    dsn = os.environ.get("CAPSTONE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("CAPSTONE_TEST_DATABASE_URL is required")
    return dsn


def test_postgres_execution_lane_and_owner_node_isolation() -> None:
    dsn = _pg_dsn()
    stable_1 = PostgresThreadService(dsn, execution_lane="stable", executor_node_id="stable-1")
    stable_2 = PostgresThreadService(dsn, execution_lane="stable", executor_node_id="stable-2")
    canary = PostgresThreadService(dsn, execution_lane="canary", executor_node_id="canary-1")
    stable_1.initialize()

    t_stable = "thr_lane_s_" + uuid.uuid4().hex[:12]
    t_stable_2 = "thr_lane_s2_" + uuid.uuid4().hex[:12]
    t_canary = "thr_lane_c_" + uuid.uuid4().hex[:12]
    try:
        stable_1.create_thread(_snapshot(t_stable))
        stable_1.create_thread(_snapshot(t_stable_2))
        canary.create_thread(_snapshot(t_canary))

        assert stable_1.submit_command(_ordinary_command(t_stable, "cmd_s1")).status == "accepted"
        assert stable_1.submit_command(_ordinary_command(t_stable_2, "cmd_s2")).status == "accepted"
        assert canary.submit_command(_ordinary_command(t_canary, "cmd_c1")).status == "accepted"

        # Stable workers only see stable lane; canary only sees canary lane.
        assert stable_1.has_pending_attempts("pandapower") is True
        assert canary.has_pending_attempts("pandapower") is True

        claim_c = canary.claim_attempt("w-canary", 60, "pandapower")
        assert claim_c is not None and claim_c.thread_id == t_canary
        assert canary.claim_attempt("w-canary", 60, "pandapower") is None

        claim_s1 = stable_1.claim_attempt("w-stable-1", 60, "pandapower")
        claim_s2 = stable_2.claim_attempt("w-stable-2", 60, "pandapower")
        assert claim_s1 is not None and claim_s2 is not None
        assert {claim_s1.thread_id, claim_s2.thread_id} == {t_stable, t_stable_2}

        with psycopg.connect(dsn) as conn:
            rows = conn.execute(
                "SELECT thread_id, execution_lane, owner_node_id FROM capstone_thread_attempts WHERE thread_id = ANY(%s)",
                ([t_stable, t_stable_2, t_canary],),
            ).fetchall()
            by_thread = {tid: (lane, node) for tid, lane, node in rows}
            assert by_thread[t_canary] == ("canary", "canary-1")
            assert by_thread[claim_s1.thread_id] == ("stable", "stable-1")
            assert by_thread[claim_s2.thread_id] == ("stable", "stable-2")
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM capstone_threads WHERE thread_id = ANY(%s)", ([t_stable, t_stable_2, t_canary],))


def test_postgres_recovery_candidates_and_expiry_respect_lane_and_node() -> None:
    import hashlib
    dsn = _pg_dsn()
    stable_1 = PostgresThreadService(dsn, execution_lane="stable", executor_node_id="stable-1")
    stable_2 = PostgresThreadService(dsn, execution_lane="stable", executor_node_id="stable-2")
    canary = PostgresThreadService(dsn, execution_lane="canary", executor_node_id="canary-1")
    stable_1.initialize()

    t_stable = "thr_rec_s_" + uuid.uuid4().hex[:12]
    t_canary = "thr_rec_c_" + uuid.uuid4().hex[:12]
    try:
        stable_1.create_thread(_snapshot(t_stable))
        canary.create_thread(_snapshot(t_canary))
        stable_1.submit_command(_ordinary_command(t_stable, "cmd_rs"))
        canary.submit_command(_ordinary_command(t_canary, "cmd_rc"))

        claim_s = stable_1.claim_attempt("w-s1", 60, "pandapower")
        claim_c = canary.claim_attempt("w-c1", 60, "pandapower")
        assert claim_s is not None and claim_c is not None

        for svc, claim_obj in ((stable_1, claim_s), (canary, claim_c)):
            fp = hashlib.sha256(claim_obj.lease_token.encode("utf-8")).hexdigest()
            svc.append_runtime_event(
                claim_obj,
                event_type="runtime_event",
                visibility="diagnostic",
                payload={
                    "child_status": "started",
                    "route_source": "native_conversation",
                    "goal_id": "conversation",
                    "owner_fingerprint": fp,
                    "task_id": "task_" + claim_obj.attempt.attempt_id,
                },
            )

        with psycopg.connect(dsn) as conn:
            conn.execute(
                "UPDATE capstone_thread_attempts SET lease_deadline = clock_timestamp() - interval '30 seconds' WHERE thread_id = ANY(%s)",
                ([t_stable, t_canary],),
            )

        # Only stable-1 sees stable's expired native task; stable-2 & canary do not.
        assert [c["thread_id"] for c in stable_1.native_recovery_candidates(limit=8) if c["thread_id"] in {t_stable, t_canary}] == [t_stable]
        assert [c["thread_id"] for c in stable_2.native_recovery_candidates(limit=8) if c["thread_id"] in {t_stable, t_canary}] == []
        assert [c["thread_id"] for c in canary.native_recovery_candidates(limit=8) if c["thread_id"] in {t_stable, t_canary}] == [t_canary]

        # Canary expiring attempts never touches stable's running attempt.
        canary.interrupt_expired_attempts()
        with psycopg.connect(dsn) as conn:
            s_events = conn.execute(
                "SELECT event_type FROM capstone_thread_events WHERE thread_id = %s AND event_type = 'attempt_contact_delayed'",
                (t_stable,),
            ).fetchall()
            c_events = conn.execute(
                "SELECT event_type FROM capstone_thread_events WHERE thread_id = %s AND event_type = 'attempt_contact_delayed'",
                (t_canary,),
            ).fetchall()
            assert s_events == []
            assert len(c_events) == 1
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM capstone_threads WHERE thread_id = ANY(%s)", ([t_stable, t_canary],))


def test_postgres_product_index_jobs_and_control_store_isolate_lanes() -> None:
    dsn = _pg_dsn()
    svc = PostgresThreadService(dsn, execution_lane="stable")
    svc.initialize()

    thread_id = "thr_idx_" + uuid.uuid4().hex[:12]
    ws = "ws_lane_" + uuid.uuid4().hex[:8]
    try:
        svc.create_thread(_snapshot(thread_id))
        jobs_stable = ProductIndexJobs(dsn, execution_lane="stable")
        jobs_canary = ProductIndexJobs(dsn, execution_lane="canary")
        jobs_stable.initialize()

        parent = {**selection()["parent_ref"], "thread_id": thread_id}
        job_id = jobs_stable.request(parent, parser_id="stable-parser/1", max_attempts=2)
        assert jobs_canary.claim("canary-worker", lease_seconds=60) is None
        claimed = jobs_stable.claim("stable-worker", lease_seconds=60)
        assert claimed is not None and claimed["job_id"] == job_id

        ctrl_stable = PostgresStore(dsn, execution_lane="stable")
        ctrl_canary = PostgresStore(dsn, execution_lane="canary")
        ctrl_stable.initialize()
        ControlService(ctrl_stable).create(ws, _goal_request("op_pg_stable"))
        ControlService(ctrl_canary).create(ws, _goal_request("op_pg_canary"))

        assert len(ctrl_stable.list(ws, active_only=True, execution_lane="stable")) == 1
        assert len(ctrl_canary.list(ws, active_only=True, execution_lane="canary")) == 1
        assert len(ctrl_stable.list(ws, active_only=True)) == 2
    finally:
        with psycopg.connect(dsn) as conn:
            conn.execute("DELETE FROM capstone_threads WHERE thread_id = %s", (thread_id,))
            conn.execute("DELETE FROM capstone_control_goals WHERE workspace = %s", (ws,))
