"""Read-only case discovery and capability projection on an authorized thread gateway."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import math
import re

from .data_gateway_mcp import GatewayError
from .grid_case_policy_generated import admit_case_action
from .grid_source_topology import EXCHANGE_SECONDS

CASE_KINDS = ("topology", "branch", "section", "full")
KNOWN_ENGINES = ("pandapower", "pypsa")
ALL_ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc", "claim_full_operating_case")


def _require(condition: bool) -> None:
    if not condition:
        raise GatewayError("gateway_connection_input_invalid")


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _timestamp(raw: object) -> str:
    _require(isinstance(raw, str) and 0 < len(raw) <= 64)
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


def _capability_tier(kind: str, pf_ready: bool, real_pf_ready: bool) -> str:
    if kind == "full" and real_pf_ready:
        return "full_operating_case"
    if kind == "topology" or (kind != "section" and not pf_ready):
        return "topology_only"
    return "local_experiment"


def project_case(row: object, kind: str, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    _require(isinstance(row, dict) and row.get("kind") == kind)
    demo_only = row.get("demo_only")
    pf_ready = row.get("power_flow_ready")
    real_pf_ready = row.get("real_power_flow_ready")
    _require(all(type(flag) is bool for flag in (demo_only, pf_ready, real_pf_ready)))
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
    preview = row.get("preview")
    _require(isinstance(preview, dict))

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
        values = preview.get("measured")
        _require(
            _number(preview.get("vn_kv"))
            and preview["vn_kv"] > 0
            and isinstance(values, list)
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
                    contracts = await exact_fn([name], catalog)
                if isinstance(contracts, dict) and isinstance(contracts.get(name), dict):
                    input_schema = contracts[name].get("inputSchema")
    if isinstance(input_schema, dict):
        props = input_schema.get("properties")
        if isinstance(props, dict):
            return props
    return {}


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
    filtered_call = {k: v for k, v in call_args.items() if not schema_props or k in schema_props}

    async with asyncio.timeout(EXCHANGE_SECONDS):
        reply = await access.client.call(name, filtered_call, catalog)
    _require(isinstance(reply, dict))
    packet = reply.get("structuredContent")
    _require(isinstance(packet, dict))
    data = packet.get("data")
    _require(isinstance(data, dict))
    _require(
        not reply.get("isError")
        and packet.get("status") == "ok"
        and data.get("schema") == "national-grid-products/1"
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
    }
