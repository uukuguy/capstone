"""Project TLC GridCase counterexamples onto real national grid case execution.

Verifies that every single-fault TLC counterexample (GC1-GC6) is rejected by
capstone_agent.grid_case_execution and capstone_agent.grid_case_policy_generated.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Any

from capstone_agent.grid_case_execution import (
    NationalCaseReceiptJournal,
    execute_national_case_action,
    recover_national_case_receipts,
)
from capstone_agent.grid_case_policy_generated import admit_case_action

EXPECTED_OUTCOMES = {
    "gc1_unbound": "rejected unbound dispatch",
    "gc2_topology_solve": "blocked topology powerflow",
    "gc3_stale_deliver": "rejected stale delivery",
    "gc4_spurious_wake": "enforced zero model wakes",
    "gc5_nonconv_overlay": "blocked non-converged overlay",
    "gc6_lose_receipt": "preserved receipt across recovery",
}


def _case_item(active_case: str, case_kind: str) -> dict[str, Any]:
    obs_time = "2026-12-20T23:59:00+08:00" if active_case == "c1" else "2026-12-21T00:00:00+08:00"
    if case_kind == "branch":
        return {
            "case_id": ("2" if active_case == "c1" else "5") * 64,
            "grid": "测试省网",
            "kind": "branch",
            "observation_time": obs_time,
            "demo_only": False,
            "power_flow_ready": True,
            "real_power_flow_ready": False,
            "engines": ["pandapower"],
            "model_ref": f"grid:replay-{active_case}",
        }
    return {
        "case_id": ("1" if active_case == "c1" else "6") * 64,
        "grid": "测试省网",
        "kind": "topology",
        "observation_time": obs_time,
        "demo_only": False,
        "power_flow_ready": False,
        "real_power_flow_ready": False,
        "engines": [],
        "model_ref": f"grid:replay-{active_case}",
    }


def _journal_revision(journal: NationalCaseReceiptJournal) -> int:
    rev = 0
    for item in journal.list_receipts():
        candidate = item.get("revision")
        if type(candidate) is int and candidate > rev:
            rev = candidate
    return rev


def replay_grid_case(fault: str, states: list[dict[str, Any]], directory: Path) -> str:
    if len(states) < 2:
        raise AssertionError(f"Expected non-trivial TLC counterexample for {fault}, got {len(states)} states")

    db_path = directory / f"{fault}.sqlite3"
    stream = f"grid-case-replay-{fault}"
    journal = NationalCaseReceiptJournal(db_path, stream)
    binding: dict[str, str] | None = None
    calls = {"broker": 0, "solver": 0}
    pending: dict[str, Any] | None = None
    last_delivered: dict[str, Any] | None = None
    last_case: dict[str, Any] | None = None

    def make_broker(artifact_suffix: str = "a"):
        def _broker(query: dict[str, Any], engine: str) -> dict[str, Any]:
            calls["broker"] += 1
            return {
                "input_ref": "input:sha256:" + ("e" * 64),
                "artifact_ref": artifact_suffix * 64,
            }

        return _broker

    def make_solver(*, converged: bool):
        def _solver(grant: dict[str, Any], engine: str) -> dict[str, Any]:
            calls["solver"] += 1
            if converged:
                return {
                    "authority_ref": "registered:grid-simulator",
                    "run_ref": f"run-{fault}-{calls['solver']}",
                    "solver_status": "converged",
                    "metrics": {"total_active_loss_mw": 1.75},
                    "evidence_ref": f"ev:{fault}:{calls['solver']}",
                }
            return {
                "authority_ref": "registered:grid-simulator",
                "run_ref": f"run-div-{fault}-{calls['solver']}",
                "solver_status": "not_converged",
                "diagnostic_ref": f"diag:{fault}:{calls['solver']}",
                "evidence_ref": f"ev-div:{fault}:{calls['solver']}",
                "gap": "ac_powerflow_diverged",
            }

        return _solver

    broker = make_broker()
    converged_solver = make_solver(converged=True)
    diverged_solver = make_solver(converged=False)

    for previous, state in zip(states, states[1:]):
        case_item = _case_item(state["activeCase"], state["caseKind"])

        # 1. BindGateway transition
        if not previous["bound"] and state["bound"]:
            assert not admit_case_action(
                False,
                state["caseKind"],
                False,
                state["caseKind"] == "branch",
                False,
                False,
                state["caseKind"] == "branch",
                state["caseKind"] == "branch",
                "run_ac_powerflow",
            )
            binding = {"connection_id": "conn-replay", "instance_id": "inst-replay"}
            continue

        # 2. SwitchCase transition (advances workspace revision)
        if state["revision"] > previous["revision"]:
            assert binding is not None
            switched = execute_national_case_action(
                journal,
                binding,
                case_item,
                action="open_topology",
            )
            assert switched["status"] == "delivered"
            assert switched["model_wakes"] == 0
            assert switched["revision"] > 0
            continue

        # 3. DispatchSolve transition
        if previous["inFlight"] == "none" and state["inFlight"] != "none":
            # GC1 fault: dispatch attempted while gateway is unbound
            if not state["bound"]:
                assert not admit_case_action(
                    False,
                    state["caseKind"],
                    False,
                    True,
                    False,
                    False,
                    True,
                    True,
                    "run_ac_powerflow",
                )
                blocked = execute_national_case_action(
                    journal,
                    None,
                    case_item,
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert blocked["status"] == "blocked"
                assert blocked["gap"] == "gateway_unbound"
                assert blocked["overlay_allowed"] is False
                assert blocked["model_wakes"] == 0
                assert calls == {"broker": 0, "solver": 0}
                return "rejected unbound dispatch"

            # GC4 fault: dispatch triggers a spurious model wake
            if state["modelWakes"] > previous["modelWakes"]:
                assert binding is not None
                assert admit_case_action(
                    True, "branch", False, True, False, False, True, True, "run_ac_powerflow"
                )
                delivered = execute_national_case_action(
                    journal,
                    binding,
                    case_item,
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert delivered["status"] == "delivered"
                assert delivered["model_wakes"] == 0
                assert delivered["read_plan"]["model_wakes"] == 0
                recalled = execute_national_case_action(
                    journal,
                    binding,
                    case_item,
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert recalled["mode"] == "recall"
                assert recalled["model_wakes"] == 0
                assert recalled["read_plan"]["model_wakes"] == 0
                assert calls == {"broker": 1, "solver": 1}
                return "enforced zero model wakes"

            pending = {
                "case_item": case_item,
                "case_kind": state["caseKind"],
                "req_tag": state["inFlight"],
                "base_rev": _journal_revision(journal),
            }
            continue

        # 4. SettleSolve transition
        if previous["inFlight"] != "none" and state["inFlight"] == "none":
            assert pending is not None and binding is not None

            # GC2 fault: topology case settled with a powerflow solver status
            if state["caseKind"] == "topology" and state["solverStatus"] != "none":
                assert not admit_case_action(
                    True, "topology", False, False, False, False, False, False, "run_ac_powerflow"
                )
                assert not admit_case_action(
                    True, "topology", False, True, False, False, True, True, "run_ac_powerflow"
                )
                blocked = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert blocked["status"] == "blocked"
                assert blocked["gap"] == "action_not_admitted_for_case_kind"
                assert blocked["solver_status"] is None
                assert blocked["overlay_allowed"] is False
                assert blocked["model_wakes"] == 0
                assert "open_topology" in blocked["next_offers"]
                assert "run_ac_powerflow" not in blocked["next_offers"]
                assert calls == {"broker": 0, "solver": 0}
                return "blocked topology powerflow"

            # GC3 fault: stale revision settled and delivered after revision moved forward
            if state["deliveredRev"] != 0 and state["deliveredRev"] != state["revision"]:
                stale_calls_before = dict(calls)
                stale = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                    expected_revision=pending["base_rev"],
                )
                assert stale["status"] == "stale_ignored"
                assert stale["mode"] == "stale_ignored"
                assert stale["overlay_allowed"] is False
                assert stale["model_wakes"] == 0
                assert calls == stale_calls_before

                # Also verify atomic compare-and-append rejects a concurrent mid-flight revision bump.
                def racing_solver(grant: dict[str, Any], engine: str) -> dict[str, Any]:
                    interleaved = execute_national_case_action(
                        journal,
                        binding,
                        case_item,
                        action="open_topology",
                        force_refresh=True,
                    )
                    assert interleaved["status"] == "delivered"
                    return converged_solver(grant, engine)

                race = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=racing_solver,
                    force_refresh=True,
                )
                assert race["status"] == "stale_ignored"
                assert race["gap"] == "concurrent_revision_conflict"
                assert race["overlay_allowed"] is False
                assert race["model_wakes"] == 0
                assert not any(
                    item.get("action") == "run_ac_powerflow"
                    and item.get("case_id") == pending["case_item"]["case_id"]
                    for item in journal.list_receipts()
                )
                return "rejected stale delivery"

            # GC5 fault: non-converged solve attempts to deliver/overlay results
            if state["solverStatus"] == "not_converged" and state["deliveredRev"] != 0:
                limited = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=diverged_solver,
                )
                assert limited["status"] == "limited"
                assert limited["solver_status"] == "not_converged"
                assert limited["converged"] is False
                assert limited["overlay_allowed"] is False
                assert limited["claim_full_operating_case"] is False
                assert limited["model_wakes"] == 0
                assert limited["diagnostic_ref"] is not None

                # Confirm non-converged receipts are never recalled as delivered overlays.
                retry = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=diverged_solver,
                )
                assert retry["mode"] == "refresh"
                assert retry["status"] == "limited"
                assert retry["overlay_allowed"] is False
                return "blocked non-converged overlay"

            # Nominal converged settlement
            if state["solverStatus"] == "converged" and state["deliveredRev"] == state["revision"]:
                delivered = execute_national_case_action(
                    journal,
                    binding,
                    pending["case_item"],
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert delivered["status"] == "delivered"
                assert delivered["mode"] == "refresh"
                assert delivered["solver_status"] == "converged"
                assert delivered["converged"] is True
                assert delivered["overlay_allowed"] is True
                assert delivered["model_wakes"] == 0
                last_delivered = delivered
                last_case = pending["case_item"]
                pending = None
                continue

            pending = None
            continue

        # 5. Recover transition
        if not previous["recovered"] and state["recovered"]:
            assert binding is not None
            reopened = NationalCaseReceiptJournal(db_path, stream)
            recovered = recover_national_case_receipts(reopened, binding)
            assert recovered["status"] == "recovered"
            assert recovered["model_wakes"] == 0

            # GC6 fault: recovery drops a persisted converged receipt
            if (
                state["persistedRev"] == state["revision"]
                and state["persistedRev"] != 0
                and (state["deliveredRev"] != state["persistedRev"] or state["solverStatus"] != "converged")
            ):
                assert last_delivered is not None and last_case is not None
                assert recovered["count"] >= 1
                assert recovered["revision"] >= last_delivered["revision"]
                slot = (
                    f"{last_case['case_id']}|{last_case['observation_time']}"
                    "|run_ac_powerflow|pandapower"
                )
                assert slot in recovered["receipts"]
                saved = recovered["receipts"][slot]
                assert saved["solver_status"] == "converged"
                assert saved["verified"] is True
                assert saved["run_ref"] == last_delivered["run_ref"]

                calls_before_recall = dict(calls)
                recalled = execute_national_case_action(
                    reopened,
                    binding,
                    last_case,
                    action="run_ac_powerflow",
                    engine="pandapower",
                    broker=broker,
                    solver=converged_solver,
                )
                assert recalled["status"] == "delivered"
                assert recalled["mode"] == "recall"
                assert recalled["solver_status"] == "converged"
                assert recalled["run_ref"] == last_delivered["run_ref"]
                assert recalled["model_wakes"] == 0
                assert calls == calls_before_recall
                return "preserved receipt across recovery"
            continue

        raise AssertionError(f"Unhandled GridCase transition for {fault}: {previous} -> {state}")

    raise AssertionError(f"Counterexample for {fault} ended without triggering expected runtime defense")


def compare_grid_case(traces: dict[str, list[dict[str, Any]]]) -> None:
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert set(traces) == set(EXPECTED_OUTCOMES), (set(traces), set(EXPECTED_OUTCOMES))
    with TemporaryDirectory() as name:
        root = Path(name)
        for fault, expected in EXPECTED_OUTCOMES.items():
            actual = replay_grid_case(fault, traces[fault], root / fault)
            assert actual == expected, (fault, actual, expected)
            print(f"GridCase replay {fault} -> {actual}")


def main() -> None:
    if not __debug__:
        raise RuntimeError("Run the verifier with Python assertions enabled")
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {sys.argv[0]} <path/to/tla2tools.jar>")
    from check import GRID_CASE_FAULTS, JAR_SHA256S, suite

    jar = Path(sys.argv[1]).resolve()
    if hashlib.sha256(jar.read_bytes()).hexdigest() not in JAR_SHA256S:
        raise ValueError("Expected the pinned tla2tools.jar release")
    traces = suite(jar, "GridCase", GRID_CASE_FAULTS)
    compare_grid_case(traces)


if __name__ == "__main__":
    main()
