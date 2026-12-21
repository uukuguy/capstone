"""Bound material views and delivery checks for the private general executor."""

from hashlib import sha256
import json
import math
from pathlib import Path
import re

from capability_agent.runtime.work_graph import digest, require


OPEN = "agent_resource_open"
SERIES = "agent_series_analyze"
RANGE = "agent_resource_read"
DISCOVERY = frozenset({"agent_tool_load", "agent_tool_search", "agent_runtime_tools"})


def _identity(resource):
    return dict(id=resource["resource_id"], version=resource["version"], sha256=resource["sha256"])


def _source(material):
    return material["id"], material["version"], material["sha256"]


class NativeMaterials:
    """Only the host can associate an opened version with a program input."""

    def __init__(self, config, grants):
        self.records = {r["resource_id"]: r for r in config.get("resourceReferences", ())} if grants else {}
        self.root = Path(config.get("resourceInputRoot", "."))
        self.methods = sorted(grants)
        self.historical = {r["resource_id"] for r in config.get("resourceOrigins", ())}
        self.variables = {key: f"CAPSTONE_INPUT_{i}" for i, key in enumerate(self.records, 1)}
        self.bash = "bash" in config["applicationPolicy"]["allowed_tools"]

    def available(self):
        if not self.records:
            return None
        rows = []
        for key, row in list(self.records.items())[:16]:
            summary = {k: row[k] for k in ("resource_id", "file_name", "media_type", "version", "size_bytes") if k in row}
            rows.append(dict(summary, origin="previous_product" if key in self.historical else "input"))
        return dict(available=rows, total=len(self.records), methods=self.methods)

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
        return [_identity(self.records[key]) for key, variable in self.variables.items() if variable in names][:16]


def program_inputs(nodes, bindings):
    available = {_source(item) for row in nodes.values() if row["status"] == "ok"
                 and (item := row.get("receipt", {}).get("outline", {}).get("material")) and "variable" in item}
    return [ref for ref in bindings if _source(ref) in available]


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _verify_series(result, source, options):
    """Independently check the request, units, coverage and finite result."""
    require(isinstance(result, dict) and result.get("schema") == "sampled-series/1" and
            result.get("sha256") == source["sha256"] and result.get("checks") == {
                "uniform_time": True, "direct_dft": True}, "Unverified series input")
    require(isinstance(options, dict) and options.keys() <= {
        "input", "time_column", "columns", "band_hz", "sample_rate_hz", "last_seconds"
    }, "Invalid series options")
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
        columns.append(item["column"])
    require(columns == options.get("columns", columns), "Signal selection changed")
    modes = result["modes"]
    require(isinstance(modes, dict) and modes.get("basis") == "offline_estimates", "Missing estimate scope")
    for name in ("matrix_pencil", "prony"):
        fit = modes.get(name)
        require(fit is None or isinstance(fit, dict) and _number(fit.get("frequency_hz"))
                and _number(fit.get("damping_ratio")) and abs(fit["damping_ratio"]) <= 1
                and 0 < fit["frequency_hz"] <= rate / 2, "Invalid mode estimate")
    replay = result.get("replay")
    require(replay is None or isinstance(replay, dict) and replay.get("basis") == "illustration_only"
            and replay.get("windows") == 1 + (n - round(rate * 10)) // max(1, round(rate))
            and all(replay.get(k) is None or _number(replay[k]) and 0 < replay[k] <= n / rate
                    for k in ("first_candidate_s", "first_confirmed_s", "first_clear_s")),
            "Invalid replay scope")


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


def series_receipt(nodes, call, result, *, task, call_id):
    details = result.get("details") or {}
    variable = details.get("variable")
    require("selection" in details, "Missing series selection")
    args = details["selection"]
    content = result.get("content") or []
    expected = digest(call["arguments"]) if "arguments" in call else call.get("fingerprint")
    require(details.get("capability") == SERIES and details.get("ok") is True
            and isinstance(args, dict) and digest(args) == expected, "Unmatched calculation")
    opened = {item["variable"]: item for row in nodes.values() if row["status"] == "ok"
              and (item := row.get("receipt", {}).get("outline", {}).get("material")) and "variable" in item}
    require(variable in opened and (args.get("input") == variable or "input" not in args and len(opened) == 1),
            "Unopened series input")
    source = {key: opened[variable][key] for key in ("id", "version", "sha256")}
    text = _program_body(content, details, task, call_id)
    require(isinstance(text, str) and len(text.encode()) <= 12000, "Series receipt exceeds its budget")
    parsed = json.loads(text)
    _verify_series(parsed, source, args)
    return [text], dict(program_inputs=[source], calculation=dict(options=args, variable=variable,
                                                                result_digest=digest(parsed)))


def _series_source(row, nodes):
    receipt = row["receipt"]
    outline = receipt["outline"]
    proof = outline["calculation"]
    summary = json.loads(receipt["summary"])
    source, = outline["program_inputs"]
    options = proof["options"]
    expected = digest(row["arguments"]) if row["kind"] == "read" else row["fingerprint"]
    require(digest(options) == expected and proof["result_digest"] == digest(summary)
            and options.get("input", proof["variable"]) == proof["variable"]
            and any(node["status"] == "ok" and node.get("tool") == OPEN and node["observed_at"] < row["observed_at"]
                    and (item := node.get("receipt", {}).get("outline", {}).get("material"))
                    and item.get("variable") == proof["variable"] and _source(item) == _source(source)
                    for node in nodes.values()), "Invalid calculation history")
    _verify_series(summary, source, options)
    return _source(source)


def material_limits(nodes, basis):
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
                and not (row["kind"] == "read" and row.get("author") == "host" and row.get("host_required")
                         and any(r.get("host_requirement", {}).get("read") == key
                                 and r["status"] == "resolved" for r in nodes.values()))):
            selected[key] = _source(item)
        if row.get("tool") == "bash":
            programs.update(_source(item) for item in outline.get("program_inputs", ()))
        if row.get("tool") == SERIES:
            programs.add(_series_source(row, nodes))
    gaps = [key for key, source in selected.items() if source not in programs]
    if not basis and not gaps:
        observed = [(row["observed_at"], key) for key, row in nodes.items()
                    if row.get("observed_at") is not None and row["status"] != "invalidated"]
        if observed:
            last = max(observed)[0]
            gaps.extend(key for seq, key in observed if seq == last and (
                nodes[key].get("tool") in DISCOVERY or
                nodes[key]["kind"] == "external" and nodes[key]["status"] == "error"
                and nodes[key].get("tool") in {OPEN, RANGE, SERIES, "bash", "read", "write", "edit"}))
    return gaps
