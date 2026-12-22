"""A host-selected scope can be checked. An unscoped answer is only reported."""
from .acceptance_policy import ALLOWS_GAP, AMEND, DIRECT, OUTPUT, QUESTIONS, REPORT, VERDICTS
from .work_graph import MAX_NODES, OBSERVED, RETIRED, classify, closure, digest, require

POLICY = "work-acceptance/1"


def question_reviews(nodes):
    """Derive coverage from explicit model links, without guessing the meaning of a read."""
    questions = {k: row for k, row in nodes.items() if row["kind"] == "question" and row["status"] == "open"}
    if not questions:
        return {}
    linked = {key: [] for key in questions}
    for key, row in nodes.items():
        if row["status"] in {"invalidated", "abandoned", "withdrawn"}:
            continue
        for target in row.get("targets", ()):
            # Reads keep their own evidence when the question is replaced.
            # Their original purpose must not transfer to the new version.
            if (target in linked and row.get("recorded_at", 0) >= questions[target].get("recorded_at", 0)):
                linked[target].append(key)
    result = {}
    for key, related in linked.items():
        findings = [k for k in related if nodes[k]["kind"] == "finding"]
        last = max((nodes[k].get("recorded_at", 0) for k in findings), default=0)
        current = sorted(k for k in findings if nodes[k].get("recorded_at", 0) == last)
        basis = {ref for k in current for ref in nodes[k]["refs"]}
        require(basis <= nodes.keys(), "Unknown assessment basis")
        reviewed = {nodes[k].get("request") for k in basis}
        unreviewed = sorted(k for k in related if ("receipt" in nodes[k] or nodes[k]["status"] == "blocked")
                            and nodes[k].get("observed_at", nodes[k].get("recorded_at", 0)) > last
                            and nodes[k].get("same_view_as") not in basis
                            and not (nodes[k].get("reused_from") and nodes[k]["reused_from"] in reviewed))
        pending = sorted(k for k in related if nodes[k]["status"] in {"running", "planned"})
        # A successful inspection establishes what the field contains.
        # It cannot change the admission status of the underlying result.
        sources = {nodes[k].get("source_node", k) for k in basis}
        limits = sorted(k for k in sources | {nodes[n].get("source_node", n) for n in related}
                        if nodes[k].get("receipt", {}).get("outline", {}).get("source_limits"))
        supported = all(nodes[k]["status"] == "supported" and nodes[k]["refs"] for k in current)
        verified = all(nodes[k]["status"] == "ok" and nodes[k].get("receipt", {}).get("ref")
                       for k in basis | sources)
        status = QUESTIONS[bool(current), bool(unreviewed or pending), supported, verified]
        result[key] = dict(status=status, findings=current, unreviewed=unreviewed, pending=pending,
                           **({"source_limits": limits} if limits else {}))
    return result


def outstanding(nodes, questions):
    return [k for k, row in nodes.items() if row["kind"] in {"goal", "question", "commitment"}
            and row["status"] in {"open", "suspended", "limited"}
            and row.get("host_requirement", {}).get("required", True)
            and questions.get(k, {}).get("status") != "answered"]


def require_gaps(keys, outcome, limits):
    listed = set(limits)
    require(all(ALLOWS_GAP[outcome == "complete", key in listed] for key in keys), "Unreported open work")


def can_amend(*, planned, current, settled, unique, edit):
    """The application authenticates these facts before selecting the operation."""
    facts = (planned, current, settled, unique, edit)
    return all(type(fact) is bool for fact in facts) and AMEND[facts]


def direct_reply(*, closed, verdict):
    """A qualified host response can settle a closed contract without a model call."""
    return type(closed) is bool and DIRECT.get((closed, verdict), False)


def finish_read(requested, bound, isolated, current, settled, closed, verdict):
    facts = requested, bound, isolated, current, settled, closed
    if not isinstance(verdict, str) or not all(type(v) is bool for v in facts):
        return "schedule"
    return OUTPUT.get((*facts, verdict), "schedule")


def check_output_plan(state):
    """An output selection must cover exactly one host obligation and its prerequisites."""
    scope, nodes = state["scope"], state["nodes"]
    key = scope["output_read"]
    require(scope.get("acceptance_policy") == POLICY and isinstance(key, str) and key in nodes
            and not state.get("prior_direct") and len(state["instructions"]) == 1, "Invalid output owner")
    reads = closure(nodes, [key])
    other = nodes.keys() - reads
    require(len(other) == 1 and all(nodes[k]["author"] == "host" and nodes[k]["kind"] == "read"
            and nodes[k].get("host_required") is True and nodes[k]["revision"] == state["revision"]
            and not nodes[k].get("follow") and not nodes[k].get("repeat") for k in reads),
            "Unexpected output dependency")
    row = nodes[next(iter(other))]
    rule = row.get("host_requirement", {})
    require(row["kind"] == "commitment" and row.get("author") == "host" and rule.get("read") == key
            and rule["required"] is True and not rule["withdrawn"] and rule["instruction"] in state["instructions"]
            and rule["revision"] == state["revision"] and rule["source"] == digest(state["instruction"])
            and rule["start"] == 0 and rule["end"] == len(state["instruction"]) and row["text"] == state["instruction"],
            "Incomplete output scope")
    return reads


def output_route(state):
    """Choose the next step from the current graph, including terminal dependency gaps."""
    scope = state.get("scope") or {}
    if "output_read" not in scope or state.get("status") != "active":
        return "schedule"
    reads = check_output_plan(state)
    nodes, key = state["nodes"], scope["output_read"]
    cache = {}
    settled = all(classify(nodes, k, cache) in OBSERVED | RETIRED | {"blocked"} for k in reads)
    closed = all(nodes[k]["status"] == "ok" and nodes[k].get("receipt", {}).get("ref") for k in reads)
    refs = {key: nodes[key]["receipt"]["ref"]} if closed else {}
    review = assess(state, nodes, dict(outcome="complete" if closed else "limited", references=refs))
    return finish_read(True, review["required"] == 1,
                       not state.get("claim") and not state.get("model_count") and not state.get("retired_direct"),
                       state["revision"] == nodes[key]["revision"], settled and not state.get("unresolved"),
                       closed, review["verdict"])


def can_report(*, requested, authorized, isolated, current, verified):
    facts = requested, authorized, isolated, current, verified
    return all(type(fact) is bool for fact in facts) and REPORT[facts]


def report_target(state, *, delivered=False):
    """A selected report can consume only its own immediately settled receipt."""
    nodes = state.get("nodes", {})
    if len(nodes) != 1 or not state.get("binding", {}).get("reports"):
        return None
    key, row = next(iter(nodes.items()))
    if can_report(
        requested=row.get("report") is True and row.get("kind") == "external" and row.get("author") == "host",
        authorized=(row.get("tool") in state["binding"]["reports"]
                    and row.get("tool") not in state["binding"].get("guidance", ())
                    and state["scope"].get("acceptance_policy") == POLICY),
        isolated=(len(state["instructions"]) == 1 and not state.get("claim") and not state.get("prior_direct")
                  and not state.get("retired_direct") and not state.get("unresolved") and not row.get("member_of")
                  and not row.get("targets") and not row.get("depends")),
        current=(state["status"] == ("done" if delivered else "active") and row.get("scope") == state["scope"]
                 and row.get("revision") == state["revision"] and row.get("observed_at") == state["seq"] - int(delivered)),
        verified=(row.get("status") == "ok" and bool(row.get("receipt", {}).get("ref"))
                  and row.get("request") in state["settled"]),
    ):
        return key
    return None


def verify_report(state, result, *, delivered=False):
    key = report_target(state, delivered=delivered)
    require(key is not None and result.get("reported_from") == key and not result["limits"]
            and result["outcome"] == "complete" and result.get("acceptance", {}).get("verdict") == "reported"
            and result["references"] == {key: state["nodes"][key]["receipt"]["ref"]},
            "Unbound selected report")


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
    require_gaps(outstanding(nodes, question_reviews(nodes)), result["outcome"], result["limits"])
    if "acceptance_policy" in state.get("scope", {}):
        require(digest(result.get("acceptance")) == digest(assess(state, nodes, result)),
                "Scope assessment does not match the delivery")
    else:
        require("acceptance" not in result, "Unexpected scope assessment")
    if state.get("status") == "done" and ("reported_from" in result or report_target(state, delivered=True) is not None):
        verify_report(state, result, delivered=True)
