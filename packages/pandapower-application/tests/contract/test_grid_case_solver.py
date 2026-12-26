"""Application adapter to the real registered AC solver, using a synthetic grid."""

from pathlib import Path
import runpy

from capstone_agent.grid_case_execution import build_local_authority_solver


def test_installed_adapter_validates_import_and_powerflow(tmp_path: Path) -> None:
    # Reuse the simulator's own public, synthetic bundle and grant fixture.
    fixture = Path(__file__).resolve().parents[3] / "grid-simulator/tests/test_artifact_import.py"
    provision = runpy.run_path(str(fixture))["provision"]
    ref, _ = provision(tmp_path, radial=True)
    solve = build_local_authority_solver()
    result = solve({"_workspace_dir": str(tmp_path), "input_ref": ref, "_task_id": "task"}, "pandapower")
    assert result["authority_ref"] == "registered:grid-simulator"
    assert result["solver_status"] == "converged"
    assert result["run_ref"].startswith("result:sha256:")
    assert result["evidence_ref"].startswith("evidence:sha256:")
    for key in ("total_active_loss_mw", "internal_line_active_loss_mw", "reference_slack_power_mw"):
        assert result["metrics"][key] > 0
