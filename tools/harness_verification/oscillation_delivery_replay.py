"""Replay OscillationDelivery.tla fault counterexamples against the generated Python policy."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def compare_oscillation_delivery(counterexamples: dict[str, list[dict]]) -> None:
    from tools.grid_oscillation.oscillation_policy_generated import (
        admit_fixed_camera_labels,
        admit_oscillation_mode,
        allow_silent_fallback_to_synthetic,
        evaluate_node_response,
        select_disturbance_source,
        settle_oscillation_delivery,
    )

    assert len(counterexamples) == 6

    # OD1: pmu_replay without PMU data must block and never silently fall back to synthetic
    st1 = counterexamples["od1_pmu_fallback_synthetic"][-1]
    assert st1["requestedMode"] == "pmu_replay" and st1["activeMode"] == "synthetic_demo"
    assert admit_oscillation_mode("pmu_replay", has_connected_model=True, has_pmu_data=False) == "block_missing_authority"
    assert allow_silent_fallback_to_synthetic("pmu_replay", False) is False

    # OD2: missing explicit source must block for disambiguation, never silently substitute
    st2 = counterexamples["od2_silent_source_substitute"][-1]
    assert st2["sourceStatus"] == "specified_missing" and st2["sourceSubstituted"] is True
    assert select_disturbance_source("specified_missing") == "block_disambiguate"

    # OD3: stale scenario revision artifact must be rejected on delivery settlement
    st3 = counterexamples["od3_stale_scenario_publish"][-1]
    assert st3["delivered"] is True and st3["artifactScenarioRev"] != st3["scenarioRev"]
    assert settle_oscillation_delivery(
        model_rev_matches=(st3["artifactModelRev"] == st3["modelRev"]),
        scenario_rev_matches=(st3["artifactScenarioRev"] == st3["scenarioRev"]),
        mode="synthetic_demo",
        html_verified=True,
        zip_verified=True,
        digest_matches=True,
        reply_links_present=True,
        auxiliary_only=False,
    ) == "reject_stale_revision"

    # OD4: disconnected uncomputed stations must never be zero-filled
    st4 = counterexamples["od4_disconnected_zero_filled"][-1]
    assert st4["disconnectedZeroed"] is True
    assert evaluate_node_response("disconnected_uncomputed") == "keep_unknown_forbid_zero"

    # OD5: corrupted ZIP / mismatched inner-HTML digest must not settle delivered
    st5 = counterexamples["od5_corrupt_zip_digest_deliver"][-1]
    assert st5["delivered"] is True and st5["digestMatches"] is False
    assert settle_oscillation_delivery(
        model_rev_matches=True,
        scenario_rev_matches=True,
        mode="synthetic_demo",
        html_verified=st5["htmlVerified"],
        zip_verified=st5["zipVerified"],
        digest_matches=st5["digestMatches"],
        reply_links_present=st5["replyLinks"],
        auxiliary_only=st5["auxiliaryOnly"],
    ) == "partial_limited"

    # OD6: fixed-camera per-frame dynamic label ranking must be rejected
    st6 = counterexamples["od6_dynamic_frame_label_jump"][-1]
    assert st6["labelRanking"] == "per_frame_dynamic_rank"
    assert admit_fixed_camera_labels(True, st6["labelRanking"]) == "reject_frame_jumping"

    print("OscillationDelivery Python runtime policy matched all 6 TLC fault counterexamples.")
