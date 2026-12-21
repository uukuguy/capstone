"""Application-confirmed commitments. Only journaled host instructions may change them."""
from typing import Any, Literal, TypedDict

from .work_graph import MAX_EDITS, MAX_NODES, digest, identifier, require, text

SCHEMA = "capstone-work-contract/1"


class ContractView(TypedDict):
    schema: str
    revision: int
    through: int
    instruction: str
    source: str
    requirements: dict[str, dict[str, Any]]
    proposals: dict[str, dict[str, Any]]
    uncovered: list[list[int]]
    unlinked: list[list[int]]
    semantic_coverage: Literal["unverified"]


def amend(nodes, edits, *, identity, instruction, revision, through):
    """Apply to the private instruction candidate before its single journal append."""
    require(isinstance(edits, list) and len(edits) <= MAX_EDITS, "Invalid requirement batch")
    seen = set()
    source = digest(instruction)
    for edit in edits:
        require(isinstance(edit, dict), "Invalid requirement")
        key = identifier(edit.get("id"))
        previous = nodes.get(key, {})
        prior = previous.get("host_requirement")
        require(key not in seen and (not previous or prior) and type(edit.get("version")) is int
                and edit["version"] == (prior["version"] if prior else 0), "Conflicting requirement")
        seen.add(key)
        start, quote = edit.get("start"), text(edit.get("quote"))
        require(type(start) is int and start >= 0 and instruction.startswith(quote, start),
                "Requirement source does not match this instruction")
        end = start + len(quote)
        fields = {"id", "version", "start", "quote"}
        withdrawing = edit.get("withdraw") is True
        if withdrawing:
            require(set(edit) == fields | {"withdraw"} and prior and not prior["withdrawn"],
                    "Invalid withdrawal")
            target, required = None, prior["required"]
        else:
            require(set(edit) == fields | {"required", "read"} and type(edit["required"]) is bool,
                    "Invalid acceptance rule")
            target, required = edit["read"], edit["required"]
            if target is not None:
                action = nodes.get(identifier(target), {})
                require(action.get("host_required") is required and action.get("revision") == revision,
                        "Expected an admitted read in the current revision")
        if prior and prior["read"] is not None:
            require("host_required" not in nodes[prior["read"]], "Replace the old read plan with the amendment")
        contract = dict(version=edit["version"] + 1, instruction=identity, source=source,
                        start=start, end=end, revision=revision, required=required,
                        read=target, withdrawn=withdrawing)
        nodes[key] = dict(kind="commitment", author="host", text=quote, host_requirement=contract,
                          revision=revision, version=previous.get("version", 0) + 1, recorded_at=through,
                          scope={}, depends=[], refs=[], status="invalidated" if withdrawing else "open")
    require(len(nodes) <= MAX_NODES, "Work graph full")


def reconcile(nodes):
    """Recompute fulfillment from the bound read, never from a model claim."""
    projected = nodes
    for key, row in nodes.items():
        rule = row.get("host_requirement")
        if not rule or rule["withdrawn"]:
            continue
        action = nodes.get(rule["read"], {})
        valid = (action.get("host_required") is rule["required"]
                 and action.get("revision") == rule["revision"]
                 and action.get("status") == "ok" and "receipt" in action)
        status = "resolved" if valid else "open"
        if row["status"] != status:
            if projected is nodes:
                projected = dict(nodes)
            projected[key] = dict(row, status=status, refs=[rule["read"]] if valid else [],
                                  version=row["version"] + 1)
    return projected


def bound_reads(nodes):
    return {rule["read"] for row in nodes.values() if (rule := row.get("host_requirement"))
            and rule["required"] and rule["read"] is not None and not rule["withdrawn"]}


def _locate(instruction, quote):
    if quote is None:
        return {"status": "unspecified"}
    start = instruction.find(quote)
    if start < 0:
        return {"status": "unmatched"}
    if instruction.find(quote, start + 1) >= 0:
        return {"status": "ambiguous"}
    return dict(status="matched", start=start, end=start + len(quote))


def _uncovered(spans, length):
    cursor, gaps = 0, []
    for start, end in sorted(spans):
        if cursor < start:
            gaps.append([cursor, start])
        cursor = max(cursor, end)
    if cursor < length:
        gaps.append([cursor, length])
    return gaps


def project(state) -> ContractView:
    """Report lexical coverage separately from the semantic judgment it cannot prove."""
    instruction = state["instruction"]
    source = digest(instruction)
    current = max(state["instructions"], key=lambda key: state["instructions"][key]["revision"])
    spans, items, proposed = [], {}, {}
    for key, row in state["nodes"].items():
        if (row["kind"] == "question" and row["revision"] == state["revision"]
                and row["status"] not in {"invalidated", "abandoned", "withdrawn"}):
            proposed[key] = _locate(instruction, row.get("quote"))
        rule = row.get("host_requirement")
        if not rule:
            continue
        items[key] = dict(rule, status="withdrawn" if rule["withdrawn"] else row["status"])
        if rule["instruction"] == current and rule["source"] == source and not rule["withdrawn"]:
            spans.append((rule["start"], rule["end"]))
    linked = [(p["start"], p["end"]) for p in proposed.values() if p["status"] == "matched"]
    return ContractView(schema=SCHEMA, revision=state["revision"], through=state["seq"], instruction=current, source=source,
                requirements=items, uncovered=_uncovered(spans, len(instruction)), proposals=proposed,
                unlinked=_uncovered(spans + linked, len(instruction)), semantic_coverage="unverified")
