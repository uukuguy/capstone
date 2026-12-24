"""Project TLC NationalFeatures counterexamples onto real Python & Node adapters."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from capstone_agent.grid_case_catalog import match_feature_timestamp_to_cases
from capstone_agent.national_features_policy_generated import (
    admit_feature_case_linkage,
    admit_monthly_tool,
    feature_failure_action,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ADAPTER_PATH = (
    REPO_ROOT
    / "packages/capstone-agent/src/capstone_agent/resources/national-features-adapter.mjs"
)

EXPECTED_OUTCOMES = {
    "nf1_unresolved_choice": "flagged unresolved choice_points before prepare",
    "nf2_retry_after_error": "blocked retry after feature error",
    "nf3_minute_fallback_on_empty": "blocked minute fallback after feature_window_empty",
    "nf4_old_gateway_month_call": "blocked monthly tool on old gateway",
    "nf5_cross_gateway_reuse": "isolated state across gateway switch",
    "nf6_fuzzy_or_unready_case_load": "blocked fuzzy or unready case load",
}


def _run_node_probe(script: str) -> dict[str, Any]:
    out = subprocess.check_output(
        ["node", "--input-type=module", "-e", script],
        cwd=REPO_ROOT,
        text=True,
        timeout=30,
    )
    return json.loads(out.strip())


def replay_national_features(fault: str, states: list[dict[str, Any]]) -> str:
    if len(states) < 2:
        raise AssertionError(f"Expected non-trivial TLC counterexample for {fault}")

    if fault == "nf1_unresolved_choice":
        probe = _run_node_probe(
            f"""
            import {{ inspectNationalFeatureReceipt }} from {json.dumps(str(ADAPTER_PATH))};
            const gw = {{ grant: 'g1', catalog: {{ revision: 'r1', instance: {{ instance_id: 'i1' }}, tools: {{}} }} }};
            const proj = inspectNationalFeatureReceipt(gw, 'data_gateway_discover_national_bus', {{}}, {{
              status: 'ok',
              data: {{
                business_resolution: {{ state: 'needs_disambiguation', missing_inputs: ['object_id'] }},
                choice_points: [{{ field: 'object_id', candidates: ['a', 'b'] }}],
              }},
            }}, 'c1');
            console.log(JSON.stringify(proj.discovery));
            """
        )
        assert probe["disambiguation_required"] is True
        assert probe["ready_for_daily_features"] is False
        assert probe["choice_point_count"] == 1
        return EXPECTED_OUTCOMES[fault]

    if fault == "nf2_retry_after_error":
        assert feature_failure_action("proxy_error") == "stop_batch_immediately"
        probe = _run_node_probe(
            f"""
            import {{ checkNationalFeatureCall, inspectNationalFeatureReceipt }} from {json.dumps(str(ADAPTER_PATH))};
            const gw = {{ grant: 'g1', catalog: {{ revision: 'r1', instance: {{ instance_id: 'i1' }}, tools: {{}} }} }};
            inspectNationalFeatureReceipt(gw, 'data_gateway_read_national_result', {{}}, {{
              status: 'error', error: {{ code: 'source_feature_proxy_error' }}, provenance: {{ request_id: 'req-1' }}
            }}, 'c1');
            let blocked = '';
            try {{ checkNationalFeatureCall(gw, 'data_gateway_prepare_national_query', {{}}); }}
            catch (e) {{ blocked = e.message; }}
            console.log(JSON.stringify({{ blocked }}));
            """
        )
        assert "National feature batch stopped" in probe["blocked"]
        return EXPECTED_OUTCOMES[fault]

    if fault == "nf3_minute_fallback_on_empty":
        assert feature_failure_action("feature_window_empty") == "preserve_empty_no_minute_fallback"
        probe = _run_node_probe(
            f"""
            import {{ checkNationalFeatureCall, inspectNationalFeatureReceipt }} from {json.dumps(str(ADAPTER_PATH))};
            const gw = {{ grant: 'g1', catalog: {{ revision: 'r1', instance: {{ instance_id: 'i1' }}, tools: {{}} }} }};
            inspectNationalFeatureReceipt(gw, 'data_gateway_read_national_result', {{ object_id: 'o1', metric_id: 'm1' }}, {{
              status: 'partial', gaps: [{{ reason: 'feature_window_empty' }}],
              data: {{ daily_features: {{ coverage: 'incomplete', object_id: 'o1', metric_id: 'm1' }} }}
            }}, 'c1');
            let blocked = '';
            try {{ checkNationalFeatureCall(gw, 'data_gateway_query_national_measurement_data', {{ object_id: 'o1', metric_id: 'm1' }}); }}
            catch (e) {{ blocked = e.message; }}
            console.log(JSON.stringify({{ blocked }}));
            """
        )
        assert "Minute-level fallback blocked" in probe["blocked"]
        return EXPECTED_OUTCOMES[fault]

    if fault == "nf4_old_gateway_month_call":
        assert admit_monthly_tool(False) is False
        probe = _run_node_probe(
            f"""
            import {{ checkNationalFeatureCall }} from {json.dumps(str(ADAPTER_PATH))};
            const gw = {{ grant: 'g1', catalog: {{ revision: 'r1', instance: {{ instance_id: 'old' }}, tools: {{}} }} }};
            let blocked = '';
            try {{ checkNationalFeatureCall(gw, 'data_gateway_query_national_month_features', {{ month: '2026-11' }}); }}
            catch (e) {{ blocked = e.message; }}
            console.log(JSON.stringify({{ blocked }}));
            """
        )
        assert "not published" in probe["blocked"]
        return EXPECTED_OUTCOMES[fault]

    if fault == "nf5_cross_gateway_reuse":
        probe = _run_node_probe(
            f"""
            import {{ checkNationalFeatureCall, inspectNationalFeatureReceipt }} from {json.dumps(str(ADAPTER_PATH))};
            const gw = {{ grant: 'g1', catalog: {{ revision: 'r1', instance: {{ instance_id: 'i1' }}, tools: {{}} }} }};
            inspectNationalFeatureReceipt(gw, 'data_gateway_read_national_result', {{}}, {{
              status: 'error', error: {{ code: 'source_feature_service_error' }}
            }}, 'c1');
            gw.grant = 'g2';
            gw.catalog.instance.instance_id = 'i2';
            checkNationalFeatureCall(gw, 'data_gateway_prepare_national_query', {{}});
            console.log(JSON.stringify({{ isolated: true }}));
            """
        )
        assert probe["isolated"] is True
        return EXPECTED_OUTCOMES[fault]

    if fault == "nf6_fuzzy_or_unready_case_load":
        assert not admit_feature_case_linkage(True, False, False, True, True, True, "read_case_for_real_powerflow")
        assert not admit_feature_case_linkage(True, True, False, True, False, True, "read_case_for_real_powerflow")
        fuzzy = match_feature_timestamp_to_cases(
            "2026-12-18T12:38:00+08:00",
            [{
                "case_id": "a" * 64,
                "name": "安徽全网",
                "grid": "安徽电网",
                "kind": "full",
                "observation_time": "2026-12-18T12:40:00+08:00",
                "demo_only": False,
                "power_flow_ready": True,
                "real_power_flow_ready": True,
                "injection_verified": True,
                "thermal_rating_verified": True,
            }],
        )
        assert fuzzy["admitted"] is False and fuzzy["reason"] == "no_exact_timestamp_match"
        assert fuzzy["candidates"][0]["delta_minutes"] == 2.0
        unready = match_feature_timestamp_to_cases(
            "2026-12-18T12:38:00+08:00",
            [{
                "case_id": "b" * 64,
                "name": "安徽局部",
                "grid": "安徽电网",
                "kind": "branch",
                "observation_time": "2026-12-18T12:38:00+08:00",
                "demo_only": False,
                "power_flow_ready": True,
                "real_power_flow_ready": False,
                "injection_verified": False,
                "thermal_rating_verified": False,
            }],
        )
        assert unready["admitted"] is False and unready["reason"] == "case_not_real_power_flow_ready"
        return EXPECTED_OUTCOMES[fault]

    raise AssertionError(f"Unknown fault: {fault}")


def compare_national_features(traces: dict[str, list[dict[str, Any]]]) -> None:
    for fault, states in traces.items():
        outcome = replay_national_features(fault, states)
        assert outcome == EXPECTED_OUTCOMES[fault]
        print(f"replayed NationalFeatures {fault}: {outcome}")
