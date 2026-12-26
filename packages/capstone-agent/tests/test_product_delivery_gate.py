"""Tests for PD6 answer-primary-table consistency terminal gate."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace

import openpyxl
import pytest

from capstone_agent.artifacts import MemoryObjectStore
from capstone_agent.intent_runtime import IntentRuntimeFactory
from capstone_agent.native_product_roles import file_artifact_id
from capstone_agent.pi_delegation import PiTaskResult
from capstone_agent.product_delivery_gate import (
    _xlsx_zip_fallback_nonempty,
    detect_table_delivery_claim,
    evaluate_table_delivery_gate,
    verify_table_artifact_nonempty,
    verify_table_bytes_nonempty,
)
from capstone_agent.request_intent import IntentDecision, IntentEngineIdentity
from capstone_agent.thread_worker import _run_claimed_attempt
from test_intent_runtime import claim as base_claim

HARNESS_VERIFICATION_DIR = Path(__file__).resolve().parents[3] / "tools" / "harness_verification"
if str(HARNESS_VERIFICATION_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_VERIFICATION_DIR))

from trace_check import check_product_delivery_events  # noqa: E402


def _write_csv(path: Path, text: str, encoding: str = "utf-8") -> tuple[Path, str, int]:
    data = text.encode(encoding)
    path.write_bytes(data)
    return path, sha256(data).hexdigest(), len(data)


def _write_xlsx(path: Path, rows: list[list[object]]) -> tuple[Path, str, int]:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    for row in rows:
        ws.append(row)
    wb.save(path)
    wb.close()
    data = path.read_bytes()
    return path, sha256(data).hexdigest(), len(data)


# ---------------------------------------------------------------------------
# Unit tests: Task 6 core scenarios (brief Steps 1.1 - 1.5)
# ---------------------------------------------------------------------------


def test_claimed_csv_with_zero_artifacts_is_limited():
    result = evaluate_table_delivery_gate(
        requires_table_delivery=False,
        answer_text="已完成计算，已生成 `station_max_peak_valley_ranking.csv`。",
        published_artifacts=[],
        verified_table_ids=set(),
        verified_prior_reuse_refs=[],
    )
    assert result["status"] == "limited"
    assert result["limitation_code"] == "missing_required_primary_table"
    assert isinstance(result["limitation_message"], str) and result["limitation_message"].strip()


def test_prior_reuse_verification_statement_with_verified_refs_completes():
    answer = "已按上一轮交付表核对，无需补列、未做任何修改。"
    assert detect_table_delivery_claim(answer) is False

    result = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text=answer,
        published_artifacts=[],
        verified_table_ids=set(),
        verified_prior_reuse_refs=[
            {
                "product_id": "product_prev_table_1",
                "artifact_id": "art_prev_table_1",
                "verified": True,
            }
        ],
    )
    assert result == {
        "status": "completed",
        "limitation_code": None,
        "limitation_message": None,
    }


def test_requires_table_delivery_with_verified_nonempty_primary_csv_completes(tmp_path: Path):
    csv_path, digest, size = _write_csv(
        tmp_path / "station_max_peak_valley_ranking.csv",
        "rank,station,peak_valley_diff\n1,StationA,123.4\n",
    )
    assert verify_table_artifact_nonempty(csv_path, digest) is True

    art_id = "file-abc123-" + digest
    result = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="已生成 `station_max_peak_valley_ranking.csv`，共 1 个场站。",
        published_artifacts=[
            {
                "artifact_id": art_id,
                "file_name": "station_max_peak_valley_ranking.csv",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest,
                "size_bytes": size,
            }
        ],
        verified_table_ids={art_id},
        verified_prior_reuse_refs=[],
    )
    assert result == {
        "status": "completed",
        "limitation_code": None,
        "limitation_message": None,
    }


def test_requires_table_delivery_with_header_only_csv_is_limited(tmp_path: Path):
    csv_path, digest, size = _write_csv(
        tmp_path / "station_max_peak_valley_ranking.csv",
        "rank,station,peak_valley_diff\n",
    )
    assert verify_table_artifact_nonempty(csv_path, digest) is False

    art_id = "file-headeronly-" + digest
    verified_ids = {art_id} if verify_table_artifact_nonempty(csv_path, digest) else set()
    result = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="已生成 `station_max_peak_valley_ranking.csv`。",
        published_artifacts=[
            {
                "artifact_id": art_id,
                "file_name": "station_max_peak_valley_ranking.csv",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest,
                "size_bytes": size,
            }
        ],
        verified_table_ids=verified_ids,
        verified_prior_reuse_refs=[],
    )
    assert result["status"] == "limited"
    assert result["limitation_code"] == "missing_required_primary_table"
    assert result["limitation_message"]


def test_plain_prose_qa_completes():
    result = evaluate_table_delivery_gate(
        requires_table_delivery=False,
        answer_text="峰谷差是指统计窗口内最大有功功率与最小有功功率的差值。",
        published_artifacts=[],
        verified_table_ids=set(),
        verified_prior_reuse_refs=[],
    )
    assert result == {
        "status": "completed",
        "limitation_code": None,
        "limitation_message": None,
    }


# ---------------------------------------------------------------------------
# Unit tests: verify_table_artifact_nonempty edge cases
# ---------------------------------------------------------------------------


def test_verify_table_artifact_nonempty_csv_and_xlsx_edge_cases(tmp_path: Path):
    # Valid non-empty XLSX active sheet
    xlsx_ok, digest_ok, _ = _write_xlsx(
        tmp_path / "ranking.xlsx",
        [["rank", "station"], [1, "StationA"]],
    )
    assert verify_table_artifact_nonempty(xlsx_ok, digest_ok) is True

    # Mismatched SHA-256 fails
    assert verify_table_artifact_nonempty(xlsx_ok, "0" * 64) is False

    # Empty XLSX active sheet fails
    xlsx_empty, digest_empty, _ = _write_xlsx(tmp_path / "empty.xlsx", [])
    assert verify_table_artifact_nonempty(xlsx_empty, digest_empty) is False

    # Corrupt XLSX bytes fail
    bad_xlsx = tmp_path / "corrupt.xlsx"
    bad_xlsx.write_bytes(b"not a zip archive at all")
    assert verify_table_artifact_nonempty(bad_xlsx, sha256(b"not a zip archive at all").hexdigest()) is False

    # GB18030 CSV with header + data passes
    gb_csv, gb_digest, _ = _write_csv(
        tmp_path / "gb18030_ranking.csv",
        "排名,场站,峰谷差\n1,华东一号站,88.5\n",
        encoding="gb18030",
    )
    assert verify_table_artifact_nonempty(gb_csv, gb_digest) is True

    # CSV with header + blank whitespace rows only fails
    blank_csv, blank_digest, _ = _write_csv(
        tmp_path / "blank_rows.csv",
        "rank,station\n   \n,\n\n",
    )
    assert verify_table_artifact_nonempty(blank_csv, blank_digest) is False

    # Non-table suffix fails
    md_file = tmp_path / "report.md"
    md_file.write_text("# Report\nrow1\n", encoding="utf-8")
    assert verify_table_artifact_nonempty(md_file, sha256(md_file.read_bytes()).hexdigest()) is False

    # Missing file fails
    assert verify_table_artifact_nonempty(tmp_path / "missing.csv", "a" * 64) is False


# ---------------------------------------------------------------------------
# Unit tests: detect_table_delivery_claim structural checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "已生成 `station_max_peak_valley_ranking.csv`。",
        "结果已导出为 output/station_ranking.xlsx，请查收。",
        "已保存主交付表 station_ranking.csv（共 16 行）。",
        "已更新并写入 `summary_v2.csv`。",
        "Generated `station_ranking.csv` with 16 stations.",
        "Saved final results to ranking.xlsx.",
        "已生成以下交付文件：\n- `station_ranking.csv`",
        "已生成以下交付文件：\n- summary.md\n- station_ranking.csv",
        "未修改原始输入 raw_01.csv，已生成 station_ranking.csv。",
        "Read raw.csv. Generated ranking.csv.",
        "已生成 合并.csv",
    ],
)
def test_detect_table_delivery_claim_positive_cases(text: str):
    assert detect_table_delivery_claim(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "已按上一轮交付表核对，无需补列、未做任何修改。",
        "已按上一轮交付表 `station_ranking.csv` 核对，无需补列、未做任何修改。",
        "上一轮已生成的 station_ranking.csv 已包含设备列，无需补列。",
        "未生成 `station_ranking.csv`，继续沿用上一轮结果表。",
        "未生成并导出了 report.csv",
        "未修改且已保存的 old.csv",
        "沿用上一轮 `station_ranking.csv`，本轮未修改该文件。",
        "由于权限受限，未能生成 `station_ranking.csv`。",
        "已读取原始文件 raw_01.csv 并更新了文字说明。",
        "No ranking.csv was generated.",
        "Did not generate `station_ranking.csv`; previous table remains unchanged.",
        "The file `station_ranking.xlsx` is unchanged from the prior turn.",
        "The previous turn generated station_ranking.csv and no edits were needed.",
        "Read raw.csv. Updated the narrative text.",
        "已生成以下交付文件：\n- summary.md\n\n- raw_01.csv",
        "已生成以下交付文件：\n以下为输入文件：\n- raw_01.csv",
        "已生成以下交付文件：\n- 未生成 extra.csv\n- raw_01.csv",
        "已读取原始输入文件 `station_01.csv`，共包含 86400 行采样数据。",
        "请说明 CSV 表格的计算口径。",
        "",
    ],
)
def test_detect_table_delivery_claim_negative_cases(text: str):
    assert detect_table_delivery_claim(text) is False


# ---------------------------------------------------------------------------
# Unit tests: evaluate_table_delivery_gate invariants
# ---------------------------------------------------------------------------


def test_gate_rejects_running_primary_support_table_and_unverified_reuse():
    digest = "a" * 64
    art_id = "file-table-" + digest

    # Running primary does not satisfy PD6
    running_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="Done.",
        published_artifacts=[
            {
                "artifact_id": art_id,
                "file_name": "ranking.csv",
                "presentation_role": "primary",
                "source_status": "running",
                "sha256": digest,
                "size_bytes": 128,
            }
        ],
        verified_table_ids={art_id},
        verified_prior_reuse_refs=[],
    )
    assert running_res["status"] == "limited"

    # Support table does not satisfy PD6
    support_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="Done.",
        published_artifacts=[
            {
                "artifact_id": art_id,
                "file_name": "ranking.csv",
                "presentation_role": "support",
                "source_status": "completed",
                "sha256": digest,
                "size_bytes": 128,
            }
        ],
        verified_table_ids={art_id},
        verified_prior_reuse_refs=[],
    )
    assert support_res["status"] == "limited"

    # Unverified prior reuse ref does not satisfy PD6
    unverified_reuse_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="沿用上一轮表格。",
        published_artifacts=[],
        verified_table_ids=set(),
        verified_prior_reuse_refs=[{"product_id": "prod_1", "verified": False}],
    )
    assert unverified_reuse_res["status"] == "limited"

    # Non-table primary (report.md) does not satisfy requires_table_delivery=True
    md_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="Done.",
        published_artifacts=[
            {
                "artifact_id": art_id,
                "file_name": "report.md",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest,
                "size_bytes": 128,
            }
        ],
        verified_table_ids={art_id},
        verified_prior_reuse_refs=[],
    )
    assert md_res["status"] == "limited"


# ---------------------------------------------------------------------------
# End-to-end DelegatedRuntime + Harness + TraceCheck integration tests
# ---------------------------------------------------------------------------


class _StubRecognizer:
    identity = IntentEngineIdentity("fixture", "model", "config_pd6")

    def __init__(self, goals):
        self.goals = goals

    def recognize(self, request, control):
        source = request.to_document()
        return IntentDecision.from_document(
            {
                "schema": "capstone-intent-decision/1",
                "attempt_id": source["attempt_id"],
                "history_cutoff": source["history_cutoff"],
                "relationship": "independent",
                "goals": self.goals,
                "clarification": None,
            },
            request,
        )


class _StubContextSelector:
    identity = IntentEngineIdentity("fixture", "model", "context_pd6")

    def select(self, request, control):
        from capstone_agent.context_selection import ContextSelectionDecision

        control.checkpoint()
        source = request.to_document()
        return ContextSelectionDecision.from_document(
            {
                "schema": "capstone-context-selection-decision/1",
                "attempt_id": source["attempt_id"],
                "history_cutoff": source["history_cutoff"],
                "object_refs": [],
                "message_refs": [],
                "clarification_required": False,
                "clarification": None,
            },
            request,
        )


class _TableTestExecutor:
    identity = {"engine": "pi", "config_revision": "pd6-v1"}
    capability = {
        "capability_id": "general-pi",
        "enabled": True,
        "available": True,
        "task_schemas": ["capstone-pi-task/1", "capstone-pi-task/2"],
        "operations": ["answer", "rewrite", "external_lookup"],
    }

    def __init__(
        self,
        answer: str,
        files: dict[str, tuple[bytes, str | None]] | None = None,
        *,
        tool_events: list[dict] | None = None,
        record_resource_delivery: bool = False,
    ):
        self._answer = answer
        self._files = files or {}
        self._tool_events = list(tool_events or [])
        self._record_resource_delivery = record_resource_delivery
        self._by_host_id: dict[str, bytes] = {}

    def execute_with_resource_references(self, request, control, on_event, resource_reader, research_bridge=None):
        if self._record_resource_delivery and callable(getattr(resource_reader, "record_delivery", None)):
            for manifest in (request.native_context or {}).get("resource_manifests", ()):
                resource_reader.record_delivery(request.task_id, manifest)
        return self.execute(request, control, on_event)

    def execute(self, request, control, on_event):
        control.checkpoint()
        for event in self._tool_events:
            on_event(dict(event))
        artifacts = []
        for path, (data, role) in self._files.items():
            digest = sha256(data).hexdigest()
            host_id = file_artifact_id(path, digest)
            self._by_host_id[host_id] = data
            meta = {"path": path, "sha256": digest, "size_bytes": len(data)}
            if role is not None:
                meta["presentation_role"] = role
            artifacts.append(
                {
                    "artifact_id": host_id,
                    "task_id": request.task_id,
                    "parent_attempt_id": request.parent_attempt_id,
                    "kind": "workspace_file",
                    "metadata": meta,
                }
            )
        return PiTaskResult(
            request.task_id,
            request.parent_attempt_id,
            self.identity,
            "completed",
            self._answer,
            (),
            tuple(artifacts),
            {},
        )

    def read_artifact(self, task_id, artifact_id, *, expected_sha256=None, expected_size=None):
        return self._by_host_id[artifact_id]

    def cancel(self, task_id):
        return None


def _run_pd6_attempt(executor, *, submission_extra: dict | None = None, service=None, current=None):
    if service is None or current is None:
        service, current = base_claim()
        service.set_material_store(MemoryObjectStore())
    if submission_extra:
        objects = []
        if current.model_context is not None:
            objects.append(
                {
                    "object_id": current.model_context.id,
                    "model_id": current.model_context.model_id,
                    "model_revision": current.model_context.model_revision,
                    "implementation_family": current.model_context.implementation_family,
                }
            )
        base_submission = current.submission or {
            "objects": objects,
            "context_selection": {"include_refs": [], "exclude_refs": []},
            "input": {"kind": "text", "text": current.instruction},
        }
        merged_submission = {**base_submission, **submission_extra}
        current = replace(current, submission=merged_submission)
    goal = {
        "goal_id": "table-goal",
        "description": "Deliver table",
        "operation": "external_lookup",
        "message_refs": [],
        "object_refs": [],
        "capability_refs": ["general-pi"],
        "missing_requirements": [],
        "depends_on": [],
    }
    selected = IntentRuntimeFactory(
        lambda _: pytest.fail("Domain Pack should not run"),
        lambda: _StubRecognizer([goal]),
        lambda *_: pytest.fail("legacy Pi should not run"),
        general_executor=executor,
        context_selector_factory=lambda: _StubContextSelector(),
    )
    result = _run_claimed_attempt(
        service,
        selected,
        current,
        SimpleNamespace(check=lambda: None),
        30,
        None,
    )
    events = [ev.to_document() for ev in service.read_events(current.thread_id, 0).events]
    return result, current, events


def test_runtime_pd6_downgrades_claimed_csv_without_artifact_and_passes_trace_check():
    executor = _TableTestExecutor(
        answer="已完成 16 站计算，已生成 `station_max_peak_valley_ranking.csv`。",
        files={},
    )
    result, current, events = _run_pd6_attempt(executor)

    assert result.status == "completed"
    assert result.admission is not None
    assert result.admission["mode"] == "limited"
    assert "missing_required_primary_table" in result.admission.get("diagnostic_codes", [])
    assert "station_max_peak_valley_ranking.csv" in (result.answer or "")

    observations = [
        ev for ev in events
        if ev["event_type"] == "validation_observation"
        and ev["payload"].get("stage") == "product_delivery_gate"
    ]
    assert len(observations) == 1
    assert observations[0]["visibility"] == "diagnostic"
    assert observations[0]["payload"]["status"] == "limited"
    assert observations[0]["payload"]["code"] == "missing_required_primary_table"

    completed_event = next(ev for ev in events if ev["event_type"] == "attempt_completed")
    assert completed_event["payload"]["delivery_status"] == "limited"
    assert completed_event["payload"]["limitation_code"] == "missing_required_primary_table"
    assert completed_event["payload"]["delivery_limitations"]

    violations = check_product_delivery_events(
        events,
        requires_table_attempts={current.attempt.attempt_id},
    )
    assert violations == []


def test_runtime_pd6_downgrades_header_only_primary_csv_and_preserves_artifact():
    executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (b"rank,station,diff\n", "primary"),
        },
    )
    result, current, events = _run_pd6_attempt(
        executor,
        submission_extra={"requires_table_delivery": True},
    )

    assert result.admission is not None
    assert result.admission["mode"] == "limited"
    assert "missing_required_primary_table" in result.admission.get("diagnostic_codes", [])

    published = [ev for ev in events if ev["event_type"] == "native_artifact_published"]
    assert len(published) == 1
    assert published[0]["payload"]["artifact"]["file_name"] == "station_max_peak_valley_ranking.csv"

    completed_event = next(ev for ev in events if ev["event_type"] == "attempt_completed")
    assert completed_event["payload"]["delivery_status"] == "limited"
    assert completed_event["payload"]["limitation_code"] == "missing_required_primary_table"

    observations = [
        ev for ev in events
        if ev["event_type"] == "validation_observation"
        and ev["payload"].get("stage") == "product_delivery_gate"
    ]
    assert len(observations) == 1
    assert observations[0]["payload"]["code"] == "missing_required_primary_table"

    violations = check_product_delivery_events(
        events,
        requires_table_attempts={current.attempt.attempt_id},
    )
    assert violations == []


def test_runtime_pd6_passes_valid_nonempty_primary_csv():
    executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`，排名第 1 为 StationA。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    result, current, events = _run_pd6_attempt(
        executor,
        submission_extra={"requires_table_delivery": True},
    )

    assert result.status == "completed"
    assert result.admission is not None
    assert result.admission["mode"] != "limited"

    completed_event = next(ev for ev in events if ev["event_type"] == "attempt_completed")
    assert completed_event["payload"].get("delivery_status") != "limited"
    assert "limitation_code" not in completed_event["payload"]

    observations = [
        ev for ev in events
        if ev["event_type"] == "validation_observation"
        and ev["payload"].get("stage") == "product_delivery_gate"
    ]
    assert observations == []

    violations = check_product_delivery_events(
        events,
        requires_table_attempts={current.attempt.attempt_id},
    )
    assert violations == []


def test_runtime_pd6_prior_verified_reuse_completes_and_passes_trace_check():
    # Turn 1: deliver valid non-empty primary CSV
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    service, claim1 = base_claim()
    service.set_material_store(MemoryObjectStore())
    res1, claim1, events1 = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    assert res1.status == "completed"
    assert res1.admission is not None and res1.admission["mode"] != "limited"

    published_art = next(
        ev["payload"]["artifact"]
        for ev in events1
        if ev["event_type"] == "native_artifact_published"
    )

    # Turn 2: read-only check reusing the verified prior table
    snap = service.snapshot(claim1.thread_id)
    receipt2 = service.submit_command(
        {
            "schema": "capstone-command/1",
            "command_id": "cmd_pd6_turn_2",
            "idempotency_key": "pd6_turn_2",
            "thread_id": claim1.thread_id,
            "run_id": claim1.run_id,
            "kind": "send_auto",
            "expected_event_seq": snap.last_event_seq,
            "payload": {"text": "核对上一轮结果表是否已包含所需列"},
        }
    )
    assert receipt2.status == "accepted"
    claim2 = service.claim_attempt("pd6-worker", 60)
    turn2_executor = _TableTestExecutor(
        answer="已按上一轮交付表核对，无需补列、未做任何修改。",
        files={},
    )
    res2, claim2, events2 = _run_pd6_attempt(
        turn2_executor,
        submission_extra={
            "requires_table_delivery": True,
            "_material_sources": [
                {
                    "file_name": published_art["file_name"],
                    "source_product": {
                        "ref": {
                            "schema": "capstone-product-ref/1",
                            "thread_id": claim1.thread_id,
                            "product_id": "product_turn1_table",
                            "origin": "native_file",
                            "scope": "instruction",
                            "event_seq": 1,
                            "revision": None,
                            "digest": published_art["sha256"],
                            "work_id": published_art.get("work_id"),
                            "attempt_id": claim1.attempt.attempt_id,
                            "producer_attempt_id": claim1.attempt.attempt_id,
                        },
                        "source_status": "completed",
                    },
                    "source_artifact": published_art,
                }
            ],
        },
        service=service,
        current=claim2,
    )

    assert res2.status == "completed"
    assert res2.admission is not None and res2.admission["mode"] != "limited"
    completed_events = [ev for ev in events2 if ev["event_type"] == "attempt_completed"]
    assert len(completed_events) == 2
    turn2_completed = completed_events[-1]
    assert turn2_completed["payload"].get("delivery_status") != "limited"
    assert turn2_completed["payload"]["reuse_verified_product"]["verified"] is True
    assert turn2_completed["payload"]["reuse_verified_product"]["artifact_id"] == published_art["artifact_id"]

    violations = check_product_delivery_events(
        events2,
        requires_table_attempts={claim1.attempt.attempt_id, claim2.attempt.attempt_id},
    )
    assert violations == []


# ---------------------------------------------------------------------------
# Review-finding regression tests (Critical 1-3, Important 4-7, Minor 8-9)
# ---------------------------------------------------------------------------


def _submit_followup_claim(service, thread_id: str, run_id: str, *, cmd_id: str, text: str):
    snap = service.snapshot(thread_id)
    receipt = service.submit_command(
        {
            "schema": "capstone-command/1",
            "command_id": cmd_id,
            "idempotency_key": cmd_id,
            "thread_id": thread_id,
            "run_id": run_id,
            "kind": "send_auto",
            "expected_event_seq": snap.last_event_seq,
            "payload": {"text": text},
        }
    )
    assert receipt.status == "accepted"
    return service.claim_attempt("pd6-worker", 60)


def test_verify_table_oversized_csv_field_triggers_csv_error_returns_false(tmp_path: Path):
    # >128 KiB single field exceeds Python's default csv.field_size_limit() (131072 bytes).
    oversized_text = "col1,col2\n" + ("a" * 140_000) + ",1\n"
    csv_path, digest, _ = _write_csv(tmp_path / "oversized.csv", oversized_text)
    data = csv_path.read_bytes()

    assert verify_table_bytes_nonempty(data, file_name="oversized.csv", expected_sha256=digest) is False
    assert verify_table_artifact_nonempty(csv_path, digest) is False

    # End-to-end runtime publication must not crash on oversized CSV field; downgrades cleanly.
    executor = _TableTestExecutor(
        answer="已生成 `oversized.csv`。",
        files={"oversized.csv": (data, "primary")},
    )
    result, current, events = _run_pd6_attempt(
        executor,
        submission_extra={"requires_table_delivery": True},
    )
    assert result.status == "completed"
    assert result.admission is not None and result.admission["mode"] == "limited"
    assert "missing_required_primary_table" in result.admission.get("diagnostic_codes", [])
    assert check_product_delivery_events(events, requires_table_attempts={current.attempt.attempt_id}) == []


def test_verify_table_rejects_invalid_binary_bytes_without_nul_and_late_nul(tmp_path: Path):
    # Invalid UTF-8 and invalid GB18030 bytes containing '\n' and no '\x00'.
    bad_binary = b"\xff\x80\xff\n\xff\x80\xff\n"
    bad_digest = sha256(bad_binary).hexdigest()
    bad_path = tmp_path / "binary.csv"
    bad_path.write_bytes(bad_binary)

    assert verify_table_artifact_nonempty(bad_path, bad_digest) is False
    assert verify_table_bytes_nonempty(bad_binary, file_name="binary.csv", expected_sha256=bad_digest) is False

    # Valid header+row in first 4096 bytes, followed by NUL byte at offset > 4096 within 1 MiB sample.
    late_nul = b"rank,station\n1,StationA\n" + (b"2,StationB\n" * 450) + b"\x003,StationC\n"
    assert len(late_nul) > 4096
    late_digest = sha256(late_nul).hexdigest()
    late_path = tmp_path / "late_nul.csv"
    late_path.write_bytes(late_nul)

    assert verify_table_artifact_nonempty(late_path, late_digest) is False
    assert verify_table_bytes_nonempty(late_nul, file_name="late_nul.csv", expected_sha256=late_digest) is False


def test_gate_rejects_multiple_terminal_primary_artifacts():
    digest_a = "a" * 64
    digest_b = "b" * 64
    art_a = "file-a-" + digest_a
    art_b = "file-b-" + digest_b

    # 1 verified primary CSV + 1 unverified primary CSV -> limited
    two_csv_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="已生成 `ranking.csv`。",
        published_artifacts=[
            {
                "artifact_id": art_a,
                "file_name": "ranking.csv",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest_a,
                "size_bytes": 128,
            },
            {
                "artifact_id": art_b,
                "file_name": "extra.csv",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest_b,
                "size_bytes": 128,
            },
        ],
        verified_table_ids={art_a},
        verified_prior_reuse_refs=[],
    )
    assert two_csv_res["status"] == "limited"
    assert two_csv_res["limitation_code"] == "missing_required_primary_table"

    # 1 verified primary CSV + 1 primary Markdown -> limited
    csv_and_md_res = evaluate_table_delivery_gate(
        requires_table_delivery=True,
        answer_text="已生成 `ranking.csv`。",
        published_artifacts=[
            {
                "artifact_id": art_a,
                "file_name": "ranking.csv",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest_a,
                "size_bytes": 128,
            },
            {
                "artifact_id": art_b,
                "file_name": "report.md",
                "presentation_role": "primary",
                "source_status": "completed",
                "sha256": digest_b,
                "size_bytes": 256,
            },
        ],
        verified_table_ids={art_a},
        verified_prior_reuse_refs=[],
    )
    assert csv_and_md_res["status"] == "limited"
    assert csv_and_md_res["limitation_code"] == "missing_required_primary_table"


def test_verify_published_table_artifact_fail_closed_when_durable_store_fails():
    from capstone_agent.delegated_runtime import DelegatedRuntime

    csv_bytes = b"rank,station\n1,StationA\n"
    digest = sha256(csv_bytes).hexdigest()
    artifact = {
        "thread_id": "thread_1",
        "attempt_id": "attempt_1",
        "task_id": "task_1",
        "artifact_id": "file-1-" + digest,
        "host_artifact_id": "host-1",
        "file_name": "ranking.csv",
        "sha256": digest,
        "size_bytes": len(csv_bytes),
    }

    class _FailingStore:
        def iter_bytes(self, key, *, chunk_size=65536):
            raise OSError("durable store unavailable")

        def get(self, key, max_bytes=None):
            return None

    executor_calls: list[str] = []

    class _FallbackExecutor:
        def read_artifact(self, task_id, artifact_id, *, expected_sha256=None, expected_size=None):
            executor_calls.append(artifact_id)
            return csv_bytes

    runtime = object.__new__(DelegatedRuntime)
    runtime._artifact_store = _FailingStore()
    runtime._executor = _FallbackExecutor()

    # Durable store is configured and failed -> must fail closed, never falling back to executor.
    assert runtime._verify_published_table_artifact(artifact) is False
    assert executor_calls == []

    # When durable store is None -> fallback to executor is permitted.
    runtime._artifact_store = None
    assert runtime._verify_published_table_artifact(artifact) is True
    assert executor_calls == ["host-1"]


def test_xlsx_zip_fallback_resolves_active_sheet_and_shared_strings(tmp_path: Path):
    import zipfile

    # Case 1: Sheet 1 non-empty, Sheet 2 empty, Sheet 2 is active (activeTab=1) -> False.
    wb1 = openpyxl.Workbook()
    ws1 = wb1.active
    assert ws1 is not None
    ws1.title = "First"
    ws1.append(["rank", "station"])
    ws1.append([1, "StationA"])
    ws2 = wb1.create_sheet("Second")
    wb1.active = ws2
    p1 = tmp_path / "active_empty.xlsx"
    wb1.save(p1)
    wb1.close()
    assert _xlsx_zip_fallback_nonempty(p1) is False

    # Case 2: Sheet 1 empty, Sheet 2 non-empty, Sheet 2 is active (activeTab=1) -> True.
    wb2 = openpyxl.Workbook()
    ws1 = wb2.active
    assert ws1 is not None
    ws1.title = "First"
    ws2 = wb2.create_sheet("Second")
    ws2.append(["rank", "station"])
    ws2.append([1, "StationB"])
    wb2.active = ws2
    p2 = tmp_path / "active_nonempty.xlsx"
    wb2.save(p2)
    wb2.close()
    assert _xlsx_zip_fallback_nonempty(p2) is True

    # Case 3: Active sheet references shared string 0 = "   " (whitespace only) -> False.
    p3 = tmp_path / "whitespace_shared_string.xlsx"
    with zipfile.ZipFile(p3, "w") as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<bookViews><workbookView activeTab="0"/></bookViews>'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">'
            "<si><t>   </t></si>"
            "<si><t>StationA</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c></row></sheetData>'
            "</worksheet>",
        )
    assert _xlsx_zip_fallback_nonempty(p3) is False

    # Case 4: Active sheet references shared string 1 = "StationA" -> True.
    p4 = tmp_path / "nonempty_shared_string.xlsx"
    with zipfile.ZipFile(p4, "w") as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<bookViews><workbookView activeTab="0"/></bookViews>'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">'
            "<si><t>   </t></si>"
            "<si><t>StationA</t></si>"
            "</sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="s"><v>1</v></c></row></sheetData>'
            "</worksheet>",
        )
    assert _xlsx_zip_fallback_nonempty(p4) is True


def _configure_native_executor(executor):
    from test_native_pack_preparation import executor as resource_executor

    executor.capability = {
        **executor.capability,
        "resource_profiles": resource_executor().capability["resource_profiles"],
        "native_tools": ["read", "bash", "edit", "write"],
        "native_builtin_tools": ["read", "bash", "edit", "write"],
        "native_context_schemas": ["capstone-native-context/1"],
    }
    return executor


def _work_service(executor, thread_id: str, existing=None):
    from capstone_agent.thread_service import InMemoryThreadService
    from test_thread_postgres import _snapshot

    _configure_native_executor(executor)
    snapshot = replace(
        _snapshot(thread_id),
        active_model_context=None,
        active_grid_page_id=None,
        minimum_protocol_version=2,
    )
    if existing is None:
        service = InMemoryThreadService(snapshot)
    else:
        service = existing
        service.create_thread(snapshot)
    service.set_native_executor(executor)
    service.set_material_store(MemoryObjectStore())
    return service


def _claim_work_turn(service, thread_id: str, *, key: str, text: str, work_id: str | None = None):
    from test_thread_work_execution import command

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
    return service.claim_attempt("pd6-worker", 60, "native")


def test_runtime_pd6_turn2_invalid_primary_csv_does_not_hide_turn1_lineage():
    # Turn 1: deliver valid non-empty primary CSV in a Work-bound thread
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    thread_id = "thr_pd6_lineage_turn2"
    service = _work_service(turn1_executor, thread_id)
    claim1 = _claim_work_turn(service, thread_id, key="pd6_lin_1", text="生成主交付表")
    assert claim1.task_context is not None
    work_id = claim1.task_context.binding.work_id
    res1, claim1, _ = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    assert res1.status == "completed"
    assert res1.admission is not None and res1.admission["mode"] != "limited"

    # Turn 2: NO explicit requires_table_delivery and NO file-delivery claim in prose,
    # but writes an invalid header-only primary CSV that supersedes Turn 1's current version.
    claim2 = _claim_work_turn(
        service,
        thread_id,
        key="pd6_lin_2",
        text="重新计算并更新结果",
        work_id=work_id,
    )
    turn2_executor = _configure_native_executor(
        _TableTestExecutor(
            answer="已完成本轮更新。",
            files={
                "station_max_peak_valley_ranking.csv": (b"rank,station,diff\n", "primary"),
            },
        )
    )
    res2, claim2, events2 = _run_pd6_attempt(
        turn2_executor,
        service=service,
        current=claim2,
    )
    assert res2.status == "completed"
    assert res2.admission is not None and res2.admission["mode"] == "limited"
    assert "missing_required_primary_table" in res2.admission.get("diagnostic_codes", [])
    completed_events = [ev for ev in events2 if ev["event_type"] == "attempt_completed"]
    assert completed_events[-1]["payload"]["delivery_status"] == "limited"
    assert completed_events[-1]["payload"]["requires_table_delivery"] is True
    assert check_product_delivery_events(
        events2,
        requires_table_attempts={claim1.attempt.attempt_id, claim2.attempt.attempt_id},
    ) == []


def test_runtime_pd6_support_csv_in_material_sources_not_admitted_as_prior_reuse():
    # Turn 1 publishes a support CSV (NOT primary).
    turn1_executor = _TableTestExecutor(
        answer="中间汇总已完成。",
        files={
            "intermediate_stats.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "support",
            ),
        },
    )
    service, claim1 = base_claim()
    service.set_material_store(MemoryObjectStore())
    _, claim1, events1 = _run_pd6_attempt(
        turn1_executor,
        service=service,
        current=claim1,
    )
    support_art = next(
        ev["payload"]["artifact"]
        for ev in events1
        if ev["event_type"] == "native_artifact_published"
    )
    assert support_art["presentation_role"] == "support"

    claim2 = _submit_followup_claim(
        service,
        claim1.thread_id,
        claim1.run_id,
        cmd_id="cmd_pd6_support_reuse",
        text="核对上一轮结果表",
    )
    turn2_executor = _TableTestExecutor(
        answer="已按上一轮交付表核对，无需补列、未做任何修改。",
        files={},
    )
    res2, claim2, events2 = _run_pd6_attempt(
        turn2_executor,
        submission_extra={
            "requires_table_delivery": True,
            "_material_sources": [
                {
                    "file_name": support_art["file_name"],
                    "source_product": {
                        "ref": {
                            "schema": "capstone-product-ref/1",
                            "thread_id": claim1.thread_id,
                            "product_id": "product_turn1_support",
                            "origin": "native_file",
                            "scope": "instruction",
                            "event_seq": 1,
                            "revision": None,
                            "digest": support_art["sha256"],
                            "work_id": support_art.get("work_id"),
                            "attempt_id": claim1.attempt.attempt_id,
                            "producer_attempt_id": claim1.attempt.attempt_id,
                        },
                        "source_status": "completed",
                    },
                    "source_artifact": support_art,
                }
            ],
        },
        service=service,
        current=claim2,
    )
    assert res2.admission is not None and res2.admission["mode"] == "limited"
    assert "missing_required_primary_table" in res2.admission.get("diagnostic_codes", [])
    turn2_completed = [ev for ev in events2 if ev["event_type"] == "attempt_completed"][-1]
    assert turn2_completed["payload"]["delivery_status"] == "limited"
    assert "reuse_verified_product" not in turn2_completed["payload"]
    assert check_product_delivery_events(events2, requires_table_attempts={claim2.attempt.attempt_id}) == []


def test_runtime_pd6_failed_bash_turn_does_not_auto_fabricate_reuse():
    # Turn 1 delivers valid non-empty primary CSV
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    service, claim1 = base_claim()
    service.set_material_store(MemoryObjectStore())
    res1, claim1, events1 = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    assert res1.status == "completed"
    published_art = next(
        ev["payload"]["artifact"]
        for ev in events1
        if ev["event_type"] == "native_artifact_published"
    )

    # Turn 2 executes a failed bash recomputation with prior table in both
    # _material_sources and _continuation_artifacts. Must NOT auto-fabricate reuse!
    claim2 = _submit_followup_claim(
        service,
        claim1.thread_id,
        claim1.run_id,
        cmd_id="cmd_pd6_failed_bash",
        text="重新计算并补充新指标列",
    )
    turn2_executor = _TableTestExecutor(
        answer="未能完成重新计算，未生成新表。",
        files={},
        tool_events=[
            {"type": "tool_execution_start", "tool_call_id": "call_bash_1", "tool_name": "bash"},
            {"type": "tool_execution_end", "tool_call_id": "call_bash_1", "tool_name": "bash", "is_error": True},
        ],
    )
    res2, claim2, events2 = _run_pd6_attempt(
        turn2_executor,
        submission_extra={
            "requires_table_delivery": True,
            "_material_sources": [
                {
                    "file_name": published_art["file_name"],
                    "source_product": {
                        "ref": {
                            "schema": "capstone-product-ref/1",
                            "thread_id": claim1.thread_id,
                            "product_id": "product_turn1_table",
                            "origin": "native_file",
                            "scope": "instruction",
                            "event_seq": 1,
                            "revision": None,
                            "digest": published_art["sha256"],
                            "work_id": published_art.get("work_id"),
                            "attempt_id": claim1.attempt.attempt_id,
                            "producer_attempt_id": claim1.attempt.attempt_id,
                        },
                        "source_status": "completed",
                    },
                    "source_artifact": published_art,
                }
            ],
        },
        service=service,
        current=claim2,
    )
    assert res2.admission is not None and res2.admission["mode"] == "limited"
    assert "missing_required_primary_table" in res2.admission.get("diagnostic_codes", [])
    turn2_completed = [ev for ev in events2 if ev["event_type"] == "attempt_completed"][-1]
    assert turn2_completed["payload"]["delivery_status"] == "limited"
    assert "reuse_verified_product" not in turn2_completed["payload"]
    assert check_product_delivery_events(
        events2,
        requires_table_attempts={claim1.attempt.attempt_id, claim2.attempt.attempt_id},
    ) == []


@pytest.mark.parametrize("observation", ["delivered", "started", "unrelated", "failed"])
def test_runtime_pd6_continuation_artifacts_readonly_inspection_admitted_and_passes_trace_check(observation):
    _check_continuation_delivery(observation, "thr_pd6_cont_readonly")


def _check_continuation_delivery(observation, thread_id, existing=None):
    # Turn 1 delivers valid non-empty primary CSV in a Work-bound thread
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    service = _work_service(turn1_executor, thread_id, existing)
    claim1 = _claim_work_turn(service, thread_id, key="pd6_cont_1", text="生成主交付表")
    assert claim1.task_context is not None
    work_id = claim1.task_context.binding.work_id
    res1, claim1, events1 = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    assert res1.status == "completed"
    published_art = next(
        ev["payload"]["artifact"]
        for ev in events1
        if ev["event_type"] == "native_artifact_published"
    )

    # Turn 2: genuine read-only verification turn inspecting prior primary table from
    # _continuation_artifacts (auto-populated by freeze_material_submission, NO _material_sources).
    claim2 = _claim_work_turn(
        service,
        thread_id,
        key="pd6_cont_2",
        text="核对上一轮结果表是否包含所需列",
        work_id=work_id,
    )
    assert claim2.submission is not None
    assert any(
        art.get("artifact_id") == published_art["artifact_id"]
        for art in claim2.submission.get("_continuation_artifacts", ())
    )
    turn2_executor = _configure_native_executor(
        _TableTestExecutor(
            answer="已按上一轮交付表核对，无需补列、未做任何修改。",
            files={},
            tool_events=[
                {"type": "tool_execution_start", "tool_call_id": "call_read_1", "tool_name": "agent_resource_read"},
                {"type": "tool_execution_end", "tool_call_id": "call_read_1", "tool_name": "agent_resource_read", "is_error": observation == "failed"},
            ][:1 if observation == "started" else 2],
            record_resource_delivery=observation == "delivered",
        )
    )
    res2, claim2, events2 = _run_pd6_attempt(
        turn2_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim2,
    )
    assert res2.status == "completed"
    turn2_completed = [ev for ev in events2 if ev["event_type"] == "attempt_completed"][-1]
    if observation != "delivered":
        # A tool notification is never a delivery receipt, even a successful one.
        assert res2.admission is not None and res2.admission["mode"] == "limited"
        assert "reuse_verified_product" not in turn2_completed["payload"]
        assert not any(ev["event_type"] == "historical_input_delivered" for ev in events2)
        return
    assert res2.admission is not None and res2.admission["mode"] != "limited"
    assert turn2_completed["payload"].get("delivery_status") != "limited"
    assert turn2_completed["payload"]["reuse_verified_product"]["verified"] is True
    assert turn2_completed["payload"]["reuse_verified_product"]["artifact_id"] == published_art["artifact_id"]
    assert any(ev["event_type"] == "historical_input_delivered" for ev in events2)
    assert check_product_delivery_events(
        events2,
        requires_table_attempts={claim1.attempt.attempt_id, claim2.attempt.attempt_id},
    ) == []


def test_harness_filters_invalid_reuse_refs_from_gate():
    from capstone_agent.harness import AdmittedAttemptAnswer, HarnessAttemptRunner

    class _InvalidReuseRuntime:
        runtime_name = "test-pd6-harness"
        runtime_mode = "test"

        def __init__(self, reuse_refs):
            self.product_delivery_gate = {
                "status": "completed",
                "limitation_code": None,
                "limitation_message": None,
                "requires_table_delivery": False,
                "claims_file_delivery": False,
                "verified_prior_reuse_refs": reuse_refs,
            }

        def start(self) -> None:
            return None

        def prompt(self, question: str, *, on_event, correlation_id=None, on_heartbeat=None) -> str:
            return "已完成核对。"

        def admit_attempt(self, claim, answer, result_refs, evidence_refs, tool_events):
            return AdmittedAttemptAnswer(answer, "offline_information", "general_knowledge")

        def stop(self) -> None:
            return None

    # All invalid entries -> neither verified_prior_reuse_refs nor reuse_verified_product is set.
    service1, current1 = base_claim()
    service1.set_material_store(MemoryObjectStore())
    res1 = HarnessAttemptRunner(
        service1,
        _InvalidReuseRuntime([{"product_id": "prod_invalid", "verified": False}, {}]),
    ).run(replace(current1, kind="run_analysis"))
    assert res1.status == "completed"
    events1 = [ev.to_document() for ev in service1.read_events(current1.thread_id, 0).events]
    completed1 = next(ev for ev in events1 if ev["event_type"] == "attempt_completed")
    assert "verified_prior_reuse_refs" not in completed1["payload"]
    assert "reuse_verified_product" not in completed1["payload"]

    # Mixed invalid + valid -> only valid ref is retained and promoted.
    service2, current2 = base_claim()
    service2.set_material_store(MemoryObjectStore())
    res2 = HarnessAttemptRunner(
        service2,
        _InvalidReuseRuntime([
            {"product_id": "prod_invalid", "verified": False},
            {},
            {"product_id": "prod_valid", "verified": True},
        ]),
    ).run(replace(current2, kind="run_analysis"))
    assert res2.status == "completed"
    events2 = [ev.to_document() for ev in service2.read_events(current2.thread_id, 0).events]
    completed2 = next(ev for ev in events2 if ev["event_type"] == "attempt_completed")
    assert completed2["payload"]["verified_prior_reuse_refs"] == [
        {"product_id": "prod_valid", "verified": True}
    ]
    assert completed2["payload"]["reuse_verified_product"] == {
        "product_id": "prod_valid",
        "verified": True,
    }


# ---------------------------------------------------------------------------
# Final review regression tests (Important 1-4, Minor 2 & 4)
# ---------------------------------------------------------------------------


def test_runtime_pd2_demotion_in_local_terminal_artifact_tracking_avoids_pd6_misfire():
    # Executor emits two distinct terminal primary artifacts in one attempt
    # (valid primary CSV + second primary Markdown). The ledger demotes the
    # second primary to support via PD2; local tracking must match so PD6 does
    # NOT falsely see 2 primaries and downgrade a valid delivery to limited.
    executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
            "summary_notes.md": (
                b"# Summary\nStationA is top.\n",
                "primary",
            ),
        },
    )
    result, current, events = _run_pd6_attempt(
        executor,
        submission_extra={"requires_table_delivery": True},
    )
    assert result.status == "completed"
    assert result.admission is not None
    assert result.admission["mode"] != "limited"

    published = [
        ev["payload"]["artifact"]
        for ev in events
        if ev["event_type"] == "native_artifact_published"
    ]
    roles_by_name = {art["file_name"]: art.get("presentation_role") for art in published}
    assert roles_by_name == {
        "station_max_peak_valley_ranking.csv": "primary",
        "summary_notes.md": "support",
    }

    completed_event = next(ev for ev in events if ev["event_type"] == "attempt_completed")
    assert completed_event["payload"].get("delivery_status") != "limited"
    assert "limitation_code" not in completed_event["payload"]
    assert check_product_delivery_events(
        events,
        requires_table_attempts={current.attempt.attempt_id},
    ) == []


def test_has_prior_primary_table_lineage_does_not_truncate_beyond_32_items():
    # Turn 1 publishes a valid primary CSV; Turn 2 publishes >35 distinct
    # support/non-table items ahead of Turn 1's primary:table entry;
    # Turn 3 (no explicit flag, no prose file claim) writes a header-only CSV
    # and must STILL detect the Turn 1 primary:table lineage without truncation!
    thread_id = "thr_pd6_lineage_gt35"
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
        },
    )
    service = _work_service(turn1_executor, thread_id)
    claim1 = _claim_work_turn(service, thread_id, key="pd6_gt35_1", text="生成主交付表")
    assert claim1.task_context is not None
    work_id = claim1.task_context.binding.work_id
    res1, claim1, _ = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    assert res1.status == "completed"

    # Turn 2 publishes 36 distinct support files (exceeding the old 32-item page cap).
    support_files = {
        f"aux_note_{idx:02d}.txt": (f"note {idx}\n".encode(), "support")
        for idx in range(36)
    }
    claim2 = _claim_work_turn(
        service,
        thread_id,
        key="pd6_gt35_2",
        text="保存补充过程记录",
        work_id=work_id,
    )
    turn2_executor = _configure_native_executor(
        _TableTestExecutor(answer="已保存补充记录。", files=support_files)
    )
    res2, claim2, _ = _run_pd6_attempt(
        turn2_executor,
        service=service,
        current=claim2,
    )
    assert res2.status == "completed"

    # Turn 3: no explicit requires_table_delivery, no csv token in instruction,
    # writes an invalid header-only CSV -> must still find Turn 1 primary:table lineage!
    claim3 = _claim_work_turn(
        service,
        thread_id,
        key="pd6_gt35_3",
        text="重新计算并更新结果",
        work_id=work_id,
    )
    observed_requests: list[object] = []

    class _CapturingExecutor(_TableTestExecutor):
        def execute(self, request, control, on_event):
            observed_requests.append(request)
            return super().execute(request, control, on_event)

    turn3_executor = _configure_native_executor(
        _CapturingExecutor(
            answer="已完成本轮更新。",
            files={"station_max_peak_valley_ranking.csv": (b"rank,station,diff\n", "primary")},
        )
    )
    res3, claim3, events3 = _run_pd6_attempt(
        turn3_executor,
        service=service,
        current=claim3,
    )
    assert len(observed_requests) == 1
    assert observed_requests[0].requires_table_delivery is True
    assert res3.admission is not None and res3.admission["mode"] == "limited"
    assert "missing_required_primary_table" in res3.admission.get("diagnostic_codes", [])
    completed_events = [ev for ev in events3 if ev["event_type"] == "attempt_completed"]
    assert completed_events[-1]["payload"]["requires_table_delivery"] is True
    assert check_product_delivery_events(
        events3,
        requires_table_attempts={claim1.attempt.attempt_id, claim3.attempt.attempt_id},
    ) == []


def test_delegated_runtime_sets_request_requires_table_delivery_from_structural_signals():
    # Instruction mentioning .csv/.xlsx format token sets requires_table_delivery=True
    # on PiTaskRequest without triggering PD6 failure on plain prose Q&A.
    observed: list[object] = []

    class _CapturingExecutor(_TableTestExecutor):
        def execute(self, request, control, on_event):
            observed.append(request)
            return super().execute(request, control, on_event)

    service1, claim1 = base_claim()
    service1.set_material_store(MemoryObjectStore())
    claim1 = replace(claim1, instruction="请导出 station_ranking.csv 结果表")
    _run_pd6_attempt(
        _CapturingExecutor(answer="已说明 CSV 口径。", files={}),
        service=service1,
        current=claim1,
    )
    assert len(observed) == 1
    assert observed[0].requires_table_delivery is True

    # Plain instruction without format token, explicit flag, or prior table lineage -> False.
    observed.clear()
    service2, claim2 = base_claim()
    service2.set_material_store(MemoryObjectStore())
    claim2 = replace(claim2, instruction="解释牛顿拉夫逊法潮流计算原理")
    _run_pd6_attempt(
        _CapturingExecutor(answer="牛顿拉夫逊法是一种迭代求解方法。", files={}),
        service=service2,
        current=claim2,
    )
    assert len(observed) == 1
    assert observed[0].requires_table_delivery is False


def test_explicit_reuse_ref_crosschecks_ledger_primary_table_when_service_bound():
    # Turn 1 publishes a valid primary CSV and a support CSV.
    turn1_executor = _TableTestExecutor(
        answer="已生成 `station_max_peak_valley_ranking.csv`。",
        files={
            "station_max_peak_valley_ranking.csv": (
                b"rank,station,diff\n1,StationA,125.5\n",
                "primary",
            ),
            "aux_support.csv": (
                b"col\n1\n",
                "support",
            ),
        },
    )
    service, claim1 = base_claim()
    service.set_material_store(MemoryObjectStore())
    _, claim1, events1 = _run_pd6_attempt(
        turn1_executor,
        submission_extra={"requires_table_delivery": True},
        service=service,
        current=claim1,
    )
    published = [
        ev["payload"]["artifact"]
        for ev in events1
        if ev["event_type"] == "native_artifact_published"
    ]
    primary_art = next(a for a in published if a["file_name"] == "station_max_peak_valley_ranking.csv")
    support_art = next(a for a in published if a["file_name"] == "aux_support.csv")

    # Turn 2a: Forged artifact_id in explicit reuse_verified_product must be rejected.
    claim2a = _submit_followup_claim(
        service,
        claim1.thread_id,
        claim1.run_id,
        cmd_id="cmd_pd6_forged_reuse",
        text="核对上一轮结果表",
    )
    res2a, _, events2a = _run_pd6_attempt(
        _TableTestExecutor(answer="沿用上一轮结果表，未做修改。", files={}),
        submission_extra={
            "requires_table_delivery": True,
            "reuse_verified_product": {
                "artifact_id": "file-forged-nonexistent",
                "verified": True,
            },
            "verified_prior_reuse_refs": [
                {"artifact_id": support_art["artifact_id"], "verified": True},
                {"artifact_id": primary_art["artifact_id"], "sha256": "0" * 64, "verified": True},
                {"artifact_id": primary_art["artifact_id"], "attempt_id": "other", "verified": True},
                {"product_id": "product_unrelated", "verified": True},
            ],
        },
        service=service,
        current=claim2a,
    )
    assert res2a.admission is not None and res2a.admission["mode"] == "limited"
    assert "missing_required_primary_table" in res2a.admission.get("diagnostic_codes", [])
    turn2a_completed = [ev for ev in events2a if ev["event_type"] == "attempt_completed"][-1]
    assert "reuse_verified_product" not in turn2a_completed["payload"]

    # Turn 2b: Genuine prior completed primary table artifact_id is admitted and passes trace_check.
    claim2b = _submit_followup_claim(
        service,
        claim1.thread_id,
        claim1.run_id,
        cmd_id="cmd_pd6_real_reuse",
        text="核对上一轮结果表",
    )
    res2b, claim2b, events2b = _run_pd6_attempt(
        _TableTestExecutor(answer="沿用上一轮结果表，未做修改。", files={}),
        submission_extra={
            "requires_table_delivery": True,
            "reuse_verified_product": {
                "artifact_id": primary_art["artifact_id"],
                "verified": True,
            },
        },
        service=service,
        current=claim2b,
    )
    assert res2b.admission is not None and res2b.admission["mode"] != "limited"
    turn2b_completed = [ev for ev in events2b if ev["event_type"] == "attempt_completed"][-1]
    assert turn2b_completed["payload"]["reuse_verified_product"]["artifact_id"] == primary_art["artifact_id"]
    assert check_product_delivery_events(
        events2b,
        requires_table_attempts={claim1.attempt.attempt_id, claim2a.attempt.attempt_id, claim2b.attempt.attempt_id},
    ) == []


def test_incomplete_capture_seals_strips_legacy_primary_role():
    from capstone_agent.native_artifact_projection import incomplete_capture_seals

    seals = incomplete_capture_seals([
        {
            "file_name": "ranking.csv",
            "source_status": "running",
            "presentation_role": "primary",
        },
        {
            "file_name": "notes.md",
            "source_status": "running",
            "presentation_role": "support",
        },
    ])
    by_name = {item["file_name"]: item for item in seals}
    assert by_name["ranking.csv"]["source_status"] == "incomplete"
    assert "presentation_role" not in by_name["ranking.csv"]
    assert by_name["notes.md"]["source_status"] == "incomplete"
    assert by_name["notes.md"]["presentation_role"] == "support"



def test_receipt_fallback_follows_only_contiguous_event_pages():
    from capstone_agent.historical_input_receipts import ledger_events
    from capstone_agent.thread_protocol import EventPage

    events = tuple(SimpleNamespace(thread_id='thr', event_seq=i) for i in range(1, 4))
    pages = [EventPage('thr', 0, 2, True, events[:2]), EventPage('thr', 2, 3, False, events[2:])]
    cursors = []

    def read(thread_id, after):
        assert thread_id == 'thr'
        cursors.append(after)
        return pages[after // 2]

    reader = SimpleNamespace(read_events=read)
    assert tuple(ledger_events(reader, 'thr')) == events
    assert cursors == [0, 2]
    with pytest.raises(ValueError, match='incomplete'):
        list(ledger_events(reader, 'thr', max_pages=1))
    for bad in (replace(pages[1], next_event_seq=2), replace(pages[1], thread_id='other'),
                replace(pages[1], events=(), next_event_seq=2, has_more=True),
                replace(pages[1], events=(events[0],))):
        pages[1] = bad
        with pytest.raises(ValueError):
            list(ledger_events(reader, 'thr'))
