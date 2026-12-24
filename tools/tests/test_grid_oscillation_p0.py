"""Synthetic sanitized P0 tests for Grid Oscillation Propagation (zero province/sample hardcoding)."""
from __future__ import annotations

from pathlib import Path
import zipfile

import pytest

from tools.grid_oscillation.delivery_packager import (
    package_oscillation_delivery,
    verify_delivery_artifacts,
)
from tools.grid_oscillation.model_bundle import (
    GridModelBundle,
    LineSpec,
    StationSpec,
    rank_candidate_sources,
    resolve_disturbance_source,
    validate_grid_bundle,
)
from tools.grid_oscillation.static_layout import (
    compute_fixed_camera_labels,
    verify_zero_layout_drift,
)
from tools.grid_oscillation.swing_solver import (
    OscillationScenario,
    run_oscillation_simulation,
)


def _synthetic_two_component_bundle() -> GridModelBundle:
    """8-station synthetic 500 kV grid (6-station main component + 2-station island + invalid extras)."""
    stations = (
        StationSpec("S1", "甲枢站", 500.0, lon=118.0, lat=30.0, inertia_m=5.0, damping_d=1.6, capacity_mw=2400.0, station_type="converter"),
        StationSpec("S2", "乙中站", 500.0, lon=118.6, lat=30.3, inertia_m=4.0, damping_d=1.4, capacity_mw=None),
        StationSpec("S3", "丙北站", 500.0, lon=119.1, lat=30.7, inertia_m=4.5, damping_d=1.4, capacity_mw=1500.0),
        StationSpec("S4", "丁东站", 500.0, lon=119.8, lat=30.2, inertia_m=4.0, damping_d=1.3),
        StationSpec("S5", "戊南站", 500.0, lon=118.9, lat=29.5, inertia_m=4.2, damping_d=1.5),
        StationSpec("S6", "己远站", 500.0, lon=120.4, lat=29.6, inertia_m=3.8, damping_d=1.2),
        # Disconnected island component
        StationSpec("ISO1", "孤岛一", 500.0, lon=121.0, lat=28.8, inertia_m=3.5, damping_d=1.2),
        StationSpec("ISO2", "孤岛二", 500.0, lon=121.4, lat=28.9, inertia_m=3.5, damping_d=1.2),
        # Lower-voltage station excluded when targeting 500 kV
        StationSpec("LV1", "下级站", 220.0, lon=118.2, lat=30.1),
        # Duplicate ID that must be excluded
        StationSpec("S1", "甲枢站重复", 500.0, lon=118.0, lat=30.0),
    )
    lines = (
        # Parallel double-circuit between S1 and S2 (must count as 1 unique neighbor, 2 parallel circuits)
        LineSpec("L1A", "甲乙一线", "S1", "S2", 500.0, coupling_k=14.0),
        LineSpec("L1B", "甲乙二线", "S1", "S2", 500.0, coupling_k=14.0),
        LineSpec("L2", "乙丙线", "S2", "S3", 500.0, coupling_k=12.0),
        LineSpec("L3", "乙戊线", "S2", "S5", 500.0, coupling_k=11.0),
        LineSpec("L4", "丙丁线", "S3", "S4", 500.0, coupling_k=10.0),
        LineSpec("L5", "丁己线", "S4", "S6", 500.0, coupling_k=9.0),
        LineSpec("L6", "戊丁线", "S5", "S4", 500.0, coupling_k=8.0),
        # Disconnected island line
        LineSpec("L_ISO", "孤岛联络线", "ISO1", "ISO2", 500.0, coupling_k=10.0),
        # Invalid records that must be excluded cleanly
        LineSpec("L_BAD", "断端线", "S1", "NO_SUCH", 500.0, coupling_k=10.0),
        LineSpec("L_LOOP", "自环线", "S2", "S2", 500.0, coupling_k=10.0),
        LineSpec("L_CROSS", "未核实跨层线", "S1", "LV1", 500.0, coupling_k=10.0),
    )
    return GridModelBundle(
        grid_name="合成测试网",
        model_revision="model-rev-1",
        source_authority="synthetic-offline-fixture",
        source_readiness="topology_review_only",
        stations=stations,
        lines=lines,
    )


def test_bundle_validation_parallel_circuits_and_source_disambiguation():
    bundle = _synthetic_two_component_bundle()
    validated = validate_grid_bundle(bundle, target_voltage_kv=500.0)

    assert validated["source_readiness_preserved"] == "topology_review_only"
    assert validated["source_readiness_upgraded"] is False
    assert validated["summary"]["valid_station_count"] == 8
    assert validated["summary"]["valid_line_count"] == 8
    assert validated["summary"]["component_count"] == 2
    assert len(validated["largest_component"]) == 6

    # S1 has 2 parallel circuits to S2, so unique neighbor count is 1 (not 2)
    assert len(validated["unique_neighbors"]["S1"]) == 1
    assert validated["parallel_circuit_counts"]["S1"] == 2
    # S2 connects to S1 (x2), S3, S5 -> 3 unique neighbors, 4 parallel circuits
    assert len(validated["unique_neighbors"]["S2"]) == 3
    assert validated["parallel_circuit_counts"]["S2"] == 4

    # Auto recommendation picks highest unique-neighbor station S2 and marks missing capacity unknown
    cands = rank_candidate_sources(validated)
    assert cands[0]["station_id"] == "S2"
    assert cands[0]["capacity_mw"] == "unknown"
    assert cands[0]["role_note"] == "candidate_demonstration_source_not_verified_incident_source"

    # Explicit source takes priority over recommendation
    ok_spec = resolve_disturbance_source(validated, requested_source="S1")
    assert ok_spec["verdict"] == "use_specified" and ok_spec["selected_station_id"] == "S1"

    # Missing or disconnected explicit source MUST block and NEVER silently substitute
    missing = resolve_disturbance_source(validated, requested_source="不存在厂站")
    assert missing["verdict"] == "block_disambiguate" and missing["selected_station_id"] is None

    disconn = resolve_disturbance_source(validated, requested_source="ISO1")
    assert disconn["verdict"] == "block_disambiguate" and disconn["selected_station_id"] is None


def test_mode_admission_forbids_silent_synthetic_fallback_and_topology_close():
    bundle = _synthetic_two_component_bundle()

    topo = run_oscillation_simulation(
        bundle,
        OscillationScenario(scenario_revision="s-topo", requested_mode="topology_only", requested_source="S1"),
    )
    assert topo["status"] == "blocked"
    assert topo["block_reason"] == "reject_topology_cannot_close"

    pmu_missing = run_oscillation_simulation(
        bundle,
        OscillationScenario(scenario_revision="s-pmu", requested_mode="pmu_replay", requested_source="S1"),
        has_pmu_data=False,
    )
    assert pmu_missing["status"] == "blocked"
    assert pmu_missing["block_reason"] == "block_missing_authority"
    assert pmu_missing["silent_fallback_allowed"] is False

    pro_missing = run_oscillation_simulation(
        bundle,
        OscillationScenario(scenario_revision="s-pro", requested_mode="pro_dynamic_sim", requested_source="S1"),
        has_pro_solver=False,
    )
    assert pro_missing["status"] == "blocked"
    assert pro_missing["block_reason"] == "block_missing_authority"
    assert pro_missing["silent_fallback_allowed"] is False


def test_swing_solver_physics_unknown_disconnected_and_attenuation_guard():
    bundle = _synthetic_two_component_bundle()
    sim = run_oscillation_simulation(
        bundle,
        OscillationScenario(
            scenario_revision="s-damped",
            requested_mode="synthetic_demo",
            requested_source="S1",
            step_power_mw=-600.0,
            event_start_s=0.5,
            duration_s=8.0,
            dt_s=0.01,
            arrival_threshold_hz=0.05,
            target_voltage_kv=500.0,
        ),
    )
    assert sim["status"] == "completed"
    assert sim["source_readiness_upgraded"] is False
    assert sim["quality_checks"]["numerical_finite"] is True
    assert sim["quality_checks"]["pre_disturbance_baseline_ok"] is True
    assert sim["quality_checks"]["step_convergence_ok"] is True
    assert sim["quality_checks"]["has_attenuation_evidence"] is True

    # Source S1 reaches threshold before far station S6
    assert sim["stations"]["S1"]["first_arrival_s"] is not None
    assert sim["stations"]["S6"]["first_arrival_s"] is not None
    assert sim["stations"]["S1"]["first_arrival_s"] < sim["stations"]["S6"]["first_arrival_s"]

    # Disconnected island stations MUST remain unknown_uncomputed (NEVER zero-filled!)
    assert sim["groups"]["disconnected_unknown"] == ["ISO1", "ISO2"]
    for iso in ("ISO1", "ISO2"):
        assert sim["stations"][iso]["reachability"] == "disconnected_uncomputed"
        assert sim["stations"][iso]["policy"] == "keep_unknown_forbid_zero"
        assert sim["stations"][iso]["freq_hz"] is None
        assert sim["stations"][iso]["peak_abs_freq_hz"] is None
    assert sim["lines"]["L_ISO"]["data_origin"] == "unknown_uncomputed"
    assert sim["lines"]["L_ISO"]["delta_p_mw"] is None

    # Undamped grid must NOT claim stabilized
    undamped_stations = tuple(
        StationSpec(
            st.station_id, st.name, st.voltage_kv, st.lon, st.lat,
            inertia_m=st.inertia_m, damping_d=0.0,
        )
        for st in bundle.stations
    )
    undamped_bundle = GridModelBundle(
        grid_name=bundle.grid_name,
        model_revision="model-undamped",
        source_authority=bundle.source_authority,
        source_readiness=bundle.source_readiness,
        stations=undamped_stations,
        lines=bundle.lines,
    )
    sim_undamped = run_oscillation_simulation(
        undamped_bundle,
        OscillationScenario(
            scenario_revision="s-undamped",
            requested_mode="synthetic_demo",
            requested_source="S1",
            step_power_mw=-400.0,
            duration_s=3.0,
            target_voltage_kv=500.0,
        ),
    )
    assert sim_undamped["quality_checks"]["has_attenuation_evidence"] is False
    assert sim_undamped["quality_checks"]["stability_conclusion"] == "no_attenuation_evidence_do_not_claim_stabilized"


def test_fixed_camera_labels_zero_drift_and_reject_dynamic_ranking():
    bundle = _synthetic_two_component_bundle()
    sim = run_oscillation_simulation(
        bundle,
        OscillationScenario(
            scenario_revision="s-layout",
            requested_source="S1",
            step_power_mw=-600.0,
            duration_s=2.0,
            dt_s=0.01,
            target_voltage_kv=500.0,
        ),
    )
    projected = {sid: (150.0 + i * 110.0, 240.0 + (i % 3) * 140.0) for i, sid in enumerate(sorted(sim["stations"]))}

    with pytest.raises(ValueError, match="reject_frame_jumping"):
        compute_fixed_camera_labels(projected, sim, ranking_mode="per_frame_dynamic_rank", fixed_camera=True)

    layout = compute_fixed_camera_labels(projected, sim, ranking_mode="static_topology_full_horizon", fixed_camera=True)
    drift = verify_zero_layout_drift(layout, sim)
    assert drift["frames_checked"] == 201
    assert drift["visible_label_count"] == 8
    assert drift["layout_changes"] == 0
    assert drift["stable"] is True
    assert drift["underline_combinations"] >= 2


def test_offline_packaging_readback_and_four_delivery_counterexamples(tmp_path: Path):
    bundle = _synthetic_two_component_bundle()
    sim = run_oscillation_simulation(
        bundle,
        OscillationScenario(
            scenario_revision="rev-2000mw",
            requested_source="S1",
            step_power_mw=-600.0,
            duration_s=2.0,
            dt_s=0.01,
            target_voltage_kv=500.0,
        ),
    )
    pkg = package_oscillation_delivery(sim, tmp_path)
    assert pkg["layout_drift"]["layout_changes"] == 0

    # Valid readback settles delivered with UTF-8 flags and exact HTML/ZIP parity
    ok = verify_delivery_artifacts(
        html_path=pkg["html_path"],
        zip_path=pkg["zip_path"],
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-2000mw",
        mode="synthetic_demo",
        reply_links_present=True,
        auxiliary_only=False,
    )
    assert ok["settlement"] == "delivered"
    assert ok["html_verified"] is True
    assert ok["zip_verified"] is True
    assert ok["utf8_flags_ok"] is True
    assert ok["digest_matches"] is True
    assert ok["external_url_detected"] is False

    # Counterexample 1: auxiliary history-only completion cannot close delivery
    aux_only = verify_delivery_artifacts(
        html_path=pkg["html_path"],
        zip_path=pkg["zip_path"],
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-2000mw",
        mode="synthetic_demo",
        reply_links_present=True,
        auxiliary_only=True,
    )
    assert aux_only["settlement"] == "partial_limited"

    # Counterexample 2: filename-only without clickable artifact links cannot close delivery
    no_links = verify_delivery_artifacts(
        html_path=pkg["html_path"],
        zip_path=pkg["zip_path"],
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-2000mw",
        mode="synthetic_demo",
        reply_links_present=False,
    )
    assert no_links["settlement"] == "partial_limited"

    # Counterexample 3: corrupted ZIP cannot close delivery
    bad_zip = tmp_path / "corrupt.zip"
    bad_zip.write_bytes(b"not-a-valid-zip-archive")
    corrupt = verify_delivery_artifacts(
        html_path=pkg["html_path"],
        zip_path=bad_zip,
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-2000mw",
        mode="synthetic_demo",
        reply_links_present=True,
    )
    assert corrupt["settlement"] == "partial_limited"

    # Counterexample 4: stale scenario revision HTML/ZIP is rejected
    stale = verify_delivery_artifacts(
        html_path=pkg["html_path"],
        zip_path=pkg["zip_path"],
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-3000mw-new",
        mode="synthetic_demo",
        reply_links_present=True,
    )
    assert stale["settlement"] == "reject_stale_revision"

    # Tampered standalone HTML breaks standalone-vs-ZIP digest parity
    tampered_html = tmp_path / "tampered.html"
    tampered_html.write_text(pkg["html_path"].read_text(encoding="utf-8") + "<!-- stale -->", encoding="utf-8")
    mismatch = verify_delivery_artifacts(
        html_path=tampered_html,
        zip_path=pkg["zip_path"],
        expected_model_revision="model-rev-1",
        expected_scenario_revision="rev-2000mw",
        mode="synthetic_demo",
        reply_links_present=True,
    )
    assert mismatch["settlement"] == "partial_limited"
    assert mismatch["digest_matches"] is False

    # Verify UTF-8 filename flag is explicitly set on non-ASCII archive entries
    with zipfile.ZipFile(pkg["zip_path"], "r") as zf:
        zh_entries = [info for info in zf.infolist() if not info.filename.isascii()]
        assert zh_entries
        assert all((info.flag_bits & 0x800) != 0 for info in zh_entries)
