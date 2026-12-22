"""Zero-wake deterministic national grid case execution and Authority projection.

Enforces the Lean-verified GridCasePolicy table before any gateway transfer or
authority invocation, tracks monotonic revisions across a WorkJournal or receipt
ledger, reuses verified receipts on recall (Reference.lean semantics), and fails
closed with explicit diagnostic gaps on non-convergence or missing authority.
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from time import time_ns
from typing import Any

from .gateway_model_artifact import (
    ENGINE_AUTHORITIES,
    ModelArtifactError,
    recalculate_section_case,
)
from .grid_case_catalog import ALL_ACTIONS, CASE_KINDS, KNOWN_ENGINES
from .grid_case_policy_generated import admit_case_action

EXECUTION_SCHEMA = "capstone-grid-case-execution/1"
READ_PLAN_SCHEMA = "capstone-grid-case-read-plan/1"
RECOVERY_SCHEMA = "capstone-grid-case-recovery/1"
RECEIPT_SCHEMA = "capstone-grid-case-receipt/1"
EXECUTABLE_ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc")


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


def _valid_binding(binding: Any) -> tuple[str, str] | None:
    if not isinstance(binding, Mapping):
        return None
    connection_id = _clean_text(binding.get("connection_id"))
    instance_id = _clean_text(binding.get("instance_id"))
    if not connection_id or not instance_id:
        return None
    return connection_id, instance_id


def _sanitize_metrics(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key or len(key) > 128:
            continue
        if type(value) in (int, float):
            if math.isfinite(value):
                cleaned[key] = value
        elif isinstance(value, (str, bool)) or value is None:
            cleaned[key] = value
    return cleaned


class NationalCaseReceiptJournal:
    """SQLite append-only receipt journal for zero-wake national grid case executions."""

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

    def list_receipts(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='national_case_receipts'"
            ).fetchone()
            if not table:
                return []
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

    def append_receipt(self, receipt: Mapping[str, Any]) -> int:
        if self.read_only:
            raise PermissionError("national_case_receipt_journal_read_only")
        payload = deepcopy(dict(receipt))
        payload.setdefault("recorded_at_ns", time_ns())
        encoded = _encode(payload)
        checksum = hashlib.sha256(encoded).hexdigest()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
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


def _append_journal_receipt(work_journal: Any, receipt: Mapping[str, Any]) -> None:
    record = deepcopy(dict(receipt))
    record["schema"] = RECEIPT_SCHEMA
    if isinstance(work_journal, list):
        work_journal.append(record)
        return
    if hasattr(work_journal, "append_receipt") and callable(work_journal.append_receipt):
        work_journal.append_receipt(record)
        return
    if hasattr(work_journal, "path") and hasattr(work_journal, "stream"):
        store = NationalCaseReceiptJournal(
            Path(work_journal.path),
            str(work_journal.stream),
            read_only=bool(getattr(work_journal, "read_only", False)),
        )
        store.append_receipt(record)
        return
    raise TypeError("unsupported_work_journal")


def _current_revision(receipts: list[dict[str, Any]]) -> int:
    rev = 0
    for item in receipts:
        candidate = item.get("revision")
        if type(candidate) is int and candidate > rev:
            rev = candidate
    return rev


def _receipt_key(
    connection_id: str,
    instance_id: str,
    case_id: str,
    observation_time: str,
    action: str,
    engine: str | None,
) -> tuple[str, str, str, str, str, str | None]:
    return (connection_id, instance_id, case_id, observation_time, action, engine)


def _is_verified_deliverable(receipt: Mapping[str, Any], action: str) -> bool:
    if receipt.get("status") != "delivered" or receipt.get("verified") is not True:
        return False
    if action == "run_ac_powerflow":
        return (
            receipt.get("solver_status") == "converged"
            and bool(_clean_text(receipt.get("authority_ref")))
            and bool(_clean_text(receipt.get("run_ref")))
        )
    if action == "run_section_recalc":
        return (
            receipt.get("solver_status") == "recalculated"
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
        if kind not in ("branch", "full"):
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


def _projection_from_receipt(
    receipt: Mapping[str, Any],
    *,
    mode: str,
    revision: int,
    can_claim_full: bool,
    read_plan: dict[str, Any],
    recalled_from_revision: int | None = None,
) -> dict[str, Any]:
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
        "authority_ref": receipt.get("authority_ref"),
        "run_ref": receipt.get("run_ref"),
        "solver_status": receipt.get("solver_status"),
        "converged": bool(receipt.get("converged", False)),
        "overlay_allowed": bool(receipt.get("overlay_allowed", False)),
        "claim_full_operating_case": bool(can_claim_full) if receipt["status"] == "delivered" else False,
        "metrics": deepcopy(receipt.get("metrics") or {}),
        "diagnostic_ref": receipt.get("diagnostic_ref"),
        "evidence_ref": receipt.get("evidence_ref"),
        "gap": receipt.get("gap"),
        "next_offers": list(receipt.get("next_offers") or []),
        "read_plan": read_plan,
        "model_wakes": 0,
    }
    if "section_recalc" in receipt and receipt["section_recalc"] is not None:
        out["section_recalc"] = deepcopy(receipt["section_recalc"])
    if "model_ref" in receipt and receipt["model_ref"] is not None:
        out["model_ref"] = receipt["model_ref"]
    if recalled_from_revision is not None:
        out["recalled_from_revision"] = recalled_from_revision
    return out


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
) -> dict[str, Any]:
    """Execute or recall a Lean-admitted national grid case action with zero model wakes."""
    receipts = _read_journal_receipts(work_journal)
    current_rev = _current_revision(receipts)

    raw_case_id = case_item.get("case_id") if isinstance(case_item, Mapping) else None
    raw_obs_time = case_item.get("observation_time") if isinstance(case_item, Mapping) else None
    clean_engine = _clean_text(engine, max_len=64) if engine is not None else None

    # GC1: Session gateway binding is mandatory before any policy or source call.
    valid_bind = _valid_binding(binding)
    if valid_bind is None:
        return _blocked_response(
            revision=current_rev,
            case_id=raw_case_id if isinstance(raw_case_id, str) else None,
            observation_time=raw_obs_time if isinstance(raw_obs_time, str) else None,
            action=action,
            engine=clean_engine,
            gap="gateway_unbound",
            next_offers=["bind_session_gateway"],
        )
    connection_id, instance_id = valid_bind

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

    case_id = _clean_text(case_item.get("case_id"), max_len=128)
    grid = _clean_text(case_item.get("grid"), max_len=160)
    kind = case_item.get("kind") or case_item.get("case_kind")
    observation_time = _clean_text(case_item.get("observation_time"), max_len=64)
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
            return {
                "schema": EXECUTION_SCHEMA,
                "status": "stale_ignored",
                "mode": "stale_ignored",
                "revision": current_rev,
                "expected_revision": expected_revision,
                "case_id": case_id,
                "observation_time": observation_time,
                "action": action,
                "engine": effective_engine,
                "authority_ref": None,
                "run_ref": None,
                "artifact_ref": None,
                "solver_status": None,
                "converged": False,
                "overlay_allowed": False,
                "claim_full_operating_case": False,
                "metrics": {},
                "gap": "stale_revision_rejected",
                "next_offers": ["reload_current_case_state"],
                "model_wakes": 0,
            }

    can_claim_full = admit_case_action(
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
        connection_id, instance_id, case_id, observation_time, action, effective_engine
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
    next_rev = current_rev + 1
    bound_record = {"connection_id": connection_id, "instance_id": instance_id}
    case_query = {
        "grid": grid,
        "case_kind": kind,
        "history_at": observation_time,
        "expected_case_id": case_id,
    }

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
            _append_journal_receipt(work_journal, receipt)
            return _projection_from_receipt(
                receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
            )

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
            _append_journal_receipt(work_journal, receipt)
            return _projection_from_receipt(
                receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
            )

        input_ref = _clean_text(grant.get("input_ref"))
        artifact_ref = _clean_text(grant.get("artifact_ref"))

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
            _append_journal_receipt(work_journal, receipt)
            return _projection_from_receipt(
                receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
            )

        authority_ref = _clean_text(solve_out.get("authority_ref"))
        run_ref = _clean_text(solve_out.get("run_ref"))
        raw_status = solve_out.get("solver_status")
        diagnostic_ref = _clean_text(solve_out.get("diagnostic_ref"))
        evidence_ref = _clean_text(solve_out.get("evidence_ref"))

        if raw_status == "converged" and authority_ref and run_ref:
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
                "authority_ref": authority_ref,
                "run_ref": run_ref,
                "solver_status": "converged",
                "converged": True,
                "overlay_allowed": True,
                "claim_full_operating_case": can_claim_full,
                "metrics": _sanitize_metrics(solve_out.get("metrics")),
                "diagnostic_ref": diagnostic_ref,
                "evidence_ref": evidence_ref,
                "gap": None,
                "next_offers": delivered_offers,
                "model_wakes": 0,
                "verified": True,
            }
            _append_journal_receipt(work_journal, receipt)
            return _projection_from_receipt(
                receipt, mode="refresh", revision=next_rev, can_claim_full=can_claim_full, read_plan=read_plan
            )

        # GC5: Non-converged or incomplete authority response -> limited delivery, never overlay/converged.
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
            "authority_ref": authority_ref,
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
        _append_journal_receipt(work_journal, receipt)
        return _projection_from_receipt(
            receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
        )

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
            if callable(section_reader):
                packet = section_reader(case_query)
            elif isinstance(case_item.get("members"), list) and "reported" in case_item:
                packet = {"reported": case_item["reported"], "members": case_item["members"]}
            else:
                raise ModelArtifactError("section_reader_unavailable")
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
            _append_journal_receipt(work_journal, receipt)
            return _projection_from_receipt(
                receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
            )

        authority_ref = _clean_text(packet.get("authority_ref")) or "deterministic:section-recalc"
        run_ref = _clean_text(packet.get("run_ref")) or f"section-recalc:{case_id[:12]}:r{next_rev}"
        artifact_ref = _clean_text(packet.get("artifact_ref"))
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
            "artifact_ref": artifact_ref,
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
            "evidence_ref": _clean_text(packet.get("evidence_ref")),
            "gap": None,
            "next_offers": ["review_section_members"],
            "model_wakes": 0,
            "verified": True,
        }
        _append_journal_receipt(work_journal, receipt)
        return _projection_from_receipt(
            receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
        )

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
    _append_journal_receipt(work_journal, receipt)
    return _projection_from_receipt(
        receipt, mode="refresh", revision=next_rev, can_claim_full=False, read_plan=read_plan
    )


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
    current_rev = _current_revision(all_receipts)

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
