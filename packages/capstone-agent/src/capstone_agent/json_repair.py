"""Deterministic runtime JSON structural error detector and repairer.

Pure-Python, zero-dependency, zero-LLM repair pipeline for structured model
outputs (e.g. ``capstone-answer-view/1`` and ``formal-and-core/1`` envelopes).
Every repair is recorded as an explicit machine-readable code so runtime
diagnostics can audit structural defects without degrading user delivery.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import re
from typing import Any

_CODE_FENCE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$", re.IGNORECASE)
_ANSWER_ENVELOPE = re.compile(r"^<capstone-answer>\s*([\s\S]*?)\s*</capstone-answer>$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class JsonRepairResult:
    data: dict[str, Any]
    repaired: bool
    repairs: tuple[str, ...]
    appendix: str


def _unwrap_envelope(raw: str) -> tuple[str, list[str]]:
    repairs: list[str] = []
    candidate = raw.strip()
    env = _ANSWER_ENVELOPE.fullmatch(candidate)
    if env is not None:
        candidate = env.group(1).strip()
        repairs.append("envelope_unwrapped")
    fenced = _CODE_FENCE.fullmatch(candidate)
    if fenced is not None:
        candidate = fenced.group(1).strip()
        repairs.append("code_fence_stripped")
    return candidate, repairs


def _try_raw_decode(text: str) -> tuple[dict[str, Any] | None, int]:
    from .answer_presentation import unique_fields

    try:
        decoded, end_idx = json.JSONDecoder(object_pairs_hook=unique_fields).raw_decode(text)
    except json.JSONDecodeError:
        return None, 0
    if not isinstance(decoded, dict):
        return None, 0
    _check_depth(decoded)
    return decoded, end_idx


# A valid answer table needs four containers. Allow room for misnesting
# without making acceptance depend on the host interpreter's recursion limit.
_MAX_VIEW_DEPTH = 16


def _check_depth(value: Any, depth: int = 0) -> None:
    if not isinstance(value, (dict, list)):
        return
    if depth >= _MAX_VIEW_DEPTH:
        raise ValueError("answer nesting exceeds view limit")
    for item in value.values() if isinstance(value, dict) else value:
        _check_depth(item, depth + 1)


def _next_non_ws(text: str, pos: int) -> tuple[str, int]:
    n = len(text)
    while pos < n and text[pos] in " \t\r\n":
        pos += 1
    return (text[pos], pos) if pos < n else ("", n)


def _normalize_chars_and_quotes(text: str, repairs: list[str]) -> tuple[str, str]:
    """Escape raw newlines/tabs inside strings, normalize fullwidth punctuation outside strings,
    and escape unescaped inner double quotes inside string values.
    Return the original suffix separately. Repair can change character offsets.
    """
    out: list[str] = []
    in_str = False
    esc = False
    is_key_string = False
    expecting_key = False
    stack: list[str] = []
    did_ctrl = False
    did_smart = False
    did_inner_quote = False
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if in_str:
            if esc:
                out.append(ch)
                esc = False
                i += 1
                continue
            if ch == "\\":
                out.append(ch)
                esc = True
                i += 1
                continue
            if ch == "\n":
                out.append("\\n")
                did_ctrl = True
                i += 1
                continue
            if ch == "\r":
                out.append("\\r")
                did_ctrl = True
                i += 1
                continue
            if ch == "\t":
                out.append("\\t")
                did_ctrl = True
                i += 1
                continue
            if ch == '"':
                nxt, nxt_pos = _next_non_ws(text, i + 1)
                valid_close = False
                if is_key_string:
                    valid_close = nxt in {":", "："}
                else:
                    if nxt in {",", "，", "}", "]", ""}:
                        valid_close = True
                    elif nxt in {":", "："} and stack and stack[-1] == "}":
                        # Closing a key whose preceding comma was omitted.
                        valid_close = True
                    elif nxt == '"' and stack and stack[-1] == "}":
                        # Missing comma before next object key: "val" "next_key":
                        valid_close = bool(re.match(r'"[^"\\\r\n]{1,64}"\s*[:：]', text[nxt_pos:]))
                    elif nxt == "\n":
                        valid_close = True
                if not valid_close and nxt in {"{", "["}:
                    valid_close = False
                if not valid_close and nxt == "" and nxt_pos == n:
                    valid_close = True
                if valid_close:
                    out.append('"')
                    in_str = False
                    is_key_string = False
                else:
                    out.append('\\"')
                    did_inner_quote = True
                i += 1
                continue
            out.append(ch)
            i += 1
            continue

        # Outside string
        if ch in {"{", "["} and len(stack) >= _MAX_VIEW_DEPTH:
            raise ValueError("answer nesting exceeds view limit")
        if ch in {"“", "”"}:
            out.append('"')
            did_smart = True
            in_str = True
            is_key_string = expecting_key
            i += 1
            continue
        if ch == '"':
            out.append('"')
            in_str = True
            is_key_string = expecting_key
            i += 1
            continue
        if ch == "：":
            out.append(":")
            did_smart = True
            expecting_key = False
            i += 1
            continue
        if ch == "，":
            out.append(",")
            did_smart = True
            expecting_key = bool(stack and stack[-1] == "}")
            i += 1
            continue
        if ch == "{":
            stack.append("}")
            expecting_key = True
            out.append(ch)
            i += 1
            continue
        if ch == "[":
            stack.append("]")
            expecting_key = False
            out.append(ch)
            i += 1
            continue
        if ch in {"}", "]"}:
            out.append(ch)
            i += 1
            if stack and stack[-1] == ch:
                stack.pop()
                if not stack:
                    break
            expecting_key = False
            continue
        if ch == ":":
            expecting_key = False
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            expecting_key = bool(stack and stack[-1] == "}")
            out.append(ch)
            i += 1
            continue
        out.append(ch)
        i += 1

    if did_ctrl:
        repairs.append("control_chars_escaped")
    if did_smart:
        repairs.append("smart_punctuation_normalized")
    if did_inner_quote:
        repairs.append("unescaped_inner_quote_fixed")
    return "".join(out), text[i:].strip()


def _fix_commas(text: str, repairs: list[str]) -> str:
    """Remove trailing commas before }/] and insert missing commas between adjacent values."""
    # First pass: strip trailing commas outside strings.
    out: list[str] = []
    in_str = False
    esc = False
    did_trailing = False
    did_missing = False
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            nxt, _ = _next_non_ws(text, i + 1)
            if nxt in {"}", "]", ""}:
                did_trailing = True
                i += 1
                continue
        out.append(ch)
        i += 1

    cleaned = "".join(out)

    # Second pass: insert missing commas between adjacent value tokens outside strings
    # (e.g. `}{`, `][`, `] "key":`, `"a" "b"`, `123 "key":`, `true "key":`).
    out2: list[str] = []
    in_str = False
    esc = False
    last_token = ""  # 'value_end' | 'key_or_value' | 'other'
    i = 0
    m = len(cleaned)
    while i < m:
        ch = cleaned[i]
        if in_str:
            out2.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                last_token = "str_end"
            i += 1
            continue
        if ch in " \t\r\n":
            out2.append(ch)
            i += 1
            continue
        if ch in {'"', "{", "["}:
            if last_token in {"}", "]", "str_end", "prim_end"}:
                # Only insert comma if NOT followed by ':' when previous was a key;
                # a key is always followed by ':' directly, never by another value starter.
                out2.append(",")
                did_missing = True
            out2.append(ch)
            if ch == '"':
                in_str = True
                last_token = ""
            else:
                last_token = "open"
            i += 1
            continue
        if ch in {"}", "]"}:
            out2.append(ch)
            last_token = ch
            i += 1
            continue
        if ch in {":", ","}:
            out2.append(ch)
            last_token = ch
            i += 1
            continue
        # Primitive literal (number / true / false / null)
        j = i
        while j < m and cleaned[j] not in ' \t\r\n,{}[]:"':
            j += 1
        token = cleaned[i:j]
        if last_token in {"}", "]", "str_end", "prim_end"}:
            out2.append(",")
            did_missing = True
        out2.append(token)
        last_token = "prim_end"
        i = j

    if did_trailing:
        repairs.append("trailing_comma_removed")
    if did_missing:
        repairs.append("missing_comma_inserted")
    return "".join(out2)


def _balance_containers(text: str, repairs: list[str]) -> str:
    """Deterministically repair mismatched closers, unclosed strings, and missing trailing }/]."""
    out: list[str] = []
    stack: list[str] = []
    in_str = False
    esc = False
    did_mismatch = False
    did_stray = False

    for ch in text:
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
        elif ch == "{":
            stack.append("}")
            out.append(ch)
        elif ch == "[":
            stack.append("]")
            out.append(ch)
        elif ch in {"}", "]"}:
            if stack and stack[-1] == ch:
                stack.pop()
                out.append(ch)
            elif ch in stack:
                # Missing intermediate closer(s), e.g. [1, 2} -> [1, 2]}
                while stack and stack[-1] != ch:
                    out.append(stack.pop())
                    did_mismatch = True
                if stack and stack[-1] == ch:
                    stack.pop()
                    out.append(ch)
            else:
                # Stray extra closer outside any matching opener
                did_stray = True
        else:
            out.append(ch)

    repaired = "".join(out)
    if in_str:
        if esc:
            repaired = repaired[:-1]
        repaired += '"'
        repairs.append("unclosed_string_closed")

    # Strip trailing incomplete key/colon/comma before closing remaining open containers.
    trimmed = re.sub(r'(?:,\s*"[^"\\]*"\s*:?\s*|[,:\s]+)$', "", repaired)
    if trimmed != repaired and stack:
        repaired = trimmed
        repairs.append("dangling_delimiter_trimmed")

    if stack:
        repaired += "".join(reversed(stack))
        repairs.append("unclosed_containers_closed")
    if did_mismatch:
        repairs.append("mismatched_closer_fixed")
    if did_stray:
        repairs.append("stray_closer_dropped")
    return repaired


def _hoist_misnested_sections(
    decoded: dict[str, Any],
    *,
    expected_schema: str | None,
    container_owned_keys: Mapping[str, frozenset[str]] | None,
    hoistable_top_keys: frozenset[str] | None,
    repairs: list[str],
) -> dict[str, Any]:
    if not container_owned_keys or not hoistable_top_keys:
        return decoded
    if expected_schema is not None and decoded.get("schema") != expected_schema:
        return decoded
    result = dict(decoded)
    hoisted_any = False
    for _ in range(3):
        moved = False
        for container_key, owned in container_owned_keys.items():
            sub = result.get(container_key)
            if not isinstance(sub, dict):
                continue
            stray = [k for k in list(sub.keys()) if k not in owned and k in hoistable_top_keys]
            if not stray:
                continue
            cleaned_sub = dict(sub)
            for k in stray:
                val = cleaned_sub.pop(k)
                if k in result:
                    raise ValueError("conflicting misnested answer sections")
                result[k] = val
                moved = True
                hoisted_any = True
            result[container_key] = cleaned_sub
        if not moved:
            break
    if hoisted_any:
        repairs.append("misnested_sibling_hoisted")
    return result


def detect_and_repair_json_object(
    raw: str,
    *,
    expected_schema: str | None = None,
    container_owned_keys: Mapping[str, frozenset[str]] | None = None,
    hoistable_top_keys: frozenset[str] | None = None,
) -> JsonRepairResult | None:
    """Detect structural JSON errors and apply deterministic local Python repairs.

    Returns ``None`` when ``raw`` is not a JSON object (e.g. normal prose) or
    cannot be deterministically recovered into a valid JSON object.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    candidate, envelope_repairs = _unwrap_envelope(raw)
    if not candidate.startswith("{"):
        if expected_schema and expected_schema in candidate:
            start_idx = candidate.find("{")
            if start_idx > 0:
                candidate = candidate[start_idx:]
                envelope_repairs.append("leading_prose_trimmed")
            else:
                return None
        else:
            return None

    repairs = list(envelope_repairs)
    try:
        decoded, end_idx = _try_raw_decode(candidate)
        if decoded is not None:
            appendix = candidate[end_idx:].strip()
        else:
            body, appendix = _normalize_chars_and_quotes(candidate, repairs)
            decoded, end_idx = _try_raw_decode(body)
            if decoded is None:
                body = _fix_commas(body, repairs)
                decoded, end_idx = _try_raw_decode(body)
            if decoded is None:
                body = _balance_containers(body, repairs)
                decoded, end_idx = _try_raw_decode(body)
            if decoded is None or body[end_idx:].strip():
                return None
        hoisted = _hoist_misnested_sections(
            decoded,
            expected_schema=expected_schema,
            container_owned_keys=container_owned_keys,
            hoistable_top_keys=hoistable_top_keys,
            repairs=repairs,
        )
    except (ValueError, RecursionError):
        # Never repair ambiguity (duplicate keys, conflicting sections) or
        # decoder resource limits by silently choosing a partial delivery.
        return None
    return JsonRepairResult(
        data=hoisted,
        repaired=any(r not in {"envelope_unwrapped", "code_fence_stripped"} for r in repairs),
        repairs=tuple(dict.fromkeys(repairs)),
        appendix=appendix,
    )
