"""Shared application-issued handoff verification for PyPSA target CLIs."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pypsa_model_authority.references import verify_model


def authorize_handoff(
    capability: str,
    arguments: dict[str, Any],
    target_workspace: Path,
    source_workspace: Path,
    run_id: str,
    *,
    purpose: str,
    capability_family: str,
    extra_fields: set[str] | frozenset[str] = frozenset(),
    error_cls: Callable[[str, str], Exception],
    handoff_ledger: Path | None = None,
) -> dict[str, object]:
    """Validate the application-issued handoff before entering the solver."""
    expected = {"reference", "handoff_ref"} | set(extra_fields)
    if set(arguments) != expected:
        raise error_cls("invalid_arguments", f"{purpose} arguments do not match the contract")
    reference = arguments["reference"]
    handoff_ref = arguments["handoff_ref"]
    if not isinstance(reference, str) or not reference.startswith("pypsa-model:sha256:"):
        raise error_cls("invalid_arguments", "model reference is invalid")
    if not isinstance(handoff_ref, str) or not handoff_ref.startswith("handoff:sha256:"):
        raise error_cls("invalid_arguments", "handoff receipt is invalid")
    ledger_path = (
        handoff_ledger
        if handoff_ledger is not None
        else target_workspace.parent.parent / "core" / "context-events.jsonl"
    )
    receipt = find_handoff(ledger_path, handoff_ref, error_cls=error_cls)
    if (
        receipt.get("run_id") != run_id
        or receipt.get("source_binding_id") != source_workspace.name
        or receipt.get("target_binding_id") != target_workspace.name
        or receipt.get("reference") != reference
        or receipt.get("reference_kind") != "model"
        or receipt.get("purpose") != purpose
        or receipt.get("capability_family") != capability_family
        or receipt.get("authority_id") != "pypsamodelctl"
        or receipt.get("revision_digest") != reference.removeprefix("pypsa-model:sha256:")
    ):
        raise error_cls("invalid_handoff", f"handoff receipt does not authorize this {purpose} operation")
    try:
        verify_model(source_workspace, run_id, reference)
    except Exception as exc:
        raise error_cls("invalid_model_ref", "model reference is unavailable in the current run") from exc
    passed: dict[str, object] = {"model_ref": reference}
    for key in extra_fields:
        if key in arguments:
            passed[key] = arguments[key]
    return passed


def find_handoff(
    path: Path,
    receipt_ref: str,
    *,
    error_cls: Callable[[str, str], Exception],
) -> dict[str, object]:
    """Locate and verify a canonical SHA-256 handoff receipt from the ledger."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise error_cls("invalid_handoff", "handoff ledger is unavailable") from exc
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        payload = event.get("payload") if isinstance(event, dict) else None
        receipt = payload.get("receipt") if isinstance(payload, dict) else None
        if not isinstance(payload, dict) or payload.get("receipt_ref") != receipt_ref or not isinstance(receipt, dict):
            continue
        encoded = (
            json.dumps(receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            + "\n"
        ).encode("utf-8")
        expected = "handoff:sha256:" + hashlib.sha256(encoded).hexdigest()
        if expected != receipt_ref:
            raise error_cls("invalid_handoff", "handoff receipt integrity failed")
        return receipt
    raise error_cls("invalid_handoff", "handoff receipt is unavailable")
