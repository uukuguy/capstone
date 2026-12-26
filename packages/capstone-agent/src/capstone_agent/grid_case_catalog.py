"""Read-only case discovery and capability projection on an authorized thread gateway."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from inspect import isawaitable
import math
import re
from typing import TypeGuard

from .data_gateway_mcp import GatewayError
from .grid_case_policy_generated import admit_case_action
from .grid_source_topology import EXCHANGE_SECONDS
from .national_features_policy_generated import admit_feature_case_linkage

CASE_KINDS = ("topology", "branch", "section", "station_equivalent", "full")
DEFAULT_SUPPORTED_CASE_KINDS = ("topology", "branch", "section", "full")
KNOWN_ENGINES = ("pandapower", "pypsa")
ALL_ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc", "claim_full_operating_case")
_LOCAL_PATH_RE = re.compile(
    r"(?:^|[\s'\"(])(?:file://|~/|/(?:Users|home|var|tmp|etc|opt|srv|private|Volumes)/|[A-Za-z]:\\|\.\./)"
)


def _require(condition: bool) -> None:
    if not condition:
        raise GatewayError("gateway_connection_input_invalid")


def _record(value: object) -> dict:
    if not isinstance(value, dict):
        raise GatewayError("gateway_connection_input_invalid")
    return value


def _items(value: object) -> list:
    if not isinstance(value, list):
        raise GatewayError("gateway_connection_input_invalid")
    return value


def _number(value: object) -> TypeGuard[int | float]:
    try:
        return (type(value) is int or type(value) is float) and math.isfinite(value)
    except OverflowError:
        return False


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _non_negative_int(value: object) -> bool:
    return type(value) is int and value >= 0


def _safe_text(value: object, max_len: int = 256, *, disallow_local_path: bool = False) -> str:
    if not isinstance(value, str):
        raise GatewayError("gateway_connection_input_invalid")
    text = value.strip()
    _require(0 < len(text) <= max_len and not any(ord(c) < 32 or ord(c) == 127 for c in text))
    if disallow_local_path:
        _require(_LOCAL_PATH_RE.search(text) is None)
    return text


def _timestamp(raw: object) -> str:
    if not isinstance(raw, str) or not 0 < len(raw) <= 64 or re.search(r"[.,][0-9]{7}", raw):
        raise GatewayError("gateway_connection_input_invalid")
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        raise GatewayError("gateway_connection_input_invalid") from None
    _require(
        stamp.utcoffset() == timedelta(hours=8)
        and stamp.second == 0
        and stamp.microsecond == 0
    )
    return stamp.isoformat()


def _iso_timestamp(raw: object) -> str:
    if not isinstance(raw, str) or not 0 < len(raw) <= 64 or re.search(r"[.,][0-9]{7}", raw):
        raise GatewayError("gateway_connection_input_invalid")
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise GatewayError("gateway_connection_input_invalid") from None
    _require(stamp.utcoffset() is not None)
    return stamp.isoformat()


def _project_library_topology(entry: object, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    entry = _record(entry)
    case_id = entry.get("case_id")
    grid_id = entry.get("grid_id")
    name = entry.get("name")
    real_pf_ready = entry.get("real_power_flow_ready", False)
    _require(
        isinstance(case_id, str)
        and re.fullmatch("[0-9a-f]{64}", case_id) is not None
        and isinstance(grid_id, str)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", grid_id) is not None
        and isinstance(name, str)
        and 0 < len(name.strip()) <= 160
        and real_pf_ready is False
    )
    clean_name = _safe_text(name, max_len=160, disallow_local_path=True)
    obs_time = _iso_timestamp(entry.get("observation_time"))
    allowed_actions = [
        action
        for action in ALL_ACTIONS
        if admit_case_action(True, "topology", False, False, False, False, False, False, action)
    ]
    return {
        "case_id": case_id,
        "name": clean_name,
        "grid": clean_name,
        "kind": "topology",
        "observation_time": obs_time,
        "demo_only": False,
        "power_flow_ready": False,
        "real_power_flow_ready": False,
        "engines": [],
        "capability_tier": "topology_only",
        "model_ref": f"grid:{grid_id}",
        "allowed_actions": allowed_actions,
    }


def _capability_tier(kind: str, pf_ready: bool, real_pf_ready: bool) -> str:
    if kind == "station_equivalent":
        return "station_equivalent_experiment"
    if kind == "full" and real_pf_ready:
        return "full_operating_case"
    if kind == "topology" or (kind != "section" and not pf_ready):
        return "topology_only"
    return "local_experiment"


def project_case(row: object, kind: str, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    row = _record(row)
    _require(row.get("kind") == kind)
    demo_only = row.get("demo_only")
    pf_ready = row.get("power_flow_ready")
    real_pf_ready = row.get("real_power_flow_ready")
    if type(demo_only) is not bool or type(pf_ready) is not bool or type(real_pf_ready) is not bool:
        raise GatewayError("gateway_connection_input_invalid")
    _require(demo_only is False)
    _require(not (real_pf_ready and (not pf_ready or demo_only)))
    _require(
        all(
            isinstance(row.get(f), str) and 0 < len(row[f]) <= 160
            for f in ("name", "grid", "case_id", "observation_time")
        )
    )
    _require(
        re.fullmatch("[0-9a-f]{64}", row["case_id"]) is not None
        and re.fullmatch(r"[\w·（）().-]+", row["grid"]) is not None
    )
    engines = row.get("engines", [])
    _require(isinstance(engines, list) and all(isinstance(e, str) and e in KNOWN_ENGINES for e in engines))
    _require(len(set(engines)) == len(engines))
    preview = _record(row.get("preview"))

    out: dict = {
        "case_id": row["case_id"],
        "name": row["name"],
        "grid": row["grid"],
        "kind": kind,
        "observation_time": _timestamp(row["observation_time"]),
        "demo_only": demo_only,
        "power_flow_ready": pf_ready,
        "real_power_flow_ready": real_pf_ready,
        "engines": list(engines),
        "capability_tier": _capability_tier(kind, pf_ready, real_pf_ready),
    }
    raw_quality = quality if isinstance(quality := row.get("quality"), dict) else {}
    for qkey in ("injection_verified", "thermal_rating_verified"):
        raw_flag = row[qkey] if qkey in row else raw_quality.get(qkey)
        if raw_flag is not None:
            _require(type(raw_flag) is bool)
            out[qkey] = raw_flag

    if kind == "branch":
        _require(pf_ready is True and len(engines) >= 1)
        for key in ("ends", "node_ids"):
            ids = preview.get(key)
            _require(
                isinstance(ids, list)
                and len(ids) == 2
                and all(isinstance(i, str) and re.fullmatch(r"[0-9]{1,40}", i) for i in ids)
                and ids[0] != ids[1]
            )
        values = _items(preview.get("measured"))
        _require(
            _number(preview.get("vn_kv"))
            and preview["vn_kv"] > 0
            and len(values) == 2
            and all(isinstance(v, list) and len(v) == 4 and all(_number(i) for i in v) for v in values)
        )
        out.update(
            ends=list(preview["ends"]),
            node_ids=list(preview["node_ids"]),
            vn_kv=preview["vn_kv"],
            measured=[list(v) for v in values],
        )
    elif kind == "section":
        _require(_positive_int(preview.get("member_count")) and _number(preview.get("reported")))
        out.update(member_count=preview["member_count"], reported=preview["reported"])
    elif kind == "topology":
        _require(pf_ready is False and real_pf_ready is False)
        model_ref = preview.get("model_ref")
        _require(isinstance(model_ref, str) and 0 < len(model_ref) <= 256)
        out["model_ref"] = model_ref
        for stat_key in ("station_count", "branch_count"):
            if stat_key in preview:
                _require(_positive_int(preview[stat_key]))
                out[stat_key] = preview[stat_key]
    elif kind == "station_equivalent":
        _require(pf_ready is True and real_pf_ready is False and len(engines) >= 1)
        stations = _items(preview.get("stations"))
        _require(1 <= len(stations) <= 128)
        projected_stations = [
            _safe_text(station, max_len=160, disallow_local_path=True) for station in stations
        ]
        buses = preview.get("buses")
        lines = preview.get("lines")
        voltage_kv = preview.get("voltage_kv")
        boundaries = preview.get("boundaries")
        _require(
            _positive_int(buses)
            and _positive_int(lines)
            and _number(voltage_kv)
            and voltage_kv > 0
            and _non_negative_int(boundaries)
        )
        projected_preview: dict = {
            "stations": projected_stations,
            "buses": buses,
            "lines": lines,
            "voltage_kv": voltage_kv,
            "boundaries": boundaries,
        }
        model_ref_raw = preview.get("model_ref") if "model_ref" in preview else row.get("model_ref")
        if model_ref_raw is not None:
            model_ref = _safe_text(model_ref_raw, max_len=256, disallow_local_path=True)
            out["model_ref"] = model_ref
            projected_preview["model_ref"] = model_ref
        out["preview"] = projected_preview
        for meta_key in ("series_code", "analysis"):
            raw_val = row.get(meta_key)
            if raw_val is not None:
                out[meta_key] = _safe_text(raw_val, max_len=160, disallow_local_path=True)
        if "series_version" in row and row["series_version"] is not None:
            raw_ver = row["series_version"]
            if _positive_int(raw_ver):
                out["series_version"] = str(raw_ver)
            else:
                out["series_version"] = _safe_text(raw_ver, max_len=160, disallow_local_path=True)
        if "reference_case" in row and row["reference_case"] is not None:
            _require(type(row["reference_case"]) is bool)
            out["reference_case"] = row["reference_case"]
        raw_limits = row.get("limitations") if row.get("limitations") is not None else row.get("model_scope")
        if raw_limits is not None:
            if isinstance(raw_limits, str):
                out["limitations"] = _safe_text(raw_limits, max_len=1000, disallow_local_path=True)
            else:
                _require(isinstance(raw_limits, list) and len(raw_limits) <= 32)
                out["limitations"] = [
                    _safe_text(item, max_len=500, disallow_local_path=True)
                    for item in raw_limits
                ]
    else:
        _require(kind == "full" and pf_ready is True and real_pf_ready is True and len(engines) >= 1)
        if "model_ref" in preview:
            _require(isinstance(preview["model_ref"], str) and 0 < len(preview["model_ref"]) <= 256)
            out["model_ref"] = preview["model_ref"]
        for stat_key in ("bus_count", "branch_count"):
            if stat_key in preview:
                _require(_positive_int(preview[stat_key]))
                out[stat_key] = preview[stat_key]

    has_admitted_engine = any(engine in admitted_engines for engine in engines)
    allowed_actions = [
        action
        for action in ALL_ACTIONS
        if admit_case_action(
            True, kind, demo_only, pf_ready, real_pf_ready, False,
            bool(engines), has_admitted_engine, action,
        )
    ]
    out["allowed_actions"] = allowed_actions
    return out


async def _tool_input_schema_properties(access, name: str, tool: dict, catalog: dict) -> dict:
    input_schema = tool.get("inputSchema")
    if input_schema is None:
        client = getattr(access, "client", None)
        cached_fn = getattr(client, "cached_exact_contracts", None)
        if callable(cached_fn):
            contracts = cached_fn([name], catalog)
            if isinstance(contracts, dict) and isinstance(contracts.get(name), dict):
                input_schema = contracts[name].get("inputSchema")
        if input_schema is None and "progressive" in catalog:
            exact_fn = getattr(client, "exact_contracts", None)
            if callable(exact_fn):
                async with asyncio.timeout(EXCHANGE_SECONDS):
                    pending = exact_fn([name], catalog)
                    if not isawaitable(pending):
                        raise GatewayError("gateway_connection_input_invalid")
                    contracts = await pending
                if isinstance(contracts, dict) and isinstance(contracts.get(name), dict):
                    input_schema = contracts[name].get("inputSchema")
    if isinstance(input_schema, dict):
        props = input_schema.get("properties")
        if isinstance(props, dict):
            return props
    return {}


def _declared_case_kinds(schema_props: dict) -> list[str] | None:
    case_kind_schema = schema_props.get("case_kind")
    if not isinstance(case_kind_schema, dict):
        return None
    raw_enum = case_kind_schema.get("enum")
    if not isinstance(raw_enum, list):
        return None
    declared: list[str] = []
    for item in raw_enum:
        if isinstance(item, str) and item in CASE_KINDS and item not in declared:
            declared.append(item)
    return declared if declared else None


def _supported_case_kinds(schema_props: dict, requested_kind: str) -> list[str]:
    declared = _declared_case_kinds(schema_props)
    if declared is not None:
        supported = list(declared)
        if requested_kind not in supported:
            supported.append(requested_kind)
        return supported
    supported: list[str] = list(DEFAULT_SUPPORTED_CASE_KINDS)
    if requested_kind == "station_equivalent" and "station_equivalent" not in supported:
        supported.insert(supported.index("full"), "station_equivalent")
    return supported


async def case_page(access, args, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    _require(isinstance(args, dict))
    allowed_keys = {"kind", "page", "grid", "history_at"}
    _require({"kind", "page"} <= set(args) <= allowed_keys)
    _require(args["kind"] in CASE_KINDS and type(args["page"]) is int and 1 <= args["page"] <= 10000)

    call_args: dict = {"case_kind": args["kind"], "page_index": args["page"], "page_size": 50}
    if "grid" in args and args["grid"] is not None:
        _require(isinstance(args["grid"], str) and re.fullmatch(r"[\w·（）().-]{1,160}", args["grid"]) is not None)
        call_args["grid"] = args["grid"]
    if "history_at" in args and args["history_at"] is not None:
        call_args["history_at"] = _timestamp(args["history_at"])

    catalog = access.catalog
    _require(isinstance(catalog, dict) and isinstance(catalog.get("tools"), dict))
    names = [k for k, v in catalog["tools"].items() if isinstance(v, dict) and v.get("name") == "list_national_grid_cases"]
    _require(len(names) == 1)
    name = names[0]
    tool = catalog["tools"][name]
    annotations = tool.get("annotations")
    _require(
        isinstance(annotations, dict)
        and annotations.get("readOnlyHint") is True
        and annotations.get("destructiveHint") is False
        and bool(catalog.get("tool_hashes", {}).get(name))
    )
    schema_props = await _tool_input_schema_properties(access, name, tool, catalog)
    declared_kinds = _declared_case_kinds(schema_props)
    if declared_kinds is not None:
        _require(args["kind"] in declared_kinds)
    filtered_call = {k: v for k, v in call_args.items() if not schema_props or k in schema_props}

    async with asyncio.timeout(EXCHANGE_SECONDS):
        reply = await access.client.call(name, filtered_call, catalog)
    if (
        args["kind"] == "topology"
        and ("grid" in filtered_call or "history_at" in filtered_call)
        and (
            not isinstance(reply, dict)
            or reply.get("isError")
            or not isinstance(reply.get("structuredContent"), dict)
            or reply["structuredContent"].get("status") != "ok"
        )
    ):
        filtered_call.pop("grid", None)
        filtered_call.pop("history_at", None)
        async with asyncio.timeout(EXCHANGE_SECONDS):
            reply = await access.client.call(name, filtered_call, catalog)
    _require(isinstance(reply, dict))
    packet = _record(reply.get("structuredContent"))
    data = _record(packet.get("data"))
    _require(not reply.get("isError") and packet.get("status") == "ok")
    schema = data.get("schema")
    if schema == "national-grid-library/1" and args["kind"] == "topology":
        mounted = _items(data.get("mounted_provinces"))
        all_rows = [_project_library_topology(entry, admitted_engines=admitted_engines) for entry in mounted]
        _require(len({row["case_id"] for row in all_rows}) == len(all_rows))
        if "grid" in call_args:
            all_rows = [row for row in all_rows if row["grid"] == call_args["grid"]]
        if "history_at" in call_args:
            all_rows = [row for row in all_rows if row["observation_time"] == call_args["history_at"]]
        start = (args["page"] - 1) * 50
        end = start + 50
        rows = all_rows[start:end]
        return {
            "cases": rows,
            "more": end < len(all_rows),
            "server_filtered": set(filtered_call) == set(call_args),
            "supported_case_kinds": _supported_case_kinds(schema_props, args["kind"]),
        }
    _require(
        schema == "national-grid-products/1"
        and data.get("case_kind") == args["kind"]
        and isinstance(data.get("cases"), list)
        and len(data["cases"]) <= 50
    )
    rows = [project_case(row, args["kind"], admitted_engines=admitted_engines) for row in data["cases"]]
    _require(len({row["case_id"] for row in rows}) == len(rows))
    if "grid" in call_args and "grid" not in filtered_call:
        rows = [row for row in rows if row["grid"] == call_args["grid"]]
    if "history_at" in call_args and "history_at" not in filtered_call:
        rows = [row for row in rows if row["observation_time"] == call_args["history_at"]]
    next_page = data.get("next_page")
    _require(next_page is None or (type(next_page) is int and next_page == args["page"] + 1))
    return {
        "cases": rows,
        "more": next_page is not None,
        "server_filtered": set(filtered_call) == set(call_args),
        "supported_case_kinds": _supported_case_kinds(schema_props, args["kind"]),
    }


def match_feature_timestamp_to_cases(
    target_timestamp: str,
    cases: list[dict],
    *,
    gateway_bound: bool = True,
) -> dict:
    """Strictly match a verified daily-feature timestamp to historical SGAI cases.

    Never silently substitutes a nearby timestamp. Only admits loading when an
    exact timestamp match exists and ``real_power_flow_ready`` is True.
    """
    target_iso = _iso_timestamp(target_timestamp)
    target_dt = datetime.fromisoformat(target_iso)
    candidates: list[dict] = []
    exact_matches: list[tuple[dict, dict]] = []

    for row in cases:
        if not isinstance(row, dict) or not isinstance(row.get("observation_time"), str):
            continue
        try:
            cand_iso = _iso_timestamp(row["observation_time"])
            cand_dt = datetime.fromisoformat(cand_iso)
        except (GatewayError, ValueError):
            continue
        # Round for display only. A one-microsecond offset is still a different instant.
        delta = (cand_dt - target_dt).total_seconds() / 60.0
        delta_minutes = round(delta, 3) or delta
        raw_quality = quality if isinstance(quality := row.get("quality"), dict) else {}
        injection_verified = row.get("injection_verified", raw_quality.get("injection_verified"))
        thermal_rating_verified = row.get("thermal_rating_verified", raw_quality.get("thermal_rating_verified"))
        entry = {
            "case_id": row.get("case_id"),
            "name": row.get("name"),
            "grid": row.get("grid"),
            "kind": row.get("kind"),
            "observation_time": cand_iso,
            "delta_minutes": delta_minutes,
            "real_power_flow_ready": row.get("real_power_flow_ready") is True,
            "injection_verified": injection_verified if type(injection_verified) is bool else None,
            "thermal_rating_verified": thermal_rating_verified if type(thermal_rating_verified) is bool else None,
        }
        candidates.append(entry)
        if cand_dt == target_dt:
            exact_matches.append((row, entry))

    candidates.sort(key=lambda item: (abs(item["delta_minutes"]), item["observation_time"]))
    # Select a unique, eligible exact case. Never let catalog order break a tie.
    eligible = [(row, entry) for row, entry in exact_matches if row.get("demo_only") is False
                and row.get("power_flow_ready") is True and row.get("real_power_flow_ready") is True]
    if not exact_matches or len(eligible) > 1:
        return {
            "admitted": False,
            "reason": "ambiguous_exact_timestamp_match" if eligible else "no_exact_timestamp_match",
            "target_timestamp": target_iso,
            "case": None,
            "overload_claim_allowed": False,
            "injection_verified": None,
            "thermal_rating_verified": None,
            "candidates": candidates[:16],
        }

    matched_row, matched_entry = (eligible or exact_matches)[0]
    gateway_bound = gateway_bound is True
    demo_only = matched_row.get("demo_only") is not False
    pf_ready = matched_row.get("power_flow_ready") is True
    real_pf_ready = matched_row.get("real_power_flow_ready") is True
    thermal_verified = matched_entry["thermal_rating_verified"] is True

    can_read = admit_feature_case_linkage(
        gateway_bound,
        True,
        demo_only,
        pf_ready,
        real_pf_ready,
        thermal_verified,
        "read_case_for_real_powerflow",
    )
    can_claim_overload = admit_feature_case_linkage(
        gateway_bound,
        True,
        demo_only,
        pf_ready,
        real_pf_ready,
        thermal_verified,
        "claim_overload",
    )
    return {
        "admitted": can_read,
        "reason": "exact_match_ready" if can_read else (
            "gateway_unbound" if not gateway_bound else "case_not_real_power_flow_ready"
        ),
        "target_timestamp": target_iso,
        "case": matched_row if can_read else None,
        "matched_case_id": matched_entry["case_id"],
        "overload_claim_allowed": can_claim_overload,
        "injection_verified": matched_entry["injection_verified"],
        "thermal_rating_verified": matched_entry["thermal_rating_verified"],
        "candidates": candidates[:16],
    }
