"""Deterministic ASD-STE100 (~80%) composable layout engine for structured answers and executive summaries."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

from .json_repair import detect_and_repair_json_object
from .reader_admission import allows_projection, candidate as _candidate, reader_text as reader_text, shape
from .reader_policy import ADMIT_VIEW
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
    repairs: tuple[str, ...] = ()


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
    if not {"label", "value"} <= set(item) or set(item) - {"label", "value", "note", "primary", "unit"}:
        return None
    label = _clean_text(item.get("label"), max_len=80, zh=zh, normalize_jargon=True, truncate=True)
    val_raw = item.get("value")
    if isinstance(val_raw, (int, float)) and not isinstance(val_raw, bool):
        val_raw = str(val_raw)
    if isinstance(val_raw, str):
        val_raw = _VALUE_UNIT_CLUTTER.sub("", val_raw).strip()
    unit_raw = item.get("unit")
    if isinstance(unit_raw, str) and unit_raw.strip() and isinstance(val_raw, str):
        u = unit_raw.strip()[:24]
        if u and u not in val_raw and "unknown" not in u.lower():
            val_raw = f"{val_raw} {u}".strip()
    value = _clean_text(val_raw, max_len=120, zh=zh, normalize_jargon=False, truncate=True)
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


def _decode_json_with_appendix(raw: str) -> tuple[dict[str, Any] | None, str, tuple[str, ...]]:
    """Decode & deterministically repair a leading capstone-answer-view/1 JSON object."""
    repaired = detect_and_repair_json_object(
        raw,
        expected_schema=SCHEMA,
        container_owned_keys=_CONTAINER_OWNED_KEYS,
        hoistable_top_keys=_HOISTABLE_TOP_KEYS,
    )
    if repaired is None:
        return None, "", ()
    data = repaired.data
    if ("schema" not in data and "verdict" in data and data.keys() & _HOISTABLE_TOP_KEYS
            and not data.keys() - _ALLOWED_TOP_KEYS and not repaired.appendix):
        # Only infer the version for the closed view shape. Never grant report
        # publication through an inferred protocol.
        return {**data, "schema": SCHEMA, "report": {"worthy": False}}, "", (*repaired.repairs, "missing_view_schema")
    return repaired.data, repaired.appendix, repaired.repairs if repaired.repaired else ()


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
    decoded, appendix, _ = _decode_json_with_appendix(raw)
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
    points = [p for p in view.get("summary_points", []) if p != view["verdict"] and p not in view.get("findings", [])]
    if points:
        sections.append("\n".join(f"- {point}" for point in points))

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


_CONCISE_MAX_CHARS = 360
_CONCISE_MAX_LINES = 6
_MIN_SUMMARY_SAVINGS_CHARS = 120
_MAX_SUMMARY_RATIO = 0.85
_MD_TABLE_SEP = re.compile(r"^\s*\|.+\|\s*\n\s*\|[\s:|-]+\|\s*$", re.MULTILINE)
_MD_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")
_MD_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
_LIMIT_HEADING = re.compile(r"(?:边界|限制|局限|注意|口径|质量|适用|说明|caveat|limit|boundary|scope)", re.IGNORECASE)
_LIMIT_SIGNAL = re.compile(r"(?:边界|限制|局限|未观察|未确认|不代表|不等于|未知|缺失|缺少|暂不支持|不可用|仅反映|unknown|not verified|false)", re.IGNORECASE)
_HIGH_SIGNAL = re.compile(r"(?:\d+(?:\.\d+)?\s*(?:%|MW|kW|GW|kV|pu|p\.u\.|MVA|MVar|Hz|点|条|个|座|万|亿|h|min|分钟|小时|秒)|收敛|不收敛|未收敛|已保存|文件|报告|\.md\b|\.html\b|\.csv\b|\.xlsx\b)", re.IGNORECASE)


def _clip_sentence(text: str, limit: int) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= limit:
        return clean
    window = clean[:limit]
    for sep in ("。", "！", "？", ". ", "; ", "；"):
        idx = window.rfind(sep)
        if idx >= max(24, limit // 2):
            return window[: idx + (1 if sep in ("。", "！", "？", "；") else 0)].strip()
    return window[: max(1, limit - 1)].rstrip() + "…"


def _strip_outer_bold(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("**") and stripped.endswith("**") and len(stripped) > 4:
        return stripped[2:-2].strip()
    return stripped


def extract_core_summary(answer: str, *, max_chars: int = 480) -> str | None:
    """Deterministically build an executive summary only when the full answer is genuinely long.

    Never invokes a second LLM and never invents or alters facts: every line is
    extracted verbatim from the admitted answer and validated by reader_text.
    Concise answers return None so the UI displays the full answer directly.
    """
    if not isinstance(answer, str):
        return None
    raw = answer.strip()
    if not raw or not reader_text(raw):
        return None
    non_empty = [line.strip() for line in raw.splitlines() if line.strip()]
    has_table = bool(_MD_TABLE_SEP.search(raw))
    heading_count = sum(1 for line in non_empty if _MD_HEADING.match(line))
    has_code_fence = "```" in raw
    if (len(raw) <= _CONCISE_MAX_CHARS and len(non_empty) <= _CONCISE_MAX_LINES
            and not has_table and heading_count <= 1 and not has_code_fence):
        return None

    in_fence = False
    current_section = ""
    lead: str | None = None
    signal_bullets: list[str] = []
    other_bullets: list[str] = []
    limit_bullets: list[str] = []
    table_header: list[str] | None = None
    table_rows: list[str] = []
    seen_norm: set[str] = set()

    def _remember(item: str) -> bool:
        key = re.sub(r"[\s*`*_~：:，,。.;；]+", "", item)[:64].lower()
        if not key or key in seen_norm:
            return False
        seen_norm.add(key)
        return True

    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line or re.fullmatch(r"[-*_]{3,}", line):
            continue
        heading = _MD_HEADING.match(line)
        if heading:
            current_section = heading.group(1).strip()
            table_header = None
            continue
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r"[:\-\s]+", c) for c in cells if c):
                continue
            if table_header is None:
                table_header = cells
            elif len(table_rows) < 2 and len(cells) >= 2:
                pair = "：".join(c for c in cells[:2] if c)
                extra = f"（{cells[2]}）" if len(cells) >= 3 and cells[2] and cells[2] != "—" else ""
                candidate_row = _clip_sentence(pair + extra, 110)
                if candidate_row and _remember(candidate_row):
                    table_rows.append(candidate_row)
            continue
        table_header = None
        bullet = _MD_BULLET.match(line)
        if bullet:
            item = _clip_sentence(bullet.group(1), 130)
            if not item:
                continue
            if lead is None and len(item) >= 12 and not _LIMIT_HEADING.search(current_section):
                lead = _strip_outer_bold(item)
                _remember(lead)
                continue
            if not _remember(item):
                continue
            if _LIMIT_HEADING.search(current_section) or _LIMIT_HEADING.search(item[:24]):
                limit_bullets.append(item)
            elif _HIGH_SIGNAL.search(item):
                signal_bullets.append(item)
            else:
                other_bullets.append(item)
            continue
        cleaned = _clip_sentence(line.lstrip("> ").strip(), 160)
        if not cleaned:
            continue
        if lead is None:
            lead = _strip_outer_bold(cleaned)
            _remember(lead)
        elif _LIMIT_HEADING.search(current_section) and len(limit_bullets) < 2 and _remember(cleaned):
            limit_bullets.append(_clip_sentence(cleaned, 130))
        elif _HIGH_SIGNAL.search(cleaned) and len(signal_bullets) < 3 and _remember(cleaned):
            signal_bullets.append(_clip_sentence(cleaned, 130))

    if not lead:
        return None
    clean_lead = lead.replace("**", "").strip()
    if not clean_lead:
        return None
    out: list[str] = [f"**{clean_lead}**"]

    def _try_add(bullet_text: str) -> bool:
        entry = f"- {bullet_text}"
        if len("\n".join(out + [entry])) <= max_chars:
            out.append(entry)
            return True
        return False

    reserved_limit = next((b for b in limit_bullets if _LIMIT_SIGNAL.search(b)), None) or (limit_bullets[0] if limit_bullets else None)
    limit_budget = (len(f"\n- {reserved_limit}") if reserved_limit else 0)
    picked = 0
    for pool in (signal_bullets, table_rows, other_bullets):
        for item in pool:
            if picked >= 3:
                break
            entry = f"- {item}"
            if len("\n".join(out + [entry])) + limit_budget <= max_chars:
                out.append(entry)
                picked += 1
        if picked >= 3:
            break
    if reserved_limit:
        _try_add(reserved_limit)

    summary = "\n".join(out).strip()
    if not summary or len(summary) > max_chars or not reader_text(summary):
        return None
    if len(summary) > len(raw) * _MAX_SUMMARY_RATIO or len(raw) - len(summary) < _MIN_SUMMARY_SAVINGS_CHARS:
        return None
    return summary


@dataclass(frozen=True, slots=True)
class ReaderBundle:
    """One approved projection, usable in the isolated executor and on recovery."""

    answer: str
    summary: str | None = None
    diagnostic_codes: tuple[str, ...] = ()
    layout: RenderedAnswerLayout | None = None


def reader_bundle(raw: str) -> ReaderBundle | None:
    """Decode a closed legacy envelope without loading an application in general-pi."""
    from .answer_presentation import unique_fields

    if reader_text(raw):
        return ReaderBundle(raw.strip())
    candidate = _candidate(raw)
    if not candidate.startswith("{") or not allows_projection(raw):
        return None
    try:
        decoded = json.loads(candidate, strict=False, object_pairs_hook=unique_fields)
    except json.JSONDecodeError:
        # Permit literal quotes in a complete old answer, never close a
        # truncated string or choose between multiple protocol objects.
        if not re.match(r'^\{\s*"answer"\s*:\s*"', candidate) or not candidate.endswith("}"):
            return None
        fixed = detect_and_repair_json_object(candidate)
        if (fixed is None or fixed.appendix
                or set(fixed.repairs) - {"unescaped_inner_quote_fixed", "control_chars_escaped"}):
            return None
        decoded = fixed.data
    except (ValueError, RecursionError):
        return None
    if (not isinstance(decoded, dict) or not isinstance(decoded.get("answer"), str)
            or decoded.keys() - {"answer", "summary", "task_state_report"}
            or (decoded.get("task_state_report") is not None and not isinstance(decoded.get("task_state_report"), dict))):
        return None
    body, summary = decoded["answer"].strip(), decoded.get("summary")
    if not reader_text(body):
        return None
    if not isinstance(summary, str) or not 0 < len(summary.strip()) <= 480:
        return ReaderBundle(body, diagnostic_codes=("answer_summary_invalid",))
    if not reader_text(summary):
        return None
    return ReaderBundle(body, summary.strip())


def admit_native_answer(raw: str, *, core: bool) -> ReaderBundle | None:
    """Resolve one final field. Do not scan preambles, outputs or nested fields for a candidate."""
    from .answer_presentation import OPEN, CLOSE, unique_fields

    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        text = raw.strip()
        # A complete Work transport wrapper may reach a graph, historical
        # receipt or adapter unchanged. Never recover a prefix, suffix,
        # competing body or nested control record from these sealed fields.
        if OPEN in text or CLOSE in text:
            if (text.count(OPEN) != 1 or text.count(CLOSE) != 1
                    or not text.startswith(OPEN) or not text.endswith(CLOSE)):
                return None
            text = text[len(OPEN):-len(CLOSE)].strip()
            if not text or re.search(r'</?capstone-(?:answer(?:-summary)?|work)(?:[>\s]|$)', text, re.I):
                return None
        if reader_text(text):
            return ReaderBundle(text)
        candidate = _candidate(text)
        if not candidate.startswith("{") or not allows_projection(text):
            return None
        try:
            fields, end = json.JSONDecoder(strict=False, object_pairs_hook=unique_fields).raw_decode(candidate)
        except json.JSONDecodeError:
            pass
        else:
            if candidate[end:].strip() and ("answer" in fields or candidate[end:].lstrip().startswith(("{", "["))):
                return None
        layout = resolve_answer_layout(candidate)
        if layout is not None:
            return ReaderBundle(layout.formal_markdown, layout.summary_markdown if core else None,
                                layout.repairs, layout)
        bundle = reader_bundle(text)
        if bundle is not None and not core:
            return ReaderBundle(bundle.answer, None, bundle.diagnostic_codes)
        return bundle
    except (ValueError, RecursionError):
        return None


def reader_disposition(*, admitted: bool, sealed: bool, correctable: bool, saved: bool) -> str:
    """The only legal next action for a candidate body. See ReaderDelivery.lean."""
    if admitted:
        return "publish"
    if not sealed and correctable:
        return "correct"
    return "saved" if saved else "limited"


@dataclass(frozen=True, slots=True)
class ReaderDecision:
    action: str
    bundle: ReaderBundle | None


def decide_reader(raw: str, *, core: bool, sealed: bool, correctable: bool = False,
                  saved: bool = False) -> ReaderDecision:
    bundle = admit_native_answer(raw, core=core)
    return ReaderDecision(reader_disposition(admitted=bundle is not None, sealed=sealed,
                                             correctable=correctable, saved=saved), bundle)


def _visible_fields(value: Any) -> bool:
    """Only inspect a normalized view. Allow safe data literals (intervals/lists), block internal markers."""
    if isinstance(value, dict):
        return all(_visible_fields(item) for item in value.values())
    if isinstance(value, list):
        return all(_visible_fields(item) for item in value)
    return not isinstance(value, str) or shape(value) not in {"internal", "invalid"}


def _bound_view(body: Any, source: Any) -> dict[str, Any] | None:
    """A missing or stale display object cannot replace an admitted answer."""
    if not isinstance(source, dict) or not isinstance(body, str):
        return None
    view = _parse_view_dict(source)
    if view is None:
        return None
    valid = ADMIT_VIEW[reader_text(body), render_formal_markdown(view) == body, _visible_fields(view)]
    return view if valid else None


def resolve_answer_layout(raw: str, *, summary_max_chars: int = 480) -> RenderedAnswerLayout | None:
    """Parse capstone-answer-view/1 and produce deterministic formal + summary Markdown + view dict."""
    decoded, appendix, repairs = _decode_json_with_appendix(raw)
    if decoded is None:
        return None
    view = _parse_view_dict(decoded, appendix=appendix)
    if view is None:
        return None
    base_formal = render_formal_markdown(view)
    if appendix and not view.get("table"):
        extra_findings = list(view.get("findings") or [])
        cleaned_appendix = _clean_text(appendix, max_len=360, zh=_is_zh(view["verdict"]), normalize_jargon=False, truncate=True)
        if cleaned_appendix and len(extra_findings) < 12 and cleaned_appendix not in extra_findings:
            view = {**view, "findings": [*extra_findings, cleaned_appendix]}
            base_formal = render_formal_markdown(view)
        formal = base_formal
    else:
        formal = base_formal
    summary = render_summary_markdown(view, max_chars=summary_max_chars)
    if _bound_view(base_formal, view) is None or not reader_text(formal) or not reader_text(summary):
        return None
    return RenderedAnswerLayout(
        formal_markdown=formal,
        summary_markdown=summary,
        view=view,
        repairs=repairs,
    )


def reader_payload(payload, *, terminal):
    """Admit a public body and optional brief before commit and on historical reads.

    Work acceptance, saved artifacts, issued references and applied
    instructions are separate from presentation. A broken answer cannot
    erase those artifacts or certify a complete result.
    """
    from .answer_presentation import UNCONFIRMED

    result = dict(payload)
    raw = result.get("answer")
    view = result.pop("answer_view", None)
    summary = result.get("answer_core_summary")
    if "answer_core_summary" in result and (
            not isinstance(summary, str) or len(summary) > 480 or not reader_text(summary)):
        result.pop("answer_core_summary")
    if "answer" in result and (not isinstance(raw, str) or not reader_text(raw)):
        decision = decide_reader(raw, core=True, sealed=True)
        bundle = decision.bundle
        if bundle is None:
            result["answer"] = UNCONFIRMED
            if terminal:
                result["limitation_code"] = "reader_answer_unconfirmed"
        else:
            result["answer"] = bundle.answer
            if bundle.summary:
                result["answer_core_summary"] = bundle.summary
            # For legacy envelopes, reconstruct on the server only. The
            # original bytes never become a client-side recovery source.
            view = bundle.layout.view if bundle.layout is not None else None
    # A verified file notice is readable, but does not certify the missing
    # answer. Keep the original application receipt and any existing gaps.
    if result.get("answer") == UNCONFIRMED or result.get("limitation_code") == "reader_answer_unconfirmed":
        result.pop("answer_core_summary", None)
        result.pop("task_state_report", None)
        view = None
        if terminal:
            result["admission"] = {"mode": "limited", "assurance": "limited"}
            result["delivery_status"] = "limited"
            fulfillment = result.get("work_fulfillment")
            if isinstance(fulfillment, dict) and fulfillment.get("outcome") in ("complete", "reported"):
                gap_count = fulfillment.get("gap_count")
                next_gaps = gap_count if isinstance(gap_count, int) and not isinstance(gap_count, bool) and gap_count > 0 else 1
                result["work_fulfillment"] = {**fulfillment, "outcome": "limited", "gap_count": next_gaps}
    attached = _bound_view(result.get("answer"), view)
    if attached is not None:
        result["answer_view"] = attached
    return result


def verify_reader_payload(payload, *, terminal):
    """Postconditions on the exact object passed to the ledger or transport."""
    from .answer_presentation import UNCONFIRMED

    if "answer" in payload:
        body = payload["answer"]
        if body != UNCONFIRMED and (not isinstance(body, str) or not reader_text(body)):
            raise ValueError("Unadmitted answer")
        if body == UNCONFIRMED or payload.get("limitation_code") == "reader_answer_unconfirmed":
            if {"answer_core_summary", "answer_view", "task_state_report"}.intersection(payload) or terminal and (
                payload.get("admission", {}).get("mode") != "limited" or payload.get("delivery_status") != "limited" or
                (payload.get("work_fulfillment") or {}).get("outcome") in ("complete", "reported")
            ):
                raise ValueError("Unconfirmed delivery was projected as a completed answer")
    if "answer_view" in payload:
        view = _bound_view(payload.get("answer"), payload["answer_view"])
        if view is None or view != payload["answer_view"]:
            raise ValueError("Display view does not match the admitted answer")
    if "answer_core_summary" in payload:
        summary = payload["answer_core_summary"]
        if not isinstance(summary, str) or len(summary) > 480 or not reader_text(summary):
            raise ValueError("Unadmitted answer summary")


def checked_reader_payload(payload, *, terminal):
    result = reader_payload(payload, terminal=terminal)
    verify_reader_payload(result, terminal=terminal)
    return result
