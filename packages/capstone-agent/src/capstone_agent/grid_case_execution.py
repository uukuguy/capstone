"""Zero-wake deterministic national grid case execution and Authority projection.

Enforces the Lean-verified GridCasePolicy table before any gateway transfer or
authority invocation, tracks monotonic revisions atomically across a WorkJournal
or SQLite receipt ledger, reuses verified receipts on recall (Reference.lean
semantics), and fails closed with explicit diagnostic gaps on non-convergence
or missing authority.
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from time import time_ns
from typing import Any
from uuid import uuid4

from .bounded_http_loop import run_http
from .gateway_model_artifact import (
    ENGINE_AUTHORITIES,
    GatewayModelArtifactBroker,
    ModelArtifactError,
    install_binding,
    recalculate_section_case,
)
from .grid_case_catalog import ALL_ACTIONS, CASE_KINDS, KNOWN_ENGINES, _tool_input_schema_properties
from .grid_case_policy_generated import admit_case_action
from .grid_source_topology import EXCHANGE_SECONDS
from .national_features_policy_generated import admit_feature_case_linkage

EXECUTION_SCHEMA = "capstone-grid-case-execution/1"
READ_PLAN_SCHEMA = "capstone-grid-case-read-plan/1"
RECOVERY_SCHEMA = "capstone-grid-case-recovery/1"
RECEIPT_SCHEMA = "capstone-grid-case-receipt/1"
EXECUTABLE_ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc")

_CASE_ID_RE = re.compile(r"^[0-9a-f]{64}$")
_LOCAL_PATH_RE = re.compile(
    r"(?:^|[\s'\"(])(?:file://|~/|/(?:Users|home|var|tmp|etc|opt|srv|private|Volumes)/|[A-Za-z]:\\|\.\./)"
)
_FORBIDDEN_METRIC_KEYS = frozenset({
    "authority",
    "authority_ref",
    "authority_refs",
    "run_ref",
    "result_ref",
    "result_refs",
    "evidence_ref",
    "evidence_refs",
    "model_revision",
    "api_key",
    "credentials",
    "password",
    "token",
    "secret",
    "endpoint",
    "workspace_dir",
    "path",
    "file_path",
})


class StaleRevisionError(RuntimeError):
    """Raised when an atomic compare-and-append sees a newer committed revision."""

    def __init__(self, current_revision: int):
        self.current_revision = current_revision
        super().__init__(f"stale_revision:{current_revision}")


def _encode(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_encode(value)).hexdigest()


def _clean_text(value: Any, max_len: int = 256) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped or len(stripped) > max_len:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in stripped):
        return None
    return stripped


def _valid_case_id(value: Any) -> str | None:
    if not isinstance(value, str) or _CASE_ID_RE.fullmatch(value) is None:
        return None
    return value


def _valid_observation_time(value: Any) -> str | None:
    text = _clean_text(value, max_len=64)
    if text is None or text != value:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.utcoffset() is None:
        return None
    return text


def _valid_binding(binding: Any) -> tuple[str, str] | None:
    if not isinstance(binding, Mapping):
        return None
    connection_id = _clean_text(binding.get("connection_id"))
    instance_id = _clean_text(binding.get("instance_id"))
    if not connection_id or not instance_id:
        return None
    return connection_id, instance_id


def _authority_matches_engine(authority_ref: str | None, engine: str | None) -> bool:
    if not authority_ref or not engine:
        return False
    expected = ENGINE_AUTHORITIES.get(engine)
    if not expected:
        return False
    return authority_ref in {expected, f"registered:{expected}"}


def _sanitize_metrics(raw: Any, *, depth: int = 0) -> dict[str, Any]:
    if not isinstance(raw, Mapping) or depth > 2:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if len(cleaned) >= 64:
            break
        if not isinstance(key, str) or not key or len(key) > 128:
            continue
        if key in _FORBIDDEN_METRIC_KEYS or key.startswith("_"):
            continue
        if type(value) in (int, float):
            if math.isfinite(value):
                cleaned[key] = value
        elif type(value) is bool or value is None:
            cleaned[key] = value
        elif isinstance(value, str):
            text = _clean_text(value, max_len=256)
            if text is not None and _LOCAL_PATH_RE.search(text) is None:
                cleaned[key] = text
        elif isinstance(value, Mapping) and depth < 2:
            nested = _sanitize_metrics(value, depth=depth + 1)
            if nested:
                cleaned[key] = nested
    return cleaned


def _safe_identity_ref(value: Any) -> str | None:
    text = _clean_text(value)
    if text is None or _LOCAL_PATH_RE.search(text) is not None:
        return None
    return text


def _binding_revision(receipts: list[dict[str, Any]], binding_key: tuple[str, str] | None = None) -> int:
    rev = 0
    for item in receipts:
        if binding_key is not None and _valid_binding(item.get("binding")) != binding_key:
            continue
        candidate = item.get("revision")
        if type(candidate) is int and candidate > rev:
            rev = candidate
    return rev


class NationalCaseReceiptJournal:
    """SQLite append-only receipt journal with atomic revision compare-and-append."""

    def __init__(self, path: Path, stream: str, *, read_only: bool = False):
        self.path = Path(path)
        self.stream = _clean_text(stream, max_len=256) or _sha256(str(stream))
        self.read_only = bool(read_only)
        if not self.read_only:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS national_case_receipts(
                        stream TEXT NOT NULL,
                        seq INTEGER NOT NULL,
                        body BLOB NOT NULL,
                        checksum TEXT NOT NULL,
                        PRIMARY KEY(stream, seq)
                    );
                    """
                )

    def _load_rows(self, db: sqlite3.Connection) -> list[dict[str, Any]]:
        rows = db.execute(
            "SELECT body, checksum FROM national_case_receipts WHERE stream=? ORDER BY seq",
            (self.stream,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for body, checksum in rows:
            parsed = json.loads(body)
            if _sha256(parsed) != checksum:
                raise ValueError("national_case_receipt_corrupted")
            if isinstance(parsed, dict):
                out.append(parsed)
        return out

    def list_receipts(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='national_case_receipts'"
            ).fetchone()
            if not table:
                return []
            return self._load_rows(db)

    def append_receipt(
        self,
        receipt: Mapping[str, Any],
        *,
        expected_base_revision: int | None = None,
        binding_key: tuple[str, str] | None = None,
    ) -> int:
        if self.read_only:
            raise PermissionError("national_case_receipt_journal_read_only")
        payload = deepcopy(dict(receipt))
        payload.setdefault("recorded_at_ns", time_ns())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if expected_base_revision is not None:
                existing = self._load_rows(db)
                head_rev = _binding_revision(existing, binding_key)
                if head_rev != expected_base_revision:
                    raise StaleRevisionError(head_rev)
                payload["revision"] = head_rev + 1
            encoded = _encode(payload)
            checksum = hashlib.sha256(encoded).hexdigest()
            head = db.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM national_case_receipts WHERE stream=?",
                (self.stream,),
            ).fetchone()[0]
            seq = int(head) + 1
            db.execute(
                "INSERT INTO national_case_receipts(stream, seq, body, checksum) VALUES(?,?,?,?)",
                (self.stream, seq, encoded, checksum),
            )
            return seq


def _read_journal_receipts(work_journal: Any) -> list[dict[str, Any]]:
    if isinstance(work_journal, list):
        return [
            deepcopy(item)
            for item in work_journal
            if isinstance(item, dict) and item.get("schema") in {RECEIPT_SCHEMA, EXECUTION_SCHEMA}
        ]
    if hasattr(work_journal, "list_receipts") and callable(work_journal.list_receipts):
        return [deepcopy(item) for item in work_journal.list_receipts() if isinstance(item, dict)]
    if hasattr(work_journal, "path") and hasattr(work_journal, "stream"):
        store = NationalCaseReceiptJournal(
            Path(work_journal.path),
            str(work_journal.stream),
            read_only=bool(getattr(work_journal, "read_only", False)),
        )
        return store.list_receipts()
    raise TypeError("unsupported_work_journal")


def _append_journal_receipt(
    work_journal: Any,
    receipt: Mapping[str, Any],
    *,
    expected_base_revision: int | None = None,
    binding_key: tuple[str, str] | None = None,
) -> None:
    record = deepcopy(dict(receipt))
    record["schema"] = RECEIPT_SCHEMA
    if isinstance(work_journal, list):
        if expected_base_revision is not None:
            head_rev = _binding_revision(_read_journal_receipts(work_journal), binding_key)
            if head_rev != expected_base_revision:
                raise StaleRevisionError(head_rev)
            record["revision"] = head_rev + 1
        work_journal.append(record)
        return
    if isinstance(work_journal, NationalCaseReceiptJournal):
        work_journal.append_receipt(
            record,
            expected_base_revision=expected_base_revision,
            binding_key=binding_key,
        )
        return
    if hasattr(work_journal, "append_receipt") and callable(work_journal.append_receipt):
        try:
            work_journal.append_receipt(
                record,
                expected_base_revision=expected_base_revision,
                binding_key=binding_key,
            )
        except TypeError:
            work_journal.append_receipt(record)
        return
    if hasattr(work_journal, "path") and hasattr(work_journal, "stream"):
        store = NationalCaseReceiptJournal(
            Path(work_journal.path),
            str(work_journal.stream),
            read_only=bool(getattr(work_journal, "read_only", False)),
        )
        store.append_receipt(
            record,
            expected_base_revision=expected_base_revision,
            binding_key=binding_key,
        )
        return
    raise TypeError("unsupported_work_journal")


def _receipt_key(
    connection_id: str,
    instance_id: str,
    case_id: str,
    grid: str,
    kind: str,
    observation_time: str,
    action: str,
    engine: str | None,
) -> tuple[str, str, str, str, str, str, str, str | None]:
    return (connection_id, instance_id, case_id, grid, kind, observation_time, action, engine)


def _is_verified_deliverable(receipt: Mapping[str, Any], action: str) -> bool:
    if receipt.get("status") != "delivered" or receipt.get("verified") is not True:
        return False
    if action == "run_ac_powerflow":
        engine = _clean_text(receipt.get("engine"), max_len=64)
        authority_ref = _clean_text(receipt.get("authority_ref"))
        return (
            receipt.get("solver_status") == "converged"
            and bool(_clean_text(receipt.get("artifact_ref")))
            and bool(authority_ref)
            and _authority_matches_engine(authority_ref, engine)
            and bool(_clean_text(receipt.get("run_ref")))
        )
    if action == "run_section_recalc":
        return (
            receipt.get("solver_status") == "recalculated"
            and receipt.get("authority_ref") == "registered:data-gateway-section-recalc"
            and bool(_clean_text(receipt.get("run_ref")))
            and isinstance(receipt.get("section_recalc"), dict)
        )
    if action == "open_topology":
        return receipt.get("solver_status") == "opened"
    return False


def _legal_offers_for_case(
    *,
    kind: str,
    demo_only: bool,
    power_flow_ready: bool,
    real_power_flow_ready: bool,
    allow_demo: bool,
    engines: list[str],
    admitted_engines: tuple[str, ...],
) -> list[str]:
    has_declared = bool(engines)
    has_admitted = any(e in admitted_engines for e in engines)
    offers: list[str] = []
    for candidate in EXECUTABLE_ACTIONS:
        if admit_case_action(
            True,
            kind,
            demo_only,
            power_flow_ready,
            real_power_flow_ready,
            allow_demo,
            has_declared,
            has_admitted,
            candidate,
        ):
            offers.append(candidate)
    return offers


def _diagnose_policy_gap(
    *,
    kind: str,
    demo_only: bool,
    power_flow_ready: bool,
    real_power_flow_ready: bool,
    allow_demo: bool,
    engine: str | None,
    engine_declared: bool,
    engine_admitted: bool,
    action: str,
) -> str:
    if demo_only and not allow_demo:
        return "demo_case_not_authorized"
    if real_power_flow_ready and (not power_flow_ready or demo_only):
        return "contradictory_quality_flags"
    if action == "run_ac_powerflow":
        if kind not in ("branch", "station_equivalent", "full"):
            return "action_not_admitted_for_case_kind"
        if not power_flow_ready:
            return "case_not_power_flow_ready"
        if not engine or not engine_declared:
            return "engine_not_declared"
        if not engine_admitted:
            return "engine_not_admitted"
    if action == "run_section_recalc" and kind != "section":
        return "action_not_admitted_for_case_kind"
    if action == "open_topology" and kind == "section":
        return "action_not_admitted_for_case_kind"
    return "case_action_not_admitted"


def _blocked_response(
    *,
    revision: int,
    case_id: str | None,
    observation_time: str | None,
    action: Any,
    engine: str | None,
    gap: str,
    next_offers: list[str],
) -> dict[str, Any]:
    return {
        "schema": EXECUTION_SCHEMA,
        "status": "blocked",
        "mode": "blocked",
        "revision": revision,
        "case_id": case_id,
        "observation_time": observation_time,
        "action": action if isinstance(action, str) else None,
        "engine": engine,
        "authority_ref": None,
        "run_ref": None,
        "artifact_ref": None,
        "solver_status": None,
        "converged": False,
        "overlay_allowed": False,
        "claim_full_operating_case": False,
        "metrics": {},
        "gap": gap,
        "next_offers": list(next_offers),
        "model_wakes": 0,
    }


def _stale_response(
    *,
    current_revision: int,
    expected_revision: int,
    case_id: str | None,
    observation_time: str | None,
    action: str,
    engine: str | None,
    gap: str = "stale_revision_rejected",
) -> dict[str, Any]:
    return {
        "schema": EXECUTION_SCHEMA,
        "status": "stale_ignored",
        "mode": "stale_ignored",
        "revision": current_revision,
        "expected_revision": expected_revision,
        "case_id": case_id,
        "observation_time": observation_time,
        "action": action,
        "engine": engine,
        "authority_ref": None,
        "run_ref": None,
        "artifact_ref": None,
        "solver_status": None,
        "converged": False,
        "overlay_allowed": False,
        "claim_full_operating_case": False,
        "metrics": {},
        "gap": gap,
        "next_offers": ["reload_current_case_state"],
        "model_wakes": 0,
    }


def _projection_from_receipt(
    receipt: Mapping[str, Any],
    *,
    mode: str,
    revision: int,
    can_claim_full: bool,
    read_plan: dict[str, Any],
    recalled_from_revision: int | None = None,
) -> dict[str, Any]:
    claim_full = (
        receipt["status"] == "delivered"
        and receipt.get("action") == "run_ac_powerflow"
        and receipt.get("solver_status") == "converged"
        and bool(receipt.get("claim_full_operating_case"))
        and bool(can_claim_full)
    )
    out: dict[str, Any] = {
        "schema": EXECUTION_SCHEMA,
        "status": receipt["status"],
        "mode": mode,
        "revision": revision,
        "binding": deepcopy(receipt.get("binding")),
        "case_id": receipt.get("case_id"),
        "grid": receipt.get("grid"),
        "kind": receipt.get("kind"),
        "observation_time": receipt.get("observation_time"),
        "action": receipt.get("action"),
        "engine": receipt.get("engine"),
        "input_ref": receipt.get("input_ref"),
        "artifact_ref": receipt.get("artifact_ref"),
        "model_revision": receipt.get("model_revision"),
        "selection_ref": receipt.get("selection_ref"),
        "source_snapshot_ref": receipt.get("source_snapshot_ref"),
        "scenario_revision": receipt.get("scenario_revision"),
        "authority_ref": receipt.get("authority_ref"),
        "run_ref": receipt.get("run_ref"),
        "solver_status": receipt.get("solver_status"),
        "converged": bool(receipt.get("converged", False)),
        "overlay_allowed": bool(receipt.get("overlay_allowed", False)),
        "claim_full_operating_case": claim_full,
        "metrics": _sanitize_metrics(receipt.get("metrics")),
        "diagnostic_ref": receipt.get("diagnostic_ref"),
        "evidence_ref": receipt.get("evidence_ref"),
        "gap": receipt.get("gap"),
        "next_offers": list(receipt.get("next_offers") or []),
        "read_plan": read_plan,
        "model_wakes": 0,
    }
    if receipt.get("baseline_review"):
        sanitized_review = _sanitize_metrics(receipt.get("baseline_review"))
        if sanitized_review:
            out["baseline_review"] = sanitized_review
    for qkey in ("injection_verified", "thermal_rating_verified"):
        if type(receipt.get(qkey)) is bool:
            out[qkey] = receipt[qkey]
    if "overload_claim_allowed" in receipt and type(receipt["overload_claim_allowed"]) is bool:
        out["overload_claim_allowed"] = receipt["overload_claim_allowed"]
    if "section_recalc" in receipt and receipt["section_recalc"] is not None:
        out["section_recalc"] = deepcopy(receipt["section_recalc"])
    if "model_ref" in receipt and receipt["model_ref"] is not None:
        out["model_ref"] = receipt["model_ref"]
    if recalled_from_revision is not None:
        out["recalled_from_revision"] = recalled_from_revision
    return out


def _verified_catalog_tool(catalog: Mapping[str, Any], logical_name: str) -> str:
    tools = catalog.get("tools")
    hashes = catalog.get("tool_hashes")
    if not isinstance(tools, Mapping) or not isinstance(hashes, Mapping):
        raise ModelArtifactError("gateway_case_tool_unavailable")
    names = [
        key
        for key, spec in tools.items()
        if isinstance(spec, Mapping) and spec.get("name") == logical_name
    ]
    if len(names) != 1:
        raise ModelArtifactError("gateway_case_tool_unavailable")
    tool_key = names[0]
    annotations = tools[tool_key].get("annotations")
    if (
        not isinstance(annotations, Mapping)
        or annotations.get("readOnlyHint") is not True
        or annotations.get("destructiveHint") is not False
        or not hashes.get(tool_key)
    ):
        raise ModelArtifactError("gateway_case_tool_unavailable")
    return tool_key


def build_gateway_case_broker(access, workspace_root: Path):
    """Build a host-only staging broker backed by GatewayModelArtifactBroker."""

    def _broker(case_query: Mapping[str, Any], engine: str) -> dict[str, Any]:
        if engine not in ENGINE_AUTHORITIES:
            raise ModelArtifactError("model_artifact_invalid")
        catalog = getattr(access, "catalog", None)
        client = getattr(access, "client", None)
        if not isinstance(catalog, Mapping) or not callable(getattr(client, "call", None)):
            raise ModelArtifactError("gateway_case_tool_unavailable")

        tool_map = {
            "get_national_grid_case": _verified_catalog_tool(catalog, "get_national_grid_case"),
            "read_national_grid_case": _verified_catalog_tool(catalog, "read_national_grid_case"),
        }

        staging_base = Path(workspace_root) / "receipts" / "national-case-staging"
        staging_base.mkdir(parents=True, exist_ok=True)
        os.chmod(staging_base, 0o700)
        task_id = f"case-{uuid4().hex[:16]}"
        run_root = staging_base / task_id
        domains_root = run_root / "domains"
        stage_dir = domains_root / "modeling"
        for directory in (run_root, domains_root, stage_dir):
            directory.mkdir(mode=0o700, exist_ok=False)
            os.chmod(directory, 0o700)

        attempt_id = f"attempt-{uuid4().hex[:12]}"
        authority = ENGINE_AUTHORITIES[engine]
        install_binding(stage_dir, task_id, attempt_id, authority=authority)

        async def _invoke(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            if tool_name not in tool_map:
                raise ModelArtifactError("gateway_case_tool_unavailable")
            call_args = dict(arguments)
            if tool_name == "get_national_grid_case" and "purpose" in call_args:
                tool_key = tool_map[tool_name]
                tool_spec = catalog["tools"][tool_key]
                schema_props = await _tool_input_schema_properties(access, tool_key, tool_spec, catalog)
                if schema_props and "purpose" not in schema_props:
                    call_args.pop("purpose", None)
            async with asyncio.timeout(max(EXCHANGE_SECONDS, 30)):
                reply = await client.call(tool_map[tool_name], call_args, catalog)
            if not isinstance(reply, Mapping) or reply.get("isError"):
                raise ModelArtifactError("model_artifact_transfer_failed")
            packet = reply.get("structuredContent")
            if not isinstance(packet, Mapping):
                raise ModelArtifactError("model_artifact_transfer_failed")
            return dict(packet)

        broker = GatewayModelArtifactBroker(_invoke)
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        grant = run_http(
            broker.stage_national_case(
                dict(case_query),
                stage_dir,
                task_id,
                attempt_id,
                engine=engine,
                allow_demo=False,
                expires_at=expires_at,
            )
        )
        # Keep workspace path strictly internal to the host broker->solver handoff.
        return {**grant, "_workspace_dir": str(stage_dir), "_task_id": task_id}

    return _broker


def build_local_authority_solver():
    """Build a local Authority solver bridge for pandapower and PyPSA."""

    def _solve(grant: Mapping[str, Any], engine: str) -> dict[str, Any]:
        workspace_raw = grant.get("_workspace_dir") or grant.get("workspace_dir")
        input_ref = _clean_text(grant.get("input_ref"))
        if not isinstance(workspace_raw, str) or not workspace_raw or not input_ref:
            return {
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "gap": "authority_input_invalid",
            }
        workspace_dir = Path(workspace_raw)

        if engine == "pandapower":
            try:
                from grid_simulator.operations import dispatch as gs_dispatch
                from grid_simulator.protocol import GridCapabilityRequest
            except ImportError:
                return {
                    "authority_ref": None,
                    "run_ref": None,
                    "solver_status": "failed",
                    "gap": "authority_solver_unavailable",
                }

            imp_req = GridCapabilityRequest(
                request_id=f"imp-{uuid4().hex[:12]}",
                capability="model.artifact.import",
                arguments={"input_ref": input_ref},
            )
            imp_resp = gs_dispatch(imp_req, workspace_dir)
            if not imp_resp.ok or not isinstance(imp_resp.result, Mapping):
                err = imp_resp.error
                return {
                    "authority_ref": "registered:grid-simulator",
                    "run_ref": imp_resp.request_id,
                    "solver_status": "failed",
                    "gap": err.code if err is not None else "model_import_rejected",
                    "diagnostic_ref": (err.artifact_refs[0] if err and err.artifact_refs else None),
                    "evidence_ref": (err.evidence_refs[0] if err and err.evidence_refs else None),
                }

            pf_req = GridCapabilityRequest(
                request_id=f"pf-{uuid4().hex[:12]}",
                capability="analysis.powerflow.ac.run",
                arguments={"context_ref": imp_resp.result["context_ref"]},
            )
            pf_resp = gs_dispatch(pf_req, workspace_dir)
            if pf_resp.ok and isinstance(pf_resp.result, Mapping) and pf_resp.result.get("converged") is True:
                evidence_refs = pf_resp.result.get("evidence_refs") or []
                metrics: dict[str, Any] = {}
                raw_loss = pf_resp.result.get("total_active_loss")
                loss_val = raw_loss.get("value") if isinstance(raw_loss, Mapping) else raw_loss
                if type(loss_val) in (int, float) and math.isfinite(loss_val):
                    metrics["total_active_loss_mw"] = float(loss_val)
                result_ref = _clean_text(pf_resp.result.get("result_ref"))
                if result_ref and re.fullmatch(r"result:sha256:[0-9a-f]{64}", result_ref):
                    for dataset, field, metric_key in (
                        ("result.res_line", "pl_mw", "internal_line_active_loss_mw"),
                        ("result.res_ext_grid", "p_mw", "reference_slack_power_mw"),
                    ):
                        agg_req = GridCapabilityRequest(
                            request_id=f"agg-{uuid4().hex[:12]}",
                            capability="result.aggregate",
                            arguments={
                                "result_ref": result_ref,
                                "dataset": dataset,
                                "metrics": [
                                    {"field": field, "operation": "sum", "alias": metric_key},
                                    {"field": field, "operation": "count", "alias": "row_count"},
                                ],
                            },
                        )
                        agg_resp = gs_dispatch(agg_req, workspace_dir)
                        if agg_resp.ok and isinstance(agg_resp.result, Mapping):
                            rows = agg_resp.result.get("rows")
                            if isinstance(rows, list) and rows and isinstance(rows[0], Mapping):
                                row = rows[0]
                                row_count = row.get("row_count")
                                val = row.get(metric_key)
                                if (
                                    (row_count is None or (type(row_count) is int and row_count > 0))
                                    and type(val) in (int, float)
                                    and math.isfinite(val)
                                ):
                                    metrics[metric_key] = float(val)
                if "measurement_deviation" in pf_resp.result and pf_resp.result["measurement_deviation"] is not None:
                    metrics["measurement_deviation"] = pf_resp.result["measurement_deviation"]
                return {
                    "authority_ref": "registered:grid-simulator",
                    "run_ref": pf_resp.result.get("result_ref"),
                    "solver_status": "converged",
                    "metrics": metrics,
                    "evidence_ref": evidence_refs[0] if evidence_refs else None,
                }

            err = pf_resp.error
            code = err.code if err is not None else "powerflow_failed"
            return {
                "authority_ref": "registered:grid-simulator",
                "run_ref": pf_resp.request_id,
                "solver_status": "not_converged" if code == "powerflow_non_converged" else "failed",
                "gap": code,
                "diagnostic_ref": (err.artifact_refs[0] if err and err.artifact_refs else None),
                "evidence_ref": (err.evidence_refs[0] if err and err.evidence_refs else None),
            }

        if engine == "pypsa":
            try:
                from pypsa_model_authority.operations import (
                    ModelCapabilityError as ModelOpError,
                    execute as pypsa_execute,
                )
                from pypsa_model_authority.power_operations import (
                    OperationError as PowerOpError,
                    execute_operation as pypsa_execute_operation,
                )
            except ImportError:
                return {
                    "authority_ref": None,
                    "run_ref": None,
                    "solver_status": "failed",
                    "gap": "authority_solver_unavailable",
                }

            run_id = _clean_text(grant.get("_task_id")) or workspace_dir.parent.parent.name
            ops_dir = workspace_dir.parent / "operations"
            ops_dir.mkdir(mode=0o700, exist_ok=True)
            os.chmod(ops_dir, 0o700)
            try:
                imported = pypsa_execute(
                    "model.artifact.import",
                    {"input_ref": input_ref},
                    workspace_dir,
                    run_id=run_id,
                )
                result = pypsa_execute_operation(
                    "operations.ac_powerflow",
                    {"model_ref": imported["model_ref"]},
                    ops_dir,
                    workspace_dir,
                    run_id=run_id,
                )
            except (ModelOpError, PowerOpError) as exc:
                code = getattr(exc, "code", None) or "pypsa_powerflow_failed"
                return {
                    "authority_ref": "registered:pypsa-model-authority",
                    "run_ref": run_id,
                    "solver_status": "not_converged" if code == "ac_not_converged" else "failed",
                    "gap": code,
                }

            if isinstance(result, Mapping) and result.get("converged") is True:
                evidence_refs = result.get("evidence_refs") or []
                summary_source: Mapping[str, Any] = result
                summary_keys = (
                    "bus_count",
                    "line_count",
                    "min_voltage_pu",
                    "max_voltage_pu",
                    "max_line_loading_mw",
                    "total_line_active_loss_mw",
                )
                if not any(k in summary_source for k in summary_keys) and _clean_text(result.get("result_ref")):
                    try:
                        from pypsa_model_authority.store import ModelStore

                        loaded = ModelStore(ops_dir, run_id=run_id).load(
                            str(result["result_ref"]), "result"
                        )
                        if isinstance(loaded, Mapping) and isinstance(loaded.get("details"), Mapping):
                            summary_source = loaded["details"]
                    except Exception:
                        pass
                metrics = {
                    key: summary_source[key]
                    for key in summary_keys
                    if key in summary_source and summary_source[key] is not None
                }
                return {
                    "authority_ref": "registered:pypsa-model-authority",
                    "run_ref": result.get("result_ref"),
                    "solver_status": "converged",
                    "metrics": metrics,
                    "evidence_ref": evidence_refs[0] if evidence_refs else None,
                }

            return {
                "authority_ref": "registered:pypsa-model-authority",
                "run_ref": run_id,
                "solver_status": "not_converged",
                "gap": "ac_not_converged",
            }

        return {
            "authority_ref": None,
            "run_ref": None,
            "solver_status": "failed",
            "gap": "engine_not_admitted",
        }

    return _solve


def execute_national_case_action(
    work_journal,
    binding,
    case_item,
    *,
    action,
    engine=None,
    broker=None,
    solver=None,
    section_reader=None,
    force_refresh: bool = False,
    expected_revision: int | None = None,
    admitted_engines: tuple[str, ...] = KNOWN_ENGINES,
    allow_demo: bool = False,
    require_real_power_flow_ready: bool = False,
) -> dict[str, Any]:
    """Execute or recall a Lean-admitted national grid case action with zero model wakes."""
    receipts = _read_journal_receipts(work_journal)

    raw_case_id = case_item.get("case_id") if isinstance(case_item, Mapping) else None
    raw_obs_time = case_item.get("observation_time") if isinstance(case_item, Mapping) else None
    clean_engine = _clean_text(engine, max_len=64) if engine is not None else None

    # GC1: Session gateway binding is mandatory before any policy or source call.
    valid_bind = _valid_binding(binding)
    if valid_bind is None:
        return _blocked_response(
            revision=_binding_revision(receipts),
            case_id=raw_case_id if isinstance(raw_case_id, str) else None,
            observation_time=raw_obs_time if isinstance(raw_obs_time, str) else None,
            action=action,
            engine=clean_engine,
            gap="gateway_unbound",
            next_offers=["bind_session_gateway"],
        )
    connection_id, instance_id = valid_bind
    current_rev = _binding_revision(receipts, valid_bind)

    # Validate case metadata & action shape.
    if not isinstance(case_item, Mapping) or not isinstance(action, str) or action not in ALL_ACTIONS:
        return _blocked_response(
            revision=current_rev,
            case_id=raw_case_id if isinstance(raw_case_id, str) else None,
            observation_time=raw_obs_time if isinstance(raw_obs_time, str) else None,
            action=action,
            engine=clean_engine,
            gap="case_metadata_invalid",
            next_offers=[],
        )

    case_id = _valid_case_id(case_item.get("case_id"))
    grid = _clean_text(case_item.get("grid"), max_len=160)
    kind = case_item.get("kind") or case_item.get("case_kind")
    observation_time = _valid_observation_time(case_item.get("observation_time"))
    demo_only = case_item.get("demo_only")
    power_flow_ready = case_item.get("power_flow_ready")
    real_power_flow_ready = case_item.get("real_power_flow_ready")
    raw_engines = case_item.get("engines", [])

    if (
        not case_id
        or not grid
        or kind not in CASE_KINDS
        or not observation_time
        or type(demo_only) is not bool
        or type(power_flow_ready) is not bool
        or type(real_power_flow_ready) is not bool
        or not isinstance(raw_engines, (list, tuple))
        or any(not isinstance(item, str) for item in raw_engines)
        or type(force_refresh) is not bool
        or type(allow_demo) is not bool
    ):
        return _blocked_response(
            revision=current_rev,
            case_id=case_id,
            observation_time=observation_time,
            action=action,
            engine=clean_engine,
            gap="case_metadata_invalid",
            next_offers=[],
        )

    engines_list = list(raw_engines)
    admitted_tuple = tuple(admitted_engines)
    effective_engine = clean_engine if action == "run_ac_powerflow" else None

    if action == "run_ac_powerflow":
        engine_declared = bool(effective_engine and effective_engine in engines_list)
        engine_admitted = bool(effective_engine and effective_engine in admitted_tuple)
    else:
        engine_declared = bool(engines_list)
        engine_admitted = any(item in admitted_tuple for item in engines_list)

    # GC2: Enforce Lean GridCasePolicy table FIRST.
    if require_real_power_flow_ready and not real_power_flow_ready:
        offers = _legal_offers_for_case(
            kind=kind,
            demo_only=demo_only,
            power_flow_ready=power_flow_ready,
            real_power_flow_ready=real_power_flow_ready,
            allow_demo=allow_demo,
            engines=engines_list,
            admitted_engines=admitted_tuple,
        )
        return _blocked_response(
            revision=current_rev,
            case_id=case_id,
            observation_time=observation_time,
            action=action,
            engine=effective_engine,
            gap="case_not_real_power_flow_ready",
            next_offers=offers,
        )

    if action not in EXECUTABLE_ACTIONS or not admit_case_action(
        True,
        kind,
        demo_only,
        power_flow_ready,
        real_power_flow_ready,
        allow_demo,
        engine_declared,
        engine_admitted,
        action,
    ):
        gap = _diagnose_policy_gap(
            kind=kind,
            demo_only=demo_only,
            power_flow_ready=power_flow_ready,
            real_power_flow_ready=real_power_flow_ready,
            allow_demo=allow_demo,
            engine=effective_engine,
            engine_declared=engine_declared,
            engine_admitted=engine_admitted,
            action=action,
        )
        offers = _legal_offers_for_case(
            kind=kind,
            demo_only=demo_only,
            power_flow_ready=power_flow_ready,
            real_power_flow_ready=real_power_flow_ready,
            allow_demo=allow_demo,
            engines=engines_list,
            admitted_engines=admitted_tuple,
        )
        return _blocked_response(
            revision=current_rev,
            case_id=case_id,
            observation_time=observation_time,
            action=action,
            engine=effective_engine,
            gap=gap,
            next_offers=offers,
        )

    # GC3: Reject stale revision before any recall mutation or refresh execution.
    if expected_revision is not None:
        if type(expected_revision) is not int or expected_revision < 0:
            return _blocked_response(
                revision=current_rev,
                case_id=case_id,
                observation_time=observation_time,
                action=action,
                engine=effective_engine,
                gap="expected_revision_invalid",
                next_offers=["reload_current_case_state"],
            )
        if expected_revision < current_rev:
            return _stale_response(
                current_revision=current_rev,
                expected_revision=expected_revision,
                case_id=case_id,
                observation_time=observation_time,
                action=action,
                engine=effective_engine,
            )

    can_claim_full = (
        action == "run_ac_powerflow"
        and admit_case_action(
            True,
            kind,
            demo_only,
            power_flow_ready,
            real_power_flow_ready,
            allow_demo,
            engine_declared,
            engine_admitted,
            "claim_full_operating_case",
        )
    )
    can_open_topo = admit_case_action(
        True,
        kind,
        demo_only,
        power_flow_ready,
        real_power_flow_ready,
        allow_demo,
        engine_declared,
        engine_admitted,
        "open_topology",
    )

    # Reference.lean recall: reuse the latest verified receipt for this exact key.
    target_key = _receipt_key(
        connection_id, instance_id, case_id, grid, kind, observation_time, action, effective_engine
    )
    if not force_refresh:
        for prior in reversed(receipts):
            prior_binding = _valid_binding(prior.get("binding"))
            if prior_binding is None:
                continue
            prior_key = _receipt_key(
                prior_binding[0],
                prior_binding[1],
                str(prior.get("case_id") or ""),
                str(prior.get("grid") or ""),
                str(prior.get("kind") or ""),
                str(prior.get("observation_time") or ""),
                str(prior.get("action") or ""),
                prior.get("engine"),
            )
            if prior_key == target_key and _is_verified_deliverable(prior, action):
                recall_plan = {
                    "schema": READ_PLAN_SCHEMA,
                    "mode": "recall",
                    "action": action,
                    "model_wakes": 0,
                    "steps": [
                        {
                            "step": "lookup_verified_receipt",
                            "required": True,
                            "case_id": case_id,
                            "observation_time": observation_time,
                            "action": action,
                            "engine": effective_engine,
                        }
                    ],
                }
                prior_rev = prior.get("revision") if type(prior.get("revision")) is int else current_rev
                return _projection_from_receipt(
                    prior,
                    mode="recall",
                    revision=max(current_rev, prior_rev),
                    can_claim_full=can_claim_full,
                    read_plan=recall_plan,
                    recalled_from_revision=prior_rev,
                )

    # Refresh execution with deterministic read_plan and zero model wakes.
    base_rev = current_rev
    next_rev = base_rev + 1
    bound_record = {"connection_id": connection_id, "instance_id": instance_id}
    case_query: dict[str, Any] = {
        "grid": grid,
        "case_kind": kind,
        "history_at": observation_time,
        "expected_case_id": case_id,
    }
    if kind == "station_equivalent":
        case_query["purpose"] = "open"

    def _commit_and_project(receipt: dict[str, Any], *, read_plan: dict[str, Any], claim_full: bool) -> dict[str, Any]:
        try:
            _append_journal_receipt(
                work_journal,
                receipt,
                expected_base_revision=base_rev,
                binding_key=valid_bind,
            )
        except StaleRevisionError as exc:
            return _stale_response(
                current_revision=exc.current_revision,
                expected_revision=expected_revision if expected_revision is not None else base_rev,
                case_id=case_id,
                observation_time=observation_time,
                action=action,
                engine=effective_engine,
                gap="concurrent_revision_conflict",
            )
        return _projection_from_receipt(
            receipt,
            mode="refresh",
            revision=next_rev,
            can_claim_full=claim_full,
            read_plan=read_plan,
        )

    if action == "run_ac_powerflow":
        read_plan = {
            "schema": READ_PLAN_SCHEMA,
            "mode": "refresh",
            "action": action,
            "model_wakes": 0,
            "steps": [
                {
                    "step": "stage_national_case",
                    "required": True,
                    "case_id": case_id,
                    "grid": grid,
                    "case_kind": kind,
                    "observation_time": observation_time,
                    "engine": effective_engine,
                },
                {
                    "step": "authority_ac_powerflow",
                    "required": True,
                    "target_authority": ENGINE_AUTHORITIES.get(effective_engine or "", "registered:authority"),
                    "engine": effective_engine,
                },
            ],
        }
        failure_offers = ["inspect_topology", "review_diagnostics"] if can_open_topo else ["review_diagnostics"]

        if not callable(broker) or not callable(solver):
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "limited",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "input_ref": None,
                "artifact_ref": None,
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "diagnostic_ref": None,
                "evidence_ref": None,
                "gap": "authority_solver_unavailable",
                "next_offers": failure_offers,
                "model_wakes": 0,
                "verified": False,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

        try:
            grant = broker(case_query, effective_engine)
            if not isinstance(grant, Mapping) or (
                not _clean_text(grant.get("input_ref")) and not _clean_text(grant.get("artifact_ref"))
            ):
                raise ValueError("invalid_grant")
        except Exception:
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "limited",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "input_ref": None,
                "artifact_ref": None,
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "diagnostic_ref": None,
                "evidence_ref": None,
                "gap": "artifact_staging_failed",
                "next_offers": failure_offers,
                "model_wakes": 0,
                "verified": False,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

        input_ref = _clean_text(grant.get("input_ref"))
        artifact_ref = _clean_text(grant.get("artifact_ref"))
        grant_case_id = grant.get("case_id")
        model_revision = _safe_identity_ref(grant.get("model_revision"))
        selection_ref = _safe_identity_ref(grant.get("selection_ref")) or _safe_identity_ref(
            case_item.get("selection_ref")
        )
        source_snapshot_ref = _safe_identity_ref(grant.get("source_snapshot_ref")) or _safe_identity_ref(
            case_item.get("source_snapshot_ref")
        )
        scenario_revision = _safe_identity_ref(grant.get("scenario_revision"))
        raw_baseline_review = (
            grant.get("baseline_review")
            if isinstance(grant.get("baseline_review"), Mapping)
            else grant.get("review")
        )
        baseline_review = _sanitize_metrics(raw_baseline_review) or None

        if grant_case_id is not None and grant_case_id != case_id:
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "limited",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "input_ref": None,
                "artifact_ref": None,
                "model_revision": None,
                "selection_ref": selection_ref,
                "source_snapshot_ref": source_snapshot_ref,
                "scenario_revision": None,
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "diagnostic_ref": None,
                "evidence_ref": None,
                "gap": "case_id_mismatch",
                "next_offers": failure_offers,
                "model_wakes": 0,
                "verified": False,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

        try:
            solve_out = solver(dict(grant), effective_engine)
            if not isinstance(solve_out, Mapping):
                raise ValueError("invalid_solve_result")
        except Exception:
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "limited",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "input_ref": input_ref,
                "artifact_ref": artifact_ref,
                "model_revision": model_revision,
                "selection_ref": selection_ref,
                "source_snapshot_ref": source_snapshot_ref,
                "scenario_revision": scenario_revision,
                "baseline_review": baseline_review,
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "diagnostic_ref": None,
                "evidence_ref": None,
                "gap": "authority_solve_failed",
                "next_offers": failure_offers,
                "model_wakes": 0,
                "verified": False,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

        authority_ref = _clean_text(solve_out.get("authority_ref"))
        run_ref = _clean_text(solve_out.get("run_ref"))
        raw_status = solve_out.get("solver_status")
        diagnostic_ref = _clean_text(solve_out.get("diagnostic_ref"))
        evidence_ref = _clean_text(solve_out.get("evidence_ref"))

        authority_ok = _authority_matches_engine(authority_ref, effective_engine)
        grant_quality = grant.get("quality") if isinstance(grant.get("quality"), Mapping) else {}
        case_quality = case_item.get("quality") if isinstance(case_item.get("quality"), Mapping) else {}
        raw_inj = grant_quality.get(
            "injection_verified",
            case_item.get("injection_verified", case_quality.get("injection_verified")),
        )
        raw_therm = grant_quality.get(
            "thermal_rating_verified",
            case_item.get("thermal_rating_verified", case_quality.get("thermal_rating_verified")),
        )
        injection_verified = raw_inj if type(raw_inj) is bool else None
        thermal_rating_verified = raw_therm if type(raw_therm) is bool else None
        overload_claim_allowed = admit_feature_case_linkage(
            True,
            True,
            demo_only,
            power_flow_ready,
            real_power_flow_ready,
            thermal_rating_verified is True,
            "claim_overload",
        )
        if raw_status == "converged" and artifact_ref and authority_ref and authority_ok and run_ref:
            delivered_offers = ["inspect_results", "open_topology"] if can_open_topo else ["inspect_results"]
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "delivered",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "input_ref": input_ref,
                "artifact_ref": artifact_ref,
                "model_revision": model_revision,
                "selection_ref": selection_ref,
                "source_snapshot_ref": source_snapshot_ref,
                "scenario_revision": scenario_revision,
                "baseline_review": baseline_review,
                "authority_ref": authority_ref,
                "run_ref": run_ref,
                "solver_status": "converged",
                "converged": True,
                "overlay_allowed": True,
                "claim_full_operating_case": can_claim_full,
                "overload_claim_allowed": overload_claim_allowed,
                **({"injection_verified": injection_verified} if injection_verified is not None else {}),
                **({"thermal_rating_verified": thermal_rating_verified} if thermal_rating_verified is not None else {}),
                "metrics": _sanitize_metrics(solve_out.get("metrics")),
                "diagnostic_ref": diagnostic_ref,
                "evidence_ref": evidence_ref,
                "gap": None,
                "next_offers": delivered_offers,
                "model_wakes": 0,
                "verified": True,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=can_claim_full)

        # GC5: Non-converged, missing artifact_ref, or engine-mismatched authority -> limited delivery.
        if raw_status == "converged" and not artifact_ref:
            normalized_status = "failed"
            gap = "missing_artifact_ref"
        elif raw_status == "converged" and authority_ref and not authority_ok:
            normalized_status = "failed"
            gap = "authority_engine_mismatch"
        else:
            normalized_status = "not_converged" if raw_status == "not_converged" else "failed"
            gap = _clean_text(solve_out.get("gap")) or (
                "powerflow_not_converged" if normalized_status == "not_converged" else "authority_solve_failed"
            )
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "status": "limited",
            "revision": next_rev,
            "binding": bound_record,
            "case_id": case_id,
            "grid": grid,
            "kind": kind,
            "observation_time": observation_time,
            "action": action,
            "engine": effective_engine,
            "input_ref": input_ref,
            "artifact_ref": artifact_ref,
            "model_revision": model_revision,
            "selection_ref": selection_ref,
            "source_snapshot_ref": source_snapshot_ref,
            "scenario_revision": scenario_revision,
            "baseline_review": baseline_review,
            "authority_ref": authority_ref if authority_ok else None,
            "run_ref": run_ref,
            "solver_status": normalized_status,
            "converged": False,
            "overlay_allowed": False,
            "claim_full_operating_case": False,
            "metrics": {},
            "diagnostic_ref": diagnostic_ref,
            "evidence_ref": evidence_ref,
            "gap": gap,
            "next_offers": failure_offers,
            "model_wakes": 0,
            "verified": False,
        }
        return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

    if action == "run_section_recalc":
        read_plan = {
            "schema": READ_PLAN_SCHEMA,
            "mode": "refresh",
            "action": action,
            "model_wakes": 0,
            "steps": [
                {
                    "step": "read_section_members",
                    "required": True,
                    "case_id": case_id,
                    "grid": grid,
                    "case_kind": kind,
                    "observation_time": observation_time,
                },
                {
                    "step": "recalculate_section_case",
                    "required": True,
                },
            ],
        }
        try:
            if not callable(section_reader):
                raise ModelArtifactError("section_source_unavailable")
            packet = section_reader(case_query)
            if not isinstance(packet, Mapping):
                raise ModelArtifactError("model_artifact_invalid")
            recalc = recalculate_section_case(dict(packet))
        except (ModelArtifactError, ValueError, RuntimeError, OSError, TimeoutError) as exc:
            gap = str(exc) if isinstance(exc, ModelArtifactError) and _clean_text(str(exc)) else "section_recalc_failed"
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "status": "limited",
                "revision": next_rev,
                "binding": bound_record,
                "case_id": case_id,
                "grid": grid,
                "kind": kind,
                "observation_time": observation_time,
                "action": action,
                "engine": None,
                "input_ref": None,
                "artifact_ref": None,
                "authority_ref": None,
                "run_ref": None,
                "solver_status": "failed",
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "diagnostic_ref": None,
                "evidence_ref": None,
                "gap": gap,
                "next_offers": ["review_diagnostics"],
                "model_wakes": 0,
                "verified": False,
            }
            return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

        # Host-bound authority identity; never trust caller/packet-supplied authority/run refs.
        packet_digest = _sha256(
            {
                "binding": bound_record,
                "case_id": case_id,
                "observation_time": observation_time,
                "recalc": recalc,
            }
        )
        authority_ref = "registered:data-gateway-section-recalc"
        run_ref = f"section-recalc:sha256:{packet_digest[:24]}:r{next_rev}"
        evidence_ref = f"section-packet:sha256:{packet_digest}"
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "status": "delivered",
            "revision": next_rev,
            "binding": bound_record,
            "case_id": case_id,
            "grid": grid,
            "kind": kind,
            "observation_time": observation_time,
            "action": action,
            "engine": None,
            "input_ref": None,
            "artifact_ref": None,
            "authority_ref": authority_ref,
            "run_ref": run_ref,
            "solver_status": "recalculated",
            "converged": False,
            "overlay_allowed": False,
            "claim_full_operating_case": False,
            "metrics": {
                "reported_mw": recalc["reported_mw"],
                "computed_sum_mw": recalc["computed_sum_mw"],
                "delta_mw": recalc["delta_mw"],
                "member_count": recalc["member_count"],
            },
            "section_recalc": recalc,
            "diagnostic_ref": None,
            "evidence_ref": evidence_ref,
            "gap": None,
            "next_offers": ["review_section_members"],
            "model_wakes": 0,
            "verified": True,
        }
        return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)

    # action == "open_topology"
    model_ref = _clean_text(case_item.get("model_ref"))
    read_plan = {
        "schema": READ_PLAN_SCHEMA,
        "mode": "refresh",
        "action": action,
        "model_wakes": 0,
        "steps": [
            {
                "step": "open_topology_view",
                "required": True,
                "case_id": case_id,
                "grid": grid,
                "case_kind": kind,
                "observation_time": observation_time,
                "model_ref": model_ref,
            }
        ],
    }
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "status": "delivered",
        "revision": next_rev,
        "binding": bound_record,
        "case_id": case_id,
        "grid": grid,
        "kind": kind,
        "observation_time": observation_time,
        "action": action,
        "engine": None,
        "input_ref": None,
        "artifact_ref": None,
        "model_revision": _safe_identity_ref(case_item.get("model_revision")),
        "selection_ref": _safe_identity_ref(case_item.get("selection_ref")),
        "source_snapshot_ref": _safe_identity_ref(case_item.get("source_snapshot_ref")),
        "scenario_revision": _safe_identity_ref(case_item.get("scenario_revision")),
        "authority_ref": "gateway:topology-view",
        "run_ref": f"topology-open:{case_id[:12]}:r{next_rev}",
        "solver_status": "opened",
        "converged": False,
        "overlay_allowed": False,
        "claim_full_operating_case": False,
        "metrics": {},
        "model_ref": model_ref,
        "diagnostic_ref": None,
        "evidence_ref": None,
        "gap": None,
        "next_offers": ["inspect_topology"],
        "model_wakes": 0,
        "verified": True,
    }
    return _commit_and_project(receipt, read_plan=read_plan, claim_full=False)


def recover_national_case_receipts(work_journal, binding) -> dict[str, Any]:
    """Deterministically recover the latest verified receipts per case/time/action/engine."""
    valid_bind = _valid_binding(binding)
    if valid_bind is None:
        return {
            "schema": RECOVERY_SCHEMA,
            "status": "blocked",
            "gap": "gateway_unbound",
            "revision": 0,
            "receipts": {},
            "diagnostics": [],
            "count": 0,
            "model_wakes": 0,
        }
    connection_id, instance_id = valid_bind
    all_receipts = _read_journal_receipts(work_journal)
    current_rev = _binding_revision(all_receipts, valid_bind)

    recovered: dict[str, dict[str, Any]] = {}
    diagnostics: list[dict[str, Any]] = []
    for entry in all_receipts:
        entry_bind = _valid_binding(entry.get("binding"))
        if entry_bind != (connection_id, instance_id):
            continue
        case_id = entry.get("case_id")
        observation_time = entry.get("observation_time")
        action = entry.get("action")
        engine = entry.get("engine")
        if not isinstance(case_id, str) or not isinstance(observation_time, str) or not isinstance(action, str):
            continue
        if _is_verified_deliverable(entry, action):
            slot = f"{case_id}|{observation_time}|{action}|{engine or ''}"
            existing = recovered.get(slot)
            entry_rev = entry.get("revision") if type(entry.get("revision")) is int else 0
            existing_rev = existing.get("revision") if existing and type(existing.get("revision")) is int else -1
            if entry_rev >= existing_rev:
                recovered[slot] = deepcopy(entry)
        elif entry.get("status") == "limited":
            diagnostics.append(deepcopy(entry))

    return {
        "schema": RECOVERY_SCHEMA,
        "status": "recovered",
        "binding": {"connection_id": connection_id, "instance_id": instance_id},
        "revision": current_rev,
        "receipts": recovered,
        "diagnostics": diagnostics,
        "count": len(recovered),
        "model_wakes": 0,
    }
