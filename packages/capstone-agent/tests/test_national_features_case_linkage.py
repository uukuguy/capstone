"""Tests for Phase 3 SGAI historical case linkage and quality flag projection."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

from capstone_agent.gateway_model_artifact import (
    GatewayModelArtifactBroker,
    ModelArtifactError,
    install_binding,
)
from capstone_agent.grid_case_catalog import match_feature_timestamp_to_cases, project_case
from capstone_agent.grid_case_execution import (
    NationalCaseReceiptJournal,
    execute_national_case_action,
)


def _full_case_row(
    *,
    case_id: str = "a" * 64,
    obs_time: str = "2026-12-18T12:38:00+08:00",
    real_pf_ready: bool = True,
    injection_verified: bool | None = True,
    thermal_rating_verified: bool | None = False,
) -> dict:
    row: dict = {
        "case_id": case_id,
        "name": "安徽电网2026-12-18峰值断面",
        "grid": "安徽电网",
        "kind": "full" if real_pf_ready else "branch",
        "observation_time": obs_time,
        "demo_only": False,
        "power_flow_ready": True,
        "real_power_flow_ready": real_pf_ready,
        "engines": ["pandapower"],
        "preview": (
            {"bus_count": 200, "branch_count": 320}
            if real_pf_ready
            else {
                "ends": ["1001", "1002"],
                "node_ids": ["1", "2"],
                "vn_kv": 500,
                "measured": [[100.0, 10.0, 525.0, 0.0], [-99.5, -9.5, 524.0, -0.5]],
            }
        ),
    }
    quality: dict = {}
    if injection_verified is not None:
        quality["injection_verified"] = injection_verified
    if thermal_rating_verified is not None:
        quality["thermal_rating_verified"] = thermal_rating_verified
    if quality:
        row["quality"] = quality
    return row


def test_project_case_preserves_injection_and_thermal_rating_flags():
    projected = project_case(
        _full_case_row(injection_verified=True, thermal_rating_verified=False),
        "full",
    )
    assert projected["real_power_flow_ready"] is True
    assert projected["injection_verified"] is True
    assert projected["thermal_rating_verified"] is False


def test_match_feature_timestamp_exact_and_thermal_rating_gate():
    peak_ts = "2026-12-18T12:38:00+08:00"
    exact_no_thermal = project_case(
        _full_case_row(obs_time=peak_ts, injection_verified=True, thermal_rating_verified=False),
        "full",
    )
    res = match_feature_timestamp_to_cases(peak_ts, [exact_no_thermal])
    assert res["admitted"] is True
    assert res["reason"] == "exact_match_ready"
    assert res["injection_verified"] is True
    assert res["thermal_rating_verified"] is False
    assert res["overload_claim_allowed"] is False

    exact_with_thermal = project_case(
        _full_case_row(obs_time=peak_ts, injection_verified=True, thermal_rating_verified=True),
        "full",
    )
    res_ok = match_feature_timestamp_to_cases(peak_ts, [exact_with_thermal])
    assert res_ok["admitted"] is True
    assert res_ok["overload_claim_allowed"] is True


def test_match_feature_timestamp_forbids_silent_nearby_substitution_and_unready_case():
    peak_ts = "2026-12-18T12:38:00+08:00"
    nearby_5m = project_case(
        _full_case_row(case_id="b" * 64, obs_time="2026-12-18T12:43:00+08:00"),
        "full",
    )
    nearby_2m = project_case(
        _full_case_row(case_id="c" * 64, obs_time="2026-12-18T12:36:00+08:00"),
        "full",
    )
    res_miss = match_feature_timestamp_to_cases(peak_ts, [nearby_5m, nearby_2m])
    assert res_miss["admitted"] is False
    assert res_miss["reason"] == "no_exact_timestamp_match"
    assert res_miss["case"] is None
    assert [c["delta_minutes"] for c in res_miss["candidates"]] == [-2.0, 5.0]

    unready_exact = project_case(
        _full_case_row(case_id="d" * 64, obs_time=peak_ts, real_pf_ready=False),
        "branch",
    )
    res_unready = match_feature_timestamp_to_cases(peak_ts, [unready_exact])
    assert res_unready["admitted"] is False
    assert res_unready["reason"] == "case_not_real_power_flow_ready"
    assert res_unready["case"] is None


@pytest.mark.parametrize("fraction", ["000001", "010", "029999", "0000001"])
def test_display_rounding_never_admits_a_different_instant(fraction):
    target = "2026-12-18T12:38:00+08:00"
    candidate = _full_case_row(obs_time=f"2026-12-18T12:38:00.{fraction}+08:00", thermal_rating_verified=True)
    result = match_feature_timestamp_to_cases(target, [candidate])
    assert not result["admitted"] and not result["overload_claim_allowed"]
    assert result["reason"] == "no_exact_timestamp_match" and result["case"] is None
    assert all(item["delta_minutes"] != 0.0 for item in result["candidates"])


def test_exact_case_needs_one_eligible_authority_target():
    target = "2026-12-18T04:38:00Z"
    first = _full_case_row(thermal_rating_verified=True)
    other = _full_case_row(case_id="b" * 64)
    for cases in ([first, other], [other, first]):
        result = match_feature_timestamp_to_cases(target, cases)
        assert result["reason"] == "ambiguous_exact_timestamp_match"
        assert not result["admitted"] and not result["overload_claim_allowed"]
        assert result["case"] is None and len(result["candidates"]) == 2
    unknown = dict(other)
    unknown.pop("demo_only")
    assert not match_feature_timestamp_to_cases(target, [unknown])["admitted"]
    assert not match_feature_timestamp_to_cases(target, [first], gateway_bound=1)["admitted"]
    chosen = match_feature_timestamp_to_cases(target, [unknown, first])
    assert chosen["admitted"] and chosen["matched_case_id"] == first["case_id"]


def test_stage_national_case_blocks_read_when_real_power_flow_not_ready(tmp_path: Path):
    install_binding(tmp_path, "t1", "a1", authority="grid-simulator")
    called_tools: list[str] = []

    async def fake_invoke(tool_name: str, arguments: dict) -> dict:
        called_tools.append(tool_name)
        assert tool_name == "get_national_grid_case"
        return {
            "status": "ok",
            "data": {
                "case_id": "e" * 64,
                "artifact_ref": "f" * 64,
                "sha256": hashlib.sha256(b"dummy").hexdigest(),
                "bytes": 5,
                "package_format": "zip",
                "target_format": "pandapower",
                "engine_version": "3.4.0",
                "transport": {
                    "tool": "read_national_grid_case",
                    "encoding": "base64",
                    "max_chunk_bytes": 1024,
                },
                "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp(),
                "baseline": {"model_ref": "grid:ah", "model_revision": "1" * 64},
                "element_map": {
                    "schema": "gateway-element-map/1",
                    "file": "element-map.json",
                    "sha256": "2" * 64,
                },
                "quality": {
                    "demo_only": False,
                    "power_flow_ready": True,
                    "real_power_flow_ready": False,
                    "injection_verified": False,
                    "thermal_rating_verified": False,
                },
            },
        }

    broker = GatewayModelArtifactBroker(fake_invoke)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    with pytest.raises(ModelArtifactError, match="model_artifact_real_power_flow_not_ready"):
        asyncio.run(
            broker.stage_national_case(
                {"grid": "安徽电网", "case_kind": "branch", "history_at": "2026-12-18T12:38:00+08:00"},
                tmp_path,
                "t1",
                "a1",
                engine="pandapower",
                require_real_power_flow_ready=True,
                expires_at=expires_at,
            )
        )
    # read_national_grid_case MUST NOT be invoked when real_power_flow_ready is False.
    assert called_tools == ["get_national_grid_case"]


def test_execute_national_case_propagates_quality_flags_and_overload_gate(tmp_path: Path):
    journal = NationalCaseReceiptJournal(tmp_path / "case.sqlite3", "nf-exec")
    binding = {"connection_id": "conn-1", "instance_id": "inst-1"}

    # Blocked when require_real_power_flow_ready=True on non-full branch case
    branch_item = project_case(_full_case_row(real_pf_ready=False), "branch")
    blocked = execute_national_case_action(
        journal,
        binding,
        branch_item,
        action="run_ac_powerflow",
        engine="pandapower",
        require_real_power_flow_ready=True,
    )
    assert blocked["status"] == "blocked"
    assert blocked["gap"] == "case_not_real_power_flow_ready"

    # Full case with thermal_rating_verified=False -> delivered but overload_claim_allowed=False
    full_item = project_case(
        _full_case_row(real_pf_ready=True, injection_verified=True, thermal_rating_verified=False),
        "full",
    )
    delivered = execute_national_case_action(
        journal,
        binding,
        full_item,
        action="run_ac_powerflow",
        engine="pandapower",
        require_real_power_flow_ready=True,
        broker=lambda _q, _e: {
            "input_ref": "input:sha256:" + ("3" * 64),
            "artifact_ref": "4" * 64,
            "quality": {"injection_verified": True, "thermal_rating_verified": False},
        },
        solver=lambda _g, _e: {
            "authority_ref": "registered:grid-simulator",
            "run_ref": "run-nf-1",
            "solver_status": "converged",
            "metrics": {"total_active_loss_mw": 12.3},
            "evidence_ref": "ev-nf-1",
        },
    )
    assert delivered["status"] == "delivered"
    assert delivered["injection_verified"] is True
    assert delivered["thermal_rating_verified"] is False
    assert delivered["overload_claim_allowed"] is False
