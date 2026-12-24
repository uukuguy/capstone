"""Project TLC RequirementDelivery counterexamples onto real Capstone guards."""
from __future__ import annotations

from typing import Any

from capstone_agent.data_gateway_mcp import declared_object_ids, measurement_source_error
from capstone_agent.requirement_delivery_policy import (
    admit_source_binding,
    claim_business_causality,
    evaluate_observation_state,
    evaluate_requirement_set,
    settle_requirement_item,
    settle_three_region_coverage,
)

EXPECTED_OUTCOMES = {
    "rd1_object_id_as_source": "rejected object_id passed as data_source_id",
    "rd2_empty_as_zero": "forbade treating empty set as measured zero",
    "rd3_stale_revision_receipt": "rejected stale revision receipt",
    "rd4_duplicate_offsets_missing": "rejected duplicate publish offsetting missing region C",
    "rd5_unknown_visibility_deliver": "blocked delivery while visibility remained unknown",
    "rd6_stale_same_name_download": "rejected stale same-name download digest",
}


def replay_requirement_delivery(fault: str, states: list[dict[str, Any]]) -> str:
    if len(states) < 2:
        raise AssertionError(f"Expected non-trivial TLC counterexample for {fault}")

    if fault == "rd1_object_id_as_source":
        assert admit_source_binding("object_id") == "reject"
        ids = declared_object_ids({
            "data": {
                "business_resolution": {
                    "object": {"object_id": "0036110099", "table": "SG_DEV_PWRPLANT"},
                    "data_source_id": "DS_PROV_01",
                }
            }
        })
        assert "0036110099" in ids
        err = measurement_source_error(
            {"object_id": "0036110099", "metric_id": "30022001", "data_source_id": "0036110099"},
            tables=set(),
            object_ids=ids,
        )
        assert err is not None and err["rule"] == "object_id_is_not_measurement_source"
        return EXPECTED_OUTCOMES[fault]

    if fault == "rd2_empty_as_zero":
        assert evaluate_observation_state("empty_set") == "forbid_zero_fill"
        assert evaluate_observation_state("busy") == "forbid_zero_fill"
        assert evaluate_observation_state("unavailable") == "forbid_zero_fill"
        return EXPECTED_OUTCOMES[fault]

    if fault == "rd3_stale_revision_receipt":
        assert settle_requirement_item(False, True, True, "visible_downloadable", True) == "limited"
        res = evaluate_requirement_set(
            ["C"],
            {"C": {
                "revision": 1,
                "source_binding_kind": "verified_measurement_source",
                "observation_state": "verified_points",
                "readback_digest_matches": True,
                "visibility": "visible_downloadable",
                "download_digest_matches": True,
            }},
            current_revision=2,
        )
        assert res["overall"] == "partial_limited"
        assert res["items"]["C"]["reason"] == "stale_revision"
        return EXPECTED_OUTCOMES[fault]

    if fault == "rd4_duplicate_offsets_missing":
        assert settle_three_region_coverage("delivered", "delivered", "limited", 2, True) == "partial_limited"
        res = evaluate_requirement_set(
            ["A", "B", "C"],
            {
                "A": {
                    "revision": 2,
                    "source_binding_kind": "verified_measurement_source",
                    "observation_state": "verified_points",
                    "readback_digest_matches": True,
                    "visibility": "visible_downloadable",
                    "download_digest_matches": True,
                },
                "B": {
                    "revision": 2,
                    "source_binding_kind": "verified_measurement_source",
                    "observation_state": "verified_points",
                    "readback_digest_matches": True,
                    "visibility": "visible_downloadable",
                    "download_digest_matches": True,
                },
            },
            current_revision=2,
        )
        assert res["overall"] == "partial_limited"
        assert res["missing_or_limited"] == ["C"]
        return EXPECTED_OUTCOMES[fault]

    if fault == "rd5_unknown_visibility_deliver":
        assert settle_requirement_item(True, True, True, "unknown", True) == "limited"
        assert claim_business_causality(True, False) is False
        res = evaluate_requirement_set(
            ["C"],
            {"C": {
                "revision": 2,
                "source_binding_kind": "verified_measurement_source",
                "observation_state": "verified_points",
                "readback_digest_matches": True,
                "visibility": "unknown",
                "download_digest_matches": True,
            }},
            current_revision=2,
        )
        assert res["overall"] == "partial_limited"
        assert res["items"]["C"]["reason"] == "visibility_unknown"
        return EXPECTED_OUTCOMES[fault]

    if fault == "rd6_stale_same_name_download":
        assert settle_requirement_item(True, True, True, "visible_downloadable", False) == "limited"
        res = evaluate_requirement_set(
            ["C"],
            {"C": {
                "revision": 2,
                "source_binding_kind": "verified_measurement_source",
                "observation_state": "verified_points",
                "readback_digest_matches": True,
                "visibility": "visible_downloadable",
                "download_digest_matches": False,
            }},
            current_revision=2,
        )
        assert res["overall"] == "partial_limited"
        assert res["items"]["C"]["reason"] == "stale_download_digest"
        return EXPECTED_OUTCOMES[fault]

    raise AssertionError(f"Unknown fault: {fault}")


def compare_requirement_delivery(traces: dict[str, list[dict[str, Any]]]) -> None:
    for fault, states in traces.items():
        outcome = replay_requirement_delivery(fault, states)
        assert outcome == EXPECTED_OUTCOMES[fault]
        print(f"replayed RequirementDelivery {fault}: {outcome}")
