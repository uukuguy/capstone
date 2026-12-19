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
