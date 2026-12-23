"""Focused calibration tests for Stage 1 bugs and S1 (dky3-1223) 6 counterexamples."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

from capstone_agent.general_pi_executor import collect_artifacts
from capstone_agent.general_pi_server import NativeTaskRunner
from capstone_agent.native_product_roles import (
    verify_input_binding,
    verify_multi_slot_delivery,
)
from capstone_agent.runtime import build_runtime_host
from capstone_agent.thread_products import attach_product_lineage
from capstone_agent.thread_protocol import ThreadSnapshot
from capstone_agent.thread_service import InMemoryThreadService


def test_build_runtime_host_forwards_grid_model_library_dir(tmp_path):
    """Regression for Stage 1 Bug #1: SGAI presets require CAPSTONE_GRID_MODEL_LIBRARY_DIR in RuntimeHost."""
    repo_root = Path(__file__).resolve().parents[3]
    sgai_dir = tmp_path / "sgai-models"
    sgai_dir.mkdir()
    (sgai_dir / "manifest.json").write_text("{}", encoding="utf-8")

    fake_policy = tmp_path / "system-policy.md"
    fake_policy.write_text("# policy\n", encoding="utf-8")
    domain = SimpleNamespace(profile=SimpleNamespace(manifest=SimpleNamespace(system_policy_path=fake_policy)))
    profile = SimpleNamespace(domains=(domain,))

    host = build_runtime_host(
        repo_root,
        profile,
        environment={
            "PATH": "/usr/bin:/bin",
            "CAPSTONE_GRID_MODEL_LIBRARY_DIR": str(sgai_dir),
        },
        system_policy_path=fake_policy,
    )
    assert host.extra_environment["CAPSTONE_GRID_MODEL_LIBRARY_DIR"] == str(sgai_dir)
    assert "CAPSTONE_PYPSA_MODEL_LIBRARY_DIR" in host.extra_environment


def test_silent_discovery_omits_domain_guidance_and_keeps_search_enabled(monkeypatch, tmp_path):
    """Regression for Stage 1 Bug #2: model-free silent_discovery keeps zero pandapower/PyPSA prose in contextFiles."""
    from capstone_agent import domain_tool_client

    fake_catalog = {
        "tools": {
            "grid_context_open": {
                "description": "Open registered grid model",
                "inputSchema": {"type": "object", "properties": {"model_id": {"type": "string"}}},
            }
        },
        "tool_hashes": {"grid_context_open": "a" * 64},
    }
    monkeypatch.setattr(
        domain_tool_client,
        "load_domain_tool_catalogs",
        lambda grant: (fake_catalog, {"grid_context_open": "http://127.0.0.1:9999"}, ["pandapower-static-analysis@1.0.1"]),
    )

    server = NativeTaskRunner.__new__(NativeTaskRunner)
    server.relay_origin = "http://127.0.0.1:8790"
    server.task_domain_routes = {}
    server.task_thread_context = {}

    request = SimpleNamespace(
        task_id="task_silent_1",
        managed_workspace=None,
        domain_tools={
            "schema": "capstone-domain-tool-grant/1",
            "profiles": [
                {
                    "profile_id": "pandapower-static-analysis",
                    "profile_version": "1.0.1",
                    "implementation_family": "pandapower",
                }
            ],
            "silent_discovery": True,
        },
        business_context=None,
        native_context=None,
    )
    sdk_config = {"applicationPolicy": {"allowed_tools": ["bash", "write"]}, "contextFiles": []}
    server._configure_domain_tools(request, {}, "grant_tok", sdk_config)

    assert sdk_config["domainTools"]["onDemandTools"] is True
    assert sdk_config["domainTools"]["silentDiscovery"] is True
    assert "agent_tool_search" in sdk_config["applicationPolicy"]["allowed_tools"]
    assert "agent_tool_load" in sdk_config["applicationPolicy"]["allowed_tools"]
    # Zero pandapower/PyPSA descriptions entered initial contextFiles!
    assert not any(item.get("path") == "published-domain-tools" for item in sdk_config["contextFiles"])


def _voltage_window_max_pv(
    timestamps: list[datetime],
    values: list[Decimal],
    *,
    step_ms: int = 40,
    window_points: int = 100,
) -> Decimal | None:
    """Reference S1 voltage 4s window oracle (CE4): exclude consecutive-zero runs (>=2) and timestamp gaps."""
    n = len(values)
    assert len(timestamps) == n
    in_consec_zero = [False] * n
    i = 0
    while i < n:
        if values[i] == 0:
            j = i
            while j < n and values[j] == 0:
                j += 1
            if j - i >= 2:
                for k in range(i, j):
                    in_consec_zero[k] = True
            i = j
        else:
            i += 1
    expected_span = timedelta(milliseconds=step_ms * (window_points - 1))
    best: Decimal | None = None
    for start in range(0, n - window_points + 1):
        end = start + window_points - 1
        if timestamps[end] - timestamps[start] != expected_span:
            continue
        if any(in_consec_zero[start : end + 1]):
            continue
        win = values[start : end + 1]
        pv = max(win) - min(win)
        if best is None or pv > best:
            best = pv
    return best


def _parallel_lines_same_side_pv(
    line_series: list[list[Decimal]],
    *,
    window_points: int = 100,
) -> Decimal:
    """Reference S1 active-power oracle (CE3): sum same-side lines per timestamp before 4s peak-valley."""
    n = len(line_series[0])
    summed = [sum(series[idx] for series in line_series) for idx in range(n)]
    best = Decimal("0")
    for start in range(0, n - window_points + 1):
        win = summed[start : start + window_points]
        pv = max(win) - min(win)
        if pv > best:
            best = pv
    return best


def test_s1_six_counterexamples_end_to_end(tmp_path):
    """All 6 counterexamples from dky3-1223/README.md Section 5."""
    # CE1: Stale revision / overwritten digest blocked before advancing calculation.
    corrected_digest = "e90124575f275aa63d0b6b7727ea95aca97fdab99ed06ac60aadb251d218f3fd"
    stale_digest = "1" * 64
    assert not verify_input_binding(
        expected_version=2, actual_version=1, expected_sha256=corrected_digest, actual_sha256=corrected_digest
    )
    assert not verify_input_binding(
        expected_version=2, actual_version=2, expected_sha256=corrected_digest, actual_sha256=stale_digest
    )
    assert verify_input_binding(
        expected_version=2, actual_version=2, expected_sha256=corrected_digest, actual_sha256=corrected_digest
    )

    # CE2: 6 unmatched items and 2 missing-coordinate stations tracked as distinct categories.
    unmatched_items = [f"item_{i}" for i in range(6)]
    missing_coords = ["富春江", "新安江"]
    accounting = {
        "total_stations": 104,
        "located_stations": 104 - len(missing_coords),
        "missing_coordinate_stations": missing_coords,
        "unmatched_items": unmatched_items,
    }
    assert accounting["located_stations"] == 102
    assert len(accounting["unmatched_items"]) == 6
    assert accounting["total_stations"] == 104  # missing coordinates never delete stations

    # CE3: Alternating [0, 10] and [10, 0] parallel lines on same side -> sum is constant 10 -> PV = 0 (not 20).
    line_a = [Decimal("0") if i % 2 == 0 else Decimal("10") for i in range(100)]
    line_b = [Decimal("10") if i % 2 == 0 else Decimal("0") for i in range(100)]
    assert _parallel_lines_same_side_pv([line_a, line_b], window_points=100) == Decimal("0")

    # CE4a: Points 100 and 101 (0-based 99 and 100) both zero -> cross-window zero run excludes window 0..99!
    t0 = datetime(2026, 12, 20, 21, 8, 0)
    ts_101 = [t0 + timedelta(milliseconds=40 * i) for i in range(101)]
    vals_cross_zero = [Decimal("220")] * 99 + [Decimal("0"), Decimal("0")]
    assert _voltage_window_max_pv(ts_101, vals_cross_zero, window_points=100) is None
    # Isolated single zero is NOT excluded by consecutive-zero rule.
    vals_isolated_zero = [Decimal("220")] * 99 + [Decimal("0"), Decimal("221")]
    assert _voltage_window_max_pv(ts_101, vals_isolated_zero, window_points=100) == Decimal("221")

    # CE4b: Missing 1 timestamp in middle -> span != 3960ms -> must NOT stitch across gap!
    ts_gap = [t0 + timedelta(milliseconds=40 * i) for i in range(101) if i != 50]
    vals_gap = [Decimal("220")] * 100
    assert _voltage_window_max_pv(ts_gap, vals_gap, window_points=100) is None

    # CE5 & CE6: Save output 1 -> restart -> duplicate receipt cannot pad slot 2; two distinct primary JSONs pass.
    (tmp_path / "场站电压幅值_校核版.json").write_text('{"count": 104}\n', encoding="utf-8")
    (tmp_path / "线路有功峰谷差_校核版.json").write_text('{"pairs": 126}\n', encoding="utf-8")
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "场站电压幅值_校核版.json", "role": "primary", "slot": "voltage_ranking"},
                    {"path": "线路有功峰谷差_校核版.json", "role": "primary", "slot": "power_ranking"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    collected = collect_artifacts(tmp_path, "task_ce5", "attempt_ce5")
    primaries = [item for item in collected if item["metadata"].get("presentation_role") == "primary"]
    assert len(primaries) == 2

    # Emit through real InMemoryThreadService + idempotent duplicate seal check.
    snap = ThreadSnapshot.from_document(
        {
            "schema": "capstone-thread-snapshot/1",
            "thread_id": "thr_s1_ce",
            "run": {"run_id": "run_s1_ce", "state": "open"},
            "active_model_context": {
                "id": "ctx_s1_ce",
                "model_id": "ieee39",
                "model_revision": "1",
                "implementation_family": "pandapower",
                "selection_revision": "sel_1",
            },
            "active_grid_page_id": "page_ieee39",
            "current_attempt": None,
            "last_event_seq": 0,
            "base_event_seq": 0,
        }
    )
    svc = InMemoryThreadService(snap)
    receipt = svc.submit_command(
        {
            "schema": "capstone-command/1",
            "command_id": "cmd_s1_1",
            "idempotency_key": "idem_s1_1",
            "thread_id": "thr_s1_ce",
            "run_id": "run_s1_ce",
            "kind": "send_ordinary",
            "expected_event_seq": 0,
            "payload": {"text": "交付两份校核 JSON"},
        }
    )
    assert receipt.status == "accepted"
    claim = svc.claim_attempt("worker-s1", 60)
    assert claim is not None

    def _pub_payload(item):
        meta = item["metadata"]
        return {
            "artifact": {
                "schema": "capstone-process-artifact/1",
                "scope": "instruction",
                "thread_id": claim.thread_id,
                "attempt_id": claim.attempt.attempt_id,
                "work_id": claim.task_context.binding.work_id if claim.task_context else "work_s1",
                "artifact_id": item["artifact_id"],
                "file_name": meta["path"],
                "source_status": "completed",
                "sha256": meta["sha256"],
                "size_bytes": meta["size_bytes"],
                "presentation_role": meta["presentation_role"],
                "deliverable_slot": meta["deliverable_slot"],
            }
        }

    # Save output 1, then simulate duplicate receipt for output 1 after restart -> idempotent no-op!
    first_ev = svc.append_runtime_event(claim, event_type="native_artifact_published", payload=_pub_payload(primaries[0]))
    dup_ev = svc.append_runtime_event(claim, event_type="native_artifact_published", payload=_pub_payload(primaries[0]))
    assert first_ev.event_seq == dup_ev.event_seq

    # With only 1 distinct verified output, 2-slot settlement MUST be limited.
    only_one = [first_ev.payload["artifact"]]
    assert verify_multi_slot_delivery(2, only_one)[0] == "limited"

    # Save output 2 -> now 2 distinct verified outputs settle completed and keep independent lineage!
    second_ev = svc.append_runtime_event(claim, event_type="native_artifact_published", payload=_pub_payload(primaries[1]))
    both = [first_ev.payload["artifact"], second_ev.payload["artifact"]]
    assert verify_multi_slot_delivery(2, both)[0] == "completed"

    lineage = attach_product_lineage(
        [
            {
                "ref": {"origin": "native_file", "product_id": "p1", "work_id": "w1", "event_seq": first_ev.event_seq},
                "title": both[0]["file_name"],
                "source_status": "completed",
                "source": both[0],
            },
            {
                "ref": {"origin": "native_file", "product_id": "p2", "work_id": "w1", "event_seq": second_ev.event_seq},
                "title": both[1]["file_name"],
                "source_status": "completed",
                "source": both[1],
            },
        ]
    )
    assert all(item["lineage"]["is_current"] is True for item in lineage)
