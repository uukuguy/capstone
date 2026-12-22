"""Bounded, data-only admission of host-granted PyPSA NetCDF artifacts."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import tempfile
import zipfile
from collections.abc import Mapping
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path, PurePosixPath
from typing import Any

from pypsa_model_authority.store import (
    MAX_GRANTED_NETCDF_BYTES,
    ModelStore,
    canonical_bytes,
    document_ref,
)

_QUALITY_FLAGS = frozenset({"demo_only", "power_flow_ready", "real_power_flow_ready"})
_BINDING_KEYS = frozenset({"schema", "task_id", "attempt_id", "authority"})
_GRANT_KEYS = frozenset({
    "schema",
    "input_ref",
    "task_id",
    "attempt_id",
    "authority",
    "artifact_ref",
    "bundle_sha256",
    "bundle_bytes",
    "engine",
    "engine_version",
    "model_id",
    "model_revision",
    "scenario_revision",
    "map_sha256",
    "allow_demo",
    "quality",
    "expires_at",
    "revoked",
})
_INPUT_REF_RE = re.compile(r"^input:sha256:([0-9a-f]{64})$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ENGINE_VERSION_RE = re.compile(r"^[0-9A-Za-z._+-]{1,64}$")
_NETCDF_MAGICS = (b"CDF\x01", b"CDF\x02", b"CDF\x05", b"\x89HDF\r\n\x1a\n")
_MAX_BINDING_BYTES = 16_384
_MAX_GRANT_BYTES = 32_768
_MAX_ZIP_MEMBERS = 64


class ModelImportError(ValueError):
    """Raised when a staged PyPSA artifact fails bounded authority admission."""


def _fingerprint(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def _json(payload: bytes | str) -> Any:
    def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ModelImportError("Duplicate JSON keys are not allowed")
            result[key] = value
        return result

    def _reject_constant(_value: str) -> Any:
        raise ModelImportError("Non-finite JSON constants are not allowed")

    try:
        return json.loads(payload, object_pairs_hook=_unique, parse_constant=_reject_constant)
    except ModelImportError:
        raise
    except (ValueError, TypeError, RecursionError, UnicodeDecodeError) as exc:
        raise ModelImportError("Invalid JSON data") from exc


def _quality_flags(value: object) -> dict[str, bool]:
    if (
        not isinstance(value, dict)
        or set(value) != _QUALITY_FLAGS
        or any(type(value.get(key)) is not bool for key in _QUALITY_FLAGS)
    ):
        raise ModelImportError("Quality requires three explicit boolean flags")
    flags = {key: value[key] for key in sorted(_QUALITY_FLAGS)}
    if flags["real_power_flow_ready"] and (
        flags["demo_only"] or not flags["power_flow_ready"]
    ):
        raise ModelImportError("Quality readiness flags contradict each other")
    return flags


def grant_fingerprint(document: Mapping[str, object]) -> str:
    encoded = json.dumps(
        {key: value for key, value in document.items() if key != "input_ref"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return _fingerprint(encoded)


def _text(value: object, *, max_length: int = 512) -> str:
    if (
        not isinstance(value, str)
        or not (0 < len(value) <= max_length)
        or any(ord(ch) < 32 for ch in value)
    ):
        raise ModelImportError("Invalid bounded text metadata")
    return value


def _check_no_symlinks(root: Path, path: Path) -> None:
    if root.is_symlink() or not root.is_dir():
        raise ModelImportError("Input workspace must be a non-symlink directory")
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise ModelImportError("Input path escapes workspace root") from exc
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ModelImportError("Input storage must not use symbolic links")
    resolved_root = root.resolve()
    try:
        resolved_parent = path.parent.resolve()
    except OSError as exc:
        raise ModelImportError("Input storage path cannot be resolved") from exc
    if not resolved_parent.is_relative_to(resolved_root):
        raise ModelImportError("Input path escapes workspace root")


def _read_private(root: Path, path: Path, limit: int) -> bytes:
    _check_no_symlinks(root, path)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise ModelImportError("Input object is missing or inaccessible") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ModelImportError("Input object is invalid or exceeds the processing budget")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            payload = handle.read(limit + 1)
    finally:
        os.close(fd)
    if len(payload) > limit:
        raise ModelImportError("Input object exceeds the processing budget")
    return payload


def _resolve_grant(root: Path, input_ref: str) -> tuple[dict[str, Any], dict[str, bool]]:
    matched = _INPUT_REF_RE.fullmatch(input_ref) if isinstance(input_ref, str) else None
    if matched is None:
        raise ModelImportError("Invalid input reference")
    grant_id = matched.group(1)

    binding = _json(
        _read_private(root, root / "application-model-input-binding.json", _MAX_BINDING_BYTES)
    )
    if (
        not isinstance(binding, dict)
        or set(binding) != _BINDING_KEYS
        or binding["schema"] != "grid-model-input-binding/1"
        or binding["authority"] != "pypsa-model-authority"
    ):
        raise ModelImportError("Missing or invalid host execution binding")
    _text(binding["task_id"])
    _text(binding["attempt_id"])

    grant = _json(
        _read_private(root, root / "inputs" / "grants" / f"{grant_id}.json", _MAX_GRANT_BYTES)
    )
    if (
        not isinstance(grant, dict)
        or set(grant) != _GRANT_KEYS
        or grant["schema"] != "grid-model-input-grant/1"
        or grant["input_ref"] != input_ref
        or grant_fingerprint(grant) != grant_id
    ):
        raise ModelImportError("Invalid input grant")
    if (
        any(grant[key] != binding[key] for key in ("task_id", "attempt_id", "authority"))
        or grant["authority"] != "pypsa-model-authority"
        or grant["revoked"] is not False
    ):
        raise ModelImportError("Input grant is outside this execution binding")
    try:
        expires_raw = _text(grant["expires_at"], max_length=128)
        expires = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        offset = expires.utcoffset()
        if offset is None or offset.total_seconds() != 0 or expires <= datetime.now(timezone.utc):
            raise ValueError("expired")
    except (ValueError, TypeError, AttributeError, ModelImportError) as exc:
        raise ModelImportError("Input grant is expired or invalid") from exc

    if (
        grant["engine"] != "pypsa"
        or not isinstance(grant["engine_version"], str)
        or _ENGINE_VERSION_RE.fullmatch(grant["engine_version"]) is None
        or type(grant["allow_demo"]) is not bool
        or type(grant["bundle_bytes"]) is not int
        or not (0 < grant["bundle_bytes"] <= MAX_GRANTED_NETCDF_BYTES)
    ):
        raise ModelImportError("Unsupported input engine or grant metadata")
    _text(grant["model_id"])
    for key in ("bundle_sha256", "artifact_ref", "model_revision", "scenario_revision", "map_sha256"):
        if not isinstance(grant[key], str) or _SHA256_RE.fullmatch(grant[key]) is None:
            raise ModelImportError("Invalid input content identity")

    quality = _quality_flags(grant["quality"])
    if quality["demo_only"] and not grant["allow_demo"]:
        raise ModelImportError("Demo-only model artifact is not authorized")
    return grant, quality


def _extract_netcdf_from_zip(raw_zip: bytes, grant: Mapping[str, Any]) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(raw_zip)) as archive:
            members = archive.infolist()
            if not members or len(members) > _MAX_ZIP_MEMBERS:
                raise ModelImportError("Unsupported archive member count")
            names: set[str] = set()
            total_size = 0
            nc_members: list[zipfile.ZipInfo] = []
            element_map_member: zipfile.ZipInfo | None = None
            for info in members:
                name = info.filename
                parts = PurePosixPath(name).parts
                mode = info.external_attr >> 16
                if (
                    not name
                    or "\\" in name
                    or "\x00" in name
                    or name.startswith("/")
                    or re.match(r"^[A-Za-z]:", name) is not None
                    or any(part in {".", ".."} for part in name.split("/") if part)
                    or not parts
                    or name.rstrip("/") != "/".join(parts)
                    or name in names
                    or info.flag_bits & 1
                    or stat.S_ISLNK(mode)
                    or stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR}
                ):
                    raise ModelImportError("Unsafe or unsupported archive members")
                names.add(name)
                total_size += info.file_size
                if total_size > MAX_GRANTED_NETCDF_BYTES:
                    raise ModelImportError("Archive uncompressed size exceeds processing budget")
                if not info.is_dir() and name.endswith(".nc"):
                    nc_members.append(info)
                if not info.is_dir() and name == "element-map.json":
                    element_map_member = info
            if len(nc_members) != 1:
                raise ModelImportError("Archive must contain exactly one NetCDF member")
            member = nc_members[0]
            with archive.open(member) as stream:
                nc_bytes = stream.read(MAX_GRANTED_NETCDF_BYTES + 1)
            if len(nc_bytes) > MAX_GRANTED_NETCDF_BYTES or len(nc_bytes) != member.file_size:
                raise ModelImportError("Archive NetCDF member exceeds processing budget")
            if element_map_member is not None:
                with archive.open(element_map_member) as stream:
                    map_bytes = stream.read(MAX_GRANTED_NETCDF_BYTES + 1)
                if len(map_bytes) != element_map_member.file_size:
                    raise ModelImportError("Archive element map exceeds processing budget")
                if _fingerprint(map_bytes) != grant["map_sha256"]:
                    raise ModelImportError("Archive element map digest does not match grant")
    except ModelImportError:
        raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as exc:
        raise ModelImportError("Invalid archive") from exc
    return nc_bytes


def _read_staged_netcdf(root: Path, grant: Mapping[str, Any]) -> bytes:
    bundle_sha = str(grant["bundle_sha256"])
    objects_dir = root / "inputs" / "objects"
    nc_path = objects_dir / f"{bundle_sha}.nc"
    zip_path = objects_dir / f"{bundle_sha}.zip"

    # Check symlink safety before deciding whether .nc exists, so a symlinked .nc
    # can never silently fall through to .zip.
    _check_no_symlinks(root, nc_path)
    if nc_path.exists():
        raw = _read_private(root, nc_path, MAX_GRANTED_NETCDF_BYTES)
        is_zip = False
    else:
        raw = _read_private(root, zip_path, MAX_GRANTED_NETCDF_BYTES)
        is_zip = True

    if len(raw) != grant["bundle_bytes"] or _fingerprint(raw) != bundle_sha:
        raise ModelImportError("Staged object identity does not match input grant")

    nc_bytes = _extract_netcdf_from_zip(raw, grant) if is_zip else raw
    if len(nc_bytes) < 4 or not any(nc_bytes[:8].startswith(magic) for magic in _NETCDF_MAGICS):
        raise ModelImportError("Staged object is not a valid NetCDF payload")
    return nc_bytes


def _validate_netcdf_bytes(nc_bytes: bytes, scratch_dir: Path) -> None:
    import pypsa  # pyright: ignore[reportMissingImports] -- authority venv

    fd, temp_name = tempfile.mkstemp(prefix=".validate-", suffix=".nc", dir=scratch_dir)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(nc_bytes)
            stream.flush()
        try:
            network = pypsa.Network(temp_path)
        except Exception as exc:
            raise ModelImportError("NetCDF payload could not be loaded as a PyPSA network") from exc
        if not len(network.buses) or not len(network.snapshots):
            raise ModelImportError("NetCDF network has no buses or snapshots")
    finally:
        temp_path.unlink(missing_ok=True)


def _publish_bytes_atomic(target: Path, payload: bytes) -> None:
    if target.parent.is_symlink():
        raise ModelImportError("Authority import directory must not be a symbolic link")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}-", suffix=".part", dir=target.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp_path, target)
        except FileExistsError:
            if target.is_symlink() or not target.is_file():
                raise ModelImportError("Authority imported object conflict") from None
            existing_fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                info = os.fstat(existing_fd)
                if not stat.S_ISREG(info.st_mode) or info.st_size != len(payload):
                    raise ModelImportError("Authority imported object conflict") from None
                with os.fdopen(existing_fd, "rb", closefd=False) as existing_stream:
                    existing_bytes = existing_stream.read(len(payload) + 1)
            finally:
                os.close(existing_fd)
            if existing_bytes != payload:
                raise ModelImportError("Authority imported object conflict") from None
    finally:
        temp_path.unlink(missing_ok=True)


def import_artifact(
    store: ModelStore, input_ref: str
) -> tuple[dict[str, object], dict[str, object]]:
    """Verify a host-staged grant + NetCDF payload and persist immutable artifacts."""
    root = store.root
    grant, quality = _resolve_grant(root, input_ref)
    nc_bytes = _read_staged_netcdf(root, grant)

    imported_dir = root / "imported"
    if root.is_symlink() or imported_dir.is_symlink():
        raise ModelImportError("Authority workspace path is unsafe")
    imported_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    _validate_netcdf_bytes(nc_bytes, imported_dir)

    nc_sha256 = _fingerprint(nc_bytes)
    relpath = f"imported/{nc_sha256}.nc"
    _publish_bytes_atomic(root / relpath, nc_bytes)

    pypsa_ver = version("pypsa")
    revision: dict[str, object] = {
        "schema": "pypsa-model-revision/1.2",
        "run_id": store.run_id,
        "catalog_id": grant["model_id"],
        "parent_ref": None,
        "edits": [],
        "source_kind": "granted-gateway-netcdf",
        "source_object_relpath": relpath,
        "source_sha256": nc_sha256,
        "source_size_bytes": len(nc_bytes),
        "bundle_sha256": grant["bundle_sha256"],
        "artifact_ref": grant["artifact_ref"],
        "model_id": grant["model_id"],
        "model_revision": grant["model_revision"],
        "scenario_revision": grant["scenario_revision"],
        "map_sha256": grant["map_sha256"],
        "quality": quality,
        "source_engine_version": grant["engine_version"],
        "pypsa_version": pypsa_ver,
    }
    model_ref = document_ref("model", revision)

    receipt: dict[str, object] = {
        "schema": "pypsa-model-import-receipt/1.0",
        "run_id": store.run_id,
        "origin": "imported",
        "input_ref": input_ref,
        "model_ref": model_ref,
        "model_id": grant["model_id"],
        "engine": "pypsa",
        "engine_version": grant["engine_version"],
        "pypsa_version": pypsa_ver,
        "artifact_ref": grant["artifact_ref"],
        "bundle_sha256": grant["bundle_sha256"],
        "source_sha256": nc_sha256,
        "source_size_bytes": len(nc_bytes),
        "model_revision": grant["model_revision"],
        "scenario_revision": grant["scenario_revision"],
        "map_sha256": grant["map_sha256"],
        "quality": quality,
        **quality,
    }
    receipt_bytes = canonical_bytes(receipt) + b"\n"
    receipt_sha = _fingerprint(canonical_bytes(receipt))
    import_receipt_ref = f"import-receipt:sha256:{receipt_sha}"
    evidence_dir = root / "evidence"
    imports_dir = evidence_dir / "imports"
    _check_no_symlinks(root, imports_dir)
    evidence_dir.mkdir(exist_ok=True, mode=0o700)
    imports_dir.mkdir(exist_ok=True, mode=0o700)
    _publish_bytes_atomic(imports_dir / f"{receipt_sha}.json", receipt_bytes)

    details: dict[str, object] = {
        "catalog_id": grant["model_id"],
        "parent_ref": None,
        "model_id": grant["model_id"],
        "engine": "pypsa",
        "engine_version": grant["engine_version"],
        "pypsa_version": pypsa_ver,
        "import_receipt_ref": import_receipt_ref,
        "artifact_ref": grant["artifact_ref"],
        "bundle_sha256": grant["bundle_sha256"],
        "model_revision": grant["model_revision"],
        "scenario_revision": grant["scenario_revision"],
        "map_sha256": grant["map_sha256"],
        "quality": quality,
        **quality,
    }
    return revision, details
