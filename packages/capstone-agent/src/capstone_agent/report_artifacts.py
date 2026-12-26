"""Deterministic dual-format report artifact generator (ASD-STE100 Markdown + Zero-Egress Swiss-Editorial HTML).

All figures, tables, findings, limitations, execution steps and evidence citations come
strictly from host-verified execution artifacts — zero extra LLM calls, zero fabricated data,
zero external URLs, zero inline scripts (100% compatible with Capstone's strict CSP preview).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import html
import math
import re
from typing import Any

from .artifacts_bridge import inspect_html_self_contained
from .native_artifact_projection import _id, _identity_digest, _url
from .ste_vocabulary import format_ste_outcome

_FILENAME_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f\s]+')
_NUM_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
_STATUS_PILLS_ZH = {
    "收敛": "is-ok",
    "已收敛": "is-ok",
    "正常": "is-ok",
    "通过": "is-ok",
    "完成": "is-ok",
    "未收敛": "is-warn",
    "不收敛": "is-warn",
    "受限": "is-warn",
    "越限": "is-danger",
    "失败": "is-danger",
}
_STATUS_PILLS_EN = {
    "converged": "is-ok",
    "ok": "is-ok",
    "pass": "is-ok",
    "passed": "is-ok",
    "non-converged": "is-warn",
    "not converged": "is-warn",
    "limited": "is-warn",
    "violation": "is-danger",
    "failed": "is-danger",
}


@dataclass(frozen=True, slots=True)
class ReportDecision:
    generate: bool
    formats: tuple[str, ...]
    title: str
    score: int
    reason: str


def _is_zh(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text or ""))


def _clean_title(raw: str | None, *, fallback_instruction: str = "", fallback_verdict: str = "", zh: bool = True) -> str:
    for candidate in (raw, fallback_instruction, fallback_verdict):
        if not isinstance(candidate, str):
            continue
        cleaned = re.sub(r"\s+", " ", candidate).strip().rstrip("。.;；:：,，!！?？")
        if not cleaned:
            continue
        if len(cleaned) > 48:
            # Prefer a clean clause break before truncating.
            for sep in ("：", ":", "，", ",", "、", " "):
                part = cleaned.split(sep, 1)[0].strip()
                if 8 <= len(part) <= 44:
                    cleaned = part
                    break
            if len(cleaned) > 48:
                cleaned = cleaned[:48].rstrip("，,、:：- ")
        if cleaned:
            return cleaned
    return "分析报告" if zh else "Analysis Report"


def build_report_slug(title: str, *, zh: bool = True) -> str:
    """Produce a safe, readable, bounded filename stem without path separators."""
    stem = _FILENAME_UNSAFE.sub("-", (title or "").strip()).strip("-._")
    if not stem:
        stem = "分析报告" if zh else "analysis-report"
    # Keep stem bounded so adding suffix stays well below 255 UTF-8 bytes.
    while len(stem.encode("utf-8")) > 96 and len(stem) > 1:
        stem = stem[:-1].rstrip("-._")
    return stem or ("分析报告" if zh else "analysis-report")


def _existing_report_formats(existing_artifacts: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> set[str]:
    present: set[str] = set()
    for item in existing_artifacts:
        if not isinstance(item, dict):
            continue
        name = str(item.get("file_name") or "").lower()
        media = str(item.get("media_type") or "").split(";")[0].strip().lower()
        if name.endswith((".html", ".htm")) or media == "text/html":
            present.add("html")
        elif name.endswith((".md", ".markdown")) or media == "text/markdown":
            present.add("md")
    return present


def decide_report_artifacts(
    view: dict[str, Any] | None,
    *,
    instruction: str = "",
    step_snapshots: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    existing_artifacts: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    duration_ms: int | None = None,
    evidence_refs: list[str] | tuple[str, ...] = (),
    result_refs: list[str] | tuple[str, ...] = (),
) -> ReportDecision:
    """Two-signal cooperative report gate: model semantic judgment + deterministic host complexity floor."""
    if not isinstance(view, dict) or view.get("schema") != "capstone-answer-view/1" or not view.get("verdict"):
        return ReportDecision(False, (), "", 0, "no_structured_view")

    zh = _is_zh(str(view.get("verdict") or "") + " " + (instruction or ""))
    report_meta = view.get("report")
    if not isinstance(report_meta, dict):
        report_meta = {}
    model_worthy = report_meta.get("worthy") if isinstance(report_meta.get("worthy"), bool) else None
    requested_formats = tuple(
        f for f in (report_meta.get("formats") or ("md", "html")) if f in {"md", "html"}
    ) or ("md", "html")

    title = _clean_title(
        report_meta.get("title"),
        fallback_instruction=instruction,
        fallback_verdict=str(view.get("verdict") or ""),
        zh=zh,
    )

    # Compute objective execution & substance score (0..6, zero keyword matching).
    op_count = sum(
        len(snap.get("operations") or ())
        for snap in step_snapshots
        if isinstance(snap, dict)
    )
    score = 0
    if len(step_snapshots) >= 3 or op_count >= 3:
        score += 2
    metrics = view.get("metrics") or []
    findings = view.get("findings") or []
    limits = view.get("limits") or []
    basis = view.get("basis") or []
    summary_points = view.get("summary_points") or []
    has_table = isinstance(view.get("table"), dict) and bool(view["table"].get("rows"))
    has_items = isinstance(view.get("items"), dict) and bool(view["items"].get("entries"))
    if len(metrics) >= 3 or has_table or len(findings) >= 2 or has_items:
        score += 2
    if len(basis) >= 3 or len(evidence_refs) >= 1 or len(result_refs) >= 1:
        score += 1
    if len(summary_points) >= 2 or (len(findings) >= 1 and len(limits) >= 1) or (
        isinstance(duration_ms, int) and duration_ms >= 15_000
    ):
        score += 1

    # Respect explicit model opt-out (e.g. user said "don't write a report" or simple Q&A).
    if model_worthy is False:
        return ReportDecision(False, (), title, score, "model_opted_out")

    # Decide eligibility.
    if model_worthy is True:
        # Require minimal verifiable substance so empty/trivial answers never emit junk files.
        has_substance = bool(metrics or has_table or has_items or findings or summary_points or basis or step_snapshots)
        if not has_substance:
            return ReportDecision(False, (), title, score, "insufficient_substance")
        reason = "model_requested"
    else:
        if score < 4:
            return ReportDecision(False, (), title, score, f"below_complexity_floor:{score}")
        reason = f"complexity_auto:{score}"

    existing = _existing_report_formats(existing_artifacts)
    missing = tuple(f for f in requested_formats if f not in existing)
    if not missing:
        return ReportDecision(False, (), title, score, "already_delivered")

    return ReportDecision(True, missing, title, score, reason)


def _format_duration(duration_ms: int | None, *, zh: bool) -> str:
    if not isinstance(duration_ms, int) or duration_ms <= 0:
        return "—"
    sec = duration_ms / 1000.0
    if sec < 60:
        return f"{sec:.1f} 秒" if zh else f"{sec:.1f}s"
    mins, rem = divmod(sec, 60)
    return f"{int(mins)} 分 {rem:.0f} 秒" if zh else f"{int(mins)}m {rem:.0f}s"


def _format_offset(started_ms: int | None, at_ms: int | None) -> str:
    if not isinstance(started_ms, int) or not isinstance(at_ms, int) or at_ms < started_ms:
        return "+0.0s"
    sec = (at_ms - started_ms) / 1000.0
    if sec < 60:
        return f"+{sec:.1f}s"
    mins, rem = divmod(sec, 60)
    return f"+{int(mins)}m {int(rem):02d}s"


def _step_outcome_summary(snap: dict[str, Any], *, zh: bool) -> str:
    ops = snap.get("operations") or []
    ok = sum(1 for op in ops if isinstance(op, dict) and op.get("status") == "ok")
    partial = sum(1 for op in ops if isinstance(op, dict) and op.get("status") == "partial")
    failed = sum(1 for op in ops if isinstance(op, dict) and op.get("status") not in {"ok", "partial"})
    items = max((op.get("items", 0) for op in ops if isinstance(op, dict) and isinstance(op.get("items"), int)), default=0)
    points = max((op.get("points", 0) for op in ops if isinstance(op, dict) and isinstance(op.get("points"), int)), default=0)
    stats: dict[str, Any] = {}
    if ok:
        stats["ok"] = ok
    if partial:
        stats["partial"] = partial
    if failed and snap.get("phase") == "limited":
        stats["failed"] = failed
    if items:
        stats["items"] = items
    if points:
        stats["points"] = points
    if not stats:
        return "受限待调整" if (snap.get("phase") == "limited" and zh) else ("已完成" if zh else "Completed")
    return format_ste_outcome(stats, zh=zh)


def _escape_md_cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_summary_report_markdown(
    view: dict[str, Any],
    *,
    title: str,
    meta: dict[str, Any],
    step_snapshots: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    evidence_refs: list[str] | tuple[str, ...] = (),
    result_refs: list[str] | tuple[str, ...] = (),
) -> str:
    """Render an ASD-STE100 (~80%) executive summary Markdown report."""
    zh = _is_zh(title + " " + str(view.get("verdict") or ""))
    generated_at = str(meta.get("generated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    duration_text = _format_duration(meta.get("duration_ms"), zh=zh)
    attempt_id = str(meta.get("attempt_id") or "—")
    revision = str(meta.get("revision") or "")[:9]

    lines: list[str] = [f"# {title}", ""]
    if zh:
        meta_parts = [f"生成时间：{generated_at}", f"耗时：{duration_text}", f"执行编号：`{attempt_id}`"]
        if revision:
            meta_parts.append(f"版本：`{revision}`")
        lines.append("> " + " · ".join(meta_parts))
    else:
        meta_parts = [f"Generated: {generated_at}", f"Duration: {duration_text}", f"Attempt: `{attempt_id}`"]
        if revision:
            meta_parts.append(f"Revision: `{revision}`")
        lines.append("> " + " · ".join(meta_parts))
    lines.append("")

    # Section 1: Core verdict & summary points
    lines.append("## 一、核心结论" if zh else "## 1. Executive Verdict")
    lines.append("")
    lines.append(f"**{view['verdict']}**")
    summary_points = view.get("summary_points") or []
    if summary_points:
        lines.append("")
        for point in summary_points:
            lines.append(f"- {point}")
    lines.append("")

    # Section 2: Key metrics (primary first)
    metrics = list(view.get("metrics") or [])
    if metrics:
        metrics.sort(key=lambda row: (0 if row.get("primary") is True else 1))
        lines.append("## 二、关键指标速览" if zh else "## 2. Key Metrics")
        lines.append("")
        has_notes = any("note" in row for row in metrics)
        if zh:
            lines.append("| 指标 | 结果 | 说明 |" if has_notes else "| 指标 | 结果 |")
        else:
            lines.append("| Metric | Value | Note |" if has_notes else "| Metric | Value |")
        lines.append("| :--- | ---: | :--- |" if has_notes else "| :--- | ---: |")
        for row in metrics:
            label = _escape_md_cell(row["label"])
            value = f"**{_escape_md_cell(row['value'])}**" if row.get("primary") is True else _escape_md_cell(row["value"])
            if has_notes:
                note = _escape_md_cell(row.get("note", "—"))
                lines.append(f"| {label} | {value} | {note} |")
            else:
                lines.append(f"| {label} | {value} |")
        lines.append("")

    # Section 3: Table / Items / Findings
    table = view.get("table")
    items = view.get("items")
    findings = view.get("findings") or []
    if (isinstance(table, dict) and table.get("rows")) or (isinstance(items, dict) and items.get("entries")) or findings:
        lines.append("## 三、明细与关键发现" if zh else "## 3. Details & Findings")
        lines.append("")
        if isinstance(table, dict) and table.get("columns") and table.get("rows"):
            if table.get("title"):
                lines.append(f"### {table['title']}")
                lines.append("")
            cols = [_escape_md_cell(c) for c in table["columns"]]
            lines.append("| " + " | ".join(cols) + " |")
            lines.append("| " + " | ".join(":---" for _ in cols) + " |")
            for r in table["rows"]:
                lines.append("| " + " | ".join(_escape_md_cell(c) for c in r) + " |")
            lines.append("")
        if isinstance(items, dict) and items.get("entries"):
            if items.get("title"):
                lines.append(f"### {items['title']}")
                lines.append("")
            for entry in items["entries"]:
                lines.append(f"- {entry}")
            lines.append("")
        if findings:
            if (isinstance(table, dict) and table.get("rows")) or (isinstance(items, dict) and items.get("entries")):
                lines.append("### 补充发现" if zh else "### Additional Findings")
                lines.append("")
            for finding in findings:
                lines.append(f"- {finding}")
            lines.append("")

    # Section 4: Limits
    limits = view.get("limits") or []
    if limits:
        lines.append("## 四、边界与说明" if zh else "## 4. Boundaries & Limits")
        lines.append("")
        for item in limits:
            lines.append(f"- {item}")
        lines.append("")

    # Section 5: Scope, Basis & Evidence
    basis = view.get("basis") or []
    if basis or evidence_refs or result_refs:
        lines.append("## 五、口径与可追溯依据" if zh else "## 5. Scope, Basis & Evidence")
        lines.append("")
        for row in basis:
            if zh:
                lines.append(f"- **{row['label']}**：{row['value']}")
            else:
                lines.append(f"- **{row['label']}**: {row['value']}")
        if result_refs:
            joined = "、".join(f"`{r}`" for r in result_refs[:8])
            lines.append(f"- **结果引用**：{joined}" if zh else f"- **Result refs**: {joined}")
        if evidence_refs:
            joined = "、".join(f"`{r}`" for r in evidence_refs[:8])
            lines.append(f"- **证据引用**：{joined}" if zh else f"- **Evidence refs**: {joined}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _parse_numeric_cell(raw: str) -> tuple[float | None, str]:
    text = str(raw or "").strip()
    if not text or len(text) > 32:
        return None, ""
    # Skip dates/timestamps like 2026-12-01 12:53 or 12:53.
    if re.search(r"\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}", text):
        return None, ""
    match = _NUM_RE.search(text)
    if not match:
        return None, ""
    # Ensure the cell is predominantly numeric (not a long sentence containing a number).
    residual = (text[: match.start()] + text[match.end():]).strip()
    if len(residual) > 8:
        return None, ""
    try:
        val = float(match.group(0).replace(",", ""))
    except ValueError:
        return None, ""
    if not math.isfinite(val):
        return None, ""
    return val, residual


def _render_inline_svg_chart(table: dict[str, Any], *, zh: bool) -> str:
    """Deterministically build a clean horizontal bar SVG chart if table has a clear numeric comparison column."""
    cols = table.get("columns") or []
    rows = table.get("rows") or []
    if len(cols) < 2 or not (2 <= len(rows) <= 12):
        return ""

    # Pick first numeric column (preferring index >= 1 so col 0 serves as category label).
    chosen_col = -1
    parsed_series: list[tuple[str, float, str]] = []
    unit_suffix = ""
    for col_idx in range(1, len(cols)):
        vals: list[tuple[str, float, str]] = []
        suffixes: set[str] = set()
        valid = True
        for row in rows:
            if col_idx >= len(row):
                valid = False
                break
            num, suf = _parse_numeric_cell(row[col_idx])
            if num is None or num < 0:
                valid = False
                break
            label = str(row[0]).strip() or f"#{len(vals) + 1}"
            vals.append((label, num, str(row[col_idx]).strip()))
            if suf:
                suffixes.add(suf)
        if valid and len(vals) >= 2:
            # Skip trivial index-only columns (0, 1, 2...) or all-zero series.
            nums = [v[1] for v in vals]
            if max(nums) > 0 and not (nums == list(range(len(nums))) or nums == list(range(1, len(nums) + 1))):
                chosen_col = col_idx
                parsed_series = vals
                unit_suffix = next(iter(suffixes)) if len(suffixes) == 1 else ""
                break

    if chosen_col < 0 or not parsed_series:
        return ""

    max_val = max(v[1] for v in parsed_series)
    col_title = str(cols[chosen_col])
    chart_title = (
        f"{table.get('title') or ''} · {col_title}".strip(" ·")
        if table.get("title")
        else col_title
    )

    width = 680
    label_w = 170
    value_w = 96
    bar_max_w = width - label_w - value_w - 24
    row_h = 34
    top_pad = 36
    bottom_pad = 18
    height = top_pad + len(parsed_series) * row_h + bottom_pad

    svg_parts = [
        f'<figure class="rpt-chart-card">',
        f'<figcaption class="rpt-chart-caption">{html.escape(chart_title)}</figcaption>',
        f'<svg class="rpt-svg-chart" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{html.escape(chart_title)}">',
        f'<title>{html.escape(chart_title)}</title>',
    ]
    # Subtle vertical gridlines (0%, 25%, 50%, 75%, 100%)
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = label_w + bar_max_w * frac
        svg_parts.append(
            f'<line x1="{x:.1f}" y1="{top_pad - 10}" x2="{x:.1f}" y2="{height - bottom_pad}" '
            f'stroke="#E2E8F0" stroke-width="1" {"stroke-dasharray=\"3 3\"" if frac > 0 else ""} />'
        )
        tick_val = max_val * frac
        tick_txt = f"{tick_val:.1f}{unit_suffix}" if max_val < 100 else f"{tick_val:,.0f}{unit_suffix}"
        svg_parts.append(
            f'<text x="{x:.1f}" y="{top_pad - 15}" text-anchor="middle" fill="#64748B" font-size="10.5" '
            f'font-family="ui-monospace,SFMono-Regular,Menlo,monospace">{html.escape(tick_txt)}</text>'
        )

    for idx, (label, num, raw_text) in enumerate(parsed_series):
        y = top_pad + idx * row_h
        bar_y = y + 6
        bar_h = 18
        bar_w = max(3.0, (num / max_val) * bar_max_w)
        is_top = num == max_val
        fill = "#0F5132" if is_top else "#2D7A58"
        short_label = label if len(label) <= 22 else label[:21] + "…"
        svg_parts.append(
            f'<text x="{label_w - 10}" y="{bar_y + 13}" text-anchor="end" fill="#1E293B" font-size="12" '
            f'font-weight="{"600" if is_top else "400"}">{html.escape(short_label)}</text>'
        )
        svg_parts.append(
            f'<rect x="{label_w}" y="{bar_y}" width="{bar_w:.1f}" height="{bar_h}" rx="4" fill="{fill}" />'
        )
        svg_parts.append(
            f'<text x="{label_w + bar_w + 8:.1f}" y="{bar_y + 13}" text-anchor="start" '
            f'fill="{"#0F5132" if is_top else "#334155"}" font-size="12" font-weight="{"700" if is_top else "500"}" '
            f'font-family="ui-monospace,SFMono-Regular,Menlo,monospace">{html.escape(raw_text)}</text>'
        )

    svg_parts.append("</svg></figure>")
    return "\n".join(svg_parts)


def _render_table_cell_html(raw: str, *, is_numeric_col: bool) -> str:
    text = str(raw or "").strip()
    lower = text.lower()
    pill_cls = _STATUS_PILLS_ZH.get(text) or _STATUS_PILLS_EN.get(lower)
    if pill_cls:
        return f'<td class="is-status"><span class="rpt-pill {pill_cls}">{html.escape(text)}</span></td>'
    cls = ' class="is-num"' if is_numeric_col else ""
    return f"<td{cls}>{html.escape(text)}</td>"


_REPORT_HTML_CSS = """
:root {
  --ink: #0F172A;
  --ink-2: #334155;
  --muted: #64748B;
  --paper: #F8FAF9;
  --card: #FFFFFF;
  --border: #E2E8F0;
  --border-strong: #CBD5E1;
  --brand: #0F5132;
  --brand-soft: #ECFDF5;
  --brand-mid: #10B981;
  --warn: #B45309;
  --warn-soft: #FFFBEB;
  --warn-border: #FDE68A;
  --danger: #B91C1C;
  --danger-soft: #FEF2F2;
  --mono: 'SF Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Inter', system-ui, -apple-system, sans-serif;
}
*, *::before, *::after { box-sizing: border-box; }
html { scroll-behavior: smooth; background: var(--paper); color: var(--ink); font-family: var(--sans); font-size: 15px; line-height: 1.65; -webkit-font-smoothing: antialiased; }
@media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
body { margin: 0; padding: 0; background: var(--paper); color: var(--ink); }
.rpt-masthead { background: #0F172A; color: #F8FAFC; border-top: 4px solid var(--brand-mid); padding: 28px 24px 24px; }
.rpt-masthead-inner { max-width: 1120px; margin: 0 auto; }
.rpt-eyebrow { display: inline-flex; align-items: center; gap: 8px; font-size: 11.5px; letter-spacing: 0.08em; text-transform: uppercase; color: #A7F3D0; font-weight: 600; margin-bottom: 10px; }
.rpt-eyebrow-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--brand-mid); display: inline-block; }
.rpt-title { margin: 0 0 14px; font-size: clamp(22px, 3vw, 29px); line-height: 1.28; font-weight: 700; letter-spacing: -0.015em; color: #FFFFFF; }
.rpt-meta-bar { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 12.5px; color: #CBD5E1; }
.rpt-meta-chip { display: inline-flex; align-items: center; gap: 6px; }
.rpt-meta-code { font-family: var(--mono); font-size: 11.5px; background: rgba(255,255,255,0.09); border: 1px solid rgba(255,255,255,0.14); padding: 1px 7px; border-radius: 4px; color: #E2E8F0; }
.rpt-shell { max-width: 1120px; margin: 0 auto; padding: 24px 20px 56px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 24px; }
@media (min-width: 1024px) {
  .rpt-shell { grid-template-columns: 204px minmax(0, 1fr); align-items: start; gap: 32px; padding: 32px 24px 64px; }
}
.rpt-toc { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }
@media (min-width: 1024px) { .rpt-toc { position: sticky; top: 20px; } }
.rpt-toc-title { font-size: 11.5px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--muted); margin: 0 0 10px; }
.rpt-toc-list { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px 12px; }
@media (min-width: 1024px) { .rpt-toc-list { flex-direction: column; gap: 4px; } }
.rpt-toc-list a { display: block; font-size: 13px; color: var(--ink-2); text-decoration: none; padding: 4px 8px; border-radius: 6px; transition: background 150ms ease, color 150ms ease; }
.rpt-toc-list a:hover, .rpt-toc-list a:focus-visible { background: var(--brand-soft); color: var(--brand); outline: none; }
.rpt-main { display: flex; flex-direction: column; gap: 22px; min-width: 0; }
.rpt-section { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 22px 24px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03); }
.rpt-section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 0 0 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
.rpt-section-title { margin: 0; font-size: 16px; font-weight: 700; color: var(--ink); letter-spacing: -0.01em; }
.rpt-section-tag { font-size: 11.5px; color: var(--muted); font-family: var(--mono); }
.rpt-verdict-card { background: linear-gradient(135deg, #FFFFFF 0%, #F2FBF7 100%); border: 1px solid #C6EBD9; border-left: 4px solid var(--brand); }
.rpt-verdict-text { margin: 0; font-size: 17px; font-weight: 600; line-height: 1.55; color: var(--ink); }
.rpt-points { margin: 14px 0 0; padding-left: 20px; color: var(--ink-2); }
.rpt-points li { margin: 6px 0; }
.rpt-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
.rpt-kpi { background: #F8FAFC; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }
.rpt-kpi.is-primary { background: #FFFFFF; border-color: #A7DFC5; box-shadow: 0 2px 6px rgba(15, 81, 50, 0.06); }
.rpt-kpi-label { font-size: 12px; font-weight: 600; color: var(--muted); }
.rpt-kpi-value { font-family: var(--mono); font-variant-numeric: tabular-nums; font-size: 21px; font-weight: 700; color: var(--ink); line-height: 1.25; word-break: break-word; }
.rpt-kpi.is-primary .rpt-kpi-value { color: var(--brand); }
.rpt-kpi-note { font-size: 12px; color: var(--muted); line-height: 1.45; margin-top: 2px; }
.rpt-chart-card { margin: 0 0 18px; padding: 16px 18px; background: #FAFCFB; border: 1px solid var(--border); border-radius: 10px; }
.rpt-chart-caption { font-size: 13px; font-weight: 600; color: var(--ink-2); margin-bottom: 10px; }
.rpt-svg-chart { display: block; max-width: 100%; height: auto; }
.capstone-html-table-scroll { width: 100%; overflow-x: auto; border: 1px solid var(--border); border-radius: 8px; }
.rpt-table { width: 100%; border-collapse: collapse; font-size: 13.5px; }
.rpt-table th { background: #F1F5F9; color: var(--ink-2); font-weight: 600; text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border-strong); white-space: nowrap; }
.rpt-table td { padding: 9px 12px; border-bottom: 1px solid var(--border); color: var(--ink); vertical-align: top; }
.rpt-table tbody tr:last-child td { border-bottom: none; }
.rpt-table tbody tr:nth-child(even) { background: #FAFBFD; }
.rpt-table th.is-num, .rpt-table td.is-num { text-align: right; font-family: var(--mono); font-variant-numeric: tabular-nums; white-space: nowrap; }
.rpt-pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; line-height: 1.4; }
.rpt-pill.is-ok { background: var(--brand-soft); color: var(--brand); }
.rpt-pill.is-warn { background: var(--warn-soft); color: var(--warn); }
.rpt-pill.is-danger { background: var(--danger-soft); color: var(--danger); }
.rpt-list { margin: 0; padding-left: 20px; color: var(--ink-2); }
.rpt-list li { margin: 7px 0; }
.rpt-limits { background: var(--warn-soft); border-color: var(--warn-border); }
.rpt-limits .rpt-section-title { color: var(--warn); }
.rpt-limits .rpt-list { color: #78350F; }
.rpt-dl { margin: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
@media (min-width: 640px) { .rpt-dl { grid-template-columns: 160px minmax(0, 1fr); gap: 10px 16px; } }
.rpt-dl dt { font-size: 12.5px; font-weight: 600; color: var(--muted); }
.rpt-dl dd { margin: 0; font-size: 13px; color: var(--ink-2); word-break: break-word; font-family: var(--sans); }
.rpt-refs { margin-top: 14px; padding-top: 12px; border-top: 1px dashed var(--border-strong); display: flex; flex-wrap: wrap; gap: 6px; }
.rpt-ref-chip { font-family: var(--mono); font-size: 11.5px; background: #F1F5F9; border: 1px solid var(--border); color: var(--ink-2); padding: 2px 8px; border-radius: 5px; word-break: break-all; }
.rpt-trace details { margin: 0; }
.rpt-trace summary { cursor: pointer; font-size: 14px; font-weight: 600; color: var(--ink-2); list-style: none; display: flex; align-items: center; justify-content: space-between; }
.rpt-trace summary::-webkit-details-marker { display: none; }
.rpt-trace-hint { font-size: 12px; font-weight: 500; color: var(--muted); }
.rpt-timeline { list-style: none; margin: 14px 0 0; padding: 0; border-left: 1.5px solid var(--border-strong); margin-left: 6px; }
.rpt-timeline li { position: relative; padding: 6px 0 6px 16px; display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 12px; font-size: 13px; }
.rpt-timeline li::before { content: ''; position: absolute; left: -5px; top: 13px; width: 8px; height: 8px; border-radius: 50%; background: var(--brand-mid); border: 2px solid var(--card); }
.rpt-timeline li.is-limited::before { background: var(--warn); }
.rpt-tl-left { display: inline-flex; align-items: baseline; gap: 10px; min-width: 0; }
.rpt-tl-time { font-family: var(--mono); font-variant-numeric: tabular-nums; font-size: 12px; color: var(--muted); min-width: 56px; }
.rpt-tl-action { color: var(--ink); font-weight: 500; }
.rpt-tl-outcome { font-size: 12px; color: var(--muted); background: #F1F5F9; padding: 1px 8px; border-radius: 999px; }
.rpt-timeline li.is-limited .rpt-tl-outcome { background: var(--warn-soft); color: var(--warn); }
.rpt-footer { max-width: 1120px; margin: 0 auto; padding: 0 24px 36px; font-size: 12px; color: var(--muted); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }
@media print {
  html, body { background: #FFFFFF; font-size: 12.5px; }
  .rpt-masthead { background: #FFFFFF; color: #0F172A; border-bottom: 2px solid #0F172A; padding: 12px 0; }
  .rpt-title { color: #0F172A; font-size: 20px; }
  .rpt-eyebrow { color: #0F5132; }
  .rpt-meta-bar, .rpt-meta-code { color: #334155; background: transparent; border-color: #CBD5E1; }
  .rpt-shell { display: block; padding: 12px 0; }
  .rpt-toc { display: none; }
  .rpt-section { box-shadow: none; break-inside: avoid; margin-bottom: 14px; padding: 14px 16px; }
  .rpt-kpi { break-inside: avoid; }
}
""".strip()


def render_formal_report_html(
    view: dict[str, Any],
    *,
    title: str,
    meta: dict[str, Any],
    step_snapshots: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    evidence_refs: list[str] | tuple[str, ...] = (),
    result_refs: list[str] | tuple[str, ...] = (),
) -> str:
    """Render a zero-egress, zero-JS, Swiss-editorial standalone single-file HTML report."""
    zh = _is_zh(title + " " + str(view.get("verdict") or ""))
    lang = "zh-CN" if zh else "en"
    generated_at = str(meta.get("generated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    duration_text = _format_duration(meta.get("duration_ms"), zh=zh)
    attempt_id = str(meta.get("attempt_id") or "—")
    revision = str(meta.get("revision") or "")[:9]

    toc_entries: list[tuple[str, str]] = [("sec-verdict", "核心结论" if zh else "Executive Verdict")]
    sections_html: list[str] = []

    # 1. Verdict Hero
    points_html = ""
    summary_points = view.get("summary_points") or []
    if summary_points:
        items_li = "".join(f"<li>{html.escape(p)}</li>" for p in summary_points)
        points_html = f'<ul class="rpt-points">{items_li}</ul>'
    sections_html.append(
        f'<section id="sec-verdict" class="rpt-section rpt-verdict-card">'
        f'<div class="rpt-section-head"><h2 class="rpt-section-title">{"核心结论" if zh else "Executive Verdict"}</h2>'
        f'<span class="rpt-section-tag">SUMMARY</span></div>'
        f'<p class="rpt-verdict-text">{html.escape(view["verdict"])}</p>{points_html}</section>'
    )

    # 2. KPI Metrics
    metrics = list(view.get("metrics") or [])
    if metrics:
        metrics.sort(key=lambda row: (0 if row.get("primary") is True else 1))
        has_explicit_primary = any(row.get("primary") is True for row in metrics)
        toc_entries.append(("sec-metrics", "关键指标" if zh else "Key Metrics"))
        cards = []
        for idx, row in enumerate(metrics):
            is_prim = row.get("primary") is True or (not has_explicit_primary and idx == 0)
            note_html = f'<span class="rpt-kpi-note">{html.escape(row["note"])}</span>' if row.get("note") else ""
            cards.append(
                f'<div class="rpt-kpi{" is-primary" if is_prim else ""}">'
                f'<span class="rpt-kpi-label">{html.escape(row["label"])}</span>'
                f'<span class="rpt-kpi-value">{html.escape(row["value"])}</span>'
                f"{note_html}</div>"
            )
        sections_html.append(
            f'<section id="sec-metrics" class="rpt-section">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{"关键指标" if zh else "Key Metrics"}</h2>'
            f'<span class="rpt-section-tag">{len(metrics)} METRICS</span></div>'
            f'<div class="rpt-kpi-grid">{"".join(cards)}</div></section>'
        )

    # 3. Data Table (+ optional inline SVG chart)
    table = view.get("table")
    if isinstance(table, dict) and table.get("columns") and table.get("rows"):
        table_title = str(table.get("title") or ("明细数据" if zh else "Data Table"))
        toc_entries.append(("sec-table", table_title[:16]))
        cols = table["columns"]
        rows = table["rows"]
        # Detect numeric columns for clean right alignment.
        numeric_cols = set()
        for col_idx in range(len(cols)):
            nums = [
                _parse_numeric_cell(r[col_idx])[0]
                for r in rows
                if col_idx < len(r)
            ]
            if nums and sum(1 for n in nums if n is not None) >= max(1, math.ceil(len(nums) * 0.7)):
                numeric_cols.add(col_idx)
        chart_html = _render_inline_svg_chart(table, zh=zh)
        thead = "".join(
            f'<th{" class=\"is-num\"" if i in numeric_cols else ""}>{html.escape(c)}</th>'
            for i, c in enumerate(cols)
        )
        tbody_rows = []
        for r in rows:
            tds = "".join(
                _render_table_cell_html(r[i] if i < len(r) else "—", is_numeric_col=(i in numeric_cols))
                for i in range(len(cols))
            )
            tbody_rows.append(f"<tr>{tds}</tr>")
        sections_html.append(
            f'<section id="sec-table" class="rpt-section">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{html.escape(table_title)}</h2>'
            f'<span class="rpt-section-tag">{len(rows)} ROWS</span></div>'
            f"{chart_html}"
            f'<div class="capstone-html-table-scroll"><table class="rpt-table">'
            f'<thead><tr>{thead}</tr></thead><tbody>{"".join(tbody_rows)}</tbody></table></div></section>'
        )

    # 4. Items (action points / checklist / recommendations)
    items = view.get("items")
    if isinstance(items, dict) and items.get("entries"):
        items_title = str(items.get("title") or ("核心要点" if zh else "Key Points"))
        toc_entries.append(("sec-items", items_title[:16]))
        li = "".join(f"<li>{html.escape(e)}</li>" for e in items["entries"])
        sections_html.append(
            f'<section id="sec-items" class="rpt-section">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{html.escape(items_title)}</h2>'
            f'<span class="rpt-section-tag">{len(items["entries"])} ITEMS</span></div>'
            f'<ul class="rpt-list">{li}</ul></section>'
        )

    # 5. Findings
    findings = view.get("findings") or []
    if findings:
        toc_entries.append(("sec-findings", "关键发现" if zh else "Key Findings"))
        li = "".join(f"<li>{html.escape(f)}</li>" for f in findings)
        sections_html.append(
            f'<section id="sec-findings" class="rpt-section">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{"补充发现" if zh else "Key Findings"}</h2>'
            f'<span class="rpt-section-tag">{len(findings)} FINDINGS</span></div>'
            f'<ul class="rpt-list">{li}</ul></section>'
        )

    # 6. Boundaries & Limits
    limits = view.get("limits") or []
    if limits:
        toc_entries.append(("sec-limits", "边界与限制" if zh else "Limits"))
        li = "".join(f"<li>{html.escape(lim)}</li>" for lim in limits)
        sections_html.append(
            f'<section id="sec-limits" class="rpt-section rpt-limits">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{"边界与限制" if zh else "Boundaries & Limits"}</h2>'
            f'<span class="rpt-section-tag">{len(limits)} NOTES</span></div>'
            f'<ul class="rpt-list">{li}</ul></section>'
        )

    # 7. Default-collapsed Execution Trace Summary
    if step_snapshots:
        toc_entries.append(("sec-trace", "执行轨迹" if zh else "Execution Trace"))
        ordered_snaps = sorted(
            (s for s in step_snapshots if isinstance(s, dict)),
            key=lambda s: (s.get("step") or 0, s.get("settled_at_ms") or 0),
        )
        t0_ms = meta.get("started_at_ms")
        if not isinstance(t0_ms, int):
            starts = [s["started_at_ms"] for s in ordered_snaps if type(s.get("started_at_ms")) is int]
            t0_ms = min(starts) if starts else None
        tl_items = []
        for snap in ordered_snaps:
            phase = snap.get("phase")
            cls = ' class="is-limited"' if phase == "limited" else ""
            offset = _format_offset(t0_ms, snap.get("settled_at_ms") or snap.get("started_at_ms"))
            action = str(snap.get("action") or "")
            outcome = _step_outcome_summary(snap, zh=zh)
            tl_items.append(
                f"<li{cls}><span class=\"rpt-tl-left\">"
                f'<span class="rpt-tl-time">{html.escape(offset)}</span>'
                f'<span class="rpt-tl-action">{html.escape(action)}</span></span>'
                f'<span class="rpt-tl-outcome">{html.escape(outcome)}</span></li>'
            )
        summary_label = (
            f"执行轨迹摘要（共 {len(ordered_snaps)} 步，耗时 {duration_text}）"
            if zh
            else f"Execution Trace ({len(ordered_snaps)} steps, {duration_text})"
        )
        hint_label = "点击展开明细" if zh else "Expand details"
        sections_html.append(
            f'<section id="sec-trace" class="rpt-section rpt-trace">'
            f'<details><summary><span>{html.escape(summary_label)}</span>'
            f'<span class="rpt-trace-hint">{html.escape(hint_label)}</span></summary>'
            f'<ol class="rpt-timeline">{"".join(tl_items)}</ol></details></section>'
        )

    # 8. Scope, Basis & Traceable Evidence Footer
    basis = view.get("basis") or []
    if basis or evidence_refs or result_refs:
        toc_entries.append(("sec-basis", "口径与依据" if zh else "Scope & Basis"))
        dl_rows = "".join(
            f"<dt>{html.escape(row['label'])}</dt><dd>{html.escape(row['value'])}</dd>"
            for row in basis
        )
        refs_chips = "".join(
            f'<span class="rpt-ref-chip">{html.escape(r)}</span>'
            for r in [*result_refs[:8], *evidence_refs[:8]]
        )
        refs_html = f'<div class="rpt-refs" aria-label="{"权威引用" if zh else "References"}">{refs_chips}</div>' if refs_chips else ""
        sections_html.append(
            f'<section id="sec-basis" class="rpt-section">'
            f'<div class="rpt-section-head"><h2 class="rpt-section-title">{"口径与依据" if zh else "Scope, Basis & Evidence"}</h2>'
            f'<span class="rpt-section-tag">PROVENANCE</span></div>'
            f'<dl class="rpt-dl">{dl_rows}</dl>{refs_html}</section>'
        )

    toc_html = "".join(f'<li><a href="#{sid}">{html.escape(lbl)}</a></li>' for sid, lbl in toc_entries)
    rev_chip = f'<span class="rpt-meta-chip">{"源码" if zh else "Rev"} <code class="rpt-meta-code">{html.escape(revision)}</code></span>' if revision else ""

    document = (
        f'<!DOCTYPE html>\n<html lang="{lang}">\n<head>\n'
        f'<meta charset="utf-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>\n{_REPORT_HTML_CSS}\n</style>\n"
        f"</head>\n<body>\n"
        f'<header class="rpt-masthead"><div class="rpt-masthead-inner">'
        f'<div class="rpt-eyebrow"><span class="rpt-eyebrow-dot" aria-hidden="true"></span>'
        f'{"CAPSTONE 正式分析报告" if zh else "CAPSTONE EXECUTIVE REPORT"}</div>'
        f'<h1 class="rpt-title">{html.escape(title)}</h1>'
        f'<div class="rpt-meta-bar">'
        f'<span class="rpt-meta-chip">{"生成时间" if zh else "Generated"}：{html.escape(generated_at)}</span>'
        f'<span class="rpt-meta-chip">{"执行耗时" if zh else "Duration"}：{html.escape(duration_text)}</span>'
        f'<span class="rpt-meta-chip">{"执行编号" if zh else "Attempt"} <code class="rpt-meta-code">{html.escape(attempt_id)}</code></span>'
        f"{rev_chip}</div></div></header>\n"
        f'<div class="rpt-shell">'
        f'<nav class="rpt-toc" aria-label="{"报告目录" if zh else "Table of contents"}">'
        f'<p class="rpt-toc-title">{"目录导航" if zh else "Contents"}</p>'
        f'<ul class="rpt-toc-list">{toc_html}</ul></nav>'
        f'<main class="rpt-main">{"".join(sections_html)}</main>'
        f"</div>\n"
        f'<footer class="rpt-footer">'
        f'<span>{"本报告由 Capstone 确定性报告引擎依据本轮已核验结果自动生成，未引入外部网络资源。" if zh else "Deterministically generated by Capstone from verified current-run observations with zero external assets."}</span>'
        f'<span>{html.escape(generated_at)}</span></footer>\n'
        f"</body>\n</html>\n"
    )
    check = inspect_html_self_contained(document)
    if not check.get("self_contained"):
        raise ValueError(f"generated report HTML contains external references: {check.get('blocked_external_refs')}")
    return document


def _build_artifact_descriptor(
    *,
    claim,
    task_id: str,
    executor_identity: dict[str, Any],
    file_name: str,
    media_type: str,
    data: bytes,
    presentation_role: str,
    parent_attempt_id: str | None = None,
) -> dict[str, Any]:
    parent = claim.attempt.attempt_id
    producer = parent if parent_attempt_id is None else _id(parent_attempt_id)
    context = claim.task_context
    digest = sha256(data).hexdigest()
    host_id = "file-" + sha256(file_name.encode("utf-8")).hexdigest()[:16] + "-" + digest
    public_id = "file-" + sha256((task_id + "\0" + host_id).encode("utf-8")).hexdigest()[:16] + "-" + digest
    return {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": claim.thread_id,
        "run_id": claim.run_id,
        "turn_id": claim.attempt.turn_id,
        "attempt_id": parent,
        "work_id": None if context is None else context.binding.work_id,
        "producer_attempt_id": producer,
        "task_snapshot_id": None if context is None else context.snapshot_id,
        "goal_revision": None if context is None else context.goal_revision,
        "task_id": task_id,
        "artifact_id": public_id,
        "host_artifact_id": host_id,
        "executor_identity_sha256": _identity_digest(executor_identity),
        "source_status": "completed",
        "file_name": file_name,
        "media_type": media_type,
        "sha256": digest,
        "size_bytes": len(data),
        "download_url": _url(claim.thread_id, parent, public_id),
        "presentation_role": presentation_role,
        "delivery_status": "completed",
    }


def synthesize_report_artifacts(
    *,
    claim,
    task_id: str,
    executor_identity: dict[str, Any],
    view: dict[str, Any] | None,
    instruction: str = "",
    step_snapshots: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    existing_artifacts: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    started_at_ms: int | None = None,
    duration_ms: int | None = None,
    revision: str | None = None,
    evidence_refs: list[str] | tuple[str, ...] = (),
    result_refs: list[str] | tuple[str, ...] = (),
    parent_attempt_id: str | None = None,
) -> tuple[ReportDecision, list[tuple[dict[str, Any], bytes]]]:
    """Evaluate report worthiness and deterministically synthesize (.html primary, .md support) artifacts."""
    decision = decide_report_artifacts(
        view,
        instruction=instruction,
        step_snapshots=step_snapshots,
        existing_artifacts=existing_artifacts,
        duration_ms=duration_ms,
        evidence_refs=evidence_refs,
        result_refs=result_refs,
    )
    if not decision.generate or view is None:
        return decision, []

    zh = _is_zh(decision.title + " " + str(view.get("verdict") or ""))
    slug = build_report_slug(decision.title, zh=zh)
    now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
    meta = {
        "generated_at": now_str,
        "started_at_ms": started_at_ms,
        "duration_ms": duration_ms,
        "attempt_id": claim.attempt.attempt_id,
        "revision": revision or "",
    }

    outputs: list[tuple[dict[str, Any], bytes]] = []
    # Publish primary HTML report first, then support summary Markdown report.
    if "html" in decision.formats:
        html_name = f"{slug}-正式报告.html" if zh else f"{slug}-report.html"
        html_bytes = render_formal_report_html(
            view,
            title=decision.title,
            meta=meta,
            step_snapshots=step_snapshots,
            evidence_refs=evidence_refs,
            result_refs=result_refs,
        ).encode("utf-8")
        outputs.append((
            _build_artifact_descriptor(
                claim=claim,
                task_id=task_id,
                executor_identity=executor_identity,
                file_name=html_name,
                media_type="text/html",
                data=html_bytes,
                presentation_role="primary",
                parent_attempt_id=parent_attempt_id,
            ),
            html_bytes,
        ))
    if "md" in decision.formats:
        md_name = f"{slug}-摘要报告.md" if zh else f"{slug}-summary.md"
        md_bytes = render_summary_report_markdown(
            view,
            title=decision.title,
            meta=meta,
            step_snapshots=step_snapshots,
            evidence_refs=evidence_refs,
            result_refs=result_refs,
        ).encode("utf-8")
        outputs.append((
            _build_artifact_descriptor(
                claim=claim,
                task_id=task_id,
                executor_identity=executor_identity,
                file_name=md_name,
                media_type="text/markdown",
                data=md_bytes,
                presentation_role="support",
                parent_attempt_id=parent_attempt_id,
            ),
            md_bytes,
        ))
    return decision, outputs
