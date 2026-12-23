"""Answer-primary-table consistency terminal gate (PD6).

Enforces deterministic table-delivery settlement by combining:
1. Exact SHA-256 and structural non-empty verification for CSV/XLSX artifacts,
2. Structural detection of affirmative `.csv`/`.xlsx` delivery claims in answer text
   (excluding explicit negation and prior-reuse statements; no topic-keyword routing),
3. Lean-generated `settle_table_delivery` decision lookup from `product_delivery_policy`.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
import csv
from hashlib import sha256
import io
from pathlib import Path, PurePosixPath
import re
from tempfile import SpooledTemporaryFile
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from .product_delivery_policy import TABLE_SUFFIXES, settle_table_delivery

MISSING_PRIMARY_TABLE_CODE = "missing_required_primary_table"

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_CJK_RE = re.compile(r"[\u3400-\u9fff]")

# Structural filename reference ending in .csv or .xlsx (not bare topic words).
_TABLE_FILENAME_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z0-9_\u4e00-\u9fff.\-/]+\.(?:csv|xlsx))(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

# Explicit negation or prior-reuse exclusions (never trigger a new-file claim).
_NEGATION_OR_PRIOR_REUSE_RE = re.compile(
    r"(?:"
    r"未生成|没有生成|未能生成|无法生成|生成失败|"
    r"未输出|未导出|未保存|未能保存|保存失败|未写入|未交付|未更新|"
    r"未修改|未做(?:任何)?修改|未改动|未变更|未落盘|未产出|没有产出|"
    r"无需生成|无需修改|无需补列|无需重新生成|无需重写|"
    r"不生成|不修改|不需要生成|"
    r"沿用上一轮|沿用前序|沿用已有|沿用原|按上一轮|复核上一轮|核对上一轮|仅核对|只读核对|"
    r"\bnot\s+(?:generated|created|written|saved|exported|delivered|modified|updated|produced)\b|"
    r"\bdid\s+not\s+(?:generate|create|write|save|export|deliver|modify|update|produce)\b|"
    r"\bfailed\s+to\s+(?:generate|create|write|save|export)\b|"
    r"\bcould\s+not\s+(?:generate|create|write|save|export)\b|"
    r"\bno\s+new\s+(?:file|table|csv|xlsx)\b|"
    r"\bunchanged\b|\bunmodified\b|"
    r"\breus(?:ed|ing)\s+(?:the\s+)?(?:previous|prior)\b"
    r")",
    re.IGNORECASE,
)

# Affirmative delivery verbs indicating a file was newly written/exported/saved.
_AFFIRMATIVE_DELIVERY_RE = re.compile(
    r"(?:"
    r"(?:已|已经|现已|重新|新|成功)(?:生成|输出|导出|保存|写入|交付|更新|产出|创建|落盘|补全|重写)|"
    r"(?:生成|输出|导出|保存|写入|交付|更新|产出|创建|落盘)(?:了|为|至|到|如下|新表|新文件|主表|主交付表|结果表|数据表|以下)|"
    r"\b(?:generated|created|wrote|written|saved|exported|delivered|produced|updated|outputted)\b"
    r")",
    re.IGNORECASE,
)

# Read/input verbs that distinguish input mentions from delivered outputs in bulleted lists.
_INPUT_ONLY_RE = re.compile(
    r"(?:读取|读入|输入|上传|原始|源文件|\b(?:loaded|read\s+from|input\s+file)\b)",
    re.IGNORECASE,
)

_BULLET_PREFIX_RE = re.compile(r"^(?:[-*•+]|\d+[.)、])\s+")
_MAX_CSV_INSPECT_BYTES = 1024 * 1024  # 1 MiB bounded sample for streaming CSV row check.
_MAX_XLSX_SPOOL_BYTES = 8 * 1024 * 1024


def _normalize_sha256(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not _SHA256_RE.fullmatch(stripped):
        return None
    return stripped.lower()


def _decode_csv_text(raw: bytes) -> str | None:
    if not raw or b"\x00" in raw:
        return None
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _csv_text_has_header_and_row(text: str) -> bool:
    reader = csv.reader(io.StringIO(text))
    nonempty_rows = 0
    for row in reader:
        if any(cell.strip() for cell in row):
            nonempty_rows += 1
            if nonempty_rows >= 2:
                return True
    return False


def _csv_path_has_header_and_row(path: Path) -> bool:
    for encoding in ("utf-8-sig", "gb18030", "utf-8"):
        errors = "strict" if encoding != "utf-8" else "replace"
        try:
            with path.open("r", encoding=encoding, errors=errors, newline="") as handle:
                reader = csv.reader(handle)
                nonempty_rows = 0
                for row in reader:
                    if "\x00" in "".join(row):
                        return False
                    if any(cell.strip() for cell in row):
                        nonempty_rows += 1
                        if nonempty_rows >= 2:
                            return True
                return False
        except UnicodeDecodeError:
            continue
        except (OSError, csv.Error):
            return False
    return False


def _xlsx_active_sheet_nonempty(source: Path | Any) -> bool:
    try:
        import openpyxl  # type: ignore[import-untyped]
    except ImportError:
        return _xlsx_zip_fallback_nonempty(source)

    wb = None
    try:
        wb = openpyxl.load_workbook(source, read_only=True, data_only=True)
        ws = wb.active
        if ws is None:
            return False
        for row in ws.iter_rows(values_only=True):
            if any(cell is not None and str(cell).strip() != "" for cell in row):
                return True
        return False
    except Exception:
        return False
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass


def _xlsx_zip_fallback_nonempty(source: Path | Any) -> bool:
    try:
        with zipfile.ZipFile(source, "r") as zf:
            sheet_names = [
                name
                for name in zf.namelist()
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
            ]
            if not sheet_names:
                return False
            with zf.open(sorted(sheet_names)[0]) as xml_stream:
                for _, elem in ET.iterparse(xml_stream, events=("end",)):
                    tag = elem.tag.rsplit("}", 1)[-1]
                    if tag in {"v", "t"} and elem.text and elem.text.strip():
                        return True
                    elem.clear()
        return False
    except Exception:
        return False


def verify_table_artifact_nonempty(path: Path, expected_sha256: str) -> bool:
    """Verify exact SHA-256 and non-empty CSV (header + >=1 row) or XLSX active sheet."""
    expected = _normalize_sha256(expected_sha256)
    if expected is None:
        return False
    try:
        target = Path(path)
        if not target.is_file():
            return False
    except (TypeError, ValueError, OSError):
        return False

    suffix = target.suffix.lower()
    if suffix not in TABLE_SUFFIXES:
        return False

    digest = sha256()
    total_size = 0
    has_nul_in_head = False
    try:
        with target.open("rb") as stream:
            first_chunk = True
            while chunk := stream.read(1024 * 1024):
                total_size += len(chunk)
                digest.update(chunk)
                if first_chunk:
                    has_nul_in_head = b"\x00" in chunk[:4096]
                    first_chunk = False
    except OSError:
        return False

    if total_size <= 0 or digest.hexdigest() != expected:
        return False

    if suffix == ".csv":
        if has_nul_in_head:
            return False
        return _csv_path_has_header_and_row(target)
    return _xlsx_active_sheet_nonempty(target)


def verify_table_stream_nonempty(
    chunks: Iterable[bytes],
    *,
    file_name: str,
    expected_sha256: str,
) -> bool:
    """Stream-verify SHA-256 and non-empty CSV/XLSX structure with bounded memory."""
    expected = _normalize_sha256(expected_sha256)
    if expected is None or not isinstance(file_name, str) or not file_name.strip():
        return False
    suffix = PurePosixPath(file_name.replace("\\", "/")).suffix.lower()
    if suffix not in TABLE_SUFFIXES:
        return False

    digest = sha256()
    total_size = 0

    if suffix == ".csv":
        sample = bytearray()
        truncated = False
        try:
            for chunk in chunks:
                if not chunk:
                    continue
                total_size += len(chunk)
                digest.update(chunk)
                if len(sample) < _MAX_CSV_INSPECT_BYTES:
                    remaining = _MAX_CSV_INSPECT_BYTES - len(sample)
                    sample.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        truncated = True
                else:
                    truncated = True
        except Exception:
            return False
        if total_size <= 0 or digest.hexdigest() != expected:
            return False
        raw_sample = bytes(sample)
        if truncated and b"\n" in raw_sample:
            raw_sample = raw_sample.rsplit(b"\n", 1)[0]
        text = _decode_csv_text(raw_sample)
        if text is None:
            return False
        return _csv_text_has_header_and_row(text)

    # .xlsx: spool to bounded temporary file while computing full SHA-256.
    with SpooledTemporaryFile(max_size=_MAX_XLSX_SPOOL_BYTES, mode="w+b") as spooled:
        try:
            for chunk in chunks:
                if not chunk:
                    continue
                total_size += len(chunk)
                digest.update(chunk)
                spooled.write(chunk)
        except Exception:
            return False
        if total_size <= 0 or digest.hexdigest() != expected:
            return False
        spooled.seek(0)
        return _xlsx_active_sheet_nonempty(spooled)


def verify_table_bytes_nonempty(
    data: bytes,
    *,
    file_name: str,
    expected_sha256: str,
) -> bool:
    """Verify exact SHA-256 and non-empty CSV/XLSX structure from in-memory bytes."""
    if not isinstance(data, (bytes, bytearray)):
        return False
    return verify_table_stream_nonempty(
        (bytes(data),),
        file_name=file_name,
        expected_sha256=expected_sha256,
    )


def detect_table_delivery_claim(answer_text: str) -> bool:
    """Detect structural `.csv`/`.xlsx` affirmative delivery assertions in answer text.

    Excludes explicit negation and prior-reuse statements (e.g., 未生成, 未修改,
    沿用上一轮, 无需补列, not generated, unchanged). Does not use topic-keyword routing.
    """
    if not isinstance(answer_text, str) or not answer_text.strip():
        return False
    if _TABLE_FILENAME_RE.search(answer_text) is None:
        return False

    prev_line_affirmative = False
    for raw_line in answer_text.splitlines():
        line = raw_line.strip()
        if not line:
            prev_line_affirmative = False
            continue

        is_bullet_line = bool(_BULLET_PREFIX_RE.match(line))
        sentences = re.split(r"[。！？；;]+", line)
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence or _TABLE_FILENAME_RE.search(sentence) is None:
                continue
            clauses = re.split(r"[，,]+", sentence)
            prior_clause_affirmative = False
            for clause in clauses:
                clause = clause.strip()
                if not clause:
                    continue
                clause_neg = bool(_NEGATION_OR_PRIOR_REUSE_RE.search(clause))
                clause_aff = (not clause_neg) and bool(_AFFIRMATIVE_DELIVERY_RE.search(clause))
                clause_has_file = bool(_TABLE_FILENAME_RE.search(clause))
                if clause_has_file and not clause_neg:
                    if clause_aff:
                        return True
                    if prior_clause_affirmative and not _INPUT_ONLY_RE.search(clause):
                        return True
                    if (
                        prev_line_affirmative
                        and is_bullet_line
                        and not _INPUT_ONLY_RE.search(clause)
                    ):
                        return True
                if clause_neg:
                    prior_clause_affirmative = False
                elif clause_aff:
                    prior_clause_affirmative = True

        prev_line_affirmative = (
            bool(_AFFIRMATIVE_DELIVERY_RE.search(line))
            and not bool(_NEGATION_OR_PRIOR_REUSE_RE.search(line))
            and _TABLE_FILENAME_RE.search(line) is None
        )

    return False


def _non_empty_str(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            return stripped
    return None


def _is_valid_prior_reuse_ref(entry: object) -> bool:
    if not isinstance(entry, Mapping):
        return False
    if "verified" in entry and entry.get("verified") is not True:
        return False
    if _non_empty_str(entry.get("product_id")) is not None:
        return True
    if _non_empty_str(entry.get("artifact_id")) is not None:
        return True
    ref_val = entry.get("ref")
    if _non_empty_str(ref_val) is not None:
        return True
    if isinstance(ref_val, Mapping) and _non_empty_str(ref_val.get("product_id")) is not None:
        return True
    return False


def _count_verified_primary_tables(
    published_artifacts: list[dict[str, Any]],
    verified_table_ids: set[str],
) -> int:
    verified_ids = {aid for aid in verified_table_ids if isinstance(aid, str) and aid.strip()}
    matched_ids: set[str] = set()
    for item in published_artifacts:
        if not isinstance(item, Mapping):
            continue
        if item.get("source_status", "completed") != "completed":
            continue
        if item.get("presentation_role") != "primary":
            continue
        artifact_id = _non_empty_str(item.get("artifact_id"))
        if artifact_id is None or artifact_id not in verified_ids:
            continue
        file_name = (
            _non_empty_str(item.get("file_name"))
            or _non_empty_str(item.get("path"))
            or _non_empty_str(item.get("relative_path"))
            or ""
        )
        suffix = PurePosixPath(file_name.replace("\\", "/")).suffix.lower()
        if suffix not in TABLE_SUFFIXES:
            continue
        if "size_bytes" in item:
            size_bytes = item.get("size_bytes")
            if type(size_bytes) is not int or size_bytes <= 0:
                continue
        if "sha256" in item and _normalize_sha256(item.get("sha256")) is None:
            continue
        matched_ids.add(artifact_id)
    return len(matched_ids)


def _limitation_message(answer_text: str) -> str:
    if isinstance(answer_text, str) and _CJK_RE.search(answer_text):
        return (
            "本轮未验证到有效的非空主交付表（.csv/.xlsx），结果已标记为受限（limited）。"
            "请生成并确认非空主表，或显式引用前序已验证表格后继续。"
        )
    return (
        "No verified non-empty primary table (.csv/.xlsx) was saved for this turn. "
        "The delivery status is limited. Generate a non-empty primary table or "
        "reference a verified prior table product to continue."
    )


def evaluate_table_delivery_gate(
    *,
    requires_table_delivery: bool,
    answer_text: str,
    published_artifacts: list[dict],
    verified_table_ids: set[str],
    verified_prior_reuse_refs: list[dict],
) -> dict[str, str | None]:
    """Evaluate PD6 terminal consistency using Lean-generated `settle_table_delivery`."""
    claims_file = detect_table_delivery_claim(answer_text)
    verified_primary_count = _count_verified_primary_tables(
        published_artifacts or [],
        verified_table_ids or set(),
    )
    has_verified_primary_table = verified_primary_count == 1
    has_verified_prior_reuse = any(
        _is_valid_prior_reuse_ref(item) for item in (verified_prior_reuse_refs or ())
    )

    status = settle_table_delivery(
        bool(requires_table_delivery),
        claims_file,
        has_verified_primary_table,
        has_verified_prior_reuse,
    )
    if status == "limited":
        return {
            "status": "limited",
            "limitation_code": MISSING_PRIMARY_TABLE_CODE,
            "limitation_message": _limitation_message(answer_text),
        }
    return {
        "status": "completed",
        "limitation_code": None,
        "limitation_message": None,
    }
