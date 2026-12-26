"""Counterexample and formal-invariant tests for ENTRY_MODE, COMMIT_GATE, and smart core summaries."""
from __future__ import annotations

import json
import pytest

from capability_agent.runtime.work_graph import InvalidPlan
from capstone_agent.answer_layout import (
    SCHEMA,
    admit_native_answer,
    extract_core_summary,
    reader_text,
    resolve_answer_layout,
)
from capstone_agent.harness import _core_summary_payload
from capstone_agent.native_work import _enforce_commit_gate, _presentation_admitted
from capstone_agent.reader_policy import COMMIT_GATE, ENTRY_MODE
from capstone_agent.thread_input import InputRejected, validate_submission


# Sanitized counterexample captured from Round 2 G-1 Turn 1 (thr_f3be69230430ccc5b621):
# A substantive Markdown report ending with a fenced JSON block that used the reserved
# protocol key "metrics", which previously bypassed _stage_delivery and was wiped post-hoc
# as answer_presentation_invalid in delegated_runtime.
G1_COUNTEREXAMPLE_UNADMITTED = """## 结构化分析结果

### 1. 对象与可用指标发现
- **省级电网对象**：示例省网（对象 ID `0101000000`）。

### 2. 真实历史数据摘要
- 指标 `51032001`：最小 34,527.387 MW，最大 45,096.137 MW（12:18），均值 39,323.545 MW。

### 3. 结构化结果

```json
{
  "object": {"name": "示例省网", "id": "0101000000"},
  "metrics": [
    {"metric_id": "51032001", "mean": 39323.545, "max": 45096.137}
  ]
}
```
"""

G1_REFORMATTED_MARKDOWN = """## 结构化分析结果

### 1. 对象与可用指标发现
- **省级电网对象**：示例省网（对象 ID `0101000000`），共发现接入电厂 41 个、变电站 50 个。

### 2. 选定对象与真实历史数据摘要
- **数据窗口**：2026-12-01 00:00 至 2026-12-02 00:00（北京时间），1 分钟采样，1440 点有效样本。

| 指标 | 指标 ID | 最小 | 最大（北京时间） | 均值 | 单位 |
| --- | ---: | ---: | --- | ---: | --- |
| 发受电有功功率 | 51032001 | 34,527.387 MW | 45,096.137 MW（12:18） | 39,323.545 MW | MW |
| 光伏有功功率 | 51112001 | 0 MW（00:00） | 27,961.559 MW（12:48） | 6,888.862 MW | MW |

### 3. 来源说明与质量边界
- 来源系统：历史量测离线回放，取数方法 `PwrgridConMeasure`，业务质量标记为 `unknown`。
- 厂站及变电站级指标仅在所查短窗口内未观察到数据源绑定，不等于全时段无数据。
- 未确认到可用的 kV 电压量测指标；本结果为历史回放数据摘要，不代表实时运行状态。
"""


def _empty_journal_state():
    return {"nodes": {}, "scope": {}, "revision": 1}


def test_commit_gate_table_satisfies_lean_invariants():
    assert len(COMMIT_GATE) == 32
    for (has_body, has_tag, is_meta, admitted, draft_ok), decision in COMMIT_GATE.items():
        if decision == "accept":
            assert (has_body, has_tag, is_meta, admitted, draft_ok) == (True, False, False, True, True)
        if not admitted:
            assert decision == "rejectRetry"


def test_g1_counterexample_rejected_before_commit_and_reformatted_admitted():
    state = _empty_journal_state()
    assert not _presentation_admitted(G1_COUNTEREXAMPLE_UNADMITTED, "formal-and-core/1")
    with pytest.raises(InvalidPlan, match="presentation gate"):
        _enforce_commit_gate(state, G1_COUNTEREXAMPLE_UNADMITTED, "formal-and-core/1", check_metadata=True)
    with pytest.raises(InvalidPlan, match="presentation gate"):
        _enforce_commit_gate(state, G1_COUNTEREXAMPLE_UNADMITTED, "formal-and-core/1", check_metadata=False)

    # Reformatted Markdown without reserved protocol JSON block passes BOTH pre-commit
    # gate and downstream admit_native_answer (Commit-Admission Consistency).
    _enforce_commit_gate(state, G1_REFORMATTED_MARKDOWN, "formal-and-core/1", check_metadata=True)
    bundle = admit_native_answer(G1_REFORMATTED_MARKDOWN, core=True)
    assert bundle is not None and bundle.answer == G1_REFORMATTED_MARKDOWN.strip()

    # Structured capstone-answer-view/1 JSON also passes both gates cleanly.
    view_json = json.dumps(
        {
            "schema": SCHEMA,
            "verdict": "示例省网 2026-12-01 发受电有功峰值 45,096.137 MW（12:18）。",
            "metrics": [{"label": "峰值", "value": "45,096.137 MW", "primary": True}],
        },
        ensure_ascii=False,
    )
    _enforce_commit_gate(state, view_json, "formal-and-core/1", check_metadata=True)
    assert resolve_answer_layout(view_json) is not None


def test_presentation_admitted_works_inside_isolated_general_pi_without_kernel_application(monkeypatch):
    """general-pi container ships only capability_agent.runtime, never capability_agent.application."""
    import sys
    monkeypatch.setitem(sys.modules, "capability_agent.application", None)
    monkeypatch.setitem(sys.modules, "capability_agent.application.answer_format", None)

    assert _presentation_admitted("潮流收敛指电力系统潮流方程迭代满足收敛精度要求。", "formal-and-core/1")
    assert not _presentation_admitted(G1_COUNTEREXAMPLE_UNADMITTED, "formal-and-core/1")
    assert _presentation_admitted(G1_REFORMATTED_MARKDOWN, "formal-and-core/1")
    assert _presentation_admitted(json.dumps({"answer": "已完成计算。", "summary": "收敛。"}, ensure_ascii=False), "formal-and-core/1")
    assert not _presentation_admitted('{"answer":"一","summary":"二"}{"extra":1}', "formal-and-core/1")
    view_json = json.dumps({"schema": SCHEMA, "verdict": "收敛。"}, ensure_ascii=False)
    assert _presentation_admitted(view_json, "formal-and-core/1")


def test_entry_mode_table_and_validate_submission_default_aligned():
    assert len(ENTRY_MODE) == 16
    for capstone in (False, True):
        for text in (False, True):
            assert ENTRY_MODE[capstone, text, "answer_only"] == ("answer_only" if capstone and text else "reject")
    assert ENTRY_MODE[True, True, "omitted"] == "aligned"
    assert ENTRY_MODE[True, True, "standard"] == "standard"
    assert ENTRY_MODE[False, True, "omitted"] == "standard"
    assert ENTRY_MODE[True, False, "omitted"] == "standard"

    # Capstone text with omitted work_mode enters aligned state-machine main chain.
    default_sub = validate_submission({"text": "查询安徽电网有功功率"}, mode="capstone", objects=[])
    assert default_sub["work_mode"] == "aligned"

    # Explicit work_mode="standard" opts into classic fallback.
    std_sub = validate_submission(
        {"text": "查询安徽电网有功功率", "work_mode": "standard"},
        mode="capstone",
        objects=[],
    )
    assert "work_mode" not in std_sub

    # Non-capstone runtime (pi_reference) never silently upgrades when omitted.
    pi_sub = validate_submission({"text": "你好"}, mode="pi_reference", objects=[])
    assert "work_mode" not in pi_sub

    # Skill invocation never silently upgrades when omitted.
    profile = {
        "delegated_pi": {
            "revision": "rev-1",
            "resources": [{"id": "demo-skill", "version": "1.0.0", "kind": "skill", "ready": True}],
        }
    }
    skill_sub = validate_submission(
        {
            "text": "运行技能",
            "input": {"kind": "skill_invocation", "text": "运行技能", "skill_id": "demo-skill", "skill_version": "1.0.0"},
            "resource_profile": {"profile_id": "delegated_pi", "revision": "rev-1"},
        },
        mode="capstone",
        objects=[],
        profiles=profile,
    )
    assert "work_mode" not in skill_sub

    with pytest.raises(InputRejected):
        validate_submission({"text": "hello", "work_mode": "invalid"}, mode="capstone", objects=[])


def test_extract_core_summary_is_smart_concise_and_zero_hallucination():
    # Concise direct answers do NOT produce a redundant collapsed summary.
    short_reply = "N-1 安全准则指电网中任意单一元件故障退出后，系统仍能保持稳定运行且不发生过载或电压越限。"
    assert extract_core_summary(short_reply) is None

    compact_bullets = (
        "已完成 SGAI-L02 潮流计算，求解器收敛。\n"
        "- 总有功网损：0.0889 MW\n"
        "- 电压范围：1.00076–1.00081 pu\n"
        "- 边界：局部单线实验模型，仅反映单回线工况。"
    )
    assert extract_core_summary(compact_bullets) is None

    # Long structured Markdown report gets a crisp verbatim <=480-char summary preserving
    # the lead conclusion, key numbers, and boundary caveat.
    summary = extract_core_summary(G1_REFORMATTED_MARKDOWN)
    assert summary is not None
    assert len(summary) <= 480
    assert len(summary) < len(G1_REFORMATTED_MARKDOWN) * 0.85
    assert reader_text(summary)
    assert "41" in summary or "51032001" in summary or "34,527.387" in summary
    assert "unknown" in summary or "边界" in summary or "未观察到数据源绑定" in summary
    assert "****" not in summary


def test_core_summary_payload_uses_deterministic_extractor_for_work_fulfillment_without_second_llm():
    class FakeWorkRuntime:
        work_fulfillment = (G1_REFORMATTED_MARKDOWN, {"outcome": "complete", "gap_count": 0})
        answer_core_bundle = None
        answer_view_bundle = None

        def summarize_answer(self, _answer):
            raise AssertionError("Verified work_fulfillment must never invoke a second LLM summarizer")

    payload = _core_summary_payload(
        FakeWorkRuntime(),
        G1_REFORMATTED_MARKDOWN,
        G1_REFORMATTED_MARKDOWN,
        recovery_attempted=False,
    )
    assert "answer_core_summary" in payload
    assert len(payload["answer_core_summary"]) <= 480
    assert reader_text(payload["answer_core_summary"])

    # Concise work_fulfillment reply stays unfoldable without redundant summary.
    concise = "已核对：当前目录中无完整运行算例（verified_only=true 共 0 条）。"
    concise_payload = _core_summary_payload(FakeWorkRuntime(), concise, concise, recovery_attempted=False)
    assert concise_payload == {}
