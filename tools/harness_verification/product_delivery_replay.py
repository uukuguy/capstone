"""Project TLC ProductDelivery counterexamples onto runtime defenses and trace checks.

Verifies that every single-fault TLC counterexample (PD1-PD6, 7 faults) is
blocked by capstone_agent.product_delivery_policy, real runtime entry points
(resolve_workspace_product_roles, InMemoryThreadService.append_runtime_event /
_admit_or_dedupe_native_artifact, attach_product_lineage,
evaluate_table_delivery_gate), and detected by
trace_check.check_product_delivery_events.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
from typing import Any

from capstone_agent.native_product_roles import (
    resolve_workspace_product_roles,
    verify_input_binding,
    verify_multi_slot_delivery,
)
from capstone_agent.product_delivery_gate import (
    MISSING_PRIMARY_TABLE_CODE,
    evaluate_table_delivery_gate,
)
from capstone_agent.product_delivery_policy import (
    admit_input_binding,
    admit_publish_role,
    admit_seal_event,
    select_unique_primary_index,
    settle_multi_slot_delivery,
    settle_table_delivery,
)
from capstone_agent.thread_products import attach_product_lineage
from capstone_agent.thread_protocol import ThreadSnapshot
from capstone_agent.thread_service import (
    InMemoryThreadService,
    _admit_or_dedupe_native_artifact,
)
from trace_check import check_product_delivery_events

EXPECTED_OUTCOMES = {
    "scratch_leak": "rejected scratch artifact",
    "multi_primary": "demoted second primary to support",
    "premature_primary": "stripped running primary role",
    "duplicate_seal": "ignored duplicate terminal seal",
    "dual_current": "rejected dual current version",
    "missing_table_complete": "forced limited on missing table",
    "unverified_reuse_complete": "forced limited on unverified reuse",
    "stale_input_revision": "blocked stale input revision",
    "duplicate_receipt_padding": "blocked duplicate receipt padding",
}


def _artifact_event(
    *,
    seq: int,
    attempt_id: str,
    artifact_id: str,
    file_name: str,
    sha256: str,
    source_status: str,
    presentation_role: str | None,
    size_bytes: int = 2048,
    lineage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    artifact: dict[str, Any] = {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": "thread_replay",
        "attempt_id": attempt_id,
        "work_id": "work_replay",
        "artifact_id": artifact_id,
        "file_name": file_name,
        "source_status": source_status,
        "sha256": sha256,
        "size_bytes": size_bytes,
    }
    if presentation_role is not None:
        artifact["presentation_role"] = presentation_role
    if lineage is not None:
        artifact["lineage"] = lineage
    return {
        "event_seq": seq,
        "event_type": "native_artifact_published",
        "visibility": "public",
        "attempt_id": attempt_id,
        "payload": {"artifact": artifact},
    }


def _running_claim_service(
    thread_id: str = "thr_replay_pd",
    *,
    run_id: str = "run_replay_1",
    command_id: str = "cmd_replay_1",
) -> tuple[InMemoryThreadService, Any]:
    snapshot = ThreadSnapshot.from_document(
        {
            "schema": "capstone-thread-snapshot/1",
            "thread_id": thread_id,
            "run": {"run_id": run_id, "state": "open"},
            "active_model_context": {
                "id": "ctx_replay_1",
                "model_id": "ieee39",
                "model_revision": "1",
                "implementation_family": "pandapower",
                "selection_revision": "sel_1",
            },
            "active_grid_page_id": "page_ieee39",
            "current_attempt": None,
            "last_event_seq": 0,
            "base_event_seq": 0,
        }
    )
    service = InMemoryThreadService(snapshot)
    receipt = service.submit_command(
        {
            "schema": "capstone-command/1",
            "command_id": command_id,
            "idempotency_key": f"idem_{command_id}",
            "thread_id": thread_id,
            "run_id": run_id,
            "kind": "send_ordinary",
            "expected_event_seq": 0,
            "payload": {"text": "Replay turn"},
        }
    )
    assert receipt.status == "accepted", receipt
    claim = service.claim_attempt("replay-worker", 60)
    assert claim is not None
    return service, claim


def _service_artifact_payload(
    claim: Any,
    *,
    artifact_id: str,
    file_name: str,
    sha256: str,
    source_status: str,
    presentation_role: str | None = None,
    size_bytes: int = 2048,
) -> dict[str, Any]:
    artifact: dict[str, Any] = {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": claim.thread_id,
        "attempt_id": claim.attempt.attempt_id,
        "work_id": "work_replay",
        "artifact_id": artifact_id,
        "file_name": file_name,
        "source_status": source_status,
        "sha256": sha256,
        "size_bytes": size_bytes,
    }
    if presentation_role is not None:
        artifact["presentation_role"] = presentation_role
    return {"artifact": artifact}


def _completed_event(
    *,
    seq: int,
    attempt_id: str,
    delivery_status: str = "completed",
    reuse_verified_product: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "answer": "Replay turn settled.",
        "delivery_status": delivery_status,
    }
    if reuse_verified_product is not None:
        payload["reuse_verified_product"] = reuse_verified_product
    return {
        "event_seq": seq,
        "event_type": "attempt_completed",
        "visibility": "public",
        "attempt_id": attempt_id,
        "payload": payload,
    }


def replay_product_delivery(fault: str, states: list[dict[str, Any]]) -> str:
    if len(states) < 2:
        raise AssertionError(
            f"Expected non-trivial TLC counterexample for {fault}, got {len(states)} states"
        )

    events: list[dict[str, Any]] = []
    requires_table_attempts: set[str] = set()
    seq = 0
    prior_primary_id: str | None = None

    def next_seq() -> int:
        nonlocal seq
        seq += 1
        return seq

    for previous, state in zip(states, states[1:]):
        attempt_id = f"attempt_{state['turn']}"
        if state["requiresTable"]:
            requires_table_attempts.add(attempt_id)

        # 1. Crash / Recover transitions (ledger state preserved)
        if previous["online"] and not state["online"]:
            continue
        if not previous["online"] and state["online"]:
            continue

        # 2. NextTurn transition
        if state["turn"] > previous["turn"]:
            continue

        # 3. CaptureRunning transition
        if not previous["captured"] and state["captured"]:
            if state.get("staleInputAdmitted"):
                assert admit_input_binding(False, True) == "reject"
                assert admit_input_binding(True, False) == "reject"
                assert admit_input_binding(True, True) == "allow"
                assert not verify_input_binding(
                    expected_version=2,
                    actual_version=1,
                    expected_sha256="e" * 64,
                    actual_sha256="e" * 64,
                )
                assert not verify_input_binding(
                    expected_version=2,
                    actual_version=2,
                    expected_sha256="e" * 64,
                    actual_sha256="1" * 64,
                )
                assert verify_input_binding(
                    expected_version=2,
                    actual_version=2,
                    expected_sha256="e" * 64,
                    actual_sha256="e" * 64,
                )
                return "blocked stale input revision"
            if state["runningPrimaryCount"] > 0:
                assert admit_publish_role(True, False, "running", "primary", False) == "none"
                assert admit_publish_role(False, False, "running", "primary", False) == "none"
                resolved_running = resolve_workspace_product_roles(
                    [{"path": "station_ranking.csv", "size_bytes": 2048}],
                    {"station_ranking.csv": "primary"},
                    source_status="running",
                    requires_table_delivery=True,
                    manifest_present=True,
                )
                assert resolved_running == {"station_ranking.csv": None}, resolved_running

                service, claim = _running_claim_service(command_id="cmd_pd3_running")
                running_payload = _service_artifact_payload(
                    claim,
                    artifact_id=f"art_running_{state['turn']}",
                    file_name="station_ranking.csv",
                    sha256="a" * 64,
                    source_status="running",
                    presentation_role="primary",
                )
                admitted_direct, previous_direct = _admit_or_dedupe_native_artifact(
                    [], running_payload, attempt_id=claim.attempt.attempt_id
                )
                assert previous_direct is None and admitted_direct is not None
                assert "presentation_role" not in admitted_direct["artifact"]
                emitted_running = service.append_runtime_event(
                    claim,
                    event_type="native_artifact_published",
                    payload=running_payload,
                )
                assert "presentation_role" not in emitted_running.payload["artifact"]

                fault_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id=f"art_running_{state['turn']}",
                        file_name="station_ranking.csv",
                        sha256="a" * 64,
                        source_status="running",
                        presentation_role="primary",
                    )
                ]
                violations = check_product_delivery_events(
                    fault_events, requires_table_attempts=requires_table_attempts
                )
                assert any(v["rule"] == "PD3" for v in violations), violations

                clean_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id=f"art_running_{state['turn']}",
                        file_name="station_ranking.csv",
                        sha256="a" * 64,
                        source_status="running",
                        presentation_role=emitted_running.payload["artifact"].get("presentation_role"),
                    )
                ]
                assert (
                    check_product_delivery_events(
                        clean_events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "stripped running primary role"

            assert admit_publish_role(True, False, "running", "primary", False) == "none"
            events.append(
                _artifact_event(
                    seq=next_seq(),
                    attempt_id=attempt_id,
                    artifact_id=f"art_running_{state['turn']}",
                    file_name="station_ranking.csv",
                    sha256="a" * 64,
                    source_status="running",
                    presentation_role=None,
                )
            )
            continue

        # 4. SealTerminal transition
        if state["sealCount"] > previous["sealCount"]:
            # PD1 fault: scratch file published
            if not previous["scratchPublished"] and state["scratchPublished"]:
                assert admit_publish_role(False, True, "completed", "none", False) == "reject"
                assert admit_publish_role(False, True, "completed", "primary", False) == "reject"
                assert admit_publish_role(False, True, "running", "support", False) == "reject"
                assert admit_publish_role(True, True, "completed", "reproduction", False) == "reproduction"
                resolved_unmanifested = resolve_workspace_product_roles(
                    [
                        {"path": "analyze_peak_valley.py", "size_bytes": 512},
                        {"path": "_tmp_agg.csv", "size_bytes": 256},
                        {"path": "station_ranking.csv", "size_bytes": 2048},
                    ],
                    {},
                    source_status="completed",
                    requires_table_delivery=True,
                )
                assert resolved_unmanifested == {"station_ranking.csv": "primary"}, resolved_unmanifested
                resolved_declared_repro = resolve_workspace_product_roles(
                    [
                        {"path": "analyze_peak_valley.py", "size_bytes": 512},
                        {"path": "bad_primary.py", "size_bytes": 256},
                        {"path": "station_ranking.csv", "size_bytes": 2048},
                    ],
                    {
                        "analyze_peak_valley.py": "reproduction",
                        "bad_primary.py": "primary",
                        "station_ranking.csv": "primary",
                    },
                    source_status="completed",
                    requires_table_delivery=True,
                    manifest_present=True,
                )
                assert resolved_declared_repro == {
                    "analyze_peak_valley.py": "reproduction",
                    "station_ranking.csv": "primary",
                }, resolved_declared_repro
                fault_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_scratch_py",
                        file_name="analyze_peak_valley.py",
                        sha256="1" * 64,
                        source_status="completed",
                        presentation_role=None,
                    )
                ]
                violations = check_product_delivery_events(
                    fault_events, requires_table_attempts=requires_table_attempts
                )
                assert any(v["rule"] == "PD1" for v in violations), violations
                assert (
                    check_product_delivery_events(
                        events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "rejected scratch artifact"

            # PD4 fault: duplicate terminal seal
            if state["sealCount"] > 1:
                assert admit_seal_event(True, False) == "emit"
                assert admit_seal_event(True, True) == "noop"
                assert events and events[-1]["event_type"] == "native_artifact_published", (
                    "Expected prior sealed table event before duplicate_seal"
                )
                last_art = dict(events[-1]["payload"]["artifact"])
                assert last_art["attempt_id"] == attempt_id
                assert last_art["source_status"] == "completed"

                service, claim = _running_claim_service(command_id="cmd_pd4_dup")
                seal_payload = _service_artifact_payload(
                    claim,
                    artifact_id=last_art["artifact_id"],
                    file_name=last_art["file_name"],
                    sha256=last_art["sha256"],
                    source_status="completed",
                    presentation_role=last_art.get("presentation_role"),
                )
                first_env = service.append_runtime_event(
                    claim, event_type="native_artifact_published", payload=seal_payload
                )
                dup_env = service.append_runtime_event(
                    claim, event_type="native_artifact_published", payload=seal_payload
                )
                assert dup_env.event_seq == first_env.event_seq
                admitted_dup, existing_dup = _admit_or_dedupe_native_artifact(
                    [first_env],
                    {
                        "artifact": {
                            **seal_payload["artifact"],
                            "presentation_role": "support",
                        }
                    },
                    attempt_id=claim.attempt.attempt_id,
                )
                assert admitted_dup is None and existing_dup is first_env

                dup_event = _artifact_event(
                    seq=next_seq(),
                    attempt_id=attempt_id,
                    artifact_id=last_art["artifact_id"],
                    file_name=last_art["file_name"],
                    sha256=last_art["sha256"],
                    source_status="completed",
                    presentation_role=last_art.get("presentation_role"),
                )
                violations = check_product_delivery_events(
                    list(events) + [dup_event],
                    requires_table_attempts=requires_table_attempts,
                )
                assert any(v["rule"] == "PD4" for v in violations), violations
                assert (
                    check_product_delivery_events(
                        events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "ignored duplicate terminal seal"

            # PD2 fault: multiple terminal primaries in one attempt
            if state["terminalPrimaryCount"] > 1:
                assert admit_publish_role(True, False, "completed", "primary", False) == "primary"
                assert admit_publish_role(True, False, "completed", "primary", True) == "support"
                winner = select_unique_primary_index(
                    [
                        {"path": "power_long.csv", "size_bytes": 52_417_266, "declared_index": 0},
                        {"path": "station_ranking.csv", "size_bytes": 3_187, "declared_index": 1},
                    ],
                    requires_table_delivery=True,
                )
                assert winner == 1
                resolved_roles = resolve_workspace_product_roles(
                    [
                        {"path": "power_long.csv", "size_bytes": 52_417_266, "declared_index": 0},
                        {"path": "station_ranking.csv", "size_bytes": 3_187, "declared_index": 1},
                    ],
                    {
                        "power_long.csv": "primary",
                        "station_ranking.csv": "primary",
                    },
                    source_status="completed",
                    requires_table_delivery=True,
                    manifest_present=True,
                )
                assert resolved_roles == {
                    "power_long.csv": "support",
                    "station_ranking.csv": "primary",
                }, resolved_roles

                service, claim = _running_claim_service(command_id="cmd_pd2_multi")
                first_primary = service.append_runtime_event(
                    claim,
                    event_type="native_artifact_published",
                    payload=_service_artifact_payload(
                        claim,
                        artifact_id="art_rank_1",
                        file_name="station_ranking.csv",
                        sha256="b" * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=3_187,
                    ),
                )
                second_primary = service.append_runtime_event(
                    claim,
                    event_type="native_artifact_published",
                    payload=_service_artifact_payload(
                        claim,
                        artifact_id="art_long_1",
                        file_name="power_long.csv",
                        sha256="c" * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=52_417_266,
                    ),
                )
                assert first_primary.payload["artifact"]["presentation_role"] == "primary"
                assert second_primary.payload["artifact"]["presentation_role"] == "support"

                fault_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_rank_1",
                        file_name="station_ranking.csv",
                        sha256="b" * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=3_187,
                    ),
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_long_1",
                        file_name="power_long.csv",
                        sha256="c" * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=52_417_266,
                    ),
                ]
                violations = check_product_delivery_events(
                    fault_events, requires_table_attempts=requires_table_attempts
                )
                assert any(v["rule"] == "PD2" for v in violations), violations

                demoted_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_rank_1",
                        file_name="station_ranking.csv",
                        sha256="b" * 64,
                        source_status="completed",
                        presentation_role=first_primary.payload["artifact"]["presentation_role"],
                        size_bytes=3_187,
                    ),
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_long_1",
                        file_name="power_long.csv",
                        sha256="c" * 64,
                        source_status="completed",
                        presentation_role=second_primary.payload["artifact"]["presentation_role"],
                        size_bytes=52_417_266,
                    ),
                ]
                assert (
                    check_product_delivery_events(
                        demoted_events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "demoted second primary to support"

            # PD5 fault: dual current versions for the same logical_key across turns
            if state["currentVersionCount"] > 1:
                assert state["turn"] == 2 and prior_primary_id is not None
                dual_events = list(events) + [
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id="art_table_2",
                        file_name="station_ranking_v2.csv",
                        sha256="d" * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=3_412,
                        lineage={
                            "logical_key": "work_replay:primary:table",
                            "version_ordinal": 2,
                            "supersedes_product_id": prior_primary_id,
                            "is_current": True,
                        },
                    )
                ]
                violations = check_product_delivery_events(
                    dual_events, requires_table_attempts=requires_table_attempts
                )
                assert any(v["rule"] == "PD5" for v in violations), violations

                # Exercise real attach_product_lineage across Turn 1 and Turn 2 entries.
                turn1_ev = next(
                    ev
                    for ev in events
                    if ev["event_type"] == "native_artifact_published"
                    and ev["payload"]["artifact"]["artifact_id"] == prior_primary_id
                )
                turn2_ev = dual_events[-1]
                derived = attach_product_lineage(
                    [
                        {
                            "ref": {
                                "origin": "native_file",
                                "product_id": prior_primary_id,
                                "event_seq": turn1_ev["event_seq"],
                                "work_id": "work_replay",
                            },
                            "title": turn1_ev["payload"]["artifact"]["file_name"],
                            "source_status": "completed",
                            "source": dict(turn1_ev["payload"]["artifact"]),
                        },
                        {
                            "ref": {
                                "origin": "native_file",
                                "product_id": "art_table_2",
                                "event_seq": turn2_ev["event_seq"],
                                "work_id": "work_replay",
                            },
                            "title": turn2_ev["payload"]["artifact"]["file_name"],
                            "source_status": "completed",
                            "source": dict(turn2_ev["payload"]["artifact"]),
                        },
                    ]
                )
                assert derived[0]["lineage"] == {
                    "logical_key": "work_replay:primary:table",
                    "version_ordinal": 1,
                    "supersedes_product_id": None,
                    "is_current": False,
                }
                assert derived[1]["lineage"] == {
                    "logical_key": "work_replay:primary:table",
                    "version_ordinal": 2,
                    "supersedes_product_id": prior_primary_id,
                    "is_current": True,
                }

                clean_events: list[dict[str, Any]] = []
                for ev in events:
                    copied = dict(ev)
                    if (
                        ev["event_type"] == "native_artifact_published"
                        and ev["payload"]["artifact"]["artifact_id"] == prior_primary_id
                    ):
                        art = dict(ev["payload"]["artifact"])
                        art["lineage"] = dict(derived[0]["lineage"])
                        copied["payload"] = {"artifact": art}
                    clean_events.append(copied)
                clean_turn2 = dict(turn2_ev)
                clean_turn2_art = dict(turn2_ev["payload"]["artifact"])
                clean_turn2_art["lineage"] = dict(derived[1]["lineage"])
                clean_turn2["payload"] = {"artifact": clean_turn2_art}
                clean_events.append(clean_turn2)
                assert (
                    check_product_delivery_events(
                        clean_events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "rejected dual current version"

            # Nominal SealTerminal
            assert admit_seal_event(True, False) == "emit"
            if state["hasVerifiedTable"]:
                assert admit_publish_role(True, False, "completed", "primary", False) == "primary"
                for idx, ev in enumerate(events):
                    if ev["event_type"] != "native_artifact_published":
                        continue
                    art = ev["payload"]["artifact"]
                    lineage = art.get("lineage")
                    if (
                        isinstance(lineage, dict)
                        and lineage.get("logical_key") == "work_replay:primary:table"
                        and lineage.get("is_current") is True
                    ):
                        updated_art = dict(art)
                        updated_art["lineage"] = {**lineage, "is_current": False}
                        events[idx] = {**ev, "payload": {"artifact": updated_art}}
                art_id = f"art_table_{state['turn']}"
                events.append(
                    _artifact_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        artifact_id=art_id,
                        file_name=f"station_ranking_v{state['turn']}.csv",
                        sha256=("b" if state["turn"] == 1 else "d") * 64,
                        source_status="completed",
                        presentation_role="primary",
                        size_bytes=3_187,
                        lineage={
                            "logical_key": "work_replay:primary:table",
                            "version_ordinal": state["turn"],
                            "supersedes_product_id": prior_primary_id,
                            "is_current": True,
                        },
                    )
                )
                prior_primary_id = art_id
            continue

        # 5. SettleTurn transition
        if previous["settledStatus"] == "none" and state["settledStatus"] != "none":
            if (
                state["settledStatus"] == "completed"
                and state["requiresTable"]
                and not state["hasVerifiedTable"]
                and not state["hasVerifiedReuse"]
            ):
                assert settle_table_delivery(True, False, False, False) == "limited"
                assert settle_table_delivery(True, True, False, False) == "limited"

                if state["turn"] == 2 and state["currentVersionCount"] == 1:
                    assert settle_table_delivery(True, False, False, True) == "completed"
                    gate_unverified = evaluate_table_delivery_gate(
                        requires_table_delivery=True,
                        answer_text="已按上一轮交付表核对，未做修改。",
                        published_artifacts=[],
                        verified_table_ids=set(),
                        verified_prior_reuse_refs=[
                            {
                                "product_id": prior_primary_id or "art_table_1",
                                "verified": False,
                            }
                        ],
                    )
                    assert gate_unverified["status"] == "limited"
                    assert gate_unverified["limitation_code"] == MISSING_PRIMARY_TABLE_CODE
                    gate_verified = evaluate_table_delivery_gate(
                        requires_table_delivery=True,
                        answer_text="已按上一轮交付表核对，未做修改。",
                        published_artifacts=[],
                        verified_table_ids=set(),
                        verified_prior_reuse_refs=[
                            {
                                "product_id": prior_primary_id or "art_table_1",
                                "verified": True,
                            }
                        ],
                    )
                    assert gate_verified["status"] == "completed"
                    assert gate_verified["limitation_code"] is None

                    fault_events = list(events) + [
                        _completed_event(
                            seq=next_seq(),
                            attempt_id=attempt_id,
                            delivery_status="completed",
                            reuse_verified_product={
                                "product_id": prior_primary_id or "art_table_1",
                                "verified": False,
                            },
                        )
                    ]
                    violations = check_product_delivery_events(
                        fault_events, requires_table_attempts=requires_table_attempts
                    )
                    assert any(v["rule"] == "PD6" for v in violations), violations

                    verified_events = list(events) + [
                        _completed_event(
                            seq=next_seq(),
                            attempt_id=attempt_id,
                            delivery_status=gate_verified["status"],
                            reuse_verified_product={
                                "product_id": prior_primary_id or "art_table_1",
                                "verified": True,
                            },
                        )
                    ]
                    assert (
                        check_product_delivery_events(
                            verified_events, requires_table_attempts=requires_table_attempts
                        )
                        == []
                    )
                    return "forced limited on unverified reuse"

                gate_missing = evaluate_table_delivery_gate(
                    requires_table_delivery=True,
                    answer_text="已完成计算，已生成 `station_ranking.csv`。",
                    published_artifacts=[],
                    verified_table_ids=set(),
                    verified_prior_reuse_refs=[],
                )
                assert gate_missing["status"] == "limited"
                assert gate_missing["limitation_code"] == MISSING_PRIMARY_TABLE_CODE
                gate_present = evaluate_table_delivery_gate(
                    requires_table_delivery=True,
                    answer_text="已完成计算，已生成 `station_ranking.csv`。",
                    published_artifacts=[
                        {
                            "artifact_id": "art_table_ok",
                            "file_name": "station_ranking.csv",
                            "presentation_role": "primary",
                            "source_status": "completed",
                            "sha256": "b" * 64,
                            "size_bytes": 3_187,
                        }
                    ],
                    verified_table_ids={"art_table_ok"},
                    verified_prior_reuse_refs=[],
                )
                assert gate_present["status"] == "completed"
                assert gate_present["limitation_code"] is None

                fault_events = list(events) + [
                    _completed_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        delivery_status="completed",
                    )
                ]
                violations = check_product_delivery_events(
                    fault_events, requires_table_attempts=requires_table_attempts
                )
                assert any(v["rule"] == "PD6" for v in violations), violations

                limited_events = list(events) + [
                    _completed_event(
                        seq=next_seq(),
                        attempt_id=attempt_id,
                        delivery_status=gate_missing["status"],
                    )
                ]
                assert (
                    check_product_delivery_events(
                        limited_events, requires_table_attempts=requires_table_attempts
                    )
                    == []
                )
                return "forced limited on missing table"

            if (
                state.get("requiredSlots") == 2
                and state.get("verifiedDistinctSlots", 0) < 2
                and state["settledStatus"] == "completed"
            ):
                assert settle_multi_slot_delivery(2, 1, True) == "limited"
                assert settle_multi_slot_delivery(2, 2, False) == "limited"
                assert settle_multi_slot_delivery(2, 2, True) == "completed"
                # Duplicate digest across two slots must settle limited and violate PD2 trace check.
                dup_digest = "a" * 64
                settlement_dup, _ = verify_multi_slot_delivery(
                    2,
                    [
                        {
                            "source_status": "completed",
                            "presentation_role": "primary",
                            "deliverable_slot": "voltage",
                            "sha256": dup_digest,
                            "size_bytes": 4096,
                        },
                        {
                            "source_status": "completed",
                            "presentation_role": "primary",
                            "deliverable_slot": "power",
                            "sha256": dup_digest,
                            "size_bytes": 4096,
                        },
                    ],
                )
                assert settlement_dup == "limited"
                # Two distinct verified slots with distinct digests settle completed and pass trace check.
                settlement_ok, _ = verify_multi_slot_delivery(
                    2,
                    [
                        {
                            "source_status": "completed",
                            "presentation_role": "primary",
                            "deliverable_slot": "voltage",
                            "sha256": "a" * 64,
                            "size_bytes": 4096,
                        },
                        {
                            "source_status": "completed",
                            "presentation_role": "primary",
                            "deliverable_slot": "power",
                            "sha256": "b" * 64,
                            "size_bytes": 8192,
                        },
                    ],
                )
                assert settlement_ok == "completed"
                dup_events = [
                    {
                        **_artifact_event(
                            seq=next_seq(),
                            attempt_id=attempt_id,
                            artifact_id="art_voltage",
                            file_name="voltage.json",
                            sha256=dup_digest,
                            source_status="completed",
                            presentation_role="primary",
                        ),
                    },
                    {
                        **_artifact_event(
                            seq=next_seq(),
                            attempt_id=attempt_id,
                            artifact_id="art_power",
                            file_name="power.json",
                            sha256=dup_digest,
                            source_status="completed",
                            presentation_role="primary",
                        ),
                    },
                ]
                dup_events[0]["payload"]["artifact"]["deliverable_slot"] = "voltage"
                dup_events[1]["payload"]["artifact"]["deliverable_slot"] = "power"
                violations = check_product_delivery_events(dup_events)
                assert any(v["rule"] == "PD2" for v in violations), violations
                return "blocked duplicate receipt padding"

            # Nominal SettleTurn
            expected_status = settle_table_delivery(
                state["requiresTable"],
                False,
                state["hasVerifiedTable"],
                state["hasVerifiedReuse"],
            )
            assert state["settledStatus"] == expected_status
            reuse_payload = (
                {"product_id": prior_primary_id or "art_table_1", "verified": True}
                if state["hasVerifiedReuse"]
                else None
            )
            events.append(
                _completed_event(
                    seq=next_seq(),
                    attempt_id=attempt_id,
                    delivery_status=state["settledStatus"],
                    reuse_verified_product=reuse_payload,
                )
            )
            continue

        raise AssertionError(
            f"Unhandled ProductDelivery transition for {fault}: {previous} -> {state}"
        )

    raise AssertionError(
        f"Counterexample for {fault} ended without triggering expected runtime defense"
    )


def compare_product_delivery(traces: dict[str, list[dict[str, Any]]]) -> None:
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    assert set(traces) == set(EXPECTED_OUTCOMES), (set(traces), set(EXPECTED_OUTCOMES))
    for fault, expected in EXPECTED_OUTCOMES.items():
        actual = replay_product_delivery(fault, traces[fault])
        assert actual == expected, (fault, actual, expected)
        print(f"ProductDelivery replay {fault} -> {actual}")


def main() -> None:
    if not __debug__:
        raise RuntimeError("Run the verifier with Python assertions enabled")
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {sys.argv[0]} <path/to/tla2tools.jar>")
    from check import JAR_SHA256S, PRODUCT_DELIVERY_FAULTS, suite

    jar = Path(sys.argv[1]).resolve()
    if hashlib.sha256(jar.read_bytes()).hexdigest() not in JAR_SHA256S:
        raise ValueError("Expected the pinned tla2tools.jar release")
    traces = suite(jar, "ProductDelivery", PRODUCT_DELIVERY_FAULTS)
    compare_product_delivery(traces)


if __name__ == "__main__":
    main()
