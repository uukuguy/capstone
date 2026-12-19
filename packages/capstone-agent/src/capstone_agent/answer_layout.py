"""Deterministic ASD-STE100 (~80%) layout engine for structured formal answers and folded summaries."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

from .ste_vocabulary import apply_replacements

SCHEMA = "capstone-answer-view/1"
STRUCTURED_ANSWER_VIEW_INSTRUCTION = (
    '完成工具调用后，把整个 JSON 对象放在唯一一对 <capstone-answer> 和 </capstone-answer> 内，不要使用 Markdown 代码围栏，闭合标签后不要输出内容。'
    '统一输出结构化结果对象（宿主将用本地确定性脚本同时生成折叠摘要与正式排版）：'
    '{"schema":"capstone-answer-view/1","verdict":"一句话直接结论","metrics":[{"label":"指标名","value":"精确数值与单位","note":"时间或口径说明"}],'
    '"findings":["精炼补充发现（可选）"],"limits":["影响结论的限制或单位缺失说明（如有）"],"basis":[{"label":"对象/窗口/数据源/计算式","value":"保留精确编码与方法"}]}。'
    '表达遵循 ASD-STE100 精炼技术风格：直接结论前置、主动短句、通俗受控术语，不写长篇报告背景套话，不暴露内部工具名或原始 JSON 黑话；'
    '所有数值、时间与限制必须严格来自本轮已核验结果，不得编造或越权给合规判断。'
)
_CODE_FENCE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$", re.IGNORECASE)
_ALLOWED_TOP_KEYS = frozenset({"schema", "verdict", "metrics", "findings", "limits", "basis"})
_UNSAFE_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


@dataclass(frozen=True, slots=True)
class RenderedAnswerLayout:
    formal_markdown: str
    summary_markdown: str
    view: dict[str, Any]


def _clean_text(value: Any, *, max_len: int, zh: bool, normalize_jargon: bool = True) -> str | None:
    if not isinstance(value, str):
        return None
    text = _UNSAFE_CONTROL.sub("", value).strip()
    text = re.sub(r"\s+", " ", text)
    if not text or len(text) > max_len:
        return None
    if normalize_jargon:
        text = apply_replacements(text, zh=zh)
    return text or None


def _is_zh(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def _escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _parse_metric(item: Any, *, zh: bool) -> dict[str, str] | None:
    if not isinstance(item, dict):
        return None
    if not {"label", "value"} <= set(item) or set(item) - {"label", "value", "note"}:
        return None
    label = _clean_text(item.get("label"), max_len=80, zh=zh, normalize_jargon=True)
    # Preserve exact numeric/code value without altering digits or units.
    val_raw = item.get("value")
    if isinstance(val_raw, (int, float)) and not isinstance(val_raw, bool):
        val_raw = str(val_raw)
    value = _clean_text(val_raw, max_len=120, zh=zh, normalize_jargon=False)
    if not label or not value:
        return None
    entry = {"label": label, "value": value}
    if item.get("note") is not None:
        note = _clean_text(item.get("note"), max_len=140, zh=zh, normalize_jargon=True)
        if note:
            entry["note"] = note
    return entry


def _parse_basis(raw_basis: Any, *, zh: bool) -> list[dict[str, str]]:
    """Accept either list[{label, value}] or dict[str, str]; preserve technical codes verbatim."""
    rows: list[dict[str, str]] = []
    if isinstance(raw_basis, list):
        for item in raw_basis[:12]:
            if not isinstance(item, dict):
                continue
            label = _clean_text(item.get("label"), max_len=64, zh=zh, normalize_jargon=True)
            value = _clean_text(item.get("value"), max_len=360, zh=zh, normalize_jargon=False)
            if label and value:
                rows.append({"label": label, "value": value})
    elif isinstance(raw_basis, dict):
        key_labels_zh = {
            "object": "对象",
            "window": "时间窗口",
            "source": "数据源与口径",
            "formula": "计算定义",
            "scope": "适用范围",
            "alignment": "对齐方式",
        }
        key_labels_en = {
            "object": "Object",
            "window": "Window",
            "source": "Source",
            "formula": "Formula",
            "scope": "Scope",
            "alignment": "Alignment",
        }
        labels = key_labels_zh if zh else key_labels_en
        for key, raw_val in list(raw_basis.items())[:12]:
            if not isinstance(key, str):
                continue
            label = labels.get(key.strip().lower()) or _clean_text(key, max_len=64, zh=zh, normalize_jargon=True)
            value = _clean_text(raw_val, max_len=360, zh=zh, normalize_jargon=False)
            if label and value:
                rows.append({"label": label, "value": value})
    return rows


def parse_answer_view(raw: str) -> dict[str, Any] | None:
    """Parse and validate a capstone-answer-view/1 JSON object; return None for non-view text."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    stripped = raw.strip()
    fenced = _CODE_FENCE.fullmatch(stripped)
    candidate = fenced.group(1).strip() if fenced is not None else stripped
    if not candidate.startswith("{"):
        return None
    try:
        decoded = json.loads(candidate)
    except ValueError:
        try:
            decoded = json.loads(candidate, strict=False)
        except ValueError:
            return None
    if not isinstance(decoded, dict):
        return None
    if decoded.get("schema") != SCHEMA or set(decoded) - _ALLOWED_TOP_KEYS:
        return None
    raw_verdict = decoded.get("verdict")
    if not isinstance(raw_verdict, str) or not raw_verdict.strip():
        return None
    zh = _is_zh(raw_verdict)
    verdict = _clean_text(raw_verdict, max_len=320, zh=zh, normalize_jargon=True)
    if not verdict:
        return None

    metrics: list[dict[str, str]] = []
    raw_metrics = decoded.get("metrics")
    if isinstance(raw_metrics, list):
        for item in raw_metrics[:16]:
            parsed = _parse_metric(item, zh=zh)
            if parsed is not None:
                metrics.append(parsed)

    findings: list[str] = []
    raw_findings = decoded.get("findings")
    if isinstance(raw_findings, list):
        for item in raw_findings[:12]:
            cleaned = _clean_text(item, max_len=240, zh=zh, normalize_jargon=True)
            if cleaned:
                findings.append(cleaned)

    limits: list[str] = []
    raw_limits = decoded.get("limits")
    if isinstance(raw_limits, list):
        for item in raw_limits[:12]:
            cleaned = _clean_text(item, max_len=240, zh=zh, normalize_jargon=True)
            if cleaned:
                limits.append(cleaned)

    basis = _parse_basis(decoded.get("basis"), zh=zh)

    view: dict[str, Any] = {
        "schema": SCHEMA,
        "verdict": verdict,
        "metrics": metrics,
        "findings": findings,
        "limits": limits,
        "basis": basis,
    }
    return view


def render_formal_markdown(view: dict[str, Any]) -> str:
    """Deterministically render a crisp, scannable formal Markdown answer (no report walls)."""
    zh = _is_zh(view["verdict"])
    sections: list[str] = [f"**{view['verdict']}**"]

    metrics = view.get("metrics") or []
    if metrics:
        has_notes = any("note" in row for row in metrics)
        if zh:
            header = "| 指标 | 结果 | 说明 |" if has_notes else "| 指标 | 结果 |"
        else:
            header = "| Metric | Value | Note |" if has_notes else "| Metric | Value |"
        divider = "| :--- | ---: | :--- |" if has_notes else "| :--- | ---: |"
        lines = [header, divider]
        for row in metrics:
            label = _escape_table_cell(row["label"])
            value = _escape_table_cell(row["value"])
            if has_notes:
                note = _escape_table_cell(row.get("note", "—"))
                lines.append(f"| {label} | **{value}** | {note} |")
            else:
                lines.append(f"| {label} | **{value}** |")
        sections.append("\n".join(lines))

    findings = view.get("findings") or []
    if findings:
        title = "#### 补充发现" if zh else "#### Key Findings"
        sections.append(title + "\n" + "\n".join(f"- {item}" for item in findings))

    limits = view.get("limits") or []
    if limits:
        title = "#### 边界与限制" if zh else "#### Limits"
        sections.append(title + "\n" + "\n".join(f"- {item}" for item in limits))

    basis = view.get("basis") or []
    if basis:
        title = "#### 口径与依据" if zh else "#### Scope & Basis"
        sections.append(title + "\n" + "\n".join(f"- **{row['label']}**：{row['value']}" if zh else f"- **{row['label']}**: {row['value']}" for row in basis))

    return "\n\n".join(sections)


def render_summary_markdown(view: dict[str, Any], *, max_chars: int = 480) -> str:
    """Deterministically render a compact folded summary from the exact same verified view."""
    zh = _is_zh(view["verdict"])
    lines: list[str] = [f"**{view['verdict']}**"]

    for row in (view.get("metrics") or [])[:4]:
        note = f"（{row['note']}）" if (row.get("note") and zh) else (f" ({row['note']})" if row.get("note") else "")
        sep = "：" if zh else ": "
        candidate = f"- {row['label']}{sep}**{row['value']}**{note}"
        if len("\n".join(lines + [candidate])) <= max_chars:
            lines.append(candidate)

    limits = view.get("limits") or []
    if limits:
        prefix = "限制：" if zh else "Limits: "
        joined = ("；" if zh else "; ").join(limits[:2])
        candidate = f"- {prefix}{joined}"
        if len("\n".join(lines + [candidate])) <= max_chars:
            lines.append(candidate)

    rendered = "\n".join(lines)
    if len(rendered) > max_chars:
        rendered = rendered[: max_chars - 1].rstrip() + "…"
    return rendered


def resolve_answer_layout(raw: str, *, summary_max_chars: int = 480) -> RenderedAnswerLayout | None:
    """Parse capstone-answer-view/1 and produce deterministic formal + summary Markdown + view dict."""
    view = parse_answer_view(raw)
    if view is None:
        return None
    return RenderedAnswerLayout(
        formal_markdown=render_formal_markdown(view),
        summary_markdown=render_summary_markdown(view, max_chars=summary_max_chars),
        view=view,
    )
