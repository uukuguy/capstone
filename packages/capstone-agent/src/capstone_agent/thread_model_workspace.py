"""Application-owned opened models; execution Contexts remain immutable."""

from __future__ import annotations

from .application_capacity import limits, require_capacity

import hashlib
import json
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping

from .grid_case_catalog import CASE_KINDS, KNOWN_ENGINES
from .model_identity import validate_model_id
from .network_diagram import normalize_network_diagram
from .thread_protocol import ModelContextSnapshot, ThreadProtocolError, ThreadSnapshot

MODEL_COMMANDS = frozenset({"open_model", "activate_model", "close_model"})
MAX_OPEN_MODELS = limits.open_models
MAX_WORKSPACE_BYTES = limits.ui_model_workspace_bytes
_ENTRY_FIELDS = {"entry_id", "model_id", "model_revision", "implementation_family",
                 "authority_model_ref", "display_name", "diagram_provider_id", "last_active_seq"}
_SOURCE_CASE_FIELDS = {
    "schema", "gateway_connection_id", "gateway_instance_id", "case_id",
    "grid", "case_kind", "observation_time", "engines", "capability_tier",
    "demo_only", "power_flow_ready", "real_power_flow_ready", "artifact_ref",
}
_SOURCE_CASE_TIERS = {
    "topology_only",
    "local_experiment",
    "station_equivalent_experiment",
    "full_operating_case",
}


def _has_control_chars(text: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def validate_source_case(value: Any) -> dict[str, Any]:
    """Validate a gateway source-case attachment on a workspace model entry."""
    if not isinstance(value, dict) or set(value) != _SOURCE_CASE_FIELDS:
        raise ThreadProtocolError("source case entry is invalid")
    if value["schema"] != "capstone-gateway-case-entry/1":
        raise ThreadProtocolError("source case schema is invalid")
    if not isinstance(value["case_kind"], str) or value["case_kind"] not in CASE_KINDS:
        raise ThreadProtocolError("source case kind is invalid")
    if not isinstance(value["capability_tier"], str) or value["capability_tier"] not in _SOURCE_CASE_TIERS:
        raise ThreadProtocolError("source case tier is invalid")
    for field in ("gateway_connection_id", "gateway_instance_id", "grid"):
        raw = value[field]
        if not isinstance(raw, str) or not raw.strip() or len(raw) > 256 or _has_control_chars(raw):
            raise ThreadProtocolError("source case field is invalid")
    raw_time = value["observation_time"]
    if (
        not isinstance(raw_time, str)
        or not raw_time
        or raw_time != raw_time.strip()
        or len(raw_time) > 64
        or _has_control_chars(raw_time)
    ):
        raise ThreadProtocolError("source case observation_time is invalid")
    try:
        stamp = datetime.fromisoformat(raw_time)
    except ValueError:
        raise ThreadProtocolError("source case observation_time is invalid") from None
    if stamp.utcoffset() != timedelta(hours=8) or stamp.second != 0 or stamp.microsecond != 0:
        raise ThreadProtocolError("source case observation_time is invalid")
    case_id = value["case_id"]
    if not isinstance(case_id, str) or len(case_id) != 64 or any(c not in "0123456789abcdef" for c in case_id):
        raise ThreadProtocolError("source case id is invalid")
    engines = value["engines"]
    if (
        not isinstance(engines, list)
        or any(not isinstance(e, str) or e not in KNOWN_ENGINES for e in engines)
        or len(set(engines)) != len(engines)
    ):
        raise ThreadProtocolError("source case engines are invalid")
    if (
        value["demo_only"] is not False
        or type(value["power_flow_ready"]) is not bool
        or type(value["real_power_flow_ready"]) is not bool
    ):
        raise ThreadProtocolError("source case quality flags are invalid")
    if value["real_power_flow_ready"] and not value["power_flow_ready"]:
        raise ThreadProtocolError("source case quality flags contradict")
    artifact_ref = value["artifact_ref"]
    if artifact_ref is not None and (
        not isinstance(artifact_ref, str)
        or not artifact_ref.strip()
        or len(artifact_ref) > 128
        or _has_control_chars(artifact_ref)
    ):
        raise ThreadProtocolError("source case artifact_ref is invalid")
    return {**value, "observation_time": stamp.isoformat(), "engines": list(engines)}


def parse_workspace_command(command: Mapping[str, Any]) -> dict[str, Any]:
    """Adapt a v2 workspace target to the existing cursor-checked model control."""
    fields = {'schema', 'command_id', 'idempotency_key', 'thread_id', 'run_id', 'kind', 'payload', 'target'}
    target = command.get('target')
    if (set(command) - fields or fields - {'run_id'} - set(command)
            or command.get('kind') not in MODEL_COMMANDS
            or not isinstance(target, dict)
            or set(target) != {'kind', 'id', 'expected_revision'}
            or target['kind'] != 'model_workspace' or target['id'] != command['thread_id']):
        raise ThreadProtocolError('invalid model workspace target')
    from .thread_service import InMemoryThreadService
    # Keep payload validation and command identity in the established path. The
    # caller hashes the original wire bytes, so retries cannot change envelopes.
    adapted = {key: value for key, value in command.items() if key != 'target'}
    return InMemoryThreadService._parse_command({**adapted, 'schema': 'capstone-command/1',
        'expected_event_seq': target['expected_revision']})


def model_entry(context: Any, seq: int, metadata: Any = None) -> dict[str, Any]:
    identity = f"{context.implementation_family}\0{context.model_id}\0{context.model_revision}"
    entry = {
        "entry_id": "mdl_" + hashlib.sha256(identity.encode()).hexdigest()[:24],
        "model_id": context.model_id, "model_revision": context.model_revision,
        "implementation_family": context.implementation_family,
        "authority_model_ref": getattr(metadata, "authority_model_ref", None),
        "display_name": getattr(metadata, "display_name", None) or context.model_id,
        "diagram_provider_id": getattr(metadata, "diagram_provider_id", None),
        "last_active_seq": seq,
        "work_context": context.to_document() if isinstance(context, ModelContextSnapshot) else None,
    }
    source_case = getattr(metadata, "source_case", None)
    if source_case is not None:
        entry["source_case"] = validate_source_case(source_case)
    return entry


def validate_workspace(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"models", "current_entry_id"}:
        raise ThreadProtocolError("model workspace is invalid")
    models = value["models"]
    if isinstance(models, list):
        require_capacity('open_models', len(models), phase='model_workspace')
    if not isinstance(models, list) or not 0 <= len(models) <= limits.open_models:
        raise ThreadProtocolError("model workspace size is invalid")
    identifiers = set()
    identities = set()
    context_bindings = {}
    for entry in models:
        if not isinstance(entry, dict):
            raise ThreadProtocolError("opened model is invalid")
        entry_keys = set(entry)
        if not (_ENTRY_FIELDS <= entry_keys <= (_ENTRY_FIELDS | {"work_context", "source_case"})):
            raise ThreadProtocolError("opened model is invalid")
        try:
            validate_model_id(entry["model_id"])
        except ValueError:
            raise ThreadProtocolError("opened model identity is invalid") from None
        for name in ("entry_id", "model_revision", "implementation_family", "display_name"):
            if not isinstance(entry[name], str) or not entry[name].strip() or len(entry[name]) > 256:
                raise ThreadProtocolError("opened model field is invalid")
        for name in ("authority_model_ref", "diagram_provider_id"):
            if entry[name] is not None and (not isinstance(entry[name], str) or not entry[name] or len(entry[name]) > 256):
                raise ThreadProtocolError("opened model reference is invalid")
        if type(entry["last_active_seq"]) is not int or entry["last_active_seq"] < 0 or entry["entry_id"] in identifiers:
            raise ThreadProtocolError("opened model sequence or identity is invalid")
        identifiers.add(entry["entry_id"])
        identity = tuple(entry[name] for name in ("implementation_family", "model_id", "model_revision"))
        if identity in identities:
            raise ThreadProtocolError("opened model identity is duplicated")
        identities.add(identity)
        entry.setdefault("work_context", None)
        if entry["work_context"] is not None:
            context = ModelContextSnapshot.from_document(entry["work_context"])
            if (context.implementation_family, context.model_id, context.model_revision) != identity:
                raise ThreadProtocolError("model work context belongs to another model")
            if context.id in context_bindings and context_bindings[context.id] != identity:
                raise ThreadProtocolError("model work context identity is reused")
            context_bindings[context.id] = identity
        if entry.get("source_case") is not None:
            entry["source_case"] = validate_source_case(entry["source_case"])
    if (models and value['current_entry_id'] not in identifiers
            or not models and value['current_entry_id'] is not None):
        raise ThreadProtocolError("current model is not open")
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    require_capacity('ui_model_workspace_bytes', len(encoded.encode()), phase='model_workspace')
    if len(encoded.encode()) > limits.ui_model_workspace_bytes:
        raise ThreadProtocolError("model workspace is too large")
    return json.loads(encoded)


def synchronize_workspace(value: Any, snapshot: ThreadSnapshot, catalog: Any = None) -> dict[str, Any]:
    """Migrate an active-only Thread and mirror legacy activation or rollback."""
    context = snapshot.active_model_context
    workspace = validate_workspace(value) if value is not None else None
    if context is None:
        # A continuing conversation can start without a scientific model. An
        # empty workspace is real state, not a fabricated default model grant.
        return workspace if workspace is not None else validate_workspace({
            'models': [], 'current_entry_id': None})
    entry = model_entry(context, snapshot.last_event_seq)
    existing = next((item for item in workspace["models"] if item["entry_id"] == entry["entry_id"]), None) if workspace is not None else None
    if workspace is not None and workspace["current_entry_id"] == entry["entry_id"]:
        assert existing is not None
        existing["work_context"] = context.to_document()
        return validate_workspace(workspace)
    metadata = None
    if existing is None and catalog is not None:
        try:
            metadata = catalog.resolve(context.model_id)
        except (LookupError, TypeError, ValueError, RuntimeError):
            pass
    entry = model_entry(context, snapshot.last_event_seq, metadata)
    if workspace is None:
        return validate_workspace({"models": [entry], "current_entry_id": entry["entry_id"]})
    if existing is None:
        workspace["models"].append(entry)
    else:
        existing["last_active_seq"] = snapshot.last_event_seq
        existing["work_context"] = context.to_document()
    workspace["current_entry_id"] = entry["entry_id"]
    return validate_workspace(workspace)


def restore_work_contexts(workspace: dict[str, Any], contexts: list[tuple[int, Mapping[str, Any]]]) -> dict[str, Any]:
    """Seed old opened entries from retained Contexts without adding members."""
    state = validate_workspace(workspace)
    for _, document in sorted(contexts, key=lambda item: item[0], reverse=True):
        context = ModelContextSnapshot.from_document(document)
        identity = (context.implementation_family, context.model_id, context.model_revision)
        entry = next((item for item in state["models"] if tuple(item[name] for name in
            ("implementation_family", "model_id", "model_revision")) == identity), None)
        if entry is not None and entry["work_context"] is None:
            entry["work_context"] = context.to_document()
    return validate_workspace(state)


def migrate_workspace(value: Any, snapshot: ThreadSnapshot, contexts: list[tuple[int, Mapping[str, Any]]],
                      closed_names: set[str], catalog: Any = None) -> dict[str, Any]:
    """Import retained legacy identities once; explicit membership stays authoritative."""
    workspace = synchronize_workspace(value, snapshot, catalog)
    identifiers = {item["entry_id"] for item in workspace["models"]}
    # Prefer recent models when a legacy Thread exceeds the bounded workspace.
    for seq, document in sorted(contexts, key=lambda item: item[0], reverse=True):
        context = ModelContextSnapshot.from_document(document)
        entry = model_entry(context, seq)
        if entry["entry_id"] in identifiers or len(workspace["models"]) >= limits.open_models:
            continue
        metadata = None
        if catalog is not None:
            try:
                metadata = catalog.resolve(context.model_id)
            except (LookupError, TypeError, ValueError, RuntimeError):
                pass
        entry = model_entry(context, seq, metadata)
        if entry["display_name"] in closed_names:
            continue
        candidate = {**workspace, "models": [*workspace["models"], entry]}
        if len(json.dumps(candidate, ensure_ascii=False).encode()) > limits.ui_model_workspace_bytes:
            continue
        workspace = candidate
        identifiers.add(entry["entry_id"])
    workspace["models"].sort(key=lambda item: (item["last_active_seq"], item["entry_id"]))
    return validate_workspace(workspace)


def workspace_projection(workspace: dict[str, Any], snapshot: ThreadSnapshot, blocked_reason: str | None) -> dict[str, Any]:
    state = validate_workspace(workspace)
    state["models"] = [{key: entry[key] for key in _ENTRY_FIELDS} for entry in state["models"]]
    return {"schema": "capstone-thread-model-workspace/1", "thread_id": snapshot.thread_id,
            "run_id": snapshot.run.run_id, "event_seq": snapshot.last_event_seq,
            **state, "blocked_reason": blocked_reason}


def workspace_has_capacity(workspace: dict[str, Any], target: Any) -> bool:
    identity = model_entry(target, 0)["entry_id"]
    return len(workspace["models"]) < limits.open_models or any(item["entry_id"] == identity for item in workspace["models"])


@dataclass(frozen=True)
class WorkspaceChange:
    workspace: dict[str, Any]
    context: ModelContextSnapshot | None = None
    diagram: Mapping[str, Any] | None = None
    changed: bool = True
    resumed: bool = False
    clear_context: bool = False


def workspace_outcome(command: Mapping[str, Any], before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    current = next((item for item in after["models"] if item["entry_id"] == after["current_entry_id"]), None)
    payload = {"command_id": command["command_id"], "kind": command["kind"],
               "current_model_name": None if current is None else current["display_name"]}
    if command["kind"] == "close_model":
        closed = next(item for item in before["models"] if item["entry_id"] == command["payload"]["entry_id"])
        payload["closed_model_name"] = closed["display_name"]
        if current is None:
            payload.update(model_context_cleared=True, previous_context=closed.get('work_context'))
    return payload


def prepare_workspace_change(snapshot: ThreadSnapshot, workspace: dict[str, Any], command: Mapping[str, Any],
                             catalog: Any, family_available: Callable[[str], bool], *,
                             capability_catalog: Any = None) -> tuple[WorkspaceChange | None, str | None]:
    if snapshot.current_attempt is not None:
        return None, "attempt_in_progress"
    if snapshot.pending_model_switch is not None or snapshot.pending_selection is not None:
        return None, "context_change_pending"
    state = validate_workspace(workspace)
    kind, payload = command["kind"], command["payload"]
    target = None
    if kind == "open_model":
        if catalog is None:
            return None, "model_catalog_unavailable"
        expected_revision = payload.get("model_revision")
        if expected_revision is not None:
            target = next((item for item in state["models"] if item["model_id"] == payload["model_id"] and item["model_revision"] == expected_revision), None)
        try:
            descriptor = catalog.resolve(payload["model_id"])
            if not descriptor.available:
                return None, descriptor.unavailable_reason or "model_unavailable"
            if target is None:
                if expected_revision is not None and descriptor.model_revision != expected_revision:
                    return None, "model_revision_unavailable"
                target = model_entry(descriptor, snapshot.last_event_seq + 1, descriptor)
        except (LookupError, TypeError, ValueError, RuntimeError):
            return None, "model_unavailable"
        existing = next((item for item in state["models"] if item["entry_id"] == target["entry_id"]), None)
        if existing is not None:
            target = existing
        elif len(state["models"]) >= limits.open_models:
            return None, "opened_model_limit"
        else:
            state["models"].append(target)
    else:
        target = next((item for item in state["models"] if item["entry_id"] == payload["entry_id"]), None)
        if target is None:
            return None, "model_not_open"
        if kind == "close_model":
            if len(state["models"]) == 1:
                if (snapshot.minimum_protocol_version == 2
                        and snapshot.session_type in {'enterprise-research', 'general-chat'}):
                    return WorkspaceChange({'models': [], 'current_entry_id': None}, clear_context=True), None
                return None, "last_model_required"
            state["models"] = [item for item in state["models"] if item["entry_id"] != target["entry_id"]]
            if target["entry_id"] != state["current_entry_id"]:
                return WorkspaceChange(validate_workspace(state)), None
            target = max(state["models"], key=lambda item: item["last_active_seq"])
    if target["entry_id"] == state["current_entry_id"]:
        return WorkspaceChange(state, changed=False), None
    if not family_available(target["implementation_family"]):
        return None, "worker_unavailable"
    resumed = target["work_context"] is not None
    context = ModelContextSnapshot.from_document(target["work_context"]) if resumed else ModelContextSnapshot(id="ctx_" + secrets.token_hex(10), model_id=target["model_id"],
                                   model_revision=target["model_revision"], implementation_family=target["implementation_family"],
                                   selection_revision="sel_0", enabled_profiles=())
    if not resumed and capability_catalog is not None:
        try:
            descriptor = catalog.resolve(context.model_id)
            if descriptor.model_revision != context.model_revision:
                return None, 'model_revision_unavailable'
            selection = capability_catalog.resolve(descriptor, None)
            context = replace(context, enabled_profiles=selection.enabled_profiles)
        except (LookupError, TypeError, ValueError):
            return None, 'selection_unavailable'
    diagram = None
    if not resumed and callable(getattr(catalog, "diagram", None)):
        try:
            diagram = normalize_network_diagram(catalog.diagram(context.model_id, context.model_revision))
            if diagram["model"]["id"] != context.model_id or diagram["model"]["revision"] != context.model_revision:
                return None, "model_preparation_failed"
        except (LookupError, TypeError, ValueError, RuntimeError, OSError):
            return None, "model_preparation_failed"
    target["last_active_seq"] = snapshot.last_event_seq + 1
    target["work_context"] = context.to_document()
    state["current_entry_id"] = target["entry_id"]
    return WorkspaceChange(validate_workspace(state), context, diagram, resumed=resumed), None
