"""Private host side of the state-driven native turn.

The SDK can propose edits and ask for dispatch. Only the owning host can bind
instruction text, task identity, tool receipts, provider IDs and delivery.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from capability_agent.runtime.work_graph import Grant, InvalidPlan, digest, identifier, require, text
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work, delivery_limits, direct_guards, handoff_view, recovery_view

from .answer_presentation import CLOSE, OPEN, AnswerPresentationError, public_answer
from .native_model_request_pool import MODEL_REQUEST_POOL_POLICY
from .data_gateway_relay import work_query_label
from .data_gateway_mcp import measurement_review
from .application_capacity import limits
from .native_tool_composition import COMPOSITION_POLICY
from .general_pi_storage import request_hash
from .reader_update import ReaderUpdates, clean_label
from .ste_vocabulary import first_sentence

SCHEMA = "capstone-native-work/2"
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
        cleaned["data"] = {k: v for k, v in cleaned["data"].items() if k not in _NOISE_DATA_KEYS}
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


def _gateway_view(source, arguments, call_id, preview):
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
        document = {"truncated": True, **{k: v for k, v in outline.items() if k != "view_prefixes"},
                    "notice": "Read omitted fields from the saved observation."}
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


def _selected_work(storage, request, config, source_revision):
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
            or not source.get("thread_id") or not (context.get("task_handoff_selected") is True or alignment)):
        return None
    task = "pi-" + sha256((previous + "\0conversation").encode()).hexdigest()
    from .native_task_context import public_document
    native = public_document(request.native_context or {})
    policy = native.get("policy") if isinstance(native, dict) else None
    if not isinstance(native, dict) or not isinstance(policy, dict):
        return None
    try:
        thread = (context.get("business_context") or {}).get("workspace_id")
        if not alignment and not _frozen_source(native, source, thread):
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
                    or prior.get("work_mode") != "aligned"
                    or prior.get("gateway_binding") != native.get("gateway_binding")
                    or not set(prior["policy"]["allowed_tools"]) <= set(policy["allowed_tools"])):
                return None
            path = storage.root / "work" / task / "events.sqlite3"
            if not path.is_file():
                return None
            state = WorkJournal(path, workspace, previous, read_only=True).load()
        if (not state or state["binding"]["run"] != previous or state["binding"]["lease"] != task
                or state["binding"]["session"] != source["thread_id"] or state["binding"]["source"] != source_revision):
            return None
        if alignment and not _continues_question(state, record, native, source, alignment, thread):
            return None
        recovery = recovery_view(state)
        historical = {"historical_only": True, "source_attempt": previous,
                      **handoff_view(state["nodes"]), "prior_stage": state["status"],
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
        if alignment:
            # A short selection alone cannot describe what the user wanted.
            # Keep the accepted instruction separate from untrusted results.
            historical["response_kind"] = "selection" if alignment.get("decisions") else "clarification"
            instruction = state["instruction"]
            if len(instruction) <= 4096:
                historical["instruction"] = instruction
            else:
                historical["instruction_excerpt"] = instruction[:2048] + "…" + instruction[-2048:]
                historical["instruction_incomplete"] = True
        return (dict(work_id=state["work_id"], run=previous, revision=state["revision"], through=state["seq"],
                     digest=digest(historical)), historical, direct_guards(state))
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

    def __init__(self, *, root: Path, request, config, gateway, cancelled, storage):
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
        self.publication = {name: g.version for name, g in self.resources.items()}
        hashes = config.get("dataGateway", {}).get("catalog", {}).get("tool_hashes", {})
        self.publication.update({name: hashes[name] for name in self.gateway_names & self.allowed})
        self.index = {}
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
        self.measurement_checks = {}
        self.input = config["input"]["text"]
        self.sequence = 0
        self.claim = None
        self.terminal: dict[str, Any] | None = None
        self.last_reply = None
        self.last_hash = None
        self.workspace = request.managed_workspace or request.task_id
        self.storage, self.request = storage, request
        self.session = (config.get("context", {}).get("business_context") or {}).get("workspace_id") or self.task
        self.source = digest([config.get("dataGateway", {}).get("catalog", {}).get("revision"),
                              config.get("resourceReferences", []),
                              config.get("domainTools", {}).get("catalog", {}).get("revision")])
        self.permission = digest([self.workspace, self.session, sorted(self.allowed), request.parent_attempt_id,
                                  config.get("dataGateway", {}).get("catalog", {}).get("tool_hashes", {})])
        directory = root / "receipts" / "work" / self.task
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        journal = WorkJournal(directory / "events.sqlite3", self.workspace, self.attempt,
                              write_budget=storage.work_write_budget if storage else None)
        self.work = Work(journal, self.access,
                         max_reads=COMPOSITION_POLICY["max_calls"], max_models=MODEL_REQUEST_POOL_POLICY["max_requests"])
        prior = _selected_work(storage, request, config, self.source)
        self.predecessor = prior[0] if prior else None
        self.session_work = None if self.predecessor else _same_session_work(storage, request, config, self.source)
        revision = self.work.instruct(self.task, self.input, scope={"instruction": self.task}, expected=0,
                                      predecessor=self.predecessor, prior_direct=prior[2] if prior else None)
        self.updates = ReaderUpdates(self.task, self.attempt, self.input, revision)
        gk = config.get("gatewayKnowledge")
        if isinstance(gk, dict) and isinstance(gk.get("hits"), dict):
            self.updates.prior_loaded(gk["hits"], gateway_label=gk.get("gateway_label"), through=1)
        self._shared_prefixes = _shared_catalog_prefixes(config)
        self._zh = bool(re.search(r"[\u3400-\u9fff]", self.input))
        self._wake_reason = "instruction"
        self._step_counter = 0
        self._last_limited_step: int | None = None
        self._active_steps: dict[int, dict[str, Any]] = {}
        self._call_to_step: dict[str, int] = {}
        self._planned_step_meta: dict[str, int] = {}
        self._call_started_ms: dict[str, int] = {}

    def access(self):
        if self.cancelled():
            return None
        grants = dict(self.resources)
        if self.gateway_names:
            grants.update(self.gateway.work_grants(self.task, self.allowed & self.gateway_names))
            if INSPECT in self.publication and self.index:
                grants[INSPECT] = Grant(INSPECT_VERSION, None, self._can_inspect, reusable=True)
        return Access(self.session, self.attempt, self.task, self.permission, self.source, grants, self.publication)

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
        """Only called after the application acknowledges an actual user frame."""
        if identity in self.supplements:
            require(self.supplements[identity] == content, "Instruction changed")
            return
        merged = self.input + "\n" + "\n".join(
            f"User update ({key}): {value}" for key, value in {**self.supplements, identity: content}.items())
        self.work.instruct(identity, merged, scope={"instruction": identity},
                           expected=self.work.snapshot()["revision"])
        self.supplements[identity] = content
        self.measurement_checks.clear()
        self.updates.applied(identity, content, self.work.snapshot())
        # The old transports can still drain. Their receipts stay in the
        # original host trace and cannot enter the new decision.
        self.retiring.update(self.calls)
        self.calls.clear()
        self.index.clear()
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

    def _dispatch(self, *, during=None):
        calls = self.work.dispatch(self.capacity, during=during)
        now_ms = int(time.time() * 1000)
        for call in calls:
            self.calls[call["request"]] = dict(call)
            self._call_started_ms[call["request"]] = now_ms
            step_no = self._planned_step_meta.pop(call["id"], None)
            if step_no is not None and step_no in self._active_steps:
                step = self._active_steps[step_no]
                step["pending_nodes"].discard(call["id"])
                step["pending_calls"].add(call["request"])
                self._call_to_step[call["request"]] = step_no
        return calls

    def _next(self):
        route = self.work.next(self.capacity)
        if route["action"] == "execute":
            return {"action": "execute", "calls": self._dispatch()}
        if route["action"] == "model":
            selected = _selected_work(self.storage, self.request, self.config, self.source) if self.predecessor else None
            previous = selected[1] if selected and selected[0] == self.predecessor else None
            options = None
            if (self.config.get("thinInitialContext") and self.gateway_names
                    and self.config["dataGateway"].get("onDemandTools")):
                options = self.gateway.work_options(self.task, self.allowed & self.gateway_names)
            claim = self.work.claim(capacity=self.capacity, historical=previous, capabilities=options, managed=True)
            packet = claim["view"]
            self.through = packet["through"]
            self.pending = bool(packet["decision_need"]["pending"])
            self.index = {key: packet["index"][key] for key in packet["eligible_refs"]}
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
            review = self._measurement_review()
            return {"action": "model", **claim, **({"session_work": self.session_work} if self.session_work else {}),
                    **({"measurement_review": review} if review else {})}
        if route["action"] == "wait" and self.claim:
            raise RuntimeError("Check the original model request before resuming")
        if route["action"] == "limited":
            return {**route, "through": self.work.snapshot()["seq"]}
        return route

    def finish_limit(self, route):
        """The host owns this receipt. Never publish a rejected model draft."""
        require(not self.claim and not self.calls and not self.terminal, "Work is still running")
        reason = route["reason"]
        require(reason == "model_budget", "Unknown work limit")
        message = "本次任务已达到模型调用上限，尚未完成全部要求。"
        message += "已保存此前的执行记录。可在本会话补充资料或调整要求后继续。"
        return self.work.finish_limit(message, expected=route["through"], capacity=self.capacity)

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
            else:
                raise InvalidPlan("Unknown reference. Use eligible_refs for evidence, diagnostic_refs for failures. "
                                  "Omit optional findings that have no current basis.")
        return {"refs": list(verified), **({"diagnostics": list(failures)} if failures else {})}

    def _edits(self, proposal):
        """Normalize work intent before the single atomic graph edit."""
        changes = proposal.get("changes", [])
        require(isinstance(changes, list) and all(isinstance(item, dict) and item.get("tool") != INSPECT
                for item in changes), "Use inspect for stored fields")
        edits = [{"version": 0, **item} for item in changes]
        for edit in edits:
            if "tool" not in edit:
                continue
            # Some providers include the read discriminant and default state
            # from the common schema. Neither can assert an outcome.
            if edit.get("kind") == "read":
                edit.pop("kind")
            if edit.get("status") == "planned":
                edit.pop("status")
            if "text" in edit and "purpose" not in edit:
                edit["purpose"] = edit.pop("text")
        prefix = str(self.through)
        questions = proposal.pop("questions", [])
        require(isinstance(questions, list) and len(questions) <= 8, "Invalid questions")
        for question in questions:
            require(isinstance(question, dict) and set(question) == {"id", "text"}, "Invalid question")
            key, label = identifier(question["id"]), text(question["text"])
            if key in self.questions:
                require(self.questions[key] == label, "Use a versioned edit to change a question")
                continue
            edits.append(dict(id=key, version=0, kind="question", status="open", text=label))
        findings = proposal.pop("findings", [])
        require(isinstance(findings, list) and len(findings) <= 16, "Invalid findings")
        identities = set()
        for i, finding in enumerate(findings):
            require(isinstance(finding, dict) and not finding.keys() - {"id", "text", "status", "refs", "answers", "resolves"},
                    "Invalid finding")
            key = identifier(finding.get("id", f"f{prefix}_{i}"))
            require(key not in identities, "Use a distinct id for each finding")
            identities.add(key)
            links = self._links(finding.get("refs", []))
            status = ("supported" if not links.get("diagnostics")
                      and all(self.index[k]["status"] == "ok" for k in links["refs"]) else "limited")
            item = dict(status=finding.get("status", status), text=text(finding.get("text")), **links,
                        **({"targets": finding["answers"]} if "answers" in finding else {}),
                        **({"resolves": finding["resolves"]} if "resolves" in finding else {}))
            if key in self.basis:
                require(self.basis[key] == item, "Use a new finding id for a changed assessment")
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
            require(isinstance(selection, dict) and "observation_ref" not in selection,
                    "Only the host can bind an observation")
            key = selection.get("node")
            require(isinstance(key, str) and key in self.index and
                    not any(edit.get("id") == key for edit in edits), "Select an existing unchanged source node")
            key = self.index[key].get("source_node", key)
            require(key in self.index and not any(edit.get("id") == key for edit in edits),
                    "Select a current unchanged original")
            source = self.index[key]
            args = {k: v for k, v in selection.items() if k != "node"}
            if "pointers" in args and isinstance(args["pointers"], list) and len(args["pointers"]) == 1 and (
                    "pointer" not in args and args.keys() & {"offset", "limit", "fields"}):
                args["pointer"] = args.pop("pointers")[0]
            if "pointers" not in args:
                args.setdefault("pointer", "")
                if args.keys() & {"offset", "limit"}:
                    args.setdefault("offset", 0)
                    args.setdefault("limit", 20)
            args["observation_ref"] = source.get("outline", {}).get("observation_ref")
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
        require(set(payload) == {"request", "calls", "proposal", "delivery_call"}
                and payload["request"] == self.claim and self.claim and self.terminal is None
                and payload["calls"] == [] and not self.calls and not self.pending,
                "Finish only after reviewing all operations, with no other calls")
        choice = payload["proposal"]
        # A terminal choice has no next operation. Redundant direction and
        # reader hints must not start work or publish late progress.
        require(isinstance(choice, dict) and "deliver" in choice and not choice.keys() - {"deliver", "basis", "findings", "questions",
                "addresses", "reader", "decision"} and ("basis" in choice or "findings" in choice),
                "Use deliver with only assessments or basis")
        answer = text(choice["deliver"], 262144)
        # The field already declares a delivery. An exact envelope adds no
        # decision. Never discard prose outside it or guess between answers.
        if answer.strip().startswith(OPEN) and answer.strip().endswith(CLOSE):
            try:
                answer = public_answer(answer.strip())
            except AnswerPresentationError as error:
                raise InvalidPlan("Give one complete answer") from error
        require("<capstone-" not in answer and "</capstone-" not in answer,
                "Give the answer without control tags")
        require(not _is_metadata_delivery(answer),
                'deliver must contain the reader-facing answer text in the user language, '
                'not JSON metadata such as {"basis": [...]}; put node ids in basis or findings.')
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
        require(isinstance(proposal, dict) and not proposal.keys() - {"changes", "wait", "focus", "history",
                                                                      "decision", "basis", "findings", "inspect", "advance",
                                                                      "execute", "recheck", "questions", "addresses"}
                and isinstance(calls, list) and len(calls) <= 128, "Invalid work response")
        if proposal and calls:
            require(not proposal.keys() & {"focus", "history", "wait"},
                    "Focus, history and wait run without concurrent tool calls")
        proposal = dict(proposal)
        step_decision_text = None
        if isinstance(payload.get("record"), dict) and isinstance(payload["record"].get("decision"), str):
            step_decision_text = payload["record"]["decision"]
        elif isinstance(proposal.get("decision"), str):
            step_decision_text = proposal["decision"]
        # A short explanation of a selected operation is optional. A
        # versioned change, explicit dependency or read target is part of
        # the plan and must still pass as submitted.
        annotations = {"decision", "basis", "findings", "questions", "addresses"}
        if ("record" not in payload and annotations.intersection(proposal)
                and not proposal.keys() - annotations - {"advance", "execute", "inspect"}
                and (calls or any(proposal.get(k) for k in ("advance", "execute", "inspect")))):
            record = {k: proposal.pop(k) for k in annotations if k in proposal}
            payload = dict(payload, record=record)
        records = self._record(payload, proposal)
        if proposal.keys() & {"changes", "decision", "basis", "findings", "questions", "addresses",
                              "inspect", "advance", "execute"}:
            proposal["changes"] = self._edits(proposal)
        external = []
        for call in calls:
            require(isinstance(call, dict) and set(call) - {"original_fingerprint", "purpose", "scope"} == {"id", "tool", "fingerprint"},
                    "Invalid tool binding")
            call_id = text(call["id"], 128)
            require(text(call["tool"], 256) in self.allowed, "Tool not admitted")
            require(call_id not in self.calls and not call_id.startswith("read-"), "Duplicate tool identity")
            external.append(dict(id=f"t{self.through}_{len(external)}",
                                 tool=text(call["tool"], 256), request=call_id,
                                 fingerprint=text(call["fingerprint"], 128)))
            if "original_fingerprint" in call:
                external[-1]["original_fingerprint"] = text(call["original_fingerprint"], 128)
            if isinstance(call.get("purpose"), str) and call["purpose"].strip():
                external[-1]["purpose"] = text(call["purpose"], 240)
        if any(c["tool"] == "agent_align_checkpoint" for c in external):
            require(len(external) == 1 and not self.calls, "Wait for outstanding reads before asking the user")
        selection = self.work.decide(self.claim, proposal, external=external, records=records)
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
            self.calls[row["request"]] = row
            if row["request"] in self.early_errors:
                self.event(self.early_errors.pop(row["request"]))
        self.claim = None
        return {"accepted": True}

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
        if operation == "next" and not payload:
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
        elif operation == "choose":
            try:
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
            return
        if event.get("type") == "tool_execution_start":
            # Pi emits start before validation for the first call of a batch.
            # Match the display hints only after the host accepts that call.
            key = (event.get("toolCallId"), event.get("toolName"))
            selection = _inspection(key[1], event.get("args"))
            if selection is None and isinstance(event.get("args"), dict):
                if key[1] in self.gateway_names:
                    selection = {"query_excerpt": _sample(work_query_label(event["args"]), 420)}
                elif key[1] in {"read", "write", "edit"} and isinstance(event["args"].get("path"), str):
                    selection = {"selection_excerpt": _sample({"path": event["args"]["path"]}, 240)}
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
            if name not in self.gateway_names and (name == "bash" or (failed and name in {"read", "edit", "write"})):
                prior_excerpt = outline.get("selection_excerpt") if isinstance(outline, dict) else None
                preview, outline = _workspace_preview(result, preview or _result_text(result), self.task_directory,
                                                      failed=failed, tool=name)
                if prior_excerpt is not None:
                    outline = {**(outline or {}), "selection_excerpt": prior_excerpt}
            elif name in self.domain_names and not failed:
                domain_outline = _domain_tool_outline(result)
                if domain_outline is not None:
                    outline = {**(outline or {}), **domain_outline}
            summary = _summary(result, call_id, preview)
            if name in self.gateway_names and failed:
                denoised_lines = []
                for line in summary.splitlines():
                    try:
                        parsed_err = json.loads(line)
                    except ValueError:
                        parsed_err = None
                    denoised_lines.append(
                        _compact(_denoise_gateway_value(parsed_err)) if isinstance(parsed_err, dict) else line
                    )
                summary = "\n".join(denoised_lines)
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
        if admitted and name in self.gateway_names and source:
            check = measurement_review(source)
            if check:
                self.measurement_checks[call_id] = check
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
        # Activation establishes availability only. A plain reply after
        # loading contracts must not implicitly certify a result. A model
        # can still answer a catalog question by citing the load itself.
        if not alignment and not basis and not open_items:
            observed = {key: row for key, row in nodes.items() if row.get("observed_at") is not None}
            latest = max((row["observed_at"] for row in observed.values()), default=None)
            open_items = [key for key, row in observed.items()
                          if row["observed_at"] == latest and row.get("tool") == "agent_tool_load"]
        outcome = "needs_input" if alignment else "limited" if open_items else "complete"
        return {"text": answer, "outcome": outcome, "limits": open_items, "refs": list(basis)}

    def _measurement_review(self):
        if not self.measurement_checks:
            return None
        checks = self.measurement_checks.values()
        analyses = [c for c in checks if c.get("analysis")]
        intervals = sorted({n for c in (analyses or checks) for n in c.get("minutes", ())})
        # Explicit numeric cadence avoids a redundant review. Other forms are
        # left to the model. Never change arguments or infer a tool from text.
        instruction = next(reversed(self.supplements.values()), self.input)
        unconfirmed = [n for n in intervals if n > 1 and not re.search(
            rf"(?<![\d.]){n}\s*(?:分钟|mins?\b|minutes?\b)", instruction, re.IGNORECASE)]
        return {"empty": any(c.get("empty") for c in checks), "intervals": unconfirmed[:6],
                "has_minute_samples": bool(analyses) and all(c["minutes"] == [1] for c in analyses)
                                      or not analyses and 1 in intervals}

    def _delivery_notice(self, nodes, open_items):
        review = self._measurement_review()
        if not review:
            return ""
        if any(self.measurement_checks.get((nodes[k].get("receipt") or {}).get("ref"), {}).get("empty")
               for k in open_items):
            return ("部分取数在所用参数下返回零点，覆盖范围未核实，不能据此判定源端无数据。"
                    if self._zh else "Some queries returned no samples for the supplied parameters. "
                    "Coverage is unverified. This does not establish that the source has no data.")
        if review["intervals"] and not review["has_minute_samples"]:
            periods = ", ".join(map(str, review["intervals"]))
            return (f"采样间隔为 {periods} 分钟。样本极值只适用于这些采样时刻，采样间的峰值可能被漏掉。"
                    if self._zh else f"Sample intervals in minutes include {periods}. "
                    "Sample extrema can miss peaks between observations.")
        return ""

    def finish(self, answer, *, alignment=False, record=None):
        """Save normalized delivery with explicit findings from this same decision, if any."""
        if self.claim:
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
                nonlocal answer
                delivery = self._delivery(nodes, answer, alignment, explicit)
                notice = "" if alignment else self._delivery_notice(nodes, delivery["limits"])
                if notice:
                    rendered = notice + "\n\n" + answer
                    if len(rendered.encode()) <= limits.answer_bytes:
                        answer = delivery["text"] = rendered
                return delivery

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
        return answer


def eligible(config):
    runtime = config.get("researchRuntime", {})
    return (not config.get("inventoryOnly") and config.get("input", {}).get("kind") == "text"
            and runtime.get("deepResearch") is False and not config.get("missionTools") and not config.get("debugTools")
            and (not runtime.get("isolatedTaskExecution") or runtime.get("adaptiveAgentLoop") is True))


def configure_work(root, request, config, gateway, cancelled, *, storage=None):
    """Only an explicitly selected interactive aligned instruction uses this path."""
    if not config.get("alignment") or not eligible(config):
        return None
    policy = config["applicationPolicy"]
    tools = list(policy["allowed_tools"])
    if config.get("context", {}).get("messages") and "agent_runtime_tools" not in tools:
        tools.append("agent_runtime_tools")
    if {"read", "bash"}.intersection(tools) and "agent_observation_read" not in tools:
        tools.append("agent_observation_read")
    config["applicationPolicy"] = {**policy, "allowed_tools": tools}
    port = NativeWork(root=root, request=request, config=config, gateway=gateway, cancelled=cancelled, storage=storage)
    config["workRuntime"] = {"schema": SCHEMA}
    config["modelRequestPool"] = dict(MODEL_REQUEST_POOL_POLICY)
    config["applicationPolicy"] = {**policy, "allowed_tools": [*tools, "agent_work"]}
    return port
