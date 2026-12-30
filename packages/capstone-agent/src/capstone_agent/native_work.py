"""Private host side of the state-driven native turn.

The SDK can propose edits and ask for dispatch. Only the owning host can bind
instruction text, task identity, tool receipts, provider IDs and delivery.
"""

from collections.abc import Callable
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, NamedTuple

from capability_agent.runtime import work_acceptance, work_reference
from capability_agent.runtime.work_graph import Grant, InvalidPlan, digest, identifier, require, text
from capability_agent.runtime.work_journal import PLANNING, WorkJournal
from capability_agent.runtime.work_runtime import (
    Access, Work, blocked_selections, delivery_limits, direct_guards, handoff_view, recovery_view,
)

from .answer_presentation import CLOSE, OPEN, AnswerPresentationError, public_answer
from .native_model_request_pool import MODEL_REQUEST_POOL_POLICY
from .data_gateway_relay import work_query_label
from .native_tool_composition import COMPOSITION_POLICY
from .general_pi_storage import request_hash
from .reader_update import ReaderUpdates, clean_label
from .ste_vocabulary import first_sentence
from .native_materials import (CHOICE_POLICY, DISCOVERY, MATERIAL_POLICY, MEASUREMENTS, RANGE, SERIES, SHOW,
                               DRAFT_POLICY, STAGED_POLICIES, NativeMaterials, ScopeCandidate,
                               bind_reference, current_citation,
                               material_limits, passive_revision, pending_scope,
                               prior_calculations, program_inputs, reference_actions, relink_calculation, result_ref,
                               replacement_scope, resume_binding, resume_scope, revalidate_calculation,
                               series_fingerprint, series_receipt, unresolved_scope,
                               verify_predecessor)
from .native_series_report import (POLICY as REPORT_POLICY, REPORT_POLICIES, TIMEOUT_POLICIES, bind_report, check_draft,
                                   assessment_view, measurement_assessment, measurement_fields,
                                   check_projected_draft, draft_route, measurement_reply, output_notice, timeout_report,
                                   RECOVERY_POLICY, recovery_notice, verify_report)
from .work_selection import parameter_edit, plan_references, selected_report, series_action, series_reference

SCHEMA = "capstone-native-work/2"
_SELECTIONS = {
    "agent_tool_search": {},
    "agent_resource_open": {"max_retries": 1},
    RANGE: {"max_retries": 1},
    SERIES: {},
    SHOW: {},
    "agent_runtime_tools": {"until": "agent_tool_load"},
    "agent_tool_load": {"until": "agent_tool_load"},
}
INSPECT = "agent_observation_read"
INSPECT_VERSION = digest([SCHEMA, INSPECT, "issued-fields/1"])
ALIGNMENT_POLICY = (
    "Work with the user to resolve intent. Keep the original terms. Verify likely spelling variants "
    "against definitions, object identity, units and source coverage. Continue autonomously when the "
    "evidence supports one interpretation. Ask via agent_align_checkpoint only for a consequential "
    "choice that needs the user, with grounded alternatives. Recommend only with a verified basis. A spelling difference "
    "or missing source alone needs no checkpoint. Report unavailable data and continue independent work. "
    "Workspace hints are advisory. Verify current facts through the admitted source."
)


def _resource_grants(config, allowed):
    resources = {r["resource_id"]: r for r in config.get("resourceReferences", ())}
    if not resources or not config.get("resourceReferencePath"):
        return {}
    historical = {r["resource_id"] for r in config.get("resourceOrigins", ())}

    def valid_range(args):
        resource = resources.get(args["resource_id"]) if isinstance(args.get("resource_id"), str) else None
        return bool(resource and args["resource_id"] not in historical
                    and set(args) == {"resource_id", "offset", "length"}
                    and type(args["offset"]) is int and args["offset"] >= 0
                    and type(args["length"]) is int and 0 < args["length"] <= config["resourceReadBytes"]
                    and args["offset"] + args["length"] <= resource["size_bytes"])

    result = {}
    if "agent_resource_open" in allowed:
        result["agent_resource_open"] = Grant(digest(resources), (),
            lambda args: set(args) == {"resource_id"} and isinstance(args["resource_id"], str)
            and args["resource_id"] in resources, reusable=True)
    if ("agent_resource_read" in allowed and config.get("resourceReadBytes")
            and resources.keys() - historical):
        result["agent_resource_read"] = Grant(digest([resources, sorted(historical)]), (), valid_range, reusable=True)
    return result


def _compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _is_metadata_delivery(value: str) -> bool:
    stripped = value.strip()
    if not stripped.startswith(("{", "[")):
        return False
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return False
    if isinstance(parsed, dict):
        if isinstance(parsed.get("answer"), str) and parsed["answer"].strip():
            return False
        if parsed.get("schema") == "capstone-answer-view/1" and isinstance(parsed.get("verdict"), str) and parsed["verdict"].strip():
            return False
        meta_keys = {
            "basis", "findings", "refs", "changes", "decision", "addresses", "questions",
            "deliver", "reader", "resolves", "answers", "status", "id", "limits",
            "outcome", "references",
        }
        return not parsed or set(parsed) <= meta_keys
    if isinstance(parsed, list):
        return not parsed or all(isinstance(x, str) and len(x) <= 64 and " " not in x for x in parsed)
    return False


def _is_simulated_tool_transcript(answer: str) -> bool:
    """Reject plain-text pseudo-tool-call transcripts that mimic tool execution without running a tool."""
    if not isinstance(answer, str) or not answer.strip():
        return False
    return bool(
        re.search(r"(?m)^\s*TOOL\s*\(\s*[a-zA-Z_][a-zA-Z0-9_]*\s*,\s*parameters\s*:", answer)
        or re.search(r'"work_node"\s*:\s*"t\d+_\d+"\s*,\s*"status"\s*:', answer)
        or re.search(r"(?m)^\s*<tool_call>\b", answer)
    )


def _presentation_admitted(answer: str, answer_format: str | None) -> bool:
    """Use the same decoder as execution, recovery and the public ledger."""
    from .answer_layout import decide_reader
    from .reader_admission import reader_text

    if _is_simulated_tool_transcript(answer):
        return False
    if answer_format != "formal-and-core/1":
        return reader_text(answer)
    decision = decide_reader(answer, core=True, sealed=False, correctable=True)
    return (decision.action == "publish" and decision.bundle is not None
            and not _is_simulated_tool_transcript(decision.bundle.answer))


def _presentation_rejection_diagnostic(answer: str, answer_format: str | None) -> str:
    from .reader_admission import shape
    if _is_simulated_tool_transcript(answer):
        return (
            "Answer rejected by presentation gate: simulated tool-call transcript detected in text "
            "(e.g. TOOL(...) or raw work_node observation echo). Invoke the actual tool call directly, "
            "or return only the final reader-facing answer."
        )
    kind = shape(answer)
    if kind == "internal":
        return (
            "Answer rejected by presentation gate: it contains reserved protocol markers or "
            "JSON keys (such as metrics, summary, findings, verdict, answer, decision) inside "
            "a Markdown code block or unwrapped JSON. Do NOT re-run completed computations or "
            "rewrite saved files; reformat as clean Markdown prose/tables without reserved "
            "protocol JSON blocks, or return a valid capstone-answer-view/1 object."
        )
    if kind == "invalid":
        return (
            "Answer rejected by presentation gate: malformed JSON, unclosed fence, or invalid control "
            "characters detected. Do NOT re-run completed computations or rewrite saved files; "
            "fix the formatting and resubmit a clean reader-facing answer."
        )
    if answer_format == "formal-and-core/1":
        return (
            "Answer rejected by presentation gate: output must be clean reader-facing Markdown or a "
            "valid capstone-answer-view/1 JSON object. Do NOT re-run completed computations or "
            "rewrite saved files; resend only the clean reader-facing answer."
        )
    return (
        "Answer rejected by presentation gate: provide a clean reader-facing answer. "
        "Do NOT re-run completed computations or rewrite saved files."
    )


def _enforce_commit_gate(state, answer: str, answer_format: str | None, *, check_metadata: bool = True) -> None:
    """Enforce the Lean-verified COMMIT_GATE so no draft commits unless downstream admits it."""
    from .reader_policy import COMMIT_GATE
    has_body = bool(answer.strip())
    has_tag = "<capstone-" in answer or "</capstone-" in answer
    is_meta = _is_metadata_delivery(answer) if check_metadata else False
    admitted = _presentation_admitted(answer, answer_format) if (has_body and not has_tag and not is_meta) else False
    draft_error: str | None = None
    draft_ok = True
    try:
        check_draft(state, answer)
    except InvalidPlan as error:
        draft_ok = False
        draft_error = str(error)
    if COMMIT_GATE[has_body, has_tag, is_meta, admitted, draft_ok] == "accept":
        return
    if not has_body:
        raise InvalidPlan("Give one complete answer")
    if has_tag:
        raise InvalidPlan(
            "Answer rejected: control tags (<capstone-work> or <capstone-answer>) appeared inside the answer body. "
            "Do NOT re-run completed computations or rewrite saved files; resend ONLY the clean reader-facing answer "
            "wrapped once in <capstone-answer>...</capstone-answer> without <capstone-work> or nested tags inside the answer."
        )
    if is_meta:
        raise InvalidPlan(
            'deliver must contain the reader-facing answer text in the user language, '
            'not JSON metadata such as {"basis": [...]}; put node ids in basis or findings. '
            'Do NOT re-run completed computations or rewrite saved files; resend only the clean answer.'
        )
    if not draft_ok and draft_error:
        raise InvalidPlan(draft_error)
    raise InvalidPlan(_presentation_rejection_diagnostic(answer, answer_format))


def final_record(message):
    """Only a separate declaration before a unique, complete answer can add findings."""
    from .answer_presentation import AnswerPresentationError
    body = message.strip()
    if not body.startswith("<capstone-work>"):
        return None
    prefix, marker, rest = body.partition("<capstone-answer>")
    if not marker:
        raise AnswerPresentationError("missing_delivery_after_work_record")
    line = prefix.strip()
    if (len(line) > 4800 or "\n" in line or "\r" in line or not line.endswith("</capstone-work>")
            or "<capstone-answer>" in rest or not rest.endswith("</capstone-answer>")
            or rest.count("</capstone-answer>") != 1):
        return {}
    raw = line.removeprefix("<capstone-work>").removesuffix("</capstone-work>")
    if "<capstone-" in raw or "</capstone-" in raw:
        return {}

    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Ambiguous work record")
        return obj

    try:
        value = json.loads(raw, object_pairs_hook=unique)
        digest(value)  # Reject malformed Unicode and non-finite numbers before entering the journal.
        return value if isinstance(value, dict) else {}
    except (ValueError, RecursionError):
        return {}


def _sample(value, size):
    """A labelled search excerpt, never an argument or a finding."""
    raw = _compact(value)
    return raw if len(raw) <= size else raw[:size] + "…"


def _pointer(key):
    return "/" + key.replace("~", "~0").replace("/", "~1")


def _locators(source):
    """Index original arrays, not preview lengths, estimates or source-wide totals."""
    base = "/data" if "data" in source else ""
    data = source.get("data", source)
    arrays, fields, page, limits = {}, {}, {}, {}
    partial = False
    parents = [(base, data)] + ([("", source)] if base else [])
    for prefix, obj in parents:
        if isinstance(obj, list):
            arrays[prefix] = len(obj)
        if not isinstance(obj, dict):
            continue
        keys = []
        for i, (key, value) in enumerate(obj.items()):
            if i >= 64:
                partial = True
                break
            if not 0 < len(key) <= 96 or not key.isprintable():
                partial = True
                continue
            if len(keys) < 24:
                keys.append(key)
            else:
                partial = True
            if isinstance(value, list):
                arrays[prefix + _pointer(key)] = len(value)
            # Preserve declared boundaries, including the exact scope of
            # the flag. Never infer missing data from a negative flag.
            if (type(value) is bool and (
                    not value and (key in ("complete", "verified") or key.endswith(("_complete", "_verified")))
                    or value and (key in ("has_more", "truncated") or key.endswith("_truncated")))):
                path = prefix + _pointer(key)
                if len(limits) < 8 and len(_compact({**limits, path: value}).encode()) <= 640:
                    limits[path] = value
                else:
                    partial = True
            if (prefix == base and (key in ("complete", "has_more") and type(value) is bool
                    or key == "next_offset" and (value is None or type(value) is int and 0 <= value < 2**53))):
                page[key] = value
        fields[prefix] = keys
    # Only recognize presentation wrappers when no identically named field
    # exists at the actual root. Never guess business names or missing fields.
    prefixes = [p for p in ("/summary/result", "/result", "/structuredContent")
                if p.split("/")[1] not in source]
    return {**({"returned_items": arrays} if arrays else {}),
            **({"fields_at": fields} if fields else {}), **({"page": page} if page else {}),
            **({"source_limits": limits} if limits else {}),
            "view_prefixes": prefixes, **({"index_partial": True} if partial else {})}


_NOISE_DATA_KEYS = frozenset({
    "catalog_changed_shards",
    "excluded_unfresh_shards",
    "maximum_objects",
    "maximum_points_per_source_shard",
    "metric_defaults_version",
    "background_workers",
    "recent_attempts",
    "attempts_truncated",
})


def _denoise_gateway_value(value):
    """Strip static/transport telemetry from model-facing gateway previews."""
    if not isinstance(value, dict):
        return value
    cleaned = dict(value)
    if isinstance(cleaned.get("provenance"), dict):
        prov = {k: v for k, v in cleaned["provenance"].items() if k != "service_bus_calls"}
        cleaned["provenance"] = prov
    if isinstance(cleaned.get("data"), dict):
        raw_data = cleaned["data"]
        next_data = {k: v for k, v in raw_data.items() if k not in _NOISE_DATA_KEYS}
        if isinstance(raw_data.get("recent_attempts"), list):
            next_data["recent_attempts_count"] = len(raw_data["recent_attempts"])
        cleaned["data"] = next_data
    if isinstance(cleaned.get("structuredContent"), dict):
        cleaned["structuredContent"] = _denoise_gateway_value(cleaned["structuredContent"])
    if isinstance(cleaned.get("content"), list):
        parts = []
        for part in cleaned["content"]:
            if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                stripped = part["text"].lstrip()
                if stripped.startswith("{"):
                    try:
                        inner = json.loads(part["text"])
                    except ValueError:
                        inner = None
                    if isinstance(inner, dict):
                        part = {**part, "text": _compact(_denoise_gateway_value(inner))}
            parts.append(part)
        cleaned["content"] = parts
    if isinstance(cleaned.get("preview"), dict):
        cleaned["preview"] = _denoise_gateway_value(cleaned["preview"])
    if isinstance(cleaned.get("result"), dict):
        cleaned["result"] = _denoise_gateway_value(cleaned["result"])
    return cleaned


def _shared_catalog_prefixes(config) -> frozenset[str]:
    """Detect repeated environment/source lead sentences shared across catalog tools without hardcoding names."""
    tools = (config.get("dataGateway", {}).get("catalog", {}).get("tools") or {})
    if not isinstance(tools, dict) or len(tools) < 3:
        return frozenset()
    counts: dict[str, int] = {}
    for spec in tools.values():
        if not isinstance(spec, dict):
            continue
        meta = spec.get("_meta")
        cap = meta.get("data-gateway/capability") if isinstance(meta, dict) else None
        sem = cap.get("semantics") if isinstance(cap, dict) else None
        purpose = (sem.get("purpose") if isinstance(sem, dict) else None) or spec.get("description")
        lead = first_sentence(purpose) if isinstance(purpose, str) else ""
        if lead:
            counts[lead] = counts.get(lead, 0) + 1
    return frozenset(lead for lead, count in counts.items() if count >= 3)


def _domain_tool_outline(result) -> dict[str, Any] | None:
    """Extract a compact, bounded outline from a domain-tool JSON receipt so work_view keeps handles even when summary folds."""
    parts = _result_text(result) if isinstance(result, dict) else []
    if not parts:
        return None
    raw = "\n".join(parts)
    if len(raw) > 512 * 1024:
        return None
    parsed: dict[str, Any] | None = None
    for candidate in (raw, *parts):
        stripped = candidate.strip()
        if not stripped.startswith("{"):
            continue
        try:
            obj = json.loads(stripped)
        except ValueError:
            continue
        if isinstance(obj, dict):
            parsed = obj
            break
    if not isinstance(parsed, dict):
        return None
    outline: dict[str, Any] = {}
    scalar_keys = (
        "context_ref", "revision_ref", "model_id", "model", "operation",
        "status", "converged", "algorithm", "result_ref", "evidence_ref",
        "pandapower_version", "bus_count", "line_count",
    )
    containers = (
        parsed,
        parsed.get("data"),
        parsed.get("result"),
        parsed.get("summary"),
        parsed.get("metrics"),
    )
    for container in containers:
        if not isinstance(container, dict):
            continue
        for key in scalar_keys:
            if key in outline or key not in container:
                continue
            val = container[key]
            if isinstance(val, bool):
                outline[key] = val
            elif isinstance(val, int) and -10**9 <= val <= 10**9:
                outline[key] = val
            elif isinstance(val, str) and 0 < len(val) <= 160:
                outline[key] = val
    returned_items = {
        k: len(v) for k, v in parsed.items()
        if isinstance(k, str) and isinstance(v, list) and len(v) > 0
    }
    if returned_items:
        outline["returned_items"] = dict(list(returned_items.items())[:8])
    outline["keys"] = [k for k in list(parsed.keys())[:16] if isinstance(k, str)]
    return outline if len(_compact(outline).encode()) <= 1600 else {"keys": outline["keys"][:12]}


def _is_non_converged_observation(
    name: str,
    domain_names: set[str] | frozenset[str],
    result: Any,
    outline: dict[str, Any] | None,
) -> bool:
    """Detect domain solver non-convergence (a valid engineering finding, not a tool/task failure)."""
    if isinstance(outline, dict) and outline.get("converged") is False:
        return True
    if name not in domain_names:
        return False
    parts = _result_text(result) if isinstance(result, dict) else []
    blob = " ".join(parts).lower()
    return (
        "powerflow_non_converged" in blob
        or "opf_non_converged" in blob
        or "non_converged" in blob
        or "did not converge" in blob
    )


def _tool_progress_label(config, name, *, shared_prefixes=(), zh: bool = True):
    """Derive a generic ASD-STE100 action label purely from the host-published tool catalogs."""
    builtin = {
        "agent_tool_load": ("激活工具契约", "Activate tool contracts"),
        INSPECT: ("核验已保存观测字段", "Verify saved observation fields"),
        "agent_tool_search": ("检索可用工具目录", "Search tool catalog"),
        "agent_align_checkpoint": ("等待确认执行方向", "Wait for confirmation"),
        "agent_gateway_guide": ("读取数据源操作规范", "Read source guide"),
        "bash": ("运行工作区计算脚本", "Run workspace script"),
        "write": ("写入工作区脚本文件", "Write workspace file"),
        "edit": ("更新工作区脚本文件", "Update workspace file"),
    }
    if name in builtin:
        return builtin[name][0 if zh else 1]
    for section in ("dataGateway", "domainTools"):
        tools = (config.get(section, {}).get("catalog", {}).get("tools") or {})
        spec = tools.get(name) if isinstance(tools, dict) else None
        if isinstance(spec, dict):
            meta = spec.get("_meta")
            cap = meta.get("data-gateway/capability") if isinstance(meta, dict) else None
            sem = cap.get("semantics") if isinstance(cap, dict) else None
            purpose = (sem.get("purpose") if isinstance(sem, dict) else None) or spec.get("description")
            cleaned = clean_label(purpose, shared_prefixes=shared_prefixes, zh=zh)
            if cleaned and (not zh or not re.search(r'[a-zA-Z]{4,}|_', cleaned)):
                return cleaned
    return None


def _step_action_label(config, tools, decision_text, *, shared_prefixes=(), zh: bool = True,
                       scopes=(), instruction=''):
    """Prefer a validated concise step decision; fall back deterministically to catalog action labels."""
    if isinstance(decision_text, str):
        cleaned = clean_label(decision_text, zh=zh)
        if cleaned and (not zh or not re.search(r'[a-zA-Z]{4,}|_', cleaned)):
            return cleaned
    if zh:
        kinds = {'metrics': '指标', 'fields': '字段', 'tables': '表', 'object_types': '对象类型'}
        for scope in scopes:
            if not isinstance(scope, dict) or not isinstance(scope.get('kind'), str):
                continue
            label = kinds.get(scope['kind'])
            queries = scope.get('queries')
            if not label or not isinstance(queries, list) or len(queries) > 32:
                continue
            # Expose only short spans of the user's own instruction, never free-form tool inputs.
            terms = list(dict.fromkeys(v for v in queries if isinstance(v, str)
                         and re.fullmatch(r'[\u3400-\u9fff]{2,12}', v) and v in instruction))[:2]
            detail = '、'.join(terms)
            if len(queries) > len(terms):
                detail += ('等共 ' if terms else '') + f'{len(queries)} 个检索词'
            title = f'检索{label}' + (f'（{detail}）' if detail else '')
            if 1 < len(tools) and len(title) <= 38:
                title += f'等 {len(tools)} 项操作'
            return title
        for field, action in (('job', '核对查询任务进度'), ('metric', '查询指定指标的量测数据')):
            if scopes and all(isinstance(s, dict) and s.get(field) is True for s in scopes):
                return action if len(tools) == 1 else f'{action}（{len(tools)} 项操作）'
    labels: list[str] = []
    for name in tools:
        label = _tool_progress_label(config, name, shared_prefixes=shared_prefixes, zh=zh)
        if label and label not in labels:
            labels.append(label)
    if not labels:
        return "执行状态核查" if zh else "Run state check"
    if len(labels) == 1:
        return labels[0]
    joined = ("、".join(labels[:2]) if zh else ", ".join(labels[:2]))
    return clean_label(joined, zh=zh) or labels[0]


def _extract_points_from_data(data: dict[str, Any]) -> tuple[int | None, bool]:
    aligned = bool(data.get("alignment"))
    for key in ("aligned_valid_count", "aligned_count", "valid_count", "point_count"):
        value = data.get(key)
        if type(value) is int and 1 <= value <= 10000000:
            return value, aligned or key in {"aligned_valid_count", "aligned_count"}
    results = data.get("results")
    candidates: list[int] = []
    entries = results.values() if isinstance(results, dict) else results if isinstance(results, list) else ()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for key in ("aligned_valid_count", "aligned_count", "valid_count", "point_count"):
            value = entry.get(key)
            if type(value) is int and 1 <= value <= 10000000:
                candidates.append(value)
                if key in {"aligned_valid_count", "aligned_count"}:
                    aligned = True
                break
    return (max(candidates), aligned) if candidates else (None, aligned)


def _observation_metrics(name, source, outline, result):
    """Extract bounded integer metrics from admitted tool receipts without exposing raw strings."""
    metrics: dict[str, Any] = {}
    if name == "agent_tool_load" and isinstance(result, dict):
        content = result.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            raw = content[0].get("text")
            if isinstance(raw, str) and len(raw) <= 32768:
                try:
                    parsed = json.loads(raw)
                except ValueError:
                    parsed = None
                if isinstance(parsed, dict):
                    res = parsed.get("name_resolutions") or parsed.get("activated") or parsed.get("tools")
                    if isinstance(res, list) and res:
                        metrics["contracts"] = len(res)
    if name == INSPECT:
        metrics["verified"] = 1
    if isinstance(source, dict) and isinstance(source.get("data"), dict):
        pts, aligned = _extract_points_from_data(source["data"])
        if pts:
            metrics["points"] = pts
            if aligned:
                metrics["aligned"] = True
    if isinstance(outline, dict) and isinstance(outline.get("returned_items"), dict):
        counts = [v for v in outline["returned_items"].values() if type(v) is int and 1 <= v <= 10000000]
        if counts:
            metrics["items"] = max(counts)
    return metrics


def _observation_items_count(source, outline):
    """Extract a bounded integer result size without exposing raw data strings."""
    metrics = _observation_metrics("", source, outline, None)
    return metrics.get("points") or metrics.get("items")


def _gateway_view(source, arguments, call_id, preview) -> tuple[str, dict[str, Any]]:
    """Preserve the task-issued read path, independent of the transport envelope."""
    body, hints = source, {}
    if preview:
        try:
            first = json.loads(preview[0])
            if isinstance(first, dict) and first.get("preview_truncated") is True and "full_result" in first:
                # The ledger resolves this call ID from the structured root.
                # The local filesystem path is neither needed nor a source ID.
                body = {k: v for k, v in first.items() if k not in {"full_result", "instruction"}}
            for part in preview[1:]:
                if not part.startswith("{"):
                    continue
                extra = json.loads(part)
                if extra.get("observation_ref") == call_id:
                    hints = {k: v for k, v in extra.items() if k not in {"instruction", "observation_ref", "base_pointer"}}
                    break
        except (ValueError, TypeError, AttributeError):
            pass  # A missing preview cannot overwrite the verified observation.
    denoised_source = _denoise_gateway_value(source)
    data = denoised_source.get("data", denoised_source)
    outline = {"observation_ref": call_id, "query_excerpt": _sample(work_query_label(arguments), 320),
               "result_excerpt": _sample(data, 260)}
    if denoised_source.get("gaps"):
        outline["gaps_excerpt"] = _sample(denoised_source["gaps"], 220)
    outline.update(_locators(denoised_source))
    from .turn_policy import navigation_state
    if decision := navigation_state(source):
        outline["navigation"] = {"decision": decision, "repeat_same_input": False,
            "pointer": "/provenance/navigation"}
    # Reserve space for the issued continuation and replay identity.
    for field in ("fields_at", "result_excerpt", "query_excerpt", "returned_items", "gaps_excerpt"):
        if len(_compact(outline).encode()) <= 3456:
            break
        outline.pop(field, None)
        outline["index_partial"] = True
    document = {"result": _denoise_gateway_value(body), "observation_ref": call_id}
    if hints:
        document["navigation"] = hints
    if len(_compact(document)) > 32768:
        compact_hints = {
            k: hints[k]
            for k in (
                "job_progress",
                "recoverable_job",
                "wide_table_route_hint",
                "empty_directory_hint",
                "partition_gap_ref",
            )
            if isinstance(hints, dict) and k in hints
        }
        document = {
            "truncated": True,
            **{k: v for k, v in outline.items() if k != "view_prefixes"},
            **({"navigation": compact_hints} if compact_hints else {}),
            "notice": "Read omitted fields from the saved observation.",
        }
    return _compact(document), outline


def _result_text(result):
    return [p["text"] for p in result.get("content", ()) if isinstance(p, dict)
            and p.get("type") == "text" and isinstance(p.get("text"), str)]


def _workspace_preview(result, parts: list[str], workspace: Path, *, failed: bool, tool: str
                       ) -> tuple[list[str], dict[str, Any] | None]:
    """Project private execution details. Leave the stored tool event and successful file contents intact."""
    details = result.get("details")
    info = details.get("diagnosis") if isinstance(details, dict) else None
    outline = None
    # The diagnosis adapter appends an instruction as a separate part.
    # Keep the status and remaining allowance, never select the next action here.
    if (failed and isinstance(info, dict) and info.get("status") in ("investigating", "exhausted")
            and type(info.get("remaining_probes")) is int and info["remaining_probes"] >= 0
            and parts and parts[-1] == info.get("reason")):
        outline = {"diagnosis": {"status": info["status"], "remaining_probes": info["remaining_probes"]}}
        parts = parts[:-1] or ["Workspace operation failed."]
    # Display workspace-relative paths only in command output and diagnostics.
    # Do not change a similarly named directory, original document or source.
    directory = re.escape(str(workspace.parent))
    location = re.compile(r"(?<![\w./-])" + directory + "(?:/" + re.escape(workspace.name) +
                          r""")?(?=$|[/\s'"`:,;()\[\]‘’“”])""")

    def relative(match):
        return "." if match[0] == str(workspace) else "[private task storage]"

    projected = [location.sub(relative, part) for part in parts]
    if failed and tool == "read" and len(projected) == 1:
        # Only interpret a complete, local file error. A shell exit or a
        # remote diagnostic cannot establish that a document is absent.
        match = re.fullmatch(r"(ENOENT|EACCES|EPERM): [^\n]+, (?:access|open|stat) '(\./[^'\n]+)'", projected[0])
        if match and ".." not in Path(match[2]).parts:
            missing = match[1] == "ENOENT"
            access = {"scope": "current_workspace", "status": "not_found" if missing else "denied"}
            outline = {**(outline or {}), "file_access": access}
            reason = "not found" if missing else "not accessible"
            projected = [f"File {reason} in the current workspace: {match[2]}"]
    return projected, outline


def _summary(result, call_id, preview=None):
    """Keep bounded source data. A clipped excerpt cannot imply complete coverage."""
    combined = "\n".join(preview or _result_text(result))
    if not combined.strip():
        return "No text returned. Check the original observation."
    if len(combined) <= 24000:
        return combined
    return json.dumps({"excerpt": combined[:12000], "truncated": True, "observation_ref": call_id,
                       "notice": "Partial preview only. Inspect the original before using omitted fields."},
                      ensure_ascii=False)[:32768]


def _page_boundary(selected):
    """Only the local reader's trimmed array page has a separable size limit."""
    if (not isinstance(selected, dict) or selected.get("complete") is not False
            or selected.get("budget_trimmed") is not True or not isinstance(selected.get("value"), list)
            or set(selected) - {"complete", "value", "total", "next_offset", "budget_trimmed", "resolved_pointer"}):
        return None
    total, end, count = selected.get("total"), selected.get("next_offset"), len(selected["value"])
    if type(total) is not int or type(end) is not int or not 0 < count <= end < total:
        return None
    return dict(complete=False, budget_trimmed=True, offset=end - count, returned=count,
                total=total, next_offset=end)


def _inspection(name, args):
    """Retain public selection fields only. Do not copy scripts or workspace paths."""
    keys = {
        "agent_observation_read": ("work_node", "observation_ref", "historical_call_id", "pointer", "pointers",
                                   "offset", "limit", "fields"),
        "agent_tool_load": ("names", "replace"),
        "agent_tool_search": ("query", "name", "toolset", "exact_contract", "offset"),
    }.get(name)
    if not keys or not isinstance(args, dict):
        return None
    selection = {k: args[k] for k in keys if k in args}
    if name == "agent_observation_read" and isinstance(args.get("reference"), dict):
        selection["call"] = args["reference"].get("call_id")
    return {"selection_excerpt": _sample(selection, 420),
            "relation": "inspection" if name == INSPECT else "capability"}


def _valid_selection(args):
    if not isinstance(args, dict) or args.keys() - {"observation_ref", "pointer", "pointers", "offset", "limit", "fields"}:
        return False
    if not isinstance(args.get("observation_ref"), str):
        return False
    if "pointers" in args and args.keys() & {"pointer", "offset", "limit", "fields"}:
        return False
    paths = args.get("pointers", [args.get("pointer", "")])
    if not (isinstance(paths, list) and 0 < len(paths) <= 16
            and all(isinstance(p, str) and len(p) <= 512 and (not p or p.startswith("/")) for p in paths)
            and len(set(paths)) == len(paths)):
        return False
    if "fields" in args:
        fields = args["fields"]
        if not (isinstance(fields, list) and 0 < len(fields) <= 16 and
                all(isinstance(k, str) and 0 < len(k) <= 128 for k in fields) and len(set(fields)) == len(fields)):
            return False
    return (type(args.get("offset", 0)) is int and 0 <= args.get("offset", 0) < 2**53
            and type(args.get("limit", 1)) is int and 0 < args.get("limit", 1) <= 2000)


def _continues_question(state, record, native, source, response, thread):
    """A reply can name a question, never choose the prior work or its owner."""
    from .alignment_memory import checked_alignment_response, checks_pending_choice

    previous = source["attempt_id"]
    result = state.get("result") or {}
    saved = record["result"]
    if (thread != source["thread_id"] or native.get("selected_task_source") != source
            or native.get("work_mode") != "aligned" or native.get("alignment_response") != response
            or state.get("status") != "done" or result.get("outcome") != "needs_input"
            or saved.get("status") != "completed" or saved.get("parent_attempt_id") != previous
            or saved.get("task_id") != state["binding"]["lease"] or saved.get("answer") != result.get("text")
            or not any(row["kind"] == "external" and row["status"] == "ok"
                       and row["tool"] == "agent_align_checkpoint" for row in state["nodes"].values())):
        return False
    # The application already bound the successful tool call before admitting
    # this response. Recheck the original question and labels against the
    # immutable local delivery as well. Never use a model-supplied parent.
    reply = checked_alignment_response(response)
    return checks_pending_choice({"alignment_response": reply}, previous, previous,
        {"alignment_checkpoint_id": reply["checkpoint_id"], "answer": result["text"]})


def _frozen_source(native, source, thread):
    """Match the application's immutable handoff to its admitted source pages."""
    pages = native.get("selected_task_records")
    if (not thread or thread == source["thread_id"] or native.get("work_mode") != "aligned"
            or native.get("selected_task_source") != source or not isinstance(pages, list) or not pages):
        return False
    for index, page in enumerate(pages):
        if (not isinstance(page, dict) or page.get("schema") != "capstone-selected-task-records/1"
                or page.get("historical_only") is not True or page.get("thread_id") != source["thread_id"]
                or page.get("attempt_id") != source["attempt_id"] or (index and "task_handoff" in page)):
            return False
    frozen = pages[0].get("task_handoff")
    if not isinstance(frozen, dict) or not isinstance(frozen.get("state"), dict):
        return False
    # Check the received identities without importing the application database
    # layer. Public versions do not substitute for the journal revision.
    identities = ["thread_id", "work_id", "revision_ref"]
    revisions = ["work_revision"]
    if "mission_id" in frozen or "mission_revision" in frozen:
        identities.append("mission_id")
        revisions.append("mission_revision")
    if (any(k not in frozen or not identifier(frozen[k]).islower() for k in identities)
            or any(type(frozen.get(k)) is not int or frozen[k] < 1 for k in revisions)):
        return False
    return (frozen["thread_id"] == source["thread_id"] and frozen["revision_ref"] == source["attempt_id"]
            and frozen["state"].get("revision_ref") == source["attempt_id"]
            and type(frozen.get("through_event_seq")) is int and frozen["through_event_seq"] >= 0)


def _session_source(native, source, current, thread):
    from .native_task_context import checked_session_work

    link = checked_session_work(native.get("session_work"), source)
    pages = native.get("selected_task_records")
    if (native.get("work_mode") != "aligned" or link["attempt_id"] != current
            or link["thread_id"] != thread or link["previous"] != source["attempt_id"]
            or native.get("selected_task_source") != source or not pages
            or not all(isinstance(page, dict) and page.get("historical_only") is True
                       and all(page.get(k) == v for k, v in source.items()) and "task_handoff" not in page
                       for page in pages)):
        return None
    return link


def _matches_session(link, prior, previous, record, state):
    from .native_task_context import checked_session_work

    saved = checked_session_work(prior.get("session_work"), prior.get("selected_task_source"))
    if (state["scope"].get("session_work") != digest(saved)
            or saved["attempt_id"] != previous or saved["goal_revision"] > link["goal_revision"]
            or any(saved[k] != link[k] for k in ("thread_id", "work_id", "research_id"))):
        return False
    result, request = record["result"], record["request"]
    if result.get("task_id") != request["task_id"] or result.get("parent_attempt_id") != previous:
        return False
    if state["status"] == "interrupted":
        # The terminal failure and the private exit marker must agree on the
        # original work. The link cannot execute or resume a prior ticket.
        # Separately check any pre-exit measurement before offering a reference.
        marker = state.get("interruption") or {}
        original = state["instructions"].get(request["task_id"]) or {}
        return (result.get("status") in ("failed", "cancelled")
                and result.get("answer") == "" and result.get("work_receipt") is None
                and marker.get("owner") == digest(state["binding"])
                and marker.get("through") == state["seq"] - 1
                and original.get("content") == digest([request["task_id"], request["instruction"]]))
    if result.get("status") != "completed" or not isinstance(result.get("answer"), str):
        return False
    expected = _bound_receipt(state, request["task_id"], request["managed_workspace"], previous,
                              request["instruction"], result["answer"], native=prior)
    return "applied" in expected and digest(result.get("work_receipt")) == digest(expected)


def _exit_products(state, terminal, *, same, allowed):
    """Do not infer permission from a model ticket or a tool event on its own."""
    fence = state.get("interruption") or {}
    failure = terminal.get("failure") or {}
    stopped = (terminal.get("status") == "failed" and failure.get("phase") == "execution"
               and isinstance(failure.get("code"), str))
    reason = fence.get("reason")
    system = stopped and (
        reason == "cancelled" and failure.get("code") == "native_execution_interrupted"
        or reason in {"failed", "timeout"} and (failure["code"].startswith("native_model_")
            or failure["code"] in {"native_task_deadline", "native_execution_error", "native_executor_process_ended"}))
    recovery = recovery_view(state)
    fenced = (state["status"] == "interrupted" and state["result"] is None
              and fence.get("owner") == digest(state["binding"]) and fence.get("through") == state["seq"] - 1
              and recovery["model"] not in {"unknown", "withdrawn"})
    idle = recovery["reads"] == recovery["direct"] == 0
    offered = {}
    for key, row in state["nodes"].items():
        observed = (row["kind"] in {"read", "external"} and row.get("tool") in MEASUREMENTS
                    and row["status"] == "ok" and row["revision"] == state["revision"] and row["scope"] == state["scope"]
                    and 0 < row["observed_at"] <= fence.get("through", 0))
        if work_reference.offer_after_exit(same=same, allowed=allowed, system=system, fenced=fenced,
                                           idle=idle, observed=observed):
            offered[key] = row["receipt"]["ref"]
    return offered


class SelectedWork(NamedTuple):
    predecessor: dict
    historical: dict
    guards: list[str]
    products: list
    replacement: ScopeCandidate | None


def _source_revision(config, resources):
    return digest([config.get("dataGateway", {}).get("catalog", {}).get("revision"), resources,
                   config.get("domainTools", {}).get("catalog", {}).get("revision")])


def _selected_work(storage, request, config, source_revision, *, depth=0, selected_scope=None, recover_offer=False):
    """Reopen only the historical version authorized by this instruction.

    Each receiving attempt gets its own journal and lease. The link retains
    the logical work identity, never the old grants or executable plan.
    """
    context = config.get("context", {})
    source = context.get("selected_task_source") or {}
    alignment = config["alignment"].get("response") or {}
    workspace = request.managed_workspace
    if not isinstance(source, dict):
        return None
    previous = source.get("attempt_id")
    if (not storage or not workspace or not isinstance(previous, str) or not previous or previous == request.parent_attempt_id
            or not source.get("thread_id")):
        return None
    task = "pi-" + sha256((previous + "\0conversation").encode()).hexdigest()
    from .native_task_context import public_document
    native = public_document(getattr(request, "native_context", None) or {})
    policy = native.get("policy") if isinstance(native, dict) else None
    if not isinstance(native, dict) or not isinstance(policy, dict):
        return None
    try:
        thread = (context.get("business_context") or {}).get("workspace_id")
        link = None
        if not alignment:
            if context.get("task_handoff_selected") is True:
                if not _frozen_source(native, source, thread):
                    return None
            elif "session_work" in native:
                link = _session_source(native, source, request.parent_attempt_id, thread)
                if not link:
                    return None
            else:
                return None
        with storage.lock:
            record = storage.load(task)
            if not record or record.get("expired") or not record.get("result"):
                return None
            original = record["request"]
            prior = original.get("native_context") or {}
            if (request_hash(original) != record["request_hash"] or original["task_id"] != task
                    or original["parent_attempt_id"] != previous or original.get("managed_workspace") != workspace
                    or original["business_context"]["workspace_id"] != source["thread_id"]
                    or prior.get("work_mode") != "aligned"):
                return None
            path = storage.root / "work" / task / "events.sqlite3"
            if not path.is_file():
                return None
            journal = WorkJournal(path, workspace, previous, read_only=True)
            state = journal.load()
            if state and state["status"] == "interrupted":
                state = journal.load(replay=True)
        if (not state or state["binding"]["run"] != previous or state["binding"]["lease"] != task
                or state["binding"]["session"] != source["thread_id"]):
            return None
        authorized = (prior.get("gateway_binding") == native.get("gateway_binding")
                      and set(prior["policy"]["allowed_tools"]) <= set(policy["allowed_tools"]))
        compatible = state["binding"]["source"] == source_revision and authorized
        if link:
            if not _matches_session(link, prior, previous, record, state):
                return None
        elif not compatible:
            return None
        if alignment and not _continues_question(state, record, native, source, alignment, thread):
            return None
        recovery = recovery_view(state)
        historical = {"historical_only": True, "source_attempt": previous,
                      **handoff_view(assessment_view(state["nodes"], state["instruction"])), "prior_stage": state["status"],
                      "unconfirmed_requests": recovery["unconfirmed"],
                      "notice": "Recheck relevant findings. No evidence or pending action was transferred. "
                                "Check unconfirmed requests with the original owner before repeating work."}
        if recovery["unconfirmed"] or recovery["model"] != "none":
            historical["recovery"] = recovery
        if not alignment:
            historical["access"] = {
                "records_only": True, "transferred_files": False,
                "current_resource_count": len(config.get("resourceReferences", ())),
                "record_pages": len(native["selected_task_records"]),
                "records_truncated": native.get("records_truncated") is True,
            }
        if link:
            # Only continuity and replay protection survive a grant or
            # source change. Do not expose even an old judgment as context.
            if not compatible or state["status"] == "interrupted":
                historical = {k: historical[k] for k in ("historical_only", "source_attempt", "prior_stage",
                                                          "unconfirmed_requests", "notice")}
                if state["status"] == "interrupted":
                    historical["recovery"] = recovery
            historical.update(response_kind="followup", source_compatible=compatible)
            if "judgments" in historical:
                # Keep unfinished obligations. Prior conclusions can be read
                # on demand, never injected as this instruction's observations.
                saved = historical["judgments"]
                pending = {k: entry for k, entry in saved.items()
                           if entry["kind"] == "constraint" or entry["kind"] in ("goal", "question", "commitment")
                           and entry["status"] in ("open", "limited")}
                for entry in pending.values():
                    if "targets" in entry:
                        entry["targets"] = [key for key in entry["targets"] if key in pending]
                historical.update(judgments=pending, other_judgments=historical["other_judgments"] + len(saved) - len(pending))
        if alignment or (link and compatible):
            # A short selection alone cannot describe what the user wanted.
            # Keep the accepted instruction separate from untrusted results.
            if alignment:
                historical["response_kind"] = "selection" if alignment.get("decisions") else "clarification"
            instruction = state["instruction"]
            if len(instruction) <= 4096:
                historical["instruction"] = instruction
            else:
                historical["instruction_excerpt"] = instruction[:2048] + "…" + instruction[-2048:]
                historical["instruction_incomplete"] = True
        predecessor = dict(work_id=state["work_id"], run=previous, revision=state["revision"],
                           through=state["seq"], digest=digest(historical))
        products = []
        replacement = None
        settled = bool(link and state["status"] == "done" and not recovery["unconfirmed"]
                       and link["goal_revision"] == prior["session_work"]["goal_revision"])
        old_executor = original.get("executor_identity")
        executor = getattr(request, "executor_identity", None)
        if link and state["status"] == "interrupted" and not depth:
            recovered = _exit_products(state, record["result"], allowed=compatible,
                                       same=link["goal_revision"] == prior["session_work"]["goal_revision"])
            if recovered:
                products = prior_calculations(state, predecessor, old_executor, executor, recovered=recovered)
        if settled and compatible:
            products = prior_calculations(state, predecessor, old_executor, executor)
            empty = {"schema": "work-inputs/1", "attached": []}
            available = not products and not direct_guards(state) and not prior.get("work_selection")
            pending = (available and "work_selection" not in native and native.get("work_inputs") == empty
                       and pending_scope(state, depth, old_executor, executor, prior.get("work_inputs")))
            if pending or (available and prior.get("work_inputs") == empty
                           and passive_revision(state, depth, old_executor, executor)):
                # Check every sealed link. Do not scan adjacent tasks or trust a model-supplied id.
                from types import SimpleNamespace
                previous_config = dict(config, context=dict(context,
                    selected_task_source=prior.get("selected_task_source")),
                    input=dict(config["input"], text=original["instruction"]))
                earlier = _selected_work(storage, SimpleNamespace(**original), previous_config,
                                         source_revision, depth=depth + 1, recover_offer=pending)
                if pending:
                    allowed = frozenset(config["applicationPolicy"]["allowed_tools"])
                    materials = NativeMaterials(config, _resource_grants(config, allowed), empty)
                    replacement = resume_scope(state, earlier, predecessor, materials, empty, selected_scope,
                                               series_reference(config["input"]["text"]))
                else:
                    products = relink_calculation(state, earlier, predecessor)
        elif settled and authorized and (not depth or recover_offer) and "work_selection" not in native:
            # A new attachment invalidates all values. Only consider a
            # parameter offer if removing just that input restores the
            # exact prior catalog, including both service revisions.
            inputs = native.get("work_inputs") or {}
            attached = inputs.get("attached", []) if isinstance(inputs, dict) else []
            resources = config.get("resourceReferences", [])
            if len(attached) == 1:
                rows = [r for r in resources if r["resource_id"] != attached[0]]
                if (rows and len(rows) + 1 == len(resources)
                        and _source_revision(config, rows) == state["binding"]["source"]):
                    allowed = frozenset(config["applicationPolicy"]["allowed_tools"])
                    materials = NativeMaterials(config, _resource_grants(config, allowed), inputs)
                    choices = prior_calculations(state, predecessor, old_executor, executor)
                    replacement = replacement_scope(materials, inputs, choices, selected_scope,
                        settled=not direct_guards(state) and not state["unresolved"] and not state.get("interruption"),
                        bounds=series_reference(config["input"]["text"]))
        return SelectedWork(predecessor, historical, direct_guards(state), products, replacement)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as error:
        logging.getLogger(__name__).warning("Prior work unavailable. Type %s", type(error).__name__)
        return None


_LOW_PRIORITY_SESSION_TOOLS = frozenset({
    "agent_workspace_memory",
    "data_gateway_discover_national_bus",
    "data_gateway_search_national_directory",
})


def _same_session_work(storage, request, config, source_revision):
    """Project verified completed-turn observations from earlier attempts in the same session."""
    context = config.get("context", {})
    if context.get("task_handoff_selected") is True or (config.get("alignment", {}).get("response") or {}):
        return None
    workspace = request.managed_workspace
    thread = (context.get("business_context") or {}).get("workspace_id")
    source = context.get("selected_task_source")
    if not (storage and workspace and isinstance(thread, str) and thread and isinstance(source, dict)):
        return None
    if source.get("thread_id") != thread:
        return None
    from .native_task_context import public_document
    native = public_document(request.native_context or {})
    policy = native.get("policy") if isinstance(native, dict) else None
    if (not isinstance(native, dict) or not isinstance(policy, dict)
            or native.get("work_mode") != "aligned"):
        return None
    seen = {request.parent_attempt_id}
    prev_id = source.get("attempt_id")
    prior_turns = []
    observations = []
    try:
        for _ in range(4):
            if not isinstance(prev_id, str) or not prev_id or prev_id in seen:
                break
            seen.add(prev_id)
            task = "pi-" + sha256((prev_id + "\0conversation").encode()).hexdigest()
            with storage.lock:
                record = storage.load(task)
                if not record or record.get("expired") or not record.get("result"):
                    break
                original = record["request"]
                prior = original.get("native_context") or {}
                if (request_hash(original) != record["request_hash"] or original["task_id"] != task
                        or original["parent_attempt_id"] != prev_id
                        or original.get("managed_workspace") != workspace
                        or (original.get("business_context") or {}).get("workspace_id") != thread
                        or prior.get("work_mode") != "aligned"
                        or prior.get("gateway_binding") != native.get("gateway_binding")
                        or not set((prior.get("policy") or {}).get("allowed_tools", ())) <= set(policy["allowed_tools"])):
                    break
                path = storage.root / "work" / task / "events.sqlite3"
                if not path.is_file():
                    break
                state = WorkJournal(path, workspace, prev_id, read_only=True).load()
                completed_ts = path.stat().st_mtime
                try:
                    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
                        last_row = conn.execute("SELECT body FROM work_events ORDER BY seq DESC LIMIT 1").fetchone()
                    if last_row and last_row[0]:
                        last_body = last_row[0].decode() if isinstance(last_row[0], (bytes, bytearray)) else last_row[0]
                        at_ns = json.loads(last_body).get("at_ns")
                        if isinstance(at_ns, (int, float)) and at_ns > 0:
                            completed_ts = float(at_ns) / 1e9
                except (OSError, sqlite3.Error, ValueError, TypeError):
                    pass
            if (not state or state["binding"]["run"] != prev_id or state["binding"]["lease"] != task
                    or state["binding"]["session"] != thread or state["binding"]["source"] != source_revision):
                break
            result = state.get("result") or {}
            outcome = result.get("outcome")
            if state.get("status") != "done" or outcome not in {"complete", "limited"}:
                break
            completed_at = datetime.fromtimestamp(completed_ts, timezone.utc).isoformat(timespec="seconds")
            age_seconds = max(0, int(time.time() - completed_ts))
            prior_turns.append({
                "attempt_id": prev_id,
                "instruction": _sample(state.get("instruction", ""), 600),
                "outcome": outcome,
                "completed_at": completed_at,
                "age_seconds": age_seconds,
                "limits": list(result.get("limits") or ()),
                "answer_excerpt": _sample(result.get("text", ""), 1200),
            })
            attempt_obs = []
            nodes = state.get("nodes") or {}
            ordered_nodes = sorted(
                nodes.items(),
                key=lambda item: (item[1].get("observed_at", item[1].get("recorded_at", 0)), item[0]),
            )
            for nid, row in ordered_nodes:
                if row.get("kind") not in {"read", "external"} or row.get("status") not in {"ok", "partial"}:
                    continue
                receipt = row.get("receipt")
                if not isinstance(receipt, dict):
                    continue
                tool = receipt.get("tool") or row.get("tool")
                if not isinstance(tool, str) or tool in {"agent_tool_load", "agent_tool_search"}:
                    continue
                raw_summary = receipt.get("summary")
                parsed = raw_summary
                if isinstance(raw_summary, str) and raw_summary.lstrip().startswith(("{", "[")):
                    try:
                        parsed = json.loads(raw_summary)
                    except ValueError:
                        parsed = raw_summary
                if isinstance(parsed, dict):
                    parsed = _denoise_gateway_value(parsed)
                elif isinstance(parsed, list):
                    parsed = [_denoise_gateway_value(item) for item in parsed]
                compact_summary = _compact(parsed)
                if len(compact_summary) <= 4096:
                    summary_value = parsed
                else:
                    summary_value = {"truncated": True, "result_excerpt": _sample(parsed, 1200)}
                outline = receipt.get("outline") or {}
                query_excerpt = outline.get("query_excerpt") if isinstance(outline, dict) else None
                if not query_excerpt and isinstance(row.get("arguments"), dict):
                    query_excerpt = _sample(work_query_label(row["arguments"]), 320)
                attempt_obs.append({
                    "attempt_id": prev_id,
                    "node": nid,
                    "tool": tool,
                    "status": row["status"],
                    **({"query_excerpt": query_excerpt} if query_excerpt else {}),
                    "summary": summary_value,
                })
            observations = attempt_obs + observations
            next_source = prior.get("selected_task_source") or {}
            if not isinstance(next_source, dict) or next_source.get("thread_id") != thread:
                break
            prev_id = next_source.get("attempt_id")
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as error:
        logging.getLogger(__name__).warning("Same-session prior work unavailable. Type %s", type(error).__name__)
        return None
    if not prior_turns and not observations:
        return None
    prior_turns.reverse()
    while len(observations) > 12 or len(_compact(observations).encode()) > 24576:
        drop_idx = next(
            (i for i, item in enumerate(observations)
             if item["tool"] in _LOW_PRIORITY_SESSION_TOOLS
             or (isinstance(item["summary"], dict) and item["summary"].get("truncated") is True)),
            0,
        )
        observations.pop(drop_idx)
    return {
        "scope": "same_session_verified_prior_work",
        "thread_id": thread,
        "source_attempts": [turn["attempt_id"] for turn in prior_turns],
        "prior_turns": prior_turns,
        "observations": observations,
    }


class NativeWork:
    """One private stream per task. It grants no new execution or evidence privileges."""

    def __init__(self, *, root: Path, request, config, gateway, cancelled, storage, read_plan=None, requirements=None):
        self.task = request.task_id
        self.task_directory = (root / "tasks").resolve() / self.task
        self.attempt = request.parent_attempt_id
        self.config = config
        self.gateway = gateway
        self.cancelled = cancelled
        self.allowed = frozenset(config["applicationPolicy"]["allowed_tools"])
        self.gateway_names = set(config.get("dataGateway", {}).get("catalog", {}).get("tools", {}))
        self.domain_names = set(config.get("domainTools", {}).get("catalog", {}).get("tools", {}))
        self.resources = _resource_grants(config, self.allowed)
        native = getattr(request, "native_context", None) or {}
        self.materials = NativeMaterials(config, self.resources, native.get("work_inputs"))
        self.publication = {name: g.version for name, g in self.resources.items()}
        self.input = config["input"]["text"]
        self.source = _source_revision(config, config.get("resourceReferences", []))
        prior = _selected_work(storage, request, config, self.source)
        self.predecessor = prior.predecessor if prior else None
        self.products = prior.products if prior and SERIES in self.allowed else []
        self.showable: tuple[str, ...] = ()
        self.replacement = (prior.replacement if prior and SERIES in self.allowed
                            and read_plan is None and requirements is None else None)
        if any(not self.materials.admits(item["source"]) for item in self.products):
            self.products = []
        self.parameter_edit = None
        from .native_task_context import public_document
        self.output_selection = selected_report(public_document(native.get("work_selection")), self.input,
                                                public_document(native.get("work_inputs")))
        if self.products:
            amendment = parameter_edit(self.input, products=self.products,
                inputs=public_document(native.get("work_inputs")), resources=config.get("resourceReferences", ()),
                planned=read_plan is not None or requirements is not None,
                settled=bool(prior and not prior.guards and not config["alignment"].get("response")))
            if amendment:
                read_plan, requirements, self.parameter_edit = amendment
        if self.products and read_plan is None and requirements is None:
            self.allowed |= {SHOW}
        self.bound_reads = {}
        self.referenced = []
        if (prior and self.products and not prior.guards and read_plan and requirements
                and (self.parameter_edit or "work_selection" in native)):
            read_plan, self.bound_reads = plan_references(read_plan, requirements, self.products, self.materials)
        self.output_read = None
        if self.parameter_edit or self.output_selection:
            if not (requirements and len(requirements) == 1 and read_plan) or (
                    prior and prior.guards or config["alignment"].get("response")):
                raise InvalidPlan("Ambiguous output selection")
            self.output_read = requirements[0]["read"]
        self.programs = {}
        selected = [step["arguments"] for step in read_plan or () if step.get("tool") == SERIES]
        if selected:
            require(SERIES in self.allowed and "agent_resource_open" in self.resources and "bash" in self.allowed,
                    "Selected calculation is unavailable")
            self.publication[SERIES] = digest(["sampled-series/2", self.publication["agent_resource_open"], selected])
            self.programs[SERIES] = Grant(self.publication[SERIES], None,
                lambda args: any(digest(args) == digest(entry) for entry in selected), reusable=True)
        hashes = config.get("dataGateway", {}).get("catalog", {}).get("tool_hashes", {})
        self.publication.update({name: hashes[name] for name in self.gateway_names & self.allowed})
        self.index = {}
        self.fields = {}
        self.presented_refs = {}
        self.diagnostics = set()
        self.basis = {}
        self.continuations = {}
        self.executions = {}
        self.through = 0
        if self.gateway_names and INSPECT in self.allowed:
            self.publication[INSPECT] = INSPECT_VERSION
        self.capacity = COMPOSITION_POLICY["concurrency"]
        self.calls: dict[str, dict[str, Any]] = {}
        self.retiring: dict[str, dict[str, Any]] = {}
        self.early_errors = {}
        self.selections = {}
        self.supplements: dict[str, str] = {}
        self.sequence = 0
        self.claim = None
        self.timeout_dispatch: str | None = None
        self.activate_research: Callable[[], None] | None = None
        self.verify_graph_delivery: Callable[[dict], None] | None = None
        self.terminal: dict[str, Any] | None = None
        self.last_reply = None
        self.last_hash = None
        self.workspace = request.managed_workspace or request.task_id
        self.storage, self.request = storage, request
        self.session = (config.get("context", {}).get("business_context") or {}).get("workspace_id") or self.task
        self.permission = digest([self.workspace, self.session, sorted(self.allowed), request.parent_attempt_id,
                                  config.get("dataGateway", {}).get("catalog", {}).get("tool_hashes", {})])
        directory = root / "receipts" / "work" / self.task
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        journal = WorkJournal(directory / "events.sqlite3", self.workspace, self.attempt,
                              write_budget=storage.work_write_budget if storage else None)
        self.work = Work(journal, self.access,
                         max_reads=COMPOSITION_POLICY["max_calls"], max_models=MODEL_REQUEST_POOL_POLICY["max_requests"])
        self.session_work = (None if self.predecessor or "session_work" in native else
                             _same_session_work(storage, request, config, self.source))
        revision = self.work.instruct(self.task, self.input, scope=self._scope(self.task), expected=0,
                                      predecessor=self.predecessor, prior_direct=prior.guards if prior else None,
                                      read_plan=read_plan, requirements=requirements, source_text=self.input)
        self.exit_owner = digest(self.work.journal.load()["binding"])
        self.updates = ReaderUpdates(self.task, self.attempt, self.input, revision)
        gk = config.get("gatewayKnowledge")
        self._pending_gateway_prior = gk if isinstance(gk, dict) and isinstance(gk.get("hits"), dict) else None
        self._gateway_prior_emitted = False
        self._knowledge_loader = None
        self._gateway_activated = not bool((config.get("dataGateway") or {}).get("silentDiscovery"))
        self._shared_prefixes = _shared_catalog_prefixes(config)
        self._zh = bool(re.search(r"[\u3400-\u9fff]", self.input))
        self._wake_reason = "instruction"
        self._step_counter = 0
        self._last_limited_step: int | None = None
        self._active_steps: dict[int, dict[str, Any]] = {}
        self._call_to_step: dict[str, int] = {}
        self._planned_step_meta: dict[str, int] = {}
        self._call_started_ms: dict[str, int] = {}

    def interrupt(self, error):
        """Fence an exited process before the separate owner failure is persisted."""
        from .general_pi_executor import NativeProcessCleanupUnconfirmed
        reason = ("cleanup_unconfirmed" if isinstance(error, NativeProcessCleanupUnconfirmed)
                  else "cancelled" if isinstance(error, InterruptedError)
                  else "timeout" if isinstance(error, TimeoutError) or self.timeout_dispatch else "failed")
        if self.work.interrupt(owner=self.exit_owner, reason=reason):
            self.claim = None
            self.terminal = None

    def _scope(self, identity, instruction=None):
        from .native_task_context import public_document
        scope = {"instruction": identity,
                 "material_policy": MATERIAL_POLICY if self.materials.records else "material-receipt/2",
                 "acceptance_policy": work_acceptance.POLICY, "planning_policy": PLANNING}
        if SERIES in self.allowed:
            scope["product_policy"] = REPORT_POLICY
            if self.materials.records:
                scope["draft_policy"] = DRAFT_POLICY
            scope["series_reference"] = json.dumps(series_reference(self.input if instruction is None else instruction),
                                                    separators=(",", ":"), sort_keys=True)
            if identity == self.task:
                if self.replacement:
                    scope["replacement"] = self.replacement["stamp"]
                    scope["scope_choice"] = CHOICE_POLICY
                    scope.update(resume_binding(self.replacement["origin"]))
                scope.update({entry["proof"]["slot"]: entry["stamp"] for entry in self.products})
                if self.products:
                    scope["reference_policy"] = work_reference.POLICY
                    if (self.materials.referenced(self.products) and SHOW in self.allowed
                            and scope["series_reference"] == "{}" and not self.parameter_edit):
                        product, = self.products
                        source = product["source"]
                        scope["staged_source"] = digest([product["stamp"], source["id"], source["version"], source["sha256"]])
                    for item in self.products:
                        variable = self.materials.variables[item["source"]["id"]]
                        scope["bind_" + item["proof"]["slot"]] = digest([item["stamp"], variable])
                if self.parameter_edit:
                    scope["parameter_edit"] = self.parameter_edit
                if self.output_read:
                    scope["output_read"] = self.output_read
                if self.output_selection:
                    scope["output_selection"] = self.output_selection
                if "replacement" in scope or "staged_source" in scope:
                    scope["recovery_policy"] = RECOVERY_POLICY
        native = getattr(self.request, "native_context", None)
        if native and "session_work" in native:
            scope["session_work"] = digest(public_document(native["session_work"]))
            if "work_inputs" in native:
                scope["work_inputs"] = digest(public_document(native["work_inputs"]))
        return scope

    def access(self):
        if self.cancelled():
            return None
        grants = dict(self.resources)
        grants.update(self.programs)
        if self.gateway_names:
            grants.update(self.gateway.work_grants(self.task, self.allowed & self.gateway_names))
            if INSPECT in self.publication and self.index:
                grants[INSPECT] = Grant(INSPECT_VERSION, None, self._can_inspect, reusable=True)
        return Access(self.session, self.attempt, self.task, self.permission, self.source, grants, self.publication,
                      selections={name: rule for name, rule in _SELECTIONS.items() if name in self.allowed},
                      direct=self.allowed, guidance=self.allowed & DISCOVERY if self.materials.records else frozenset(),
                      reports=self.allowed & MEASUREMENTS)

    def _can_inspect(self, args):
        return _valid_selection(args) and any(
            row.get("outline", {}).get("observation_ref") == args["observation_ref"]
            and self.gateway.admits_tool(self.task, row["tool"]) for row in self.index.values())

    def _inspection_address(self, args):
        """Resolve one admitted original. File references and other runs use their own readers."""
        if not isinstance(args, dict) or "reference" in args or "historical_call_id" in args:
            return None
        root = args.get("work_node")
        ref = args.get("observation_ref")
        if isinstance(root, str):
            root = self.index.get(root, {}).get("source_node", root)
            actual = self.index.get(root, {}).get("outline", {}).get("observation_ref")
            if ref is not None and actual != ref:
                return None
            ref = actual
        if not isinstance(ref, str):
            return None
        if root is None:
            root = next((k for k, item in self.index.items()
                         if item.get("outline", {}).get("observation_ref") == ref), None)
        if not isinstance(root, str) or self.index.get(root, {}).get("tool") not in self.gateway_names:
            return None
        selection = {k: v for k, v in args.items() if k != "work_node"}
        selection["observation_ref"] = ref
        if not self._can_inspect(selection):
            return None
        # Page size can exceed the remaining rows. The actual returned values,
        # continuation and completeness are checked separately at admission.
        pointers = sorted(selection["pointers"]) if "pointers" in selection else selection.get("pointer", "")
        selected = [pointers, selection.get("offset", 0), sorted(selection.get("fields", []))]
        return dict(source=root, ref=ref, selector=digest(selected))

    def supplement(self, identity, content):
        """Commit the received user frame before acknowledging its admission."""
        if identity in self.supplements:
            require(self.supplements[identity] == content, "Instruction changed")
            return
        merged = self.input + "\n" + "\n".join(
            f"User update ({key}): {value}" for key, value in {**self.supplements, identity: content}.items())
        self.work.instruct(identity, merged, scope=self._scope(identity, content),
                           expected=self.work.snapshot()["revision"], source_text=content)
        self.supplements[identity] = content
        self.referenced = []
        self.showable = ()
        self.updates.applied(identity, content, self.work.snapshot())
        # The old transports can still drain. Their receipts stay in the
        # original host trace and cannot enter the new decision.
        self.retiring.update(self.calls)
        self.calls.clear()
        self.index.clear()
        self.fields.clear()
        self.diagnostics.clear()
        self.basis.clear()
        self.continuations.clear()
        self.early_errors.clear()
        self.selections.clear()
        self._active_steps.clear()
        self._call_to_step.clear()
        self._planned_step_meta.clear()
        self._call_started_ms.clear()
        self._step_counter = 0
        self._last_limited_step = None
        self._wake_reason = "correction"
        self._zh = bool(re.search(r"[\u3400-\u9fff]", content))
        self.claim = None
        self.terminal = None

    def _checked_product(self, ref):
        """Reopen the selected chain at dispatch, including authority or goal changes."""
        require(isinstance(ref, str) and self.products and not self.supplements and not self.cancelled(),
                "No available result reference")
        prior = _selected_work(self.storage, self.request, self.config, self.source)
        require(prior and prior.predecessor == self.predecessor and not prior.guards and prior.products == self.products,
                "The previous result is no longer current")
        matches = [row for row in self.products if result_ref(row) == ref]
        require(len(matches) == 1 and self.materials.admits(matches[0]["source"]), "Select a current result reference")
        return matches[0]

    def _series_selection(self, call):
        """Freeze the effective coverage before the SDK starts the selected tool."""
        state = self.work.journal.load()
        requested = call.get("selection")
        require(isinstance(requested, dict) and digest(requested) == call["fingerprint"],
                "Unmatched series proposal")
        if call["tool"] == SHOW:
            require(not requested.keys() - {"result_ref"} and self.showable and not state["nodes"]
                    and not self.supplements, "Select one available saved result without other operations")
            ref = requested.get("result_ref", self.showable[0] if len(self.showable) == 1 else None)
            require(ref in self.showable, "Select one issued result")
            requested = {"result_ref": ref}
        if "delivery" in requested:
            requested = dict(requested)
            require(requested.pop("delivery") in ("report", "inspect"), "Unknown result disposition")
        opened = {m["variable"]: m for row in state["nodes"].values() if row.get("tool") == "agent_resource_open"
                  and row["status"] == "ok" and row["revision"] == state["revision"] and row["scope"] == state["scope"]
                  and (m := row["receipt"].get("outline", {}).get("material")) and m.get("variable")}
        offered = unresolved_scope(state["scope"], state["nodes"])
        independent = requested.get("scope_ref") == "current"
        route = work_reference.select_scope(offered=offered, selected="scope_ref" in requested and not independent,
                                            independent=independent, opened=bool(opened))
        require(route != "blocked", "Choose the issued scope or explicitly use the current request on an opened input")
        choice = {"scope_choice": dict(ticket=state["scope"]["replacement"], route=route)} if offered else {}
        if route == "carried":
            if not self.replacement:
                raise InvalidPlan("No analysis scope has been offered")
            require(not set(requested) - {"scope_ref", "time_column", "input"} and not self.supplements
                    and requested["scope_ref"] == self.replacement["offer"]["scope_ref"] and not self.cancelled(),
                    "Select one active analysis scope before calculating")
            prior = _selected_work(self.storage, self.request, self.config, self.source,
                                   selected_scope=requested["scope_ref"])
            require(prior and prior.predecessor == self.predecessor and not prior.guards
                    and prior.replacement == dict(self.replacement, route="evaluate")
                    and state["scope"].get("replacement") == self.replacement["stamp"],
                    "Previous analysis scope is no longer current")
            origin = self.replacement["origin"]
            variable, target = origin["variable"], origin["source"]
            require(self.materials.admits(target) and self.materials.variables.get(target["id"]) == variable
                    and requested.get("input", variable) == variable,
                    "New source is unavailable")
            axis = {"time_column": requested["time_column"]} if "time_column" in requested else {}
            if clock := opened.get(variable, {}).get("clock"):
                require(axis.get("time_column", clock["time_column"]) == clock["time_column"],
                        "Selected time column differs from the new file")
                axis["time_column"] = clock["time_column"]
            selection = series_action(dict(axis, input=variable), origin["parameters"], comparison=False)
            transfer = dict(origin=origin, scope_ref=requested["scope_ref"], route="evaluate", axis=axis)
            return (selection, "replacement", dict(choice, replacement=transfer, source=target),
                    dict(material=dict(target, variable=variable), route="evaluate"))
        if route == "independent":
            requested = {k: v for k, v in requested.items() if k != "scope_ref"}
        if (not requested.keys() - {"fresh"} and self.referenced and len(self.products) == 1
                and not any(row.get("tool") == "agent_resource_open" and row["status"] == "ok"
                            and row["revision"] == state["revision"] for row in state["nodes"].values())):
            requested = dict(requested, result_ref=result_ref(self.products[0]))
        if "result_ref" in requested:
            require(not requested.keys() - {"result_ref", "fresh"}
                    and (call["tool"] == SHOW or type(requested.get("fresh")) is bool),
                    "Choose whether to recompute or inspect the issued result")
            item = self._checked_product(requested["result_ref"])
            bounds = json.loads(state["scope"]["series_reference"])
            require(all(item["options"].get(k) == v for k, v in bounds.items()),
                    "The saved result does not cover the requested parameters")
            selected: dict[str, Any] = dict(item["options"], input=self.materials.variables[item["source"]["id"]])
            if "fresh" in requested:
                selected["fresh"] = requested["fresh"]
            operation = "refresh" if requested.get("fresh") else "recall"
            require(operation in reference_actions(item["proof"], state["nodes"]), "Use the verified comparison")
            host, binding = bind_reference(self.materials, item, operation, selected)
            return selected, "result", host, binding
        require("delivery" not in call["selection"], "Select an issued result or analysis scope")
        variable = requested.get("input", next(iter(opened)) if len(opened) == 1 else None)
        require(isinstance(variable, str) and variable in opened, "Select one current opened input")
        prior = [row for row in state["nodes"].values() if row["status"] == "ok"
                 and row.get("tool") in MEASUREMENTS and row["revision"] == state["revision"]
                 and row["receipt"]["outline"]["calculation"]["variable"] == variable]
        bounds = json.loads(state["scope"]["series_reference"])
        selected = series_action(dict(requested, input=variable), bounds, comparison=bool(prior),
                                 clock=opened[variable].get("clock"))
        if selected.get("fresh") is False:
            selected.pop("fresh")
        return selected, "comparison" if prior else "reference", choice, {}

    def _rechecks(self, calls):
        """Resolve only admitted actions and recheck the previous owner on use."""
        if (not self.products or self.supplements or self.cancelled()
                or not any(call["tool"] == SERIES for call in calls)):
            return []
        prior = _selected_work(self.storage, self.request, self.config, self.source)
        if not prior or prior.predecessor != self.predecessor or prior.products != self.products:
            return []
        state = self.work.journal.load()
        results = []
        for call in calls:
            selected = revalidate_calculation(state["nodes"], call, self.materials, prior.products)
            if selected and call["request"] in self.calls:
                if "repetition" in selected:
                    self.calls[call["request"]]["repetition"] = selected["repetition"]
                    continue
                self.calls[call["request"]]["revalidation"] = selected["proof"]
                results.append(selected["result"])
        return results

    def _dispatch(self, *, during=None):
        calls = self.work.dispatch(self.capacity, during=during)
        now_ms = int(time.time() * 1000)
        dispatched = []
        for call in calls:
            self.calls[call["request"]] = dict(call)
            if call["tool"] == SERIES and call["id"] in self.bound_reads:
                try:
                    product = self._checked_product(self.bound_reads[call["id"]])
                    intent = "refresh" if call["arguments"].get("fresh") else "calculate"
                    host, binding = bind_reference(self.materials, product, intent, call["arguments"])
                except InvalidPlan:
                    self.calls.pop(call["request"])
                    self.work.observe(call["request"], status="error", summary="The selected result is no longer current.",
                                      ref=call["request"])
                    continue
                self.calls[call["request"]].update(host)
                call["revalidated"] = dict(binding, request=call["request"])
            elif call["tool"] == SERIES:
                call["inputs"] = [item for row in self.work.journal.load()["nodes"].values()
                                  if row["status"] == "ok" and row.get("tool") == "agent_resource_open"
                                  and (item := row.get("receipt", {}).get("outline", {}).get("material"))
                                  and item.get("variable") == call["arguments"].get("input")]
            self._call_started_ms[call["request"]] = now_ms
            step_no = self._planned_step_meta.pop(call["id"], None)
            if step_no is not None and step_no in self._active_steps:
                step = self._active_steps[step_no]
                step["pending_nodes"].discard(call["id"])
                step["pending_calls"].add(call["request"])
                self._call_to_step[call["request"]] = step_no
            dispatched.append(call)
        unbound = [c for c in dispatched if "revalidated" not in c]
        validated = {item["request"]: item for item in self._rechecks(unbound)}
        for call in unbound:
            if call["request"] in validated:
                call["revalidated"] = validated[call["request"]]
        return dispatched

    def defer_gateway_knowledge(self, loader):
        """Bind a host-owned one-shot read. It cannot grant tools or write evidence."""
        require(callable(loader) and not self.sequence and self._knowledge_loader is None,
                "Invalid deferred knowledge binding")
        self._knowledge_loader = loader

    def _attach_knowledge(self, reply):
        # Consume even on a miss or transient failure. A replay gets last_reply.
        loader, self._knowledge_loader = self._knowledge_loader, None
        if loader is None or self.cancelled():
            return
        try:
            from .application_capacity import limits
            knowledge = loader()
            if not isinstance(knowledge, dict):
                return
            view = {key: knowledge[key] for key in ("prior", "catalog_revision", "snapshot")}
            candidate = {**reply, "result": {**reply["result"], "gateway_knowledge": view}}
            if len(json.dumps(candidate, ensure_ascii=False, allow_nan=False).encode()) + 1 > limits.rpc_frame_bytes:
                return
            reply.update(candidate)
            if isinstance(knowledge.get("hits"), dict):
                self._pending_gateway_prior = knowledge
                self._activate_gateway()
        except Exception as error:
            logging.getLogger(__name__).warning("Deferred instance knowledge unavailable (%s)", type(error).__name__)

    def _activate_gateway(self) -> None:
        """Unlock on-demand gateway capability directory and emit instance prior once."""
        self._gateway_activated = True
        if not self._gateway_prior_emitted and self._pending_gateway_prior is not None:
            self._gateway_prior_emitted = True
            self.updates.prior_loaded(
                self._pending_gateway_prior["hits"],
                gateway_label=self._pending_gateway_prior.get("gateway_label"),
                through=max(1, self.through or 1),
            )

    def _next(self):
        route = self.work.next(self.capacity)
        if route["action"] == "execute":
            return {"action": "execute", "calls": self._dispatch()}
        if route["action"] == "model":
            selected = _selected_work(self.storage, self.request, self.config, self.source) if self.predecessor else None
            previous = selected.historical if selected and selected.predecessor == self.predecessor else None
            options = None
            if (self.config.get("thinInitialContext") and self.gateway_names
                    and self.config["dataGateway"].get("onDemandTools")
                    and self._gateway_activated):
                options = self.gateway.work_options(self.task, self.allowed & self.gateway_names)
            usable = selected if previous and selected and not self.supplements and not selected.guards else None
            products = self.products if usable and usable.products == self.products else []
            self.referenced = self.materials.referenced(products)
            state = self.work.journal.load()
            observations = state["nodes"]
            inputs: dict[str, Any] | None = self.materials.available(products, observations)
            fields = measurement_fields(observations, self.input)
            if fields:
                inputs = {**(inputs or {}), "measurement_fields": {k: list(v) for k, v in fields.items()}}
            if inputs and "agent_resource_open" in self.resources:
                # The host projects the same repeat rule it will check at
                # dispatch. A closed selection is not necessarily a success.
                keys = {digest({"resource_id": key}): key for key in self.materials.records}
                blocked = blocked_selections(state, "agent_resource_open", keys)
                if blocked:
                    inputs["closed_opens"] = sorted(keys[k] for k in blocked)
            self.showable = ()
            if inputs and not observations and SHOW in self.allowed and not self.supplements:
                bounds = json.loads(state["scope"]["series_reference"])
                for entry in inputs.get("results", []):
                    if ("recall" in entry["actions"]
                            and all(entry["parameters"].get(k) == v for k, v in bounds.items())):
                        entry.update(show=SHOW, available=True)
                        self.showable += (entry["result_ref"],)
            if inputs and (check := draft_route(state)) != "review":
                inputs["draft"] = check
            if (inputs and usable and self.replacement and usable.replacement == self.replacement
                    and unresolved_scope(state["scope"], observations)):
                offer = self.replacement["offer"]
                target = self.materials.records[offer["resource_id"]]
                inputs["previous_scope"] = dict(offer, tool=SERIES, file_name=target["file_name"],
                    version=target["version"], attached_here=offer["resource_id"] in (self.materials.attached or ()))
            if ("agent_runtime_tools" in self.allowed
                    and blocked_selections(state, "agent_runtime_tools", [digest({})])):
                inputs = {**(inputs or {}), "directory_read": True}
            claim = self.work.claim(capacity=self.capacity, historical=previous, capabilities=options,
                                    inputs=inputs, managed=True)
            packet = claim["view"]
            self.through = packet["through"]
            self.pending = bool(packet["decision_need"]["pending"])
            self.index = {key: packet["index"][key] for key in packet["eligible_refs"]}
            self.fields = {k: v for k, v in fields.items() if k in self.index}
            self.presented_refs = {}
            for key, item in packet["observations"].items():
                ref = item["ref"]
                if key in self.index and "summary" in item and ref not in packet["index"]:
                    self.presented_refs[ref] = key if ref not in self.presented_refs else None
            self.diagnostics = set(packet["diagnostic_refs"])
            self.basis = packet["findings"]
            self.questions = {key: packet["objects"][key]["text"]
                              for key in packet["decision_need"].get("questions", {})}
            self.continuations = packet["decision_need"]["can_advance"]
            self.executions = packet["decision_need"].get("can_execute", {})
            raw_reason = packet.get("reason")
            self._wake_reason = raw_reason if raw_reason in {
                "instruction", "results", "capability", "repair", "correction", "reuse"
            } else "results"
            self.claim = claim["request"]
            return {"action": "model", **claim, **({"session_work": self.session_work} if self.session_work else {})}
        if route["action"] == "wait" and self.claim:
            raise RuntimeError("Check the original model request before resuming")
        if route["action"] == "limited":
            return {**route, "through": self.work.snapshot()["seq"]}
        return route

    def finish_report(self, route):
        """Render a selected, verified result without issuing a synthesis permit."""
        require(not self.claim and not self.calls and not self.terminal and not self.supplements,
                "Result report is unavailable")
        state = self.work.journal.load()
        key = route["target"]
        require(work_acceptance.report_target(state) == key and key is not None,
                "Selected measurement is no longer current")
        verify_predecessor(state)
        answer = measurement_reply(state["nodes"], self.input, selected=key)
        self.work.report(answer, target=key, expected=route["through"])
        return answer["text"]

    def finish_direct(self, route):
        """The host binds a single requested product to its checked result."""
        require(not self.claim and not self.calls and not self.terminal and not self.supplements,
                "Direct delivery is unavailable")
        state = self.work.journal.load()
        require(self.output_read and state["scope"].get("output_read") == self.output_read
                and state["scope"].get("output_selection") == self.output_selection
                and state["scope"].get("parameter_edit") == self.parameter_edit
                and not state["model_count"] and len(state["nodes"]) == (2 if self.bound_reads else 3),
                "Open delivery contract")
        verify_predecessor(state)
        answer = measurement_reply(state["nodes"], self.input)
        self.work.deliver(answer, expected=route["through"])
        return answer["text"]

    def finish_limit(self, route):
        """The host owns this receipt. Never publish a rejected model draft."""
        require(not self.claim and not self.calls and not self.terminal, "Work is still running")
        reason = route["reason"]
        require(reason in {"no_progress", "model_budget", "output_incomplete"}, "Unknown work limit")
        message = ("已保存本轮执行记录。连续尝试未取得新信息，已停止重复操作。可补充数据来源或调整范围后继续。"
                   if reason == "no_progress" else
                   "已保存本轮执行记录。本轮已达到模型调用上限，可在本会话指定要优先处理的部分继续。")
        state = self.work.journal.load()
        nodes = state["nodes"]
        limits = material_limits(nodes, delivery_limits(nodes))
        if reason == "no_progress" and (notice := recovery_notice(state)):
            delivery = dict(text=notice, refs=[], limits=limits)
        elif reason == "output_incomplete":
            verify_predecessor(state)
            delivery = dict(text=output_notice(state), refs=[], limits=limits)
        else:
            delivery = bind_report(nodes, dict(text=message, refs=[], outcome="limited", limits=limits), self.input)
        return self.work.finish_limit(delivery["text"], expected=route["through"], capacity=self.capacity,
                                      additional_limits=delivery["limits"], references=delivery["refs"])

    def _links(self, values):
        """Resolve obvious references. A diagnosis cannot become a citation."""
        require(isinstance(values, list) and len(values) <= 32 and all(isinstance(k, str) for k in values),
                "Use a list of current node ids")
        verified, failures = {}, {}
        for key in values:
            if key in self.index:
                verified[key] = None
            elif key in self.diagnostics:
                failures[key] = None
            elif key in self.basis:
                # Referencing a retained judgment reuses only its exact
                # current basis. The interpretation itself proves nothing.
                finding = self.basis[key]
                verified.update(dict.fromkeys(finding["refs"]))
                failures.update(dict.fromkeys(finding.get("diagnostics", ())))
            elif self.presented_refs.get(key) in values:
                # A paired request id adds nothing. Never let it establish
                # a citation on its own or bind a different node.
                continue
            elif self.products and any(result_ref(item) == key for item in self.products):
                item = self._checked_product(key)
                verified[current_citation(item, self.work.journal.load(), self.index)] = None
            else:
                raise InvalidPlan("Unknown reference. Use eligible_refs for evidence, diagnostic_refs for failures. "
                                  "Omit optional findings that have no current basis.")
        return {"refs": list(verified), **({"diagnostics": list(failures)} if failures else {})}

    def _edits(self, proposal):
        """Normalize work intent before the single atomic graph edit."""
        changes = proposal.get("changes", [])
        require(isinstance(changes, list) and all(isinstance(item, dict) and item.get("tool") != INSPECT
                for item in changes), "Use inspect for stored fields")
        existing_nodes = self.work.journal.load().get("nodes", {})
        edits = []
        for raw_item in changes:
            item = dict(raw_item)
            node_id = item.get("id")
            if isinstance(node_id, str) and node_id in existing_nodes:
                existing = existing_nodes[node_id]
                if existing.get("kind") == "external" and ("tool" in item or "op" in item or "kind" in item):
                    raise InvalidPlan(
                        f"Node {node_id} is an immutable tool result and cannot be modified in agent_work.changes; "
                        "call active tools directly instead."
                    )
                if existing.get("kind") != "external":
                    expected_version = existing.get("version", 0)
                    if "version" not in item:
                        raise InvalidPlan(
                            f"Stale version for node {node_id}: missing version, expected {expected_version}."
                        )
                    if type(item["version"]) is not int or item["version"] != expected_version:
                        raise InvalidPlan(
                            f"Stale version for node {node_id}: got {item.get('version')}, expected {expected_version}."
                        )
            edits.append(measurement_assessment({"version": 0, **item}, self.index, self.input, self.fields))
        allowed_read_fields = {"id", "version", "tool", "arguments", "bind", "depends", "after",
                               "scope", "when", "purpose", "targets", "follow", "repeat", "from_request"}
        for edit in edits:
            if "tool" not in edit:
                continue
            # Some providers include the read discriminant and default state
            # from the common schema. Neither can assert an outcome.
            if edit.get("kind") == "read":
                edit.pop("kind")
            if edit.get("status") == "planned":
                edit.pop("status")
            if edit.get("refs") == []:
                edit.pop("refs")
            if edit.get("reason") == "":
                edit.pop("reason")
            if "text" in edit and "purpose" not in edit:
                edit["purpose"] = edit.pop("text")
            extra_fields = sorted(set(edit) - allowed_read_fields)
            require(
                not extra_fields,
                f"Unexpected action field(s) in changes: {', '.join(extra_fields)}. "
                "For active tools (such as bash, read, write, agent_resource_open), call the tool directly instead of putting it in agent_work.changes.",
            )
        prefix = str(self.through)
        questions = proposal.pop("questions", [])
        require(isinstance(questions, list) and len(questions) <= 8, "Invalid questions")
        for question in questions:
            require(isinstance(question, dict) and set(question) - {"quote"} == {"id", "text"}, "Invalid question")
            key, label = identifier(question["id"]), text(question["text"])
            if key in self.questions:
                if self.questions[key] == label:
                    continue
                existing = existing_nodes.get(key)
                if isinstance(existing, dict) and existing.get("kind") == "question":
                    quote = question.get("quote")
                    source = {"quote": quote} if isinstance(quote, str) and quote.strip() and len(quote) <= 1024 else {}
                    edits.append(dict(
                        id=key, version=existing.get("version", 0), kind="question",
                        status=existing.get("status", "open"), text=label, **source,
                    ))
                    continue
                raise InvalidPlan(f"Use a versioned edit to change question {key}")
            quote = question.get("quote")
            source = {"quote": quote} if isinstance(quote, str) and quote.strip() and len(quote) <= 1024 else {}
            edits.append(dict(id=key, version=0, kind="question", status="open", text=label, **source))
        findings = proposal.pop("findings", [])
        require(isinstance(findings, list) and len(findings) <= 16, "Invalid findings")
        identities = set()
        for i, finding in enumerate(findings):
            require(isinstance(finding, dict) and not finding.keys() - {"id", "text", "field", "status", "refs", "answers", "resolves"},
                    "Invalid finding")
            key = identifier(finding.get("id", f"f{prefix}_{i}"))
            require(key not in identities, "Use a distinct id for each finding")
            identities.add(key)
            links = self._links(finding.get("refs", []))
            status = ("supported" if not links.get("diagnostics")
                      and all(self.index[k]["status"] == "ok" for k in links["refs"]) else "limited")
            if "field" in finding:
                field = finding["field"]
                require("text" not in finding and isinstance(field, str) and len(links["refs"]) == 1
                        and finding["refs"] == links["refs"] and status == finding.get("status", "supported") == "supported"
                        and field in self.fields.get(links["refs"][0], {}), "Select a field of one checked result")
                statement = self.fields[links["refs"][0]][field]
            else:
                statement = text(finding.get("text"))
            item = dict(kind="finding", status=finding.get("status", status), text=statement, **links,
                        **({"targets": finding["answers"]} if "answers" in finding else {}),
                        **({"resolves": finding["resolves"]} if "resolves" in finding else {}))
            item = measurement_assessment(item, self.index, self.input, self.fields)
            item.pop("kind")
            if key in self.basis:
                require(self.basis[key] == item, f"Use a new finding id (or omit id) for a changed assessment instead of reusing '{key}'.")
            elif "id" in finding or item not in self.basis.values():
                edits.append(dict(id=key, kind="finding", version=0, **item))
        execute = proposal.pop("execute", [])
        require(isinstance(execute, list) and len(execute) <= 16, "Invalid execution choices")
        for i, choice in enumerate(execute):
            require(isinstance(choice, dict) and not choice.keys() - {"node", "tool"},
                    "Select a source and its offered execution tool only")
            key = choice.get("node")
            require(isinstance(key, str) and key in self.executions, "Select a current can_execute node")
            options = self.executions[key]
            target = choice.get("tool", options[0] if len(options) == 1 else None)
            require(isinstance(target, str) and target in options, "Select one offered execution tool")
            require(not any(item.get("id") == key or
                            (item.get("from_request") == key and item.get("tool") == target) for item in edits),
                    "Select the unchanged source only once per execution tool")
            edits.append(dict(id=f"x{prefix}_{i}", version=0, tool=target, from_request=key))
        advance = proposal.pop("advance", [])
        require(isinstance(advance, list) and len(advance) <= 16
                and all(isinstance(k, str) and k in self.continuations for k in advance)
                and len(set(advance)) == len(advance), "Select only current can_advance nodes")
        for i, key in enumerate(advance):
            require(not any(item.get("id") == key for item in edits), "The selected source changed")
            option = self.continuations[key]
            edits.append(dict(id=f"c{prefix}_{i}", version=0, tool=option["tool"],
                              follow=dict(node=key, pointer=option["pointer"], max_steps=16)))
        inspections = proposal.pop("inspect", [])
        require(isinstance(inspections, list) and len(inspections) <= 16, "Invalid inspections")
        for i, selection in enumerate(inspections):
            require(isinstance(selection, dict), "Invalid inspection")
            key = selection.get("node")
            require(isinstance(key, str) and key in self.index and
                    not any(edit.get("id") == key for edit in edits), "Select an existing unchanged source node")
            key = self.index[key].get("source_node", key)
            require(key in self.index and not any(edit.get("id") == key for edit in edits),
                    "Select a current unchanged original")
            source = self.index[key]
            expected_obs_ref = source.get("outline", {}).get("observation_ref")
            if "observation_ref" in selection:
                require(selection["observation_ref"] == expected_obs_ref,
                        "Only the host can bind an observation")
            args = {k: v for k, v in selection.items() if k not in {"node", "observation_ref"}}
            if "pointers" in args and isinstance(args["pointers"], list) and len(args["pointers"]) == 1 and (
                    "pointer" not in args and args.keys() & {"offset", "limit", "fields"}):
                args["pointer"] = args.pop("pointers")[0]
            if "pointers" not in args:
                args.setdefault("pointer", "")
                if args.keys() & {"offset", "limit"}:
                    args.setdefault("offset", 0)
                    args.setdefault("limit", 20)
            args["observation_ref"] = expected_obs_ref
            require(args["observation_ref"] and INSPECT in self.allowed,
                    "This is not an issued field source. Use focus for an indexed summary. "
                    "Only inspect current originals with an observation_ref.")
            require(_valid_selection(args), "Use a source node and exact field pointers")
            edits.append(dict(id=f"i{prefix}_{i}", version=0, tool=INSPECT, arguments=args,
                              when={key: source["status"]}, purpose=proposal.get("decision", INSPECT)))
        if "decision" in proposal or "basis" in proposal or "addresses" in proposal:
            decision_text = proposal.pop("decision", None)
            edits.append(dict(id="d_" + prefix, kind="decision", version=0, status="selected",
                              **({"targets": proposal.pop("addresses")} if "addresses" in proposal else {}),
                              text=text(decision_text) if decision_text is not None else "Record current work step",
                              **self._links(proposal.pop("basis", []))))
        return edits

    def _record(self, payload, proposal):
        """A separate same-turn statement may add judgments, never permissions or operations."""
        if "record" not in payload:
            return None
        record = payload["record"]
        edits = proposal.get("changes", [])
        try:
            fields = {"decision", "basis", "findings", "questions", "addresses"}
            require(isinstance(record, dict) and not record.keys() - fields
                    and not proposal.keys() & (fields | {"focus", "history", "wait"})
                    and isinstance(edits, list)
                    and not any(isinstance(c, dict) and c.get("kind") in ("decision", "finding", "question")
                                for c in edits),
                    "Use one source of business judgments per decision")
            return self._edits(dict(record))
        except InvalidPlan:
            return []  # Diagnose the rejected record in the same journal entry.

    def _stage_delivery(self, payload):
        """Bind a single explicit delivery choice to this claim until the SDK settles."""
        require(set(payload) - {"record", "reader"} == {"request", "calls", "proposal", "delivery_call"}
                and payload["request"] == self.claim and self.claim and self.terminal is None
                and payload["calls"] == [] and not self.calls and not self.pending,
                "Finish only after reviewing all operations, with no other calls")
        choice = payload["proposal"]
        if isinstance(choice, dict):
            choice = {key: value for key, value in choice.items()
                      if not (key in {"changes", "focus"} and value == [] or key == "wait" and value is False)}
        # A terminal choice has no next operation. Redundant direction and
        # reader hints must not start work or publish late progress.
        allowed_delivery_keys = {"deliver", "basis", "findings", "questions", "addresses", "reader", "decision"}
        extra_delivery_keys = sorted(set(choice) - allowed_delivery_keys) if isinstance(choice, dict) else []
        require(
            isinstance(choice, dict) and "deliver" in choice and not extra_delivery_keys
            and ("basis" in choice or "findings" in choice),
            (
                f"Use deliver with only assessments or basis (disallowed key(s) with deliver: {', '.join(extra_delivery_keys)})."
                if extra_delivery_keys else
                "Use deliver with only assessments or basis (include basis or findings, or write <capstone-answer>...</capstone-answer> directly)."
            ),
        )
        answer = text(choice["deliver"], 262144)
        answer_format = getattr(self.request, "answer_format", None)
        # The field already declares a delivery. An exact envelope adds no
        # decision. Never discard prose outside it or guess between answers.
        if answer.strip().startswith(OPEN) and answer.strip().endswith(CLOSE):
            try:
                answer = public_answer(answer.strip(), answer_format=answer_format)
            except AnswerPresentationError as error:
                raise InvalidPlan("Give one complete answer") from error
            if OPEN in answer or CLOSE in answer:
                raise InvalidPlan("Give one complete answer")
        _enforce_commit_gate(
            self.work.journal.load(),
            answer,
            answer_format,
            check_metadata=True,
        )
        links = self._links(choice.get("basis", []))
        require(not links.get("diagnostics"), "A failed read cannot support a delivery")
        findings = choice.get("findings", [])
        require(isinstance(findings, list) and (links["refs"] or findings),
                "Link this delivery to a current result or answer directly")
        # A final claim may introduce its own question. Any unbound label
        # cannot resolve work. Keep only a limited statement with its exact
        # verified basis in that case. A dangling id never creates a node.
        questions = choice.get("questions", [])
        if not questions and not self.questions:
            detached = []
            for item in findings:
                if isinstance(item, dict) and item.get("answers"):
                    targets = item["answers"]
                    require(isinstance(targets, list) and len(targets) <= 8 and
                            all(identifier(key) not in self.index and key not in self.basis and key not in self.diagnostics
                                for key in targets), "Invalid final question")
                    item = dict(item, status="limited")
                    item.pop("answers")
                detached.append(item)
            findings = detached
        record = {"findings": findings, "questions": questions} if findings or questions else None
        records = self._edits(dict(record)) if record else []
        require(all(item["kind"] == "question" or item.get("refs") or item.get("diagnostics")
                    for item in records), "An assessment needs current observations")
        if records:
            self.work.check_assessments(self.claim, records)
        self.terminal = dict(call=text(payload["delivery_call"], 128), request=self.claim, answer=answer,
                             basis=links["refs"], records=records or None, settled=False)
        return {"accepted": True}

    def declared_answer(self) -> str | None:
        if self.terminal is None:
            return None
        require(self.terminal["request"] == self.claim and self.terminal["settled"], "No matching delivery receipt")
        return self.terminal["answer"]

    def _choose(self, payload):
        if "delivery_call" in payload:
            return self._stage_delivery(payload)
        require(set(payload) - {"record", "reader"} == {"request", "proposal", "calls"} and payload["request"] == self.claim
                and self.claim, "Stale model request")
        proposal, calls = payload["proposal"], payload["calls"]
        if isinstance(proposal, dict) and "reader" in proposal:
            proposal = dict(proposal)
            intent = proposal.pop("reader")
            if "reader" not in payload:
                payload = dict(payload, reader=intent)
        allowed_proposal_keys = {"changes", "wait", "focus", "history",
                                 "decision", "basis", "findings", "inspect", "advance",
                                 "execute", "recheck", "questions", "addresses"}
        if isinstance(proposal, dict):
            extra_proposal_keys = sorted(set(proposal) - allowed_proposal_keys)
            require(
                not extra_proposal_keys,
                f"Invalid work response: unexpected field(s) {', '.join(extra_proposal_keys)}. "
                "Call active tools directly; use agent_work only for its published schema fields.",
            )
        require(isinstance(proposal, dict) and isinstance(calls, list) and len(calls) <= 128, "Invalid work response")
        proposal = dict(proposal)
        # Drop harmless empty optional fields before checking non-empty proposal semantics.
        if calls:
            for empty_key in ("changes", "focus", "findings", "questions", "basis", "addresses", "inspect", "advance", "execute", "recheck"):
                if proposal.get(empty_key) == []:
                    proposal.pop(empty_key)
            if proposal.get("wait") is False:
                proposal.pop("wait")
        step_decision_text = None
        if isinstance(payload.get("record"), dict) and isinstance(payload["record"].get("decision"), str):
            step_decision_text = payload["record"]["decision"]
        elif isinstance(proposal.get("decision"), str):
            step_decision_text = proposal["decision"]
        if proposal and calls:
            access = self.access()
            together = {"agent_tool_search", "agent_tool_load", INSPECT, SERIES, "agent_gateway_guide", "agent_runtime_tools",
                        "agent_capacity_guide", "agent_presentation_guide"}
            together.update(name for name, grant in self.resources.items() if grant.reusable)
            # Allow ALL admitted gateway tools (including async fetch/status/retry)
            # alongside agent_work, while still blocking workspace writes/bash.
            together.update(self.gateway_names.intersection(self.allowed))
            if access:
                together.update(self.gateway_names.intersection(access.grants))
            disallowed_tools = [
                c.get("tool") for c in calls
                if not (isinstance(c, dict) and isinstance(c.get("tool"), str) and c["tool"] in together)
            ]
            require(
                not proposal.keys() & {"focus", "history", "wait"} and not disallowed_tools,
                (
                    "Only discovery, inspection and granted reads can accompany a work decision"
                    + (
                        f" (disallowed alongside agent_work: {', '.join(str(t) for t in disallowed_tools[:4])}; call them without agent_work)."
                        if disallowed_tools else
                        " (do not combine focus/history/wait with tool calls)."
                    )
                ),
            )
        # Extract pure-annotation fields into payload["record"] after checking
        # allowed concurrent calls so non-gateway side effects stay gated.
        annotations = {"decision", "basis", "findings", "questions", "addresses"}
        if ("record" not in payload and annotations.intersection(proposal)
                and not proposal.keys() - annotations - {"advance", "execute", "inspect"}
                and (calls or any(proposal.get(k) for k in ("advance", "execute", "inspect")))):
            record = {k: proposal.pop(k) for k in annotations if k in proposal}
            payload = dict(payload, record=record)
        records = self._record(payload, proposal)
        # An invalid citation must not erase independently valid questions.
        # Re-run the same admission rules, without any decision or evidence.
        questions = None
        record = payload.get("record")
        if isinstance(record, dict) and record.get("questions") and not record.keys() - annotations:
            questions = self._record({"record": {"questions": record["questions"]}}, proposal)
        if proposal.keys() & {"changes", "decision", "basis", "findings", "questions", "addresses",
                              "inspect", "advance", "execute"}:
            proposal["changes"] = self._edits(proposal)
        external = []
        series = {}
        references = {}
        for call in calls:
            require(isinstance(call, dict) and set(call) - {"original_fingerprint", "selection", "purpose", "scope"}
                    == {"id", "tool", "fingerprint"} and ("selection" in call) == (call["tool"] in MEASUREMENTS),
                    "Invalid tool binding")
            call_id = text(call["id"], 128)
            require(text(call["tool"], 256) in self.allowed, "Tool not admitted")
            if call["tool"] == "bash" and self.referenced:
                self._checked_product(result_ref(self.products[0]))
            require(call_id not in self.calls and not call_id.startswith("read-"), "Duplicate tool identity")
            external.append(dict(id=f"t{self.through}_{len(external)}",
                                 tool=text(call["tool"], 256), request=call_id,
                                 fingerprint=text(call["fingerprint"], 128)))
            if "original_fingerprint" in call:
                external[-1]["original_fingerprint"] = text(call["original_fingerprint"], 128)
            if isinstance(call.get("purpose"), str) and call["purpose"].strip():
                external[-1]["purpose"] = text(call["purpose"], 240)
            if call["tool"] in MEASUREMENTS:
                if call["tool"] == SHOW:
                    require(len(calls) == 1 and not self.calls and not proposal and not records and not questions,
                            "Display one result without combining actions")
                selected, role, host, binding = self._series_selection(call)
                if call["tool"] == SHOW or call["selection"].get("delivery") == "report":
                    require(role in ("result", "replacement") and not self.supplements,
                            "Only a current reference can request a result report")
                    external[-1]["report"] = True
                require(all(item["selection"]["input"] != selected["input"] for item in series.values()),
                        "Review the first calculation before selecting a second view of the same input")
                series[call_id] = dict(binding, request=call_id, selection=selected, role=role)
                if call["tool"] == SHOW:
                    series[call_id]["result_ref"] = host["reference"]["result_ref"]
                if host:
                    references[call_id] = host
                external[-1].update(fingerprint=series_fingerprint(selected, host.get("scope_choice")),
                                    original_fingerprint=call["fingerprint"])
        if any(c["tool"] == "agent_align_checkpoint" for c in external):
            require(len(external) == 1 and not self.calls, "Wait for outstanding reads before asking the user")
        selection = self.work.decide(self.claim, proposal, external=external, records=records,
                                     fallback_questions=questions)
        if "reader" in payload:
            self.updates.selected(payload["reader"], selection)
        planned_reads = [
            edit for edit in proposal.get("changes", ())
            if isinstance(edit, dict) and isinstance(edit.get("tool"), str) and isinstance(edit.get("id"), str)
        ]
        # Track substantive business/domain/workspace actions for the user timeline;
        # keep internal framework plumbing (tool search/load, observation_read, runtime_tools)
        # in diagnostics so users see real decisions and domain progress instead of plumbing noise.
        tracked_tools = self.gateway_names | self.domain_names | {"agent_align_checkpoint"}
        if self.gateway_names or self.domain_names:
            tracked_tools = tracked_tools | {"bash", "write", "edit"}
        step_tools = [row["tool"] for row in external if row["tool"] in tracked_tools] + [
            edit["tool"] for edit in planned_reads if edit["tool"] in tracked_tools
        ]
        if step_tools:
            self._step_counter += 1
            step_no = self._step_counter
            wake_reason = self._wake_reason
            parent_step = self._last_limited_step if wake_reason == "repair" else None
            action = _step_action_label(
                self.config, step_tools, step_decision_text,
                shared_prefixes=self._shared_prefixes, zh=self._zh,
                scopes=[c.get("scope") for c in calls if c["tool"] in self.gateway_names],
                instruction=self.updates.source,
            )
            now_ms = int(time.time() * 1000)
            tracked_external = [row for row in external if row["tool"] in tracked_tools]
            tracked_planned = [edit for edit in planned_reads if edit["tool"] in tracked_tools]
            pending_calls = {row["request"] for row in tracked_external}
            pending_nodes = {edit["id"] for edit in tracked_planned}
            node_ids = [row["id"] for row in tracked_external] + [edit["id"] for edit in tracked_planned]
            deps = [parent_step] if parent_step is not None else ([step_no - 1] if step_no > 1 else [])
            self._active_steps[step_no] = {
                "step": step_no,
                "action": action,
                "wake_reason": wake_reason,
                "parent_step": parent_step,
                "depends_on_steps": deps,
                "node_ids": node_ids,
                "pending_calls": pending_calls,
                "pending_nodes": pending_nodes,
                "stats": {},
                "operations": [],
                "limits": [],
                "started_at_ms": now_ms,
            }
            for row in tracked_external:
                self._call_to_step[row["request"]] = step_no
                self._call_started_ms[row["request"]] = now_ms
            for edit in tracked_planned:
                self._planned_step_meta[edit["id"]] = step_no
            self.updates.step_started(
                step_no, action, self.work.snapshot()["seq"],
                wake_reason=wake_reason, parent_step=parent_step,
            )
        for row in external:
            if row["request"] in series:
                row["series_role"] = series[row["request"]]["role"]
                row.update(references.get(row["request"], {}))
            self.calls[row["request"]] = row
            if row["request"] in self.early_errors:
                self.event(self.early_errors.pop(row["request"]))
        self.claim = None
        for item in self._rechecks([item for item in external if not {"reference", "replacement"} & item.keys()]):
            series[item["request"]].update(item)
        return {"accepted": True, **({"calculations": list(series.values())} if series else {})}

    def exchange(self, frame):
        """Only the trusted SDK transport uses this port. Never expose these operations as tools."""
        require(set(frame) == {"type", "seq", "operation", "payload"} and frame["type"] == "work_request"
                and type(frame["seq"]) is int and frame["seq"] > 0 and isinstance(frame["payload"], dict),
                "Invalid work frame")
        signature = digest(frame)
        if frame["seq"] == self.sequence and self.last_reply:
            require(signature == self.last_hash, "Work request identity changed")
            return self.last_reply
        require(frame["seq"] == self.sequence + 1, "Unexpected work request")
        operation, payload = frame["operation"], frame["payload"]
        if self.timeout_dispatch is not None:
            if operation == "review_text":
                # Permit already timed out; let the SDK stop cleanly so finish()
                # enforces timeout recovery and discards late model text.
                self.sequence, self.last_hash = frame["seq"], signature
                self.last_reply = {"type": "work_reply", "seq": self.sequence, "result": {"accepted": True}}
                return self.last_reply
            require(False, "The model permit has timed out")
        if operation == "activate_research":
            if (set(payload) != {"id"} or not isinstance(payload["id"], str) or self.activate_research is None
                    or self.calls.get(payload["id"], {}).get("tool") != "agent_research_read"):
                raise InvalidPlan("Research activation is not admitted")
            activate, self.activate_research = self.activate_research, None
            activate()
            result = {"ready": True}
        elif operation == "review_graph_answer":
            from .answer_layout import decide_reader, render_formal_markdown
            require(set(payload) == {"id", "summary"} and isinstance(payload["id"], str)
                    and self.activate_research is None and self.verify_graph_delivery is not None
                    and self.calls.get(payload["id"], {}).get("tool") == "agent_research_finish"
                    and not self.terminal, "No active graph finish to review")
            # No ledger mutation, observation or capability grant. A bad draft
            # must leave the graph open for an answer-only correction.
            decision = decide_reader(payload["summary"], core=True, sealed=False, correctable=True)
            if decision.bundle is None or _is_simulated_tool_transcript(decision.bundle.answer):
                result = {"accepted": False}
            elif (decision.bundle.layout is not None
                  and render_formal_markdown(decision.bundle.layout.view) == decision.bundle.answer):
                result = {"accepted": True,
                          "summary": json.dumps(decision.bundle.layout.view, ensure_ascii=False, separators=(",", ":"))}
            else:
                result = {"accepted": True, "summary": decision.bundle.answer}
        elif operation == "next" and not payload:
            result = self._next()
        elif operation == "continue_reads":
            require(set(payload) == {"request"} and self.claim and payload["request"] == self.claim,
                    "Stale independent execution")
            # A reuse or blocked input can satisfy a guard without producing
            # an outgoing call. Resolve those transitions at the same boundary.
            calls = []
            while self.work.next(self.capacity, during=self.claim)["action"] == "execute":
                calls.extend(self._dispatch(during=self.claim))
            result = {"request": self.claim, "calls": calls}
        elif operation in ("permit", "withdraw"):
            require(set(payload) == {"request", "dispatch", "digest"} and self.claim
                    and payload["request"] == self.claim, "Stale model dispatch")
            if operation == "withdraw":
                self.work.withdraw_dispatch(self.claim, payload["dispatch"], payload["digest"])
                permitted = False
            else:
                permitted = self.work.permit_dispatch(self.claim, payload["dispatch"], payload["digest"])
            result = {"request": self.claim, "dispatch": payload["dispatch"],
                      "status": "permitted" if permitted else "superseded"}
            if not permitted:
                self.claim = None
        elif operation in {"choose", "review_text"}:
            try:
                if operation == "review_text":
                    require(self.claim and payload.get("request") == self.claim and set(payload) == {"request", "text"}
                            and not self.terminal, "No matching text decision")
                    raw = text(payload["text"], 262144)
                    answer_format = getattr(self.request, "answer_format", None)
                    try:
                        body = public_answer(raw, answer_format=answer_format,
                                             recover_unique=True)
                    except AnswerPresentationError:
                        raise InvalidPlan("Invalid answer envelope") from None
                    _enforce_commit_gate(
                        self.work.journal.load(),
                        body,
                        answer_format,
                        check_metadata=False,
                    )
                    result = {"accepted": True}
                else:
                    result = self._choose(payload)
            except InvalidPlan as error:
                if not self.claim or payload.get("request") != self.claim:
                    raise
                self.work.reject(self.claim, str(error))
                self.claim = None
                self.early_errors.clear()
                self.selections.clear()
                result = {"accepted": False, "diagnostic": str(error)}
        elif operation == "invalid" and set(payload) == {"request", "diagnostic"} and self.claim == payload["request"]:
            self.work.reject(self.claim, text(payload["diagnostic"], 512))
            self.claim = None
            self.early_errors.clear()
            self.selections.clear()
            result = {"accepted": True}
        elif operation == "yield" and set(payload) == {"request"} and self.claim == payload["request"]:
            # A proposed early answer must not hide outstanding or newly returned reads.
            try:
                self.work.decide(self.claim, {"wait": True})
            except InvalidPlan as error:
                self.work.reject(self.claim, str(error))
            self.claim = None
            result = {"accepted": True}
        else:
            raise ValueError("Unexpected work operation")
        self.sequence, self.last_hash = frame["seq"], signature
        self.last_reply = {"type": "work_reply", "seq": self.sequence, "result": result}
        if self._knowledge_loader is not None and (
                (operation == "next" and result.get("action") == "model" and self._gateway_activated)
                or (operation == "choose" and result.get("accepted") and any(
                    item["tool"] == "agent_workspace_memory" for item in payload.get("calls", ())))):
            self._attach_knowledge(self.last_reply)
        return self.last_reply

    def _late_receipt(self, call_id, event):
        """An admitted success releases only the matching old action. Its data stays out of the new revision."""
        call = self.retiring[call_id]
        name = call["tool"]
        result = event.get("result")
        if (event.get("toolName") != name or event.get("isError") is not False or not isinstance(result, dict)
                or result.get("isError") is True or not isinstance(result.get("content"), list) or not result["content"]):
            return
        try:
            if name in self.gateway_names:
                access = self.access()
                if not access or not self.gateway.admits_tool(self.task, name):
                    return
                status, _, args, _ = self.gateway.work_observation(self.task, call_id, name, result, access.grants.get(name))
                if status != "ok" or ("arguments" in call and digest(args) != digest(call["arguments"])):
                    return
            if "arguments" in call:
                self.work.confirm_retired_read(call)
            else:
                self.work.confirm_retired(call_id, name, call["fingerprint"])
        except (PermissionError, KeyError, TypeError, ValueError, IndexError) as error:
            logging.getLogger(__name__).warning("Late receipt not verified. Type %s", type(error).__name__)
            return
        del self.retiring[call_id]

    def event(self, event, *, preview=None):
        """Called only after the normal native event admission and source checks succeed."""
        if event.get("type") == "model_request_pool" and event.get("kind") == "main":
            if event.get("status") == "queued":
                require(self.claim, "No claim for model dispatch")
                self.work.bind_dispatch(self.claim, event["request_id"])
                self.timeout_dispatch = None
            elif (event.get("status") in {"cancelling", "cancelled", "failed"}
                  and event.get("cancel_reason") == "timeout" and self.claim):
                ticket = self.work.journal.load()["claim"]
                if (ticket and ticket["request"] == self.claim and ticket.get("dispatch") == event["request_id"]
                        and ticket.get("permitted") is True and not ticket.get("withdrawn")):
                    self.timeout_dispatch = event["request_id"]
            return
        if event.get("type") == "tool_execution_start":
            # Pi emits start before validation for the first call of a batch.
            # Match the display hints only after the host accepts that call.
            key = (event.get("toolCallId"), event.get("toolName"))
            if key[1] in self.gateway_names or key[1] == "agent_tools_execute":
                self._activate_gateway()
            elif key[1] == "agent_tool_search" and self.gateway_names:
                self._activate_gateway()
            elif key[1] == "agent_tool_load" and isinstance(event.get("args"), dict):
                loaded_names = event["args"].get("names")
                if isinstance(loaded_names, list) and any(n in self.gateway_names for n in loaded_names):
                    self._activate_gateway()
            selection = _inspection(key[1], event.get("args"))
            if selection is None and isinstance(event.get("args"), dict):
                if key[1] in self.gateway_names:
                    selection = {"query_excerpt": _sample(work_query_label(event["args"]), 420)}
                elif key[1] in {"read", "write", "edit"} and isinstance(event["args"].get("path"), str):
                    selection = {"selection_excerpt": _sample({"path": event["args"]["path"]}, 240)}
            if key[1] == "bash" and isinstance(event.get("args"), dict):
                args = event["args"]
                if sources := self.materials.bindings(args.get("command")):
                    selection = {"bindings": sources, "fingerprint": digest(args)}
            if selection and (self.claim or key[0] in self.calls) and len(self.selections) < 128:
                address = self._inspection_address(event.get("args")) if key[1] == INSPECT else None
                self.selections[key] = (selection, address)
            return
        if event.get("type") != "tool_execution_end":
            return
        call_id = event.get("toolCallId")
        if call_id in self.retiring:
            self._late_receipt(call_id, event)
            return
        call = self.calls.get(call_id)
        member = None
        name = event.get("toolName")
        if self.terminal and name == "agent_work" and call_id == self.terminal["call"]:
            require(self.terminal["request"] == self.claim and not self.terminal["settled"], "Stale delivery receipt")
            if event.get("isError") or (event.get("result") or {}).get("details") != {"work_delivery": True}:
                self.work.reject(self.claim, "The declaration did not complete")
                self.claim = None
                self.terminal = None
            else:
                self.terminal["settled"] = True
            return
        if (not call and name in self.gateway_names and isinstance(call_id, str) and len(call_id) <= 256
                and event.get("isError") is not True and (event.get("result") or {}).get("details", {}).get("kind")
                == "external_gateway_observation"):
            owners = [p for key, p in self.calls.items() if p["tool"] in {"agent_tools_execute", "agent_gateway_follow"}
                      and call_id.startswith(key + ":")]
            if len(owners) == 1:
                member = {"parent": owners[0]["id"], "tool": name, "id": "m_" + sha256(call_id.encode()).hexdigest()[:16]}
                call = member
        if not call:
            if self.claim and event.get("isError") is True and len(self.early_errors) < 128:
                self.early_errors[call_id] = event
            return  # A nested leaf is already covered by its admitted parent.
        require(name == call["tool"], "Tool identity changed")
        result = event.get("result") or {}
        failed = event.get("isError") is True or result.get("isError") is True
        if not isinstance(preview, list) or not all(isinstance(p, str) for p in preview):
            preview = None
        outline: dict[str, Any] | None
        outline, address = self.selections.pop((call_id, name), (None, None))
        status, fields, region, source = ("error" if failed else "ok"), {}, None, None
        if name in self.gateway_names and not failed:
            access = self.access()
            if not access:
                raise PermissionError("Work access expired")
            status, fields, args, source = self.gateway.work_observation(self.task, call_id, name, result,
                                                                         access.grants.get(name))
            if "arguments" in call:
                require(digest(args) == digest(call["arguments"]), "Source request changed")
            else:
                fields = {}
            if source:
                summary, outline = _gateway_view(source, args, call_id, preview)
                if status in {"ok", "partial"}:
                    option = self.gateway.work_continuation(self.task, name, call_id, source, access.grants)
                    if option:
                        target, outline["continuation_pointer"] = option
                        if target != name:
                            outline["continuation_tool"] = target
                if result["details"].get("reused_from") and len(_compact(outline).encode()) < 3780:
                    outline["reused_from"] = result["details"]["reused_from"]
            else:
                summary = _summary(result, call_id, preview)
        else:
            if name in self.resources and not failed:
                preview, outline = self.materials.receipt(name, call, result)
            if name == SERIES and failed:
                failure = result.get("details") or {}
                if (isinstance(failure, dict) and failure.get("capability") == SERIES and failure.get("ok") is False
                        and failure.get("reason") in ("source_version", "window_too_long", "window_too_short")):
                    outline = {"rejected": failure["reason"]}
            if name in MEASUREMENTS and not failed:
                current = self.work.journal.load()["nodes"]
                try:
                    preview, outline = series_receipt(current, call, result, task=self.task, call_id=call_id)
                except (ValueError, KeyError, IndexError, TypeError, OverflowError) as error:
                    logging.getLogger(__name__).warning("Rejected series observation. Type %s", type(error).__name__)
                    status, outline = "error", {"rejected": "calculation_receipt"}
                    preview = ["The calculation receipt did not verify. No numerical result was admitted."]
            if name not in self.gateway_names and (name == "bash" or (failed and name in {"read", "edit", "write"})):
                selection = outline
                preview, outline = _workspace_preview(result, preview or _result_text(result), self.task_directory,
                                                      failed=failed, tool=name)
                if (name == "bash" and not failed and selection and "bindings" in selection
                        and selection["fingerprint"] == call.get("fingerprint")):
                    sources = program_inputs(self.work.journal.load()["nodes"], selection["bindings"], self.referenced)
                    if sources:
                        outline = {**(outline or {}), "program_inputs": sources}
                if selection and (prior_excerpt := selection.get("selection_excerpt")) is not None:
                    outline = {**(outline or {}), "selection_excerpt": prior_excerpt}
            elif name in self.domain_names and not failed:
                domain_outline = _domain_tool_outline(result)
                if domain_outline is not None:
                    outline = {**(outline or {}), **domain_outline}
            summary = _summary(result, call_id, preview)
            if name in self.gateway_names and failed:
                compact_hints = {}
                if preview:
                    for part in preview[1:]:
                        if not isinstance(part, str) or not part.startswith("{"):
                            continue
                        try:
                            extra = json.loads(part)
                        except ValueError:
                            continue
                        if isinstance(extra, dict) and extra.get("observation_ref") == call_id:
                            for hk in ("job_progress", "recoverable_job", "wide_table_route_hint", "empty_directory_hint"):
                                if extra.get(hk) is not None:
                                    compact_hints[hk] = extra[hk]
                            break
                src_root = source if isinstance(source, dict) else (
                    result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
                )
                src_data = src_root.get("data") if isinstance(src_root.get("data"), dict) else {}
                progress_keys = (
                    "job_id", "state", "completed_shards", "total_shards", "point_count",
                    "background_running", "poll_after_seconds", "failed_shards", "pending_shards",
                )
                derived_progress = {k: src_data[k] for k in progress_keys if k in src_data and src_data[k] is not None}
                if derived_progress and "job_progress" not in compact_hints:
                    compact_hints["job_progress"] = derived_progress
                extracted_gaps = []
                def _collect_gaps(raw_gaps):
                    if not isinstance(raw_gaps, list):
                        return
                    for g in raw_gaps[:3]:
                        if not isinstance(g, dict):
                            continue
                        g_scope = g.get("scope") if isinstance(g.get("scope"), dict) else {}
                        g_reason = g.get("reason") or g.get("code")
                        g_detail = g_scope.get("detail") or g.get("message")
                        item = {}
                        if isinstance(g_reason, str) and g_reason:
                            item["reason"] = g_reason[:80]
                        if isinstance(g_detail, str) and g_detail:
                            item["detail"] = g_detail[:240]
                        if item and item not in extracted_gaps:
                            extracted_gaps.append(item)
                _collect_gaps(src_root.get("gaps"))
                denoised_lines = []
                for line in summary.splitlines():
                    try:
                        parsed_err = json.loads(line)
                    except ValueError:
                        parsed_err = None
                    if isinstance(parsed_err, dict):
                        _collect_gaps(parsed_err.get("gaps"))
                        cleaned = _denoise_gateway_value(parsed_err)
                        if parsed_err.get("preview_truncated") is True and "full_result" in parsed_err:
                            front = {}
                            if compact_hints.get("job_progress") is not None:
                                front["job_progress"] = compact_hints["job_progress"]
                            if compact_hints.get("recoverable_job") is not None:
                                front["recoverable_job"] = compact_hints["recoverable_job"]
                            if extracted_gaps:
                                front["gaps"] = extracted_gaps[:3]
                            for k, v in cleaned.items():
                                if k not in {"full_result", "instruction"} and k not in front:
                                    front[k] = v
                            denoised_lines.append(_compact(front))
                        else:
                            denoised_lines.append(_compact(cleaned))
                    else:
                        denoised_lines.append(line)
                summary = "\n".join(denoised_lines)
                err_outline = {**(outline or {}), "observation_ref": call_id}
                if compact_hints.get("job_progress") is not None:
                    err_outline["job_progress"] = compact_hints["job_progress"]
                if extracted_gaps:
                    err_outline["gaps_excerpt"] = _sample(extracted_gaps, 360)
                outline = err_outline
            if outline is not None:
                if name == INSPECT and not failed and result.get("content"):
                    # Inspection returns JSON, followed by an optional transport receipt.
                    body = result["content"][0].get("text")
                    if isinstance(body, str) and 0 < len(body) <= 32768:
                        summary = body
                        try:
                            selected = json.loads(body)
                        except ValueError:
                            selected = None
                        if (not isinstance(selected, dict) or selected.get("complete") is not True
                                or selected.get("missing_pointers")):
                            status = "partial"
                        if address and isinstance(selected, dict) and "value" in selected:
                            boundary = _page_boundary(selected)
                            if boundary:
                                outline["inspection_window"] = boundary
                            actual = (result.get("details") or {}).get("work_selector")
                            if not isinstance(actual, str) or len(actual) != 64 or not all(c in "0123456789abcdef" for c in actual):
                                actual = address["selector"]
                            region = dict(source=address["source"], ref=address["ref"],
                                          digest=digest([actual, selected]))
                outline["result_excerpt"] = summary[:240]
        admitted = self.work.observe(call_id, status=status, summary=summary, ref=call_id, fields=fields,
                                     outline=outline, member=member, region=region)
        reused_call = bool((outline and outline.get("reused_from")) or result.get("details", {}).get("reused_from"))
        if admitted and name in self.gateway_names and outline and not reused_call and status == "ok":
            self.updates.received.add(call_id)
        step_no = self._call_to_step.pop(call_id, None)
        started_ms = self._call_started_ms.pop(call_id, None)
        if step_no is not None and step_no in self._active_steps:
            step = self._active_steps[step_no]
            step["pending_calls"].discard(call_id)
            metrics = _observation_metrics(name, source, outline, result)
            stats = step["stats"]
            non_converged = _is_non_converged_observation(name, self.domain_names, result, outline)
            if status == "ok" or non_converged:
                stats["ok"] = stats.get("ok", 0) + 1
                if non_converged:
                    stats["non_converged"] = stats.get("non_converged", 0) + 1
            elif status == "partial":
                stats["partial"] = stats.get("partial", 0) + 1
            else:
                stats["failed"] = stats.get("failed", 0) + 1
                step["limits"].append(f"{name}: {status}")
            if metrics.get("contracts"):
                stats["contracts"] = stats.get("contracts", 0) + metrics["contracts"]
            if metrics.get("verified") and status == "ok":
                stats["verified"] = stats.get("verified", 0) + metrics["verified"]
            if metrics.get("points"):
                stats["points"] = max(stats.get("points", 0), metrics["points"])
            if metrics.get("aligned"):
                stats["aligned"] = True
            if metrics.get("items"):
                stats["items"] = max(stats.get("items", 0), metrics["items"])
            now_ms = int(time.time() * 1000)
            op_entry: dict[str, Any] = {
                "call_id": str(call_id)[:128],
                "tool": str(name)[:128],
                "status": status if status in {"ok", "partial", "error", "gap"} else "error",
                "reused": reused_call,
            }
            if metrics.get("items"):
                op_entry["items"] = metrics["items"]
            if metrics.get("points"):
                op_entry["points"] = metrics["points"]
            if started_ms is not None and now_ms >= started_ms:
                op_entry["duration_ms"] = now_ms - started_ms
            step["operations"].append(op_entry)
            if not step["pending_calls"] and not step["pending_nodes"]:
                settled = self._active_steps.pop(step_no)
                s_stats = settled["stats"]
                is_limited = bool(s_stats.get("failed") or (s_stats.get("partial") and not s_stats.get("ok")))
                self._last_limited_step = step_no if (is_limited or s_stats.get("failed")) else None
                self.updates.step_settled(
                    step_no, settled["action"], s_stats, self.work.snapshot()["seq"],
                    limited=is_limited, wake_reason=settled["wake_reason"], parent_step=settled["parent_step"],
                )
                self.updates.step_snapshot(
                    step=step_no,
                    phase="limited" if is_limited else "done",
                    action=settled["action"],
                    wake_reason=settled["wake_reason"],
                    depends_on_steps=settled["depends_on_steps"],
                    node_ids=settled["node_ids"],
                    operations=settled["operations"],
                    limits=settled["limits"],
                    started_at_ms=settled["started_at_ms"],
                    settled_at_ms=now_ms,
                )
        elif admitted and name in self.gateway_names and outline and not reused_call:
            self.updates.observed(
                call_id, status, self.work.snapshot,
                label=_tool_progress_label(self.config, name, shared_prefixes=self._shared_prefixes, zh=self._zh),
                items=_observation_items_count(source, outline),
            )
        self.calls.pop(call_id, None)

    @staticmethod
    def _delivery(nodes, answer, alignment, explicit=()):
        open_items = delivery_limits(nodes)
        # Preserve the basis of recorded judgments. An unlinked answer has no
        # implicit citations, even if other operations in this run succeeded.
        findings = {k: row for k, row in nodes.items()
                    if row["kind"] == "finding" and row["status"] in {"supported", "limited", "refuted"}}
        basis = dict.fromkeys(explicit)
        basis.update(dict.fromkeys(ref for row in findings.values() for ref in row["refs"]))
        for ref in list(basis):
            row = nodes[ref]
            if row.get("source_node"):
                basis[row["source_node"]] = None
            if row.get("tool") == INSPECT and row["kind"] == "read":
                basis.update(dict.fromkeys(row["when"]))
        if not alignment:
            open_items = list(dict.fromkeys([*open_items, *material_limits(nodes, basis or open_items)]))
        outcome = "needs_input" if alignment else "limited" if open_items else "complete"
        return {"text": answer, "outcome": outcome, "limits": open_items, "refs": list(basis)}

    def finish_timeout(self):
        """Only independently replayable products can survive a main request timeout."""
        from .application_capacity import require_capacity
        if (not self.timeout_dispatch or not self.claim or self.calls or self.retiring or self.terminal
                or self.supplements or self.cancelled() or SERIES not in self.allowed):
            return None
        state = self.work.journal.load()
        if (not any(n.get("tool") in MEASUREMENTS and n["status"] == "ok" and n["revision"] == state["revision"]
                    for n in state["nodes"].values()) or state["recent"] or state["unresolved"] or direct_guards(state)):
            return None

        def build(nodes):
            keys, body = timeout_report(nodes, self.input)
            require_capacity("answer_bytes", len(body.encode("utf-8")), "native_answer")
            limits = list(dict.fromkeys([*delivery_limits(nodes), *material_limits(nodes, keys)]))
            return dict(text=body, outcome="limited", refs=keys, limits=limits)

        answer = self.work.deliver_timeout(self.claim, self.timeout_dispatch, build)
        self.claim = None
        return answer

    def finish_graph(self, delivery, call_id):
        """The finish call already consumed its decision. Bind the committed graph exactly once."""
        if (self.activate_research is not None or self.verify_graph_delivery is None or self.claim or self.calls
                or self.timeout_dispatch or self.terminal):
            raise InvalidPlan("Graph delivery is not admitted")
        self.verify_graph_delivery(delivery)
        from .answer_layout import decide_reader
        decision = decide_reader(delivery["summary"], core=True, sealed=False, correctable=False)
        require(decision.bundle is not None and not _is_simulated_tool_transcript(decision.bundle.answer),
                "Graph summary differs from its approved reader projection")
        state = self.work.journal.load()
        finish = [key for key, row in state["nodes"].items() if row.get("tool") == "agent_research_finish"
                  and row["status"] == "ok" and row["revision"] == state["revision"]
                  and row["receipt"]["ref"] == call_id]
        require(len(finish) == 1, "Missing unique graph finish receipt")
        answer = self._delivery(state["nodes"], delivery["summary"], False, finish)
        if delivery["outcome"] == "limited":
            answer["outcome"] = "limited"
        # Enforce Material/Staging coverage notices so an unprocessed file
        # preview can never be sealed as a finished graph summary.
        answer = bind_report(state["nodes"], answer, self.input)
        # The checked graph is the application delivery contract. The
        # selected-read shortcut requires a separate scope-covering read.
        self.work.deliver(answer)
        return self.work.journal.load()["result"]["text"]

    def finish(self, answer, *, alignment=False, record=None):
        """Save normalized delivery with explicit findings from this same decision, if any."""
        require(self.timeout_dispatch is None, "The model permit has timed out")
        if self.claim:
            if not alignment:
                state = self.work.journal.load()
                # A fixed coverage notice uses no part of an unsupported
                # draft. The ordinary prose fallback still requires review.
                check_projected_draft(state, answer, final=False)
            records = None
            explicit = []
            if self.terminal:
                declared = self.declared_answer()
                require(not alignment and record is None and declared is not None and answer.strip() == declared.strip(),
                        "Delivery changed after the model decision")
                records, explicit = self.terminal["records"], self.terminal["basis"]
            elif record is not None:
                records = self._record({"record": record}, {}) if isinstance(record, dict) and set(record) == {"findings"} else []
            def build_answer(nodes):
                delivery = self._delivery(nodes, answer, alignment, explicit)
                return bind_report(nodes, delivery, self.input)

            self.work.decide(self.claim, {}, records=records, require_assessments=self.terminal is not None,
                             build_answer=build_answer)
            if self.session_work and not self.updates.received and self._step_counter == 0 and not alignment:
                self.updates.reused_session(self.through, as_step=True)
            self.claim = None
            self.terminal = None
        elif alignment:
            self.work.deliver(self._delivery(self.work.journal.load()["nodes"], answer, alignment))
        else:
            raise RuntimeError("No decision claim for final answer")
        return self.work.journal.load()["result"]["text"]


def delivery_receipt(root, request, answer):
    """Bind the final host journal to the exact native answer, including on restart."""
    task = request.task_id
    workspace = request.managed_workspace or task
    attempt = request.parent_attempt_id
    path = root / "receipts" / "work" / task / "events.sqlite3"
    try:
        state = WorkJournal(path, workspace, attempt, read_only=True).load()
    except sqlite3.Error as error:
        raise ValueError("Cannot verify work delivery") from error
    return _bound_receipt(state, task, workspace, attempt, request.instruction, answer,
                          native=getattr(request, "native_context", None))


def _bound_receipt(state, task, workspace, attempt, instruction, answer, *, native=None):
    from .native_task_context import public_document

    result = state.get("result") or {}
    require(state.get("status") == "done" and task in state["instructions"]
            and result.get("text") == answer and bool(answer.strip()), "Unmatched work delivery")
    nodes = state["nodes"]
    limits = result["limits"]
    work_acceptance.verify(state, nodes, result)
    if state["scope"].get("instruction") == task:
        expected = selected_report(public_document((native or {}).get("work_selection")), instruction,
                                   public_document((native or {}).get("work_inputs")))
        require(state["scope"].get("output_selection") == expected, "Report differs from the admitted selection")
        if expected:
            require(state["scope"].get("work_inputs") == digest(public_document((native or {}).get("work_inputs"))),
                    "Report inputs changed")
    require(set(delivery_limits(nodes)) <= set(limits), "Missing work limits")
    marker = state.get("interruption")
    if marker is not None:
        require(marker.get("reason") == "timeout" and marker.get("model") == "permitted"
                and marker.get("owner") == digest(state["binding"]) and marker.get("through") == state["seq"] - 1
                and state["scope"].get("product_policy") in TIMEOUT_POLICIES,
                "Invalid timeout delivery marker")
    if "product_policy" in state["scope"]:
        if "series_reference" in state["scope"] and state["scope"].get("instruction") == task:
            require(json.loads(state["scope"]["series_reference"]) == series_reference(instruction),
                    "Reference scope does not match the instruction")
        verify_predecessor(state)
    else:
        require(all(row["tool"] == SERIES and json.loads(row["receipt"]["summary"])["schema"] == "sampled-series/1"
                    for row in nodes.values() if row.get("tool") in MEASUREMENTS and row["status"] == "ok"),
                "Missing report policy")
    check_coverage = state["scope"].get("material_policy") in {"material-receipt/2", MATERIAL_POLICY}
    if (result["outcome"] != "needs_input" and not marker and "draft_policy" in state["scope"]
            and "output_read" not in state["scope"]):
        # Final limit notices do not include a model draft. The formal
        # coverage path below checks their exact reader projection.
        check_projected_draft(state, result["text"], final=True)
    require(all(row.get("scope", {}).get("material_policy") == state["scope"].get("material_policy")
                for row in nodes.values() if row["kind"] in {"external", "read"}
                and row.get("scope", {}).get("instruction") == state["scope"].get("instruction")),
            "Material policy differs from the execution scope")
    require(all(row.get("scope", {}).get("product_policy") == state["scope"].get("product_policy")
                for row in nodes.values() if row.get("tool") in MEASUREMENTS
                and row.get("scope", {}).get("instruction") == state["scope"].get("instruction")),
            "Measurement policy differs from the execution scope")
    if "product_policy" in state["scope"] or check_coverage:
        if state["scope"].get("draft_policy") in STAGED_POLICIES:
            require(all(row.get("scope") == state["scope"] and row["revision"] == state["revision"]
                        for row in nodes.values() if row.get("tool") == RANGE and row["status"] == "ok"),
                    "Staged input belongs to a different revision")
        output_key = state["scope"].get("output_read")
        direct = (bool(output_key or "parameter_edit" in state["scope"])
                  and state["model_count"] == 0 and result["outcome"] == "complete")
        if direct:
            count = (2 + len(nodes[output_key]["depends"]) if output_key else
                     2 if "reference_policy" in state["scope"] else 3)
            require(work_acceptance.direct_reply(closed=len(nodes) == count and not limits,
                                                 verdict=result["acceptance"]["verdict"]),
                    "Unverified direct reply")
        if "reported_from" in result:
            require(not direct and not marker and state["scope"].get("product_policy") in REPORT_POLICIES,
                    "Conflicting delivery contracts")
        notice = recovery_notice(state)
        if notice:
            require(not marker and not result["references"] and result["outcome"] == "limited"
                    and result["text"] == notice, "Recovery notice differs from the stopped work")
        elif output_key and not direct:
            require(not marker and not result["references"] and result["outcome"] == "limited"
                    and result["text"] == output_notice(state), "Unverified output notice")
        else:
            verify_report(nodes, result, instruction, policy=state["scope"].get("product_policy", REPORT_POLICY),
                          timed_out=marker is not None, check_coverage=check_coverage, direct=direct)
    if "material_policy" in state["scope"]:
        require(check_coverage or state["scope"]["material_policy"] == "material-receipt/1", "Unknown material policy")
        if result["outcome"] != "needs_input":
            gaps = material_limits(nodes, result["references"] or delivery_limits(nodes))
            require(set(gaps) <= set(limits) and (not gaps or result["outcome"] != "complete"),
                    "Missing material coverage")
    gaps = {}
    for key in limits:
        kind = nodes[key]["kind"]
        gaps[kind] = gaps.get(kind, 0) + 1
    receipt: dict[str, Any] = dict(schema="work-receipt/1", owner=digest([workspace, attempt, task]),
                   revision=state["revision"], through=state["seq"], answer=digest(answer),
                   outcome=result["outcome"], limits=digest(sorted(limits)), gaps=gaps)
    instructions = state["instructions"]
    if any("through" in row or "content" in row for row in instructions.values()):
        require(all({"revision", "through", "content"} <= row.keys() for row in instructions.values()),
                "Incomplete instruction record")
        applied = [dict(id=key, revision=row["revision"], through=row["through"], content=row["content"])
                   for key, row in sorted(instructions.items(), key=lambda item: item[1]["through"])]
        require(applied[0]["id"] == task and applied[0]["content"] == digest([task, instruction])
                and state["binding"]["run"] == attempt and state["binding"]["lease"] == task,
                "Work instruction belongs to a different request")
        receipt.update(schema="work-receipt/2", applied=applied)
    if "acceptance" in result:
        require("applied" in receipt, "Scope assessment needs applied instructions")
        receipt.update(schema="work-receipt/3", acceptance=result["acceptance"])
    return receipt


def eligible(config):
    runtime = config.get("researchRuntime", {})
    return (not config.get("inventoryOnly") and config.get("input", {}).get("kind") == "text"
            and runtime.get("deepResearch") is False and not config.get("missionTools") and not config.get("debugTools")
            and (not runtime.get("isolatedTaskExecution") or runtime.get("adaptiveAgentLoop") is True))


def configure_work(root, request, config, gateway, cancelled, *, storage=None, read_plan=None, requirements=None):
    """Only an explicitly selected interactive aligned instruction uses this path."""
    native = getattr(request, "native_context", None) or {}
    if "work_selection" in native:
        from .native_task_context import public_document
        from .work_selection import compile_selection
        require(read_plan is None and requirements is None and native.get("work_mode") == "aligned",
                "Conflicting work selection")
        read_plan, requirements = compile_selection(public_document(native["work_selection"]),
            request.instruction, config.get("resourceReferences", ()))
    if not config.get("alignment") or not eligible(config):
        require(read_plan is None and requirements is None, "Cannot apply a host contract outside the work runtime")
        return None
    policy = config["applicationPolicy"]
    tools = [name for name in policy["allowed_tools"] if name != SHOW]
    if config.get("context", {}).get("messages") and "agent_runtime_tools" not in tools:
        tools.append("agent_runtime_tools")
    if {"read", "bash"}.intersection(tools) and "agent_observation_read" not in tools:
        tools.append("agent_observation_read")
    if ({"bash", "agent_resource_open"} <= set(tools) and config.get("resourceReferences")
            and config.get("resourceReferencePath") and SERIES not in tools):
        tools.append(SERIES)
    config["applicationPolicy"] = {**policy, "allowed_tools": tools}
    port = NativeWork(root=root, request=request, config=config, gateway=gateway, cancelled=cancelled,
                      storage=storage, read_plan=read_plan, requirements=requirements)
    config["workRuntime"] = {"schema": SCHEMA}
    if "session_work" in native and "agent_runtime_tools" in tools:
        config["workRuntime"]["history"] = "index"
    config["modelRequestPool"] = dict(MODEL_REQUEST_POOL_POLICY)
    if SHOW in port.allowed:
        tools.append(SHOW)
    config["applicationPolicy"] = {**policy, "allowed_tools": [*tools, "agent_work"]}
    return port
