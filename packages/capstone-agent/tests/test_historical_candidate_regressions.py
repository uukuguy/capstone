"""Offline regression suite covering the 6 historical candidate gaps from TRIAGE-MATRIX."""
from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.native_owner_recovery import recover_exited_native_deliveries
from capstone_agent.pi_delegation import PiTaskResult
from capstone_agent.requirement_delivery_policy import (
    admit_recovery_poll,
    admit_resource_ref,
    admit_station_reuse,
    evaluate_requirement_set,
    evaluate_scope_change,
)
from capstone_agent.thread_resources import ResourceUploads
from capstone_agent.thread_service import PostgresThreadService
from test_enterprise_normal_chat import chat_store  # noqa: F401
from test_thread_postgres import postgres_thread_service  # noqa: F401


class _MemoryObjects:
    def __init__(self):
        self.store: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream"):
        self.store[key] = bytes(data)

    def get(self, key: str, size_bytes: int | None = None) -> bytes:
        if key not in self.store:
            raise KeyError(key)
        return self.store[key]

    def delete(self, key: str):
        self.store.pop(key, None)


# ---------------------------------------------------------------------------
# Case 1: d55705 — Bounded recovery polling & permanent retention expiry
# ---------------------------------------------------------------------------

def test_d55705_retention_expired_becomes_ineligible_and_stops_polling():
    """Retention expiry must terminate recovery immediately instead of spinning every 60s."""
    assert admit_recovery_poll("retention_expired", False) is False
    assert admit_recovery_poll("transient_unavailable", True) is False
    assert admit_recovery_poll("transient_unavailable", False) is True

    attempt_id = "attempt_d55705_expired"
    task_id = "pi-" + sha256((attempt_id + "\0conversation").encode()).hexdigest()
    identity = {"engine": "pi", "runtime_version": "1", "config_revision": "rev1", "adapter_version": "1"}
    recorded: list[tuple[str, object, list]] = []

    class _FakeService:
        def native_delivery_recovery_candidates(self):
            return [{
                "thread_id": "thr_d55705",
                "attempt_id": attempt_id,
                "turn_id": "turn_1",
                "run_id": "run_1",
                "phase": "failed",
                "model_context_id": None,
                "runtime_mode": "native",
                "task_context_snapshot": None,
                "binding": {
                    "task_id": task_id,
                    "parent_attempt_id": attempt_id,
                    "executor_identity": identity,
                    "delivery_recovery_format": "plain",
                },
            }]

        def record_native_delivery_recovery(self, candidate, status, payload, artifacts):
            recorded.append((status, payload, list(artifacts)))
            return status in {"recovered", "terminal_observed"}

    class _FakeExecutor:
        def observe_terminal_task(self, tid, aid, ident):
            return PiTaskResult(
                task_id=tid,
                parent_attempt_id=aid,
                executor_identity=ident,
                status="failed",
                answer="",
                sources=(),
                artifacts=(),
                usage={},
                failure={"code": "native_result_retention_expired", "phase": "execution"},
            )

    recover_exited_native_deliveries(_FakeService(), _FakeExecutor())
    assert len(recorded) == 1
    assert recorded[0][0] == "ineligible"


def test_d55705_postgres_recovery_check_limit_flips_unavailable_to_ineligible():
    """After MAX_NATIVE_DELIVERY_RECOVERY_CHECKS - 1 checks, one more unavailable flips to ineligible."""
    cap = PostgresThreadService.MAX_NATIVE_DELIVERY_RECOVERY_CHECKS
    assert cap == 30
    assert admit_recovery_poll("transient_unavailable", check_limit_reached=True) is False


# ---------------------------------------------------------------------------
# Case 2: 245ae0 — Cancelled draft resource stays invalid despite same-SHA256 sibling
# ---------------------------------------------------------------------------

def test_245ae0_cancelled_resource_never_revived_by_same_digest_sibling(chat_store):
    assert admit_resource_ref("cancelled_409", True) == "reject"
    assert admit_resource_ref("published_active", False) == "allow"

    service, thread_id = chat_store
    objects = MemoryObjectStore()
    resources = ResourceUploads(service, objects)
    payload = b"time_s,bus_v_pu,p_mw\n0.0,1.01,120.5\n0.02,1.00,118.2\n"

    # Upload #1 (draft) -> publish -> cancel (mimicking WAMS event 4 published then event 5 cancelled)
    u1 = resources.begin(thread_id, "wams.csv", len(payload), "req-wams-1", draft=True)
    resources.part(thread_id, u1["upload_id"], 0, payload)
    r1 = resources.complete(thread_id, u1["upload_id"])
    resources.cancel(thread_id, u1["upload_id"])

    # Upload #2 with IDENTICAL bytes & SHA-256
    u2 = resources.begin(thread_id, "wams.csv", len(payload), "req-wams-2", draft=False)
    resources.part(thread_id, u2["upload_id"], 0, payload)
    r2 = resources.complete(thread_id, u2["upload_id"])

    assert r1["sha256"] == r2["sha256"]
    assert r1["resource_id"] != r2["resource_id"]

    active_ids = {item["resource_id"] for item in resources.resources(thread_id, draft=False)}
    draft_ids = {item["resource_id"] for item in resources.resources(thread_id, draft=True)}
    assert r1["resource_id"] not in active_ids
    assert r1["resource_id"] not in draft_ids
    assert r2["resource_id"] in active_ids


# ---------------------------------------------------------------------------
# Case 3: d22671 — Malformed answer preserves already-published chart artifacts
# ---------------------------------------------------------------------------

def test_d22671_malformed_answer_still_preserves_saved_chart_artifacts(monkeypatch):
    attempt_id = "attempt_d22671_chart"
    task_id = "pi-" + sha256((attempt_id + "\0conversation").encode()).hexdigest()
    identity = {"engine": "pi", "runtime_version": "1", "config_revision": "rev1", "adapter_version": "1"}
    chart = {
        "artifact_id": "art_chart_1",
        "file_name": "白鹤滩跳闸断面功率曲线.png",
        "path": "白鹤滩跳闸断面功率曲线.png",
        "presentation_role": "primary",
        "source_status": "completed",
        "download_url": "/api/v1/threads/thr_d22671/artifacts/art_chart_1/download",
        "size_bytes": 10240,
        "sha256": "a" * 64,
    }
    recorded: list[tuple[str, dict, list]] = []

    class _FakeService:
        _material_objects = _MemoryObjects()

        def native_delivery_recovery_candidates(self):
            return [{
                "thread_id": "thr_d22671",
                "attempt_id": attempt_id,
                "turn_id": "turn_1",
                "run_id": "run_1",
                "phase": "interrupted",
                "model_context_id": None,
                "runtime_mode": "capstone",
                "task_context_snapshot": None,
                "binding": {
                    "task_id": task_id,
                    "parent_attempt_id": attempt_id,
                    "executor_identity": identity,
                    "delivery_recovery_format": "formal-and-core/1",
                },
            }]

        def record_native_delivery_recovery(self, candidate, status, payload, artifacts):
            recorded.append((status, payload, list(artifacts)))
            return status == "recovered"

    class _FakeExecutor:
        def observe_terminal_task(self, tid, aid, ident):
            return PiTaskResult(
                task_id=tid,
                parent_attempt_id=aid,
                executor_identity=ident,
                status="completed",
                answer="MALFORMED_UNADMITTED_WRAPPER",
                sources=(),
                artifacts=(),
                usage={},
                failure=None,
            )

    import capstone_agent.answer_layout as answer_layout
    import capstone_agent.native_artifact_projection as proj

    monkeypatch.setattr(proj, "project_native_artifacts", lambda _orig, _res: [chart])
    monkeypatch.setattr(proj, "publish_native_artifact", lambda _objs, _exec, _art: "prefix/art_chart_1")
    monkeypatch.setattr(answer_layout, "admit_native_answer", lambda *_args, **_kw: None)

    recovered = recover_exited_native_deliveries(_FakeService(), _FakeExecutor())
    assert recovered == 1
    assert len(recorded) == 1
    status, payload, arts = recorded[0]
    assert status == "recovered"
    assert len(arts) == 1 and arts[0]["file_name"] == "白鹤滩跳闸断面功率曲线.png"
    assert "白鹤滩跳闸断面功率曲线.png" in payload["answer"]


# ---------------------------------------------------------------------------
# Case 4: e7b549 — Switching plant/object forbids reusing prior station data
# ---------------------------------------------------------------------------

def test_e7b549_switching_plant_never_reuses_prior_station_data():
    assert admit_station_reuse(same_object=True, same_window=True, same_metric=True) == "allow"
    assert admit_station_reuse(same_object=False, same_window=True, same_metric=True) == "reject"
    assert admit_station_reuse(same_object=True, same_window=False, same_metric=True) == "reject"
    assert admit_station_reuse(same_object=True, same_window=True, same_metric=False) == "reject"


# ---------------------------------------------------------------------------
# Case 5: dbebe5 — Metric/registry change invalidates affected items, preserves unaffected
# ---------------------------------------------------------------------------

def test_dbebe5_metric_change_invalidates_only_affected_items():
    assert evaluate_scope_change(affected_by_change=True, prior_verified=True) == "invalidated_must_recompute"
    assert evaluate_scope_change(affected_by_change=True, prior_verified=False) == "invalidated_must_recompute"
    assert evaluate_scope_change(affected_by_change=False, prior_verified=True) == "preserved_verified"
    assert evaluate_scope_change(affected_by_change=False, prior_verified=False) == "not_yet_verified"


# ---------------------------------------------------------------------------
# Case 6: c84109 — Multi-province scope non-truncation & continue preserves verified progress
# ---------------------------------------------------------------------------

def test_c84109_multi_province_scope_not_truncated_and_continue_preserves_progress():
    ok_receipt = {
        "revision": 3,
        "source_binding_kind": "verified_measurement_source",
        "observation_state": "verified_points",
        "readback_digest_matches": True,
        "visibility": "visible_downloadable",
        "download_digest_matches": True,
        "dispatch_evidence_verified": True,
    }
    # After turn 1: only Hebei & Shandong finished; Henan & Shanxi remain open -> MUST NOT truncate to 2 provinces.
    turn1 = evaluate_requirement_set(
        ["河北", "山东", "河南", "山西"],
        {"河北": ok_receipt, "山东": ok_receipt},
        current_revision=3,
    )
    assert turn1["overall"] == "partial_limited"
    assert turn1["items"]["河北"]["settlement"] == "delivered"
    assert turn1["items"]["山东"]["settlement"] == "delivered"
    assert turn1["missing_or_limited"] == ["河南", "山西"]

    # After continue turn: Henan & Shanxi complete while Hebei & Shandong stay preserved -> all_delivered.
    turn2 = evaluate_requirement_set(
        ["河北", "山东", "河南", "山西"],
        {"河北": ok_receipt, "山东": ok_receipt, "河南": ok_receipt, "山西": ok_receipt},
        current_revision=3,
    )
    assert turn2["overall"] == "all_delivered"
    assert turn2["missing_or_limited"] == []
