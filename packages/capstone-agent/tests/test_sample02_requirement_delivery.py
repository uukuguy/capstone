"""Offline formal & runtime tests for Sample 02 multi-region requirement delivery and source binding."""
from __future__ import annotations

from capstone_agent.data_gateway_mcp import declared_object_ids, declared_object_tables, measurement_source_error
from capstone_agent.requirement_delivery_policy import (
    admit_source_binding,
    claim_business_causality,
    evaluate_observation_state,
    evaluate_requirement_set,
    settle_requirement_item,
    settle_three_region_coverage,
)


def _delivered_receipt(*, revision: int = 2, dispatch_evidence_verified: bool = False) -> dict:
    return {
        "revision": revision,
        "source_binding_kind": "verified_measurement_source",
        "observation_state": "verified_points",
        "readback_digest_matches": True,
        "visibility": "visible_downloadable",
        "download_digest_matches": True,
        "dispatch_evidence_verified": dispatch_evidence_verified,
    }


def test_sample02_minimal_sanitized_counterexample_abc_progression():
    # Step 1: A, B, C required; 6 readable inputs exist; only A chart and A/B workbook published twice -> C missing.
    assert settle_three_region_coverage("delivered", "delivered", "limited", 2, True) == "partial_limited"
    step1 = evaluate_requirement_set(
        ["A", "B", "C"],
        {"A": _delivered_receipt(), "B": _delivered_receipt()},
        current_revision=2,
    )
    assert step1["overall"] == "partial_limited"
    assert step1["missing_or_limited"] == ["C"]

    # Step 2: Append C workbook with matching readback digest, but visibility is unknown -> still limited.
    c_unknown_vis = {**_delivered_receipt(), "visibility": "unknown"}
    step2 = evaluate_requirement_set(
        ["A", "B", "C"],
        {"A": _delivered_receipt(), "B": _delivered_receipt(), "C": c_unknown_vis},
        current_revision=2,
    )
    assert step2["overall"] == "partial_limited"
    assert step2["items"]["C"]["settlement"] == "limited"
    assert step2["items"]["C"]["reason"] == "visibility_unknown"

    # Step 3: After simulated reload, C reference is visible and downloadable with matching digest -> C delivered.
    step3 = evaluate_requirement_set(
        ["A", "B", "C"],
        {"A": _delivered_receipt(), "B": _delivered_receipt(), "C": _delivered_receipt(dispatch_evidence_verified=False)},
        current_revision=2,
    )
    assert step3["overall"] == "all_delivered"
    assert step3["missing_or_limited"] == []
    # File delivery alone never implies business causality is proven.
    assert step3["items"]["C"]["causality_verified"] is False
    assert claim_business_causality(True, False) is False
    assert claim_business_causality(True, True) is True


def test_sample02_single_variable_fault_mutations_all_rejected():
    base = _delivered_receipt()

    # Mutation 1: source replaced with object_id
    mut_source = {**base, "source_binding_kind": "object_id"}
    assert evaluate_requirement_set(["C"], {"C": mut_source}, current_revision=2)["overall"] == "partial_limited"
    assert admit_source_binding("object_id") == "reject"

    # Mutation 2: empty set treated as measured zero
    mut_empty = {**base, "observation_state": "empty_set"}
    assert evaluate_requirement_set(["C"], {"C": mut_empty}, current_revision=2)["overall"] == "partial_limited"
    assert evaluate_observation_state("empty_set") == "forbid_zero_fill"

    # Mutation 3: receipt from previous revision
    mut_rev = {**base, "revision": 1}
    res_rev = evaluate_requirement_set(["C"], {"C": mut_rev}, current_revision=2)
    assert res_rev["overall"] == "partial_limited"
    assert res_rev["items"]["C"]["reason"] == "stale_revision"

    # Mutation 4: download replaced with stale same-name file digest
    mut_dl = {**base, "download_digest_matches": False}
    res_dl = evaluate_requirement_set(["C"], {"C": mut_dl}, current_revision=2)
    assert res_dl["overall"] == "partial_limited"
    assert res_dl["items"]["C"]["reason"] == "stale_download_digest"
    assert settle_requirement_item(True, True, True, "visible_downloadable", False) == "limited"


def test_data_gateway_blocks_object_id_and_object_table_as_measurement_source():
    receipt = {
        "data": {
            "business_resolution": {
                "object": {"object_id": "0113000456", "table": "SG_DEV_PSPP_B"},
                "data_source_id": "DS_SD_SCADA",
            }
        },
        "provenance": {
            "directory_facts": {
                "schema": "gateway-directory-facts/1",
                "objects": [
                    {"id": "0113000789", "source_table": "SG_DEV_ESS_B", "data_source_id": "DS_NX_SCADA"},
                ],
                "data_sources": [{"id": "DS_JX_SCADA"}],
            }
        },
    }
    tables = declared_object_tables(receipt)
    obj_ids = declared_object_ids(receipt)
    assert "sg_dev_pspp_b" in tables
    assert "0113000456" in obj_ids and "0113000789" in obj_ids
    assert "ds_sd_scada" not in obj_ids and "ds_nx_scada" not in obj_ids and "ds_jx_scada" not in obj_ids

    # Passing object table -> blocked
    err_table = measurement_source_error(
        {"object_id": "0113000456", "metric_id": "30022001", "data_source_id": "SG_DEV_PSPP_B"},
        tables,
        obj_ids,
    )
    assert err_table == {
        "path": "/data_source_id",
        "rule": "object_table_is_not_measurement_source",
        "actual_type": "string",
    }

    # Passing declared object_id -> blocked
    err_id = measurement_source_error(
        {"object_id": "0113000456", "metric_id": "30022001", "data_source_id": "0113000789"},
        tables,
        obj_ids,
    )
    assert err_id == {
        "path": "/data_source_id",
        "rule": "object_id_is_not_measurement_source",
        "actual_type": "string",
    }

    # Passing self object_id directly without prior discovery receipt -> also blocked
    err_self = measurement_source_error(
        {"object_id": "999888777", "metric_id": "30022001", "data_source_id": "999888777"},
        set(),
        set(),
    )
    assert err_self == {
        "path": "/data_source_id",
        "rule": "object_id_is_not_measurement_source",
        "actual_type": "string",
    }

    # Valid measurement data_source_id -> allowed
    ok = measurement_source_error(
        {"object_id": "0113000456", "metric_id": "30022001", "data_source_id": "DS_SD_SCADA"},
        tables,
        obj_ids,
    )
    assert ok is None
