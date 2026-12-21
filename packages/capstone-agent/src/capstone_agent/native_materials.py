"""Bound material views and delivery checks for the private general executor."""

import json
from pathlib import Path
import re

from capability_agent.runtime.work_graph import digest, require


OPEN = "agent_resource_open"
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
        if row.get("tool") == OPEN and (item := outline.get("material")) and item["coverage"] == "preview":
            selected[key] = _source(item)
        if row.get("tool") == "bash":
            programs.update(_source(item) for item in outline.get("program_inputs", ()))
    gaps = [key for key, source in selected.items() if source not in programs]
    if not basis and not gaps:
        observed = [(row["observed_at"], key) for key, row in nodes.items()
                    if row.get("observed_at") is not None and row["status"] != "invalidated"]
        if observed:
            last = max(observed)[0]
            gaps.extend(key for seq, key in observed if seq == last and (
                nodes[key].get("tool") in DISCOVERY or
                nodes[key]["kind"] == "external" and nodes[key]["status"] == "error"
                and nodes[key].get("tool") in {OPEN, RANGE, "bash", "read", "write", "edit"}))
    return gaps
