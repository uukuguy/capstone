"""A host-selected scope can be checked. An unscoped answer is only reported."""
from .acceptance_policy import AMEND, DIRECT, VERDICTS
from .work_graph import MAX_NODES, digest, require

POLICY = "work-acceptance/1"


def can_amend(*, planned, current, settled, unique, edit):
    """The application authenticates these facts before selecting the operation."""
    facts = (planned, current, settled, unique, edit)
    return all(type(fact) is bool for fact in facts) and AMEND[facts]


def direct_reply(*, closed, verdict):
    """A qualified host response can settle a closed contract without a model call."""
    return type(closed) is bool and DIRECT.get((closed, verdict), False)


def reach(spans):
    """End of the contiguous prefix. Use sorted half-open Unicode spans."""
    cursor = 0
    for start, end in spans:
        if start > cursor:
            break
        cursor = max(cursor, end)
    return cursor


def _verdict(execution, *, required, resolved, cited, covered):
    return VERDICTS[execution, required > 0, covered, resolved == required, cited == required]


def verify_counts(review, execution):
    """Validate the receipt's bounded facts without access to the instruction."""
    require(isinstance(review, dict) and set(review) == {
        "schema", "required", "resolved", "cited", "covered", "verdict"
    } and review["schema"] == POLICY
            and all(type(review[key]) is int for key in ("required", "resolved", "cited"))
            and type(review["covered"]) is bool and 0 <= review["cited"] <= review["resolved"]
            <= review["required"] <= MAX_NODES
            and (not review["covered"] or review["required"] > 0), "Invalid scope receipt")
    facts = {key: review[key] for key in ("required", "resolved", "cited", "covered")}
    require(execution in ("complete", "limited", "needs_input")
            and review["verdict"] == _verdict(execution, **facts), "Invalid scope verdict")


def assess(state, nodes, result):
    """Count only authenticated commitments, successful reads and their exact citations.

    Coverage applies to the whole current instruction. Older commitments remain
    binding but cannot fill holes in a new instruction. No model field can
    supply a count, claim a span or assert semantic equivalence.
    """
    require(state["scope"]["acceptance_policy"] == POLICY, "Unknown scope policy")
    current = max(state["instructions"], key=lambda k: state["instructions"][k]["revision"])
    instruction = state["instruction"]
    source = digest(instruction)
    required = resolved = cited = 0
    spans = []
    for row in nodes.values():
        rule = row.get("host_requirement")
        if not rule or rule["withdrawn"] or not rule["required"]:
            continue
        required += 1
        require(row["kind"] == "commitment" and row.get("author") == "host", "Unowned requirement")
        if rule["instruction"] == current and rule["revision"] == state["revision"]:
            lo, hi = rule["start"], rule["end"]
            require(type(lo) is int and type(hi) is int and 0 <= lo < hi <= len(instruction)
                    and rule["source"] == source and instruction[lo:hi] == row["text"],
                    "Invalid scope range")
            spans.append((lo, hi))
        key = rule["read"]
        read = nodes.get(key, {})
        if (row["status"] == "resolved" and row["refs"] == [key] and read.get("kind") == "read"
                and read.get("host_required") is True and read.get("revision") == rule["revision"]
                and read.get("status") == "ok" and read.get("receipt", {}).get("ref")):
            resolved += 1
            if read["receipt"]["ref"] == result["references"].get(key):
                cited += 1
    counts = dict(required=required, resolved=resolved, cited=cited,
                  covered=bool(instruction) and reach(sorted(spans)) == len(instruction))
    return dict(schema=POLICY, **counts, verdict=_verdict(result["outcome"], **counts))


def verify(state, nodes, result):
    if "acceptance_policy" in state.get("scope", {}):
        require(digest(result.get("acceptance")) == digest(assess(state, nodes, result)),
                "Scope assessment does not match the delivery")
    else:
        require("acceptance" not in result, "Unexpected scope assessment")
