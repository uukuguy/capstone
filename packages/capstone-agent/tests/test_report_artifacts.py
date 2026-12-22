"""Unit tests for intelligent dual-format report artifact generation and persistence."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

from capstone_agent.answer_layout import parse_answer_view
from capstone_agent.artifacts_bridge import inspect_html_self_contained
from capstone_agent.native_artifact_projection import artifact_object_key, publish_host_generated_artifact
from capstone_agent.report_artifacts import (
    decide_report_artifacts,
    render_formal_report_html,
    render_summary_report_markdown,
    synthesize_report_artifacts,
)


class _MemoryObjects:
    def __init__(self):
        self.store: dict[str, tuple[bytes, str]] = {}

    def put(self, key: str, data: bytes, media_type: str):
        self.store[key] = (bytes(data), media_type)

    def get(self, key: str, max_bytes: int) -> bytes:
        if key not in self.store:
            raise KeyError(key)
        return self.store[key][0]

    def iter_bytes(self, key: str, chunk_size: int = 65536):
        data = self.get(key, 10_000_000)

        class _Iter:
            def __iter__(self):
                for i in range(0, len(data), chunk_size):
                    yield data[i: i + chunk_size]

            def close(self):
                return None

        return _Iter()


def _anhui_view() -> dict:
    return {
        "schema": "capstone-answer-view/1",
        "verdict": "安徽电网2026年12月1日新能源出力渗透率全天均值20.10%，最大值64.79%（12:53）。",
        "summary_points": [
            "12:53 渗透率达到全天峰值 64.79%，新能源总出力 28845.16，发受电电力 44520.38。",
            "全天 1440 个分钟时刻完整对齐，无缺口。",
        ],
        "metrics": [
            {"label": "新能源出力渗透率最大值", "value": "64.79%", "note": "2026-12-01 12:53", "primary": True},
            {"label": "最大值时新能源总出力", "value": "28845.16", "note": "风电 940.20 + 光伏 27904.97", "primary": True},
            {"label": "最大值时发受电电力", "value": "44520.38", "note": "含低压分布式口径", "primary": True},
            {"label": "全天渗透率均值", "value": "20.10%", "note": "1440 分钟算术均值", "primary": False},
        ],
        "table": {
            "title": "渗透率最高 5 个时刻",
            "columns": ["时刻", "渗透率", "风电", "光伏", "新能源总出力"],
            "rows": [
                ["12:53", "64.79%", "940.20", "27904.97", "28845.16"],
                ["12:52", "64.61%", "945.10", "27810.22", "28755.32"],
                ["12:54", "64.55%", "938.40", "27790.15", "28728.55"],
            ],
        },
        "findings": ["光伏出力集中于午间 11:00–14:00，主导全天渗透率峰值。"],
        "limits": ["源接口未显式返回单位字段，数值保持原始量纲（行业常规为 MW）；比值不受量纲影响。"],
        "basis": [
            {"label": "对象", "value": "安徽电网（0101340000）"},
            {"label": "窗口", "value": "[2026-12-01T00:00:00+08:00, 2026-12-02T00:00:00+08:00)"},
            {"label": "数据源", "value": "0021340000 · PwrgridConMeasure"},
        ],
    }


def _sample_snapshots() -> list[dict]:
    return [
        {
            "step": 1,
            "phase": "done",
            "action": "核对安徽电网指标来源",
            "operations": [{"call_id": "c1", "tool": "discover", "status": "ok", "items": 111}],
            "started_at_ms": 1_700_000_000_000,
            "settled_at_ms": 1_700_000_004_500,
        },
        {
            "step": 2,
            "phase": "done",
            "action": "准备国调原始量测任务",
            "operations": [{"call_id": "c2", "tool": "prepare", "status": "ok", "points": 1440}],
            "started_at_ms": 1_700_000_005_000,
            "settled_at_ms": 1_700_000_011_200,
        },
        {
            "step": 3,
            "phase": "done",
            "action": "本地多序列对齐派生计算",
            "operations": [{"call_id": "c3", "tool": "analyze", "status": "ok", "points": 1440}],
            "started_at_ms": 1_700_000_012_000,
            "settled_at_ms": 1_700_000_016_800,
        },
    ]


def test_parse_answer_view_accepts_optional_report_metadata():
    raw = json.dumps({
        "schema": "capstone-answer-view/1",
        "verdict": "已完成算例对比。",
        "metrics": [{"label": "算例", "value": "case11_iwamoto", "primary": True}],
        "report": {"worthy": True, "title": "病态11节点算例基准报告", "formats": ["html", "md", "invalid"]},
    }, ensure_ascii=False)
    parsed = parse_answer_view(raw)
    assert parsed is not None
    assert parsed["report"]["worthy"] is True
    assert parsed["report"]["title"] == "病态11节点算例基准报告"
    assert parsed["report"]["formats"] == ["html", "md"]


def test_decide_report_artifacts_two_signal_matrix():
    # 1. Simple conceptual Q&A -> skipped (no file clutter).
    simple = {"schema": "capstone-answer-view/1", "verdict": "岩本算法通过引入最优步长因子改善病态系统潮流收敛性。", "metrics": [], "findings": [], "limits": [], "basis": []}
    d_simple = decide_report_artifacts(simple, instruction="什么是岩本算法？", step_snapshots=[], duration_ms=1200)
    assert d_simple.generate is False
    assert d_simple.score < 4

    # 2. Complex multi-step analysis without explicit report field -> auto-promoted to dual format.
    d_complex = decide_report_artifacts(
        _anhui_view(),
        instruction="获取安徽电网2026年12月1日新能源出力渗透率并找最大值",
        step_snapshots=_sample_snapshots(),
        duration_ms=28_000,
    )
    assert d_complex.generate is True
    assert d_complex.formats == ("md", "html")
    assert d_complex.score >= 5

    # 3. Model explicit opt-out respected even on high complexity.
    opted_out = {**_anhui_view(), "report": {"worthy": False}}
    d_out = decide_report_artifacts(opted_out, step_snapshots=_sample_snapshots(), duration_ms=28_000)
    assert d_out.generate is False
    assert d_out.reason == "model_opted_out"

    # 4. Model explicit single format respected.
    md_only = {**_anhui_view(), "report": {"worthy": True, "formats": ["md"], "title": "安徽电网渗透率简报"}}
    d_md = decide_report_artifacts(md_only, step_snapshots=_sample_snapshots())
    assert d_md.generate is True
    assert d_md.formats == ("md",)
    assert d_md.title == "安徽电网渗透率简报"

    # 5. Deduplication skips formats already published by workspace tools.
    d_dedup = decide_report_artifacts(
        _anhui_view(),
        step_snapshots=_sample_snapshots(),
        existing_artifacts=[{"file_name": "custom.html", "media_type": "text/html"}],
    )
    assert d_dedup.generate is True
    assert d_dedup.formats == ("md",)


def test_render_summary_markdown_and_formal_html_with_svg_chart_and_xss_safety():
    view = _anhui_view()
    view["findings"] = ['含潜在注入 <script>alert("xss")</script> 文本应被安全转义。']
    meta = {
        "generated_at": "2026-12-19 23:40",
        "started_at_ms": 1_700_000_000_000,
        "duration_ms": 27_900,
        "attempt_id": "attempt_123456",
        "revision": "dc70d5a7d123456",
    }

    md = render_summary_report_markdown(
        view,
        title="安徽电网新能源出力渗透率分析",
        meta=meta,
        step_snapshots=_sample_snapshots(),
        evidence_refs=["evidence:sha256:" + "a" * 64],
    )
    assert "# 安徽电网新能源出力渗透率分析" in md
    assert "**64.79%**" in md
    assert "evidence:sha256:" + "a" * 64 in md

    html_doc = render_formal_report_html(
        view,
        title="安徽电网新能源出力渗透率分析",
        meta=meta,
        step_snapshots=_sample_snapshots(),
        evidence_refs=["evidence:sha256:" + "a" * 64],
    )
    # Zero external URLs & zero <script> tags (CSP-safe inside Capstone iframe).
    assert inspect_html_self_contained(html_doc)["self_contained"] is True
    assert "<script" not in html_doc.lower()
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html_doc
    # Auto-generated inline SVG bar chart for numeric ranking table.
    assert '<svg class="rpt-svg-chart"' in html_doc
    # Cooperative table scroll wrapper + default-collapsed execution trace + print rules.
    assert 'class="capstone-html-table-scroll"' in html_doc
    assert "<details><summary>" in html_doc
    assert "@media print" in html_doc


def test_html_skips_chart_for_purely_textual_table_and_renders_status_pills():
    view = {
        "schema": "capstone-answer-view/1",
        "verdict": "已复现病态 11 节点算例：交流潮流未收敛，直流潮流收敛。",
        "metrics": [{"label": "节点规模", "value": "11 母线", "primary": True}],
        "table": {
            "title": "潮流求解器收敛对比",
            "columns": ["算法", "状态", "说明"],
            "rows": [
                ["nr", "未收敛", "标准牛拉法发散"],
                ["iwamoto_nr", "未收敛", "100 次迭代仍未收敛"],
                ["dc", "收敛", "直流线性潮流收敛"],
            ],
        },
        "findings": ["线路电阻为 0 导致雅可比矩阵病态。"],
        "limits": [],
        "basis": [{"label": "算例", "value": "case11_iwamoto"}],
    }
    html_doc = render_formal_report_html(
        view,
        title="病态11节点潮流算法基准报告",
        meta={"generated_at": "2026-12-19 23:40", "attempt_id": "attempt_1"},
    )
    assert '<svg class="rpt-svg-chart"' not in html_doc
    assert 'class="rpt-pill is-warn">未收敛</span>' in html_doc
    assert 'class="rpt-pill is-ok">收敛</span>' in html_doc


def test_synthesize_and_publish_host_generated_artifacts_match_frontend_contract():
    claim = SimpleNamespace(
        thread_id="thr_abc12345",
        run_id="run_abc12345",
        instruction="获取安徽电网2026年12月1日新能源出力渗透率",
        attempt=SimpleNamespace(attempt_id="attempt_112233", turn_id="turn_112233"),
        task_context=SimpleNamespace(
            binding=SimpleNamespace(thread_id="thr_abc12345", work_id="work_112233"),
            snapshot_id="task_112233",
            goal_revision=1,
        ),
    )
    decision, outputs = synthesize_report_artifacts(
        claim=claim,
        task_id="pi-task-001",
        executor_identity={"source_revision": "dc70d5a7d"},
        view=_anhui_view(),
        instruction=claim.instruction,
        step_snapshots=_sample_snapshots(),
        started_at_ms=1_700_000_000_000,
        duration_ms=27_900,
        revision="dc70d5a7d",
        evidence_refs=["evidence:sha256:" + "b" * 64],
    )
    assert decision.generate is True
    assert len(outputs) == 2
    assert outputs[0][0]["media_type"] == "text/html"
    assert outputs[0][0]["presentation_role"] == "primary"
    assert outputs[1][0]["media_type"] == "text/markdown"
    assert outputs[1][0]["presentation_role"] == "primary"

    objects = _MemoryObjects()
    for desc, data in outputs:
        assert re.fullmatch(r"file-[a-f0-9]{16}-[a-f0-9]{64}", desc["artifact_id"])
        assert desc["artifact_id"].endswith("-" + desc["sha256"])
        assert desc["host_artifact_id"].endswith("-" + desc["sha256"])
        prefix = publish_host_generated_artifact(objects, desc, data)
        assert prefix is not None and prefix["size_bytes"] > 0
        assert objects.get(artifact_object_key(desc), 4 * 1024 * 1024) == data
