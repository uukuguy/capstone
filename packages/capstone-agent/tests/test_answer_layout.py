"""Unit tests for deterministic ASD-STE100 formal + summary answer layout."""
import json

from capstone_agent.answer_layout import SCHEMA, parse_answer_view, resolve_answer_layout


def test_resolves_structured_view_into_formal_and_summary_markdown():
    raw = json.dumps({
        "schema": SCHEMA,
        "verdict": "2026-12-01 安徽电网新能源出力渗透率最大 64.7909%（12:53，北京时间）。",
        "metrics": [
            {"label": "渗透率最大值", "value": "64.7909%", "note": "12:53（北京时间）"},
            {"label": "最大值时新能源总出力", "value": "28845.16407", "note": "风电 940.19507 + 光伏 27904.969"},
            {"label": "最大值时发受电电力", "value": "44520.38", "note": "含低压分布式口径"},
        ],
        "findings": [
            "新能源总出力全天最大 28924.2433（12:48），非渗透率最大时刻。",
        ],
        "limits": [
            "源未声明单位（unit unknown），数值为原始读数。",
            "51032001 为 object_type_match，带 catalog_table_mismatch=true 标记。",
        ],
        "basis": {
            "object": "安徽电网（0101340000）",
            "window": "2026-12-01 00:00–12-02 00:00（1 分钟，1440 点）",
            "source": "0021340000 · PwrgridConMeasure · SG_DEV_GENERATOR_B",
        },
    }, ensure_ascii=False)

    layout = resolve_answer_layout(raw)
    assert layout is not None
    # Verdict leads both formal and summary outputs.
    assert layout.formal_markdown.startswith("**2026-12-01 安徽电网新能源出力渗透率最大 64.7909%")
    assert layout.summary_markdown.startswith("**2026-12-01 安徽电网新能源出力渗透率最大 64.7909%")
    assert len(layout.summary_markdown) <= 480
    # Deterministic Markdown table in formal output, exact numbers preserved.
    assert "| 指标 | 结果 | 说明 |" in layout.formal_markdown
    assert "| 渗透率最大值 | **64.7909%** | 12:53（北京时间） |" in layout.formal_markdown
    assert "28845.16407" in layout.formal_markdown
    # Controlled vocabulary replaced prose jargon in limits while keeping technical codes in basis.
    assert "unit unknown" not in layout.formal_markdown
    assert "object_type_match" not in layout.formal_markdown
    assert "catalog_table_mismatch=true" not in layout.formal_markdown
    assert "按对象类型匹配" in layout.formal_markdown
    assert "目录定义表不一致" in layout.formal_markdown
    assert "SG_DEV_GENERATOR_B" in layout.formal_markdown
    assert "0101340000" in layout.formal_markdown


def test_ignores_plain_text_and_unknown_schemas_safely():
    assert parse_answer_view("这是一段普通中文回答。") is None
    assert parse_answer_view(json.dumps({"answer": "legacy", "summary": "ok"})) is None
    assert parse_answer_view(json.dumps({"schema": SCHEMA, "verdict": "ok", "extra": 1})) is None
    assert resolve_answer_layout("```json\n" + json.dumps({"schema": SCHEMA, "verdict": "Check completed."}) + "\n```") is not None


def test_composable_blocks_primary_selection_and_value_unit_decluttering():
    raw = json.dumps({
        "schema": SCHEMA,
        "verdict": "前三条重载线路负载率均超过 75%。",
        "summary_points": ["最高负载线路为 Line-21（84.2%）。"],
        "metrics": [
            {"label": "全网平均负载率", "value": "42.1%", "primary": False},
            {"label": "最高线路负载率", "value": "84.2%", "note": "Line-21", "primary": True},
            {"label": "对应有功功率", "value": "28845.16（源单位未核实）", "primary": True},
        ],
        "table": {
            "title": "重载线路明细",
            "columns": ["线路", "负载率", "状态"],
            "rows": [
                ["Line-21", "84.2%", "重点关注"],
                ["Line-11", "78.5%", "重点关注"],
            ],
        },
        "items": {
            "title": "后续建议",
            "entries": ["核查 Line-21 断面稳控策略。", "校核 N-1 预想故障裕度。"],
        },
        "limits": ["源接口未显式返回单位字段；按国调有功功率常规量纲一般为 MW，本计算采用同源原值。"],
    }, ensure_ascii=False)

    layout = resolve_answer_layout(raw)
    assert layout is not None
    # Repetitive unit clutter stripped from metric value, while limit keeps clear engineering note once.
    assert layout.view["metrics"][2]["value"] == "28845.16"
    assert "源单位未核实" not in layout.formal_markdown
    # Summary selects primary metrics (even when secondary metric came first) + summary_points.
    assert "最高线路负载率：**84.2%**" in layout.summary_markdown
    assert "28845.16" in layout.summary_markdown
    assert "全网平均负载率" not in layout.summary_markdown
    assert "最高负载线路为 Line-21" in layout.summary_markdown
    # Formal Markdown renders table & items blocks cleanly.
    assert "#### 重载线路明细" in layout.formal_markdown
    assert "| Line-21 | 84.2% | 重点关注 |" in layout.formal_markdown
    assert "#### 后续建议" in layout.formal_markdown
    assert "- 核查 Line-21 断面稳控策略。" in layout.formal_markdown


def test_parse_answer_view_handles_trailing_domain_evidence_appendix():
    raw = json.dumps(
        {
            "schema": "capstone-answer-view/1",
            "verdict": "已复现病态 11 节点算例：交流潮流不收敛，直流潮流收敛。",
            "summary_points": ["交流潮流（含 Iwamoto 算法）均返回不收敛，直流潮流收敛。"],
            "metrics": [{"label": "算例规模", "value": "11 母线 / 11 线路", "primary": True}],
            "table": {
                "title": "诊断摘要",
                "columns": ["检查项", "数量"],
                "rows": [["implausible_impedance_values", "2"]],
            },
            "basis": [{"label": "模型", "value": "case11_iwamoto"}],
        },
        ensure_ascii=False,
    ) + "\n\n| index | check |\n| --- | --- |\n| 0 | implausible_impedance_values |\n\n证据：evidence:sha256:63b2c5ed36eb4e1ece8aa0dad790ef937c6f37d4f287d248bd03efe9ae4bcd24"
    layout = resolve_answer_layout(raw)
    assert layout is not None
    assert layout.view["verdict"].startswith("已复现病态 11 节点算例")
    assert any("evidence:sha256:63b2c5ed36eb4e1e" in row["value"] for row in layout.view["basis"])
    assert not layout.formal_markdown.lstrip().startswith("{")


def test_resolve_answer_layout_repairs_missing_table_brace_and_hoists_sections():
    # Regression test for real model output that omitted '}' after table.rows before "items".
    broken = (
        '{"schema":"capstone-answer-view/1",'
        '"verdict":"有条件可行：国调目录提供了拓扑与设备表，但缺线路电气参数。",'
        '"summary_points":["拓扑骨架齐备。","线路缺少阻抗参数。"],'
        '"table":{"title":"表映射","columns":["国调表","pandapower"],"rows":[["SG_CON_PWRGRID_P_NODE","bus"]],'
        '"items":{"title":"落地路径","entries":["1) 补齐线路参数","2) 导出标准模型"]},'
        '"findings":["发现多张分区域拓扑表。"],'
        '"limits":["回放窗口限制。"],'
        '"basis":[{"label":"模型表","value":"SG_CON_PWRGRID_B"}]}'
    )
    layout = resolve_answer_layout(broken)
    assert layout is not None
    assert layout.view["verdict"].startswith("有条件可行")
    assert layout.view["table"]["title"] == "表映射"
    assert layout.view["items"]["title"] == "落地路径"
    assert len(layout.view["items"]["entries"]) == 2
    assert layout.view["findings"] == ["发现多张分区域拓扑表。"]
    assert layout.view["limits"] == ["回放窗口限制。"]
    assert layout.view["basis"][0]["value"] == "SG_CON_PWRGRID_B"
    assert "#### 表映射" in layout.formal_markdown
    assert "#### 落地路径" in layout.formal_markdown
    assert not layout.formal_markdown.lstrip().startswith("{")


def test_formal_delivery_repair_and_public_boundary():
    from capstone_agent.answer_layout import reader_bundle
    from capstone_agent.answer_presentation import public_answer, UNCONFIRMED

    obj = dict(verdict="文件已读取。", summary_points=["选取第一列。"], limits=["仅测试。"],
               basis=[], findings=[], report={"worthy": True})
    raw = json.dumps(obj, ensure_ascii=False)
    for source in (raw, '<capstone-answer>' + raw, '```json\n' + raw + '\n```'):
        body = public_answer(source, answer_format='formal-and-core/1', recover_unique=True)
        view = resolve_answer_layout(body)
        assert view is not None
        assert 'missing_view_schema' in view.repairs
        assert '选取第一列。' in view.formal_markdown
        assert not view.view.get('report', {}).get('worthy')
        assert 'verdict' not in view.formal_markdown
    for invalid in (UNCONFIRMED, raw[:-50], '<capstone-work>{}</capstone-work>',
                    json.dumps(dict(obj, schema='capstone-answer-view/2')),
                    json.dumps({'answer': raw, 'summary': 'ok'})):
        assert reader_bundle(invalid) is None
    for raw, answer in [('{"x": 12}', '{"x": 12}'), ('{"answer":"完成","summary":"结果"}', '完成'),
                        ("普通正文", "普通正文")]:
        bundle = reader_bundle(raw)
        assert bundle and bundle.answer == answer


def test_one_delivery_boundary_for_new_plain_and_legacy_formal_replies():
    from capstone_agent.answer_layout import admit_native_answer
    from capstone_agent.answer_presentation import UNCONFIRMED

    bad = [
        UNCONFIRMED, ' ', '["x", {"schema":"capstone-answer-view/2","unknown":3}]',
        '{"summary": "ok", "answer":', '{"a": 1, "metrics": [{"amount": 3}',
        '\ufeff  {"a":1, "summary":"x"', '```JSON\n{"metrics":[{"id"',
        '```json\n{"summary":"结果"}\n```', '{"summary":"x", "decision":"start"}',
        '{"answer": "一", "answer": "二", "summary": "消息"}',
        '{"answer":"一","summary":"消息"}\n{"answer":"二","summary":"消息"}',
        '{"answer": "一", "extra": "two", "summary":"消息"}',
        '{"other":1,"task_state_report":{"status":"ok"}}',
        '{"answer":"{\\"metrics\\":[", "summary":"ok"}',
        '{"answer":"ok","summary":"{\\"metrics\\":["}',
        '{"answer": "ok", "summary": "ok", "task_state_report": []}',
        '{"result":{"answer":"不要提取嵌套正文","summary":"no"}}',
        '{"result":{"\\u0076erdict":"bad","summary_points":[]}}',
        '未完成\n{"schema": "capstone-answer-view/1", "verdict":"…"',
        '```json\n{"answer":"一"}\n```\n```json\n{"answer":"二"}\n```',
        '<capstone-work>{}</capstone-work>', '</capstone-answer>',
        '{"schema":"capstone-answer-view/1","verdict":"一","summary_points":["二"],"verdict":"三"}',
        '[' * 2000 + '{"answer":"too deep"}' + ']' * 2000,
    ]
    for core in (False, True):
        for raw in bad:
            assert admit_native_answer(raw, core=core) is None, raw[:100]
        for data in ('{"x":12}', '[{"n":0}]', '两组数据。\n\n示例\n\n```json\n{"x": 1}\n```',
                     '示例\n\n```python\nx = {"label": "ok"}\n```', '测试 {x, y}。', '["a", "b"]'):
            result = admit_native_answer(data, core=core)
            assert result is not None and result.answer == data
        for raw in ('{"answer":"一","summary":"消息"}', '```json\n{"answer":"一","summary":"消息"}\n```'):
            bundle = admit_native_answer(raw, core=core)
            assert bundle and bundle.answer == '一' and bundle.summary == ('消息' if core else None)
        view = admit_native_answer(json.dumps(dict(schema=SCHEMA, verdict='已读。', findings=['一项。'])), core=core)
        assert view and '已读。' in view.answer and SCHEMA not in view.answer


def test_ledger_projection_rejects_invalid_cores_without_erasing_work():
    from copy import deepcopy
    import pytest
    from capstone_agent.answer_layout import checked_reader_payload, verify_reader_payload
    from capstone_agent.answer_presentation import UNCONFIRMED

    payload = dict(answer='{"schema":"capstone-answer-view/1", "verdict":',
                   answer_core_summary='exposed draft', work_application={"revision": 8},
                   work_fulfillment={"outcome": "complete", "gap_count": 0},
                   result_refs=["published"], task_state_report={"objective": "draft"})
    original = deepcopy(payload)
    projected = checked_reader_payload(payload, terminal=True)
    assert payload == original and projected["answer"] == UNCONFIRMED
    assert projected["work_application"] == payload["work_application"]
    assert projected["work_fulfillment"] == {"outcome": "limited", "gap_count": 1}
    reported = {"outcome": "reported", "gap_count": 0}
    assert checked_reader_payload(dict(payload, work_fulfillment=reported), terminal=True) == projected
    with pytest.raises(ValueError):
        verify_reader_payload(dict(projected, work_fulfillment=reported), terminal=True)
    assert projected["result_refs"] == ["published"]
    assert not {"answer_core_summary", "task_state_report"}.intersection(projected)
    assert checked_reader_payload(projected, terminal=True) == projected
    for bad in (payload, dict(projected, answer_core_summary="draft"),
                dict(projected, work_fulfillment=payload["work_fulfillment"]),
                dict(projected, answer="safe", answer_core_summary='{"verdict":"bad"}')):
        with pytest.raises(ValueError):
            verify_reader_payload(bad, terminal=True)
    for core in ('{"answer":"unconfirmed', "x" * 481, [], None):
        assert checked_reader_payload(dict(answer="saved", answer_core_summary=core),
                                      terminal=True) == {"answer": "saved"}


def test_answer_view_accepts_engineering_intervals_and_non_table_appendix():
    raw_interval = json.dumps({
        "schema": SCHEMA,
        "verdict": "主要振荡频带集中在 [0.1, 2.5] Hz。",
        "metrics": [
            {"label": "振荡频带", "value": "[0.1, 2.5] Hz", "primary": True},
            {"label": "电压范围", "value": "[0.95, 1.05] p.u."},
            {"label": "统计窗口", "value": "[2026-01-01, 2026-01-02]"},
        ],
    }, ensure_ascii=False)
    layout = resolve_answer_layout(raw_interval)
    assert layout is not None
    assert "[0.1, 2.5] Hz" in layout.formal_markdown

    raw_appendix = json.dumps({
        "schema": SCHEMA,
        "verdict": "核查完成。",
        "metrics": [{"label": "对象数", "value": "2", "primary": True}],
        "basis": [{"label": "模型", "value": "case-a"}],
    }, ensure_ascii=False) + "\n\n补充说明：证据 evidence:sha256:63b2c5ed36eb4e1ece8aa0dad790ef937c6f37d4f287d248bd03efe9ae4bcd24"
    layout_appendix = resolve_answer_layout(raw_appendix)
    assert layout_appendix is not None
    assert "补充说明" in layout_appendix.formal_markdown


def test_answer_layout_round_trip_preserves_view_with_appendix_intervals_and_unit():
    from capstone_agent.answer_layout import reader_payload, resolve_answer_layout

    raw = json.dumps({
        "schema": "capstone-answer-view/1",
        "verdict": "电压分布正常。",
        "metrics": [{"label": "最大负荷", "value": "123.4", "unit": "MW"}],
        "table": {"columns": ["指标", "范围"], "rows": [["母线电压", "[0.95, 1.05]"]]},
        "findings": ["所有节点均在允许范围内。"],
        "limits": [],
        "basis": [{"label": "节点", "value": "[101, 102, 103]"}],
    }, ensure_ascii=False)
    layout = resolve_answer_layout(raw)
    assert layout is not None
    assert "123.4 MW" in layout.formal_markdown
    checked = reader_payload({"answer": layout.formal_markdown, "answer_view": layout.view}, terminal=True)
    assert checked.get("answer_view") == layout.view

    raw_appendix = (
        json.dumps({
            "schema": "capstone-answer-view/1",
            "verdict": "已完成检查。",
            "metrics": [],
            "findings": [],
            "limits": [],
            "basis": [],
        }, ensure_ascii=False)
        + "\n\n补充工程核验说明"
    )
    layout_app = resolve_answer_layout(raw_appendix)
    assert layout_app is not None
    checked_app = reader_payload({"answer": layout_app.formal_markdown, "answer_view": layout_app.view}, terminal=True)
    assert checked_app.get("answer_view") == layout_app.view
    assert "补充工程核验说明" in checked_app["answer"]
