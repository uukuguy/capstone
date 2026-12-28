"""Classify publication inputs. Only the verified table selects a reader channel."""
from __future__ import annotations

import json
import math
import re

from .answer_presentation import UNCONFIRMED, unique_fields
from .reader_policy import ROUTES

# Keep the spellings and structural boundaries in step with the legacy App reader.
_RESERVED = ("answer", "summary", "verdict", "summary_points", "task_state_report",
             "decision", "findings", "metrics")
_KEY = "|".join(_RESERVED)
_MARKER = re.compile(
    r'</?capstone-(?:work|answer(?:-summary)?)(?:[>\s]|$)'
    rf"""|["'](?:{_KEY})["']\s*:"""
    rf"""|[{{,]\s*(?:{_KEY})\s*:"""
    r"""|["']?schema["']?\s*:\s*["']?capstone-(?:answer-view|work)/""", re.I)
_ESCAPE = re.compile(r'\\(u[0-9a-fA-F]{4}|["\\/nrtbf])')
_PUNCTUATION = str.maketrans('“”‘’：｛｝，', '''""'':{},''')
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
_ARRAY = re.compile(r'^\[\s*(?:["{\[\]]|(?:true|false|null|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(?:,|\]$|$)|$)')
_INTERVAL_PROSE = re.compile(
    r'^\[\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*,\s*-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\s*\][ \t]+[^\s{\[\]"\',}:]'
)
_FENCE = re.compile(r"^```(?:json)?[ \t]*\r?\n\s*", re.I)
_JSON_BLOCK = re.compile(r"(?:^|\n)[ \t]*```json[ \t]*\r?\n", re.I)
_EMBEDDED_TAIL = re.compile(r"""(?:^|\n)[ \t]*([{\[]\s*(?:["'{\[]|-?\d+(?:\.\d+)?\s*,)[^\n]*)$""")


def candidate(raw: str) -> str:
    text = raw.strip().lstrip("\ufeff").strip()
    if opening := _FENCE.match(text):
        return text[opening.end():].removesuffix("```").strip()
    return text


def _scan_text(text: str) -> str | None:
    # Decode escapes for recognition only. Reject excessive wrapping rather
    # than handing partially decoded input to the prose channel.
    for _ in range(6):
        if "\\" not in text:
            break
        text, count = _ESCAPE.subn(lambda m: chr(int(m[1][1:], 16)) if m[1][0] == "u"
                                   else (m[1] if m[1] in '"\\/' else " "), text)
        if not count:
            break
    else:
        if _ESCAPE.search(text):
            return None
    return text.translate(_PUNCTUATION) if any(c in text for c in "“”‘’：｛｝，") else text


def _data(text: str) -> bool:
    try:
        items = [json.loads(text, object_pairs_hook=unique_fields)]
    except (ValueError, RecursionError):
        return False
    while items:
        item = items.pop()
        if isinstance(item, dict):
            items.extend(item)
            items.extend(item.values())
        elif isinstance(item, list):
            items.extend(item)
        elif isinstance(item, str) and _CONTROL.search(item):
            return False
        elif isinstance(item, float) and not math.isfinite(item):
            return False
    return True


def _blocks_valid(text: str) -> bool:
    offset = 0
    while opening := _JSON_BLOCK.search(text, offset):
        end = text.find("```", opening.end())
        if end < 0 or not _data(text[opening.end():end]):
            return False
        offset = end + 3
    return True


def shape(raw: str) -> str:
    text = candidate(raw)
    if not text or text == UNCONFIRMED or _CONTROL.search(raw):
        return "invalid"
    scan = _scan_text(text)
    if scan is None:
        return "invalid"
    if _MARKER.search(scan):
        return "internal"
    if text.startswith("{") or (_ARRAY.match(text) and not _INTERVAL_PROSE.match(text)):
        return "structured"
    if _FENCE.match(raw.strip()) and raw.strip().lower().startswith("```json"):
        return "structured"
    if "```" in text and not _blocks_valid(text):
        return "invalid"
    if "\n" in text and (tail := _EMBEDDED_TAIL.search(text)) and not _data(tail[1]):
        return "invalid"
    stripped_scan = scan.lstrip('" \t\r\n')
    if stripped_scan.startswith("{") or (_ARRAY.match(stripped_scan) and not _INTERVAL_PROSE.match(stripped_scan)):
        return "invalid"
    return "prose"


def reader_text(value: str) -> bool:
    """Admit prose or checked JSON data. The host must decode a protocol first."""
    if "```capstone-alignment-checkpoint" in value:
        from .alignment_memory import public_checkpoint

        parsed = public_checkpoint(value)
        if parsed is None:
            return False
        before, card, after = parsed
        # A typed component owns its summary field. Its values and surrounding
        # text still pass the generic delivery guard.
        values = json.dumps(list(card.values()), ensure_ascii=False)
        return (reader_text(values) and all(not part.strip() or reader_text(part) for part in (before, after))
                and ROUTES["final|structured|data"] == "data")
    kind = shape(value)
    decoded = "untouched"
    if kind == "structured":
        decoded = "data" if _data(candidate(value)) else "failed"
    return ROUTES[f"final|{kind}|{decoded}"] in ("text", "data")


def allows_projection(value: str) -> bool:
    """Call only after decoding and checking every visible field."""
    return ROUTES[f"final|{shape(value)}|extracted"] == "projected"
