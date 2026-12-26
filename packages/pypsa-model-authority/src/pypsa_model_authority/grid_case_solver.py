"""AC case adapter owned by the installed PyPSA authority."""
from collections.abc import Mapping
import os
from pathlib import Path
from typing import Any

from . import operations, power_operations
from .references import verify_operation_pair
from .store import ModelStoreError


def solve(*, workspace_dir: Path, input_ref: str, run_id: str) -> dict[str, Any]:
    """The modeling and power operation stores must belong to the same run."""
    ops_dir = workspace_dir.parent / "operations"
    ops_dir.mkdir(mode=0o700, exist_ok=True)
    os.chmod(ops_dir, 0o700)
    try:
        imported = operations.execute(
            "model.artifact.import",
            {"input_ref": input_ref},
            workspace_dir,
            run_id=run_id,
        )
        result = power_operations.execute_operation(
            "operations.ac_powerflow",
            {"model_ref": imported["model_ref"]},
            ops_dir,
            workspace_dir,
            run_id=run_id,
        )
    except (operations.ModelCapabilityError, power_operations.OperationError) as exc:
        code = getattr(exc, "code", None) or "pypsa_powerflow_failed"
        return {
            "authority_ref": "registered:pypsa-model-authority",
            "run_ref": run_id,
            "solver_status": "not_converged" if code == "ac_not_converged" else "failed",
            "gap": code,
        }

    if isinstance(result, Mapping) and result.get("converged") is True:
        evidence_refs = result.get("evidence_refs")
        try:
            if not isinstance(evidence_refs, list) or len(evidence_refs) != 1 or not isinstance(evidence_refs[0], str):
                raise ModelStoreError("missing AC power flow evidence")
            evidence, verified = verify_operation_pair(ops_dir, workspace_dir, run_id, evidence_refs[0])
            summary_source = verified.document.get("details")
            if (verified.reference != result.get("result_ref")
                    or verified.document.get("capability") != "operations.ac_powerflow"
                    or verified.document.get("model_ref") != imported["model_ref"]
                    or not isinstance(summary_source, Mapping)
                    or summary_source.get("converged") is not True):
                raise ModelStoreError("AC power flow result does not match the import")
        except ModelStoreError:
            return {
                "authority_ref": "registered:pypsa-model-authority",
                "run_ref": run_id,
                "solver_status": "failed",
                "gap": "authority_evidence_invalid",
            }
        summary_keys = (
            "bus_count",
            "line_count",
            "min_voltage_pu",
            "max_voltage_pu",
            "max_line_loading_mw",
            "total_line_active_loss_mw",
        )
        metrics = {
            key: summary_source[key]
            for key in summary_keys
            if key in summary_source and summary_source[key] is not None
        }
        return {
            "authority_ref": "registered:pypsa-model-authority",
            "run_ref": verified.reference,
            "solver_status": "converged",
            "metrics": metrics,
            "evidence_ref": evidence.reference,
        }

    return {
        "authority_ref": "registered:pypsa-model-authority",
        "run_ref": run_id,
        "solver_status": "not_converged",
        "gap": "ac_not_converged",
    }
