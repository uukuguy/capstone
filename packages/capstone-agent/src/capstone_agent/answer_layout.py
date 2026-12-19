"""Deterministic ASD-STE100 (~80%) composable layout engine for structured answers and executive summaries."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

from .ste_vocabulary import apply_replacements

SCHEMA = "capstone-answer-view/1"
STRUCTURED_ANSWER_VIEW_INSTRUCTION = (
    '完成工具调用后，把整个 JSON 对象放在唯一一对 <capstone-answer> 和 </capstone-answer> 内，不要使用 Markdown 代码围栏，闭合标签后不要输出内容。'
    '统一输出通用可组合结构化结果对象（宿主用本地确定性脚本同时渲染折叠直答卡与完整展开视图）：'
    '{"schema":"capstone-answer-view/1","verdict":"一句话直接结论（必填）",'
    '"summary_points":["非数值类任务的 1–3 条核心直答要点（可选）"],'
    '"metrics":[{"label":"指标名","value":"干净精确数值","note":"时间或口径说明","primary":true}],'
    '"table":{"title":"表题（排名/对比/清单类按需选用）","columns":["列1","列2"],"rows":[["值1","值2"]]},'
    '"items":{"title":"要点标题（建议/排查/步骤类按需选用）","entries":["精炼短句"]},'
    '"findings":["补充发现（可选）"],"limits":["影响结论的限制（如有）"],'
    '"basis":[{"label":"对象/窗口/数据源/计算式","value":"保留精确编码与方法"}],'
    '"report":{"worthy":true,"title":"精炼中文报告标题（可选）","formats":["md","html"]}}。'
    '规则：(1) 仅选填本任务需要的区块，简单问题可只填 verdict；'
    '(2) 直接回答用户原问的核心指标请标 "primary":true（确保折叠态就是完整直答而非截断），其余参考统计（如全天均值/谷值/其他时刻极值）标 false 或省略；'
    '(3) 表达遵循 ASD-STE100 精炼技术风格：直接结论前置、主动短句、通俗受控术语、无长篇报告套话；'
    '(4) 禁止在每个数值后反复加「（源单位未核实）」「（源单位未知）」：若源接口未显式返回单位字段，数值保持干净，仅在 limits 或 basis 中专业说明一次（可客观补充行业/国调常规参考量纲如 MW，并注明源字段未显式返回、同源比值不受量纲影响）；'
    '(5) 若任务为多步分析、算例基准、对比诊断或用户要求沉淀报告，请填 "report":{"worthy":true,"title":"..."}（若用户指定只要某格式或不要报告，请通过 formats/worthy 准确体现）；简单问答或概念解释请设 worthy:false 或省略；'
    '(6) 所有数值、时间与限制必须严格来自本轮已核验结果，不得编造或越权给合规判断。'
)

_CODE_FENCE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$", re.IGNORECASE)
_ALLOWED_TOP_KEYS = frozenset({"schema", "verdict", "summary_points", "metrics", "table", "items", "findings", "limits", "basis", "report"})
_UNSAFE_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_VALUE_UNIT_CLUTTER = re.compile(
    r"\s*[（(]\s*(?:源单位未核实|源单位未知|单位未核实|单位未知|源未声明单位|unit\s*[=:]?\s*unknown)\s*[）)]\s*",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class RenderedAnswerLayout:
    formal_markdown: str
    summary_markdown: str
    view: dict[str, Any]


def _clean_text(value: Any, *, max_len: int, zh: bool, normalize_jargon: bool = True, truncate: bool = False) -> str | None:
    if not isinstance(value, str):
        return None
    text = _UNSAFE_CONTROL.sub("", value).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    if len(text) > max_len:
        if not truncate:
            return None
        text = text[: max(1, max_len - 1)].rstrip() + "…"
    if normalize_jargon:
        text = apply_replacements(text, zh=zh)
    return text or None


def _is_zh(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def _escape_table_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _parse_metric(item: Any, *, zh: bool) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    if not {"label", "value"} <= set(item) or set(item) - {"label", "value", "note", "primary"}:
        return None
    label = _clean_text(item.get("label"), max_len=80, zh=zh, normalize_jargon=True)
    val_raw = item.get("value")
    if isinstance(val_raw, (int, float)) and not isinstance(val_raw, bool):
        val_raw = str(val_raw)
    if isinstance(val_raw, str):
        val_raw = _VALUE_UNIT_CLUTTER.sub("", val_raw).strip()
    value = _clean_text(val_raw, max_len=120, zh=zh, normalize_jargon=False)
    if not label or not value:
        return None
    entry: dict[str, Any] = {"label": label, "value": value}
    if item.get("note") is not None:
        note = _clean_text(item.get("note"), max_len=180, zh=zh, normalize_jargon=True, truncate=True)
        if note:
            entry["note"] = note
    if isinstance(item.get("primary"), bool):
        entry["primary"] = item["primary"]
    return entry


def _parse_table(raw_table: Any, *, zh: bool) -> dict[str, Any] | None:
    if not isinstance(raw_table, dict):
        return None
    raw_cols = raw_table.get("columns")
    raw_rows = raw_table.get("rows")
    if not isinstance(raw_cols, list) or not 1 <= len(raw_cols) <= 8 or not isinstance(raw_rows, list) or not raw_rows:
        return None
    columns = [_clean_text(col, max_len=64, zh=zh, normalize_jargon=True, truncate=True) for col in raw_cols]
    if any(not col for col in columns):
        return None
    rows: list[list[str]] = []
    for raw_row in raw_rows[:24]:
        if not isinstance(raw_row, list) or len(raw_row) != len(columns):
            continue
        cleaned_row: list[str] = []
        for cell in raw_row:
            if isinstance(cell, (int, float)) and not isinstance(cell, bool):
                cell = str(cell)
            cell_text = _clean_text(cell, max_len=200, zh=zh, normalize_jargon=False, truncate=True)
            cleaned_row.append(cell_text or "—")
        rows.append(cleaned_row)
    if not rows:
        return None
    title = _clean_text(raw_table.get("title"), max_len=100, zh=zh, normalize_jargon=True, truncate=True)
    return {
        **({"title": title} if title else {}),
        "columns": columns,
        "rows": rows,
    }


def _parse_items(raw_items: Any, *, zh: bool) -> dict[str, Any] | None:
    title = None
    raw_entries = None
    if isinstance(raw_items, dict):
        title = _clean_text(raw_items.get("title"), max_len=100, zh=zh, normalize_jargon=True, truncate=True)
        raw_entries = raw_items.get("entries")
    elif isinstance(raw_items, list):
        raw_entries = raw_items
    if not isinstance(raw_entries, list):
        return None
    entries = [
        cleaned for item in raw_entries[:12]
        if (cleaned := _clean_text(item, max_len=360, zh=zh, normalize_jargon=True, truncate=True))
    ]
    if not entries:
        return None
    return {
        **({"title": title} if title else {}),
        "entries": entries,
    }


def _parse_basis(raw_basis: Any, *, zh: bool) -> list[dict[str, str]]:
    """Accept either list[{label, value}] or dict[str, str]; preserve technical codes verbatim."""
    rows: list[dict[str, str]] = []
    if isinstance(raw_basis, list):
        for item in raw_basis[:12]:
            if not isinstance(item, dict):
                continue
            label = _clean_text(item.get("label"), max_len=80, zh=zh, normalize_jargon=True, truncate=True)
            value = _clean_text(item.get("value"), max_len=480, zh=zh, normalize_jargon=False, truncate=True)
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
            label = labels.get(key.strip().lower()) or _clean_text(key, max_len=80, zh=zh, normalize_jargon=True, truncate=True)
            value = _clean_text(raw_val, max_len=480, zh=zh, normalize_jargon=False, truncate=True)
            if label and value:
                rows.append({"label": label, "value": value})
    return rows


_CONTAINER_OWNED_KEYS: dict[str, frozenset[str]] = {
    "table": frozenset({"title", "columns", "rows"}),
    "items": frozenset({"title", "entries"}),
    "report": frozenset({"worthy", "title", "formats", "reason"}),
}
_HOISTABLE_TOP_KEYS = _ALLOWED_TOP_KEYS - {"schema", "verdict"}


def _repair_unclosed_json(candidate: str) -> str | None:
    """Close missing trailing quote / brackets / braces on a capstone-answer-view/1 JSON object."""
    if not candidate.startswith("{") or SCHEMA not in candidate:
        return None
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in candidate:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
            else:
                return None
    if not stack and not in_str:
        return None
    repaired = candidate
    if in_str:
        if esc:
            repaired = repaired[:-1]
        repaired += '"'
    repaired = re.sub(r"[,:\s]+$", "", repaired)
    repaired += "".join(reversed(stack))
    return repaired


def _hoist_misnested_sections(decoded: dict[str, Any]) -> dict[str, Any]:
    """Recover top-level schema keys accidentally nested inside table/items/report due to a missing '}'."""
    if decoded.get("schema") != SCHEMA:
        return decoded
    result = dict(decoded)
    for _ in range(3):
        moved = False
        for container_key, owned in _CONTAINER_OWNED_KEYS.items():
            sub = result.get(container_key)
            if not isinstance(sub, dict):
                continue
            stray = [k for k in list(sub.keys()) if k not in owned and k in _HOISTABLE_TOP_KEYS]
            if not stray:
                continue
            cleaned_sub = dict(sub)
            for k in stray:
                val = cleaned_sub.pop(k)
                if k not in result:
                    result[k] = val
                moved = True
            result[container_key] = cleaned_sub
        if not moved:
            break
    return result


def _decode_json_with_appendix(raw: str) -> tuple[dict[str, Any] | None, str]:
    """Decode a leading capstone-answer-view/1 JSON object even if domain evidence/tables follow it."""
    if not isinstance(raw, str) or not raw.strip():
        return None, ""
    stripped = raw.strip()
    fenced = _CODE_FENCE.fullmatch(stripped)
    candidate = fenced.group(1).strip() if fenced is not None else stripped
    if not candidate.startswith("{"):
        return None, ""
    decoded: Any = None
    end_idx = 0
    for strict in (True, False):
        try:
            decoded, end_idx = json.JSONDecoder(strict=strict).raw_decode(candidate)
            break
        except ValueError:
            continue
    if not isinstance(decoded, dict):
        repaired = _repair_unclosed_json(candidate)
        if repaired is not None:
            for strict in (True, False):
                try:
                    decoded, end_idx = json.JSONDecoder(strict=strict).raw_decode(repaired)
                    end_idx = len(candidate)
                    break
                except ValueError:
                    continue
    if not isinstance(decoded, dict):
        return None, ""
    decoded = _hoist_misnested_sections(decoded)
    appendix = candidate[end_idx:].strip()
    return decoded, appendix


def _parse_report_meta(raw_report: Any, *, zh: bool) -> dict[str, Any] | None:
    if not isinstance(raw_report, dict):
        return None
    if set(raw_report) - {"worthy", "title", "formats", "reason"}:
        return None
    out: dict[str, Any] = {}
    if isinstance(raw_report.get("worthy"), bool):
        out["worthy"] = raw_report["worthy"]
    title = _clean_text(raw_report.get("title"), max_len=64, zh=zh, normalize_jargon=True)
    if title:
        out["title"] = title
    raw_formats = raw_report.get("formats")
    if isinstance(raw_formats, list):
        fmts = [f for f in dict.fromkeys(str(x).strip().lower() for x in raw_formats) if f in {"md", "html"}]
        if fmts:
            out["formats"] = fmts
    reason = _clean_text(raw_report.get("reason"), max_len=140, zh=zh, normalize_jargon=True)
    if reason:
        out["reason"] = reason
    return out or None


def _parse_view_dict(decoded: dict[str, Any], *, appendix: str = "") -> dict[str, Any] | None:
    if decoded.get("schema") != SCHEMA or set(decoded) - _ALLOWED_TOP_KEYS:
        return None
    raw_verdict = decoded.get("verdict")
    if not isinstance(raw_verdict, str) or not raw_verdict.strip():
        return None
    zh = _is_zh(raw_verdict)
    verdict = _clean_text(raw_verdict, max_len=600, zh=zh, normalize_jargon=True, truncate=True)
    if not verdict:
        return None

    summary_points: list[str] = []
    if isinstance(decoded.get("summary_points"), list):
        for item in decoded["summary_points"][:4]:
            cleaned = _clean_text(item, max_len=280, zh=zh, normalize_jargon=True, truncate=True)
            if cleaned:
                summary_points.append(cleaned)

    metrics: list[dict[str, Any]] = []
    raw_metrics = decoded.get("metrics")
    if isinstance(raw_metrics, list):
        for item in raw_metrics[:16]:
            parsed = _parse_metric(item, zh=zh)
            if parsed is not None:
                metrics.append(parsed)

    table = _parse_table(decoded.get("table"), zh=zh)
    items = _parse_items(decoded.get("items"), zh=zh)

    findings: list[str] = []
    raw_findings = decoded.get("findings")
    if isinstance(raw_findings, list):
        for item in raw_findings[:12]:
            cleaned = _clean_text(item, max_len=360, zh=zh, normalize_jargon=True, truncate=True)
            if cleaned:
                findings.append(cleaned)

    limits: list[str] = []
    raw_limits = decoded.get("limits")
    if isinstance(raw_limits, list):
        for item in raw_limits[:12]:
            cleaned = _clean_text(item, max_len=360, zh=zh, normalize_jargon=True, truncate=True)
            if cleaned:
                limits.append(cleaned)

    basis = _parse_basis(decoded.get("basis"), zh=zh)
    if appendix:
        existing_blob = " ".join(row["value"] for row in basis)
        extra_ev = [
            ref for ref in dict.fromkeys(re.findall(r"evidence:sha256:[a-f0-9]{16,64}", appendix))
            if ref not in existing_blob
        ]
        if extra_ev and len(basis) < 12:
            basis.append({
                "label": "仿真证据" if zh else "Evidence",
                "value": "、".join(extra_ev[:4])[:360],
            })

    report = _parse_report_meta(decoded.get("report"), zh=zh)

    view: dict[str, Any] = {
        "schema": SCHEMA,
        "verdict": verdict,
        **({"summary_points": summary_points} if summary_points else {}),
        "metrics": metrics,
        **({"table": table} if table else {}),
        **({"items": items} if items else {}),
        "findings": findings,
        "limits": limits,
        "basis": basis,
        **({"report": report} if report else {}),
    }
    return view


def parse_answer_view(raw: str) -> dict[str, Any] | None:
    """Parse and validate a capstone-answer-view/1 JSON object; return None for non-view text."""
    decoded, appendix = _decode_json_with_appendix(raw)
    if decoded is None:
        return None
    return _parse_view_dict(decoded, appendix=appendix)


def _summary_metrics(view: dict[str, Any]) -> list[dict[str, Any]]:
    metrics = view.get("metrics") or []
    primaries = [row for row in metrics if row.get("primary") is True]
    return primaries[:6] if primaries else metrics[:4]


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

    table = view.get("table")
    if isinstance(table, dict) and table.get("columns") and table.get("rows"):
        cols = table["columns"]
        lines = []
        if table.get("title"):
            lines.append(f"#### {table['title']}")
        lines.append("| " + " | ".join(_escape_table_cell(c) for c in cols) + " |")
        lines.append("| " + " | ".join(":---" for _ in cols) + " |")
        for row in table["rows"]:
            lines.append("| " + " | ".join(_escape_table_cell(c) for c in row) + " |")
        sections.append("\n".join(lines))

    items = view.get("items")
    if isinstance(items, dict) and items.get("entries"):
        title = f"#### {items['title']}" if items.get("title") else ("#### 核心要点" if zh else "#### Key Points")
        sections.append(title + "\n" + "\n".join(f"- {entry}" for entry in items["entries"]))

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
        sections.append(title + "\n" + "\n".join(
            f"- **{row['label']}**：{row['value']}" if zh else f"- **{row['label']}**: {row['value']}"
            for row in basis
        ))

    return "\n\n".join(sections)


def render_summary_markdown(view: dict[str, Any], *, max_chars: int = 480) -> str:
    """Deterministically render a self-contained executive summary (never an arbitrary cut-off)."""
    zh = _is_zh(view["verdict"])
    lines: list[str] = [f"**{view['verdict']}**"]

    for row in _summary_metrics(view):
        sep = "：" if zh else ": "
        candidate = f"- {row['label']}{sep}**{row['value']}**"
        if len("\n".join(lines + [candidate])) <= max_chars:
            lines.append(candidate)

    for point in (view.get("summary_points") or [])[:3]:
        candidate = f"- {point}"
        if len("\n".join(lines + [candidate])) <= max_chars:
            lines.append(candidate)

    rendered = "\n".join(lines)
    if len(rendered) > max_chars:
        rendered = rendered[: max_chars - 1].rstrip() + "…"
    return rendered


def resolve_answer_layout(raw: str, *, summary_max_chars: int = 480) -> RenderedAnswerLayout | None:
    """Parse capstone-answer-view/1 and produce deterministic formal + summary Markdown + view dict."""
    decoded, appendix = _decode_json_with_appendix(raw)
    if decoded is None:
        return None
    view = _parse_view_dict(decoded, appendix=appendix)
    if view is None:
        return None
    formal = render_formal_markdown(view)
    if appendix and not view.get("table"):
        formal = f"{formal}\n\n{appendix}"
    return RenderedAnswerLayout(
        formal_markdown=formal,
        summary_markdown=render_summary_markdown(view, max_chars=summary_max_chars),
        view=view,
    )
