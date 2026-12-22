from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NoReturn

import networkx as nx
import pandas as pd
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError as JsonSchemaSchemaError
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pandapower.topology import create_nxgraph
from pandapower.auxiliary import LoadflowNotConverged

from grid_simulator.analyses import (
    RECOVERY_ACTIONS_NON_CONVERGENCE,
    PowerflowExecutionError,
    ResultIntegrityError,
    ResultNotRankableError,
    UnknownBranchError,
    UnknownResultError,
    evidence_path,
    persist_non_convergence_diagnostics,
    rank_branches,
    run_ac_powerflow,
    run_n_minus_one,
)
from grid_simulator.analysis_registry import (
    AnalysisOptionsError,
    AnalysisRegistry,
    UnknownAnalysisOperationError,
)
from grid_simulator.bindings.base import AnalysisImplementationError, AnalysisPrerequisiteError
from grid_simulator.capabilities import CapabilityRegistry
from grid_simulator.capabilities.families import CAPABILITY_FAMILIES
from grid_simulator.capabilities.schema import CapabilityContract
from grid_simulator.constraints import describe_model_constraints
from grid_simulator.derived_results import (
    DerivedResultError,
    evaluate_result_violations,
    rank_result_risk,
)
from grid_simulator.creators import (
    CreatorArgumentsError,
    CreatorRegistry,
    UnknownCreatorError,
    UnknownElementReferenceError,
)
from grid_simulator.engine import Pandapower340Engine
from grid_simulator.equivalents import EquivalentDerivationError, derive_equivalent
from grid_simulator.evidence import canonical_json, fingerprint, write_json
from grid_simulator.models import (
    ContextIntegrityError,
    ContextNotFoundError,
    ContextStore,
    InvalidContextRef,
    ModelNotFoundError,
    ModelRegistry,
)
from grid_simulator.operator_diagram import OperatorDiagramError, operator_geometry, operator_branch_states, operator_diagram_contract as _operator_diagram_contract
from grid_simulator.protocol import CapabilityError, GridCapabilityRequest, GridCapabilityResponse
from grid_simulator.query_predicates import (
    InvalidDatasetPredicate,
    predicate_matches,
    validate_predicates,
)
from grid_simulator.queries import (
    BranchRecord,
    BusRecord,
    allowed_field_names,
    asset_ref,
    dataset_names,
    dataset_ref,
    field_metadata,
    find_branch,
    find_bus,
    find_element,
    records_for_dataset,
)
from grid_simulator.workspace import SimulatorWorkspace
from grid_simulator.revisions import (
    PatchFieldError,
    PatchKindError,
    PatchSelectorError,
    RevisionStore,
)
from grid_simulator.results import (
    ResultFieldError,
    ResultQueryError,
    ResultStore,
    StoredResultIntegrityError,
    UnknownResultDatasetError,
    UnknownStoredResultError,
)


EXECUTABLE_CAPABILITIES = frozenset(
    {
        "environment.describe",
        "analysis.operation.list",
        "analysis.operation.describe",
        "analysis.run",
        "analysis.result.violations.evaluate",
        "analysis.result.risk.rank",
        "model.list",
        "model.creator.list",
        "model.creator.describe",
        "model.create",
        "model.artifact.import",
        "model.revision.derive",
        "model.equivalent.derive",
        "context.open",
        "context.get",
        "model.constraints.describe",
        "model.element.get",
        "model.dataset.list",
        "model.dataset.describe",
        "model.dataset.query",
        "operator.diagram.get",
        "topology.branch.endpoints.get",
        "topology.components.get",
        "evidence.get",
        "analysis.powerflow.ac.run",
        "result.branches.rank",
        "result.dataset.list",
        "result.dataset.describe",
        "result.dataset.query",
        "result.aggregate",
        "result.compare",
        "analysis.contingency.n_minus_one.run",
    }
)
MODEL_VIEW_LIMIT = 50
_EVIDENCE_REF_PATTERN = re.compile(r"^evidence:sha256:([0-9a-f]{64})$")


@dataclass(frozen=True)
class OperationServices:
    engine: Pandapower340Engine
    capability_registry: CapabilityRegistry


def dispatch(
    request: GridCapabilityRequest, workspace_path: Path, services: OperationServices | None = None
) -> GridCapabilityResponse:
    active_services = services or OperationServices(Pandapower340Engine(), CapabilityRegistry.load_packaged())
    try:
        if request.capability not in EXECUTABLE_CAPABILITIES:
            raise _unsupported_capability(request.capability)
        contract = (
            _operator_diagram_contract()
            if request.capability == "operator.diagram.get"
            else _require_contract(active_services.capability_registry, request.capability)
        )
        _validate_arguments(contract, request.arguments)
        from grid_simulator.context_scope import require_context_scope
        workspace = SimulatorWorkspace(workspace_path)
        try:
            require_context_scope(workspace_path, ContextStore(workspace, ModelRegistry(active_services.engine)),
                                  request.capability, request.arguments)
        except (ValueError, TypeError, OSError, InvalidContextRef, ContextNotFoundError, ContextIntegrityError):
            raise _failure("context_scope_rejected", "Context is outside the application scope or cannot be verified",
                           phase="validate", allowed_recovery_actions=("use_selected_context",)) from None
        result = _dispatch(request, workspace, active_services)
        _validate_result(contract, result)
    except _OperationFailure as exc:
        return GridCapabilityResponse(request_id=request.request_id, ok=False, error=exc.error)
    return GridCapabilityResponse(request_id=request.request_id, ok=True, result=result)


def _dispatch(
    request: GridCapabilityRequest, workspace: SimulatorWorkspace, services: OperationServices
) -> dict[str, Any]:
    if request.capability == "environment.describe":
        return _environment_describe(services.capability_registry, services.engine)
    if request.capability == "analysis.operation.list":
        return _analysis_operation_list(services.engine)
    if request.capability == "analysis.operation.describe":
        return _analysis_operation_describe(request.arguments)
    if request.capability == "analysis.run":
        return _analysis_run(workspace, services.engine, request.arguments)
    if request.capability == "analysis.result.violations.evaluate":
        return _analysis_result_violations_evaluate(workspace, services.engine, request.arguments)
    if request.capability == "analysis.result.risk.rank":
        return _analysis_result_risk_rank(workspace, services.engine, request.arguments)
    if request.capability == "model.list":
        return _model_list(services.engine)
    if request.capability == "model.creator.list":
        return _model_creator_list(services.engine)
    if request.capability == "model.creator.describe":
        return _model_creator_describe(services.engine, request.arguments)
    if request.capability == "model.create":
        return _model_create(workspace, services.engine, request.arguments)
    if request.capability == "model.artifact.import":
        from grid_simulator.artifact_import import import_artifact, ModelImportError

        try:
            return import_artifact(workspace, services.engine, request.arguments["input_ref"])
        except (ModelImportError, ValueError, TypeError, KeyError, UnicodeError) as exc:
            raise _failure(
                "model_import_rejected", "Model input failed Authority admission", phase="validate"
            ) from exc
        except OSError as exc:
            raise _failure(
                "persist_failed", "Model input or evidence storage is unavailable", phase="persist"
            ) from exc
    if request.capability == "model.revision.derive":
        return _model_revision_derive(workspace, services.engine, request.arguments)
    if request.capability == "model.equivalent.derive":
        return _model_equivalent_derive(workspace, services.engine, request.arguments)
    if request.capability == "context.open":
        return _context_open(workspace, services.engine, request.arguments)
    if request.capability == "context.get":
        return _context_get(workspace, services.engine, request.arguments)
    if request.capability == "model.constraints.describe":
        return _model_constraints_describe(workspace, services.engine, request.arguments)
    if request.capability == "model.element.get":
        return _model_element_get(workspace, services.engine, request.arguments)
    if request.capability == "model.dataset.list":
        return _model_dataset_list(workspace, services.engine, request.arguments)
    if request.capability == "model.dataset.describe":
        return _model_dataset_describe(workspace, services.engine, request.arguments)
    if request.capability == "model.dataset.query":
        return _model_dataset_query(workspace, services.engine, request.arguments)
    if request.capability == "operator.diagram.get":
        return _operator_diagram_get(workspace, services.engine, request.arguments)
    if request.capability == "topology.branch.endpoints.get":
        return _topology_branch_endpoints_get(workspace, services.engine, request.arguments)
    if request.capability == "topology.components.get":
        return _topology_components_get(workspace, services.engine, request.arguments)
    if request.capability == "evidence.get":
        return _evidence_get(workspace, request.arguments)
    if request.capability == "analysis.powerflow.ac.run":
        return _analysis_powerflow_ac_run(workspace, services.engine, request.arguments)
    if request.capability == "result.branches.rank":
        return _result_branches_rank(workspace, request.arguments)
    if request.capability == "result.dataset.list":
        return _result_dataset_list(workspace, request.arguments)
    if request.capability == "result.dataset.describe":
        return _result_dataset_describe(workspace, request.arguments)
    if request.capability == "result.dataset.query":
        return _result_dataset_query(workspace, request.arguments)
    if request.capability == "result.aggregate":
        return _result_aggregate(workspace, request.arguments)
    if request.capability == "result.compare":
        return _result_compare(workspace, request.arguments)
    if request.capability == "analysis.contingency.n_minus_one.run":
        return _analysis_contingency_n_minus_one_run(workspace, services.engine, request.arguments)
    raise _unsupported_capability(request.capability)


def _environment_describe(
    registry: CapabilityRegistry,
    engine: Pandapower340Engine | None = None,
) -> dict[str, Any]:
    return {
        "protocol": "grid-capability",
        "protocol_version": "1.0",
        "simulator": "grid-simulator",
        "pandapower_version": engine.version if engine is not None else "3.4.0",
        "executable_capabilities": [
            {
                "id": contract.id,
                "tool_name": contract.tool_name,
                "title": contract.title,
                "risk": contract.risk,
                "availability": contract.availability,
                "context_effect": contract.context_effect.model_dump(mode="json"),
            }
            for contract in registry.list()
            if contract.id in EXECUTABLE_CAPABILITIES and contract.availability == "published"
        ],
        "capability_families": [family.model_dump(mode="json") for family in CAPABILITY_FAMILIES],
    }


def _operator_diagram_get(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    try:
        geometry = operator_geometry(net)
    except OperatorDiagramError as error:
        code = "diagram_too_large" if error.code == "diagram_limit" else "diagram_invalid"
        raise _failure(code, "operator diagram cannot satisfy its projection contract", phase="validate") from error
    return {"context_ref": context.context_ref, "revision_ref": context.revision_ref, **geometry,
            "branch_states": operator_branch_states(net, geometry["branches"])}

def _analysis_operation_list(engine: Pandapower340Engine) -> dict[str, Any]:
    return {
        "pandapower_version": engine.version,
        "operations": [
            {
                "id": operation.identifier,
                "execution_capability": "analysis.run",
                "title": operation.title,
                "pandapower_operation": operation.pandapower_operation,
            }
            for operation in AnalysisRegistry().list()
        ],
    }


def _analysis_operation_describe(arguments: dict[str, Any]) -> dict[str, Any]:
    operation = str(arguments["operation"])
    try:
        return AnalysisRegistry().describe(operation)
    except UnknownAnalysisOperationError as exc:
        raise _failure(
            "unknown_analysis_operation",
            f"Analysis operation {exc.operation!r} is not published",
            phase="resolve",
            allowed_recovery_actions=("list_analysis_operations",),
            details={"operation": exc.operation, "allowed_operations": list(exc.allowed)},
        ) from exc


def _analysis_run(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    operation = str(arguments["operation"])
    options = dict(arguments["options"])
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    net["_grid_agent_revision_ref"] = context.revision_ref
    try:
        outcome = AnalysisRegistry().execute(operation, engine, net, options)
    except UnknownAnalysisOperationError as exc:
        raise _failure(
            "unknown_analysis_operation",
            f"Analysis operation {exc.operation!r} is not published",
            phase="resolve",
            allowed_recovery_actions=("list_analysis_operations",),
            details={"operation": exc.operation, "allowed_operations": list(exc.allowed)},
        ) from exc
    except AnalysisOptionsError as exc:
        raise _failure(
            "analysis_options_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("describe_analysis_operation",),
            details={"operation": operation},
        ) from exc
    except AnalysisPrerequisiteError as exc:
        raise _failure(
            "analysis_prerequisite_missing",
            str(exc),
            phase="resolve",
            allowed_recovery_actions=("inspect_operation_prerequisites", "derive_compatible_model"),
            details={"operation": operation, **exc.details},
        ) from exc
    except AnalysisImplementationError as exc:
        raise _failure(
            "analysis_failed",
            str(exc),
            phase="execute",
            allowed_recovery_actions=("describe_analysis_operation", "review_analysis_options"),
            details={"operation": operation, "cause_status": "implementation_failure", **exc.details},
        ) from exc
    except LoadflowNotConverged as exc:
        diagnostic = persist_non_convergence_diagnostics(
            workspace=workspace,
            engine=engine,
            context=context,
            capability_id="analysis.run",
        )
        raise _failure(
            "analysis_non_converged",
            f"Analysis operation {operation!r} did not converge",
            phase="execute",
            allowed_recovery_actions=RECOVERY_ACTIONS_NON_CONVERGENCE,
            evidence_refs=(diagnostic.evidence_ref,),
            artifact_refs=(diagnostic.artifact_ref,),
        ) from exc
    except Exception as exc:
        raise _failure(
            "analysis_failed",
            f"Analysis operation {operation!r} failed in the registered backend: {exc}. "
            "This exception does not establish a physical cause; inspect model inputs and diagnostics.",
            phase="execute",
            allowed_recovery_actions=("inspect_network_diagnostics", "report_failure"),
            details={
                "operation": operation,
                "exception_type": type(exc).__name__,
                "exception_message": str(exc),
                "cause_status": "not_diagnosed",
            },
        ) from exc
    try:
        persisted = ResultStore(workspace).persist(
            context=context,
            engine=engine,
            net=net,
            outcome=outcome,
        )
    except (OSError, StoredResultIntegrityError) as exc:
        raise _failure("persist_failed", "Analysis result could not be persisted", phase="persist") from exc
    return {
        "result_ref": persisted.result_ref,
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "operation": outcome.operation,
        "status": outcome.status,
        "summary": outcome.metadata,
        "datasets": persisted.dataset_receipts,
        "evidence_refs": [persisted.evidence_ref],
    }


def _analysis_result_violations_evaluate(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    try:
        return evaluate_result_violations(workspace, engine, str(arguments["result_ref"]))
    except UnknownStoredResultError as exc:
        raise _failure(
            "unknown_result",
            str(exc),
            phase="resolve",
            allowed_recovery_actions=("run_source_analysis",),
        ) from exc
    except (ContextNotFoundError, ContextIntegrityError, InvalidContextRef) as exc:
        raise _failure("unknown_context", str(exc), phase="resolve") from exc
    except (DerivedResultError, StoredResultIntegrityError, ValueError) as exc:
        raise _failure(
            "derived_result_failed",
            f"Result violation evaluation failed: {exc}",
            phase="execute",
            details={"exception_type": type(exc).__name__, "exception_message": str(exc)},
        ) from exc
    except OSError as exc:
        raise _failure("persist_failed", "Violation result could not be persisted", phase="persist") from exc


def _analysis_result_risk_rank(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    try:
        return rank_result_risk(
            workspace,
            engine,
            str(arguments["result_ref"]),
            {key: float(value) for key, value in dict(arguments.get("severity_weights", {})).items()},
            int(arguments.get("limit", 20)),
        )
    except UnknownStoredResultError as exc:
        raise _failure("unknown_result", str(exc), phase="resolve") from exc
    except (DerivedResultError, StoredResultIntegrityError, ValueError) as exc:
        raise _failure(
            "derived_result_failed",
            f"Risk ranking failed: {exc}",
            phase="execute",
            details={"exception_type": type(exc).__name__, "exception_message": str(exc)},
        ) from exc
    except OSError as exc:
        raise _failure("persist_failed", "Risk result could not be persisted", phase="persist") from exc


def _model_list(engine: Pandapower340Engine) -> dict[str, Any]:
    return {
        "models": [
            {
                "model": model.model_id,
                "source": model.source,
                "pandapower_version": model.engine_version,
                **({"catalog_group": model.catalog_group} if model.catalog_group else {}),
                **({"observation_time": model.observation_time} if model.observation_time else {}),
                **({"scope_note": model.scope_note} if model.scope_note else {}),
            }
            for model in ModelRegistry(engine).list()
        ]
    }


def _model_equivalent_derive(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    try:
        return derive_equivalent(workspace, engine, arguments)
    except (InvalidContextRef, ContextNotFoundError, ContextIntegrityError) as exc:
        raise _failure("unknown_context", str(exc), phase="resolve") from exc
    except EquivalentDerivationError as exc:
        code = "unknown_bus" if "unknown bus refs" in str(exc) else "equivalent_derivation_failed"
        raise _failure(
            code,
            str(exc),
            phase="resolve" if code == "unknown_bus" else "execute",
            allowed_recovery_actions=("resolve_boundary_partition",),
            details={"exception_type": type(exc).__name__, "exception_message": str(exc)},
        ) from exc
    except Exception as exc:
        raise _failure(
            "equivalent_derivation_failed",
            f"Pandapower grid-equivalent derivation failed: {exc}",
            phase="execute",
            details={"exception_type": type(exc).__name__, "exception_message": str(exc)},
        ) from exc


def _model_creator_list(engine: Pandapower340Engine) -> dict[str, Any]:
    registry = CreatorRegistry()
    return {
        "pandapower_version": engine.version,
        "registry_version": registry.version,
        "creators": registry.summaries(),
    }


def _model_creator_describe(
    engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    registry = CreatorRegistry()
    creator = str(arguments["creator"])
    try:
        description = registry.describe(creator)
    except UnknownCreatorError as exc:
        raise _failure(
            "unknown_creator",
            f"Creator {exc.creator!r} is not in the pandapower 3.4.0 creator registry",
            phase="resolve",
            allowed_recovery_actions=("list_creators",),
            details={"creator": exc.creator, "allowed_creators": list(exc.allowed)},
        ) from exc
    return {
        "pandapower_version": engine.version,
        "registry_version": registry.version,
        **description,
    }


def _model_create(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    try:
        created = RevisionStore(workspace, engine).create(
            name=str(arguments["name"]),
            sn_mva=float(arguments.get("sn_mva", 1.0)),
            f_hz=float(arguments.get("f_hz", 50.0)),
            elements=list(arguments["elements"]),
        )
    except UnknownCreatorError as exc:
        raise _failure(
            "unknown_creator",
            f"Creator {exc.creator!r} is not in the pandapower 3.4.0 creator registry",
            phase="resolve",
            allowed_recovery_actions=("list_creators",),
            details={"creator": exc.creator, "allowed_creators": list(exc.allowed)},
        ) from exc
    except UnknownElementReferenceError as exc:
        raise _failure(
            "unknown_local_element_ref",
            "Element arguments reference an ID that has not been created earlier in the transaction",
            phase="validate",
            allowed_recovery_actions=("order_elements_by_dependency",),
        ) from exc
    except CreatorArgumentsError as exc:
        raise _failure(
            "creator_arguments_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("describe_creator",),
        ) from exc
    except OSError as exc:
        raise _failure("persist_failed", "Created model could not be persisted", phase="persist") from exc
    return _revision_result(created)


def _model_revision_derive(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    parent, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    try:
        derived = RevisionStore(workspace, engine).derive(
            parent_context=parent,
            parent_net=net,
            patches=list(arguments["patches"]),
        )
    except UnknownCreatorError as exc:
        raise _failure(
            "unknown_creator",
            f"Creator {exc.creator!r} is not in the pandapower 3.4.0 creator registry",
            phase="resolve",
            allowed_recovery_actions=("list_creators",),
            details={"creator": exc.creator, "allowed_creators": list(exc.allowed)},
        ) from exc
    except UnknownElementReferenceError as exc:
        raise _failure(
            "unknown_local_element_ref",
            "Create patch references an ID not created by an earlier patch",
            phase="validate",
            allowed_recovery_actions=("order_create_patches_by_dependency",),
        ) from exc
    except CreatorArgumentsError as exc:
        raise _failure(
            "creator_arguments_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("describe_creator",),
        ) from exc
    except PatchFieldError as exc:
        raise _failure(
            "patch_field_unavailable",
            "Patch references fields unavailable for the selected element kind",
            phase="validate",
            allowed_recovery_actions=("describe_dataset",),
            details={"kind": exc.kind, "fields": exc.fields, "allowed_fields": exc.allowed},
        ) from exc
    except PatchSelectorError as exc:
        raise _failure(
            "patch_selector_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("query_dataset",),
        ) from exc
    except PatchKindError as exc:
        raise _failure(
            "patch_operation_unavailable",
            "Patch element kind or operation is not supported by this revision",
            phase="validate",
            allowed_recovery_actions=("list_datasets",),
        ) from exc
    except OSError as exc:
        raise _failure("persist_failed", "Derived model could not be persisted", phase="persist") from exc
    result = _revision_result(derived)
    result["parent_context_ref"] = parent.context_ref
    result["parent_revision_ref"] = parent.revision_ref
    result["parameter_warnings"] = list(derived.parameter_warnings)
    return result


def _revision_result(revision: Any) -> dict[str, Any]:
    return {
        "context_ref": revision.context.context_ref,
        "revision_ref": revision.context.revision_ref,
        "lineage_ref": revision.context.lineage_ref,
        "model": revision.context.model_id,
        "origin": revision.context.origin,
        "counts": revision.counts,
    }


def _context_open(workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]) -> dict[str, Any]:
    registry = ModelRegistry(engine)
    store = ContextStore(workspace, registry)
    model_id = str(arguments["model_id"])
    try:
        context = store.create(model_id)
    except ModelNotFoundError as exc:
        raise _failure(
            "model_not_found",
            f"Model {exc.model_id!r} is not registered",
            phase="resolve",
            allowed_recovery_actions=("call_model_list",),
        ) from exc
    except OSError as exc:
        raise _failure("persist_failed", "Context evidence could not be persisted", phase="persist") from exc
    model = registry.get(context.model_id)
    net = store.load_network(context.context_ref)
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "model": context.model_id,
        "engine": engine.name,
        "pandapower_version": engine.version,
        "source": model.source,
        "semantic_sha256": context.revision_ref.removeprefix("revision:sha256:"),
        "counts": {"buses": int(len(net.bus)), "lines": int(len(net.line)), "transformers": int(len(net.trafo))},
        **({"catalog_group": model.catalog_group} if model.catalog_group else {}),
        **({"observation_time": model.observation_time} if model.observation_time else {}),
        **({"scope_note": model.scope_note} if model.scope_note else {}),
        **({"overview": _model_input_overview(net, context.revision_ref)}
           if arguments.get("include_overview") else {}),
    }


def _context_get(workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    registered = None
    try:
        registered = ModelRegistry(engine).get(context.model_id)
    except ModelNotFoundError:
        registered = None
    result = {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "model": context.model_id,
        "counts": {"buses": int(len(net.bus)), "lines": int(len(net.line)), "transformers": int(len(net.trafo))},
        **({"catalog_group": registered.catalog_group} if registered and registered.catalog_group else {}),
        **({"observation_time": registered.observation_time} if registered and registered.observation_time else {}),
        **({"scope_note": registered.scope_note} if registered and registered.scope_note else {}),
    }
    if arguments.get("include_overview"):
        result["overview"] = _model_input_overview(net, context.revision_ref)
    return result


def _model_input_overview(net: Any, revision_ref: str) -> list[dict[str, Any]]:
    """Summarize declared input fields; do not infer a solved operating point."""
    overview = []
    for dataset in dataset_names(net):
        if dataset in {"network.buses", "network.branches"}:
            continue  # canonical views would duplicate the underlying tables
        metadata = field_metadata(dataset, net)
        fields = {item["name"]: item for item in metadata}
        table = net[dataset.removeprefix("network.")]
        has_service = "in_service" in fields
        active_table = table.loc[table["in_service"].eq(True)] if has_service else table
        specifications = [{"field": field, "operator": operator}
            for field in ["p_mw", "q_mvar", "sn_mva", "vn_kv"]
            if field in fields and fields[field]["type"] in {"number", "integer"}
            for operator in (["min", "max"] if field == "vn_kv" else ["sum", "min", "max"])]
        selected = list(dict.fromkeys(spec["field"] for spec in specifications))
        active = [{field: float(value) if not pd.isna(value) and math.isfinite(float(value)) else None
                   for field, value in zip(selected, values, strict=True)}
                  for values in active_table[selected].itertuples(index=False, name=None)] if selected else []
        overview.append({"dataset": dataset, "dataset_ref": dataset_ref(revision_ref, dataset),
            "row_count": len(table), "in_service_count": len(active_table) if has_service else None,
            "aggregation_scope": "in_service" if has_service else "all_rows",
            "aggregates": _aggregate_model_rows(active, metadata, specifications)})
    return overview


def _model_constraints_describe(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    described = describe_model_constraints(net, context.revision_ref)
    evidence_ref = _persist_constraint_fact(workspace, engine, context, described["constraints"])
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "constraints": described["constraints"],
        "evidence_refs": [evidence_ref],
    }


def _model_element_get(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    kind = str(arguments["kind"])
    namespace = str(arguments["namespace"])
    identifier = str(arguments["identifier"])
    available_kinds = {name.removeprefix("network.") for name in dataset_names(net) if name not in {"network.buses", "network.branches"}}
    if kind not in available_kinds:
        raise _failure(
            "unknown_element_kind",
            f"Element kind {kind!r} is not available in this network revision",
            phase="resolve",
            allowed_recovery_actions=("list_datasets",),
            details={"allowed_kinds": sorted(available_kinds)},
        )
    record = find_element(net, context.revision_ref, kind, namespace, identifier)
    if record is None:
        raise _failure(
            "unknown_element",
            f"No {kind!r} element matches {namespace!r}={identifier!r}",
            phase="resolve",
            allowed_recovery_actions=("query_dataset",),
        )
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "asset_ref": record.asset_ref,
        "element": record.as_dict(),
    }


def _model_dataset_describe(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    dataset = str(arguments["dataset"])
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    _require_dataset(net, dataset)
    return {
        "dataset_ref": dataset_ref(context.revision_ref, dataset),
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "dataset": dataset,
        "row_count": len(records_for_dataset(net, context.revision_ref, dataset)),
        "fields": field_metadata(dataset, net),
    }


def _model_dataset_list(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "datasets": [
            {
                "dataset": name,
                "dataset_ref": dataset_ref(context.revision_ref, name),
                "row_count": len(records_for_dataset(net, context.revision_ref, name)),
            }
            for name in dataset_names(net)
        ],
    }


def _model_dataset_query(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    dataset = str(arguments["dataset"])
    select = [str(field) for field in arguments["select"]]
    where = dict(arguments.get("where", {}))
    filters = [_mapping(item) for item in arguments.get("filters", [])]
    sort = arguments.get("sort")
    limit = int(arguments.get("limit", 100))
    offset = int(arguments.get("offset", 0))
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    _require_dataset(net, dataset)
    try:
        _validate_dataset_query(net, dataset, select, where, filters, sort)
    except InvalidDatasetPredicate as exc:
        raise _failure(
            "dataset_query_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("describe_dataset", "correct_query"),
        ) from exc
    try:
        rows = [record.as_dict() for record in records_for_dataset(net, context.revision_ref, dataset)]
    except ValueError as exc:
        raise _failure(
            "dataset_value_unavailable",
            "Dataset contains a value that cannot cross the typed boundary",
            phase="execute",
            allowed_recovery_actions=("choose_another_dataset",),
        ) from exc
    try:
        filtered_rows = _filter_rows(rows, where, filters)
    except InvalidDatasetPredicate as exc:
        raise _failure(
            "dataset_query_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("describe_dataset", "correct_query"),
        ) from exc
    sorted_rows = _sort_rows(filtered_rows, sort)
    selected_rows = [{field: row[field] for field in select} for row in sorted_rows]
    page_limit = min(limit, MODEL_VIEW_LIMIT)
    returned_rows = selected_rows[offset : offset + page_limit]
    next_offset = offset + len(returned_rows) if offset + len(returned_rows) < len(selected_rows) else None
    result: dict[str, Any] = {
        "dataset_ref": dataset_ref(context.revision_ref, dataset),
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "dataset": dataset,
        "row_count": len(selected_rows),
        "returned_row_count": len(returned_rows),
        "offset": offset,
        "next_offset": next_offset,
        "rows": returned_rows,
    }
    if "aggregations" in arguments:
        result["aggregates"] = _aggregate_model_rows(
            filtered_rows, field_metadata(dataset, net), arguments["aggregations"])
    if len(selected_rows) > MODEL_VIEW_LIMIT:
        artifact = {
            "artifact_type": "dataset_query",
            "dataset": dataset,
            "context_ref": context.context_ref,
            "revision_ref": context.revision_ref,
            "row_count": len(selected_rows),
            "rows": selected_rows,
        }
        digest = fingerprint(canonical_json(artifact))
        path = workspace.root / "evidence" / "artifacts" / f"dataset-query-{digest}.json"
        write_json(path, artifact)
        result["artifact_ref"] = f"artifact:sha256:{digest}"
    return result


def _aggregate_model_rows(rows: list[dict[str, Any]], metadata: list[dict[str, Any]],
                          specifications: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fields = {item["name"]: item for item in metadata}
    aggregates = []
    for spec in specifications:
        field, operator = spec["field"], spec["operator"]
        description = fields.get(field)
        if description is None or (operator != "count" and description["type"] not in {"number", "integer"}):
            raise _failure("dataset_query_invalid", "Aggregation requires a declared field and numeric arithmetic",
                           phase="validate", allowed_recovery_actions=("describe_dataset", "correct_query"))
        values = [row[field] for row in rows if row[field] is not None]
        if operator == "count":
            value = len(values)
        elif not values:
            value = None
        elif operator == "sum":
            try:
                value = math.fsum(values)
            except OverflowError as exc:
                raise _failure("dataset_query_invalid", "Aggregation exceeds the numeric range", phase="execute",
                               allowed_recovery_actions=("correct_query",)) from exc
        elif operator == "min":
            value = min(values)
        else:
            value = max(values)
        if value is not None and not math.isfinite(value):
            raise _failure("dataset_query_invalid", "Aggregation produced a non-finite value", phase="execute",
                           allowed_recovery_actions=("correct_query",))
        aggregates.append({"field": field, "operator": operator,
                           "unit": None if operator == "count" else description["unit"],
                           "value": value, "valid_count": len(values), "null_count": len(rows) - len(values)})
    return aggregates


def _topology_branch_endpoints_get(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    branch = _resolve_branch_argument(net, context.revision_ref, arguments)
    if branch is None:
        raise _failure(
            "unknown_branch",
            "Branch reference does not resolve to a model branch",
            phase="resolve",
            allowed_recovery_actions=("resolve_element",),
        )
    from_bus = find_bus(net, context.revision_ref, "asset_ref", branch.from_bus_ref)
    to_bus = find_bus(net, context.revision_ref, "asset_ref", branch.to_bus_ref)
    if from_bus is None or to_bus is None:
        raise _failure("topology_unavailable", "Branch endpoints could not be resolved", phase="execute")
    evidence_ref = _persist_network_fact(workspace, engine, context, branch)
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "branch": branch.summary(),
        "from_bus": _bus_endpoint(from_bus),
        "to_bus": _bus_endpoint(to_bus),
        "evidence_ref": evidence_ref,
    }


def _topology_components_get(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    try:
        graph = create_nxgraph(net, respect_switches=True, include_out_of_service=False)
    except Exception as exc:
        raise _failure("topology_unavailable", "Topology graph could not be derived", phase="execute") from exc
    components = []
    for component_id, nodes in enumerate(sorted(nx.connected_components(graph), key=lambda item: min(int(node) for node in item))):
        bus_indices = sorted(int(node) for node in nodes)
        subgraph = graph.subgraph(bus_indices)
        generation_counts = {}
        supply_references: set[int] = set()
        for kind in ("ext_grid", "gen", "sgen", "storage", "vsc"):
            table = net[kind]
            active = table.loc[table.in_service & table.bus.isin(bus_indices)]
            generation_counts[kind] = len(active)
            if kind == "ext_grid":
                supply_references.update(int(bus) for bus in active.bus)
            elif kind == "gen":
                supply_references.update(int(bus) for bus in active.loc[active.slack].bus)
            elif kind == "vsc":
                supply_references.update(int(bus) for bus in active.loc[active.control_mode_ac == "slack"].bus)
        components.append(
            {
                "component_id": f"component:{component_id}",
                "bus_count": len(bus_indices),
                "branch_count": int(subgraph.number_of_edges()),
                "bus_refs": [asset_ref(context.revision_ref, "bus", index) for index in bus_indices[:200]],
                "bus_indices": bus_indices[:200],
                "bus_list_complete": len(bus_indices) <= 200,
                "generation_counts": generation_counts,
                "supply_reference_bus_indices": sorted(supply_references),
            }
        )
    return {
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "component_count": len(components),
        "components": components,
        "physical_supply_state": "not_evaluated",
    }


def _evidence_get(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    evidence_ref = str(arguments["evidence_ref"])
    digest = _parse_evidence_ref(evidence_ref)
    path = evidence_path(workspace, evidence_ref) or workspace.root / "evidence" / "network-facts" / f"network-fact-{digest}.json"
    if not path.is_file():
        raise _failure(
            "unknown_evidence",
            "Evidence reference is unavailable in this workspace",
            phase="resolve",
            allowed_recovery_actions=("rerun_producing_capability",),
        )
    payload = path.read_text(encoding="utf-8")
    if fingerprint(payload) != digest:
        raise _failure("artifact_unreadable", "Evidence content does not match its reference", phase="resolve")
    try:
        document = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise _failure("artifact_unreadable", "Evidence content is not valid JSON", phase="resolve") from exc
    return {"evidence_ref": evidence_ref, "document": document}


def _analysis_powerflow_ac_run(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    try:
        return run_ac_powerflow(workspace=workspace, engine=engine, context=context, net=net, arguments=arguments)
    except LoadflowNotConverged:
        diagnostics = persist_non_convergence_diagnostics(
            workspace=workspace,
            engine=engine,
            context=context,
            capability_id="analysis.powerflow.ac.run",
        )
        raise _failure(
            "powerflow_non_converged",
            "Pandapower AC power flow did not converge",
            phase="execute",
            allowed_recovery_actions=RECOVERY_ACTIONS_NON_CONVERGENCE,
            evidence_refs=(diagnostics.evidence_ref,),
            artifact_refs=(diagnostics.artifact_ref,),
        )
    except PowerflowExecutionError as exc:
        raise _failure(
            "powerflow_failed",
            "Pandapower AC power flow failed before producing a valid result",
            phase="execute",
            allowed_recovery_actions=("inspect_network_diagnostics", "report_failure"),
        ) from exc
    except OSError as exc:
        raise _failure(
            "persist_failed",
            "Power-flow result evidence could not be persisted",
            phase="persist",
            allowed_recovery_actions=("retry",),
        ) from exc


def _result_branches_rank(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return rank_branches(workspace=workspace, arguments=arguments)
    except ResultNotRankableError as exc:
        raise _failure(
            "result_not_rankable",
            "This result does not publish a successful branch operating point; use its available result datasets",
            phase="resolve",
            allowed_recovery_actions=("query_result_dataset", "report_failure"),
        ) from exc
    except ResultIntegrityError as exc:
        raise _failure(
            "result_integrity_failed",
            "Power-flow result evidence failed integrity verification",
            phase="resolve",
            allowed_recovery_actions=("rerun_powerflow",),
        ) from exc
    except UnknownResultError as exc:
        raise _failure(
            "unknown_result",
            "Power-flow result reference is unavailable in this workspace",
            phase="resolve",
            allowed_recovery_actions=("run_powerflow",),
        ) from exc


def _result_dataset_list(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return ResultStore(workspace).list_datasets(str(arguments["result_ref"]))
    except Exception as exc:
        _raise_result_store_failure(exc)


def _result_dataset_describe(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return ResultStore(workspace).describe(str(arguments["result_ref"]), str(arguments["dataset"]))
    except Exception as exc:
        _raise_result_store_failure(exc)


def _result_dataset_query(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return ResultStore(workspace).query(str(arguments["result_ref"]), arguments)
    except Exception as exc:
        _raise_result_store_failure(exc)


def _result_aggregate(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return ResultStore(workspace).aggregate(str(arguments["result_ref"]), arguments)
    except Exception as exc:
        _raise_result_store_failure(exc)


def _result_compare(workspace: SimulatorWorkspace, arguments: dict[str, Any]) -> dict[str, Any]:
    try:
        return ResultStore(workspace).compare(arguments)
    except Exception as exc:
        _raise_result_store_failure(exc)


def _raise_result_store_failure(exc: Exception) -> NoReturn:
    if isinstance(exc, UnknownStoredResultError):
        raise _failure(
            "unknown_result",
            str(exc),
            phase="resolve",
            allowed_recovery_actions=("run_analysis",),
        ) from exc
    if isinstance(exc, StoredResultIntegrityError):
        raise _failure(
            "result_integrity_failed",
            str(exc),
            phase="resolve",
            allowed_recovery_actions=("rerun_analysis",),
        ) from exc
    if isinstance(exc, UnknownResultDatasetError):
        raise _failure(
            "unknown_result_dataset",
            f"Result dataset {exc.dataset!r} is unavailable",
            phase="resolve",
            allowed_recovery_actions=("list_result_datasets",),
            details={"dataset": exc.dataset, "allowed_datasets": exc.allowed},
        ) from exc
    if isinstance(exc, ResultFieldError):
        raise _failure(
            "result_field_unavailable",
            "Result query references fields not present in the described dataset",
            phase="validate",
            allowed_recovery_actions=("describe_result_dataset",),
            details={"fields": exc.fields, "allowed_fields": exc.allowed},
        ) from exc
    if isinstance(exc, ResultQueryError):
        raise _failure(
            "result_query_invalid",
            str(exc),
            phase="validate",
            allowed_recovery_actions=("correct_result_query",),
        ) from exc
    raise exc


def _analysis_contingency_n_minus_one_run(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, arguments: dict[str, Any]
) -> dict[str, Any]:
    context, net = _load_context_and_network(workspace, engine, str(arguments["context_ref"]))
    if "branch_selections" in arguments:
        refs = []
        for selection in arguments["branch_selections"]:
            for index in selection["indices"]:
                branch = find_branch(net, context.revision_ref, selection["kind"], "pandapower_index", str(int(index)))
                if branch is None:
                    raise _failure("unknown_branch", "Selected branch is not present in the requested context",
                        phase="resolve", allowed_recovery_actions=("resolve_element",),
                        details={"context_ref": context.context_ref, "kind": selection["kind"], "index": index})
                refs.append(branch.asset_ref)
        canonical = {key: value for key, value in arguments.items() if key != "branch_selections"}
        canonical["branch_refs"] = refs
        schema = CapabilityRegistry.load_packaged().require("analysis.contingency.n_minus_one.run").input_schema
        try:
            Draft202012Validator(schema).validate(canonical)
        except JsonSchemaValidationError as exc:
            raise _failure("invalid_branch_selection", "Selected branches must be distinct and within the published batch limit",
                phase="validate", allowed_recovery_actions=("correct_request",)) from exc
        arguments = canonical
    try:
        return run_n_minus_one(workspace=workspace, engine=engine, context=context, net=net, arguments=arguments)
    except UnknownBranchError as exc:
        raise _failure(
            "unknown_branch",
            "Branch reference does not resolve in the requested revision. Keep the target context and use branch_selections or resolve current refs.",
            phase="resolve",
            allowed_recovery_actions=("resolve_element",),
        ) from exc
    except PowerflowExecutionError as exc:
        raise _failure(
            "powerflow_failed",
            "N-1 contingency execution failed before producing a valid aggregate result",
            phase="execute",
            allowed_recovery_actions=("inspect_network_diagnostics", "report_failure"),
        ) from exc
    except OSError as exc:
        raise _failure(
            "persist_failed",
            "N-1 contingency evidence could not be persisted",
            phase="persist",
            allowed_recovery_actions=("retry",),
        ) from exc


def _load_context_and_network(workspace: SimulatorWorkspace, engine: Pandapower340Engine, context_ref: str):
    store = ContextStore(workspace, ModelRegistry(engine))
    try:
        context = store.require(context_ref)
        net = store.load_network(context.context_ref)
    except (InvalidContextRef, ContextNotFoundError, ContextIntegrityError) as exc:
        raise _failure(
            "unknown_context",
            "Context reference is not available or failed verification",
            phase="resolve",
            allowed_recovery_actions=("call_context_open",),
        ) from exc
    return context, net


def _require_dataset(net: Any, dataset: str) -> None:
    if dataset not in dataset_names(net):
        raise _failure(
            "unsupported_dataset",
            "Dataset is not available in this network revision",
            phase="resolve",
            allowed_recovery_actions=("list_datasets",),
            details={"dataset": dataset, "available_datasets": list(dataset_names(net))},
        )


def _validate_dataset_query(
    net: Any,
    dataset: str,
    select: list[str],
    where: dict[str, Any],
    filters: list[dict[str, Any]],
    sort: object,
) -> None:
    allowed_fields = allowed_field_names(dataset, net)
    unavailable = [field for field in select if field not in allowed_fields]
    if unavailable:
        raise _failure(
            "field_unavailable",
            "Select contains fields unavailable for this dataset",
            phase="validate",
            allowed_recovery_actions=("describe_dataset",),
            details={"fields": unavailable, "allowed_fields": list(allowed_fields)},
        )
    invalid_where = [field for field in where if field not in allowed_fields]
    if invalid_where:
        raise _failure(
            "where_field_unavailable",
            "Where contains fields unavailable for equality filtering",
            phase="validate",
            allowed_recovery_actions=("describe_dataset",),
            details={"fields": invalid_where, "allowed_where_fields": list(allowed_fields)},
        )
    invalid_filters = [
        str(item.get("field", ""))
        for item in filters
        if str(item.get("field", "")) not in allowed_fields
    ]
    if invalid_filters:
        raise _failure(
            "where_field_unavailable",
            "Filters contain fields unavailable for this dataset",
            phase="validate",
            allowed_recovery_actions=("describe_dataset",),
            details={"fields": invalid_filters, "allowed_where_fields": list(allowed_fields)},
        )
    field_types = {
        str(item["name"]): str(item["type"])
        for item in field_metadata(dataset, net)
    }
    validate_predicates(filters, field_types)
    if sort is None:
        return
    sort_field = str(_mapping(sort)["field"])
    if sort_field not in allowed_fields:
        raise _failure(
            "field_unavailable",
            "Sort field is unavailable for this dataset",
            phase="validate",
            allowed_recovery_actions=("describe_dataset",),
            details={"fields": [sort_field], "allowed_fields": list(allowed_fields)},
        )
    if sort_field not in select:
        raise _failure(
            "sort_field_unselected",
            "Sort field must also be selected",
            phase="validate",
            allowed_recovery_actions=("select_sort_field",),
        )


def _filter_rows(
    rows: list[dict[str, Any]], where: dict[str, Any], filters: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if all(row[field] == value for field, value in where.items())
        and all(
            predicate_matches(
                row[str(predicate["field"])],
                str(predicate["operator"]),
                predicate.get("value"),
            )
            for predicate in filters
        )
    ]


def _sort_rows(rows: list[dict[str, Any]], sort: object) -> list[dict[str, Any]]:
    if sort is None:
        return rows
    sort_dict = _mapping(sort)
    reverse = sort_dict["direction"] == "descending"
    field = str(sort_dict["field"])
    return sorted(rows, key=lambda row: (row[field] is None, row[field]), reverse=reverse)


def _mapping(value: object) -> dict[str, Any]:
    """Runtime schemas guarantee object-shaped filter and sort arguments."""
    if not isinstance(value, dict):
        raise ValueError("expected an object")
    return {str(key): item for key, item in value.items()}


def _resolve_branch_argument(net: Any, revision_ref: str, arguments: dict[str, Any]) -> BranchRecord | None:
    if "branch_ref" in arguments:
        branch_ref = str(arguments["branch_ref"])
        match = re.fullmatch(r"asset:(line|trafo|trafo3w):sha256:[0-9a-f]{64}", branch_ref)
        if match is None:
            return None
        return find_branch(net, revision_ref, match.group(1), "asset_ref", branch_ref)
    return find_branch(
        net,
        revision_ref,
        str(arguments["kind"]),
        str(arguments["namespace"]),
        str(arguments["identifier"]),
    )


def _bus_endpoint(bus: BusRecord) -> dict[str, Any]:
    return {"asset_ref": bus.asset_ref, "index": bus.index, "name": bus.name, "alias": bus.alias}


def _persist_network_fact(
    workspace: SimulatorWorkspace, engine: Pandapower340Engine, context: Any, branch: BranchRecord
) -> str:
    document = {
        "evidence_type": "network_fact",
        "capability_id": "topology.branch.endpoints.get",
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "subject_ref": branch.asset_ref,
        "facts": {"from_bus_ref": branch.from_bus_ref, "to_bus_ref": branch.to_bus_ref},
        "provenance": {
            "engine": engine.name,
            "engine_version": engine.version,
            "source_alias": branch.alias,
        },
    }
    digest = fingerprint(canonical_json(document))
    evidence_ref = f"evidence:sha256:{digest}"
    path = workspace.root / "evidence" / "network-facts" / f"network-fact-{digest}.json"
    try:
        write_json(path, document)
    except OSError as exc:
        raise _failure(
            "evidence_persist_failed",
            "Network-fact evidence could not be persisted",
            phase="persist",
            allowed_recovery_actions=("retry",),
        ) from exc
    return evidence_ref


def _persist_constraint_fact(
    workspace: SimulatorWorkspace,
    engine: Pandapower340Engine,
    context: Any,
    constraints: list[dict[str, Any]],
) -> str:
    document = {
        "evidence_type": "network_fact",
        "capability_id": "model.constraints.describe",
        "context_ref": context.context_ref,
        "revision_ref": context.revision_ref,
        "facts": {"constraints": constraints},
        "provenance": {
            "engine": engine.name,
            "engine_version": engine.version,
            "source": "pandapower model tables",
        },
    }
    digest = fingerprint(canonical_json(document))
    evidence_ref = f"evidence:sha256:{digest}"
    path = workspace.root / "evidence" / "network-facts" / f"network-fact-{digest}.json"
    try:
        write_json(path, document)
    except OSError as exc:
        raise _failure(
            "evidence_persist_failed",
            "Model-constraint evidence could not be persisted",
            phase="persist",
            allowed_recovery_actions=("retry",),
        ) from exc
    return evidence_ref


def _parse_evidence_ref(evidence_ref: str) -> str:
    match = _EVIDENCE_REF_PATTERN.fullmatch(evidence_ref)
    if match is None:
        raise _failure("unknown_evidence", "Evidence reference is malformed", phase="resolve")
    return match.group(1)


def _require_contract(registry: CapabilityRegistry, capability: str) -> CapabilityContract:
    try:
        return registry.require(capability)
    except KeyError as exc:
        raise _failure(
            "capability_contract_unavailable",
            f"Capability {capability!r} contract is unavailable",
            phase="resolve",
        ) from exc


def _validate_arguments(contract: CapabilityContract, arguments: dict[str, Any]) -> None:
    try:
        Draft202012Validator.check_schema(contract.input_schema)
        Draft202012Validator(contract.input_schema).validate(arguments)
    except JsonSchemaSchemaError as exc:
        raise _failure(
            "capability_input_schema_invalid",
            f"Capability {contract.id!r} has an invalid input contract",
            phase="resolve",
        ) from exc
    except JsonSchemaValidationError as exc:
        raise _failure(
            "invalid_arguments",
            "Capability arguments do not match the input contract",
            phase="validate",
            allowed_recovery_actions=("correct_arguments",),
        ) from exc
def _validate_result(contract: CapabilityContract, result: dict[str, Any]) -> None:
    try:
        Draft202012Validator.check_schema(contract.output_schema)
        Draft202012Validator(contract.output_schema).validate(result)
    except JsonSchemaSchemaError as exc:
        raise _failure(
            "capability_output_schema_invalid",
            f"Capability {contract.id!r} has an invalid output contract",
            phase="resolve",
        ) from exc
    except JsonSchemaValidationError as exc:
        raise _failure(
            "contract_output_invalid",
            f"Capability {contract.id!r} produced a result that does not match its output contract",
        ) from exc


class _OperationFailure(Exception):
    def __init__(self, error: CapabilityError) -> None:
        self.error = error


def _unsupported_capability(capability: str) -> _OperationFailure:
    return _failure("unsupported_capability", f"Capability {capability!r} is not implemented")


def _failure(
    code: str,
    message: str,
    *,
    phase: Literal["parse", "resolve", "validate", "execute", "persist"] = "execute",
    allowed_recovery_actions: tuple[str, ...] = (),
    evidence_refs: tuple[str, ...] = (),
    artifact_refs: tuple[str, ...] = (),
    details: dict[str, Any] | None = None,
) -> _OperationFailure:
    return _OperationFailure(
        CapabilityError(
            code=code,
            phase=phase,
            message=message,
            allowed_recovery_actions=allowed_recovery_actions,
            evidence_refs=evidence_refs,
            artifact_refs=artifact_refs,
            details=details or {},
        )
    )
