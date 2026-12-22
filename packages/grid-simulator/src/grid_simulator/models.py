from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from grid_simulator.evidence import canonical_json, fingerprint, write_json, write_network
from grid_simulator.model_catalog import load_external_model_catalog, load_model_catalog
from grid_simulator.operator_diagram import OperatorDiagramError, operator_geometry
from grid_simulator.workspace import SimulatorWorkspace


CONTEXT_REF_PATTERN = re.compile(r"^context:sha256:([0-9a-f]{64})$")
REVISION_REF_PATTERN = re.compile(r"^revision:sha256:([0-9a-f]{64})$")
LINEAGE_REF_PATTERN = re.compile(r"^lineage:sha256:([0-9a-f]{64})$")


class ModelNotFoundError(Exception):
    def __init__(self, model_id: str) -> None:
        super().__init__("model is not registered")
        self.model_id = model_id


class InvalidContextRef(Exception):
    pass


class ContextNotFoundError(Exception):
    pass


class ContextIntegrityError(Exception):
    pass


class RegisteredModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    title: str
    aliases: tuple[str, ...]
    source: str
    factory: str | None = None
    catalog_group: str | None = None
    asset_path: str | None = None
    asset_sha256: str | None = None
    scope_note: str | None = None
    observation_time: str | None = None
    engine: Literal["pandapower"] = "pandapower"
    engine_version: Literal["3.4.0"] = "3.4.0"


class OpenedContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    context_ref: str
    model_id: str
    revision_ref: str
    engine: Literal["pandapower"]
    engine_version: Literal["3.4.0"]
    origin: Literal["registered", "created", "derived", "imported"] = "registered"
    parent_context_ref: str | None = None
    lineage_ref: str | None = None


def _registered_models() -> tuple[RegisteredModel, ...]:
    builtin = [
        RegisteredModel(
            model_id=str(row["model_id"]),
            title=str(row["title"]),
            aliases=tuple(str(alias) for alias in row["aliases"]),
            source=str(row["source"]),
            factory=str(row["factory"]),
        )
        for row in load_model_catalog()
    ]
    external = [
        RegisteredModel(
            model_id=str(row["model_id"]),
            title=str(row["title"]),
            aliases=tuple(str(alias) for alias in row["aliases"]),
            source=str(row["source"]),
            factory=None,
            catalog_group=row.get("catalog_group"),
            asset_path=row.get("asset_path"),
            asset_sha256=row.get("asset_sha256"),
            scope_note=row.get("scope_note"),
            observation_time=row.get("observation_time"),
        )
        for row in load_external_model_catalog()
    ]
    return tuple([*builtin, *external])


class ModelRegistry:
    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._models = _registered_models()
        self._by_id = {model.model_id: model for model in self._models}
        self._trusted_revisions: dict[str, str] = {}
        self._diagram_unavailable: dict[str, str | None] = {}

    def list(self) -> tuple[RegisteredModel, ...]:
        return self._models

    def _load_registered_network(self, model: RegisteredModel) -> Any:
        if model.factory is not None:
            return self._engine.open_registered(model.factory)
        if not model.asset_path or not model.asset_sha256:
            raise ModelNotFoundError(model.model_id)
        asset = Path(model.asset_path)
        if not asset.is_file() or asset.is_symlink():
            raise ContextIntegrityError("external registered model asset is unavailable")
        raw = asset.read_bytes()
        if hashlib.sha256(raw).hexdigest() != model.asset_sha256:
            raise ContextIntegrityError("external registered model asset digest mismatch")
        return self._engine.deserialize(raw.decode("utf-8"))

    def open(self, model_id: str) -> tuple[RegisteredModel, Any]:
        model = self.get(model_id)
        return model, self._load_registered_network(model)

    def get(self, model_id: str) -> RegisteredModel:
        model = self._by_id.get(model_id)
        if model is None:
            raise ModelNotFoundError(model_id)
        return model

    def trusted_revision_ref(self, model_id: str) -> str:
        model = self._by_id.get(model_id)
        if model is None:
            raise ModelNotFoundError(model_id)
        revision_ref = self._trusted_revisions.get(model.model_id)
        if revision_ref is None:
            net = self._load_registered_network(model)
            revision_ref = f"revision:sha256:{fingerprint(self._engine.serialize(net))}"
            try:
                operator_geometry(net)
                self._diagram_unavailable[model.model_id] = None
            except OperatorDiagramError as error:
                self._diagram_unavailable[model.model_id] = error.code
            # Publish the revision marker only after its eligibility is ready.
            self._trusted_revisions[model.model_id] = revision_ref
        return revision_ref

    def operator_diagram_unavailable_reason(self, model_id: str) -> str | None:
        """Catalogue eligibility uses the same geometry contract as the operator read."""
        self.trusted_revision_ref(model_id)
        return self._diagram_unavailable[model_id]


class ContextStore:
    def __init__(self, workspace: SimulatorWorkspace, registry: ModelRegistry) -> None:
        self._workspace = workspace
        self._registry = registry
        self._engine = registry._engine

    def create(self, model_id: str) -> OpenedContext:
        model, net = self._registry.open(model_id)
        serialized = self._engine.serialize(net)
        revision_ref = self._registry.trusted_revision_ref(model.model_id)
        if revision_ref != f"revision:sha256:{fingerprint(serialized)}":
            raise ContextIntegrityError("registered model serialization does not match trusted revision")
        document = {
            "model_id": model.model_id,
            "revision_ref": revision_ref,
            "engine": model.engine,
            "engine_version": model.engine_version,
        }
        context_ref = f"context:sha256:{fingerprint(canonical_json(document))}"
        write_network(self._workspace.model_artifact(revision_ref), serialized)
        write_json(self._workspace.context_document(context_ref), document)
        return OpenedContext(
            context_ref=context_ref,
            model_id=model.model_id,
            revision_ref=revision_ref,
            engine=model.engine,
            engine_version=model.engine_version,
        )

    def require(self, context_ref: str) -> OpenedContext:
        context, _ = self._require_with_artifact(context_ref)
        return context

    def _require_with_artifact(self, context_ref: str) -> tuple[OpenedContext, bytes]:
        expected_digest = _parse_context_ref(context_ref)
        document_path = self._workspace.context_document(context_ref)
        if not document_path.is_file():
            raise ContextNotFoundError("context reference is unknown")
        payload = document_path.read_text(encoding="utf-8")
        if fingerprint(payload) != expected_digest:
            raise ContextIntegrityError("context document digest does not match reference")
        try:
            document = json.loads(payload)
            context = OpenedContext(context_ref=context_ref, **document)
        except (json.JSONDecodeError, TypeError, ValidationError) as exc:
            raise ContextIntegrityError("context document is invalid") from exc
        self._verify_metadata(context)
        raw_artifact = self._verify_artifact(context.revision_ref)
        return context, raw_artifact

    def load_network(self, context_ref: str):
        context, raw_artifact = self._require_with_artifact(context_ref)
        try:
            payload = raw_artifact.decode("utf-8")
            if context.origin == "imported":
                from grid_simulator.artifact_import import decode_network
                return decode_network(payload)
            return self._engine.deserialize(payload)
        except Exception as exc:
            raise ContextIntegrityError("model artifact is not valid pandapower JSON") from exc

    def _verify_metadata(self, context: OpenedContext) -> None:
        if context.engine != self._engine.name or context.engine_version != self._engine.version:
            raise ContextIntegrityError("context engine metadata does not match runtime")
        if context.origin != "registered":
            self._verify_revision_lineage(context)
            return
        try:
            expected_revision_ref = self._registry.trusted_revision_ref(context.model_id)
        except ModelNotFoundError as exc:
            raise ContextIntegrityError("context model is not registered") from exc
        if context.revision_ref != expected_revision_ref:
            raise ContextIntegrityError("context revision does not match registered model")

    def _verify_revision_lineage(self, context: OpenedContext) -> None:
        if context.lineage_ref is None:
            raise ContextIntegrityError("non-registered revision has no lineage reference")
        lineage_digest = _parse_lineage_ref(context.lineage_ref)
        path = self._workspace.lineage_document(context.lineage_ref)
        if not path.is_file():
            raise ContextIntegrityError("non-registered revision lineage is unavailable")
        try:
            payload = path.read_text(encoding="utf-8")
            if fingerprint(payload) != lineage_digest:
                raise ContextIntegrityError("revision lineage digest does not match reference")
            lineage = json.loads(payload)
        except (OSError, json.JSONDecodeError) as exc:
            raise ContextIntegrityError("non-registered revision lineage is invalid") from exc
        expected = {
            "revision_ref": context.revision_ref,
            "model_id": context.model_id,
            "origin": context.origin,
            "parent_context_ref": context.parent_context_ref,
            "engine": context.engine,
            "engine_version": context.engine_version,
        }
        if any(lineage.get(key) != value for key, value in expected.items()):
            raise ContextIntegrityError("revision lineage does not match context")
        if context.origin == "imported":
            mapping_ref = lineage.get("mapping_ref", "")
            receipt_ref = lineage.get("import_receipt_ref", "")
            if (
                not isinstance(mapping_ref, str)
                or not re.fullmatch(r"mapping:sha256:[0-9a-f]{64}", mapping_ref)
                or not isinstance(receipt_ref, str)
                or not re.fullmatch(r"import-receipt:sha256:[0-9a-f]{64}", receipt_ref)
            ):
                raise ContextIntegrityError("Imported context provenance references are invalid")
            for directory, reference in [("mappings", mapping_ref), ("imports", receipt_ref)]:
                path = self._workspace.root / "evidence" / directory / f"{reference.split(':')[-1]}.json"
                if not path.is_file() or fingerprint(path.read_bytes()) != reference.split(':')[-1]:
                    raise ContextIntegrityError("Imported context provenance is unavailable or corrupt")
            if lineage.get("map_sha256") != mapping_ref.split(":")[-1]:
                raise ContextIntegrityError("Imported mapping identity does not match lineage")
        if context.origin == "derived":
            if context.parent_context_ref is None:
                raise ContextIntegrityError("derived context has no parent")
            parent = self.require(context.parent_context_ref)
            if lineage.get("parent_revision_ref") != parent.revision_ref:
                raise ContextIntegrityError("derived revision parent does not match")

    def _verify_artifact(self, revision_ref: str) -> bytes:
        expected_digest = _parse_revision_ref(revision_ref)
        artifact_path = self._workspace.model_artifact(revision_ref)
        if not artifact_path.is_file():
            raise ContextIntegrityError("model artifact is unavailable")
        raw = artifact_path.read_bytes()
        if fingerprint(raw) != expected_digest:
            raise ContextIntegrityError("model artifact digest does not match revision")
        return raw


def _parse_context_ref(context_ref: str) -> str:
    match = CONTEXT_REF_PATTERN.fullmatch(context_ref)
    if match is None:
        raise InvalidContextRef("context reference must be context:sha256:<64 lowercase hex>")
    return match.group(1)


def _parse_revision_ref(revision_ref: str) -> str:
    match = REVISION_REF_PATTERN.fullmatch(revision_ref)
    if match is None:
        raise ContextIntegrityError("revision reference must be revision:sha256:<64 lowercase hex>")
    return match.group(1)


def _parse_lineage_ref(lineage_ref: str) -> str:
    match = LINEAGE_REF_PATTERN.fullmatch(lineage_ref)
    if match is None:
        raise ContextIntegrityError("lineage reference must be lineage:sha256:<64 lowercase hex>")
    return match.group(1)
