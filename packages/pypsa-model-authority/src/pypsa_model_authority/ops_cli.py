"""Fixed JSON endpoint for registered PyPSA power operations."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

os.environ.setdefault("POLARS_MAX_THREADS", "4")

from pypsa_model_authority.handoff import authorize_handoff
from pypsa_model_authority.power_operations import (
    OperationError, PUBLISHED_OPERATIONS, execute_operation,
)


class OperationsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: Literal["pypsa-operations-capability"]
    protocol_version: Literal["1.0"]
    request_id: str = Field(min_length=1, max_length=200)
    capability: str = Field(min_length=1, max_length=100)
    arguments: dict[str, Any]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pypsaopsctl")
    command = parser.add_subparsers(dest="command", required=True)
    request_parser = command.add_parser("request")
    request_parser.add_argument("--workspace", type=Path, required=True)
    request_parser.add_argument("--source-workspace", type=Path, required=True)
    request_parser.add_argument("--run-id", required=True)
    request_parser.add_argument("--handoff-ledger", type=Path, default=None)
    options = parser.parse_args(argv)

    request_id = "unknown"
    try:
        raw = sys.stdin.read(65_537)
        if len(raw) > 65_536 or len(raw.splitlines()) != 1:
            raise ValueError("stdin must contain exactly one bounded JSON request")
        document = json.loads(raw)
        if isinstance(document, dict) and isinstance(document.get("request_id"), str):
            request_id = document["request_id"][:200]
        request = OperationsRequest.model_validate(document)
    except (ValueError, ValidationError) as exc:
        _respond(request_id, ok=False, error={"code": "invalid_request", "message": str(exc)})
        return 0

    try:
        if request.capability == "environment.describe":
            if request.arguments:
                raise OperationError("invalid_arguments", "environment.describe takes no arguments")
            result = {
                "protocol": "pypsa-operations-capability", "protocol_version": "1.0",
                "service": "pypsa-model-authority", "service_version": "0.1.0",
                "executable_capabilities": [{"id": name} for name in PUBLISHED_OPERATIONS],
            }
        else:
            arguments = _authorize_handoff(
                request.capability,
                request.arguments,
                options.workspace,
                options.source_workspace,
                options.run_id,
                handoff_ledger=options.handoff_ledger,
            )
            result = execute_operation(
                request.capability, arguments,
                options.workspace, options.source_workspace, run_id=options.run_id,
            )
    except OperationError as exc:
        _respond(request.request_id, ok=False, error=exc.as_dict())
        return 0
    except Exception:
        print("pypsaopsctl internal error", file=sys.stderr)
        _respond(request.request_id, ok=False, error={
            "code": "internal_error", "message": "PyPSA operations authority could not complete the request",
        })
        return 1
    _respond(request.request_id, ok=True, result=result)
    return 0


def _authorize_handoff(
    capability: str,
    arguments: dict[str, Any],
    target_workspace: Path,
    source_workspace: Path,
    run_id: str,
    *,
    handoff_ledger: Path | None = None,
) -> dict[str, object]:
    """Validate the application-issued handoff before entering the solver."""
    extra_fields: set[str] = set()
    if capability == "operations.security_dispatch":
        extra_fields.add("outage_set_id")
    if capability == "operations.ac_validate":
        extra_fields.add("dispatch_result_ref")
    return authorize_handoff(
        capability,
        arguments,
        target_workspace,
        source_workspace,
        run_id,
        purpose="operations",
        capability_family="operations",
        extra_fields=extra_fields,
        error_cls=OperationError,
        handoff_ledger=handoff_ledger,
    )


def _respond(
    request_id: str, *, ok: bool, result: dict[str, object] | None = None,
    error: dict[str, str] | None = None,
) -> None:
    payload: dict[str, object] = {
        "protocol": "pypsa-operations-capability", "protocol_version": "1.0",
        "request_id": request_id, "ok": ok,
    }
    payload["result" if ok else "error"] = result if ok else error
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    raise SystemExit(main())
