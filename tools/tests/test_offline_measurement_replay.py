"""Tests for the generic offline read-only measurement replay adapter and evaluator."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.offline_replay.evaluator import compare_numeric_points, evaluate_blind_submission
from tools.offline_replay.measurement_adapter import OfflineMeasurementReplayAdapter


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def test_offline_replay_adapter_enforces_source_guards_and_never_fabricates_zeros(tmp_path: Path):
    _write_jsonl(
        tmp_path / "snap.jsonl",
        [
            {"object": "0111000001", "metric": "30022001", "day": "2024-07-15", "sources": ["00210001"], "key_count": 1},
            {
                "object": "0111000001", "metric": "30022001", "day": "2024-07-15", "src": "00210001",
                "job": "job-1", "status": "verified_numeric_grid", "expected": 2, "count": 2, "unit": "MW",
                "points": [
                    ["2024-07-15T04:00:00+00:00", "-125.5", "valid"],
                    ["2024-07-15T04:15:00+00:00", "-130.0", "valid"],
                ],
            },
            {
                "object": "0111000002", "metric": "30022001", "day": "2024-07-15", "src": "00210001",
                "job": "job-empty", "status": "empty_unverified", "expected": 96, "count": 0, "unit": "MW", "points": [],
            },
            {
                "object": "0111000003", "metric": "30022001", "day": "2024-07-15", "src": "00210001",
                "job": "job-pend", "status": "not_available_yet", "expected": 96, "count": 0, "unit": "MW", "points": [],
            },
            {
                "object": "0111000003", "metric": "30022001", "day": "2024-07-15", "src": "00210001",
                "job": "job-pend", "status": "verified_numeric_grid", "expected": 1, "count": 1, "unit": "MW",
                "points": [["2024-07-15T04:00:00+00:00", "42.25", "valid"]],
            },
        ],
    )

    adapter = OfflineMeasurementReplayAdapter(tmp_path, declared_tables={"SG_DEV_PSPP_B"})

    # Reject object_id or object_table passed as data_source_id
    bad_id = adapter.query_series(
        object_id="0111000001", metric_id="30022001", data_source_id="0111000001", day="2024-07-15"
    )
    assert bad_id["status"] == "rejected" and bad_id["error_code"] == "object_id_is_not_measurement_source"

    bad_tbl = adapter.query_series(
        object_id="0111000001", metric_id="30022001", data_source_id="SG_DEV_PSPP_B", day="2024-07-15"
    )
    assert bad_tbl["status"] == "rejected" and bad_tbl["error_code"] == "object_table_is_not_measurement_source"

    # Verified query preserves exact Beijing time (+08:00) and negative sign
    ok = adapter.query_series(
        object_id="0111000001", metric_id="30022001", data_source_id="00210001", day="2024-07-15"
    )
    assert ok["status"] == "ok"
    assert ok["step_minutes"] == 15
    assert ok["points"][0] == {"timestamp_bj": "2024-07-15 12:00", "value": -125.5, "quality": "valid"}

    # Empty window forbids zero-fill
    empty = adapter.query_series(
        object_id="0111000002", metric_id="30022001", data_source_id="00210001", day="2024-07-15"
    )
    assert empty["status"] == "empty_unverified"
    assert empty["numeric_claim_verdict"] == "forbid_zero_fill"

    # Pending job recovery by job_id resolves to completed points
    recovered = adapter.read_job("job-pend")
    assert recovered["status"] == "ok" and recovered["points"][0]["value"] == 42.25

    # Missing scope returns not_covered_in_snapshot without fabricating zeros
    missing = adapter.query_series(
        object_id="0199999999", metric_id="30022001", data_source_id="00210001", day="2024-07-15"
    )
    assert missing["status"] == "not_covered_in_snapshot"


def test_offline_evaluator_detects_sign_flip_and_separates_delivery_from_causality():
    expected = {("obj1", "m1", "s1", 15, "2024-07-15 12:00"): -125.5}
    flipped = {("obj1", "m1", "s1", 15, "2024-07-15 12:00"): 125.5}
    diff = compare_numeric_points(expected, flipped)
    assert diff["passed"] is False and diff["sign_flipped_count"] == 1

    good_receipt = {
        "revision": 2,
        "source_binding_kind": "verified_measurement_source",
        "observation_state": "verified_points",
        "readback_digest_matches": True,
        "visibility": "visible_downloadable",
        "download_digest_matches": True,
        "dispatch_evidence_verified": False,
    }
    scored = evaluate_blind_submission(
        required_items=["A", "B", "C"],
        receipts_by_item={"A": good_receipt, "B": good_receipt, "C": good_receipt},
        current_revision=2,
        expected_points=expected,
        actual_points=expected,
    )
    assert scored["delivery_passed"] is True
    assert scored["numeric_passed"] is True
    assert scored["autonomous_passed"] is True
    assert scored["causality_verified"] is False


def test_local_sample02_snapshot_smoke_if_present():
    sample02_dir = Path("runs/dky3-offline/02/measurements")
    if not sample02_dir.is_dir():
        pytest.skip("Optional local offline sample 02 snapshot not present")
    adapter = OfflineMeasurementReplayAdapter(sample02_dir)
    assert adapter.summary["verified_points"] == 5328
    assert adapter.summary["verified_series"] == 62
    assert adapter.summary["jobs"] == 65
    # Pending job 1414494fbebb44759185f34a4358170e recovers cleanly to 96 verified points
    rec = adapter.read_job("1414494fbebb44759185f34a4358170e")
    assert rec["status"] == "ok" and rec["count"] == 96
