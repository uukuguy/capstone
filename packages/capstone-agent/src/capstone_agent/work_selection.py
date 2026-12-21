"""Application-owned selection of read-only work. No tool, path or grant comes from a client."""

from copy import deepcopy
import math
import re

from capability_agent.runtime.work_graph import digest, identifier, require, text

SCHEMA = "work-selection/1"
_FIELDS = {"id", "start", "quote", "resource_id", "version", "sha256", "operation", "parameters"}


def supported(binding, selection):
    from .native_work import SCHEMA as WORK_SCHEMA

    capability = (binding or {}).get("capability") or {}
    return (capability.get("work_runtime", {}).get("schema") == WORK_SCHEMA
            and capability.get("work_selection_schema") == SCHEMA
            and ("bash" in capability.get("native_builtin_tools", ())
                 or not any(item["operation"] == "series" for item in selection["requirements"])))


def _number(value):
    return type(value) in (float, int) and 0 <= value <= 1e12 and math.isfinite(value)


def _series_parameters(args):
    require(isinstance(args, dict) and not args.keys() - {
        "time_column", "columns", "sample_rate_hz", "last_seconds", "band_hz", "fresh"
    } and type(args.get("fresh", False)) is bool, "Unknown sample selection")
    if "time_column" in args:
        require(type(args["time_column"]) is int and 1 <= args["time_column"] <= 64, "Invalid time column")
    if "columns" in args:
        cols = args["columns"]
        require(isinstance(cols, list) and 0 < len(cols) <= 8 and all(
            type(index) is int and 1 <= index <= 64 and index != args.get("time_column", 1)
            for index in cols) and len(set(cols)) == len(cols), "Invalid series columns")
    for key in ("last_seconds", "sample_rate_hz"):
        if key in args:
            require(_number(args[key]) and args[key] > 0, "Invalid selection bound")
    if "band_hz" in args:
        band = args["band_hz"]
        require(isinstance(band, list) and len(band) == 2 and all(map(_number, band)) and band[0] < band[1]
                and band[1] <= args.get("sample_rate_hz", 1e6) / 2, "Invalid frequency range")


def checked_selection(value, *, instruction=None, resources=None):
    """Check at message admission, resource freeze, and before creating a Work."""
    require(isinstance(value, dict) and value.keys() == {"schema", "requirements"} and value["schema"] == SCHEMA
            and isinstance(value["requirements"], list) and 1 <= len(value["requirements"]) <= 16,
            "Invalid work selection")
    by_id = {}
    for item in resources or ():
        require(item["resource_id"] not in by_id, "Ambiguous source")
        by_id[item["resource_id"]] = item
    keys = set()
    for row in value["requirements"]:
        require(isinstance(row, dict) and row.keys() == _FIELDS and identifier(row["id"]) not in keys,
                "Invalid selection item")
        keys.add(row["id"])
        start, quote = row["start"], text(row["quote"])
        require(type(start) is int and 0 <= start < 2**31 and (
            instruction is None or instruction.startswith(quote, start)), "Unmatched selection quote")
        identity = text(row["resource_id"], 256)
        require(type(row["version"]) is int and 0 < row["version"] < 2**53
                and isinstance(row["sha256"], str) and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                "Invalid selected version")
        if resources is not None:
            require(identity in by_id and all(by_id[identity][key] == row[key] for key in ("version", "sha256")),
                    "Selected input is absent or changed")
        if row["operation"] == "series":
            _series_parameters(row["parameters"])
        else:
            require(row["operation"] == "preview" and row["parameters"] == {}, "Unsupported selected read")
    return deepcopy(value)


def compile_selection(value, instruction, resources):
    """Compile explicit commitments against current grants. Equal dependencies share a node."""
    from .native_materials import OPEN, SERIES

    selected = checked_selection(value, instruction=instruction, resources=resources)
    variables = {r["resource_id"]: f"CAPSTONE_INPUT_{i}" for i, r in enumerate(resources, 1)}
    plan = {}
    requirements = []

    def read(tool, arguments, dependencies):
        identity = "read_" + digest([tool, arguments, dependencies])[:32]
        if identity not in plan:
            plan[identity] = dict(id=identity, version=0, tool=tool, arguments=arguments,
                                  depends=dependencies, required=True)
        return identity

    for item in selected["requirements"]:
        key = item["resource_id"]
        opened = read(OPEN, {"resource_id": key}, [])
        target = opened
        if item["operation"] == "series":
            target = read(SERIES, dict(item["parameters"], input=variables[key]), [opened])
        requirements.append(dict(id="require_" + digest(item["id"])[:32], version=0, start=item["start"],
                                 quote=item["quote"], required=True, read=target))
    return list(plan.values()), requirements
