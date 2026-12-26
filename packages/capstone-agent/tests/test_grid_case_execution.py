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
            # Untrusted caller section_packet bypass MUST be rejected with 400.
            bad_packet = client.post(
                "/api/v1/threads/thr-bound/grid-sources/data-gateway/cases/execute",
                json={
                    "case_item": SECTION_CASE,
                    "action": "run_section_recalc",
                    "section_packet": {
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                        "authority_ref": "forged:authority",
                    },
                },
            )
            assert bad_packet.status_code == 400
            assert bad_packet.json()["detail"] == "grid_case_execute_invalid"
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


def test_real_gateway_broker_stages_without_leaking_workspace_paths(tmp_path):
    import base64
    from datetime import datetime, timedelta, timezone
    import hashlib
    import io
    import json
    from pathlib import Path
    from unittest.mock import AsyncMock
    import zipfile

    from capstone_agent.grid_case_execution import (
        build_gateway_case_broker,
        build_local_authority_solver,
        execute_national_case_action,
    )

    artifact_ref = "a" * 64
    model_rev = "b" * 64
    scenario_rev = "c" * 64
    element_map = {
        "schema": "gateway-element-map/1",
        "artifact_ref": artifact_ref,
        "engine": "pandapower",
        "engine_version": "3.4.0",
        "model_ref": "grid:test-province",
        "model_revision": model_rev,
        "scenario_revision": scenario_rev,
    }
    map_bytes = json.dumps(element_map, sort_keys=True).encode("utf-8")
    map_sha = hashlib.sha256(map_bytes).hexdigest()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("element-map.json", map_bytes)
        zf.writestr("net.json", b"{}")
    bundle_bytes = buf.getvalue()
    bundle_sha = hashlib.sha256(bundle_bytes).hexdigest()

    async def fake_call(tool_key, arguments, catalog):
        if tool_key == "gw_get":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": BRANCH_CASE["case_id"],
                        "artifact_ref": artifact_ref,
                        "sha256": bundle_sha,
                        "bytes": len(bundle_bytes),
                        "package_format": "zip",
                        "target_format": "pandapower",
                        "engine_version": "3.4.0",
                        "model_file": "net.json",
                        "transport": {
                            "tool": "read_national_grid_case",
                            "encoding": "base64",
                            "max_chunk_bytes": 65536,
                        },
                        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp(),
                        "baseline": {"model_ref": "grid:test-province", "model_revision": model_rev},
                        "element_map": {
                            "schema": "gateway-element-map/1",
                            "file": "element-map.json",
                            "sha256": map_sha,
                        },
                        "quality": {
                            "demo_only": False,
                            "power_flow_ready": True,
                            "real_power_flow_ready": False,
                        },
                        "source_gaps": [],
                    },
                }
            }
        assert tool_key == "gw_read"
        offset = arguments["offset"]
        chunk = bundle_bytes[offset : offset + arguments["length"]]
        return {
            "structuredContent": {
                "status": "ok",
                "data": {
                    "artifact_ref": artifact_ref,
                    "sha256": bundle_sha,
                    "offset": offset,
                    "total_bytes": len(bundle_bytes),
                    "bytes": len(chunk),
                    "content_base64": base64.b64encode(chunk).decode("ascii"),
                },
            }
        }

    access = SimpleNamespace(
        catalog={
            "tools": {
                "gw_get": {
                    "name": "get_national_grid_case",
                    "annotations": {"readOnlyHint": True, "destructiveHint": False},
                },
                "gw_read": {
                    "name": "read_national_grid_case",
                    "annotations": {"readOnlyHint": True, "destructiveHint": False},
                },
            },
            "tool_hashes": {"gw_get": "h1", "gw_read": "h2"},
        },
        client=SimpleNamespace(call=AsyncMock(side_effect=fake_call)),
    )

    seen_workspace = {}

    def inspecting_solver(grant, engine):
        seen_workspace["dir"] = grant.get("_workspace_dir")
        seen_workspace["task_id"] = grant.get("_task_id")
        assert grant["artifact_ref"] == artifact_ref
        assert grant["input_ref"].startswith("input:sha256:")
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "run-real-broker-1",
            "solver_status": "converged",
            "metrics": {"loss_mw": 1.1, "token": "must-strip", "authority": "must-strip"},
        }

    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    broker = build_gateway_case_broker(access, tmp_path)
    result = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=broker,
        solver=inspecting_solver,
    )
    assert result["status"] == "delivered"
    assert result["model_wakes"] == 0
    assert result["artifact_ref"] == artifact_ref
    assert result["metrics"] == {"loss_mw": 1.1}
    assert seen_workspace["dir"] and str(tmp_path) in seen_workspace["dir"]
    stage_path = Path(seen_workspace["dir"])
    assert stage_path.name == "modeling"
    assert stage_path.parent.name == "domains"
    assert stage_path.parent.parent.name == seen_workspace["task_id"]

    serialized_result = json.dumps(result, ensure_ascii=False)
    serialized_journal = json.dumps(journal, ensure_ascii=False)
    assert "_workspace_dir" not in serialized_result
    assert "workspace_dir" not in serialized_result
    assert str(tmp_path) not in serialized_result
    assert "_workspace_dir" not in serialized_journal
    assert str(tmp_path) not in serialized_journal

    # build_local_authority_solver must return a structured failure (not crash) on missing input/import.
    local_solver = build_local_authority_solver()
    out = local_solver({"input_ref": "input:sha256:" + "0" * 64}, "pandapower")
    assert out["solver_status"] == "failed"


def test_open_topology_recall_on_full_case_never_claims_full_operating_case():
    from capstone_agent.grid_case_execution import execute_national_case_action

    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    first = execute_national_case_action(journal, binding, FULL_CASE, action="open_topology")
    assert first["status"] == "delivered"
    assert first["mode"] == "refresh"
    assert first["claim_full_operating_case"] is False

    second = execute_national_case_action(journal, binding, FULL_CASE, action="open_topology")
    assert second["status"] == "delivered"
    assert second["mode"] == "recall"
    assert second["claim_full_operating_case"] is False
    assert second["model_wakes"] == 0


def test_section_recalc_requires_reader_and_ignores_forged_packet_refs():
    from capstone_agent.grid_case_execution import execute_national_case_action

    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    injected_case = {
        **SECTION_CASE,
        "members": [{"id": "m1", "p_mw": 412.6}],
    }
    no_reader = execute_national_case_action(
        journal, binding, injected_case, action="run_section_recalc", section_reader=None
    )
    assert no_reader["status"] == "limited"
    assert no_reader["gap"] == "section_source_unavailable"
    assert no_reader["authority_ref"] is None

    def forging_reader(query):
        return {
            "reported": 412.6,
            "members": [{"id": "m1", "p_mw": 412.6}],
            "authority_ref": "forged:authority",
            "run_ref": "forged-run-999",
            "artifact_ref": "f" * 64,
            "evidence_ref": "forged:evidence",
        }

    delivered = execute_national_case_action(
        journal, binding, SECTION_CASE, action="run_section_recalc", section_reader=forging_reader
    )
    assert delivered["status"] == "delivered"
    assert delivered["authority_ref"] == "registered:data-gateway-section-recalc"
    assert delivered["run_ref"].startswith("section-recalc:sha256:")
    assert delivered["artifact_ref"] is None
    assert delivered["evidence_ref"].startswith("section-packet:sha256:")


def test_gc5_rejects_missing_artifact_ref_mismatched_authority_and_invalid_case_metadata():
    from capstone_agent.grid_case_execution import execute_national_case_action

    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}

    # Missing artifact_ref cannot deliver converged=True or overlay_allowed=True.
    missing_art = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=lambda q, e: {"input_ref": "input:sha256:" + "e" * 64},
        solver=lambda g, e: {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "run-no-art",
            "solver_status": "converged",
            "metrics": {"loss_mw": 1.0},
        },
    )
    assert missing_art["status"] == "limited"
    assert missing_art["converged"] is False
    assert missing_art["overlay_allowed"] is False
    assert missing_art["gap"] == "missing_artifact_ref"

    # Engine-mismatched authority_ref cannot deliver converged=True.
    mismatch = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=lambda q, e: {"input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64},
        solver=lambda g, e: {
            "authority_ref": "registered:pypsa-model-authority",
            "run_ref": "run-mismatch",
            "solver_status": "converged",
        },
    )
    assert mismatch["status"] == "limited"
    assert mismatch["converged"] is False
    assert mismatch["overlay_allowed"] is False
    assert mismatch["gap"] == "authority_engine_mismatch"
    assert mismatch["authority_ref"] is None

    # Invalid case_id (not hex64) and naive observation_time are blocked.
    bad_id = execute_national_case_action(
        journal, binding, {**BRANCH_CASE, "case_id": "short-id"}, action="run_ac_powerflow", engine="pandapower"
    )
    assert bad_id["status"] == "blocked"
    assert bad_id["gap"] == "case_metadata_invalid"

    naive_time = execute_national_case_action(
        journal,
        binding,
        {**BRANCH_CASE, "observation_time": "2026-12-20T23:59:00"},
        action="run_ac_powerflow",
        engine="pandapower",
    )
    assert naive_time["status"] == "blocked"
    assert naive_time["gap"] == "case_metadata_invalid"


def test_atomic_sqlite_revision_conflict_returns_stale_ignored_without_mutating_journal(tmp_path):
    from capstone_agent.grid_case_execution import (
        NationalCaseReceiptJournal,
        execute_national_case_action,
    )

    journal = NationalCaseReceiptJournal(tmp_path / "cases.sqlite3", stream="s1")
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    other_case = {**BRANCH_CASE, "case_id": "7" * 64, "observation_time": "2026-12-21T01:00:00+08:00"}

    def racing_solver(grant, engine):
        # Simulate another concurrent execution advancing revision from 0 -> 1 before we commit.
        concurrent_res = execute_national_case_action(
            journal,
            binding,
            other_case,
            action="run_ac_powerflow",
            engine="pandapower",
            broker=lambda q, e: {"input_ref": "input:sha256:" + "1" * 64, "artifact_ref": "9" * 64},
            solver=lambda g, e: {
                "authority_ref": "registered:grid-simulator",
                "run_ref": "run-winner",
                "solver_status": "converged",
            },
        )
        assert concurrent_res["status"] == "delivered"
        assert concurrent_res["revision"] == 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "run-loser",
            "solver_status": "converged",
        }

    loser = execute_national_case_action(
        journal,
        binding,
        BRANCH_CASE,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=lambda q, e: {"input_ref": "input:sha256:" + "2" * 64, "artifact_ref": "8" * 64},
        solver=racing_solver,
    )
    assert loser["status"] == "stale_ignored"
    assert loser["mode"] == "stale_ignored"
    assert loser["revision"] == 1
    assert loser["gap"] == "concurrent_revision_conflict"
    # Verify journal only contains the winning commit.
    rows = journal.list_receipts()
    assert len(rows) == 1
    assert rows[0]["run_ref"] == "run-winner"


def test_gateway_section_reader_filters_schema_and_rejects_demo_or_mismatch(tmp_path):
    from unittest.mock import AsyncMock

    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor

    seen_calls = []

    async def gateway_call(tool_key, arguments, catalog):
        seen_calls.append(arguments)
        if arguments.get("grid") == "bad_demo":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": "8" * 64,
                        "grid": "bad_demo",
                        "kind": "section",
                        "demo_only": True,
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                    },
                }
            }
        if arguments.get("grid") == "bad_demo_nonbool":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": "6" * 64,
                        "grid": "bad_demo_nonbool",
                        "kind": "section",
                        "demo_only": "false",
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                    },
                }
            }
        if arguments.get("grid") == "bad_quality_demo":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": "5" * 64,
                        "grid": "bad_quality_demo",
                        "kind": "section",
                        "demo_only": False,
                        "quality": {"demo_only": 1},
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                    },
                }
            }
        if arguments.get("grid") == "bad_obs_time":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": "4" * 64,
                        "grid": "bad_obs_time",
                        "kind": "section",
                        "observation_time": "2026-12-20T00:00:00+08:00",
                        "demo_only": False,
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                    },
                }
            }
        if arguments.get("grid") == "bad_case_id":
            return {
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "case_id": "9" * 64,
                        "grid": "bad_case_id",
                        "kind": "section",
                        "demo_only": False,
                        "reported": 412.6,
                        "members": [{"id": "m1", "p_mw": 412.6}],
                    },
                }
            }
        return {
            "structuredContent": {
                "status": "ok",
                "data": {
                    "case_id": SECTION_CASE["case_id"],
                    "grid": SECTION_CASE["grid"],
                    "kind": "section",
                    "demo_only": False,
                    "reported": 412.6,
                    "members": [{"id": "m1", "p_mw": 212.6}, {"id": "m2", "p_mw": 200.0}],
                },
            }
        }

    access = SimpleNamespace(
        catalog={
            "tools": {
                "gw_get": {
                    "name": "get_national_grid_case",
                    "annotations": {"readOnlyHint": True, "destructiveHint": False},
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "grid": {"type": "string"},
                            "case_kind": {"type": "string"},
                            "expected_case_id": {"type": "string"},
                        },
                    },
                }
            },
            "tool_hashes": {"gw_get": "digest"},
        },
        client=SimpleNamespace(call=AsyncMock(side_effect=gateway_call)),
    )
    registry = SimpleNamespace(access_for=lambda cid, iid: (cid, access))
    identity = {"engine": "pi", "config_revision": "test"}
    host = GeneralPiHost(root=tmp_path, identity=identity, run_task=lambda *_: ("Answer", {}))
    server = make_server(
        host, control_token="host-secret", address=("127.0.0.1", 0), runner=SimpleNamespace(gateway_registry=registry)
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        executor = HttpGeneralPiExecutor(
            f"http://127.0.0.1:{server.server_port}",
            identity=identity,
            capability={},
            control_token="host-secret",
        )
        ok = executor.session_grid_source(
            {"connection_id": "conn-1", "instance_id": "inst-1"},
            "national_case_execute",
            {"case_item": SECTION_CASE, "action": "run_section_recalc", "thread_id": "thr-sec"},
        )
        assert ok["status"] == "delivered"
        assert ok["authority_ref"] == "registered:data-gateway-section-recalc"
        assert ok["section_recalc"]["delta_mw"] == 0.0
        # history_at was not in inputSchema properties, so it must be filtered out!
        assert "history_at" not in seen_calls[0]

        demo_rejected = executor.session_grid_source(
            {"connection_id": "conn-1", "instance_id": "inst-1"},
            "national_case_execute",
            {
                "case_item": {**SECTION_CASE, "case_id": "8" * 64, "grid": "bad_demo"},
                "action": "run_section_recalc",
                "thread_id": "thr-sec",
            },
        )
        assert demo_rejected["status"] == "limited"
        assert demo_rejected["authority_ref"] is None

        mismatch_rejected = executor.session_grid_source(
            {"connection_id": "conn-1", "instance_id": "inst-1"},
            "national_case_execute",
            {
                "case_item": {**SECTION_CASE, "case_id": "7" * 64, "grid": "bad_case_id"},
                "action": "run_section_recalc",
                "thread_id": "thr-sec",
            },
        )
        assert mismatch_rejected["status"] == "limited"
        assert mismatch_rejected["authority_ref"] is None

        for bad_cid, bad_grid in (
            ("6" * 64, "bad_demo_nonbool"),
            ("5" * 64, "bad_quality_demo"),
            ("4" * 64, "bad_obs_time"),
        ):
            rejected = executor.session_grid_source(
                {"connection_id": "conn-1", "instance_id": "inst-1"},
                "national_case_execute",
                {
                    "case_item": {**SECTION_CASE, "case_id": bad_cid, "grid": bad_grid},
                    "action": "run_section_recalc",
                    "thread_id": "thr-sec",
                },
            )
            assert rejected["status"] == "limited"
            assert rejected["authority_ref"] is None

        # Verify unambiguous JSON stream_key isolates ("a:b", "c") from ("a", "b:c").
        first_colon = executor.session_grid_source(
            {"connection_id": "a:b", "instance_id": "c"},
            "national_case_execute",
            {"case_item": SECTION_CASE, "action": "run_section_recalc", "thread_id": "thr-colon"},
        )
        assert first_colon["status"] == "delivered"
        assert first_colon["mode"] == "refresh"
        assert first_colon["revision"] == 1

        second_colon = executor.session_grid_source(
            {"connection_id": "a", "instance_id": "b:c"},
            "national_case_execute",
            {"case_item": SECTION_CASE, "action": "run_section_recalc", "thread_id": "thr-colon"},
        )
        assert second_colon["status"] == "delivered"
        assert second_colon["mode"] == "refresh"
        assert second_colon["revision"] == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _register_fixture_solver(monkeypatch, package, engine, parent):
    """Exercise the real adapter and its package declaration against fake engines."""
    import importlib.metadata as metadata
    from pathlib import Path
    import sys
    import tomllib

    folder = Path(__file__).resolve().parents[2] / package
    group = "capstone.grid_case_solver.v1"
    value = tomllib.loads((folder / "pyproject.toml").read_text())["project"]["entry-points"][group][engine]
    entry = metadata.EntryPoint(name=engine, value=value, group=group)
    parent.__path__ = [str(folder / "src" / parent.__name__)]
    monkeypatch.setitem(sys.modules, parent.__name__, parent)
    # Restore the original module (also when absent) after importing the adapter
    # against fake engine modules.
    monkeypatch.setitem(sys.modules, entry.module, None)
    del sys.modules[entry.module]
    original = metadata.distribution
    monkeypatch.setattr(metadata, "distribution", lambda name: (
        SimpleNamespace(entry_points=metadata.EntryPoints([entry])) if name == package else original(name)))


def test_only_unique_solver_from_the_admitted_distribution_is_loaded(tmp_path, monkeypatch):
    import importlib.metadata as metadata
    from capstone_agent.grid_case_execution import build_local_authority_solver
    from unittest.mock import Mock

    entries = Mock()
    lookup = Mock(return_value=SimpleNamespace(entry_points=entries))
    monkeypatch.setattr(metadata, "distribution", lookup)
    solve = build_local_authority_solver()
    grant = {"_workspace_dir": str(tmp_path), "input_ref": "input:1", "engine": "untrusted"}
    assert solve(grant, "untrusted")["gap"] == "engine_not_admitted"
    lookup.assert_not_called()
    for matches in ((), (Mock(), Mock())):
        entries.select.return_value = matches
        assert solve(grant, "pandapower")["gap"] == "authority_solver_unavailable"
        lookup.assert_called_with("pandapower-application")
        entries.select.assert_called_with(group="capstone.grid_case_solver.v1", name="pandapower")
        for item in matches:
            item.load.assert_not_called()
    lookup.side_effect = metadata.PackageNotFoundError("pypsa-model-authority")
    assert solve(grant, "pypsa")["gap"] == "authority_solver_unavailable"


def test_uninstalled_authority_never_stages_and_does_not_break_verified_recall(monkeypatch):
    import importlib.metadata as metadata
    from unittest.mock import Mock
    from capstone_agent.grid_case_execution import build_local_authority_solver, execute_national_case_action

    lookup = Mock(side_effect=metadata.PackageNotFoundError("pandapower-application"))
    monkeypatch.setattr(metadata, "distribution", lookup)
    broker = Mock(return_value={"input_ref": "input:1", "artifact_ref": "artifact:1"})
    journal = []
    options = dict(action="run_ac_powerflow", engine="pandapower", broker=broker)
    binding = {"connection_id": "conn-1", "instance_id": "inst-r38"}
    local = build_local_authority_solver()
    denied = execute_national_case_action(journal, binding, BRANCH_CASE, solver=local, **options)
    assert denied["status"] == "limited" and denied["gap"] == "authority_solver_unavailable"
    assert denied["model_wakes"] == 0 and not denied["overlay_allowed"]
    broker.assert_not_called()
    lookup.assert_called_once_with("pandapower-application")
    injected = Mock(return_value={"authority_ref": "registered:grid-simulator", "run_ref": "run:1",
                                  "solver_status": "converged", "evidence_ref": "evidence:1"})
    verified = execute_national_case_action(journal, binding, BRANCH_CASE, solver=injected, **options)
    assert verified["status"] == "delivered"
    recalled = execute_national_case_action(journal, binding, BRANCH_CASE, solver=local, **options)
    assert recalled["status"] == "delivered" and recalled["mode"] == "recall"
    assert broker.call_count == injected.call_count == lookup.call_count == 1


def _fixture_ac_evidence(req, context, loss, *, result="1"):
    return SimpleNamespace(
        ok=True, request_id=req.request_id, error=None,
        result={
            "evidence_ref": req.arguments["evidence_ref"],
            "document": {
                "capability_id": "analysis.powerflow.ac.run", "context_ref": context, "revision_ref": "rev:1",
                "result_ref": "result:sha256:" + result * 64,
                "facts": {"converged": True, "total_active_loss": {"value": loss, "unit": "MW"}},
            },
        },
    )


def test_build_local_authority_solver_pandapower_and_pypsa_branches(tmp_path, monkeypatch):
    from pathlib import Path
    import re
    import sys
    import types

    from capstone_agent.grid_case_execution import build_local_authority_solver

    # 1. Pandapower branch: extracts nested total_active_loss {"value": 1.6, "unit": "MW"}.
    pp_calls = []

    class FakeReq:
        def __init__(self, *, request_id, capability, arguments):
            self.request_id = request_id
            self.capability = capability
            self.arguments = arguments

    def fake_gs_dispatch(req, workspace_path):
        pp_calls.append((req.capability, req.arguments, Path(workspace_path)))
        if req.capability == "model.artifact.import":
            return SimpleNamespace(ok=True, request_id=req.request_id, result={"context_ref": "ctx:1", "revision_ref": "rev:1"}, error=None)
        if req.capability == "evidence.get":
            return _fixture_ac_evidence(req, "ctx:1", 1.6)
        if req.capability == "result.aggregate":
            return SimpleNamespace(ok=False, request_id=req.request_id, result=None, error=None)
        assert req.capability == "analysis.powerflow.ac.run"
        return SimpleNamespace(
            ok=True,
            request_id=req.request_id,
            result={
                "context_ref": "ctx:1", "revision_ref": "rev:1",
                "result_ref": "result:sha256:" + "1" * 64,
                "converged": True,
                "total_active_loss": {"value": 1.6, "unit": "MW"},
                "evidence_refs": ["evidence:sha256:" + "2" * 64],
            },
            error=None,
        )

    fake_gs = types.ModuleType("grid_simulator")
    fake_gs_ops = types.ModuleType("grid_simulator.operations")
    fake_gs_ops.dispatch = fake_gs_dispatch
    fake_gs_proto = types.ModuleType("grid_simulator.protocol")
    fake_gs_proto.GridCapabilityRequest = FakeReq
    _register_fixture_solver(monkeypatch, "pandapower-application", "pandapower", types.ModuleType("pandapower_application"))
    monkeypatch.setitem(sys.modules, "grid_simulator", fake_gs)
    monkeypatch.setitem(sys.modules, "grid_simulator.operations", fake_gs_ops)
    monkeypatch.setitem(sys.modules, "grid_simulator.protocol", fake_gs_proto)

    run_id = "case-0123456789abcdef"
    assert re.fullmatch(r"^[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$", run_id)
    modeling_dir = tmp_path / run_id / "domains" / "modeling"
    modeling_dir.mkdir(parents=True, mode=0o700)

    solver = build_local_authority_solver()
    pp_out = solver(
        {
            "input_ref": "input:sha256:" + "a" * 64,
            "_workspace_dir": str(modeling_dir),
            "_task_id": run_id,
        },
        "pandapower",
    )
    assert pp_out["authority_ref"] == "registered:grid-simulator"
    assert pp_out["solver_status"] == "converged"
    assert pp_out["run_ref"] == "result:sha256:" + "1" * 64
    assert pp_out["metrics"] == {"total_active_loss_mw": 1.6}
    assert pp_out["evidence_ref"] == "evidence:sha256:" + "2" * 64
    assert [c[0] for c in pp_calls] == [
        "model.artifact.import", "analysis.powerflow.ac.run", "evidence.get", "result.aggregate", "result.aggregate"
    ]
    def stale_evidence(req, ws):
        if req.capability == "evidence.get":
            return _fixture_ac_evidence(req, "ctx:other", 1.6)
        return fake_gs_dispatch(req, ws)

    fake_gs_ops.dispatch = stale_evidence
    rejected = solver({"input_ref": "input:sha256:" + "a" * 64, "_workspace_dir": str(modeling_dir)}, "pandapower")
    assert rejected["solver_status"] == "failed" and rejected["gap"] == "authority_evidence_invalid"
    assert "metrics" not in rejected and "evidence_ref" not in rejected

    # 2. PyPSA branch: verifies exact ModelCapabilityError symbol, workspace hierarchy invariants,
    #    and exact summary metrics extraction (not truncated bus_voltage_pu length).
    pypsa_seen = {}

    class FakeModelCapabilityError(RuntimeError):
        def __init__(self, code, message=""):
            super().__init__(message)
            self.code = code

    class FakeOperationError(RuntimeError):
        def __init__(self, code, message=""):
            super().__init__(message)
            self.code = code

    def fake_pypsa_execute(capability, arguments, workspace, *, run_id):
        assert capability == "model.artifact.import"
        pypsa_seen["import_ws"] = Path(workspace)
        pypsa_seen["import_run_id"] = run_id
        return {"model_ref": "pypsa-model:sha256:" + "3" * 64}

    def fake_pypsa_execute_op(capability, arguments, target_workspace, source_workspace, *, run_id):
        assert capability == "operations.ac_powerflow"
        target_root = Path(target_workspace)
        source_root = Path(source_workspace)
        # Exact power_operations.py:62-67 workspace hierarchy invariants!
        assert source_root.parent == target_root.parent
        assert source_root.name != target_root.name
        assert target_root.parent.parent.name == run_id
        pypsa_seen["target_root"] = target_root
        pypsa_seen["stored"] = {
            "result_ref": "pypsa-result:sha256:" + "4" * 64,
            "evidence_refs": ["pypsa-evidence:sha256:" + "5" * 64],
            "converged": True,
            "bus_count": 240,
            "line_count": 380,
            "min_voltage_pu": 0.96,
            "max_voltage_pu": 1.04,
            "max_line_loading_mw": 185.2,
            "total_line_active_loss_mw": 3.45,
            "bus_voltage_pu": {"b1": [1.0]},  # truncated series must NOT be counted as bus_count
            "line_active_power_mw": {"l1": [10.0]},
        }

        return {**pypsa_seen["stored"], "bus_count": -1}  # Only the stored value can be trusted.

    fake_ref = types.ModuleType("pypsa_model_authority.references")
    fake_store = types.ModuleType("pypsa_model_authority.store")
    fake_store.ModelStoreError = RuntimeError

    def checked_pair(target, source, run, evidence):
        assert target == modeling_dir.parent / "operations" and source == modeling_dir and run == run_id
        stored = pypsa_seen["stored"]
        return (SimpleNamespace(reference=evidence), SimpleNamespace(
            reference=stored["result_ref"], document={
                "model_ref": pypsa_seen.get("model_override", "pypsa-model:sha256:" + "3" * 64),
                "capability": "operations.ac_powerflow", "details": stored,
            }))

    fake_ref.verify_operation_pair = checked_pair
    monkeypatch.setitem(sys.modules, "pypsa_model_authority.references", fake_ref)
    monkeypatch.setitem(sys.modules, "pypsa_model_authority.store", fake_store)
    fake_pypsa_pkg = types.ModuleType("pypsa_model_authority")
    fake_pypsa_ops = types.ModuleType("pypsa_model_authority.operations")
    fake_pypsa_ops.ModelCapabilityError = FakeModelCapabilityError
    fake_pypsa_ops.execute = fake_pypsa_execute
    fake_pypsa_pow = types.ModuleType("pypsa_model_authority.power_operations")
    fake_pypsa_pow.OperationError = FakeOperationError
    fake_pypsa_pow.execute_operation = fake_pypsa_execute_op
    _register_fixture_solver(monkeypatch, "pypsa-model-authority", "pypsa", fake_pypsa_pkg)
    monkeypatch.setitem(sys.modules, "pypsa_model_authority", fake_pypsa_pkg)
    monkeypatch.setitem(sys.modules, "pypsa_model_authority.operations", fake_pypsa_ops)
    monkeypatch.setitem(sys.modules, "pypsa_model_authority.power_operations", fake_pypsa_pow)

    pypsa_out = solver(
        {
            "input_ref": "input:sha256:" + "b" * 64,
            "_workspace_dir": str(modeling_dir),
            "_task_id": run_id,
        },
        "pypsa",
    )
    assert pypsa_out["authority_ref"] == "registered:pypsa-model-authority"
    assert pypsa_out["solver_status"] == "converged"
    assert pypsa_out["run_ref"] == "pypsa-result:sha256:" + "4" * 64
    assert pypsa_out["evidence_ref"] == "pypsa-evidence:sha256:" + "5" * 64
    assert pypsa_out["metrics"] == {
        "bus_count": 240,
        "line_count": 380,
        "min_voltage_pu": 0.96,
        "max_voltage_pu": 1.04,
        "max_line_loading_mw": 185.2,
        "total_line_active_loss_mw": 3.45,
    }
    assert pypsa_seen["target_root"] == modeling_dir.parent / "operations"

    pypsa_seen["model_override"] = "pypsa-model:sha256:" + "0" * 64
    stale = solver({"input_ref": "input:1", "_workspace_dir": str(modeling_dir)}, "pypsa")
    assert stale["solver_status"] == "failed" and stale["gap"] == "authority_evidence_invalid"
    assert "metrics" not in stale and "evidence_ref" not in stale

    # Also verify ModelCapabilityError is caught cleanly as structured failure.
    def failing_import(capability, arguments, workspace, *, run_id):
        raise FakeModelCapabilityError("model_import_rejected", "bad bundle")

    fake_pypsa_ops.execute = failing_import
    failed_pypsa = solver(
        {
            "input_ref": "input:sha256:" + "b" * 64,
            "_workspace_dir": str(modeling_dir),
            "_task_id": run_id,
        },
        "pypsa",
    )
    assert failed_pypsa["solver_status"] == "failed"
    assert failed_pypsa["gap"] == "model_import_rejected"


def test_station_equivalent_execution_enforces_lean_policy_identity_and_metric_separation(tmp_path):
    import json
    from capstone_agent.grid_case_execution import (
        NationalCaseReceiptJournal,
        execute_national_case_action,
    )

    se_case = {
        "case_id": "5" * 64,
        "grid": "SGAI-AH4",
        "kind": "station_equivalent",
        "name": "SGAI-AH4 四站500kV等值网架 12:38",
        "observation_time": "2026-12-18T12:38:00+08:00",
        "demo_only": False,
        "power_flow_ready": True,
        "real_power_flow_ready": False,
        "engines": ["pandapower"],
        "model_ref": "grid:sgai-ah4",
    }
    journal = NationalCaseReceiptJournal(tmp_path / "se.sqlite3", "thr-se")
    binding = {"connection_id": "c1", "instance_id": "inst-r39"}
    seen_queries = []

    def broker(query, engine):
        seen_queries.append((dict(query), engine))
        return {
            "case_id": se_case["case_id"],
            "input_ref": "input:sha256:" + "e" * 64,
            "artifact_ref": "a" * 64,
            "model_revision": "b" * 64,
            "selection_ref": "sel:sgai-ah4:1238",
            "source_snapshot_ref": "snap:1238",
            "scenario_revision": "c" * 64,
            "baseline_review": {
                "reference_slack_power_mw": 10.2,
                "internal_line_active_loss_mw": 19.699,
                "measurement_deviation": {"max_p_mw": 0.41},
                "local_doc": "/Users/alice/docs/guide.md",
            },
        }

    def solver(grant, engine):
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "res:sha256:" + "d" * 64,
            "solver_status": "converged",
            "metrics": {
                "reference_slack_power_mw": 10.5,
                "internal_line_active_loss_mw": 19.712,
                "measurement_deviation": {"max_p_mw": 0.39},
                "local_path": "/Users/alice/tmp/file.json",
            },
            "evidence_ref": "ev:sha256:" + "f" * 64,
        }

    # PyPSA is not declared on station_equivalent -> blocked with engine_not_declared.
    pypsa_blocked = execute_national_case_action(
        journal, binding, se_case, action="run_ac_powerflow", engine="pypsa", broker=broker, solver=solver
    )
    assert pypsa_blocked["status"] == "blocked"
    assert pypsa_blocked["gap"] == "engine_not_declared"
    assert pypsa_blocked["claim_full_operating_case"] is False

    # Section recalc is forbidden for station_equivalent.
    sec_blocked = execute_national_case_action(
        journal, binding, se_case, action="run_section_recalc"
    )
    assert sec_blocked["status"] == "blocked"
    assert sec_blocked["gap"] == "action_not_admitted_for_case_kind"

    # Pandapower AC powerflow succeeds, passes purpose="open" + expected_case_id,
    # preserves full identity tuple, separates baseline_review from metrics, and strips local paths.
    delivered = execute_national_case_action(
        journal, binding, se_case, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert seen_queries == [
        (
            {
                "grid": "SGAI-AH4",
                "case_kind": "station_equivalent",
                "history_at": "2026-12-18T12:38:00+08:00",
                "expected_case_id": "5" * 64,
                "purpose": "open",
            },
            "pandapower",
        )
    ]
    assert delivered["status"] == "delivered"
    assert delivered["mode"] == "refresh"
    assert delivered["claim_full_operating_case"] is False
    assert delivered["artifact_ref"] == "a" * 64
    assert delivered["model_revision"] == "b" * 64
    assert delivered["selection_ref"] == "sel:sgai-ah4:1238"
    assert delivered["source_snapshot_ref"] == "snap:1238"
    assert delivered["scenario_revision"] == "c" * 64
    assert delivered["authority_ref"] == "registered:grid-simulator"
    assert delivered["run_ref"] == "res:sha256:" + "d" * 64
    assert delivered["metrics"] == {
        "reference_slack_power_mw": 10.5,
        "internal_line_active_loss_mw": 19.712,
        "measurement_deviation": {"max_p_mw": 0.39},
    }
    assert delivered["baseline_review"] == {
        "reference_slack_power_mw": 10.2,
        "internal_line_active_loss_mw": 19.699,
        "measurement_deviation": {"max_p_mw": 0.41},
    }
    assert "/Users/" not in json.dumps(delivered, ensure_ascii=False)

    # Recall preserves the full identity tuple and separate baseline_review.
    recalled = execute_national_case_action(
        journal, binding, se_case, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver
    )
    assert recalled["mode"] == "recall"
    assert recalled["model_revision"] == "b" * 64
    assert recalled["selection_ref"] == "sel:sgai-ah4:1238"
    assert recalled["source_snapshot_ref"] == "snap:1238"
    assert recalled["scenario_revision"] == "c" * 64
    assert recalled["baseline_review"] == delivered["baseline_review"]
    assert recalled["metrics"] == delivered["metrics"]

    # Broker returning mismatched case_id fails closed with case_id_mismatch.
    mismatch_res = execute_national_case_action(
        journal,
        binding,
        se_case,
        action="run_ac_powerflow",
        engine="pandapower",
        broker=lambda q, e: {"case_id": "9" * 64, "input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64},
        solver=solver,
        force_refresh=True,
    )
    assert mismatch_res["status"] == "limited"
    assert mismatch_res["gap"] == "case_id_mismatch"
    assert mismatch_res["overlay_allowed"] is False

    # Open topology is permitted for station_equivalent.
    opened = execute_national_case_action(journal, binding, se_case, action="open_topology")
    assert opened["status"] == "delivered"
    assert opened["solver_status"] == "opened"
    assert opened["claim_full_operating_case"] is False


def test_local_authority_solver_extracts_distinct_line_loss_and_reference_slack_power(tmp_path, monkeypatch):
    import sys
    import types
    from capstone_agent.grid_case_execution import build_local_authority_solver

    modeling_dir = tmp_path / "case-se" / "domains" / "modeling"
    modeling_dir.mkdir(parents=True)
    dispatched = []

    class FakeReq:
        def __init__(self, *, request_id, capability, arguments):
            self.request_id = request_id
            self.capability = capability
            self.arguments = arguments

    def fake_dispatch(req, ws):
        dispatched.append((req.capability, dict(req.arguments)))
        if req.capability == "model.artifact.import":
            return SimpleNamespace(ok=True, request_id=req.request_id, result={"context_ref": "ctx:se", "revision_ref": "rev:1"}, error=None)
        if req.capability == "evidence.get":
            return _fixture_ac_evidence(req, "ctx:se", 19.699)
        if req.capability == "analysis.powerflow.ac.run":
            return SimpleNamespace(
                ok=True,
                request_id=req.request_id,
                result={
                    "context_ref": "ctx:se", "revision_ref": "rev:1",
                    "converged": True,
                    "result_ref": "result:sha256:" + "1" * 64,
                    "total_active_loss": {"value": 19.699, "unit": "MW"},
                    "evidence_refs": ["evidence:sha256:" + "2" * 64],
                },
                error=None,
            )
        assert req.capability == "result.aggregate"
        if req.arguments["dataset"] == "result.res_line":
            return SimpleNamespace(
                ok=True,
                request_id=req.request_id,
                result={"rows": [{"internal_line_active_loss_mw": 19.699, "row_count": 6}]},
                error=None,
            )
        if req.arguments["dataset"] == "result.res_ext_grid":
            return SimpleNamespace(
                ok=True,
                request_id=req.request_id,
                result={"rows": [{"reference_slack_power_mw": 12.345, "row_count": 1}]},
                error=None,
            )
        return SimpleNamespace(ok=False, request_id=req.request_id, result=None, error=SimpleNamespace(code="unknown_result_dataset"))

    fake_gs = types.ModuleType("grid_simulator")
    fake_ops = types.ModuleType("grid_simulator.operations")
    fake_ops.dispatch = fake_dispatch
    fake_proto = types.ModuleType("grid_simulator.protocol")
    fake_proto.GridCapabilityRequest = FakeReq
    _register_fixture_solver(monkeypatch, "pandapower-application", "pandapower", types.ModuleType("pandapower_application"))
    monkeypatch.setitem(sys.modules, "grid_simulator", fake_gs)
    monkeypatch.setitem(sys.modules, "grid_simulator.operations", fake_ops)
    monkeypatch.setitem(sys.modules, "grid_simulator.protocol", fake_proto)

    out = build_local_authority_solver()(
        {"input_ref": "input:sha256:" + "a" * 64, "_workspace_dir": str(modeling_dir)},
        "pandapower",
    )
    assert out["solver_status"] == "converged"
    assert out["metrics"]["total_active_loss_mw"] == 19.699
    assert round(out["metrics"]["internal_line_active_loss_mw"], 3) == 19.699
    assert out["metrics"]["reference_slack_power_mw"] == 12.345
    assert "measurement_deviation" not in out["metrics"]
    agg_calls = [args for cap, args in dispatched if cap == "result.aggregate"]
    assert agg_calls == [
        {
            "result_ref": "result:sha256:" + "1" * 64,
            "dataset": "result.res_line",
            "metrics": [
                {"field": "pl_mw", "operation": "sum", "alias": "internal_line_active_loss_mw"},
                {"field": "pl_mw", "operation": "count", "alias": "row_count"},
            ],
        },
        {
            "result_ref": "result:sha256:" + "1" * 64,
            "dataset": "result.res_ext_grid",
            "metrics": [
                {"field": "p_mw", "operation": "sum", "alias": "reference_slack_power_mw"},
                {"field": "p_mw", "operation": "count", "alias": "row_count"},
            ],
        },
    ]

    # Empty dataset (row_count=0) or unavailable dataset omits the metric cleanly without failing solve.
    def empty_dispatch(req, ws):
        if req.capability == "result.aggregate" and req.arguments["dataset"] == "result.res_line":
            return SimpleNamespace(
                ok=True,
                request_id=req.request_id,
                result={"rows": [{"internal_line_active_loss_mw": 0.0, "row_count": 0}]},
                error=None,
            )
        if req.capability == "result.aggregate" and req.arguments["dataset"] == "result.res_ext_grid":
            return SimpleNamespace(ok=False, request_id=req.request_id, result=None, error=SimpleNamespace(code="unknown_result_dataset"))
        return fake_dispatch(req, ws)

    fake_ops.dispatch = empty_dispatch
    out_empty = build_local_authority_solver()(
        {"input_ref": "input:sha256:" + "a" * 64, "_workspace_dir": str(modeling_dir)},
        "pandapower",
    )
    assert out_empty["solver_status"] == "converged"
    assert out_empty["metrics"] == {"total_active_loss_mw": 19.699}
