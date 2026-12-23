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
    detect_table_delivery_claim,
    evaluate_table_delivery_gate,
    verify_table_artifact_nonempty,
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
        "未修改原始输入 raw_01.csv，已生成 station_ranking.csv。",
    ],
)
def test_detect_table_delivery_claim_positive_cases(text: str):
    assert detect_table_delivery_claim(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "已按上一轮交付表核对，无需补列、未做任何修改。",
        "已按上一轮交付表 `station_ranking.csv` 核对，无需补列、未做任何修改。",
        "未生成 `station_ranking.csv`，继续沿用上一轮结果表。",
        "沿用上一轮 `station_ranking.csv`，本轮未修改该文件。",
        "由于权限受限，未能生成 `station_ranking.csv`。",
        "Did not generate `station_ranking.csv`; previous table remains unchanged.",
        "The file `station_ranking.xlsx` is unchanged from the prior turn.",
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

    def __init__(self, answer: str, files: dict[str, tuple[bytes, str | None]] | None = None):
        self._answer = answer
        self._files = files or {}
        self._by_host_id: dict[str, bytes] = {}

    def execute(self, request, control, on_event):
        control.checkpoint()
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

