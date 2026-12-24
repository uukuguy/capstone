"""Linearized swing-equation synthetic oscillation solver with strict Lean admission gates.

Implements M_i * theta_i'' + D_i * theta_i' = delta_P_i(t) - sum_j K_ij * (theta_i - theta_j)
using classic RK4 integration, pre-disturbance baseline checks, step-size convergence
checks, attenuation evidence checks, and strict unknown_uncomputed preservation for
disconnected stations (never zero-filled).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from tools.grid_oscillation.model_bundle import (
    GridModelBundle,
    LineSpec,
    StationSpec,
    resolve_disturbance_source,
    validate_grid_bundle,
)
from tools.grid_oscillation.oscillation_policy_generated import (
    admit_oscillation_mode,
    allow_silent_fallback_to_synthetic,
    allow_upgrade_source_readiness,
    evaluate_node_response,
)

ALGORITHM_VERSION = "linearized-swing-rk4/1.0"
NOMINAL_FREQ_HZ = 50.0


@dataclass(frozen=True)
class OscillationScenario:
    scenario_revision: str
    requested_mode: str = "synthetic_demo"
    requested_source: str | None = None
    step_power_mw: float = -500.0
    power_unit: str = "MW"
    power_direction: str = "loss_of_injection"
    balance_mode: str = "distributed_slack"
    event_start_s: float = 0.5
    duration_s: float = 4.0
    dt_s: float = 0.01
    arrival_threshold_hz: float = 0.02
    target_voltage_kv: float | None = None
    base_mva: float = 100.0


def _integrate_component(
    station_ids: list[str],
    stations: dict[str, StationSpec],
    lines: list[LineSpec],
    source_id: str,
    scenario: OscillationScenario,
    *,
    dt_s: float,
) -> tuple[list[float], dict[str, list[float]], dict[str, list[float]]]:
    n = len(station_ids)
    idx_of = {sid: i for i, sid in enumerate(station_ids)}
    m_vals = [max(0.2, float(stations[sid].inertia_m)) for sid in station_ids]
    d_vals = [max(0.0, float(stations[sid].damping_d)) for sid in station_ids]

    adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for ln in lines:
        u = idx_of.get(ln.from_station_id)
        v = idx_of.get(ln.to_station_id)
        if u is not None and v is not None:
            k = float(ln.coupling_k)
            adj[u].append((v, k))
            adj[v].append((u, k))

    # Incremental power vector in per-unit
    dp_pu = [0.0] * n
    src_i = idx_of[source_id]
    step_pu = float(scenario.step_power_mw) / max(1.0, float(scenario.base_mva))
    if scenario.balance_mode == "distributed_slack" and n > 1:
        dp_pu[src_i] = step_pu
        total_other_m = sum(m_vals[i] for i in range(n) if i != src_i)
        for i in range(n):
            if i != src_i:
                dp_pu[i] = -step_pu * (m_vals[i] / total_other_m)
    else:
        dp_pu[src_i] = step_pu

    def deriv(t: float, theta: list[float], omega: list[float]) -> tuple[list[float], list[float]]:
        active = t >= scenario.event_start_s - 1e-12
        d_theta = list(omega)
        d_omega = [0.0] * n
        for i in range(n):
            coupling_sum = 0.0
            ti = theta[i]
            for j, k_ij in adj[i]:
                coupling_sum += k_ij * (ti - theta[j])
            p_in = dp_pu[i] if active else 0.0
            d_omega[i] = (p_in - d_vals[i] * omega[i] - coupling_sum) / m_vals[i]
        return d_theta, d_omega

    steps = int(round(scenario.duration_s / dt_s))
    times: list[float] = []
    theta_hist: dict[str, list[float]] = {sid: [] for sid in station_ids}
    freq_hist: dict[str, list[float]] = {sid: [] for sid in station_ids}

    theta = [0.0] * n
    omega = [0.0] * n
    hz_scale = NOMINAL_FREQ_HZ / (2.0 * math.pi)

    for step in range(steps + 1):
        t = round(step * dt_s, 6)
        times.append(t)
        for i, sid in enumerate(station_ids):
            theta_hist[sid].append(theta[i])
            freq_hist[sid].append(omega[i] * hz_scale)
        if step == steps:
            break
        k1_t, k1_w = deriv(t, theta, omega)
        t2 = [theta[i] + 0.5 * dt_s * k1_t[i] for i in range(n)]
        w2 = [omega[i] + 0.5 * dt_s * k1_w[i] for i in range(n)]
        k2_t, k2_w = deriv(t + 0.5 * dt_s, t2, w2)
        t3 = [theta[i] + 0.5 * dt_s * k2_t[i] for i in range(n)]
        w3 = [omega[i] + 0.5 * dt_s * k2_w[i] for i in range(n)]
        k3_t, k3_w = deriv(t + 0.5 * dt_s, t3, w3)
        t4 = [theta[i] + dt_s * k3_t[i] for i in range(n)]
        w4 = [omega[i] + dt_s * k3_w[i] for i in range(n)]
        k4_t, k4_w = deriv(t + dt_s, t4, w4)
        for i in range(n):
            theta[i] += (dt_s / 6.0) * (k1_t[i] + 2.0 * k2_t[i] + 2.0 * k3_t[i] + k4_t[i])
            omega[i] += (dt_s / 6.0) * (k1_w[i] + 2.0 * k2_w[i] + 2.0 * k3_w[i] + k4_w[i])

    return times, theta_hist, freq_hist


def run_oscillation_simulation(
    bundle: GridModelBundle,
    scenario: OscillationScenario,
    *,
    has_pro_solver: bool = False,
    has_pmu_data: bool = False,
) -> dict[str, Any]:
    """Run admission checks, resolve source, solve swing equation, and return typed evidence."""
    validated = validate_grid_bundle(bundle, target_voltage_kv=scenario.target_voltage_kv)
    has_connected = len(validated["largest_component"]) >= 2

    mode_verdict = admit_oscillation_mode(
        scenario.requested_mode,
        has_connected_model=has_connected,
        has_pro_solver=has_pro_solver,
        has_pmu_data=has_pmu_data,
    )
    if mode_verdict != "allow_mode":
        return {
            "status": "blocked",
            "block_reason": mode_verdict,
            "requested_mode": scenario.requested_mode,
            "silent_fallback_allowed": allow_silent_fallback_to_synthetic(
                scenario.requested_mode,
                has_pro_solver if scenario.requested_mode == "pro_dynamic_sim" else has_pmu_data,
            ),
            "model_revision": bundle.model_revision,
            "scenario_revision": scenario.scenario_revision,
            "validated": validated,
        }

    source_resolution = resolve_disturbance_source(validated, requested_source=scenario.requested_source)
    if source_resolution["verdict"] not in ("use_specified", "use_recommended"):
        return {
            "status": "blocked",
            "block_reason": source_resolution["verdict"],
            "source_resolution": source_resolution,
            "model_revision": bundle.model_revision,
            "scenario_revision": scenario.scenario_revision,
            "validated": validated,
        }

    source_id = source_resolution["selected_station_id"]
    comp_ids = list(validated["largest_component"])
    comp_set = set(comp_ids)
    valid_stations: dict[str, StationSpec] = validated["valid_stations"]
    valid_lines: list[LineSpec] = validated["valid_lines"]
    comp_lines = [ln for ln in valid_lines if ln.from_station_id in comp_set and ln.to_station_id in comp_set]

    times, theta_hist, freq_hist = _integrate_component(
        comp_ids, valid_stations, comp_lines, source_id, scenario, dt_s=scenario.dt_s
    )
    # Step-size convergence check at dt/2
    _, _, freq_half = _integrate_component(
        comp_ids, valid_stations, comp_lines, source_id, scenario, dt_s=scenario.dt_s / 2.0
    )

    # Verify numerical finiteness & pre-disturbance baseline
    finite_ok = True
    pre_baseline_max = 0.0
    max_step_diff_hz = 0.0
    for sid in comp_ids:
        for k, t in enumerate(times):
            val = freq_hist[sid][k]
            ang = theta_hist[sid][k]
            if not (math.isfinite(val) and math.isfinite(ang)):
                finite_ok = False
                break
            if t < scenario.event_start_s - 1e-9:
                pre_baseline_max = max(pre_baseline_max, abs(val))
            half_val = freq_half[sid][2 * k]
            max_step_diff_hz = max(max_step_diff_hz, abs(val - half_val))
        if not finite_ok:
            break

    if not finite_ok:
        return {
            "status": "failed_numerical_check",
            "block_reason": "non_finite_waveform",
            "model_revision": bundle.model_revision,
            "scenario_revision": scenario.scenario_revision,
            "validated": validated,
        }

    # Build station results: computed vs disconnected_uncomputed (NEVER zero-filled!)
    station_results: dict[str, dict[str, Any]] = {}
    reached_stations: list[str] = []
    not_reached_stations: list[str] = []
    disconnected_unknown_stations: list[str] = []

    post_indices = [i for i, t in enumerate(times) if t >= scenario.event_start_s]
    mid_split = post_indices[len(post_indices) // 2] if post_indices else 0
    late_start = post_indices[int(len(post_indices) * 0.75)] if post_indices else 0

    peak_early = 0.0
    peak_late = 0.0

    for sid in sorted(valid_stations):
        st = valid_stations[sid]
        if sid not in comp_set:
            policy = evaluate_node_response("disconnected_uncomputed")
            disconnected_unknown_stations.append(sid)
            station_results[sid] = {
                "station_id": sid,
                "name": st.name,
                "reachability": "disconnected_uncomputed",
                "policy": policy,
                "data_origin": "unknown_uncomputed",
                "first_arrival_s": None,
                "peak_abs_freq_hz": None,
                "peak_time_s": None,
                "freq_hz": None,
                "theta_rad": None,
            }
            continue

        f_series = freq_hist[sid]
        a_series = theta_hist[sid]
        peak_val = 0.0
        peak_t = scenario.event_start_s
        first_arrival: float | None = None
        for i in post_indices:
            av = abs(f_series[i])
            if av > peak_val:
                peak_val = av
                peak_t = times[i]
            if first_arrival is None and av >= scenario.arrival_threshold_hz:
                first_arrival = times[i]
            if i <= mid_split:
                peak_early = max(peak_early, av)
            if i >= late_start:
                peak_late = max(peak_late, av)

        if first_arrival is not None:
            reach = "computed_reached"
            reached_stations.append(sid)
        else:
            reach = "computed_below_threshold"
            not_reached_stations.append(sid)

        station_results[sid] = {
            "station_id": sid,
            "name": st.name,
            "reachability": reach,
            "policy": evaluate_node_response(reach),
            "data_origin": scenario.requested_mode,
            "first_arrival_s": first_arrival,
            "peak_abs_freq_hz": round(peak_val, 6),
            "peak_time_s": peak_t,
            "freq_hz": [round(x, 6) for x in f_series],
            "theta_rad": [round(x, 6) for x in a_series],
        }

    # Line active power increments delta_P_ij = K_ij * (theta_i - theta_j) * base_mva
    line_results: dict[str, dict[str, Any]] = {}
    for ln in valid_lines:
        if ln.from_station_id in comp_set and ln.to_station_id in comp_set:
            th_u = theta_hist[ln.from_station_id]
            th_v = theta_hist[ln.to_station_id]
            dp_mw = [
                round(ln.coupling_k * (th_u[i] - th_v[i]) * scenario.base_mva, 4)
                for i in range(len(times))
            ]
            peak_dp = max((abs(x) for x in dp_mw), default=0.0)
            line_results[ln.line_id] = {
                "line_id": ln.line_id,
                "name": ln.name,
                "from_station_id": ln.from_station_id,
                "to_station_id": ln.to_station_id,
                "data_origin": scenario.requested_mode,
                "peak_abs_delta_p_mw": round(peak_dp, 4),
                "delta_p_mw": dp_mw,
            }
        else:
            line_results[ln.line_id] = {
                "line_id": ln.line_id,
                "name": ln.name,
                "from_station_id": ln.from_station_id,
                "to_station_id": ln.to_station_id,
                "data_origin": "unknown_uncomputed",
                "peak_abs_delta_p_mw": None,
                "delta_p_mw": None,
            }

    attenuation_ratio = (peak_late / peak_early) if peak_early > 1e-9 else 1.0
    has_attenuation_evidence = peak_early > 1e-9 and attenuation_ratio <= 0.80
    stability_conclusion = (
        "attenuation_observed_within_window"
        if has_attenuation_evidence
        else "no_attenuation_evidence_do_not_claim_stabilized"
    )

    return {
        "status": "completed",
        "algorithm_version": ALGORITHM_VERSION,
        "mode": scenario.requested_mode,
        "data_origin_label": "synthetic_demonstration_not_measured_pmu",
        "source_readiness_preserved": bundle.source_readiness,
        "source_readiness_upgraded": allow_upgrade_source_readiness(scenario.requested_mode),
        "model_revision": bundle.model_revision,
        "scenario_revision": scenario.scenario_revision,
        "source_station_id": source_id,
        "source_resolution": source_resolution,
        "parameters": {
            "step_power_mw": scenario.step_power_mw,
            "power_unit": scenario.power_unit,
            "power_direction": scenario.power_direction,
            "balance_mode": scenario.balance_mode,
            "event_start_s": scenario.event_start_s,
            "duration_s": scenario.duration_s,
            "dt_s": scenario.dt_s,
            "arrival_threshold_hz": scenario.arrival_threshold_hz,
            "base_mva": scenario.base_mva,
        },
        "quality_checks": {
            "numerical_finite": finite_ok,
            "pre_disturbance_baseline_max_abs_hz": round(pre_baseline_max, 9),
            "pre_disturbance_baseline_ok": pre_baseline_max <= 1e-9,
            "half_step_max_diff_hz": round(max_step_diff_hz, 6),
            "step_convergence_ok": max_step_diff_hz <= 0.05,
            "attenuation_ratio_late_over_early": round(attenuation_ratio, 4),
            "has_attenuation_evidence": has_attenuation_evidence,
            "stability_conclusion": stability_conclusion,
        },
        "times_s": times,
        "stations": station_results,
        "lines": line_results,
        "groups": {
            "computed_reached": sorted(reached_stations),
            "computed_below_threshold": sorted(not_reached_stations),
            "disconnected_unknown": sorted(disconnected_unknown_stations),
        },
        "validated": validated,
    }
