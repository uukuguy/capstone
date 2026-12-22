"""Fixed PyPSA solver workflows over registered, immutable source revisions."""

from __future__ import annotations

import math
from collections.abc import Mapping
from importlib.metadata import version
from pathlib import Path
from typing import Any

from pypsa_model_authority.store import ModelStore, ModelStoreError, network_from_revision

_AC_PF_MAX_BUSES = 128
_AC_PF_MAX_LINES = 128
_AC_PF_MAX_SNAPSHOTS = 96


PUBLISHED_OPERATIONS = (
    "operations.dispatch",
    "operations.commitment",
    "operations.security_dispatch",
    "operations.ac_validate",
    "operations.ac_powerflow",
    "operations.rolling_dispatch",
    "operations.congested_opf",
)


class OperationError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


def execute_operation(
    capability: str,
    arguments: Mapping[str, object],
    target_workspace: Path,
    source_workspace: Path,
    *,
    run_id: str,
) -> dict[str, object]:
    """Execute one allowlisted formulation; publish only successful results."""
    if capability not in PUBLISHED_OPERATIONS:
        raise OperationError("capability_not_published", "operation is not published")
    expected = {"model_ref"}
    if capability == "operations.security_dispatch":
        expected.add("outage_set_id")
    if capability == "operations.ac_validate":
        expected.add("dispatch_result_ref")
    if not isinstance(arguments, Mapping) or set(arguments) != expected:
        raise OperationError("invalid_arguments", "operation arguments do not match the contract")
    model_ref = arguments["model_ref"]
    if not isinstance(model_ref, str):
        raise OperationError("invalid_arguments", "model_ref must be text")

    target_root = Path(target_workspace)
    source_root = Path(source_workspace)
    if (
        source_root.parent != target_root.parent
        or source_root.name == target_root.name
        or target_root.parent.parent.name != run_id
    ):
        raise OperationError("invalid_workspace", "operation workspaces do not share the current run")
    source = ModelStore(source_root, run_id=run_id)
    target = ModelStore(target_root, run_id=run_id)
    try:
        revision = source.load_model(model_ref)
        network = network_from_revision(revision, root=source.root)
    except (ModelStoreError, ValueError, KeyError, TypeError) as exc:
        raise OperationError("invalid_model_ref", "model reference is unavailable in the current run") from exc

    if capability == "operations.ac_validate":
        return _validate_ac(target, network, revision, model_ref, arguments)
    if capability == "operations.ac_powerflow":
        return _run_ac_powerflow(target, source_root.name, network, revision, model_ref)
    if capability == "operations.rolling_dispatch":
        if revision.get("catalog_id") != "rolling-storage" or len(network.snapshots) != 3:
            raise OperationError("invalid_model", "registered model has no rolling formulation")
        initial_energy = _finite(network.stores.at["battery", "e_initial"])
        network.optimize.optimize_with_rolling_horizon(
            horizon=2, overlap=0, solver_name="highs", log_to_console=False,
            include_objective_constant=False,
        )
        dispatch = _series_by_component(network.generators_t.p)
        stored = _series_by_component(network.stores_t.e)
        store_flow = _series_by_component(network.stores_t.p)
        demand = [_finite(value) for value in network.loads_t.p["demand"].tolist()]
        previous_energy = initial_energy
        storage_balanced = True
        for level, flow in zip(stored["battery"], store_flow["battery"], strict=True):
            storage_balanced = storage_balanced and abs(level - (previous_energy - flow)) <= 1e-6
            previous_energy = level
        if (
            any(len(values) != len(network.snapshots) for values in (*dispatch.values(), *stored.values()))
            or any(value < -1e-6 for values in stored.values() for value in values)
            or not storage_balanced
            or any(
                abs(sum(values[index] for values in dispatch.values()) + store_flow["battery"][index] - load) > 1e-6
                for index, load in enumerate(demand)
            )
        ):
            raise OperationError("invalid_solver_result", "rolling horizon output is incomplete")
        objective = _finite(sum(
            value * float(network.generators.at[name, "marginal_cost"])
            * float(network.snapshot_weightings.generators.iloc[index])
            for name, values in dispatch.items() for index, value in enumerate(values)
        ))
        details = {
            "status": "ok", "condition": "optimal",
            "objective_kind": "realized_rolling_operating_cost", "objective": objective,
            "generator_dispatch_mw": dispatch, "store_energy_mwh": stored,
            "horizon_snapshots": 2, "overlap_snapshots": 0,
        }
        return _publish(target, source_root.name, model_ref, capability,
                        "registered-two-step-rolling-dispatch/1.0", details)
    if capability == "operations.security_dispatch":
        if arguments["outage_set_id"] != "triangle-l3" or revision.get("catalog_id") != "security-triangle":
            raise OperationError("invalid_outage_set", "outage set is not registered for this model")
        status, condition = network.optimize.optimize_security_constrained(
            branch_outages=["l3"], solver_name="highs", log_to_console=False,
        )
        formulation = "security-constrained-linear-opf/1.0"
        objective_kind = "security_constrained_operating_cost"
    elif capability == "operations.commitment":
        if not network.generators.committable.any():
            raise OperationError("invalid_model", "registered model has no committable generator")
        status, condition = network.optimize(
            solver_name="highs", log_to_console=False,
            include_objective_constant=False,
        )
        formulation = "fixed-capacity-unit-commitment/1.0"
        objective_kind = "operating_and_startup_cost"
    else:
        if capability == "operations.congested_opf" and revision.get("catalog_id") != "congested-two-bus":
            raise OperationError("invalid_model", "registered model has no congested OPF formulation")
        if network.generators.committable.any() or network.generators.p_nom_extendable.any():
            raise OperationError("invalid_model", "dispatch requires fixed, noncommittable generators")
        status, condition = network.optimize(
            solver_name="highs", log_to_console=False,
            include_objective_constant=False,
        )
        formulation = (
            "registered-congested-linear-opf/1.0" if capability == "operations.congested_opf"
            else "fixed-capacity-linear-dispatch/1.0"
        )
        objective_kind = "operating_cost"
    if (status, condition) != ("ok", "optimal"):
        raise OperationError("solve_failed", f"operation terminated with {status}/{condition}")

    details: dict[str, object] = {
        "status": status,
        "condition": condition,
        "objective_kind": objective_kind,
        "objective": _finite(network.objective),
    }
    if len(network.generators) <= 50:
        details["generator_dispatch_mw"] = _series_by_component(network.generators_t.p)
    else:
        dispatch = network.generators_t.p
        carriers = sorted({str(value) or "unspecified" for value in network.generators.carrier})
        if len(carriers) > 30:
            raise OperationError("invalid_solver_result", "registered network has too many carrier groups for bounded output")
        details["generator_count"] = len(network.generators)
        details["generation_by_carrier_mw"] = {
            carrier: [_finite(value) for value in dispatch.loc[:, [
                name for name in network.generators.index
                if (str(network.generators.at[name, "carrier"]) or "unspecified") == carrier
            ]].sum(axis=1).tolist()]
            for carrier in carriers
        }
        details["total_generation_mw"] = [_finite(value) for value in dispatch.sum(axis=1).tolist()]
    if capability == "operations.dispatch" and len(network.lines):
        ratings = network.lines.s_nom.astype(float)
        flows = network.lines_t.p0.abs().div(ratings.where(ratings > 0), axis=1)
        maxima = flows.max(axis=0).sort_values(ascending=False).head(10)
        details["top_line_loading"] = [
            {"line_id": str(name), "max_loading_pct": _finite(value * 100)}
            for name, value in maxima.items() if math.isfinite(float(value))
        ]
        details["omitted_line_count"] = max(0, len(network.lines) - 10)
    if capability == "operations.commitment":
        details["commitment_status"] = {
            name: [int(round(value)) for value in values]
            for name, values in _series_by_component(network.generators_t.status).items()
        }
    if capability == "operations.security_dispatch":
        details["outage_set_id"] = "triangle-l3"
    if capability == "operations.congested_opf":
        flows = _series_by_component(network.lines_t.p0)
        prices = _series_by_component(network.buses_t.marginal_price)
        if not flows or not prices or any(
            abs(value) > float(network.lines.at[name, "s_nom"]) + 1e-6
            for name, values in flows.items() for value in values
        ):
            raise OperationError("invalid_solver_result", "congested OPF branch flows are invalid")
        details["line_flow_mw"] = flows
        details["bus_marginal_price"] = prices
    return _publish(target, source_root.name, model_ref, capability, formulation, details)


def _validate_ac(
    target: ModelStore, network: Any, revision: Mapping[str, object],
    model_ref: str, arguments: Mapping[str, object],
) -> dict[str, object]:
    del revision
    dispatch_ref = arguments["dispatch_result_ref"]
    if not isinstance(dispatch_ref, str):
        raise OperationError("invalid_arguments", "dispatch_result_ref must be text")
    try:
        dispatch = target.load(dispatch_ref, "result")
    except ModelStoreError as exc:
        raise OperationError("invalid_dispatch_ref", "dispatch result is unavailable in the current run") from exc
    if (
        dispatch.get("schema") != "pypsa-operation-result/1.0"
        or dispatch.get("capability") != "operations.dispatch"
        or dispatch.get("model_ref") != model_ref
        or dispatch.get("status") != "ok"
    ):
        raise OperationError("invalid_dispatch_ref", "dispatch result does not match the model revision")
    raw = dispatch.get("details")
    if not isinstance(raw, dict) or not isinstance(raw.get("generator_dispatch_mw"), dict):
        raise OperationError("invalid_dispatch_ref", "dispatch result has no bounded schedule")
    schedule = raw["generator_dispatch_mw"]
    if set(schedule) != set(network.generators.index):
        raise OperationError("invalid_dispatch_ref", "dispatch schedule does not match generators")
    unsupported = [
        component for component, attribute in (
            ("Store", "stores"), ("StorageUnit", "storage_units"),
            ("Link", "links"), ("Process", "processes"),
        ) if len(getattr(network, attribute, ()))
    ]
    if unsupported:
        raise OperationError(
            "unsupported_dispatch_components",
            "AC validation restores only Generator schedules; unsupported components: " + ", ".join(unsupported),
        )
    for name, values in schedule.items():
        if not isinstance(values, list) or len(values) != len(network.snapshots):
            raise OperationError("invalid_dispatch_ref", "dispatch schedule is invalid")
        network.generators_t.p_set[name] = [_finite(value) for value in values]
    report = network.pf(use_seed=True)
    if not _all_converged(report):
        raise OperationError("ac_not_converged", "AC validation did not converge")
    details: dict[str, object] = {
        "status": "ok", "condition": "converged",
        "objective_kind": "not_applicable", "objective": None,
        "dispatch_result_ref": dispatch_ref,
        "converged": True,
        "bus_voltage_pu": _series_by_component(network.buses_t.v_mag_pu),
        "line_active_power_mw": _series_by_component(network.lines_t.p0),
    }
    return _publish(
        target, str(dispatch["source_binding_id"]), model_ref,
        "operations.ac_validate", "post-dispatch-ac-power-flow/1.0", details,
    )


def _run_ac_powerflow(
    target: ModelStore,
    source_binding_id: str,
    network: Any,
    revision: Mapping[str, object],
    model_ref: str,
) -> dict[str, object]:
    quality = revision.get("quality")
    if isinstance(quality, Mapping):
        if quality.get("demo_only") is True:
            raise OperationError(
                "demo_model_not_allowed",
                "demo-only model revision is not eligible for standalone AC power flow",
            )
        if quality.get("power_flow_ready") is False:
            raise OperationError(
                "model_not_power_flow_ready",
                "model revision is not marked power-flow ready",
            )
    if not len(network.buses) or not len(network.snapshots):
        raise OperationError("invalid_model", "model revision has no buses or snapshots")
    try:
        report = network.pf(use_seed=True)
    except Exception as exc:
        raise OperationError("ac_not_converged", "standalone AC power flow did not converge") from exc
    if not _all_converged(report):
        raise OperationError("ac_not_converged", "standalone AC power flow did not converge")

    v_mag_pu = network.buses_t.v_mag_pu
    lines_p0 = network.lines_t.p0
    lines_q0 = network.lines_t.q0
    bus_count = len(v_mag_pu.columns)
    line_count = len(lines_p0.columns)
    snapshot_count = len(network.snapshots)
    if not bus_count or not snapshot_count:
        raise OperationError("invalid_solver_result", "standalone AC power flow returned empty bus voltages")

    v_values = v_mag_pu.to_numpy(dtype=float)
    min_voltage_pu = _finite(float(v_values.min()))
    max_voltage_pu = _finite(float(v_values.max()))

    max_line_loading_mw: float | None = None
    total_line_active_loss_mw: float | None = None
    if line_count and len(lines_p0.index):
        p0_values = lines_p0.to_numpy(dtype=float)
        max_abs = float(abs(p0_values).max())
        if math.isfinite(max_abs):
            max_line_loading_mw = max_abs
        lines_p1 = network.lines_t.p1
        if list(lines_p1.columns) == list(lines_p0.columns) and len(lines_p1.index) == len(lines_p0.index):
            loss_sum = float((p0_values + lines_p1.to_numpy(dtype=float)).sum())
            if math.isfinite(loss_sum):
                total_line_active_loss_mw = loss_sum

    bus_voltage_pu, omitted_bus_count, omitted_snapshot_count = _bounded_series_by_component(
        v_mag_pu, max_components=_AC_PF_MAX_BUSES, max_snapshots=_AC_PF_MAX_SNAPSHOTS,
    )
    line_active_power_mw, omitted_line_count, _ = _bounded_series_by_component(
        lines_p0, max_components=_AC_PF_MAX_LINES, max_snapshots=_AC_PF_MAX_SNAPSHOTS,
    )
    line_reactive_power_mvar, _, _ = _bounded_series_by_component(
        lines_q0, max_components=_AC_PF_MAX_LINES, max_snapshots=_AC_PF_MAX_SNAPSHOTS,
    )

    details: dict[str, object] = {
        "status": "ok",
        "condition": "converged",
        "objective_kind": "not_applicable",
        "objective": None,
        "converged": True,
        "bus_count": bus_count,
        "line_count": line_count,
        "snapshot_count": snapshot_count,
        "omitted_bus_count": omitted_bus_count,
        "omitted_line_count": omitted_line_count,
        "omitted_snapshot_count": omitted_snapshot_count,
        "min_voltage_pu": min_voltage_pu,
        "max_voltage_pu": max_voltage_pu,
        "max_line_loading_mw": max_line_loading_mw,
        "total_line_active_loss_mw": total_line_active_loss_mw,
        "bus_voltage_pu": bus_voltage_pu,
        "line_active_power_mw": line_active_power_mw,
        "line_reactive_power_mvar": line_reactive_power_mvar,
    }
    return _publish(
        target,
        source_binding_id,
        model_ref,
        "operations.ac_powerflow",
        "standalone-ac-power-flow/1.0",
        details,
    )


def _all_converged(report: Any) -> bool:
    if not isinstance(report, Mapping) and not hasattr(report, "__contains__"):
        return False
    if "converged" not in report:
        return False
    converged = report["converged"]
    if converged is None or getattr(converged, "empty", True):
        return False
    values = converged.to_numpy().ravel().tolist()
    return bool(values) and all(value is True for value in values)


def _bounded_series_by_component(
    frame: Any, *, max_components: int, max_snapshots: int,
) -> tuple[dict[str, list[float]], int, int]:
    ordered_columns = sorted(frame.columns, key=str)
    selected_columns = ordered_columns[:max_components]
    omitted_components = max(0, len(ordered_columns) - len(selected_columns))
    total_snapshots = len(frame.index)
    selected_rows = min(total_snapshots, max_snapshots)
    omitted_snapshots = max(0, total_snapshots - selected_rows)
    sliced = frame.iloc[:selected_rows]
    series = {
        str(name): [_finite(value) for value in sliced[name].tolist()]
        for name in selected_columns
    }
    return series, omitted_components, omitted_snapshots


def _series_by_component(frame: Any) -> dict[str, list[float]]:
    return {
        str(name): [_finite(value) for value in frame[name].tolist()]
        for name in frame.columns
    }


def _finite(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise OperationError("invalid_solver_result", "solver returned a non-numeric result")
    result = float(value)
    if not math.isfinite(result):
        raise OperationError("invalid_solver_result", "solver returned a non-finite result")
    return result


def _publish(
    target: ModelStore, source_binding_id: str, model_ref: str,
    capability: str, formulation: str, details: dict[str, object],
) -> dict[str, object]:
    solver_name = (
        "pypsa-ac-pf"
        if capability in {"operations.ac_validate", "operations.ac_powerflow"}
        else "highs"
    )
    solver_version = version("pypsa") if solver_name == "pypsa-ac-pf" else version("highspy")
    document: dict[str, object] = {
        "schema": "pypsa-operation-result/1.0", "run_id": target.run_id,
        "source_binding_id": source_binding_id,
        "target_binding_id": target.root.name,
        "model_ref": model_ref, "capability": capability,
        "formulation": formulation,
        "solver": {"name": solver_name, "version": solver_version},
        "status": details["status"], "condition": details["condition"],
        "details": details,
    }
    result_ref = target.persist("result", document)
    evidence_ref = target.persist("evidence", {
        "schema": "pypsa-operation-evidence/1.0", "run_id": target.run_id,
        "source_binding_id": source_binding_id,
        "target_binding_id": target.root.name,
        "model_ref": model_ref, "result_ref": result_ref,
        "formulation": formulation,
    })
    return {
        "model_ref": model_ref, "result_ref": result_ref,
        "evidence_refs": [evidence_ref], **details,
    }
