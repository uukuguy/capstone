"""Bind the case workflow to the installed grid simulator's public operations."""
from collections.abc import Mapping
import math
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from grid_simulator import operations
from grid_simulator.protocol import GridCapabilityRequest


def _verified_facts(workspace: Path, imported, result):
    refs = result.get("evidence_refs")
    result_ref = result.get("result_ref")
    if (not isinstance(refs, list) or len(refs) != 1 or not isinstance(refs[0], str)
            or not re.fullmatch(r"evidence:sha256:[0-9a-f]{64}", refs[0])
            or not isinstance(result_ref, str) or not re.fullmatch(r"result:sha256:[0-9a-f]{64}", result_ref)):
        return None
    checked = operations.dispatch(GridCapabilityRequest(
        request_id=f"ev-{uuid4().hex[:12]}",
        capability="evidence.get",
        arguments={"evidence_ref": refs[0]},
    ), workspace)
    if not checked.ok or not isinstance(checked.result, Mapping) or checked.result.get("evidence_ref") != refs[0]:
        return None
    document = checked.result.get("document")
    if (not isinstance(document, Mapping) or document.get("capability_id") != "analysis.powerflow.ac.run"
            or document.get("result_ref") != result_ref):
        return None
    for field in ("context_ref", "revision_ref"):
        if not imported.get(field) or not imported[field] == result.get(field) == document.get(field):
            return None
    facts = document.get("facts")
    if not isinstance(facts, Mapping) or facts.get("converged") is not True:
        return None
    return facts, refs[0]


def solve(*, workspace_dir: Path, input_ref: str, run_id: str) -> dict[str, Any]:
    """Use only the imported case and the result reference returned for this run."""
    imp_req = GridCapabilityRequest(
        request_id=f"imp-{uuid4().hex[:12]}",
        capability="model.artifact.import",
        arguments={"input_ref": input_ref},
    )
    imp_resp = operations.dispatch(imp_req, workspace_dir)
    if not imp_resp.ok or not isinstance(imp_resp.result, Mapping):
        err = imp_resp.error
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": imp_resp.request_id,
            "solver_status": "failed",
            "gap": err.code if err is not None else "model_import_rejected",
            "diagnostic_ref": (err.artifact_refs[0] if err and err.artifact_refs else None),
            "evidence_ref": (err.evidence_refs[0] if err and err.evidence_refs else None),
        }

    pf_req = GridCapabilityRequest(
        request_id=f"pf-{uuid4().hex[:12]}",
        capability="analysis.powerflow.ac.run",
        arguments={"context_ref": imp_resp.result["context_ref"]},
    )
    pf_resp = operations.dispatch(pf_req, workspace_dir)
    if pf_resp.ok and isinstance(pf_resp.result, Mapping) and pf_resp.result.get("converged") is True:
        verified = _verified_facts(workspace_dir, imp_resp.result, pf_resp.result)
        if verified is None:
            return {
                "authority_ref": "registered:grid-simulator",
                "run_ref": pf_resp.request_id,
                "solver_status": "failed",
                "gap": "authority_evidence_invalid",
            }
        facts, evidence_ref = verified
        metrics: dict[str, Any] = {}
        raw_loss = facts.get("total_active_loss")
        loss_val = raw_loss.get("value") if isinstance(raw_loss, Mapping) else raw_loss
        if isinstance(loss_val, (int, float)) and not isinstance(loss_val, bool) and math.isfinite(loss_val):
            metrics["total_active_loss_mw"] = float(loss_val)
        result_ref = pf_resp.result.get("result_ref")
        for dataset, field, metric_key in (
            ("result.res_line", "pl_mw", "internal_line_active_loss_mw"),
            ("result.res_ext_grid", "p_mw", "reference_slack_power_mw"),
        ):
            agg_req = GridCapabilityRequest(
                request_id=f"agg-{uuid4().hex[:12]}",
                capability="result.aggregate",
                arguments={
                    "result_ref": result_ref,
                    "dataset": dataset,
                    "metrics": [
                        {"field": field, "operation": "sum", "alias": metric_key},
                        {"field": field, "operation": "count", "alias": "row_count"},
                    ],
                },
            )
            agg_resp = operations.dispatch(agg_req, workspace_dir)
            if agg_resp.ok and isinstance(agg_resp.result, Mapping):
                rows = agg_resp.result.get("rows")
                if isinstance(rows, list) and rows and isinstance(rows[0], Mapping):
                    row = rows[0]
                    row_count = row.get("row_count")
                    val = row.get(metric_key)
                    if (
                        type(row_count) is int and row_count > 0
                        and isinstance(val, (int, float)) and not isinstance(val, bool)
                        and math.isfinite(val)
                    ):
                        metrics[metric_key] = float(val)
        if facts.get("measurement_deviation") is not None:
            metrics["measurement_deviation"] = facts["measurement_deviation"]
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": pf_resp.result.get("result_ref"),
            "solver_status": "converged",
            "metrics": metrics,
            "evidence_ref": evidence_ref,
        }

    err = pf_resp.error
    code = err.code if err is not None else "powerflow_failed"
    return {
        "authority_ref": "registered:grid-simulator",
        "run_ref": pf_resp.request_id,
        "solver_status": "not_converged" if code == "powerflow_non_converged" else "failed",
        "gap": code,
        "diagnostic_ref": (err.artifact_refs[0] if err and err.artifact_refs else None),
        "evidence_ref": (err.evidence_refs[0] if err and err.evidence_refs else None),
    }
