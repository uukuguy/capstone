from __future__ import annotations

import hashlib
import json
import os
import re
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any


CATALOG_RESOURCE = "catalogs/pandapower-networks-3.4.0.json"
EXTERNAL_LIBRARY_SCHEMA = "capstone-grid-model-library/1"
_MODEL_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
_GROUP_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
_SOURCE_PATTERN = re.compile(r"^sgai:[A-Za-z0-9_.-]{1,64}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.json$")


class ModelCatalogError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def load_model_catalog() -> tuple[dict[str, Any], ...]:
    resource = files("grid_simulator").joinpath(CATALOG_RESOURCE)
    try:
        document = json.loads(resource.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelCatalogError("packaged model catalog is unreadable") from exc
    if document.get("engine") != "pandapower" or document.get("engine_version") != "3.4.0":
        raise ModelCatalogError("packaged model catalog engine metadata is invalid")
    models = document.get("models")
    if not isinstance(models, list) or not models:
        raise ModelCatalogError("packaged model catalog has no models")
    required = {"model_id", "factory", "title", "aliases", "source"}
    seen_ids: set[str] = set()
    seen_sources: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for raw in models:
        if not isinstance(raw, dict) or set(raw) != required:
            raise ModelCatalogError("packaged model catalog row is invalid")
        if raw["model_id"] in seen_ids or raw["source"] in seen_sources:
            raise ModelCatalogError("packaged model catalog contains duplicates")
        if not isinstance(raw["aliases"], list) or not all(isinstance(item, str) for item in raw["aliases"]):
            raise ModelCatalogError("packaged model aliases are invalid")
        seen_ids.add(raw["model_id"])
        seen_sources.add(raw["source"])
        normalized.append(dict(raw))
    return tuple(normalized)


def load_external_model_catalog(library_dir: Path | str | None = None) -> tuple[dict[str, Any], ...]:
    """Load verified external pandapower JSON presets from CAPSTONE_GRID_MODEL_LIBRARY_DIR."""
    configured = os.environ.get("CAPSTONE_GRID_MODEL_LIBRARY_DIR") if library_dir is None else str(library_dir)
    if not configured or not configured.strip():
        return ()
    root = Path(configured).resolve()
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return ()
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelCatalogError("external model library manifest is unreadable") from exc
    if (
        not isinstance(document, dict)
        or document.get("schema") != EXTERNAL_LIBRARY_SCHEMA
        or document.get("engine") != "pandapower"
        or document.get("engine_version") != "3.4.0"
    ):
        raise ModelCatalogError("external model library manifest header is invalid")
    models = document.get("models")
    if not isinstance(models, list) or len(models) > 64:
        raise ModelCatalogError("external model library models list is invalid")
    builtin_ids = {str(row["model_id"]) for row in load_model_catalog()}
    builtin_sources = {str(row["source"]) for row in load_model_catalog()}
    seen_ids: set[str] = set()
    seen_sources: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for raw in models:
        if not isinstance(raw, dict):
            raise ModelCatalogError("external model library row must be an object")
        model_id = raw.get("model_id")
        title = raw.get("title")
        source = raw.get("source")
        catalog_group = raw.get("catalog_group")
        filename = raw.get("file")
        expected_sha256 = raw.get("sha256")
        aliases = raw.get("aliases", [])
        if (
            not isinstance(model_id, str)
            or not _MODEL_ID_PATTERN.fullmatch(model_id)
            or not isinstance(title, str)
            or not title.strip()
            or len(title) > 256
            or not isinstance(source, str)
            or not _SOURCE_PATTERN.fullmatch(source)
            or not isinstance(catalog_group, str)
            or not _GROUP_PATTERN.fullmatch(catalog_group)
            or not isinstance(filename, str)
            or not _FILENAME_PATTERN.fullmatch(filename)
            or not isinstance(expected_sha256, str)
            or not _SHA256_PATTERN.fullmatch(expected_sha256)
            or not isinstance(aliases, list)
            or not all(isinstance(item, str) and item.strip() for item in aliases)
        ):
            raise ModelCatalogError("external model library row is invalid")
        if model_id in builtin_ids or model_id in seen_ids or source in builtin_sources or source in seen_sources:
            raise ModelCatalogError(f"external model library contains duplicate model: {model_id}")
        asset_path = (root / filename).resolve()
        if asset_path.parent != root or not asset_path.is_file() or (root / filename).is_symlink():
            raise ModelCatalogError(f"external model asset is missing or invalid: {model_id}")
        actual_sha256 = hashlib.sha256(asset_path.read_bytes()).hexdigest()
        if actual_sha256 != expected_sha256:
            raise ModelCatalogError(f"external model asset digest mismatch: {model_id}")
        scope_note = raw.get("scope_note")
        if scope_note is not None and (not isinstance(scope_note, str) or len(scope_note) > 512):
            raise ModelCatalogError(f"external model scope_note is invalid: {model_id}")
        observation_time = raw.get("observation_time")
        if observation_time is not None and (not isinstance(observation_time, str) or len(observation_time) > 64):
            raise ModelCatalogError(f"external model observation_time is invalid: {model_id}")
        seen_ids.add(model_id)
        seen_sources.add(source)
        normalized.append(
            {
                "model_id": model_id,
                "title": title.strip(),
                "aliases": [item.strip() for item in aliases],
                "source": source,
                "factory": None,
                "catalog_group": catalog_group,
                "asset_path": str(asset_path),
                "asset_sha256": expected_sha256,
                "scope_note": scope_note.strip() if isinstance(scope_note, str) and scope_note.strip() else None,
                "observation_time": observation_time.strip()
                if isinstance(observation_time, str) and observation_time.strip()
                else None,
            }
        )
    return tuple(normalized)


def allowed_network_factories() -> frozenset[str]:
    return frozenset(str(row["factory"]) for row in load_model_catalog())
