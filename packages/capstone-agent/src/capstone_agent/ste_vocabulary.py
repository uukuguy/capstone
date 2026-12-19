"""Deterministic ASD-STE100 (~80%) controlled vocabulary for reader-facing progress and answers."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

SCHEMA = "capstone-ste-vocabulary/1"

_SENTENCE_SPLIT = re.compile(r"[。;；\r\n]+|\.\s+")
_LEADING_PURPOSE = re.compile(r"^(?:purpose|用途)\s*[:：]\s*", re.IGNORECASE)
_UNSAFE_CHARS = re.compile(r'[<>{}@"“”「」`\r\n\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]|://')

_FALLBACK_VOCABULARY: dict[str, Any] = {
    "schema": SCHEMA,
    "version": "1.0.0",
    "verbs": {
        "search": {"zh": "检索", "en": "Search"},
        "query": {"zh": "查询", "en": "Query"},
        "locate": {"zh": "定位", "en": "Locate"},
        "activate": {"zh": "激活", "en": "Activate"},
        "prepare": {"zh": "准备", "en": "Prepare"},
        "read": {"zh": "读取", "en": "Read"},
        "verify": {"zh": "核验", "en": "Verify"},
        "calculate": {"zh": "计算", "en": "Calculate"},
        "reuse": {"zh": "复用", "en": "Reuse"},
    },
    "states": {
        "active": {"zh": "执行中", "en": "Running"},
        "completed": {"zh": "已完成", "en": "Completed"},
        "partial": {"zh": "部分就绪", "en": "Partial"},
        "limited": {"zh": "受限待调整", "en": "Limited"},
        "reused": {"zh": "跳过源端重复拉取", "en": "Skipped source refetch"},
    },
    "replacements": {"zh": [], "en": []},
    "forbidden_patterns": [],
}


def _vocabulary_candidates() -> tuple[Path, ...]:
    here = Path(__file__).resolve()
    candidates = [
        here.parents[1] / "configs" / "runtime" / "ste-controlled-vocabulary.json",
        Path("/opt/general/configs/runtime/ste-controlled-vocabulary.json"),
        Path("/app/configs/runtime/ste-controlled-vocabulary.json"),
    ]
    for parent in here.parents:
        candidate = parent / "configs" / "runtime" / "ste-controlled-vocabulary.json"
        if candidate not in candidates:
            candidates.append(candidate)
    return tuple(candidates)


@lru_cache(maxsize=1)
def load_vocabulary() -> dict[str, Any]:
    for path in _vocabulary_candidates():
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("schema") == SCHEMA:
                    return loaded
            except (OSError, ValueError):
                continue
    return _FALLBACK_VOCABULARY


def first_sentence(raw: str) -> str:
    if not isinstance(raw, str):
        return ""
    parts = [part.strip().rstrip(".。，,;；:：") for part in _SENTENCE_SPLIT.split(raw.strip()) if part.strip()]
    return parts[0] if parts else ""


def apply_replacements(text: str, *, zh: bool = True) -> str:
    vocab = load_vocabulary()
    lang = "zh" if zh else "en"
    result = text
    for item in vocab.get("replacements", {}).get(lang, ()):
        src = item.get("from")
        dst = item.get("to")
        if isinstance(src, str) and isinstance(dst, str) and src:
            result = result.replace(src, dst)
    if zh:
        for spec in (vocab.get("verbs") or {}).values():
            approved = spec.get("zh")
            if not isinstance(approved, str):
                continue
            for discouraged in spec.get("discouraged_zh", ()):
                if isinstance(discouraged, str) and discouraged:
                    result = result.replace(discouraged, approved)
    result = re.sub(r"\(\s*\)|（\s*）", "", result)
    result = re.sub(r"\s+", " ", result).strip()
    return result


def normalize_ste_phrase(
    raw: str,
    *,
    shared_prefixes: set[str] | frozenset[str] | tuple[str, ...] = (),
    zh: bool = True,
    max_len: int = 56,
) -> str | None:
    """Extract one concise, safe, ASD-STE100-normalized action clause."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    if "://" in raw:
        return None
    sentences = [
        _LEADING_PURPOSE.sub("", part.strip()).rstrip(".。，,;；:：")
        for part in _SENTENCE_SPLIT.split(raw.strip())
        if part.strip()
    ]
    sentences = [s for s in sentences if s]
    if not sentences:
        return None
    prefix_set = {
        _LEADING_PURPOSE.sub("", p.strip()).rstrip(".。，,;；:：")
        for p in shared_prefixes
        if isinstance(p, str) and p.strip()
    }
    chosen = sentences[0]
    for sentence in sentences:
        if sentence not in prefix_set:
            chosen = sentence
            break
    chosen = apply_replacements(chosen, zh=zh)
    if "，" in chosen and len(chosen) > 22:
        zh_clause = chosen.split("，", 1)[0].strip()
        if len(zh_clause) >= 6:
            chosen = zh_clause
    elif "," in chosen and len(chosen) > 40:
        en_clause = chosen.split(",", 1)[0].strip()
        if len(en_clause) >= 18:
            chosen = en_clause
    chosen = re.sub(r'[<>{}@"“”「」`]', "", chosen)
    chosen = re.sub(r"\s+", " ", chosen).strip().rstrip(".。，,;；:： ")
    if len(chosen) > max_len:
        cut = chosen[:max_len]
        if chosen[max_len:max_len + 1].isascii() and chosen[max_len:max_len + 1].isalnum() and " " in cut:
            word_cut = cut.rsplit(" ", 1)[0]
            if len(word_cut) >= max_len // 2:
                cut = word_cut
        chosen = cut.rstrip(".。，,;；:： ")
    if not chosen or not chosen.isprintable() or _UNSAFE_CHARS.search(chosen) or not any(c.isalnum() for c in chosen):
        return None
    return chosen


def format_ste_outcome(stats: dict[str, Any], *, zh: bool = True) -> str:
    """Deterministically format host-verified step outcome in ~80% ASD-STE100 style."""
    if stats.get("reused") is True:
        return "跳过源端重复拉取" if zh else "Skipped source refetch"

    contracts = stats.get("contracts") if type(stats.get("contracts")) is int and stats["contracts"] > 0 else 0
    verified = stats.get("verified") if type(stats.get("verified")) is int and stats["verified"] > 0 else 0
    points = stats.get("points") if type(stats.get("points")) is int and stats["points"] > 0 else 0
    aligned = stats.get("aligned") is True
    items = stats.get("items") if type(stats.get("items")) is int and stats["items"] > 0 else 0
    ok = stats.get("ok") if type(stats.get("ok")) is int and stats["ok"] > 0 else 0
    partial = stats.get("partial") if type(stats.get("partial")) is int and stats["partial"] > 0 else 0
    failed = stats.get("failed") if type(stats.get("failed")) is int and stats["failed"] > 0 else 0
    non_converged = stats.get("non_converged") if type(stats.get("non_converged")) is int and stats["non_converged"] > 0 else 0

    parts: list[str] = []
    if contracts:
        parts.append(f"激活 {contracts} 项契约" if zh else f"{contracts} contracts active")
    elif verified:
        parts.append(f"核验 {verified} 项字段" if zh else f"{verified} fields verified")
        if partial:
            parts.append(f"{partial} 项部分返回" if zh else f"{partial} partial")
        if failed:
            parts.append(f"{failed} 项失败" if zh else f"{failed} failed")
        return " · ".join(parts)

    if ok and not contracts:
        if non_converged and ok == non_converged:
            parts.append("观测到未收敛（已记录）" if zh else "Non-convergence recorded")
        elif non_converged:
            parts.append(f"{ok} 项完成（{non_converged} 项未收敛）" if zh else f"{ok} completed ({non_converged} non-converged)")
        elif aligned and points:
            parts.append(f"对齐 {points} 点" if zh else f"{points} points aligned")
        elif points and ok == 1:
            parts.append(f"{points} 点就绪" if zh else f"{points} points ready")
        elif points and ok > 1:
            parts.append(f"{ok} 项就绪（{points} 点）" if zh else f"{ok} ready ({points} points)")
        elif items and ok == 1 and not partial and not failed:
            parts.append(f"返回 {items} 项" if zh else f"{items} items returned")
        elif items:
            parts.append(f"{ok} 项完成（{items} 项）" if zh else f"{ok} completed ({items} items)")
        elif ok > 1 or partial or failed:
            parts.append(f"{ok} 项完成" if zh else f"{ok} completed")
        else:
            parts.append("已完成" if zh else "Completed")

    if partial:
        parts.append(f"{partial} 项部分就绪" if (ok or failed or partial > 1) else "部分就绪"
                     if zh else f"{partial} partial")
    if failed:
        if zh:
            parts.append(f"{failed} 项受限待调整" if (ok or partial or failed > 1) else "受限待调整")
        else:
            parts.append(f"{failed} limited" if (ok or partial or failed > 1) else "Limited")

    if not parts:
        return "已完成" if zh else "Completed"
    return " · ".join(parts)


def audit_ste_text(text: str) -> dict[str, Any]:
    """Read-only diagnostic check against controlled vocabulary rules (never blocks)."""
    vocab = load_vocabulary()
    hits = [
        pattern
        for pattern in vocab.get("forbidden_patterns", ())
        if isinstance(pattern, str) and pattern and pattern in text
    ]
    sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    long_sentences = [s for s in sentences if len(s) > 90]
    return {
        "jargon_hits": hits,
        "sentence_count": len(sentences),
        "long_sentence_count": len(long_sentences),
        "compliant": not hits and not long_sentences,
    }
