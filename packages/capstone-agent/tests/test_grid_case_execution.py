"""Tests for zero-wake national grid case execution, Lean gating, recall/refresh, and recovery."""
from __future__ import annotations

import threading
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from capstone_agent.grid_source_http import register_grid_source_routes


BRANCH_CASE = {
    "case_id": "2" * 64,
    "grid": "测试省网",
    "kind": "branch",
    "name": "测试省网 220kV 线路甲",
    "observation_time": "2026-12-20T23:59:00+08:00",
    "demo_only": False,
    "power_flow_ready": True,
    "real_power_flow_ready": False,
    "engines": ["pandapower", "pypsa"],
}

TOPOLOGY_CASE = {
    "case_id": "1" * 64,
    "grid": "测试省网",
    "kind": "topology",
    "name": "测试省网 220kV 拓扑模型",
    "observation_time": "2026-12-20T23:59:00+08:00",
    "demo_only": False,
    "power_flow_ready": False,
    "real_power_flow_ready": False,
    "engines": [],
    "model_ref": "grid:test-province",
}

SECTION_CASE = {
    "case_id": "3" * 64,
    "grid": "测试省网",
    "kind": "section",
    "name": "测试断面甲",
    "observation_time": "2026-12-20T23:59:00+08:00",
    "demo_only": False,
    "power_flow_ready": False,
    "real_power_flow_ready": False,
    "engines": [],
    "member_count": 3,
    "reported": 412.6,
}

FULL_CASE = {
    "case_id": "4" * 64,
    "grid": "测试省网",
    "kind": "full",
    "name": "测试省网 完整历史断面",
    "observation_time": "2026-12-20T23:59:00+08:00",
    "demo_only": False,
    "power_flow_ready": True,
    "real_power_flow_ready": True,
    "engines": ["pandapower", "pypsa"],
    "model_ref": "grid:test-province",
}


def test_zero_wake_solve_reuses_receipt_on_recall_and_blocks_stale_revision():
    from capstone_agent.grid_case_execution import execute_national_case_action

    calls = {"stage": 0, "solve": 0}
    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    case_item = {
        "case_id": "2" * 64,
        "grid": "测试省网",
        "kind": "branch",
        "observation_time": "2026-12-20T23:59:00+08:00",
        "demo_only": False,
        "power_flow_ready": True,
        "real_power_flow_ready": False,
        "engines": ["pandapower"],
    }

    def broker(query, engine):
        calls["stage"] += 1
        assert query["grid"] == "测试省网"
        assert query["case_kind"] == "branch"
        assert engine == "pandapower"
        return {"input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": f"run-{calls['solve']}",
            "solver_status": "converged",
            "metrics": {"loss_mw": 1.6},
        }

    first = execute_national_case_action(
        journal,
        binding,
        case_item,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert first["status"] == "delivered"
    assert first["mode"] == "refresh"
    assert first["model_wakes"] == 0
    assert first["solver_status"] == "converged"
    assert first["authority_ref"] == "registered:grid-simulator"
    assert first["run_ref"] == "run-1"
    assert first["artifact_ref"] == "a" * 64
    assert first["revision"] == 1
    assert first["claim_full_operating_case"] is False
    assert first["read_plan"]["model_wakes"] == 0
    assert all(step["required"] is True for step in first["read_plan"]["steps"])

    second = execute_national_case_action(
        journal,
        binding,
        case_item,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert second["status"] == "delivered"
    assert second["mode"] == "recall"
    assert second["model_wakes"] == 0
    assert second["run_ref"] == "run-1"
    assert calls == {"stage": 1, "solve": 1}

    switched = {**case_item, "case_id": "5" * 64, "observation_time": "2026-12-21T00:00:00+08:00"}
    third = execute_national_case_action(
        journal,
        binding,
        switched,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert third["status"] == "delivered"
    assert third["mode"] == "refresh"
    assert third["revision"] == 2
    assert third["run_ref"] == "run-2"
    assert calls == {"stage": 2, "solve": 2}

    stale = execute_national_case_action(
        journal,
        binding,
        case_item,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
        expected_revision=1,
    )
    assert stale["status"] == "stale_ignored"
    assert stale["mode"] == "stale_ignored"
    assert stale["revision"] == 2
    assert stale["model_wakes"] == 0
    assert calls == {"stage": 2, "solve": 2}

    forced = execute_national_case_action(
        journal,
        binding,
        switched,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
        force_refresh=True,
    )
    assert forced["mode"] == "refresh"
    assert forced["revision"] == 3
    assert forced["run_ref"] == "run-3"
    assert calls == {"stage": 3, "solve": 3}


def test_gc1_and_gc2_block_unbound_topology_demo_contradiction_section_and_unadmitted_engine():
    from capstone_agent.grid_case_execution import execute_national_case_action

    calls = {"stage": 0, "solve": 0}
    journal = []

    def broker(query, engine):
        calls["stage"] += 1
        return {"input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {"authority_ref": "registered:grid-simulator", "run_ref": "run-x", "solver_status": "converged"}

    unbound = execute_national_case_action(
        journal, {}, BRANCH_CASE, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert unbound["status"] == "blocked"
    assert unbound["model_wakes"] == 0
    assert unbound["gap"] == "gateway_unbound"

    binding = {"connection_id": "c1", "instance_id": "inst-r38"}

    topo_ac = execute_national_case_action(
        journal, binding, TOPOLOGY_CASE, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert topo_ac["status"] == "blocked"
    assert topo_ac["model_wakes"] == 0
    assert "open_topology" in topo_ac["next_offers"]
    assert "run_ac_powerflow" not in topo_ac["next_offers"]

    demo_branch = {**BRANCH_CASE, "demo_only": True}
    demo_res = execute_national_case_action(
        journal, binding, demo_branch, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert demo_res["status"] == "blocked"
    assert demo_res["next_offers"] == []
    assert demo_res["model_wakes"] == 0

    contradictory = {**FULL_CASE, "power_flow_ready": False, "real_power_flow_ready": True}
    contra_res = execute_national_case_action(
        journal, binding, contradictory, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert contra_res["status"] == "blocked"
    assert contra_res["next_offers"] == []

    sec_ac = execute_national_case_action(
        journal, binding, SECTION_CASE, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert sec_ac["status"] == "blocked"
    assert sec_ac["next_offers"] == ["run_section_recalc"]

    unadmitted = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pypsa",
        broker=broker,
        solver=solver,
        admitted_engines=("pandapower",),
    )
    assert unadmitted["status"] == "blocked"
    assert unadmitted["gap"] == "engine_not_admitted"
    assert calls == {"stage": 0, "solve": 0}

    full_res = execute_national_case_action(
        journal, binding, FULL_CASE, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert full_res["status"] == "delivered"
    assert full_res["claim_full_operating_case"] is True
    assert calls == {"stage": 1, "solve": 1}


def test_gc5_non_converged_solve_returns_limited_delivery_without_overlay():
    from capstone_agent.grid_case_execution import execute_national_case_action

    calls = {"stage": 0, "solve": 0}
    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}

    def broker(query, engine):
        calls["stage"] += 1
        return {"input_ref": "input:sha256:" + "d" * 64, "artifact_ref": "b" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": f"run-fail-{calls['solve']}",
            "solver_status": "not_converged",
            "diagnostic_ref": "diag:sha256:" + "9" * 64,
            "evidence_ref": "ev:sha256:" + "8" * 64,
            "gap": "ac_powerflow_diverged",
        }

    limited = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert limited["status"] == "limited"
    assert limited["solver_status"] == "not_converged"
    assert limited["converged"] is False
    assert limited["overlay_allowed"] is False
    assert limited["claim_full_operating_case"] is False
    assert limited["diagnostic_ref"] == "diag:sha256:" + "9" * 64
    assert limited["evidence_ref"] == "ev:sha256:" + "8" * 64
    assert limited["gap"] == "ac_powerflow_diverged"
    assert "review_diagnostics" in limited["next_offers"]
    assert "claim_converged" not in limited["next_offers"]
    assert limited["model_wakes"] == 0

    # Non-converged receipt must never be recalled as a converged delivered result.
    retry = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert retry["mode"] == "refresh"
    assert retry["status"] == "limited"
    assert calls["solve"] == 2


def test_section_recalc_refresh_and_recall():
    from capstone_agent.grid_case_execution import execute_national_case_action

    reads = {"count": 0}
    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}

    def section_reader(query):
        reads["count"] += 1
        assert query["case_kind"] == "section"
        return {
            "reported": 412.6,
            "members": [
                {"id": "line-1", "p_mw": 200.0},
                {"id": "line-2", "p_mw": 150.5},
                {"id": "line-3", "p_mw": 63.0},
            ],
        }

    first = execute_national_case_action(
        journal,
        binding,
        SECTION_CASE,
        action="run_section_recalc",
        section_reader=section_reader,
    )
    assert first["status"] == "delivered"
    assert first["mode"] == "refresh"
    assert first["solver_status"] == "recalculated"
    assert first["overlay_allowed"] is False
    assert first["claim_full_operating_case"] is False
    assert first["model_wakes"] == 0
    assert first["section_recalc"]["computed_sum_mw"] == 413.5
    assert round(first["section_recalc"]["delta_mw"], 3) == 0.9
    assert first["metrics"]["member_count"] == 3

    second = execute_national_case_action(
        journal,
        binding,
        SECTION_CASE,
        action="run_section_recalc",
        section_reader=section_reader,
    )
    assert second["mode"] == "recall"
    assert second["model_wakes"] == 0
    assert reads["count"] == 1


def test_gc6_recovery_from_sqlite_and_work_journal(tmp_path):
    from capability_agent.runtime.work_journal import WorkJournal
    from capstone_agent.grid_case_execution import (
        execute_national_case_action,
        recover_national_case_receipts,
    )

    db_path = tmp_path / "work.sqlite3"
    wj = WorkJournal(db_path, "enterprise", "work-national-1")
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    calls = {"stage": 0, "solve": 0}

    def broker(query, engine):
        calls["stage"] += 1
        return {"input_ref": "input:sha256:" + "c" * 64, "artifact_ref": "f" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "run-persisted-1",
            "solver_status": "converged",
            "metrics": {"loss_mw": 2.4},
        }

    delivered = execute_national_case_action(
        wj,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert delivered["mode"] == "refresh"
    assert delivered["revision"] == 1

    # Simulate process restart with a fresh WorkJournal pointing at the same SQLite DB.
    reopened = WorkJournal(db_path, "enterprise", "work-national-1")
    recovered = recover_national_case_receipts(reopened, binding)
    assert recovered["status"] == "recovered"
    assert recovered["revision"] == 1
    assert recovered["count"] == 1
    assert recovered["model_wakes"] == 0

    recalled = execute_national_case_action(
        reopened,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=solver,
    )
    assert recalled["mode"] == "recall"
    assert recalled["run_ref"] == "run-persisted-1"
    assert recalled["model_wakes"] == 0
    assert calls == {"stage": 1, "solve": 1}


def test_session_only_case_execute_http_route_and_general_pi_server(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor

    calls = {"stage": 0, "solve": 0}

    def broker(query, engine):
        calls["stage"] += 1
        return {"input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": f"run-srv-{calls['solve']}",
            "solver_status": "converged",
            "metrics": {"loss_mw": 1.25},
        }

    access = SimpleNamespace(catalog={"tools": {}}, client=SimpleNamespace())
    registry = SimpleNamespace(access_for=lambda cid, iid: (cid, access))
    identity = {"engine": "pi", "config_revision": "test"}
    host = GeneralPiHost(root=tmp_path, identity=identity, run_task=lambda *_: ("Answer", {}))
    runner = SimpleNamespace(
        gateway_registry=registry,
        national_case_broker=broker,
        national_case_solver=solver,
    )
    server = make_server(host, control_token="host-secret", address=("127.0.0.1", 0), runner=runner)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        executor = HttpGeneralPiExecutor(
            f"http://127.0.0.1:{server.server_port}",
            identity=identity,
            capability={},
            control_token="host-secret",
        )
        service = SimpleNamespace(
            read_thread_gateway=lambda tid: (
                {"connection_id": "conn-1", "instance_id": "inst-1"} if tid == "thr-bound" else {}
            )
        )
        # Attach publication helper expected by session_binding
        executor.thread_gateway_publication = lambda saved: (
            {"connection_id": saved.get("connection_id"), "identity": {"instance_id": saved.get("instance_id")}}
            if saved
            else {"connection_id": None, "identity": {}}
        )
        app = FastAPI()
        register_grid_source_routes(
            app,
            executor_provider=lambda: executor,
            authorize=lambda req: None,
            thread_service=service,
        )
        payload = {
            "case_item": BRANCH_CASE,
            "action": "run_ac_powerflow",
            "engine": "pandapower",
        }
        with TestClient(app) as client:
            # Session-only: without thread_id returns 404.
            assert client.post("/api/v1/grid-sources/data-gateway/cases/execute", json=payload).status_code == 404
            # Unbound thread returns 409.
            assert (
                client.post("/api/v1/threads/thr-unbound/grid-sources/data-gateway/cases/execute", json=payload).status_code
                == 409
            )
            # Invalid force_refresh type returns 400.
            bad_force = client.post(
                "/api/v1/threads/thr-bound/grid-sources/data-gateway/cases/execute",
                json={**payload, "force_refresh": "false"},
            )
            assert bad_force.status_code == 400
            assert bad_force.json()["detail"] == "grid_case_execute_invalid"
            # Bound thread executes refresh then recall with zero model wakes.
            first_resp = client.post(
                "/api/v1/threads/thr-bound/grid-sources/data-gateway/cases/execute", json=payload
            )
            assert first_resp.status_code == 200
            first_body = first_resp.json()
            assert first_body["status"] == "delivered"
            assert first_body["mode"] == "refresh"
            assert first_body["run_ref"] == "run-srv-1"
            assert first_body["model_wakes"] == 0

            second_resp = client.post(
                "/api/v1/threads/thr-bound/grid-sources/data-gateway/cases/execute", json=payload
            )
            assert second_resp.status_code == 200
            second_body = second_resp.json()
            assert second_body["mode"] == "recall"
            assert second_body["run_ref"] == "run-srv-1"
            assert calls == {"stage": 1, "solve": 1}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
