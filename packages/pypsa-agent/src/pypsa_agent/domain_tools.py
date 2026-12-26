"""Application-owned published PyPSA Domain Pack tool service for /domain-tools/*."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from threading import Lock
from typing import Any

from capability_agent.application.composition import PreparedApplication, prepare_application
from capability_agent.application.context_store import ApplicationContextStore
from capability_agent.application.reference_handoff import ReferenceHandoffService
from capability_agent.application.workspace import ApplicationWorkspace
from capability_agent.domain.profile import require_authority_profile
from capstone_agent.application import EmptyCredentialBroker, domain_registry

from .profile import build_profile
from .thread_capabilities import PYPSA_PROFILE_DESCRIPTOR

_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_PYPSA_MODEL_REF = re.compile(r"^pypsa-model:sha256:[0-9a-f]{64}$")
_PYPSA_RESULT_REF = re.compile(r"^pypsa-result:sha256:[0-9a-f]{64}$")
_PYPSA_EVIDENCE_REF = re.compile(r"^pypsa-evidence:sha256:[0-9a-f]{64}$")


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _domain_workspace_id(document: dict[str, Any]) -> str:
    task_id = document.get("task_id")
    if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
        raise ValueError("domain tool call is invalid")
    management = document.get("management")
    if management is None:
        return task_id
    from capstone_agent.structural_context import checked_management

    binding = checked_management(management)
    if "work_scope" in binding:
        return binding["work_scope"]
    model = binding["model"]
    canonical = json.dumps(model, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "model-" + hashlib.sha256(canonical.encode()).hexdigest()[:40]


def _published_schema(binding_id: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Keep operations tools ergonomic: handoff_ref is issued by the application layer."""
    if binding_id != "operations":
        return schema
    copied = json.loads(json.dumps(schema))
    required = copied.get("required")
    if isinstance(required, list) and "handoff_ref" in required:
        copied["required"] = [item for item in required if item != "handoff_ref"]
    return copied


def _collect_refs(value: object, pattern: re.Pattern[str]) -> list[str]:
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, str):
            if pattern.fullmatch(node) and node not in found:
                found.append(node)
        elif isinstance(node, dict):
            for item in node.values():
                walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return found


class PypsaDomainToolService:
    """Serve the registered PyPSA profile's published semantic tools over /domain-tools/*."""

    def __init__(self, *, workspace_root: Path | None = None) -> None:
        configured = os.environ.get("CAPSTONE_DOMAIN_TOOL_WORKSPACE")
        self._root = Path(
            workspace_root
            or configured
            or (Path(os.environ.get("CAPSTONE_RUNS_ROOT", "/tmp")) / "domain-tools-pypsa")
        ).resolve()
        self._lock = Lock()
        self._profile = None
        self._tools_meta: dict[str, tuple[str, str]] = {}
        self._workspaces: dict[str, tuple[PreparedApplication, ReferenceHandoffService]] = {}

    def _installed(self):
        if self._profile is None:
            self._profile = build_profile()
        return self._profile

    def _ensure_catalog(self) -> dict[str, Any]:
        profile = self._installed()
        tools: dict[str, dict[str, Any]] = {}
        hashes: dict[str, str] = {}
        meta: dict[str, tuple[str, str]] = {}
        for binding in profile.domains:
            domain = require_authority_profile(binding.profile)
            describe = domain.tool_description_builder
            if describe is None:
                raise ValueError("published PyPSA tool description builder is unavailable")
            for document in domain.contract_source.load():
                if document.get("availability") != "published":
                    continue
                name = document.get("tool_name")
                capability = document.get("id")
                schema = document.get("input_schema")
                if not isinstance(name, str) or not isinstance(capability, str) or not isinstance(schema, dict):
                    continue
                published_schema = _published_schema(binding.binding_id, schema)
                description = describe(document)
                body = {"description": description, "inputSchema": published_schema, "capability": capability}
                tools[name] = {"description": description, "inputSchema": published_schema}
                hashes[name] = hashlib.sha256(_canonical(body).encode()).hexdigest()
                meta[name] = (binding.binding_id, capability)
        if not tools:
            raise KeyError("domain pack is not published by this worker")
        with self._lock:
            self._tools_meta = meta
        return {
            "schema": "capstone-domain-tool-catalog/1",
            "profile_id": PYPSA_PROFILE_DESCRIPTOR.profile_id,
            "profile_version": PYPSA_PROFILE_DESCRIPTOR.profile_version,
            "implementation_family": "pypsa",
            "tools": tools,
            "tool_hashes": hashes,
        }

    def catalog(self, profile_id: str, profile_version: str) -> dict[str, Any]:
        if (
            profile_id != PYPSA_PROFILE_DESCRIPTOR.profile_id
            or profile_version != PYPSA_PROFILE_DESCRIPTOR.profile_version
        ):
            raise KeyError("domain pack is not published by this worker")
        return self._ensure_catalog()

    def _prepared(self, owner: str) -> tuple[PreparedApplication, ReferenceHandoffService]:
        with self._lock:
            existing = self._workspaces.get(owner)
            if existing is not None:
                return existing
            self._root.mkdir(parents=True, exist_ok=True)
            profile = self._installed()
            binding_ids = tuple(binding.binding_id for binding in profile.domains)
            run_dir = self._root / owner
            if run_dir.is_dir():
                workspace = ApplicationWorkspace.open_existing(self._root, run_id=owner, binding_ids=binding_ids)
            else:
                workspace = ApplicationWorkspace.create(self._root, run_id=owner, binding_ids=binding_ids)
            for binding_id in binding_ids:
                (workspace.domains_dir / binding_id).mkdir(parents=True, exist_ok=True, mode=0o700)
            prepared = prepare_application(
                profile,
                registry=domain_registry(profile),
                workspace=workspace.root,
                credentials=EmptyCredentialBroker(),
            )
            has_events = workspace.context_events_path.is_file() and workspace.context_events_path.stat().st_size > 0
            store = (
                ApplicationContextStore(workspace, ApplicationContextStore.replay(workspace))
                if has_events
                else ApplicationContextStore.initialize(workspace)
            )
            handoff = ReferenceHandoffService(profile, workspace, store, prepared.authority_bindings)
            pair = (prepared, handoff)
            self._workspaces[owner] = pair
            return pair

    def invoke(self, document: dict[str, Any]) -> dict[str, Any]:
        owner = _domain_workspace_id(document)
        name = document.get("name")
        arguments = document.get("arguments")
        if not isinstance(name, str) or not isinstance(arguments, dict):
            raise ValueError("domain tool call is invalid")
        if not self._tools_meta:
            self._ensure_catalog()
        target = self._tools_meta.get(name)
        if target is None:
            raise KeyError("domain tool is not published")
        binding_id, capability = target
        prepared, handoff = self._prepared(owner)
        binding = prepared.authority_bindings[binding_id]
        try:
            if binding_id == "operations" and capability != "environment.describe":
                reference = arguments.get("reference")
                if not isinstance(reference, str) or not _PYPSA_MODEL_REF.fullmatch(reference):
                    return {"ok": False, "error": {"message": "reference must be a valid pypsa-model reference"}}
                extra_args = {k: v for k, v in arguments.items() if k not in {"reference", "handoff_ref"}}
                result, _receipt = handoff.invoke_target(
                    source_binding_id="source",
                    target_binding_id="operations",
                    reference=reference,
                    reference_kind="model",
                    purpose="operations",
                    capability=capability,
                    arguments=extra_args,
                )
            else:
                result = binding.runtime.executor.invoke(capability, dict(arguments))
        except Exception as exc:
            return {"ok": False, "error": {"message": str(exc) or "PyPSA domain tool call failed"}}

        if not isinstance(result, dict):
            return {"ok": False, "error": {"message": "PyPSA domain tool returned invalid result"}}

        response: dict[str, Any] = {"ok": True, "result": result}
        result_refs = _collect_refs(result, _PYPSA_RESULT_REF)
        evidence_refs = _collect_refs(result, _PYPSA_EVIDENCE_REF)
        context_refs = _collect_refs(result, _PYPSA_MODEL_REF)
        if not context_refs:
            context_refs = _collect_refs(arguments, _PYPSA_MODEL_REF)
        if result_refs or evidence_refs or context_refs:
            response["authority_references"] = {
                "authority_id": require_authority_profile(binding.binding.profile).manifest.authority_id,
                "capability_id": capability,
                "result_refs": result_refs,
                "evidence_refs": evidence_refs,
                **({"context_refs": context_refs} if context_refs else {}),
            }
        return response

    def project_task_diagram(self, document: dict[str, Any]) -> dict[str, Any]:
        return self.project_task_view(document)["diagram"]

    def project_task_view(self, document: dict[str, Any]) -> dict[str, Any]:
        owner = _domain_workspace_id({"task_id": "diagram", "management": document["management"]})
        prepared, _handoff = self._prepared(owner)
        source = prepared.authority_bindings["source"]
        model_refs: set[str] = set()
        for receipt in document["references"]:
            if receipt["authority_id"] not in {"pypsamodelctl", "pypsaopsctl"}:
                continue
            for ref in receipt.get("context_refs", ()):
                if _PYPSA_MODEL_REF.fullmatch(ref):
                    model_refs.add(ref)
        if len(model_refs) != 1:
            raise ValueError("task has no unique PyPSA model context")
        model_ref = model_refs.pop()
        authority = source.runtime.authority
        verify = getattr(authority, "verify_model", None)
        if authority.authority_id != "pypsamodelctl" or not callable(verify):
            raise ValueError("PyPSA model verification unavailable")
        verified = verify(model_ref)
        model_doc = getattr(verified, "document", None)
        if getattr(verified, "reference", None) != model_ref or not isinstance(model_doc, dict):
            raise ValueError("PyPSA model verification mismatch")
        topology = source.runtime.executor.invoke("operator.diagram", {"model_ref": model_ref})
        if not isinstance(topology, dict) or topology.get("model_ref") != model_ref:
            raise ValueError("PyPSA diagram identity mismatch")
        model_id = str(model_doc.get("catalog_id") or model_doc.get("model_id") or "pypsa-model")
        revision_digest = str(model_doc.get("source_sha256") or model_ref.rsplit(":", 1)[-1])
        revision_ref = (
            revision_digest
            if revision_digest.startswith("revision:sha256:")
            else f"revision:sha256:{revision_digest}"
        )
        diagram = {
            "schema": "capstone-network-diagram/1.0",
            "model": {"id": model_id, "revision": revision_ref, "source": "pypsamodelctl"},
            "coordinate_system": topology["coordinate_system"],
            "buses": topology["buses"],
            "branches": topology["branches"],
        }
        return {
            "schema": "capstone-network-view/2.0",
            "ordinal": 1,
            "diagram": diagram,
            "layer": {"focus_ids": [], "next_focus_ids": [], "overlay": None},
        }
