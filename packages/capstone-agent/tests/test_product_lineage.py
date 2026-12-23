"""Cross-turn immutable product lineage, running-preview folding, and current_only projection (PD5)."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256

import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.native_product_roles import file_artifact_id
from capstone_agent.thread_products import (
    attach_product_lineage,
    derive_logical_key,
    product_index,
    register_product_routes,
    resolve_product,
)
from capstone_agent.thread_service import InMemoryThreadService
from test_enterprise_normal_chat import native_executor
from test_thread_postgres import _snapshot
from test_thread_work_execution import command


def _lineage_service(thread_id: str = "thr_pd5_lineage"):
    snapshot = replace(
        _snapshot(thread_id),
        active_model_context=None,
        active_grid_page_id=None,
        minimum_protocol_version=2,
    )
    service = InMemoryThreadService(snapshot)
    service.set_native_executor(native_executor())
    service.set_material_store(MemoryObjectStore())
    return service, thread_id


def _start_turn(service: InMemoryThreadService, thread_id: str, key: str, text: str, *, work_id: str | None = None):
    if work_id is None:
        receipt = service.submit_command(
            command(service, thread_id, "send_message", key, payload={"text": text})
        )
    else:
        work = next(item for item in service.snapshot(thread_id).works if item["work_id"] == work_id)
        receipt = service.submit_command(
            command(
                service,
                thread_id,
                "send_message",
                key,
                work_id=work["work_id"],
                revision=work["revision"],
                payload={"text": text},
            )
        )
    assert receipt.status == "accepted"
    return service.claim_attempt("pd5-worker", 60, "native")


def _descriptor(
    claim,
    *,
    file_name: str,
    content: bytes,
    source_status: str,
    presentation_role: str | None = None,
    task_id: str = "pi-task-pd5",
    supersedes_product_id: str | None = None,
) -> dict:
    digest = sha256(content).hexdigest()
    host_id = file_artifact_id(file_name, digest)
    public_id = "file-" + sha256((task_id + "\0" + host_id).encode()).hexdigest()[:16] + "-" + digest
    work_id = claim.task_context.binding.work_id if claim.task_context is not None else None
    item = {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": claim.thread_id,
        "run_id": claim.run_id,
        "turn_id": claim.attempt.turn_id,
        "attempt_id": claim.attempt.attempt_id,
        "work_id": work_id,
        "producer_attempt_id": claim.attempt.attempt_id,
        "task_snapshot_id": "snap_pd5",
        "goal_revision": 1,
        "task_id": task_id,
        "artifact_id": public_id,
        "host_artifact_id": host_id,
        "executor_identity_sha256": "0" * 64,
        "source_status": source_status,
        "file_name": file_name,
        "media_type": "text/csv" if file_name.lower().endswith(".csv") else "text/markdown",
        "sha256": digest,
        "size_bytes": len(content),
        "download_url": f"/api/v1/threads/{claim.thread_id}/attempts/{claim.attempt.attempt_id}/artifacts/{public_id}",
    }
    if presentation_role is not None:
        item["presentation_role"] = presentation_role
    if supersedes_product_id is not None:
        item["supersedes_product_id"] = supersedes_product_id
    return item


def test_derive_logical_key_three_step_rules():
    # Step 1: explicit supersedes_logical_key always wins
    assert (
        derive_logical_key(
            "work_1",
            "support",
            "renamed_anything.md",
            supersedes_logical_key="work_1:primary:table",
        )
        == "work_1:primary:table"
    )

    # Step 2: primary table (.csv / .xlsx) maps to <work_id>:primary:table regardless of rename
    assert derive_logical_key("work_1", "primary", "ranking.csv") == "work_1:primary:table"
    assert derive_logical_key("work_1", "primary", "ranking_v2.csv") == "work_1:primary:table"
    assert derive_logical_key("work_1", "primary", "outputs/ranking_peaks.XLSX") == "work_1:primary:table"
    assert derive_logical_key("work_1", "primary", "场站排名_含峰谷.csv") == "work_1:primary:table"
    assert derive_logical_key(None, "primary", "ranking.csv") == "legacy:primary:table"

    # Step 3: support / reproduction / non-table primary normalize path, case, and trailing version suffixes
    assert derive_logical_key("work_1", "support", "power_long.csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "support", "outputs/Power_Long_v2.csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "support", "power_long-v12.csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "support", "power_long_final.csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "support", "power_long (2).csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "support", "power_long_v2_final (3).csv") == "work_1:support:power_long.csv"
    assert derive_logical_key("work_1", "primary", "summary_v2.md") == "work_1:primary:summary.md"
    assert derive_logical_key("work_1", "reproduction", "scripts/calc_v1.py") == "work_1:reproduction:calc.py"
    assert derive_logical_key("work_1", None, "notes_final.txt") == "work_1:none:notes.txt"
    assert derive_logical_key("work_1", "support", "README") == "work_1:support:readme"


def test_attach_product_lineage_is_order_independent_and_supports_explicit_supersedes():
    v1 = {
        "ref": {"origin": "native_file", "product_id": "product_v1", "event_seq": 10, "work_id": "work_a"},
        "title": "ranking.csv",
        "source_status": "completed",
        "source": {"file_name": "ranking.csv", "presentation_role": "primary", "work_id": "work_a"},
    }
    v2 = {
        "ref": {"origin": "native_file", "product_id": "product_v2", "event_seq": 20, "work_id": "work_a"},
        "title": "custom_summary.md",
        "source_status": "completed",
        "source": {
            "file_name": "custom_summary.md",
            "presentation_role": "support",
            "work_id": "work_a",
            "supersedes_product_id": "product_v1",
        },
    }
    running = {
        "ref": {"origin": "native_file", "product_id": "product_run", "event_seq": 25, "work_id": "work_a"},
        "title": "draft.csv",
        "source_status": "running",
        "source": {"file_name": "draft.csv", "work_id": "work_a"},
    }
    process = {
        "ref": {"origin": "process_record", "product_id": "product_proc", "event_seq": 30, "work_id": "work_a"},
        "title": "Turn 1",
        "source_status": "completed",
        "source": {"product_id": "process_1"},
    }

    # Pass newest-first; lineage must still compute chronologically and preserve output order.
    enriched = attach_product_lineage([process, running, v2, v1])
    by_id = {item["ref"]["product_id"]: item for item in enriched}
    assert [item["ref"]["product_id"] for item in enriched] == [
        "product_proc",
        "product_run",
        "product_v2",
        "product_v1",
    ]
    assert "lineage" not in by_id["product_proc"]
    assert "lineage" not in by_id["product_run"]
    assert by_id["product_v1"]["lineage"] == {
        "logical_key": "work_a:primary:table",
        "version_ordinal": 1,
        "supersedes_product_id": None,
        "is_current": False,
    }
    assert by_id["product_v2"]["lineage"] == {
        "logical_key": "work_a:primary:table",
        "version_ordinal": 2,
        "supersedes_product_id": "product_v1",
        "is_current": True,
    }
    # Original input dicts and source payloads remain unmutated.
    assert "lineage" not in v1 and "lineage" not in v1["source"]
    assert "lineage" not in by_id["product_v2"]["source"]


def test_cross_turn_primary_and_support_lineage_chain_pd5():
    service, thread_id = _lineage_service("thr_pd5_chain")

    # Turn 1: ranking.csv (primary) + power_long.csv (support)
    claim1 = _start_turn(service, thread_id, "t1", "Generate initial ranking")
    work_id = claim1.task_context.binding.work_id
    service.append_runtime_event(
        claim1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim1,
                file_name="ranking.csv",
                content=b"station,pv\nA,10\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-t1",
            )
        },
    )
    service.append_runtime_event(
        claim1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim1,
                file_name="power_long.csv",
                content=b"ts,station,mw\n0,A,10\n",
                source_status="completed",
                presentation_role="support",
                task_id="pi-t1",
            )
        },
    )
    service.finish_attempt(claim1, phase="completed", payload={"answer": "Turn 1 done"})

    # Turn 2: ranking_v2.csv (primary) + power_long_v2.csv (support)
    claim2 = _start_turn(service, thread_id, "t2", "Refine ranking", work_id=work_id)
    service.append_runtime_event(
        claim2,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim2,
                file_name="ranking_v2.csv",
                content=b"station,pv\nA,12\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-t2",
            )
        },
    )
    service.append_runtime_event(
        claim2,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim2,
                file_name="power_long_v2.csv",
                content=b"ts,station,mw\n0,A,12\n",
                source_status="completed",
                presentation_role="support",
                task_id="pi-t2",
            )
        },
    )
    service.finish_attempt(claim2, phase="completed", payload={"answer": "Turn 2 done"})

    # Turn 3: read-only check (no new files)
    claim3 = _start_turn(service, thread_id, "t3", "Verify columns", work_id=work_id)
    service.finish_attempt(claim3, phase="completed", payload={"answer": "Turn 3 read-only check"})

    # Turn 4: ranking_peaks.csv (primary)
    claim4 = _start_turn(service, thread_id, "t4", "Add peak timestamps", work_id=work_id)
    service.append_runtime_event(
        claim4,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim4,
                file_name="ranking_peaks.csv",
                content=b"station,pv,peak_ts\nA,12,00:04\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-t4",
            )
        },
    )
    service.finish_attempt(claim4, phase="completed", payload={"answer": "Turn 4 done"})

    page = product_index(service, thread_id)
    native_entries = [item for item in page["products"] if item["ref"]["origin"] == "native_file"]
    by_name = {item["source"]["file_name"]: item for item in native_entries}

    # Primary table chain: v1 -> v2 -> v3, only v3 is_current=True
    p1 = by_name["ranking.csv"]
    p2 = by_name["ranking_v2.csv"]
    p3 = by_name["ranking_peaks.csv"]
    expected_primary_key = f"{work_id}:primary:table"
    assert p1["lineage"] == {
        "logical_key": expected_primary_key,
        "version_ordinal": 1,
        "supersedes_product_id": None,
        "is_current": False,
    }
    assert p2["lineage"] == {
        "logical_key": expected_primary_key,
        "version_ordinal": 2,
        "supersedes_product_id": p1["ref"]["product_id"],
        "is_current": False,
    }
    assert p3["lineage"] == {
        "logical_key": expected_primary_key,
        "version_ordinal": 3,
        "supersedes_product_id": p2["ref"]["product_id"],
        "is_current": True,
    }

    # Support chain: independent logical_key, does not collide with primary:table
    s1 = by_name["power_long.csv"]
    s2 = by_name["power_long_v2.csv"]
    expected_support_key = f"{work_id}:support:power_long.csv"
    assert s1["lineage"] == {
        "logical_key": expected_support_key,
        "version_ordinal": 1,
        "supersedes_product_id": None,
        "is_current": False,
    }
    assert s2["lineage"] == {
        "logical_key": expected_support_key,
        "version_ordinal": 2,
        "supersedes_product_id": s1["ref"]["product_id"],
        "is_current": True,
    }

    # PD5 invariant: at most one is_current=True per logical_key
    current_by_key: dict[str, list[str]] = {}
    for entry in native_entries:
        if entry["lineage"]["is_current"]:
            current_by_key.setdefault(entry["lineage"]["logical_key"], []).append(entry["ref"]["product_id"])
    assert current_by_key == {
        expected_primary_key: [p3["ref"]["product_id"]],
        expected_support_key: [s2["ref"]["product_id"]],
    }

    # Metadata resolution returns matching lineage
    resolved_meta = resolve_product(service, None, thread_id, p2["ref"], metadata_only=True)
    assert resolved_meta["entry"]["lineage"] == p2["lineage"]

    # Paging with limit=1 preserves identical lineage across every page boundary
    paged_products = []
    cursor = None
    for _ in range(32):
        chunk = product_index(service, thread_id, cursor=cursor, limit=1)
        paged_products.extend(chunk["products"])
        if not chunk["has_more"]:
            assert chunk["next_cursor"] is None
            break
        cursor = chunk["next_cursor"]
    assert paged_products == page["products"]


def test_running_preview_folded_when_completed_exists_and_kept_when_inflight():
    service, thread_id = _lineage_service("thr_pd5_fold")

    # Turn 1: running + completed for the same (attempt_id, artifact_id) -> running folded
    claim1 = _start_turn(service, thread_id, "fold1", "Generate table with preview")
    work_id = claim1.task_context.binding.work_id
    running_desc = _descriptor(
        claim1,
        file_name="ranking.csv",
        content=b"station,pv\nA,10\n",
        source_status="running",
        presentation_role=None,
        task_id="pi-fold-1",
    )
    completed_desc = {
        **running_desc,
        "source_status": "completed",
        "presentation_role": "primary",
    }
    service.append_runtime_event(claim1, event_type="native_artifact_published", payload={"artifact": running_desc})
    service.append_runtime_event(claim1, event_type="native_artifact_published", payload={"artifact": completed_desc})
    service.finish_attempt(claim1, phase="completed", payload={"answer": "Turn 1 done"})

    # Turn 2: in-flight running preview with no completed seal yet -> kept without lineage
    claim2 = _start_turn(service, thread_id, "fold2", "Start second turn", work_id=work_id)
    inflight_desc = _descriptor(
        claim2,
        file_name="ranking_v2.csv",
        content=b"station,pv\nA,20\n",
        source_status="running",
        presentation_role=None,
        task_id="pi-fold-2",
    )
    service.append_runtime_event(claim2, event_type="native_artifact_published", payload={"artifact": inflight_desc})

    page = product_index(service, thread_id)
    native_entries = [item for item in page["products"] if item["ref"]["origin"] == "native_file"]
    assert [(e["source"]["file_name"], e["source_status"]) for e in native_entries] == [
        ("ranking_v2.csv", "running"),
        ("ranking.csv", "completed"),
    ]
    assert "lineage" not in native_entries[0]
    assert native_entries[1]["lineage"]["is_current"] is True
    assert native_entries[1]["lineage"]["version_ordinal"] == 1

    # Paging with limit=1 must STILL fold away Turn 1's running event even after passing its completed event
    paged = []
    cursor = None
    for _ in range(16):
        chunk = product_index(service, thread_id, cursor=cursor, limit=1)
        paged.extend(chunk["products"])
        if not chunk["has_more"]:
            break
        cursor = chunk["next_cursor"]
    assert paged == page["products"]


def test_current_only_filter_and_http_route():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    service, thread_id = _lineage_service("thr_pd5_current")

    claim1 = _start_turn(service, thread_id, "cur1", "Turn 1")
    work_id = claim1.task_context.binding.work_id
    service.append_runtime_event(
        claim1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim1,
                file_name="ranking.csv",
                content=b"station,pv\nA,1\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-c1",
            )
        },
    )
    service.append_runtime_event(
        claim1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim1,
                file_name="power_long.csv",
                content=b"ts,mw\n0,1\n",
                source_status="completed",
                presentation_role="support",
                task_id="pi-c1",
            )
        },
    )
    service.finish_attempt(claim1, phase="completed", payload={"answer": "T1"})

    claim2 = _start_turn(service, thread_id, "cur2", "Turn 2", work_id=work_id)
    service.append_runtime_event(
        claim2,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim2,
                file_name="ranking_v2.csv",
                content=b"station,pv\nA,2\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-c2",
            )
        },
    )
    service.finish_attempt(claim2, phase="completed", payload={"answer": "T2"})

    current_page = product_index(service, thread_id, current_only=True)
    assert [(item["source"]["file_name"], item["lineage"]["version_ordinal"]) for item in current_page["products"]] == [
        ("ranking_v2.csv", 2),
        ("power_long.csv", 1),
    ]
    assert all(item["lineage"]["is_current"] is True for item in current_page["products"])

    # Paging with current_only=True and limit=1
    first = product_index(service, thread_id, current_only=True, limit=1)
    assert first["has_more"] is True
    assert len(first["products"]) == 1
    assert first["products"][0]["source"]["file_name"] == "ranking_v2.csv"
    # Cross-mode cursor mismatch is rejected
    with pytest.raises(ValueError, match="invalid product cursor"):
        product_index(service, thread_id, current_only=False, cursor=first["next_cursor"], limit=1)
    second = product_index(service, thread_id, current_only=True, cursor=first["next_cursor"], limit=1)
    assert second["has_more"] is False
    assert second["next_cursor"] is None
    assert len(second["products"]) == 1
    assert second["products"][0]["source"]["file_name"] == "power_long.csv"

    # HTTP route query param wiring
    app = FastAPI()
    register_product_routes(
        app,
        service=service,
        objects=MemoryObjectStore(),
        executor_provider=lambda: None,
        authorize=lambda request: None,
    )
    client = TestClient(app)
    resp_all = client.get(f"/api/v1/threads/{thread_id}/product-index")
    assert resp_all.status_code == 200
    assert len(resp_all.json()["products"]) == 5  # 3 native files + 2 process records

    resp_cur = client.get(f"/api/v1/threads/{thread_id}/product-index?current_only=true")
    assert resp_cur.status_code == 200
    cur_products = resp_cur.json()["products"]
    assert [item["source"]["file_name"] for item in cur_products] == ["ranking_v2.csv", "power_long.csv"]
    assert all(item["lineage"]["is_current"] is True for item in cur_products)


def test_distinct_works_keep_independent_lineages_and_work_filter():
    service, thread_id = _lineage_service("thr_pd5_multi_work")

    # Work A: 2 primary table versions
    claim_a1 = _start_turn(service, thread_id, "wa1", "Work A turn 1")
    work_a = claim_a1.task_context.binding.work_id
    service.append_runtime_event(
        claim_a1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim_a1,
                file_name="ranking.csv",
                content=b"station,pv\nA,1\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-wa1",
            )
        },
    )
    service.finish_attempt(claim_a1, phase="completed", payload={"answer": "A1"})

    claim_a2 = _start_turn(service, thread_id, "wa2", "Work A turn 2", work_id=work_a)
    service.append_runtime_event(
        claim_a2,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim_a2,
                file_name="ranking_v2.csv",
                content=b"station,pv\nA,2\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-wa2",
            )
        },
    )
    service.finish_attempt(claim_a2, phase="completed", payload={"answer": "A2"})

    # Work B: independent primary table v1
    receipt_b = service.submit_command(
        command(service, thread_id, "work_message", "wb_create", payload={"text": "Independent work B"})
    )
    assert receipt_b.status == "accepted"
    work_b = next(item["work_id"] for item in service.snapshot(thread_id).works if item["work_id"] != work_a)
    claim_b1 = _start_turn(service, thread_id, "wb1", "Work B turn 1", work_id=work_b)
    assert work_b != work_a
    service.append_runtime_event(
        claim_b1,
        event_type="native_artifact_published",
        payload={
            "artifact": _descriptor(
                claim_b1,
                file_name="ranking.csv",
                content=b"station,pv\nB,9\n",
                source_status="completed",
                presentation_role="primary",
                task_id="pi-wb1",
            )
        },
    )
    service.finish_attempt(claim_b1, phase="completed", payload={"answer": "B1"})

    all_current = product_index(service, thread_id, current_only=True)["products"]
    assert {item["lineage"]["logical_key"]: item["lineage"]["version_ordinal"] for item in all_current} == {
        f"{work_a}:primary:table": 2,
        f"{work_b}:primary:table": 1,
    }

    work_a_current = product_index(service, thread_id, work_id=work_a, current_only=True)["products"]
    assert len(work_a_current) == 1
    assert work_a_current[0]["source"]["file_name"] == "ranking_v2.csv"
    assert work_a_current[0]["lineage"]["logical_key"] == f"{work_a}:primary:table"
    assert work_a_current[0]["lineage"]["is_current"] is True


def test_postgres_connection_path_computes_lineage_and_folds_running():
    from contextlib import contextmanager
    from types import SimpleNamespace

    service, thread_id = _lineage_service("thr_pd5_pg")
    claim1 = _start_turn(service, thread_id, "pg1", "Turn 1")
    work_id = claim1.task_context.binding.work_id
    run_desc = _descriptor(
        claim1,
        file_name="ranking.csv",
        content=b"station,pv\nA,1\n",
        source_status="running",
        presentation_role=None,
        task_id="pi-pg1",
    )
    done_desc = {**run_desc, "source_status": "completed", "presentation_role": "primary"}
    service.append_runtime_event(claim1, event_type="native_artifact_published", payload={"artifact": run_desc})
    service.append_runtime_event(claim1, event_type="native_artifact_published", payload={"artifact": done_desc})
    service.finish_attempt(claim1, phase="completed", payload={"answer": "T1"})

    claim2 = _start_turn(service, thread_id, "pg2", "Turn 2", work_id=work_id)
    done2_desc = _descriptor(
        claim2,
        file_name="ranking_v2.csv",
        content=b"station,pv\nA,2\n",
        source_status="completed",
        presentation_role="primary",
        task_id="pi-pg2",
    )
    service.append_runtime_event(claim2, event_type="native_artifact_published", payload={"artifact": done2_desc})
    service.finish_attempt(claim2, phase="completed", payload={"answer": "T2"})

    stored_events = list(service._events)
    stored_snapshot = service.snapshot(thread_id)
    connect_calls = 0

    class _FakeCursor:
        def __init__(self, rows):
            self._rows = rows

        def fetchall(self):
            return list(self._rows)

        def fetchone(self):
            return self._rows[0] if self._rows else None

    class _FakeConn:
        def execute(self, sql, params=()):
            norm = " ".join(sql.split())
            if norm.startswith("SET TRANSACTION"):
                return _FakeCursor([])
            if "event_type='native_artifact_published'" in norm:
                tid, upto, _ = params
                rows = [
                    ev
                    for ev in stored_events
                    if ev.thread_id == tid
                    and ev.visibility == "public"
                    and ev.event_type == "native_artifact_published"
                    and (upto is None or ev.event_seq <= upto)
                ]
                rows.sort(key=lambda ev: ev.event_seq)
                return _FakeCursor(rows)
            if "event_type=ANY(%s)" in norm:
                tid, kinds, seq, _, before, _, wid, _, lim = params
                rows = [
                    ev
                    for ev in reversed(stored_events)
                    if ev.thread_id == tid
                    and ev.visibility == "public"
                    and ev.event_type in kinds
                    and (seq is None or ev.event_seq == seq)
                    and (before is None or ev.event_seq <= before)
                    and (
                        wid is None
                        or (ev.payload.get("artifact", ev.payload.get("delivery", ev.payload)).get("work_id") or "legacy")
                        == wid
                    )
                ][:lim]
                return _FakeCursor(rows)
            if "FROM capstone_thread_attempts" in norm:
                return _FakeCursor([{"submission_snapshot": {}}])
            if "event_type='command_accepted'" in norm:
                return _FakeCursor([])
            if "event_type='result_projection_part'" in norm:
                return _FakeCursor([])
            raise AssertionError(f"Unexpected SQL: {norm}")

    @contextmanager
    def fake_connect():
        nonlocal connect_calls
        connect_calls += 1
        yield _FakeConn()

    pg_facade = SimpleNamespace(
        snapshot=lambda tid: stored_snapshot,
        _connect=fake_connect,
        _event_from_row=lambda row: row,
        _material_objects=None,
    )

    page = product_index(pg_facade, thread_id, limit=32)
    assert connect_calls == 1
    natives = [item for item in page["products"] if item["ref"]["origin"] == "native_file"]
    assert [(item["source"]["file_name"], item["lineage"]["version_ordinal"], item["lineage"]["is_current"]) for item in natives] == [
        ("ranking_v2.csv", 2, True),
        ("ranking.csv", 1, False),
    ]
    current_page = product_index(pg_facade, thread_id, current_only=True, limit=32)
    assert connect_calls == 2
    assert len(current_page["products"]) == 1
    assert current_page["products"][0]["source"]["file_name"] == "ranking_v2.csv"
    assert current_page["products"][0]["lineage"]["is_current"] is True

