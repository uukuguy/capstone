"""Deterministic local format converter and lossless PPTX outline/patch engine.

Pure-Python conversion across common enterprise deliverable formats:
- Markdown (.md) -> .docx, .html, .pptx (State Grid master template)
- HTML (.html)   -> .docx, .pptx, .md
- PPTX (.pptx)   -> .md, .docx (plus in-place text/table/notes/reorder/delete editing)
- CSV / TSV      -> .xlsx, .md, .json
- XLSX (.xlsx)   -> .csv, .md, .json
- JSON (table)   -> .xlsx, .csv, .md

Zero LLM calls, zero external browser/LibreOffice dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass
import csv
import html as html_lib
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
from typing import Any

from markdown_it import MarkdownIt

_MD = MarkdownIt("commonmark", {"html": False}).enable("table")

_STATE_GRID_TEMPLATE = (
    Path(__file__).resolve().parents[4] / "tools" / "presentation-templates" / "state-grid.pptx"
)

MEDIA_TYPES: dict[str, str] = {
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
}

CONVERSION_MATRIX: dict[str, tuple[str, ...]] = {
    "md": ("docx", "html", "pptx"),
    "html": ("docx", "pptx", "md"),
    "pptx": ("docx", "md"),
    "csv": ("xlsx", "md", "json"),
    "tsv": ("xlsx", "csv", "md", "json"),
    "xlsx": ("csv", "md", "json"),
    "json": ("xlsx", "csv", "md"),
}


@dataclass(frozen=True, slots=True)
class ConvertedProduct:
    content: bytes
    file_name: str
    media_type: str
    target_format: str


def detect_source_format(file_name: str, media_type: str | None = None) -> str | None:
    lower = (file_name or "").strip().lower()
    if lower.endswith((".md", ".markdown")):
        return "md"
    if lower.endswith((".html", ".htm")):
        return "html"
    if lower.endswith(".pptx"):
        return "pptx"
    if lower.endswith(".csv"):
        return "csv"
    if lower.endswith(".tsv"):
        return "tsv"
    if lower.endswith(".xlsx"):
        return "xlsx"
    if lower.endswith(".json"):
        return "json"
    mt = (media_type or "").split(";")[0].strip().lower()
    if mt == "text/markdown":
        return "md"
    if mt == "text/html":
        return "html"
    if "presentationml" in mt:
        return "pptx"
    if mt == "text/csv":
        return "csv"
    if mt == "text/tab-separated-values":
        return "tsv"
    if "spreadsheetml" in mt:
        return "xlsx"
    if mt == "application/json":
        return "json"
    return None


def supported_target_formats(file_name: str, media_type: str | None = None) -> list[str]:
    src = detect_source_format(file_name, media_type)
    return list(CONVERSION_MATRIX.get(src or "", ()))


def _stem(file_name: str, fallback: str = "deliverable") -> str:
    base = Path(file_name or fallback).name
    stem = Path(base).stem.strip()
    cleaned = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", stem).strip("._")
    return cleaned[:96] or fallback


# ---------------------------------------------------------------------------
# Structured document IR (blocks) shared by MD / HTML -> DOCX / PPTX / MD
# ---------------------------------------------------------------------------

def _parse_markdown_blocks(md_text: str) -> list[dict[str, Any]]:
    """Parse Markdown into ordered typed blocks: heading, paragraph, list, table, code."""
    tokens = _MD.parse(md_text or "")
    blocks: list[dict[str, Any]] = []
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok.type == "heading_open":
            level = int(tok.tag[1]) if tok.tag and tok.tag[1:].isdigit() else 2
            text = tokens[i + 1].content.strip() if i + 1 < n and tokens[i + 1].type == "inline" else ""
            if text:
                blocks.append({"kind": "heading", "level": level, "text": _strip_md_inline(text)})
            i += 3
            continue
        if tok.type == "paragraph_open":
            text = tokens[i + 1].content.strip() if i + 1 < n and tokens[i + 1].type == "inline" else ""
            if text:
                blocks.append({"kind": "paragraph", "text": _strip_md_inline(text)})
            i += 3
            continue
        if tok.type in ("bullet_list_open", "ordered_list_open"):
            ordered = tok.type == "ordered_list_open"
            items: list[str] = []
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if tokens[j].type in ("bullet_list_open", "ordered_list_open"):
                    depth += 1
                elif tokens[j].type in ("bullet_list_close", "ordered_list_close"):
                    depth -= 1
                elif tokens[j].type == "inline" and tokens[j].content.strip():
                    items.append(_strip_md_inline(tokens[j].content.strip()))
                j += 1
            if items:
                blocks.append({"kind": "list", "ordered": ordered, "items": items})
            i = j
            continue
        if tok.type == "table_open":
            rows: list[list[str]] = []
            current_row: list[str] | None = None
            j = i + 1
            while j < n and tokens[j].type != "table_close":
                if tokens[j].type == "tr_open":
                    current_row = []
                elif tokens[j].type == "tr_close" and current_row is not None:
                    rows.append(current_row)
                    current_row = None
                elif tokens[j].type == "inline" and current_row is not None:
                    current_row.append(_strip_md_inline(tokens[j].content.strip()))
                j += 1
            if rows:
                blocks.append({"kind": "table", "headers": rows[0], "rows": rows[1:]})
            i = j + 1
            continue
        if tok.type in ("fence", "code_block"):
            code = tok.content.rstrip("\n")
            if code:
                blocks.append({"kind": "code", "text": code})
            i += 1
            continue
        i += 1
    return blocks


def _strip_md_inline(text: str) -> str:
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


class _HtmlBlockParser(HTMLParser):
    """Extract clean headings, paragraphs, list items, and tables from HTML reports."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict[str, Any]] = []
        self._skip_depth = 0
        self._active_tag: str | None = None
        self._buf: list[str] = []
        self._list_items: list[str] | None = None
        self._list_ordered = False
        self._in_table = False
        self._table_rows: list[list[str]] = []
        self._current_row: list[str] | None = None
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "svg", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "h4", "p", "pre"):
            self._active_tag = t
            self._buf = []
        elif t in ("ul", "ol"):
            self._list_items = []
            self._list_ordered = t == "ol"
        elif t == "li" and self._list_items is not None:
            self._active_tag = "li"
            self._buf = []
        elif t == "table":
            self._in_table = True
            self._table_rows = []
        elif t == "tr" and self._in_table:
            self._current_row = []
        elif t in ("th", "td") and self._in_table and self._current_row is not None:
            self._in_cell = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "svg", "noscript"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in ("th", "td") and self._in_cell and self._current_row is not None:
            self._current_row.append(re.sub(r"\s+", " ", "".join(self._buf)).strip())
            self._in_cell = False
            self._buf = []
        elif t == "tr" and self._in_table and self._current_row is not None:
            if any(cell for cell in self._current_row):
                self._table_rows.append(self._current_row)
            self._current_row = None
        elif t == "table" and self._in_table:
            if self._table_rows:
                self.blocks.append({
                    "kind": "table",
                    "headers": self._table_rows[0],
                    "rows": self._table_rows[1:],
                })
            self._in_table = False
            self._table_rows = []
        elif t == "li" and self._active_tag == "li" and self._list_items is not None:
            txt = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if txt:
                self._list_items.append(txt)
            self._active_tag = None
            self._buf = []
        elif t in ("ul", "ol") and self._list_items is not None:
            if self._list_items:
                self.blocks.append({"kind": "list", "ordered": self._list_ordered, "items": self._list_items})
            self._list_items = None
        elif t == self._active_tag:
            txt = "".join(self._buf).strip()
            if txt:
                if t.startswith("h"):
                    self.blocks.append({"kind": "heading", "level": int(t[1]), "text": re.sub(r"\s+", " ", txt)})
                elif t == "pre":
                    self.blocks.append({"kind": "code", "text": txt})
                else:
                    self.blocks.append({"kind": "paragraph", "text": re.sub(r"\s+", " ", txt)})
            self._active_tag = None
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._active_tag is not None or self._in_cell:
            self._buf.append(data)


def _parse_html_blocks(html_text: str) -> list[dict[str, Any]]:
    parser = _HtmlBlockParser()
    parser.feed(html_text or "")
    parser.close()
    return parser.blocks


def _blocks_to_markdown(blocks: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for blk in blocks:
        kind = blk["kind"]
        if kind == "heading":
            lvl = max(1, min(4, int(blk.get("level", 2))))
            parts.append(f"{'#' * lvl} {blk['text']}")
        elif kind == "paragraph":
            parts.append(blk["text"])
        elif kind == "list":
            lines = [
                f"{idx + 1}. {item}" if blk.get("ordered") else f"- {item}"
                for idx, item in enumerate(blk.get("items") or ())
            ]
            if lines:
                parts.append("\n".join(lines))
        elif kind == "table":
            headers = blk.get("headers") or []
            rows = blk.get("rows") or []
            if headers:
                esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ").strip()
                lines = [
                    "| " + " | ".join(esc(h) for h in headers) + " |",
                    "| " + " | ".join("---" for _ in headers) + " |",
                ]
                for r in rows:
                    padded = list(r[: len(headers)]) + [""] * max(0, len(headers) - len(r))
                    lines.append("| " + " | ".join(esc(c) for c in padded) + " |")
                parts.append("\n".join(lines))
        elif kind == "code":
            parts.append(f"```\n{blk['text']}\n```")
    return "\n\n".join(parts) + ("\n" if parts else "")


def _render_html_from_markdown(md_text: str, title: str) -> bytes:
    body_html = _MD.render(md_text or "")
    safe_title = html_lib.escape(title or "分析报告")
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{safe_title}</title>
<style>
  :root {{ --ink:#172621; --muted:#4e635c; --accent:#186a56; --line:#d8e2de; --bg:#f6f8f7; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:32px 20px; background:var(--bg); color:var(--ink); font:14.5px/1.72 "PingFang SC","Microsoft YaHei",system-ui,sans-serif; }}
  main {{ max-width:900px; margin:0 auto; background:#fff; border:1px solid var(--line); border-radius:12px; padding:32px 38px; box-shadow:0 4px 18px rgba(18,40,33,.05); }}
  h1 {{ margin:0 0 14px; font-size:22px; color:#10231d; border-bottom:2px solid var(--accent); padding-bottom:10px; }}
  h2 {{ margin:24px 0 10px; font-size:17px; color:var(--accent); }}
  h3 {{ margin:18px 0 8px; font-size:15px; color:#1c3d34; }}
  p {{ margin:0 0 12px; }}
  ul, ol {{ margin:0 0 14px; padding-left:22px; }}
  li {{ margin:4px 0; }}
  table {{ width:100%; border-collapse:collapse; margin:14px 0 18px; font-size:13.5px; }}
  th, td {{ border:1px solid var(--line); padding:8px 10px; text-align:left; vertical-align:top; }}
  th {{ background:#edf5f2; color:#14493b; font-weight:600; }}
  tr:nth-child(even) td {{ background:#fafcfb; }}
  pre {{ background:#182724; color:#e6f3ef; padding:12px 14px; border-radius:8px; overflow-x:auto; font:12.5px/1.55 "SFMono-Regular",Consolas,monospace; }}
  code {{ background:#eef4f1; padding:1px 5px; border-radius:4px; font:0.92em "SFMono-Regular",Consolas,monospace; }}
  pre code {{ background:transparent; padding:0; }}
  @media print {{
    body {{ background:#fff; padding:0; }}
    main {{ max-width:none; border:0; border-radius:0; box-shadow:none; padding:12mm 14mm; }}
    table, pre, blockquote {{ break-inside:avoid; }}
    h1, h2, h3 {{ break-after:avoid; }}
  }}
</style>
</head>
<body><main>{body_html}</main></body>
</html>
"""
    return doc.encode("utf-8")


# ---------------------------------------------------------------------------
# DOCX Renderer (python-docx)
# ---------------------------------------------------------------------------

def _blocks_to_docx(blocks: list[dict[str, Any]], title: str) -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor
    from docx.styles.style import ParagraphStyle

    doc = Document()
    normal = doc.styles["Normal"]
    if not isinstance(normal, ParagraphStyle):
        raise ValueError("invalid_normal_style")
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    # Setting the normal font creates its run properties.
    rpr = normal.element.find(qn("w:rPr"))
    if rpr is None:
        raise ValueError("invalid_normal_style")
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    has_h1 = any(b["kind"] == "heading" and b.get("level") == 1 for b in blocks)
    if title and not has_h1:
        doc.add_heading(title, level=1)

    for blk in blocks:
        kind = blk["kind"]
        if kind == "heading":
            lvl = max(1, min(4, int(blk.get("level", 2))))
            doc.add_heading(blk["text"], level=lvl)
        elif kind == "paragraph":
            doc.add_paragraph(blk["text"])
        elif kind == "list":
            style = "List Number" if blk.get("ordered") else "List Bullet"
            for item in blk.get("items") or ():
                doc.add_paragraph(item, style=style)
        elif kind == "table":
            headers = blk.get("headers") or []
            rows = blk.get("rows") or []
            if not headers:
                continue
            ncols = len(headers)
            table = doc.add_table(rows=1 + len(rows), cols=ncols)
            table.style = "Table Grid"
            hdr_cells = table.rows[0].cells
            for ci, htext in enumerate(headers):
                hdr_cells[ci].text = str(htext)
                shd = OxmlElement("w:shd")
                shd.set(qn("w:fill"), "E7F3EE")
                hdr_cells[ci]._tc.get_or_add_tcPr().append(shd)
                for p in hdr_cells[ci].paragraphs:
                    for run in p.runs:
                        run.bold = True
                        run.font.size = Pt(9.5)
                        run.font.color.rgb = RGBColor(0x14, 0x49, 0x3B)
            for ri, row in enumerate(rows, start=1):
                rcells = table.rows[ri].cells
                for ci in range(ncols):
                    rcells[ci].text = str(row[ci]) if ci < len(row) else ""
                    for p in rcells[ci].paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(9.5)
            doc.add_paragraph("")
        elif kind == "code":
            p = doc.add_paragraph()
            run = p.add_run(blk["text"])
            run.font.name = "Consolas"
            run.font.size = Pt(9)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PPTX Renderer (python-pptx with State Grid master template)
# ---------------------------------------------------------------------------

def _blocks_to_pptx(blocks: list[dict[str, Any]], title: str, *, template: str | None = "state-grid") -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    if template == "state-grid" and _STATE_GRID_TEMPLATE.is_file():
        prs = Presentation(str(_STATE_GRID_TEMPLATE))
        # Remove sample slides from template while keeping layouts & master intact
        while len(prs.slides) > 0:
            r_id = prs.slides._sldIdLst[0].rId
            prs.part.drop_rel(r_id)
            del prs.slides._sldIdLst[0]
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

    def _layout(idx: int):
        return prs.slide_layouts[idx] if idx < len(prs.slide_layouts) else prs.slide_layouts[-1]

    def _clean_placeholders(slide) -> None:
        for ph in list(slide.placeholders):
            sp = ph._element
            if sp.getparent() is not None:
                sp.getparent().remove(sp)

    # Extract cover title & group sections by H2/H3
    cover_title = title or "分析汇报"
    sections: list[dict[str, Any]] = []
    current_sec: dict[str, Any] | None = None

    for blk in blocks:
        if blk["kind"] == "heading" and blk.get("level") == 1 and not sections and current_sec is None:
            cover_title = blk["text"]
            continue
        if blk["kind"] == "heading":
            current_sec = {"title": blk["text"], "bullets": [], "tables": []}
            sections.append(current_sec)
            continue
        if current_sec is None:
            current_sec = {"title": "核心结论", "bullets": [], "tables": []}
            sections.append(current_sec)
        if blk["kind"] == "paragraph":
            current_sec["bullets"].append(blk["text"])
        elif blk["kind"] == "list":
            current_sec["bullets"].extend(blk.get("items") or ())
        elif blk["kind"] == "table":
            current_sec["tables"].append(blk)
        elif blk["kind"] == "code":
            current_sec["bullets"].append(blk["text"][:220])

    if not sections:
        sections.append({"title": "内容概要", "bullets": [cover_title], "tables": []})

    # Slide 1: Cover
    cover = prs.slides.add_slide(_layout(0))
    if cover.shapes.title is not None:
        cover.shapes.title.text = cover_title
    else:
        _clean_placeholders(cover)
        tb = cover.shapes.add_textbox(Inches(1.0), Inches(2.5), Inches(11.3), Inches(1.6))
        p = tb.text_frame.paragraphs[0]
        p.text = cover_title
        p.font.size = Pt(34)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0x10, 0x35, 0x2B)

    content_layout_idx = 3 if len(prs.slide_layouts) > 3 else (1 if len(prs.slide_layouts) > 1 else 0)
    slide_w = prs.slide_width
    if slide_w is None or slide_w <= Inches(1.5):
        raise ValueError("invalid_slide_width")

    def _add_content_slide(sec_title: str) -> Any:
        sl = prs.slides.add_slide(_layout(content_layout_idx))
        _clean_placeholders(sl)
        tb = sl.shapes.add_textbox(Inches(0.65), Inches(0.45), slide_w - Inches(1.3), Inches(0.75))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = sec_title[:90]
        p.font.size = Pt(24)
        p.font.bold = True
        p.font.color.rgb = RGBColor(0x12, 0x4E, 0x3F)
        return sl

    for sec in sections:
        bullets: list[str] = sec["bullets"]
        tables: list[dict[str, Any]] = sec["tables"]
        # Emit bullet slides (max 7 bullets per slide to avoid overflow)
        if bullets:
            for chunk_idx in range(0, len(bullets), 7):
                chunk = bullets[chunk_idx : chunk_idx + 7]
                suffix = f"（续 {chunk_idx // 7 + 1}）" if chunk_idx > 0 else ""
                sl = _add_content_slide(f"{sec['title']}{suffix}")
                body = sl.shapes.add_textbox(Inches(0.75), Inches(1.35), slide_w - Inches(1.5), Inches(5.4))
                tf = body.text_frame
                tf.word_wrap = True
                for bi, line in enumerate(chunk):
                    p = tf.paragraphs[0] if bi == 0 else tf.add_paragraph()
                    p.text = f"• {line[:260]}"
                    p.font.size = Pt(16)
                    p.space_after = Pt(10)
                    p.font.color.rgb = RGBColor(0x1E, 0x2F, 0x2A)
        # Emit table slides (max 10 rows per slide)
        for tbl in tables:
            headers = tbl.get("headers") or []
            rows = tbl.get("rows") or []
            if not headers:
                continue
            ncols = min(8, len(headers))
            for r_start in range(0, max(1, len(rows)), 10):
                row_chunk = rows[r_start : r_start + 10]
                suffix = f"（续表 {r_start // 10 + 1}）" if r_start > 0 else ""
                sl = _add_content_slide(f"{sec['title']}{suffix}")
                tbl_shape = sl.shapes.add_table(
                    1 + len(row_chunk), ncols, Inches(0.65), Inches(1.4), slide_w - Inches(1.3), Inches(5.1)
                )
                ppt_tbl = tbl_shape.table
                for ci in range(ncols):
                    cell = ppt_tbl.cell(0, ci)
                    cell.text = str(headers[ci])[:48]
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor(0x18, 0x6A, 0x56)
                    for p in cell.text_frame.paragraphs:
                        p.font.size = Pt(12)
                        p.font.bold = True
                        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                for ri, row in enumerate(row_chunk, start=1):
                    for ci in range(ncols):
                        cell = ppt_tbl.cell(ri, ci)
                        cell.text = (str(row[ci]) if ci < len(row) else "")[:100]
                        if ri % 2 == 0:
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = RGBColor(0xF3, 0xF7, 0xF5)
                        for p in cell.text_frame.paragraphs:
                            p.font.size = Pt(11.5)
                            p.font.color.rgb = RGBColor(0x1D, 0x2F, 0x2A)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PPTX Extraction & Lossless In-Place Editing
# ---------------------------------------------------------------------------

def extract_pptx_outline(content: bytes) -> dict[str, Any]:
    """Extract editable per-slide texts, tables, and speaker notes from a PPTX."""
    from pptx import Presentation
    from pptx.shapes.autoshape import Shape
    from pptx.shapes.graphfrm import GraphicFrame

    prs = Presentation(io.BytesIO(content))
    slides_out: list[dict[str, Any]] = []
    for s_idx, slide in enumerate(prs.slides):
        title_text = ""
        title_shape_idx: int | None = None
        if slide.shapes.title is not None:
            title_text = slide.shapes.title.text.strip()
            for idx, shp in enumerate(slide.shapes):
                if shp == slide.shapes.title:
                    title_shape_idx = idx
                    break
        texts: list[dict[str, Any]] = []
        tables: list[dict[str, Any]] = []
        for idx, shp in enumerate(slide.shapes):
            if isinstance(shp, GraphicFrame) and shp.has_table:
                tbl = shp.table
                rows = [[cell.text for cell in row.cells] for row in tbl.rows]
                tables.append({"shape_idx": idx, "name": shp.name or f"表格 {len(tables) + 1}", "rows": rows})
            elif isinstance(shp, Shape) and shp.has_text_frame:
                paras = [p.text for p in shp.text_frame.paragraphs]
                if not any(p.strip() for p in paras):
                    continue
                if title_shape_idx is None and not title_text and len(paras) == 1 and len(paras[0].strip()) <= 100:
                    title_shape_idx = idx
                    title_text = paras[0].strip()
                    continue
                if idx == title_shape_idx:
                    continue
                texts.append({"shape_idx": idx, "name": shp.name or f"文本框 {len(texts) + 1}", "paragraphs": paras})
        notes_text = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()
        slides_out.append({
            "index": s_idx,
            "title_shape_idx": title_shape_idx,
            "title": title_text,
            "texts": texts,
            "tables": tables,
            "notes": notes_text,
        })
    return {"schema": "capstone-pptx-outline/1", "slide_count": len(slides_out), "slides": slides_out}


def _set_paragraph_text_preserve_style(paragraph: Any, new_text: str) -> None:
    """Replace text inside a python-pptx paragraph while keeping the first run's font/color/size."""
    runs = list(paragraph.runs)
    if runs:
        runs[0].text = new_text
        for extra in runs[1:]:
            extra.text = ""
    else:
        paragraph.text = new_text


def apply_pptx_patch(content: bytes, patch: dict[str, Any]) -> bytes:
    """Apply lossless text/table/notes/reorder/delete patches directly onto an existing PPTX."""
    from pptx import Presentation
    from pptx.shapes.autoshape import Shape
    from pptx.shapes.graphfrm import GraphicFrame

    if not isinstance(patch, dict):
        raise ValueError("invalid_pptx_patch")
    prs = Presentation(io.BytesIO(content))
    original_count = len(prs.slides)
    if original_count == 0:
        raise ValueError("empty_pptx")

    # 1. Apply per-slide text / table / notes updates using original slide indices
    for edit in patch.get("slides") or ():
        if not isinstance(edit, dict):
            continue
        idx = edit.get("index")
        if type(idx) is not int or not 0 <= idx < original_count:
            continue
        slide = prs.slides[idx]
        shapes = list(slide.shapes)

        # Update title
        if "title" in edit and isinstance(edit["title"], str):
            t_idx = edit.get("title_shape_idx")
            target_title = (
                shapes[t_idx]
                if type(t_idx) is int and 0 <= t_idx < len(shapes) and shapes[t_idx].has_text_frame
                else slide.shapes.title
            )
            if target_title is None:
                target_title = next(
                    (shp for shp in shapes if isinstance(shp, Shape) and shp.has_text_frame and any(p.text.strip() for p in shp.text_frame.paragraphs)),
                    None,
                )
            if isinstance(target_title, Shape) and target_title.has_text_frame:
                paras = list(target_title.text_frame.paragraphs)
                if paras:
                    _set_paragraph_text_preserve_style(paras[0], edit["title"])
                    for p in paras[1:]:
                        _set_paragraph_text_preserve_style(p, "")
                else:
                    target_title.text_frame.text = edit["title"]

        # Update text shapes
        for t_edit in edit.get("texts") or ():
            if not isinstance(t_edit, dict):
                continue
            s_idx = t_edit.get("shape_idx")
            new_paras = t_edit.get("paragraphs")
            if type(s_idx) is not int or not 0 <= s_idx < len(shapes) or not isinstance(new_paras, list):
                continue
            shp = shapes[s_idx]
            if not isinstance(shp, Shape) or not shp.has_text_frame:
                continue
            tf = shp.text_frame
            existing = list(tf.paragraphs)
            clean_paras = [str(x) for x in new_paras]
            if not clean_paras:
                clean_paras = [""]
            for pi, text_val in enumerate(clean_paras):
                if pi < len(existing):
                    _set_paragraph_text_preserve_style(existing[pi], text_val)
                else:
                    added = tf.add_paragraph()
                    added.text = text_val
                    if existing and existing[0].font.size:
                        added.font.size = existing[0].font.size
            for extra_p in existing[len(clean_paras) :]:
                _set_paragraph_text_preserve_style(extra_p, "")

        # Update table cells
        for tbl_edit in edit.get("tables") or ():
            if not isinstance(tbl_edit, dict):
                continue
            s_idx = tbl_edit.get("shape_idx")
            new_rows = tbl_edit.get("rows")
            if type(s_idx) is not int or not 0 <= s_idx < len(shapes) or not isinstance(new_rows, list):
                continue
            shp = shapes[s_idx]
            if not isinstance(shp, GraphicFrame) or not shp.has_table:
                continue
            tbl = shp.table
            for ri, row_vals in enumerate(new_rows):
                if ri >= len(tbl.rows) or not isinstance(row_vals, list):
                    continue
                for ci, val in enumerate(row_vals):
                    if ci >= len(tbl.columns):
                        continue
                    cell = tbl.cell(ri, ci)
                    paras = list(cell.text_frame.paragraphs)
                    if paras:
                        _set_paragraph_text_preserve_style(paras[0], str(val))
                        for p in paras[1:]:
                            _set_paragraph_text_preserve_style(p, "")
                    else:
                        cell.text = str(val)

        # Update speaker notes
        if "notes" in edit and isinstance(edit["notes"], str):
            notes_slide = slide.notes_slide
            if notes_slide.notes_text_frame is not None:
                notes_slide.notes_text_frame.text = edit["notes"]

    # 2. Apply slide deletion & reordering via sldIdLst
    slide_order = patch.get("slide_order")
    if isinstance(slide_order, list) and slide_order:
        if any(type(i) is not int or not 0 <= i < original_count for i in slide_order) or len(set(slide_order)) != len(slide_order):
            raise ValueError("invalid_slide_order")
        sld_id_lst = prs.slides._sldIdLst
        xml_elems = list(sld_id_lst)
        keep_set = set(slide_order)
        # Drop relationships for deleted slides first
        for orig_i, elem in enumerate(xml_elems):
            if orig_i not in keep_set:
                prs.part.drop_rel(elem.rId)
        for elem in xml_elems:
            sld_id_lst.remove(elem)
        for orig_i in slide_order:
            sld_id_lst.append(xml_elems[orig_i])

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _pptx_to_blocks(content: bytes) -> list[dict[str, Any]]:
    outline = extract_pptx_outline(content)
    blocks: list[dict[str, Any]] = []
    for sl in outline["slides"]:
        heading = sl["title"] or f"第 {sl['index'] + 1} 页"
        blocks.append({"kind": "heading", "level": 2, "text": f"第 {sl['index'] + 1} 页 · {heading}"})
        for txt in sl["texts"]:
            items = [p.strip() for p in txt["paragraphs"] if p.strip()]
            if len(items) == 1:
                blocks.append({"kind": "paragraph", "text": items[0]})
            elif items:
                blocks.append({"kind": "list", "ordered": False, "items": items})
        for tbl in sl["tables"]:
            rows = tbl["rows"]
            if rows:
                blocks.append({"kind": "table", "headers": rows[0], "rows": rows[1:]})
        if sl["notes"]:
            blocks.append({"kind": "paragraph", "text": f"演讲备注：{sl['notes']}"})
    return blocks


# ---------------------------------------------------------------------------
# Tabular Converters (CSV / TSV / JSON <-> XLSX / MD)
# ---------------------------------------------------------------------------

def _read_delimited_table(content: bytes, delimiter: str) -> tuple[list[str], list[list[str]]]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _read_json_table(content: bytes) -> tuple[list[str], list[list[str]]]:
    parsed = json.loads(content.decode("utf-8"))
    if isinstance(parsed, dict):
        for key in ("rows", "data", "items", "records"):
            if isinstance(parsed.get(key), list):
                parsed = parsed[key]
                break
    if not isinstance(parsed, list) or not parsed:
        raise ValueError("json_not_tabular")
    if all(isinstance(item, dict) for item in parsed):
        headers: list[str] = []
        for item in parsed[:500]:
            for k in item.keys():
                if str(k) not in headers:
                    headers.append(str(k))
        rows = [
            [
                "" if item.get(h) is None
                else (json.dumps(item[h], ensure_ascii=False) if isinstance(item[h], (dict, list)) else str(item[h]))
                for h in headers
            ]
            for item in parsed
        ]
        return headers, rows
    if all(isinstance(item, list) for item in parsed):
        headers = [str(c) for c in parsed[0]]
        rows = [["" if c is None else str(c) for c in r] for r in parsed[1:]]
        return headers, rows
    raise ValueError("json_not_tabular")


def _read_xlsx_table(content: bytes) -> tuple[list[str], list[list[str]]]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        ws = wb.active
        if ws is None:
            raise ValueError("missing_active_worksheet")
        rows = [
            ["" if cell is None else str(cell) for cell in row]
            for row in ws.iter_rows(values_only=True)
            if any(cell is not None and str(cell).strip() for cell in row)
        ]
    finally:
        wb.close()
    if not rows:
        return [], []
    return rows[0], rows[1:]


def _table_to_xlsx(headers: list[str], rows: list[list[str]], sheet_name: str = "Sheet1") -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    if ws is None:
        raise ValueError("missing_active_worksheet")
    ws.title = re.sub(r"[\\/*?:\[\]]+", "_", sheet_name)[:31] or "Sheet1"
    thin = Side(style="thin", color="D5DED8")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill(start_color="E7F3EE", end_color="E7F3EE", fill_type="solid")
    hdr_font = Font(name="Microsoft YaHei", size=10, bold=True, color="14493B")
    body_font = Font(name="Microsoft YaHei", size=10, color="1F332B")

    ws.append(headers)
    for ci in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=ci)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.border = border
        cell.alignment = Alignment(vertical="center")

    for ri, row in enumerate(rows, start=2):
        padded = list(row[: len(headers)]) + [""] * max(0, len(headers) - len(row))
        typed: list[Any] = []
        for v in padded:
            s = str(v).strip()
            if re.fullmatch(r"-?\d+(?:\.\d+)?", s) and not (len(s) > 1 and s.startswith("0") and "." not in s):
                try:
                    typed.append(int(s) if "." not in s else float(s))
                    continue
                except ValueError:
                    pass
            typed.append(v)
        ws.append(typed)
        for ci in range(1, len(headers) + 1):
            cell = ws.cell(row=ri, column=ci)
            cell.font = body_font
            cell.border = border

    ws.freeze_panes = "A2"
    for ci, col_cells in enumerate(ws.columns, start=1):
        max_len = max((len(str(c.value or "")) for c in list(col_cells)[:200]), default=8)
        col_letter = get_column_letter(ci)
        ws.column_dimensions[col_letter].width = min(48, max(10, max_len + 4))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _table_to_csv(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    if headers:
        writer.writerow(headers)
    for r in rows:
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def _table_to_json(headers: list[str], rows: list[list[str]]) -> bytes:
    records = [
        {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        for row in rows
    ]
    return json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")


# ---------------------------------------------------------------------------
# Public Unified Conversion Entry Point
# ---------------------------------------------------------------------------

def convert_product_bytes(
    content: bytes,
    *,
    file_name: str,
    media_type: str | None = None,
    target_format: str,
    title: str | None = None,
    template: str | None = "state-grid",
) -> ConvertedProduct:
    """Deterministically convert a verified product into a target deliverable format."""
    src = detect_source_format(file_name, media_type)
    target = (target_format or "").strip().lower()
    if src is None or target not in CONVERSION_MATRIX.get(src, ()):
        raise ValueError(f"unsupported_conversion:{src or 'unknown'}->{target}")

    base = _stem(file_name)
    doc_title = (title or base).strip()

    # Document conversions (MD / HTML / PPTX)
    if src in ("md", "html", "pptx"):
        if src == "md":
            md_text = content.decode("utf-8", errors="replace")
            if target == "html":
                out = _render_html_from_markdown(md_text, doc_title)
            else:
                blocks = _parse_markdown_blocks(md_text)
                out = _blocks_to_docx(blocks, doc_title) if target == "docx" else _blocks_to_pptx(blocks, doc_title, template=template)
        elif src == "html":
            html_text = content.decode("utf-8", errors="replace")
            blocks = _parse_html_blocks(html_text)
            if target == "md":
                out = _blocks_to_markdown(blocks).encode("utf-8")
            elif target == "docx":
                out = _blocks_to_docx(blocks, doc_title)
            else:
                out = _blocks_to_pptx(blocks, doc_title, template=template)
        else:  # pptx
            blocks = _pptx_to_blocks(content)
            if target == "md":
                out = _blocks_to_markdown(blocks).encode("utf-8")
            else:
                out = _blocks_to_docx(blocks, doc_title)
        return ConvertedProduct(
            content=out,
            file_name=f"{base}.{target}",
            media_type=MEDIA_TYPES[target],
            target_format=target,
        )

    # Tabular conversions (CSV / TSV / XLSX / JSON)
    if src == "csv":
        headers, rows = _read_delimited_table(content, ",")
    elif src == "tsv":
        headers, rows = _read_delimited_table(content, "\t")
    elif src == "xlsx":
        headers, rows = _read_xlsx_table(content)
    else:
        headers, rows = _read_json_table(content)

    if target == "xlsx":
        out = _table_to_xlsx(headers, rows, sheet_name=base)
    elif target == "csv":
        out = _table_to_csv(headers, rows)
    elif target == "json":
        out = _table_to_json(headers, rows)
    else:  # md
        out = _blocks_to_markdown([{"kind": "heading", "level": 1, "text": doc_title}, {"kind": "table", "headers": headers, "rows": rows}]).encode("utf-8")

    return ConvertedProduct(
        content=out,
        file_name=f"{base}.{target}",
        media_type=MEDIA_TYPES[target],
        target_format=target,
    )
