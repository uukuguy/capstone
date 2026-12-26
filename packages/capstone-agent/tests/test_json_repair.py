"""Unit tests for deterministic runtime JSON structural error detection and repair."""
from __future__ import annotations

import json

from capstone_agent.answer_layout import SCHEMA, resolve_answer_layout
from capstone_agent.answer_presentation import _answer_object
from capstone_agent.json_repair import detect_and_repair_json_object


def test_valid_json_fast_path_reports_no_repairs() -> None:
    raw = json.dumps({"schema": SCHEMA, "verdict": "正常回答。", "metrics": []}, ensure_ascii=False)
    res = detect_and_repair_json_object(raw, expected_schema=SCHEMA)
    assert res is not None
    assert res.repaired is False
    assert res.repairs == ()
    assert res.data["verdict"] == "正常回答。"


def test_plain_prose_returns_none() -> None:
    assert detect_and_repair_json_object("这是一段普通中文说明，不是 JSON。", expected_schema=SCHEMA) is None
    assert detect_and_repair_json_object("", expected_schema=SCHEMA) is None


def test_repairs_trailing_commas_and_missing_commas() -> None:
    broken = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"已完成核验"'
        '"findings":["发现A","发现B",],'
        '"limits":["限制1",],}'
    )
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert layout.view["verdict"] == "已完成核验"
    assert layout.view["findings"] == ["发现A", "发现B"]
    assert layout.view["limits"] == ["限制1"]
    assert "trailing_comma_removed" in layout.repairs
    assert "missing_comma_inserted" in layout.repairs


def test_repairs_unescaped_inner_quotes_and_raw_newlines() -> None:
    broken = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"安徽电网"新能源"渗透率最高为 64.79%，\n按 1 分钟点对齐。",'
        '"findings":["表 "SG_CON_PWRGRID_B" 可读。"]}'
    )
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert '安徽电网"新能源"渗透率最高' in layout.view["verdict"]
    assert 'SG_CON_PWRGRID_B' in layout.view["findings"][0]
    assert "unescaped_inner_quote_fixed" in layout.repairs
    assert "control_chars_escaped" in layout.repairs


def test_repairs_fullwidth_chinese_punctuation_outside_strings() -> None:
    broken = '{"schema"："capstone-answer-view/1"，"verdict"："已完成检测。"，"findings"：["结论1"，"结论2"]}'
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert layout.view["verdict"] == "已完成检测。"
    assert layout.view["findings"] == ["结论1", "结论2"]
    assert "smart_punctuation_normalized" in layout.repairs


def test_repairs_mismatched_closer_and_truncated_tail() -> None:
    # Missing ']' before '}' + truncated trailing key without value
    broken = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"潮流基准已核验。",'
        '"findings":["不收敛已记录"'
        ',"limits":["窗口受限"],'
        '"basis":'
    )
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert layout.view["verdict"] == "潮流基准已核验。"
    assert "dangling_delimiter_trimmed" in layout.repairs or "unclosed_containers_closed" in layout.repairs


def test_repairs_misnested_table_and_records_diagnostics() -> None:
    broken = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"有条件可行。",'
        '"table":{"title":"映射表","columns":["国调","pp"],"rows":[["NODE","bus"]],'
        '"items":{"title":"步骤","entries":["1) 补参数"]},'
        '"basis":[{"label":"依据","value":"SG_CON_PWRGRID_B"}]}'
    )
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert layout.view["table"]["title"] == "映射表"
    assert layout.view["items"]["title"] == "步骤"
    assert layout.view["basis"][0]["value"] == "SG_CON_PWRGRID_B"
    assert "unclosed_containers_closed" in layout.repairs
    assert "misnested_sibling_hoisted" in layout.repairs


def test_answer_presentation_accepts_report_key_and_repairs_lenient_envelope() -> None:
    broken_with_report = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"已生成对比结论。",'
        '"report":{"worthy":true,"title":"安徽电网分析报告","formats":["md","html"]},'
    )
    obj = _answer_object(broken_with_report, strict=False)
    assert obj is not None
    assert obj["verdict"] == "已生成对比结论。"
    assert obj["report"]["worthy"] is True


def test_repair_preserves_original_appendix_across_offset_changes() -> None:
    suffix = '说明，保留原文。\n{"another":"answer"}'
    for body in ('"verdict":"已完成核验","findings":["正常",],', '"verdict":"已完成核验",', '"verdict":"核验 } 后\n完成"'):
        result = detect_and_repair_json_object('{"schema":"' + SCHEMA + '",' + body + '}\n' + suffix)
        assert result is not None and result.appendix == suffix
        assert result.repaired


def test_repair_cannot_choose_conflicting_deliveries_or_exceed_decoder_depth() -> None:
    for body in (
        '"verdict":"A","verdict":"B"',
        '"verdict":"A""verdict":"B",',
        '"verdict":"A","table":{"limits":["B"]},"limits":["C"]',
        '"verdict":"A","findings":' + '[' * 16 + '"B"' + ']' * 16,
        '"verdict":"A","findings":' + '[' * 2400 + '"B"' + ']' * 2400,
    ):
        assert resolve_answer_layout('{"schema":"' + SCHEMA + '",' + body + '}') is None
