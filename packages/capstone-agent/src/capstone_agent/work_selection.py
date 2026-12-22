"""Application-owned selection of read-only work. No tool, path or grant comes from a client."""

from copy import deepcopy
import json
import math
import re

from capability_agent.runtime import work_acceptance
from capability_agent.runtime.work_graph import InvalidPlan, digest, identifier, require, text

SCHEMA = "work-selection/1"
REPORT_SCHEMA = "work-selection/2"
_FIELDS = {"id", "start", "quote", "resource_id", "version", "sha256", "operation", "parameters"}


def supported(binding, selection):
    from .native_work import SCHEMA as WORK_SCHEMA

    capability = (binding or {}).get("capability") or {}
    return (capability.get("work_runtime", {}).get("schema") == WORK_SCHEMA
            and capability.get("work_selection_schema") == SCHEMA
            and (selection.get("schema") == SCHEMA or
                 selection.get("schema") == REPORT_SCHEMA and capability.get("work_report_schema") == REPORT_SCHEMA)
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


def checked_selection(value, *, instruction=None, resources=None, attached=None):
    """Check at message admission, resource freeze, and before creating a Work."""
    report = isinstance(value, dict) and value.get("schema") == REPORT_SCHEMA
    require(isinstance(value, dict) and (
            value.keys() == {"schema", "requirements"} and value["schema"] == SCHEMA or
            report and value.keys() == {"schema", "requirements", "delivery"} and value["delivery"] == "report")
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
        if report:
            require(len(value["requirements"]) == 1 and row["operation"] == "series" and start == 0
                    and (instruction is None or quote == instruction)
                    and (attached is None or attached == [] or attached == [identity])
                    and all(row["parameters"].get(k) == v for k, v in series_reference(quote).items()),
                    "Report requires one full selected calculation")
    return deepcopy(value)


def report_stamp(requirement, instruction, source, parameters):
    """Bind the application choice without storing another copy of the instruction."""
    return digest([REPORT_SCHEMA, "report", requirement, digest(instruction), source, parameters])


def selected_report(selection, instruction, inputs):
    if not selection or selection.get("schema") != REPORT_SCHEMA:
        return None
    require(isinstance(inputs, dict) and inputs.get("schema") == "work-inputs/1"
            and isinstance(inputs.get("attached"), list), "Missing report input selection")
    item, = checked_selection(selection, instruction=instruction, attached=inputs["attached"])["requirements"]
    source = dict(id=item["resource_id"], version=item["version"], sha256=item["sha256"])
    return report_stamp("require_" + digest(item["id"])[:32], instruction, source, item["parameters"])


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


def plan_references(plan, requirements, products, materials):
    """Remove redundant preparation only for selections with one verified source.

    A preview that was itself selected remains a separate read. A different
    consumer of the same input also keeps its own dependency.
    """
    from .native_materials import OPEN, SERIES, result_ref

    index = {row["id"]: row for row in plan}
    retained = {rule["read"] for rule in requirements}
    bindings, replaced = {}, set()
    for key, row in index.items():
        if row["tool"] != SERIES or len(row["depends"]) != 1:
            continue
        dependency, = row["depends"]
        source = index.get(dependency)
        if not source or source["tool"] != OPEN:
            continue
        resource = source["arguments"]["resource_id"]
        args = row["arguments"]
        matches = [p for p in products if p["source"]["id"] == resource and materials.admits(p["source"])]
        if len(matches) > 1:
            options = {k: v for k, v in args.items() if k not in {"input", "fresh"}}
            matches = [p for p in matches if p["options"] == options]
        if len(matches) != 1 or materials.variables.get(resource) != args["input"]:
            continue
        bindings[key] = result_ref(matches[0])
        replaced.add(dependency)
        index[key] = dict(row, depends=[])
    retained.update(key for row in index.values() for key in row["depends"])
    return [row for key, row in index.items() if key not in replaced - retained], bindings


# Parse a closed quantity notation only after a series operation is chosen.
# The notation alone cannot choose an operation or an input.
_QUANTITY = r"([0-9]{1,9}(?:\.[0-9]{1,9})?)"
_TRAILING = re.compile(
    rf"(?:(?:只看|仅看|只分析|仅分析|分析|取)?最后|(?:(?:use|analy[sz]e) (?:the )?)?last )\s*"
    rf"{_QUANTITY}\s*(?:秒|s|sec|seconds?)", re.I)
_BAND = re.compile(rf"(?:频带|band)\s*[:：]?\s*{_QUANTITY}\s*(?:-|–|至|到|to)\s*{_QUANTITY}\s*(?:Hz|赫兹)", re.I)


def series_reference(instruction):
    """Return literal scope fields. Compound natural-language requests need explicit selection."""
    windows, bands = [], []
    for line in instruction.splitlines():
        item = line.strip().rstrip("。.!！").strip()
        if match := _TRAILING.fullmatch(item):
            windows.append(float(match[1]))
        elif match := _BAND.fullmatch(item):
            bands.append([float(match[1]), float(match[2])])
    bounds = {}
    if len(windows) == 1 and windows[0] > 0:
        bounds["last_seconds"] = _canonical_number(windows[0])
    if len(bands) == 1 and 0 <= bands[0][0] < bands[0][1] <= 500000:
        bounds["band_hz"] = [_canonical_number(v) for v in bands[0]]
    return bounds


def _canonical_number(value):
    return int(value) if value.is_integer() else value


def single_parameter(instruction):
    """A whole command assigns one field. Embedded quantities carry no implicit action."""
    if len(instruction) > 256 or len(instruction.splitlines()) != 1:
        return {}
    item = instruction.strip().rstrip("。.!！").strip()
    if not (_TRAILING.fullmatch(item) or _BAND.fullmatch(item)):
        return {}
    return series_reference(instruction)


def parameter_edit(instruction, *, products, inputs, resources, planned, settled):
    """Only a previously selected read can be revised. Never import its grant or result."""
    update = single_parameter(instruction)
    if not work_acceptance.can_amend(planned=planned, current=inputs == {"schema": "work-inputs/1", "attached": []},
                                     settled=settled, unique=len(products) == 1, edit=len(update) == 1):
        return None
    product, = products
    source = product["source"]
    origin = json.dumps({k: product[k] for k in ("source", "proof", "options")},
                        ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if len(origin) > 1024:
        return None
    item = dict(id="parameter", start=0, quote=instruction, operation="series",
                parameters={**product["options"], **update}, resource_id=source["id"],
                version=source["version"], sha256=source["sha256"])
    try:
        plan, required = compile_selection(dict(schema=SCHEMA, requirements=[item]), instruction, resources)
    except InvalidPlan:
        # A stale source or incompatible parameter cannot drive a new read.
        return None
    return plan, required, origin


def series_action(proposed, bounds, *, comparison, clock=None):
    """Bind reference coverage before granting a model-selected calculation.

    Additional views can narrow a default interval, but cannot replace or
    expand a user-selected one. Application-selected reads use their own
    exact parameters and never pass through this projection.
    """
    require(isinstance(proposed, dict) and ("input" not in proposed or isinstance(proposed["input"], str)
            and re.fullmatch(r"CAPSTONE_INPUT_[1-9][0-9]*", proposed["input"])), "Invalid series source")
    _series_parameters({k: v for k, v in proposed.items() if k != "input"})
    chosen = dict(proposed)
    if not comparison:
        for key in ("band_hz", "last_seconds", "columns"):
            chosen.pop(key, None)
        if clock:
            chosen.pop("sample_rate_hz", None)
            chosen["time_column"] = clock["time_column"]
    chosen.update(bounds)
    _series_parameters({k: v for k, v in chosen.items() if k != "input"})
    return chosen
