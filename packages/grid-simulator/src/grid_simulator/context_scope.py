"""Host-selected context ancestry limits for an isolated simulator workspace."""

from __future__ import annotations

import json
import re
from pathlib import Path

from grid_simulator.analyses import evidence_path
from grid_simulator.evidence import fingerprint
from grid_simulator.models import ContextStore, OpenedContext
from grid_simulator.results import ResultStore, StoredResultIntegrityError, UnknownStoredResultError
from grid_simulator.workspace import SimulatorWorkspace


SCOPE_FILE = "application-context-scope.json"
_RESULT_REF = re.compile(r"^result:sha256:([0-9a-f]{64})$")
_EVIDENCE_REF = re.compile(r"^evidence:sha256:([0-9a-f]{64})$")


def _verify_context_ancestry(store: ContextStore, root: OpenedContext, reference: object) -> None:
    seen: set[str] = set()
    for _ in range(256):
        if not isinstance(reference, str) or reference in seen:
            raise ValueError("context ancestry is invalid")
        seen.add(reference)
        current = store.require(reference)
        if current.model_id != root.model_id:
            raise ValueError("context ancestry crosses model identity")
        if current.context_ref == root.context_ref:
            return
        reference = current.parent_context_ref
    raise ValueError("context ancestry exceeds verification limit")


def require_context_scope(workspace: Path, store: ContextStore, capability: str, arguments: dict) -> None:
    path = workspace / SCOPE_FILE
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink():
        raise ValueError("context scope must be a regular host-owned file")
    scope = json.loads(path.read_text())
    if not isinstance(scope, dict) or set(scope) != {"schema", "root_context_ref"} or scope["schema"] != "grid-context-scope/1":
        raise ValueError("context scope is invalid")
    root = store.require(scope["root_context_ref"])
    if capability in {"model.create", "model.artifact.import"}:
        raise ValueError("new independent models are outside the selected context scope")
    if capability == "context.open" and arguments.get("model_id") != root.model_id:
        raise ValueError("model is outside the selected context scope")
    reference = arguments.get("context_ref")
    if reference is not None:
        _verify_context_ancestry(store, root, reference)
    sim_workspace = getattr(store, "workspace", None) or SimulatorWorkspace(workspace)
    for key in ("result_ref", "base_result_ref", "candidate_result_ref"):
        result_ref = arguments.get(key)
        if result_ref is None or not isinstance(result_ref, str) or _RESULT_REF.fullmatch(result_ref) is None:
            continue
        try:
            document = ResultStore(sim_workspace).load(result_ref)
        except UnknownStoredResultError:
            continue
        except StoredResultIntegrityError as exc:
            raise ValueError("stored result integrity failed") from exc
        _verify_context_ancestry(store, root, document.get("context_ref"))
    evidence_ref = arguments.get("evidence_ref")
    if isinstance(evidence_ref, str):
        match = _EVIDENCE_REF.fullmatch(evidence_ref)
        if match is not None:
            digest = match.group(1)
            ev_path = evidence_path(sim_workspace, evidence_ref) or (
                sim_workspace.root / "evidence" / "network-facts" / f"network-fact-{digest}.json"
            )
            if ev_path.is_file():
                payload = ev_path.read_text(encoding="utf-8")
                if fingerprint(payload) != digest:
                    raise ValueError("evidence content does not match its reference")
                ev_doc = json.loads(payload)
                if isinstance(ev_doc, dict) and "context_ref" in ev_doc:
                    _verify_context_ancestry(store, root, ev_doc["context_ref"])
