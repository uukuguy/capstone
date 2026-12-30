"""Bound material views and delivery checks for the private general executor."""

import csv
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
import math
import os
from pathlib import Path
import re
import stat
from typing import TypedDict

from capability_agent.runtime import work_reference
from capability_agent.runtime.work_graph import digest, require

from .reader_policy import MATERIAL_BINDING_ROUTES, STAGING_ROUTES


OPEN = "agent_resource_open"
SERIES = "agent_series_analyze"
SHOW = "agent_show_saved_result"
MEASUREMENTS = frozenset({SERIES, SHOW})
RANGE = "agent_resource_read"
DISCOVERY = frozenset({"agent_tool_load", "agent_tool_search", "agent_runtime_tools"})
MATERIAL_POLICY = "material-receipt/3"
CHOICE_POLICY = "series-scope-choice/1"
DRAFT_POLICY = "file-draft/4"
STAGED_POLICIES = ("file-draft/3", DRAFT_POLICY)


def _identity(resource):
    return dict(id=resource["resource_id"], version=resource["version"], sha256=resource["sha256"])


def _source(material):
    return material["id"], material["version"], material["sha256"]


def preview_clock(preview):
    """Identify one explicit datetime column in complete preview records.

    Never infer units for numeric counters. This hint cannot authorize a read
    or establish a sample rate. The computation checks every time step.
    """
    text = preview.get("text")
    if not isinstance(text, str) or len(text) > 4096:
        return None
    if preview.get("truncated"):
        text = text.rpartition("\n")[0]
    header = text.partition("\n")[0]
    try:
        rows = list(csv.reader(StringIO(text), delimiter=max((",", "\t", ";"), key=header.count), strict=True))
    except csv.Error:
        return None
    if (len(rows) < 5 or not 2 <= len(rows[0]) <= 64
            or any(len(r) != len(rows[0]) for r in rows[1:])):
        return None
    possible = []
    for i, column in enumerate(zip(*rows[1:]), 1):
        if not all(re.match(r"^\d{4}[-/]\d\d[-/]\d\d[T _]\d\d:\d\d", v.strip()) for v in column):
            continue
        try:
            ts = [datetime.fromisoformat(v.strip().replace("/", "-", 2).replace("_", "T", 1)) for v in column]
            steps = {b - a for a, b in zip(ts, ts[1:])}
        except (TypeError, ValueError, OverflowError):
            return None
        if len(steps) != 1:
            return None
        micros = round(steps.pop().total_seconds() * 1_000_000)
        if micros <= 0:
            return None
        possible.append(dict(source="preview", time_column=i, intervals=len(ts) - 1, step_us=micros))
    return possible[0] if len(possible) == 1 else None


def _confirm_clock(clock, result):
    require(isinstance(clock, dict) and clock.get("source") == "preview"
            and type(clock.get("time_column")) is int and clock["time_column"] == result["time_column"]
            and type(clock.get("intervals")) is int and 3 <= clock["intervals"] < result["source_rows"]
            and type(clock.get("step_us")) is int and clock["step_us"] > 0
            and result.get("time_basis") == "timestamp"
            and math.isclose(result["sample_rate_hz"], 1_000_000 / clock["step_us"], abs_tol=1e-9),
            "The preview clock and the full time axis differ")


class NativeMaterials:
    """Only the host can associate an opened version with a program input."""

    def __init__(self, config, grants, inputs=None):
        self.records = {r["resource_id"]: r for r in config.get("resourceReferences", ())} if grants else {}
        self.root = Path(config.get("resourceInputRoot", "."))
        self.methods = sorted(grants)
        self.historical = {r["resource_id"] for r in config.get("resourceOrigins", ())}
        self.attached = None if inputs is None else tuple(inputs["attached"])
        if self.records and self.attached is not None:
            require(set(self.attached) <= self.records.keys(), "Attached file left the active input directory")
        self.variables = {key: f"CAPSTONE_INPUT_{i}" for i, key in enumerate(self.records, 1)}
        self.bash = "bash" in config["applicationPolicy"]["allowed_tools"]

    def admits(self, source):
        row = self.records.get(source["id"])
        return bool(self.bash and OPEN in self.methods and row and source["id"] not in self.historical
                    and _identity(row) == source)

    def referenced(self, products):
        """An unambiguous existing input can be bound on demand without another preview."""
        if self.attached != () or len(products) != 1 or len(self.records) != 1:
            return []
        source = products[0]["source"]
        if not self.admits(source):
            return []
        return [dict(source, variable=self.variables[source["id"]])]

    def available(self, products=(), nodes=None):
        if not self.records:
            return None
        rows = []
        # Preserve variable identities. Prioritize this submission first, then
        # original user-uploaded inputs ahead of previous_product artifacts,
        # without selecting any operation or source.
        original_inputs = [k for k in self.records if k not in self.historical]
        prior_products = [k for k in self.records if k in self.historical]
        ordered = dict.fromkeys([*(self.attached or ()), *original_inputs, *prior_products])
        for key in list(ordered)[:16]:
            row = self.records[key]
            summary = {k: row[k] for k in ("resource_id", "file_name", "media_type", "version", "size_bytes") if k in row}
            if self.attached is not None:
                summary["attached_here"] = key in self.attached
            rows.append(dict(summary, origin="previous_product" if key in self.historical else "input"))
        directory = dict(available=rows, total=len(self.records), methods=self.methods)
        results = [dict(result_ref=result_ref(item), resource_id=item["source"]["id"],
                        version=item["source"]["version"], parameters=item["options"], tool=SERIES, actions=actions)
                   for item in products if self.admits(item["source"])
                   and (actions := reference_actions(item["proof"], nodes or {}))]
        if results:
            directory["results"] = results
        if attached := self.referenced(products):
            directory["referenced"] = attached
        return directory

    def receipt(self, name, call, result):
        details = result.get("details") or {}
        body = details.get("result") or {}
        require(name in self.methods and details.get("capability") == name and details.get("ok") is True
                and isinstance(body, dict) and body.get("ok") is True, "Invalid material receipt")
        source = body if name == OPEN else body.get("receipt") or {}
        resource = source.get("resource") or {}
        key = resource.get("resource_id", "")
        require(isinstance(key, str) and key in self.records and digest(self.records[key]) == digest(resource),
                "Changed material version")
        args = dict(resource_id=key)
        material = _identity(resource)
        if name == OPEN:
            expected = self.root / "resources" / key / resource["file_name"]
            preview = body.get("preview") or {}
            size, count = resource["size_bytes"], preview.get("bytes_read")
            require(body.get("path") == str(expected) and type(count) is int and 0 <= count <= min(size, 4096)
                    and preview.get("truncated") is (count < size), "Invalid material preview")
            complete = size == count and isinstance(preview.get("text"), str)
            material.update(coverage="text" if complete else "preview", bytes=count)
            if key in self.historical:
                material["historical"] = True
            if clock := preview_clock(preview):
                material["clock"] = clock
            if self.bash:
                material.update(variable=self.variables[key])
            visible = dict(file_name=resource["file_name"], size_bytes=size, preview=preview)
        else:
            args.update(offset=source.get("offset"), length=source.get("length"))
            require(key not in self.historical and type(args["offset"]) is int and type(args["length"]) is int
                    and args["offset"] >= 0 and 0 < args["length"] <= resource["size_bytes"] - args["offset"],
                    "Invalid material range")
            material.update(coverage="range", offset=args["offset"], bytes=args["length"])
            visible = dict(file_name=resource["file_name"], offset=args["offset"], length=args["length"],
                           path=body["path"])
        require(digest(args) == (digest(call["arguments"]) if "arguments" in call else call.get("fingerprint")),
                "Unmatched material request")
        return [json.dumps(visible, ensure_ascii=False, separators=(",", ":"))], {"material": material}

    def bindings(self, command):
        """A binding records the supplied version. It cannot attest to a numeric conclusion."""
        if not self.records or not isinstance(command, str):
            return []
        names = set(re.findall(r"\bCAPSTONE_INPUT_[1-9][0-9]*\b", command))
        matched_ids = {
            key for key in self.records
            if (f"resources/{key}" in command
                or (len(key) >= 12 and re.search(rf"(?<![A-Za-z0-9_-]){re.escape(key)}(?![A-Za-z0-9_-])", command)))
        }
        has_dynamic_prefix = bool(re.search(r"(?<![A-Za-z0-9_])CAPSTONE_INPUT_(?![1-9][0-9]*\b)", command))
        resources_root = str(self.root / "resources")
        stripped_specific = command
        for key in matched_ids:
            stripped_specific = stripped_specific.replace(f"{resources_root}/{key}", "")
        has_input_root = len(self.root.parts) >= 2 and resources_root in stripped_specific
        mode = MATERIAL_BINDING_ROUTES[bool(names), bool(matched_ids), has_dynamic_prefix, has_input_root]
        if mode == "none":
            return []
        if mode == "bulk":
            return [_identity(row) for row in self.records.values()][:32]
        return [
            _identity(self.records[key])
            for key, variable in self.variables.items()
            if variable in names or key in matched_ids
        ][:32]

    def current_bytes(self, source):
        """The new owner must verify its own staged bytes, even on a cache hit."""
        row = self.records.get(source["id"])
        if (not self.bash or not row or OPEN not in self.methods or source["id"] in self.historical
                or _identity(row) != source or not 0 < row["size_bytes"] <= 64 * 1024 * 1024):
            return False
        try:
            root = self.root.resolve(strict=True) / "resources"
            path = root / source["id"] / row["file_name"]
            if (path.resolve(strict=True) != path or path.parent.parent != root
                    or path.parent.name != source["id"] or path.name != row["file_name"]):
                return False
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size != row["size_bytes"]:
                    return False
                checksum, remaining = sha256(), info.st_size
                while remaining:
                    chunk = handle.read(min(1 << 20, remaining))
                    if not chunk:
                        return False
                    checksum.update(chunk)
                    remaining -= len(chunk)
                return not handle.read(1) and checksum.hexdigest() == source["sha256"]
        except (OSError, ValueError, RuntimeError):
            return False


def program_inputs(nodes, bindings, referenced=()):
    available = {_source(item) for row in nodes.values() if row["status"] == "ok"
                 and (item := row.get("receipt", {}).get("outline", {}).get("material")) and "variable" in item}
    available.update(_source(item) for item in referenced)
    return [ref for ref in bindings if _source(ref) in available]


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _check_peaks(item, band, rate, n):
    def bin_number(value, size):
        require(_number(value) and 0 < value and band[0] <= value <= band[1], "Peak outside requested band")
        index = value * size / rate
        require(round(index) >= 1 and math.isclose(index, round(index), abs_tol=1e-8), "Peak between bins")
        return round(index)

    require(isinstance(item.get("label"), str) and re.fullmatch(r"[\w .()/%+-]{0,48}", item["label"]),
            "Unexpected channel label")
    top = bin_number(item["fft_hz"], n)
    if "welch_hz" in item:
        bin_number(item["welch_hz"], min(1024, n))
    if "repeated_peak_hz" in item or "repeated_amplitude" in item:
        require(top < 6 <= bin_number(item.get("repeated_peak_hz"), n)
                and _number(item.get("repeated_amplitude")) and 0 < item["repeated_amplitude"] <= item["amplitude"],
                "Invalid repeated component")


def _check_modes(modes, rate, n):
    if "narrow_hz" in modes or "narrow_rms" in modes:
        edges, rms = modes.get("narrow_hz"), modes.get("narrow_rms")
        require(isinstance(edges, list) and len(edges) == 2 and all(map(_number, edges))
                and 0 < edges[0] < modes["target_hz"] < edges[1] < rate / 2
                and isinstance(rms, list) and len(rms) == 3 and all(_number(v) and v >= 0 for v in rms),
                "Invalid narrow-band window")
    if modes.get("prony") or modes.get("matrix_pencil") or "fit_samples" in modes:
        require(_number(modes.get("fit_rate_hz")) and 0 < modes["fit_rate_hz"] <= rate
                and _number(modes.get("fit_start_s")) and modes["fit_start_s"] >= 0
                and type(modes.get("fit_samples")) is int and 128 <= modes["fit_samples"] <= min(n, 4096)
                and modes["fit_start_s"] + (modes["fit_samples"] - 1) / modes["fit_rate_hz"] <= n / rate
                and all(math.isclose(fit["frequency_hz"], modes["target_hz"], rel_tol=.1)
                        for key in ("prony", "matrix_pencil") if (fit := modes.get(key))),
                "Unmatched fit window or mode")


def _check_replay(replay, rate, n):
    window, hop = round(rate * 10), max(1, round(rate))
    require(16 <= window <= n and type(replay["windows"]) is int and 1 <= replay["windows"] <= 20001
            and replay.get("window_s") == window / rate and replay.get("hop_s") == hop / rate
            and replay.get("confirm_windows") == 3 and replay.get("clear_windows") == 5
            and _number(replay.get("reference")) and replay["reference"] > 0
            and replay.get("confirm_above") == 3 * replay["reference"]
            and replay.get("clear_below") == 1.5 * replay["reference"]
            and _number(replay.get("max_amplitude")) and replay["max_amplitude"] >= replay["reference"]
            and replay.get("final_state") in {"baseline", "watch", "candidate", "confirmed"}, "Invalid replay policy")
    ticks = []
    for name in ("max_at_s", "first_candidate_s", "first_confirmed_s", "first_clear_s"):
        value = replay.get(name)
        if value is None and name != "max_at_s":
            ticks.append(None)
            continue
        require(_number(value), "Invalid replay timestamp")
        tick = (value * rate - window) / hop
        require(math.isclose(tick, round(tick), abs_tol=1e-8) and 0 <= round(tick) < replay["windows"],
                "Timestamp off the replay clock")
        ticks.append(round(tick))
    peak, candidate, confirmed, cleared = ticks
    require((peak == 0) == (replay["max_amplitude"] == replay["reference"])
            and (candidate is not None) == (replay["max_amplitude"] > replay["confirm_above"])
            and (candidate is None or 0 < candidate <= peak)
            and (confirmed is None or candidate is not None and confirmed >= candidate + 2)
            and (cleared is None or confirmed is not None and cleared >= confirmed + 5)
            and (replay["final_state"] == "baseline") == (replay["windows"] == 1)
            and (replay["final_state"] != "candidate" or candidate is not None)
            and (confirmed is None or cleared is not None or replay["final_state"] == "confirmed")
            and (replay["final_state"] != "confirmed" or confirmed is not None),
            "Invalid replay order")


def _verify_series(result, source, options, *, history=False):
    """Independently check the request, units, coverage and finite result."""
    legacy = history and isinstance(result, dict) and result.get("schema") == "sampled-series/1"
    require(isinstance(result, dict) and (legacy or result.get("schema") == "sampled-series/2") and
            result.get("sha256") == source["sha256"] and result.get("checks") == {
                "uniform_time": True, "direct_dft": True}, "Unverified series input")
    require(isinstance(options, dict) and options.keys() <= {
        "input", "time_column", "columns", "band_hz", "sample_rate_hz", "last_seconds", "fresh"
    } and type(options.get("fresh", False)) is bool, "Invalid series options")
    require({"sample_rate_hz", "samples", "source_rows", "band_hz", "signals", "modes"} <= result.keys(),
            "Incomplete series receipt")
    rate, n, count = result["sample_rate_hz"], result["samples"], result["source_rows"]
    require(_number(rate) and 0 < rate <= 1e6 and type(n) is int and type(count) is int and 32 <= n <= count
            and result.get("time_column") == options.get("time_column", 1)
            and result.get("start_row") == count - n + 1 and result.get("welch_samples") == min(1024, n)
            and _number(result.get("coverage_seconds")) and math.isclose(result["coverage_seconds"], n / rate)
            and math.isclose(rate, options.get("sample_rate_hz", rate), rel_tol=1e-5)
            and n == (math.floor(options["last_seconds"] * rate + 1e-8) if "last_seconds" in options else count),
            "Unmatched series coverage")
    band, items = result["band_hz"], result["signals"]
    require(isinstance(band, list) and len(band) == 2 and all(map(_number, band))
            and 0 <= band[0] < band[1] <= rate / 2 and band == options.get("band_hz", [0, rate / 2])
            and isinstance(items, list) and 1 <= len(items) <= 8, "Invalid series analysis window")
    columns = []
    for item in items:
        require(isinstance(item, dict) and type(item.get("column")) is int and 1 <= item["column"] <= 64
                and item["column"] not in columns and item["column"] != result["time_column"]
                and _number(item.get("fft_hz")) and band[0] <= item["fft_hz"] <= band[1] and item["fft_hz"] > 0
                and _number(item.get("amplitude")) and item["amplitude"] > 0
                and ("welch_hz" not in item or _number(item["welch_hz"]) and band[0] <= item["welch_hz"] <= band[1])
                and _number(item.get("band_fraction", 0)) and 0 <= item.get("band_fraction", 0) <= 1,
                "Invalid spectrum")
        if not legacy:
            _check_peaks(item, band, rate, n)
        columns.append(item["column"])
    clocks = [] if legacy else result.get("auxiliary_time_columns")
    excluded = result.get("excluded_columns")
    require(isinstance(excluded, list) and isinstance(clocks, list)
            and all(type(i) is int and 1 <= i <= 64 and i != result["time_column"] and i not in columns for i in excluded)
            and all(type(i) is int and i in excluded for i in clocks)
            and excluded == sorted(set(excluded)) and clocks == sorted(set(clocks))
            and columns == [i for i in options.get("columns", columns) if i not in clocks],
            "Signal selection changed")
    modes = result["modes"]
    require(isinstance(modes, dict) and modes.get("basis") == "offline_estimates" and (legacy or (
            modes.get("column") == columns[0]
            and modes.get("target_hz") == items[0].get("repeated_peak_hz", items[0]["fft_hz"]))),
            "Missing estimate scope")
    for name in ("matrix_pencil", "prony"):
        fit = modes.get(name)
        require(fit is None or isinstance(fit, dict) and _number(fit.get("frequency_hz"))
                and _number(fit.get("damping_ratio")) and abs(fit["damping_ratio"]) <= 1
                and 0 < fit["frequency_hz"] <= rate / 2, "Invalid mode estimate")
    replay = result.get("replay")
    require(replay is None or isinstance(replay, dict) and replay.get("basis") == "illustration_only"
            and (legacy or replay.get("column") == columns[0])
            and replay.get("windows") == 1 + (n - round(rate * 10)) // max(1, round(rate))
            and all(replay.get(k) is None or _number(replay[k]) and 0 < replay[k] <= n / rate
                    for k in ("first_candidate_s", "first_confirmed_s", "first_clear_s")),
            "Invalid replay scope")
    if not legacy:
        _check_modes(modes, rate, n)
        if replay is not None:
            _check_replay(replay, rate, n)


def _program_body(content, details, task, call_id):
    """A graph transport may append its own observation ref after the program output."""
    require(isinstance(content, list) and content and isinstance(content[0], dict)
            and content[0].get("type") == "text" and isinstance(content[0].get("text"), str),
            "Expected one program result")
    if len(content) != 1 or "native_research_source" in details:
        ref = "native-observation:" + task + ":" + sha256(call_id.encode()).hexdigest()
        require(details.get("native_research_source") == {
            "task_id": task, "tool_call_id": call_id, "source_ref": ref
        } and content[1:] == [{"type": "text", "text": "Host observation reference: " + ref}],
                "Invalid program observation reference")
    return content[0]["text"]


class ScopeCandidate(TypedDict):
    offer: dict
    origin: dict
    stamp: str
    route: str


def replacement_scope(materials, inputs, choices, selected, *, settled, bounds) -> ScopeCandidate | None:
    """Offer portable parameters only. An explicit selection binds a new source."""
    if len(choices) != 1 or not materials.attached or len(materials.attached) != 1:
        return None
    original, = choices
    key, = materials.attached
    if key not in materials.records:
        return None
    target = _identity(materials.records[key])
    parameters = {k: v for k, v in original["options"].items() if k in {"last_seconds", "band_hz"}}
    if not parameters or original["source"]["id"] == key:
        return None
    origin = dict(source=target, variable=materials.variables[key], parent=original["proof"]["predecessor"],
                  method=original["proof"]["method"], prior_source=digest(original["source"]), parameters=parameters)
    stamp = digest(["series-scope/1", origin, digest(inputs)])
    name = "scope_" + stamp[:32]
    if selected is not None and selected != name:
        return None
    route = work_reference.replace_source(
        authorized=materials.admits(target), settled=settled,
        compatible=all(parameters.get(k) == v for k, v in bounds.items()),
        unique=len(choices) == len(materials.attached) == 1, selected=selected == name)
    if route == "blocked":
        return None
    offer = dict(resource_id=key, variable=origin["variable"], parameters=parameters, scope_ref=name)
    return ScopeCandidate(offer=offer, origin=origin, stamp=stamp, route=route)


def _prior_ticket(origin):
    """Recover exactly one link without accepting an old ticket as the current one."""
    earlier = dict(origin)
    links = earlier.pop("via", None)
    require(isinstance(links, list) and 1 <= len(links) <= 8
            and all(isinstance(link, str) and re.fullmatch("[0-9a-f]{64}", link)
                    for link in [*links, origin["parent"]])
            and len(set([*links, origin["parent"]])) == len(links) + 1, "Invalid scope history")
    earlier["parent"] = links[-1]
    if len(links) > 1:
        earlier["via"] = links[:-1]
    inputs = dict(schema="work-inputs/1", attached=[] if len(links) > 1 else [origin["source"]["id"]])
    return digest(["series-scope/1", earlier, digest(inputs)])


def resume_binding(origin):
    if "via" not in origin:
        return {}
    return dict(resume_scope=_prior_ticket(origin), resume_target=digest(origin["source"]))


def _check_resume_scope(scope):
    if "resume_target" in scope or "resume_scope" in scope:
        require(scope.get("scope_choice") == CHOICE_POLICY
                and scope.get("work_inputs") == digest(dict(schema="work-inputs/1", attached=[]))
                and all(isinstance(scope.get(k), str) and re.fullmatch("[0-9a-f]{64}", scope[k])
                        for k in ("resume_target", "resume_scope", "replacement"))
                and scope["resume_scope"] != scope["replacement"], "Incomplete resume scope")


def pending_scope(state, depth, old_executor, executor, prior_inputs):
    """Only a held, settled turn with no result may keep its pending parameter choice."""
    scope = state["scope"]
    if "scope_choice" not in scope or not state.get("predecessor"):
        return False
    nodes = state["nodes"]
    result = state["result"]
    settled = (state["status"] == "done" and not state.get("interruption")
               and not state["prior_direct"] and not state["unresolved"] and result["outcome"] == "limited"
               and not result["references"] and (state.get("repair") or {}).get("stage") == "held")
    unchanged = bool(old_executor and executor and old_executor == dict(executor)
                     and scope.get("work_inputs") == digest(prior_inputs) and "parameter_edit" not in scope
                     and scope.get("material_policy") == MATERIAL_POLICY and len(state["instructions"]) == 1)
    # No command, partial payload or evidence moves forward. A known failure
    # cannot authorize repeating a command. Only the original choice survives.
    passive = all(
        r["kind"] == "decision" and r["status"] == "selected" and not r.get("targets") and not r.get("refs")
        or r["kind"] == "external" and r["scope"] == scope and r["revision"] == state["revision"]
        and (r["status"] == "ok" and r.get("tool") in DISCOVERY | {OPEN, RANGE}
             or r["status"] == "error" and r.get("tool") in DISCOVERY | {OPEN, RANGE, "bash"})
        for r in nodes.values())
    return (work_reference.retain(depth, settled=settled, unchanged=unchanged, passive=passive)
            and unresolved_scope(scope, nodes))


def resume_scope(state, earlier, predecessor, materials, inputs, selected, bounds) -> ScopeCandidate | None:
    """Reissue an inert option after checking the immediate sealed predecessor."""
    if (not earlier or earlier.predecessor != state["predecessor"] or earlier.guards or earlier.products
            or not earlier.replacement or earlier.replacement["route"] != "offer"):
        return None
    last = earlier.replacement
    origin = last["origin"]
    source = origin["source"]
    scope = state["scope"]
    links = origin.get("via", [])
    updated = dict(origin, parent=digest(predecessor), via=[*links, origin["parent"]])
    stamp = digest(["series-scope/1", updated, digest(inputs)])
    name = "scope_" + stamp[:32]
    if selected is not None and selected != name:
        return None
    route = work_reference.resume_source(len(links),
        authorized=materials.admits(source), settled=state["status"] == "done" and not state["unresolved"],
        unchanged=last["stamp"] == scope["replacement"] and materials.variables.get(source["id"]) == origin["variable"],
        passive=unresolved_scope(scope, state["nodes"]) and not state["result"]["references"],
        compatible=all(origin["parameters"].get(k) == v for k, v in bounds.items()),
        unique=materials.attached == () and not earlier.products, selected=selected == name)
    if route == "blocked" or _prior_ticket(updated) != last["stamp"]:
        return None
    if resume_binding(origin) != {k: scope[k] for k in ("resume_scope", "resume_target") if k in scope}:
        return None
    return ScopeCandidate(offer=dict(last["offer"], scope_ref=name), origin=updated, stamp=stamp, route=route)


def unresolved_scope(scope, nodes, *, before=None):
    """Opening or inspecting any file leaves the new source's offer intact."""
    _check_resume_scope(scope)
    if "scope_choice" not in scope:
        return False
    require(scope["scope_choice"] == CHOICE_POLICY and scope.get("replacement")
            and scope.get("work_inputs"), "Invalid source selection policy")
    for row in nodes.values():
        if (row.get("scope") != scope or row.get("tool") not in MEASUREMENTS or row["status"] != "ok"
                or before is not None and row["observed_at"] >= before):
            continue
        source, = row["receipt"]["outline"]["program_inputs"]
        if (scope["resume_target"] == digest(source) if "resume_target" in scope else
                digest({"schema": "work-inputs/1", "attached": [source["id"]]}) == scope["work_inputs"]):
            return False
    return True


def series_fingerprint(options, choice=None):
    """Freeze the admitted disposition separately from numerical parameters."""
    return digest([CHOICE_POLICY, choice, options]) if choice is not None else digest(options)


def _verify_scope_choice(row, proof, nodes):
    scope = row["scope"]
    choice = proof.get("scope_choice")
    offered = "scope_choice" in scope and unresolved_scope(scope, nodes, before=row["recorded_at"])
    if not offered:
        require("scope_choice" not in proof and not ("scope_choice" in scope and "replacement" in proof),
                "Unexpected source selection")
        return
    opened = any(r.get("tool") == OPEN and r["status"] == "ok" and r.get("scope") == scope
                 and r["observed_at"] < row["recorded_at"]
                 and r["receipt"]["outline"]["material"].get("variable") == proof["variable"]
                 for r in nodes.values())
    route = work_reference.select_scope(offered=True, selected="replacement" in proof,
                                        independent="replacement" not in proof, opened=opened)
    require(row["kind"] == "external" and route in {"independent", "carried"}
            and choice == {"ticket": scope["replacement"], "route": route}
            and row["fingerprint"] == series_fingerprint(proof["options"], choice),
            "Missing or changed selection of the analysis scope")


def _verify_replacement(row, source, proof):
    from .work_selection import series_action
    ref, scope = proof.get("replacement"), row["scope"]
    require(isinstance(ref, dict) and set(ref) == {"origin", "axis", "scope_ref", "route", "effects"}
            and isinstance(ref["axis"], dict) and isinstance(ref["origin"], dict)
            and set(ref["origin"]) - {"via"} == {"parent", "prior_source", "source", "method", "variable", "parameters"},
            "Missing replacement binding")
    origin = ref["origin"]
    params = origin["parameters"]
    binding = resume_binding(origin)
    require(binding == {k: scope[k] for k in ("resume_scope", "resume_target") if k in scope},
            "Invalid resume binding")
    attached = digest({"schema": "work-inputs/1", "attached": [] if binding else [source["id"]]})
    ticket = digest(["series-scope/1", origin, attached])
    require(row["kind"] == "external" and proof.get("role") == "replacement"
            and not {"revalidation", "repetition", "reference"} & proof.keys()
            and origin["prior_source"] != digest(source) and origin["source"] == source
            and origin["variable"] == proof["variable"] and scope.get("work_inputs") == attached
            and scope.get("replacement") == ticket and ref["scope_ref"] == "scope_" + ticket[:32]
            and ref["route"] == "evaluate", "Invalid replacement source")
    require(isinstance(params, dict) and params and set(params) <= {"last_seconds", "band_hz"}
            and set(ref["axis"]) <= {"time_column"}
            and proof["options"] == series_action(dict(ref["axis"], input=proof["variable"]), params, comparison=False)
            and all(params.get(k) == v for k, v in json.loads(scope["series_reference"]).items())
            and row["fingerprint"] == series_fingerprint(proof["options"], proof.get("scope_choice")),
            "Invalid transferred parameters")
    work_reference.verify_effects("evaluate", ref["effects"])
    return origin


def series_receipt(nodes, call, result, *, task, call_id):
    details = result.get("details") or {}
    variable = details.get("variable")
    require("selection" in details, "Missing series selection")
    args = details["selection"]
    content = result.get("content") or []
    expected = digest(call["arguments"]) if "arguments" in call else call.get("fingerprint")
    require(call["tool"] in MEASUREMENTS and details.get("capability") == call["tool"] and details.get("ok") is True
            and isinstance(args, dict) and series_fingerprint(args, call.get("scope_choice")) == expected,
            "Unmatched calculation")
    opened = {item["variable"]: item for row in nodes.values() if row["status"] == "ok"
              and (item := row.get("receipt", {}).get("outline", {}).get("material")) and "variable" in item}
    binding = "replacement" if "replacement" in call else "reference"
    if call["tool"] == SHOW:
        require(binding == "reference" and call.get("reference", {}).get("operation") == "recall"
                and call.get("report") and call.get("revalidation") and not args.get("fresh"),
                "Only a current saved result can be shown")
    if binding in call:
        require(args.get("input") == variable, "Changed result reference input")
        work_reference.verify_effects(call[binding]["route"], details.get("effects"))
        opened = {variable: call["source"]}
    else:
        require("effects" not in details, "Unselected reference")
    require(variable in opened and (args.get("input") == variable or "input" not in args and len(opened) == 1),
            "Unopened series input")
    source = {key: opened[variable][key] for key in ("id", "version", "sha256")}
    text = _program_body(content, details, task, call_id)
    require(isinstance(text, str) and len(text.encode()) <= 12000, "Series receipt exceeds its budget")
    parsed = json.loads(text)
    _verify_series(parsed, source, args)
    proof = dict(options=args, variable=variable, result_digest=digest(parsed))
    if "scope_choice" in call:
        proof["scope_choice"] = call["scope_choice"]
    if binding in call:
        proof[binding] = dict(call[binding], effects=details["effects"])
    if "series_role" in call:
        proof["role"] = call["series_role"]
        if call["series_role"] == "reference" and (clock := opened[variable].get("clock")):
            _confirm_clock(clock, parsed)
            proof["clock"] = clock
    previous = call.get("revalidation")
    require(details.get("revalidated", False) is (previous is not None), "Unconfirmed reuse")
    if previous:
        require(not args.get("fresh") and proof["result_digest"] == previous["result_digest"],
                "Revalidated calculation changed")
        proof["revalidation"] = previous
    if "repetition" in call:
        require(not previous and args.get("fresh") is True, "Cannot reuse a fresh measurement")
        proof["repetition"] = call["repetition"]
    return [text], dict(program_inputs=[source], calculation=proof)


def _series_source(row, nodes):
    receipt = row["receipt"]
    outline = receipt["outline"]
    proof = outline["calculation"]
    summary = json.loads(receipt["summary"])
    source, = outline["program_inputs"]
    options = proof["options"]
    expected = digest(row["arguments"]) if row["kind"] == "read" else row["fingerprint"]
    materials = [item for node in nodes.values() if node["status"] == "ok" and node.get("tool") == OPEN
                 and node["observed_at"] < row["observed_at"]
                 and (item := node.get("receipt", {}).get("outline", {}).get("material"))
                 and item.get("variable") == proof["variable"] and _source(item) == _source(source)]
    _verify_scope_choice(row, proof, nodes)
    require(series_fingerprint(options, proof.get("scope_choice")) == expected and proof["result_digest"] == digest(summary)
            and options.get("input", proof["variable"]) == proof["variable"]
            and (materials or "reference" in proof or "replacement" in proof),
            "Invalid calculation history")
    _verify_series(summary, source, options, history=True)
    if row.get("tool") == SHOW:
        require("reference" in proof and "replacement" not in proof, "Missing saved result reference")
    if "replacement" in proof:
        _verify_replacement(row, source, proof)
        if "scope_choice" in proof and materials and (clock := materials[-1].get("clock")):
            _confirm_clock(clock, summary)
    elif "reference" in proof:
        _verify_reference(row, source, proof)
    elif row["kind"] == "external" and "series_reference" in row["scope"]:
        from .work_selection import series_action
        earlier = any(
            previous["status"] == "ok" and previous.get("tool") in MEASUREMENTS
            and previous["revision"] == row["revision"] and previous["observed_at"] < row["recorded_at"]
            and previous["receipt"]["outline"]["calculation"]["variable"] == proof["variable"]
            for previous in nodes.values())
        bounds = json.loads(row["scope"]["series_reference"])
        clock = None if earlier else materials[-1].get("clock")
        require(clock == proof.get("clock"), "Unconfirmed time coordinate")
        if clock:
            _confirm_clock(clock, summary)
        require(proof.get("role") == ("comparison" if earlier else "reference")
                and series_action(options, bounds, comparison=earlier, clock=clock) == options,
                "Unconfirmed analysis scope")
    require(not ("revalidation" in proof and "repetition" in proof), "Conflicting calculation history")
    if "revalidation" in proof or "repetition" in proof:
        repeated = "repetition" in proof
        record = proof["repetition" if repeated else "revalidation"]
        require(isinstance(record, dict) and isinstance(record.get("slot"), str)
                and record["slot"].startswith("recheck_") and options.get("fresh", False) is repeated
                and (repeated or record.get("result_digest") == digest(summary))
                and row["scope"].get(record["slot"]) == _stamp(record, source, options),
                "Prior measurement is not bound to this input and method")
    return _source(source)


def uncovered_previews(nodes):
    """A successful command on a different version cannot discharge a preview.

    This is a lower bound on evidence. It does not interpret the user's
    objective or give a program the status of a business authority.
    """
    selected = {}
    programs = set()
    for key, row in nodes.items():
        if row["status"] != "ok":
            continue
        outline = row.get("receipt", {}).get("outline", {})
        if (row.get("tool") == OPEN and (item := outline.get("material")) and item["coverage"] == "preview"
                and not item.get("historical")
                and not (row["kind"] == "read" and row.get("author") == "host" and row.get("host_required")
                         and any(r.get("host_requirement", {}).get("read") == key
                                 and r["status"] == "resolved" for r in nodes.values()))):
            selected[key] = _source(item)
        if row.get("tool") == "bash":
            programs.update(_source(item) for item in outline.get("program_inputs", ()))
        if row.get("tool") in MEASUREMENTS:
            programs.add(_series_source(row, nodes))
    return sorted(key for key, source in selected.items() if source not in programs)


def guidance_only(nodes):
    """A directory, a tool schema or a history page is not a file result."""
    observed = [r for r in nodes.values() if r.get("receipt") and r["status"] != "invalidated"]
    return (any(r.get("tool") in DISCOVERY and r.get("scope", {}).get("material_policy") == MATERIAL_POLICY
                for r in observed)
            and not any(r.get("tool") not in DISCOVERY and r["status"] in {"ok", "partial", "gap", "conflict"}
                        for r in observed))


def staged_ranges(nodes):
    """A file fragment provides a location, not the result of processing it."""
    observations = {k: r for k, r in nodes.items() if r.get("receipt") and r["status"] != "invalidated"
                    and r.get("tool") not in DISCOVERY}
    ranges = {k: r for k, r in observations.items()
              if r.get("tool") == RANGE and r["status"] == "ok" and r["scope"].get("draft_policy") in STAGED_POLICIES}
    if not ranges:
        return "unchanged", []
    same = True
    for row in ranges.values():
        scope = row["scope"]
        item = row["receipt"]["outline"]["material"]
        same &= (bool(scope.get("recheck_0")) and "recheck_1" not in scope and scope.get("series_reference") == "{}"
                 and scope.get("staged_source") == digest([scope["recheck_0"], *_source(item)]))
    route = STAGING_ROUTES[True, len(observations) != len(ranges), same]
    return route, sorted(ranges) if route != "unchanged" else []


def material_limits(nodes, basis):
    gaps = uncovered_previews(nodes)
    gaps.extend(staged_ranges(nodes)[1])
    if guidance_only(nodes):
        gaps.extend(k for k, row in nodes.items() if row.get("tool") in DISCOVERY and row["status"] != "invalidated")
    if not basis and not gaps:
        observed = [(row["observed_at"], key) for key, row in nodes.items()
                    if row.get("observed_at") is not None and row["status"] != "invalidated"]
        if observed:
            last = max(observed)[0]
            gaps.extend(key for seq, key in observed if seq == last and (
                nodes[key].get("tool") in DISCOVERY or
                nodes[key]["kind"] == "external" and nodes[key]["status"] == "error"
                and nodes[key].get("tool") in {OPEN, RANGE, *MEASUREMENTS, "bash", "read", "write", "edit"}))
    return gaps


def _parameters(options):
    # The private variable is a binding in this process. It is not part of
    # the computation. Its exact source is checked independently.
    return {k: v for k, v in options.items() if k not in {"input", "fresh"}}


def _stamp(record, source, options):
    return digest(["calculation-recheck/1", record, source, _parameters(options)])


def result_ref(product):
    """A stable selector within an authenticated chain. It is never a credential."""
    proof = product["proof"]
    return "result_" + digest([proof.get("original", proof["predecessor"]), proof["node"], proof["method"],
                               product["source"], product["options"], proof["result_digest"]])[:32]


def reference_actions(origin, nodes, *, before=None):
    """Use observations from this revision only. No saved body is needed to compare digests."""
    seen = repeated = equal = False
    for row in nodes.values():
        if (row.get("tool") not in MEASUREMENTS or row["status"] != "ok"
                or before is not None and row["observed_at"] >= before):
            continue
        proof = row["receipt"]["outline"]["calculation"]
        if proof.get("revalidation") == origin:
            seen = True
        if proof.get("repetition") == origin:
            repeated = True
            equal = equal or proof["result_digest"] == origin["result_digest"]
    return [op for op in ("recall", "refresh") if work_reference.can_select(
        seen=seen, repeated=repeated, equal=equal, fresh=op == "refresh")]


def current_citation(product, state, eligible):
    """A saved selector can name only an already admitted, identical current observation."""
    origin, name = product["proof"], result_ref(product)
    matches = []
    for key, row in state["nodes"].items():
        if row.get("tool") not in MEASUREMENTS or row["status"] != "ok":
            continue
        outline = row["receipt"]["outline"]
        proof = outline["calculation"]
        if (proof.get("reference", {}).get("result_ref") == name
                and (proof.get("revalidation") == origin or proof.get("repetition") == origin)
                and proof["result_digest"] == origin["result_digest"]):
            matches.append(key)
    require(matches, "No current observation matches this reference")
    key = matches[0]
    row = state["nodes"][key]
    outline = row["receipt"]["outline"]
    route = work_reference.resolve("recall", allowed=key in eligible, unique=len(matches) == 1,
        current=row["revision"] == state["revision"] and row["scope"] == state["scope"],
        matched=outline["program_inputs"] == [product["source"]]
                and _parameters(outline["calculation"]["options"]) == product["options"])
    require(route == "saved", "Select one verified measurement from the current work")
    _series_source(row, state["nodes"])
    return key


def bind_reference(materials, product, operation, selection):
    """Resolve an already selected operation before permitting an SDK call."""
    source, previous, proof = product["source"], product["options"], product["proof"]
    variable = materials.variables.get(source["id"])
    matched = previous == _parameters(selection)
    current = (product["stamp"] == _stamp(proof, source, previous)
               and digest(json.loads(product["body"])) == proof["result_digest"])
    route = work_reference.resolve(operation, allowed=materials.admits(source), current=current,
                                   unique=bool(variable and variable == selection.get("input")), matched=matched)
    require(route != "blocked" and (operation == "refresh") == selection.get("fresh", False),
            "Invalid or stale result reference")
    record = dict(operation=operation, result_ref=result_ref(product), route=route)
    if not matched:
        record.update(origin=proof, parameters=previous)
    bound = dict(material=dict(source, variable=variable), selection=selection, route=route)
    host = dict(reference=record, source=source)
    if route == "saved":
        host["revalidation"] = proof
        bound.update(body=product["body"], variable=variable)
    elif matched:
        host["repetition"] = proof
    return host, bound


def _verify_reference(row, source, proof):
    ref = proof["reference"]
    operation = ref["operation"]
    if row.get("tool") == SHOW:
        require(operation == "recall" and row.get("report") is True and row["kind"] == "external"
                and "revalidation" in proof, "A saved result operation cannot calculate")
    scope = row["scope"]
    options = proof["options"]
    saved = proof.get("revalidation")
    origin = saved or proof.get("repetition") or ref.get("origin")
    policy = scope.get("reference_policy")
    require(isinstance(origin, dict) and policy in (work_reference.POLICY, work_reference.PRIORITY, work_reference.LEGACY)
            and origin.get("slot") in scope, "Missing reference owner")
    previous = ref.get("parameters", _parameters(options))
    stamp = _stamp(origin, source, previous)
    matched = previous == _parameters(options)
    require(scope[origin["slot"]] == stamp and scope.get("bind_" + origin["slot"]) == digest([stamp, proof["variable"]])
            and ref["result_ref"] == result_ref(dict(proof=origin, source=source, options=previous)),
            "Reference does not match the admitted source and method")
    route = work_reference.resolve(operation, allowed=True, current=True, unique=True, matched=matched)
    require(route != "blocked" and ref["route"] == route and (route == "saved") == bool(saved)
            and (operation == "refresh") is options.get("fresh", False)
            and (("repetition" in proof) == (operation == "refresh" and matched))
            and ("origin" in ref) == ("parameters" in ref) == (not matched)
            and options.get("input") == proof["variable"], "Incorrect reference action")
    work_reference.verify_effects(route, ref["effects"])
    if row["kind"] == "external":
        bounds = json.loads(scope["series_reference"])
        if policy == work_reference.POLICY:
            require(("fresh" not in options if row["tool"] == SHOW else type(options.get("fresh")) is bool),
                    "Reference selection must name its operation")
        require(matched and operation in {"recall", "refresh"} and proof.get("role") == "result"
                and all(previous.get(k) == v for k, v in bounds.items()), "Conflicting result reference")
    else:
        require(row["kind"] == "read" and row.get("host_required") and not row["depends"],
                "Reference must be selected by the host")
    return origin


def prior_calculations(state, predecessor, previous_executor, executor, *, recovered=None):
    """Index delivered products, or the exact observations admitted after an exit."""
    if not previous_executor or not executor or dict(executor) != previous_executor:
        return []
    if not all(isinstance(executor.get(k), str) and len(executor[k]) == 64
               for k in ("executor_revision", "runtime_lock_sha256")):
        return []
    nodes = state["nodes"]
    if recovered is not None:
        require(state["status"] == "interrupted" and state["result"] is None, "Expected an interrupted attempt")
        verify_predecessor(state)
        refs = recovered
    else:
        refs = state["result"]["references"]
    eligible = sorted((k for k in refs if k in nodes and nodes[k].get("tool") in MEASUREMENTS
                       and nodes[k]["status"] == "ok" and nodes[k]["receipt"]["ref"] == refs[k]),
                      key=lambda k: (-nodes[k]["observed_at"], k))
    choices = []
    for key in eligible[:8]:
        row = nodes[key]
        receipt = row["receipt"]
        summary = json.loads(receipt["summary"])
        if summary.get("schema") != "sampled-series/2":
            continue
        _series_source(row, nodes)
        outline = receipt["outline"]
        source, = outline["program_inputs"]
        options = _parameters(outline["calculation"]["options"])
        proof = dict(predecessor=digest(predecessor), node=key, method=digest(previous_executor),
                     slot=f"recheck_{len(choices)}", result_digest=digest(summary))
        choices.append(dict(proof=proof, source=source, options=options, body=receipt["summary"],
                            stamp=_stamp(proof, source, options)))
    return choices


def passive_revision(state, depth, previous_executor, executor):
    """A neutral turn can preserve a reference, never a right to use it."""
    scope = state["scope"]
    settled = (state["status"] == "done" and not state.get("interruption")
               and not state["prior_direct"] and not state["unresolved"]
               and state["result"]["outcome"] in {"complete", "limited"})
    unchanged = bool(previous_executor and executor and previous_executor == dict(executor)
                     and state.get("predecessor") and "recheck_0" in scope and "recheck_1" not in scope
                     and scope.get("work_inputs") == digest({"schema": "work-inputs/1", "attached": []})
                     and scope.get("series_reference") == "{}" and "parameter_edit" not in scope
                     and len(state["instructions"]) == 1)
    nodes = state["nodes"]
    previews = uncovered_previews(nodes)
    # Navigation can change the menu but cannot introduce a product or
    # authorize a citation. Check the sealed scope and every affected node.
    navigation = {k for k, r in nodes.items() if r["kind"] == "external" and r["status"] == "ok"
                  and r.get("tool") in DISCOVERY and r.get("receipt") and r["scope"] == scope
                  and r["revision"] == state["revision"] and scope.get("material_policy") == MATERIAL_POLICY}
    directory = (bool(navigation) and state["result"]["outcome"] == "limited"
                 and not state["result"]["references"] and sorted(navigation) == sorted(state["result"]["limits"])
                 and all(k in navigation or r["kind"] == "decision" and r["status"] == "selected"
                         and not r.get("targets") and not r.get("refs") for k, r in nodes.items()))
    stopped = ((state.get("repair") or {}).get("stage") == "held"
               and state["result"]["outcome"] == "limited" and not state["result"]["references"]
               and not state["result"]["limits"] and all(r["kind"] == "decision" and r["status"] == "selected"
                   and not r.get("targets") and not r.get("refs") for r in nodes.values()))
    route, ranges = staged_ranges(nodes)
    staged = (route == "previous" and state["result"]["outcome"] == "limited"
              and not state["result"]["references"] and sorted(state["result"]["limits"]) == ranges
              and all(k in navigation or k in ranges and r["kind"] == "external"
                      and r["scope"] == scope and r["revision"] == state["revision"]
                      or r["kind"] == "decision" and r["status"] == "selected" and not r.get("targets")
                      and set(r["refs"]) <= set(ranges) for k, r in nodes.items()))
    passive = not nodes or stopped or directory or staged or (len(previews) == 1 and state["result"]["outcome"] == "limited"
        and all(k in navigation or r["kind"] == "external" and k in previews or r["kind"] == "finding"
                and r["status"] in {"supported", "limited"} and r["refs"] == previews
                for k, r in nodes.items()))
    return work_reference.retain(depth, settled=settled, unchanged=unchanged, passive=passive)


def relink_calculation(state, earlier, predecessor):
    """Use only the exact predecessor, verified receipt and version indexed when this turn started."""
    if (not earlier or earlier.predecessor != state["predecessor"] or earlier.guards or len(earlier.products) != 1):
        return []
    product, = earlier.products
    if state["scope"]["recheck_0"] != product["stamp"]:
        return []
    for key in [*uncovered_previews(state["nodes"]), *staged_ranges(state["nodes"])[1]]:
        item = state["nodes"][key]["receipt"]["outline"]["material"]
        if _source(item) != _source(product["source"]):
            return []
    old = product["proof"]
    proof = dict(old, original=old.get("original", old["predecessor"]), via=old.get("via", 0) + 1,
                 predecessor=digest(predecessor))
    return [dict(product, proof=proof, stamp=_stamp(proof, product["source"], product["options"]))]


def revalidate_calculation(nodes, call, materials, choices):
    """Only an already committed selection can claim an equivalent computation."""
    if call["tool"] != SERIES or not choices:
        return None
    opened = {item["variable"]: item for row in nodes.values() if row.get("tool") == OPEN and row["status"] == "ok"
              and (item := row.get("receipt", {}).get("outline", {}).get("material")) and "variable" in item}
    selection = digest(call["arguments"]) if "arguments" in call else call["fingerprint"]
    for candidate in choices:
        source = candidate["source"]
        variable = materials.variables.get(source["id"])
        if variable not in opened or _source(opened[variable]) != _source(source):
            continue
        options = candidate["options"]
        alternatives = [dict(options, input=variable)]
        if len(opened) == 1:
            alternatives.append(options)
        repeated = any(selection == digest(dict(args, fresh=True)) for args in alternatives)
        if not repeated and not any(selection in {digest(args), digest(dict(args, fresh=False))}
                                    for args in alternatives):
            continue
        if not materials.current_bytes(source):
            return None
        if repeated:
            # Only the prior identity goes to the host. Never send a cached
            # value to an executor that must run the computation again.
            return dict(repetition=candidate["proof"])
        return dict(proof=candidate["proof"], result=dict(request=call["request"], variable=variable,
                                                         body=candidate["body"]))
    return None


def verify_parameter_edit(state):
    """Replay the host's selected predecessor, amended field, read and instruction anchor."""
    from .work_selection import single_parameter
    scope = state["scope"]
    encoded = scope.get("parameter_edit")
    reads = [(key, row) for key, row in state["nodes"].items() if row.get("tool") == SERIES
             and row["kind"] == "read" and row["revision"] == state["revision"]
             and "parameter_edit" in row["scope"]]
    if encoded is None and not reads:
        return
    require(encoded and len(reads) == 1 and not state["prior_direct"] and state.get("predecessor")
            and scope.get("work_inputs") == digest({"schema": "work-inputs/1", "attached": []})
            and "recheck_1" not in scope, "Ambiguous parameter update")
    key, row = reads[0]
    by_reference = "reference_policy" in scope
    require(row["scope"] == scope and row.get("host_required") and row.get("author") == "host"
            and len(row["depends"]) == (0 if by_reference else 1), "Unbound parameter update")
    origin = json.loads(encoded)
    source, proof, options = origin["source"], origin["proof"], origin["options"]
    require(proof["predecessor"] == digest(state["predecessor"]) and proof["slot"] == "recheck_0"
            and scope["recheck_0"] == _stamp(proof, source, options), "Unbound previous operation")
    update = single_parameter(state["instruction"])
    require(len(update) == 1 and _parameters(row["arguments"]) == {**options, **update}
            and not row["arguments"].get("fresh"), "Incorrect parameter replacement")
    if by_reference:
        require(scope.get("bind_recheck_0") == digest([scope["recheck_0"], row["arguments"].get("input")]),
                "Unbound source reference")
        if row["status"] == "ok":
            ref = row["receipt"]["outline"]["calculation"].get("reference", {})
            require(ref.get("operation") == "calculate" and ref.get("result_ref") == result_ref(origin),
                    "Missing parameter reference")
    else:
        opened = state["nodes"][row["depends"][0]]
        require(opened.get("tool") == OPEN and opened["arguments"] == {"resource_id": source["id"]}
                and opened.get("author") == "host" and opened.get("host_required")
                and opened.get("revision") == state["revision"], "Incorrect parameter dependency")
    if row["status"] == "ok":
        require(_series_source(row, state["nodes"]) == _source(source), "Changed source version")
    rules = [r for r in state["nodes"].values() if r.get("host_requirement", {}).get("read") == key]
    require(len(rules) == 1 and rules[0]["text"] == state["instruction"]
            and rules[0]["host_requirement"]["required"] and not rules[0]["host_requirement"]["withdrawn"]
            and rules[0]["host_requirement"]["instruction"] == scope["instruction"],
            "Parameter instruction is not bound to the read")


def _verify_output(state):
    """Only a closed host computation can use the no-model delivery route."""
    from capability_agent.runtime.work_acceptance import check_output_plan
    from .work_selection import report_stamp

    scope, nodes = state["scope"], state["nodes"]
    if "output_read" not in scope:
        require("output_selection" not in scope, "Missing output target")
        return
    reads = check_output_plan(state)
    key = scope["output_read"]
    row = nodes[key]
    require(not state["model_count"] and row["tool"] == SERIES and row["scope"] == scope
            and ("output_selection" in scope) != ("parameter_edit" in scope)
            and len(reads) == 1 + len(row["depends"]) <= 2, "Invalid output operation")
    if "parameter_edit" in scope:
        return
    if row["depends"]:
        prep = nodes[row["depends"][0]]
        # OPEN is granted for the current resource catalog. Its inputs do
        # not depend on the calculation's time or frequency selection.
        require(prep["tool"] == OPEN and prep["scope"] == {} and set(prep["arguments"]) == {"resource_id"},
                "Invalid report dependency")
    else:
        require("reference_policy" in scope, "Missing report source")
    if row["status"] == "ok":
        identifier, version, sha = _series_source(row, nodes)
        source = dict(id=identifier, version=version, sha256=sha)
        params = {k: v for k, v in row["arguments"].items() if k != "input"}
        rule, = nodes.keys() - reads
        require((not row["depends"] or nodes[row["depends"][0]]["arguments"]["resource_id"] == identifier)
                and scope["output_selection"] == report_stamp(rule, state["instruction"], source, params)
                and scope.get("work_inputs") in {digest(dict(schema="work-inputs/1", attached=attached))
                                                 for attached in ([], [identifier])},
                "Report does not match the selected source and parameters")


def verify_predecessor(state):
    _check_resume_scope(state["scope"])
    _verify_output(state)
    verify_parameter_edit(state)
    replaced = False
    for row in state["nodes"].values():
        if row.get("tool") not in MEASUREMENTS or row["status"] != "ok":
            continue
        proof = row["receipt"]["outline"]["calculation"]
        if row.get("tool") == SHOW:
            require("reference" in proof and "replacement" not in proof, "Invalid saved result")
        _verify_scope_choice(row, proof, state["nodes"])
        if "replacement" in proof or proof.get("role") == "replacement":
            source, = row["receipt"]["outline"]["program_inputs"]
            origin = _verify_replacement(row, source, proof)
            require(not replaced and state.get("predecessor") and origin["parent"] == digest(state["predecessor"])
                    and row["revision"] == state["revision"] and row["scope"] == state["scope"],
                    "Replacement belongs to a different instruction")
            replaced = True
        if "reference" in proof:
            source, = row["receipt"]["outline"]["program_inputs"]
            origin = _verify_reference(row, source, proof)
            if (row["kind"] == "external"
                    and row["scope"].get("reference_policy") in (work_reference.PRIORITY, work_reference.POLICY)):
                require(proof["reference"]["operation"] in reference_actions(
                    origin, state["nodes"], before=row["recorded_at"]), "The reference was already resolved")
            require(state.get("predecessor") and origin["predecessor"] == digest(state["predecessor"])
                    and row["revision"] == state["revision"] and row["scope"] == state["scope"],
                    "Reference belongs to a different revision")
        if row["kind"] == "external" and ("series_reference" in state["scope"] or "role" in proof):
            require(row["revision"] == state["revision"] and "series_reference" in state["scope"]
                    and row["scope"].get("series_reference") == state["scope"]["series_reference"],
                    "Measurement scope is not bound to the current instruction")
        if "revalidation" in proof or "repetition" in proof:
            recheck = proof["repetition" if "repetition" in proof else "revalidation"]
            slot = recheck["slot"]
            require(state.get("predecessor") and recheck["predecessor"] == digest(state["predecessor"])
                    and slot in state["scope"] and row["scope"].get(slot) == state["scope"][slot],
                    "Calculation belongs to a different predecessor")
