"""Independent, read-only projection of a Work stream for offline TLC checking.

The application reducer, admission checks and model are deliberately absent.
Only bounded control values and local aliases reach the generated TLA+ module.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from check import JAR_SHA256S
from trace_goal import check_goal, observation_goal, publication_goal
from trace_progress import field_offers, progress_projection

SPEC = Path(__file__).with_name("WorkTrace.tla").resolve()
KINDS = frozenset("instruction handoff retired_confirmed model_claim model_permit model_queue "
                  "model_superseded decision inspect model_failure rejected cancelled observed "
                  "delivery dispatch withdrawn interrupted model_timeout".split())
FLAGS = {"active", "done", "cancelled", "interrupted"}
STAGES = {"permitted", "withdrawn", "claimed", "queued", "unknown", "none"}
REASONS = {"failed", "cancelled", "timeout", "cleanup_unconfirmed"}
RECOVERY = {"clear", "correct", "replan", "held", "changed", "repair"}
OUTCOMES = {"complete", "limited", "needs_input"}
PENDING = {"waiting", "running", "ready", "suspended"}
SHOW_TOOL = "agent_show_saved_result"
MEASUREMENT_TOOLS = frozenset({"agent_series_analyze", SHOW_TOOL})
REFERENCE_VALUES = {"saved", "evaluate", "lookup", "bind", "run", "preview", "model", "recall",
                    "calculate", "refresh", "replacement", "unknown"}
MAX_ROWS = 4096
MAX_BYTES = 64 << 20


class TraceError(ValueError):
    """Report the failed rule and position without embedding a sensitive value."""

    def __init__(self, position, rule):
        super().__init__(f"Event {position} failed {rule}")
        self.position, self.rule = position, rule


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def stamp(value):
    return hashlib.sha256(encode(value)).hexdigest()


def distinct(fields):
    data = dict(fields)
    if len(data) != len(fields):
        raise ValueError("Repeated key")
    return data


def checked_events(rows):
    """Accept one stream, with contiguous IDs and the original database checksums."""
    previous = ""
    stream = None
    total = 0
    events = []
    for position, item in enumerate(rows, 1):
        try:
            key, seq, raw, checksum = item
            total += len(raw)
            if position > MAX_ROWS or total > MAX_BYTES:
                raise TraceError(position, "InputBudget")
            event = json.loads(raw, object_pairs_hook=distinct)
            if position == 1:
                stream = key
            if (not isinstance(stream, str) or not stream or key != stream or event["stream"] != stream
                    or type(seq) is not int or type(event["seq"]) is not int or event["seq"] != seq
                    or seq != position or event["previous"] != previous or stamp(event) != checksum):
                raise TraceError(position, "Ledger")
            if (event["kind"] not in KINDS or event["schema"] != "capstone-work/1"
                    or event["control"] != "work-lifecycle/1"):
                raise TraceError(position, "Contract")
            previous = checksum
            events.append(event)
        except TraceError:
            raise
        except (KeyError, TypeError, ValueError, RecursionError, AttributeError):
            raise TraceError(position, "Encoding") from None
    if not events:
        raise TraceError(0, "Empty")
    return events


def open_rows(path: Path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        return checked_events(db.execute(
            "SELECT stream,seq,body,checksum FROM work_events ORDER BY seq LIMIT ?", (MAX_ROWS + 1,)))


def ready(nodes):
    """Resolve graph readiness from raw dependencies, including optional branches."""
    states = {}
    def evaluate(key):
        if key in states:
            return states[key]
        node = nodes[key]
        status = node["status"]
        if status == "planned":
            status = "ready"
            for prior in node["depends"]:
                got = evaluate(prior)
                if got in PENDING:
                    status = "waiting"
                elif (node.get("follow") is not None and node["follow"]["node"] == prior and prior not in node["when"]
                      and got in ("ok", "partial")):
                    continue
                elif got in {"blocked", "invalidated", "withdrawn", "refuted", "abandoned"} or (
                        nodes[prior]["kind"] in {"read", "external"} and got != node["when"].get(prior, "ok")):
                    status = "blocked"
                    break
            if status == "ready" and any(evaluate(k) in PENDING for k in node["after"]):
                status = "waiting"
        states[key] = status
        return status
    return {key for key in nodes if evaluate(key) == "ready"}


class Aliases:
    """Zero means absent. Equal private identifiers receive equal local aliases."""

    def __init__(self):
        self.ids = {}

    def __call__(self, value):
        if value is None:
            return 0
        if not isinstance(value, str) or not value:
            raise ValueError("Invalid identity")
        return self.ids.setdefault(value, len(self.ids) + 1)

    def fingerprint(self, value):
        return self(stamp(value))

    def many(self, items):
        return {self(item) for item in items}


def identity(alias, node):
    return alias.fingerprint([node.get(k) for k in (
        "kind", "request", "tool", "contract", "arguments", "fingerprint", "member_of", "frozen_selection", "scope", "report"
    )])


def acceptance(state, result, alias):
    """Independent partition of source positions. Never send source text to TLC."""
    policy = state["scope"].get("acceptance_policy")
    if policy not in (None, "work-acceptance/1"):
        raise ValueError("Unknown acceptance policy")
    measured = result.get("acceptance")
    stamped = ("none", 0, 0, 0, False)
    if "acceptance" in result:
        fields = {"schema", "verdict", "required", "resolved", "cited", "covered"}
        if not (isinstance(measured, dict) and set(measured) == fields
                and measured["schema"] == "work-acceptance/1"
                and type(measured["covered"]) is bool
                and all(type(measured[k]) is int for k in ("required", "resolved", "cited"))
                and measured["verdict"] in OUTCOMES | {"reported"}):
            raise ValueError("Invalid acceptance projection")
        stamped = tuple(measured[k] for k in ("verdict", "required", "resolved", "cited", "covered"))
    bound, ranges = set(), set()
    text = state["instruction"]
    for key, node in state["nodes"].items():
        rule = node.get("host_requirement")
        if not rule or rule["withdrawn"] or not rule["required"]:
            continue
        bound.add((alias(key), alias(rule["read"]), rule["revision"]))
        if rule["revision"] != state["revision"]:
            continue
        original = state["instructions"].get(rule["instruction"])
        lo, hi = rule["start"], rule["end"]
        if (not original or original["revision"] != state["revision"] or rule["source"] != stamp(text)
                or node.get("author") != "host" or node.get("kind") != "commitment"
                or not 0 <= lo < hi <= len(text) or text[lo:hi] != node["text"]):
            raise ValueError("Invalid instruction coverage")
        ranges.add((lo, hi))
    # Each segment [a,b) has uniform membership. Endpoints alone are sufficient.
    cuts = sorted({0, len(text)} | {edge for span in ranges for edge in span})
    return dict(checked=policy is not None, review=stamped, rules=bound, intervals=ranges,
                segments=set(zip(cuts, cuts[1:])), source=alias.fingerprint([text, state["instructions"]]))


def prior_scope_ticket(origin, initial, empty):
    """Rebuild the previous ticket from its parent, never from the online resolver."""
    if "via" not in origin:
        return None
    links = origin["via"]
    if not isinstance(links, list) or not links or not all(
            isinstance(link, str) and re.fullmatch("[0-9a-f]{64}", link) for link in links):
        raise ValueError("Invalid scope history")
    earlier = dict(origin, parent=links[-1])
    if len(links) == 1:
        earlier.pop("via")
    else:
        earlier["via"] = links[:-1]
    return stamp(["series-scope/1", earlier, empty if len(links) > 1 else initial])


def reference_projection(state, alias):
    """Reconstruct selector and provenance from sealed fields, without the online resolver."""
    scope = state["scope"]
    if scope.get("reference_policy") not in (None, "work-reference/1", "work-reference/2", "work-reference/3"):
        raise ValueError("Unrecognized reference policy")
    facts = set()
    replacements = set()
    selections = set()
    if scope.get("scope_choice") not in (None, "series-scope-choice/1"):
        raise ValueError("Unknown scope selection policy")
    if "resume_target" in scope or "resume_scope" in scope:
        if ("scope_choice" not in scope or scope.get("resume_scope") == scope.get("replacement")
                or scope.get("work_inputs") != stamp({"schema": "work-inputs/1", "attached": []})
                or any(not isinstance(scope.get(k), str) or not re.fullmatch("[a-f0-9]{64}", scope[k])
                       for k in ("resume_target", "resume_scope", "replacement"))):
            raise ValueError("Incomplete resumed choice")
    uses = "reference_policy" in scope and "parameter_edit" in scope
    extra, measured = False, False
    raw_reads, selected, shows = set(), set(), set()

    def tag(value):
        return value if value in REFERENCE_VALUES else "unknown"

    for key, row in state["nodes"].items():
        if row["revision"] != state["revision"]:
            continue
        if row.get("tool") in {"agent_resource_open", "agent_resource_read", "bash"} and row.get("request"):
            raw_reads.add(alias(key))
        if row.get("tool") in MEASUREMENT_TOOLS and row.get("request"):
            selected.add(alias(key))
        if row.get("tool") == "agent_resource_open" and row.get("request"):
            extra = True
        if row.get("tool") not in MEASUREMENT_TOOLS or row["status"] != "ok":
            continue
        if row["tool"] == SHOW_TOOL:
            shows.add(alias(key))
        measured = True
        receipt = row["receipt"]
        outline = receipt.get("outline") or {}
        proof = outline.get("calculation") or {}
        ref = proof.get("reference")
        disposition = proof.get("scope_choice")
        if "replacement" in scope or "scope_choice" in scope or "scope_choice" in proof:
            input_file, = outline["program_inputs"]
            grant = stamp({"schema": "work-inputs/1", "attached": [input_file["id"]]})
            prior_open = False
            for old in state["nodes"].values():
                if (old.get("tool") != "agent_resource_open" or old["status"] != "ok"
                        or old["observed_at"] >= row["recorded_at"] or old["scope"] != scope):
                    continue
                item = old["receipt"]["outline"]["material"]
                prior_open |= (item.get("variable") == proof["variable"]
                               and all(item[k] == input_file[k] for k in ("id", "version", "sha256")))
            kind = "carried" if "replacement" in proof else "independent"
            choice = dict(route=kind, ticket=scope.get("replacement"))
            selected_fingerprint = stamp(["series-scope-choice/1", choice, proof["options"]])
            selections.add(record(node=alias(key), start=row["recorded_at"], at=row["observed_at"],
                                  active=(scope["resume_target"] == stamp(input_file) if "resume_target" in scope
                                          else scope.get("work_inputs") == grant), chosen="scope_choice" in proof,
                                  scoped=bool(scope.get("replacement")) and row["scope"] == scope,
                                  explicit=disposition == choice, opened=prior_open,
                                  sealed=row.get("fingerprint") == selected_fingerprint))
        if "replacement" in proof or proof.get("role") == "replacement":
            transfer = proof["replacement"]
            origin = transfer["origin"]
            source, = outline["program_inputs"]
            initial = stamp({"schema": "work-inputs/1", "attached": [source["id"]]})
            empty = stamp({"schema": "work-inputs/1", "attached": []})
            prior = prior_scope_ticket(origin, initial, empty)
            grant = empty if prior else initial
            ticket = stamp(["series-scope/1", origin, grant])
            params = origin["parameters"]
            axis = transfer["axis"]
            options = proof["options"]
            body = json.loads(receipt["summary"], object_pairs_hook=distinct)
            replacements.add(record(
                node=alias(key), scoped=bool(state.get("predecessor")) and row["scope"] == scope
                    and row["kind"] == "external" and proof.get("role") == "replacement",
                ticket=alias(scope.get("replacement")), expected=alias(ticket),
                selected=alias(transfer["scope_ref"]), offered=alias("scope_" + ticket[:32]),
                grant=alias(scope.get("work_inputs")), attached=alias(grant),
                history=tuple(alias(s) for s in origin.get("via", ())), previousTicket=alias(prior),
                resumeTicket=alias(scope.get("resume_scope")), resumeTarget=alias(scope.get("resume_target")),
                hasResume="resume_scope" in scope or "resume_target" in scope,
                parent=alias(origin["parent"]), owner=alias.fingerprint(state.get("predecessor")),
                source=alias.fingerprint(source), prior=alias(origin["prior_source"]),
                target=alias.fingerprint(origin["source"]), measured=alias(body.get("sha256")),
                content=alias(source["sha256"]), variable=alias(proof["variable"]), bound=alias(origin["variable"]),
                portable=bool(params) and set(params) <= {"last_seconds", "band_hz"}
                    and (not axis or set(axis) == {"time_column"} and type(axis["time_column"]) is int
                         and 1 <= axis["time_column"] <= 64),
                requested=alias(row.get("fingerprint")),
                effective=alias.fingerprint(["series-scope-choice/1", disposition, options]
                                            if disposition is not None else options),
                values=alias.fingerprint(options),
                proposed=alias.fingerprint(dict(params, **axis, input=origin["variable"])),
                reused=bool(set(proof) & {"reference", "revalidation", "repetition"}),
                route=tag(transfer["route"]), effects=tuple(tag(s) for s in transfer["effects"]),
                receipt=alias(proof["result_digest"]), body=alias.fingerprint(body)))
            continue
        if not ref:
            if uses:
                extra = True
            continue
        source, = outline["program_inputs"]
        options = proof["options"]
        params = {k: v for k, v in options.items() if k not in {"fresh", "input"}}
        prior = proof.get("revalidation") or proof.get("repetition") or ref["origin"]
        previous = ref.get("parameters", params)
        slot = prior["slot"]
        origin = stamp(["calculation-recheck/1", prior, source, previous])
        selector = "result_" + stamp([prior.get("original", prior["predecessor"]), prior["node"],
            prior["method"], source, previous, prior["result_digest"]])[:32]
        expected = stamp(row["arguments"]) if row["kind"] == "read" else row["fingerprint"]
        facts.add(record(node=alias(key), start=row["recorded_at"], at=row["observed_at"],
                         op=tag(ref["operation"]), route=tag(ref["route"]),
                         effects=tuple(tag(s) for s in ref["effects"]),
                         scoped="reference_policy" in scope and scope == row["scope"] and bool(state.get("predecessor")),
                         host=row["kind"] == "read" and row.get("host_required", False) and not row["depends"],
                         request=alias(expected), options=alias.fingerprint(options), named=alias(ref["result_ref"]),
                         expected=alias(selector), ticket=alias(scope.get(slot)), origin=alias(origin),
                         parent=alias(prior["predecessor"]), owner=alias.fingerprint(state.get("predecessor")),
                         variable=alias(proof["variable"]), selected=alias(options.get("input")),
                         bound=alias(scope.get("bind_" + slot)), grant=alias.fingerprint([origin, proof["variable"]]),
                         matched=alias.fingerprint(previous) == alias.fingerprint(params),
                         old=alias(prior["result_digest"]), receipt=alias(proof["result_digest"]),
                         body=alias.fingerprint(json.loads(receipt["summary"], object_pairs_hook=distinct)),
                         namedAction="fresh" in options, renewed=options.get("fresh", False), reused="revalidation" in proof,
                         repeated="repetition" in proof, amended="origin" in ref and "parameters" in ref))
    return dict(resolutions=facts, replacements=replacements, referenceEdit=uses, redundantOpen=extra, measured=measured,
                scopeUses=selections, scopeChoice="scope_choice" in scope,
                rawReads=raw_reads, selectedCalculations=selected, shows=shows,
                showTool=alias(SHOW_TOOL), measurementTools=alias.many(MEASUREMENT_TOOLS),
                referenceAction=scope.get("reference_policy") == "work-reference/3",
                referencePriority=scope.get("reference_policy") in ("work-reference/2", "work-reference/3"))


def _definition_digits(body, variable):
    """Reconstruct complete mathematical blocks, without consulting the host lexer or table."""
    result = set()
    atom = rf"(?:{variable}|\\d{{1,2}}ot\{{{variable}\}})(?![a-zA-Z])"
    atom += rf"(?:_(?:{variable}|\{{{variable}\}}))?(?:\^(?:[1-9]|\{{[1-9]\}}))?"
    factor = re.compile(atom)
    recent = []
    pos = 0
    for line in body.split("\n"):
        base, pos = pos, pos + len(line) + 1
        if 5 <= len(line.strip()) <= 1024 and line.count("=") == 1:
            eq = line.strip()
            for left, right in (("$$", "$$"), (r"\[", r"\]"), ("$", "$"), (r"\(", r"\)")):
                if eq.startswith(left) and eq.endswith(right):
                    eq = eq[len(left):-len(right)]
                    break
            else:
                if "\\" not in eq:
                    eq = ""
            terms, _, right = eq.partition("=")
            summands = re.split("[+-]", terms)
            if (right.strip() == "0" and len(summands) >= 2
                    and all(re.fullmatch(r"[1-9]?(?:\s*@)+", factor.sub("@", part.strip()))
                            and "@" not in part for part in summands)):
                result.update(base + n for n, c in enumerate(line) if c.isdecimal())
        match = re.match(r"[ \t]*[-*+][ \t]+([^:：\n]{1,128})[：:]", line)
        if not match:
            recent.clear()
            continue
        title = "".join(match[1].split()).replace("**", "").replace("$", "").removeprefix("当").removesuffix("时")
        recent.append((title, base + match.start(1), match[1]))
        recent = recent[-4:]
        if len(recent) < 4:
            continue
        before, interval, at, after = (item[0] for item in recent)
        if m := re.fullmatch(rf"([0-9])<({variable})<([0-9])", interval):
            a, name, b = m.groups()
        elif m := re.fullmatch(r"(.{1,32}?)(?:介于|位于|在)([0-9])(?:和|与|到|至)([0-9])(?:之间)?", interval):
            name, a, b = m.groups()
        else:
            continue
        if a >= b or not (name.isalpha() or re.fullmatch(variable, name)):
            continue
        equals = ("等于", "为", "=")
        if (before in {name+op+a for op in (*equals, "小于", "低于", "<")}
                and at in {name+op+b for op in equals}
                and after in {name+op+b for op in ("大于", "高于", "超过", ">")}):
            for _, first, heading in recent:
                result.update(first + n for n, c in enumerate(heading) if c.isdecimal())
    return result


def draft_quantity(text, *, independent=False):
    """Classify private text locally. Only the observation bit goes to TLC."""
    body = text
    symbol = r"[A-Za-zΑ-Ωα-ω]"
    greek = ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma "
             "tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega").split()
    variable = rf"(?:{symbol}|\\(?:{'|'.join(greek)}))"
    exempt = _definition_digits(body, variable) if independent else set()
    for m in re.finditer(r"(?m)^[ \t]*(\d+)[.)、][ \t]+", body):
        exempt.update(range(*m.span(1)))
    ends = set()
    for m in re.finditer(rf"(?<![\w.,+\-])([0-9]{{1,9}})[ \t]*[≤<][ \t]*({variable})[ \t]*[≤<][ \t]*"
                         r"([0-9]{1,9})(?![\d%％]|[.]\d)", body):
        for part in (1, 3):
            ends.add((m[2], m[part]))
            exempt.update(range(*m.span(part)))
    for m in re.finditer(rf"(?<![\w\\])({variable})[ \t]*[<>=≤≥][ \t]*([0-9]{{1,9}})(?![\d%％]|[.]\d|[ \t]*[A-Za-z])", body):
        if m.groups() in ends:
            exempt.update(range(*m.span(2)))
    for m in re.finditer(rf"\{{[1-9](?:{symbol}{{1,16}}|\\[A-Za-z]{{1,32}}\{{{symbol}{{1,16}}\}})\}}", body):
        exempt.add(m.start() + 1)
    return any(c.isdecimal() and i not in exempt for i, c in enumerate(body))


def draft_projection(state, row, current):
    """Recover the input role, timestamp hint and actual work independently."""
    scope = state["scope"]
    if scope.get("draft_policy") not in (None, "file-draft/1", "file-draft/2", "file-draft/3", "file-draft/4"):
        raise ValueError("Unknown file draft policy")
    fragments = current or scope.get("draft_policy") in ("file-draft/2", "file-draft/3", "file-draft/4")
    policy = "draft_policy" in scope or (current and "series_reference" in scope)
    empty = stamp({"schema": "work-inputs/1", "attached": []})
    source = bool(scope.keys() & {"recheck_0", "replacement"} or scope.get("work_inputs", empty) != empty)
    independent = ((current or scope.get("draft_policy") == "file-draft/4")
                   and "recheck_0" in scope and "replacement" not in scope
                   and scope.get("work_inputs") == empty and scope.get("series_reference") == "{}")
    preview = processed = opened = other = False
    series = "agent_series_analyze"
    hints = {"agent_runtime_tools", "agent_tool_load", "agent_tool_search"}
    if policy and row["phase"] == "done":
        guarded = {node["host_requirement"]["read"] for node in state["nodes"].values()
                   if node.get("host_requirement") and node["status"] == "resolved"}
        for key, node in state["nodes"].items():
            if (node["revision"] != state["revision"] or node["scope"] != scope
                    or node["kind"] not in {"read", "external"} or node["status"] == "invalidated"):
                continue
            name = node["tool"]
            independent = False
            if name in hints:
                continue
            if fragments and name == "agent_resource_read":
                source |= node["status"] == "ok"
                continue
            other |= name != "agent_resource_open"
            receipt = node.get("receipt") or {}
            if node["status"] != "ok" or not receipt.get("ref"):
                continue
            data = receipt.get("outline") or {}
            if name == "agent_resource_open":
                item = data.get("material")
                if not item:
                    continue
                opened = True
                requested = (key in guarded and node.get("host_required") and node.get("author") == "host"
                             and node["kind"] == "read")
                if item["coverage"] == "preview" and not requested and not item.get("historical"):
                    preview |= bool(item.get("clock") and item.get("variable"))
                else:
                    processed = True
            elif name == "bash":
                processed |= bool(data.get("program_inputs"))
            else:
                processed |= name in MEASUREMENT_TOOLS or name == "agent_resource_read" or bool(data.get("observation_ref"))
    return dict(fileDraft=policy and (source or opened), draftData=processed,
                clockReady=preview and not other and series in state["binding"].get("direct", ()),
                draftNumber=bool(policy and state["result"] and draft_quantity(
                    state["result"]["text"], independent=independent)))


def staging_projection(state, alias, current):
    """Check a host notice and its source independently of the renderer."""
    scope, result = state["scope"], state.get("result") or {}
    tools = {"agent_runtime_tools", "agent_tool_load", "agent_tool_search"}
    staged, other = set(), set()
    if (scope.get("draft_policy") in ("file-draft/3", "file-draft/4") or current) and result:
        for k, node in state["nodes"].items():
            name = node.get("tool")
            if node["status"] == "invalidated" or not node.get("receipt") or name in tools:
                continue
            if name != "agent_resource_read" or node["status"] != "ok":
                other.add(alias(k))
                continue
            item = node["receipt"]["outline"]["material"]
            expected = stamp([scope.get("recheck_0"), item["id"], item["version"], item["sha256"]])
            staged.add((alias(k), alias(expected), node["scope"] == scope and node["revision"] == state["revision"]))
    zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
    start = ("本轮只取得了文件片段，尚未得到可核对的处理结果。" if zh else
             "Only file fragments were staged. No processing result was verified in this turn. ")
    pointer = ("同一版本的文件已有计算结果，可在本会话上一次核对过的答复中查看。本轮没有重新计算。" if zh else
               "See the previous checked answer in this conversation for the same file version. "
               "This turn did not repeat the calculation.")
    notice = ("已保存执行记录，可在本会话继续处理文件。" if zh else
              "The record is saved. You can continue processing the file here.")
    return dict(staged=staged, otherWork=other, stagedSource=alias(scope.get("staged_source")),
                stagedSingle="recheck_0" in scope and "recheck_1" not in scope and scope.get("series_reference") == "{}",
                stagedPointer=result.get("text") == start + pointer, stagedNotice=result.get("text") == start + notice)


def guidance_projection(state, result, alias, current):
    """Use the tool contract and issued roles, independent of the live reference index."""
    tools = {"agent_runtime_tools", "agent_tool_load", "agent_tool_search"}
    scoped = state["scope"].get("material_policy") == "material-receipt/3" or current
    guides = set(state["binding"].get("guidance", ()))
    if scoped:
        guides.update(tools)
    nodes = state["nodes"]
    navigation = {k for k, row in nodes.items() if row.get("tool") in guides and row.get("receipt")
                  and row["status"] != "invalidated"}
    decisions = {ref for row in nodes.values() if row["kind"] == "finding" and row["status"] != "invalidated"
                 for ref in row.get("refs", ())}
    data = {k for k, row in nodes.items() if k not in navigation and row.get("receipt")
            and row["status"] in {"ok", "partial", "gap", "conflict"}}
    return dict(guidance=alias.many(navigation), support=alias.many(decisions),
                requireData=scoped, dataReceipts=alias.many(data), guideNotice=result.get("text") in (
                    "本轮只查到了可用工具或会话记录，尚未取得可核对的数据结果。已保存执行记录，可在本会话继续核对数据。",
                    "Only tool or conversation information was available. No data result was verified. "
                    "The execution record is saved. You can continue here."))


def material_projection(state, result, alias, current):
    """Independent observation alphabet. Keep file identities and all text out of TLC."""
    nodes, scope = state["nodes"], state["scope"]
    policy = scope.get("material_policy")
    if policy not in (None, "material-receipt/1", "material-receipt/2", "material-receipt/3"):
        raise ValueError("Unknown material policy")
    measures, previews, processed = set(), set(), set()
    facts = dict(bound=policy in {"material-receipt/2", "material-receipt/3"} or current and policy is not None,
                 edited="parameter_edit" in scope, calcFailed=False, measures=measures, previews=previews, processed=processed,
                 captionOnly=False, previewSize=0, previewCount=0, noCalculation=False)
    if not result or not (facts["bound"] or facts["edited"]):
        return facts

    def source(item):
        return alias.fingerprint([item["id"], item["version"], item["sha256"]])

    requested = {r["host_requirement"]["read"] for r in nodes.values()
                 if r.get("host_requirement") and r["status"] == "resolved"}
    for key, row in nodes.items():
        tool = row.get("tool")
        series = tool in MEASUREMENT_TOOLS
        if row["status"] != "ok":
            if series and row["status"] in {"error", "gap", "unknown", "partial", "conflict"}:
                facts["calcFailed"] = True
            continue
        receipt = row.get("receipt") or {}
        outline = receipt.get("outline") or {}
        if series:
            measures.add((alias(key), alias.fingerprint(receipt["ref"])))
        if series or tool == "bash":
            processed.update(source(item) for item in outline.get("program_inputs", []))
        item = outline.get("material")
        selected = (key in requested and row.get("host_required") and row.get("author") == "host"
                    and row["kind"] == "read")
        if tool == "agent_resource_open" and item and item["coverage"] == "preview" and not selected and not item.get("historical"):
            if type(item["bytes"]) is not int or not 0 <= item["bytes"] <= 4096:
                raise ValueError("Invalid preview")
            previews.add((alias(key), source(item), alias.fingerprint(item["bytes"])))
    # Golden grammar for the two versioned coverage captions. A separate
    # result renderer validates the entire numerical panel on recovery.
    prefix, separator, caption = result["text"].rpartition("\n\n")
    facts["captionOnly"] = not separator and not prefix
    for one, many, limit, failure, end in CAPTIONS:
        if caption == failure + end:
            facts["noCalculation"] = True
        if match := re.fullmatch(one + re.escape(limit + end), caption):
            facts["previewSize"] = alias.fingerprint(int(match[1]))
        if match := re.fullmatch(many + re.escape(limit + end), caption):
            facts["previewCount"] = int(match[1])
    return facts


CAPTIONS = [
    (r"有一份附件只核对了开头的 (0|[1-9][0-9]{0,3}) 字节。", r"有 ([1-9][0-9]{0,3}) 次文件读取只核对了开头的部分内容。",
     "这些预览不足以确认完整数据或指定范围的计算结果。", "本轮未取得可核对的时序计算结果。",
     "已保留执行记录，可在本会话继续核对数据范围并完成计算。"),
    (r"Only a preview of the first (0|[1-9][0-9]{0,3}) bytes was checked for one file\. ",
     r"Only a preview was checked for ([1-9][0-9]{0,3}) file reads\. ",
     "A preview cannot establish results for the full file or the requested range. ",
     "The time series calculation has no verified result. ",
     "The execution record is saved. You can continue here to check the range and complete the calculation."),
]


def recovery_projection(state, result, details):
    """Check the exact stopped-turn hint without importing the application renderer."""
    scope = state["scope"]
    policy = scope.get("recovery_policy")
    if policy not in (None, "work-recovery-notice/1"):
        raise ValueError("Unknown stopped-turn policy")
    if not policy or not result:
        return dict(hintPolicy=False)
    zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
    previous = ("本轮未重新读取文件或计算，已停止重复尝试并保存进度。"
                "本会话中仍有这份文件上次核对过的答复。可要求查看原结果或重新计算。" if zh else
                "No file was reopened or recalculated in this turn. Retries stopped and progress was saved. "
                "See the previous checked answer for this file in this conversation. "
                "You can ask to show the saved result or recalculate.")
    pending = ("换入的附件尚未计算，未套用旧文件的结果。已停止重复尝试并保存进度。"
               "可回复“继续”重新核对文件和分析范围，也可以直接指定新范围。" if zh else
               "The replacement file has not been analyzed. No result from the old file was used. "
               "Retries stopped and progress was saved. Reply “Continue” to recheck the file and scope, "
               "or specify a new range.")
    unused = all((r.get("kind"), r.get("status")) == ("decision", "selected")
                 and not r.get("refs") and not r.get("targets") for r in state["nodes"].values())
    return dict(hintPolicy=True, hintHost=details.get("author") == "host" and details.get("reason") == "no_progress",
                hintSaved={"staged_source", "recheck_0"} <= scope.keys() and "recheck_1" not in scope
                          and scope.get("work_inputs") == stamp(dict(schema="work-inputs/1", attached=[])),
                hintOffered={"scope_choice", "replacement"} <= scope.keys(),
                hintIdle=bool(state.get("predecessor")) and len(state["instructions"]) == 1 and unused,
                hintPrevious=result["text"] == previous, hintPending=result["text"] == pending)


def output_projection(state, result, details, alias):
    """Reconstruct the prerequisite graph and the application seal from raw records."""
    nodes, scope = state["nodes"], state["scope"]
    target = scope.get("output_read")
    reason = details.get("reason")
    facts = dict(outputNode=alias(target), outputSeal=alias(scope.get("output_selection")),
                 outputAuthor=details.get("author") == "host", outputComplete=reason == "selected_output",
                 outputLimited=reason == "output_incomplete")
    if target is None:
        return facts
    required, pending = set(), [target]
    while pending:
        key = pending.pop()
        if key not in required:
            required.add(key)
            pending.extend(nodes[key]["depends"])
    tasks = set(nodes) - required
    facts.update(outputReads=alias.many(required), outputTasks=alias.many(tasks),
                 outputEnd=len(state["instruction"]), outputInstructions=len(state["instructions"]),
                 outputHosts={alias(k) for k, r in nodes.items()
                              if r["kind"] == "read" and r["revision"] == state["revision"]
                              and r.get("author") == "host" and r.get("host_required") is True
                              and not r.get("follow") and not r.get("repeat")})
    row = nodes[target]
    explicit = "output_selection" in scope
    if not scope.get("product_policy"):
        return dict(facts, outputSource=not explicit and "parameter_edit" not in scope, outputNotice=True)
    valid = (explicit != ("parameter_edit" in scope) and row.get("tool") == "agent_series_analyze"
             and row["scope"] == scope and len(row["depends"]) <= 1 and len(tasks) == 1)
    if valid and row["depends"]:
        prep = nodes[row["depends"][0]]
        valid = (prep.get("tool") == "agent_resource_open" and not prep["depends"] and not prep["scope"]
                 and set(prep["arguments"]) == {"resource_id"})
    elif valid:
        valid = "reference_policy" in scope
    if valid and row["status"] == "ok":
        outline = row["receipt"]["outline"]
        source, = outline["program_inputs"]
        options = {k: v for k, v in row["arguments"].items() if k != "input"}
        if explicit:
            seal = stamp(["work-selection/2", "report", next(iter(tasks)), stamp(state["instruction"]), source, options])
            valid = (scope["output_selection"] == seal and scope.get("work_inputs") in
                     {stamp({"schema": "work-inputs/1", "attached": keys}) for keys in ([], [source["id"]])})
        if row["depends"]:
            opened = nodes[row["depends"][0]]
            material = opened["receipt"]["outline"]["material"]
            valid = (valid and opened["arguments"]["resource_id"] == source["id"]
                     and source == {k: material[k] for k in ("id", "version", "sha256")})
        else:
            valid = valid and "reference" in outline["calculation"]
        valid = valid and stamp(row["arguments"]) == stamp(outline["calculation"]["options"])
    notice = True
    if result.get("outcome") == "limited":
        problem = ((row.get("receipt") or {}).get("outline") or {}).get("rejected")
        if any(nodes[k]["status"] != "ok" for k in row["depends"]):
            problem = "input"
        if problem is not None and not isinstance(problem, str):
            raise TraceError(state["seq"], "Output")
        captions = OUTPUT_NOTICES.get(problem or "unverified", OUTPUT_NOTICES["unverified"])
        notice = result["text"] == captions[int(not re.search(r"[\u3400-\u9fff]", state["instruction"]))]
    return dict(facts, outputSource=valid, outputNotice=notice)


# Golden captions for host-only failure. A free-form prefix, private tool
# diagnostic or a suggested time range must fail this offline check.
OUTPUT_NOTICES = {
    "input": ("未能取得指定版本的文件，计算尚未开始。已保存执行记录。请检查该文件是否仍可用。",
              "The selected file version was unavailable. The calculation did not start. "
              "The record is saved. Check that the file is still available."),
    "source_version": ("文件内容与所选版本不一致，已停止计算并保存记录。请重新选择文件版本。",
                       "The file contents differ from the selected version. The calculation stopped. "
                       "The record is saved. Select the file version again."),
    "window_too_long": ("文件中的采样数据不足以覆盖指定时窗，未缩短时窗计算。已保存记录。请指定更短的时窗或补充数据。",
                        "The samples do not cover the requested interval. No shorter interval was substituted. "
                        "The record is saved. Select a shorter interval or provide more data."),
    "window_too_short": ("所选时窗内的采样点太少，无法完成计算。已保存记录。请指定更长的时窗。",
                         "The selected interval has too few samples. The record is saved. Select a longer interval."),
    "unverified": ("未能核实指定范围的时序计算结果。已保存执行记录。请检查文件的时间列、采样范围和所选参数。",
                   "The selected calculation did not produce a verified result. The record is saved. "
                   "Check the time column, sample range and selected parameters."),
}


def assessment_projection(state, alias, current):
    """Derive observation lineage independently. Keep all prose outside the trace."""
    policy = state["scope"].get("product_policy")
    fields = {"measurement-delivery/8", "measurement-delivery/9"}
    checked = {"measurement-delivery/7", *fields}
    for source in state["nodes"].values():
        scope = source.get("scope", {})
        if (source.get("tool") in MEASUREMENT_TOOLS and scope.get("instruction") == state["scope"].get("instruction")
                and checked.intersection({policy, scope.get("product_policy")})
                and policy != scope.get("product_policy")):
            raise ValueError("Changed measurement policy")
    if not current and policy not in checked:
        return set()
    notes = {"对照计算结果表复核这项判断的数值、通道和单位。",
             "Check the value, channel and unit against the measurement table."}
    nodes, assessments = state["nodes"], set()
    for key, node in nodes.items():
        if node["kind"] != "finding" or node["status"] not in {"supported", "refuted", "limited"}:
            continue
        if any(nodes[nodes[ref].get("source_node", ref)].get("tool") in MEASUREMENT_TOOLS
               for ref in node["refs"]):
            offers = set()
            source = nodes[node["refs"][0]]
            numeric = bool(re.search(r"\d", node["text"]))
            if (numeric and policy in fields and len(node["refs"]) == 1
                    and not node.get("diagnostics") and source.get("tool") in MEASUREMENT_TOOLS
                    and source["kind"] in {"read", "external"} and source["status"] == "ok"):
                zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
                offers = {alias.fingerprint(text) for text in field_offers(source, zh, stamp)}
            assessments.add(record(node=alias(key), numeric=numeric, choices=tuple(sorted(offers)),
                                   claim=alias.fingerprint(node["text"]), supported=node["status"] == "supported",
                                   notice=node["text"] in notes, limited=node["status"] == "limited"))
    return assessments


def question_projection(state, alias):
    """Keep identities and ordering for TLC. Do not use the online coverage decision."""
    sets = dict(qOpen=set(), qFindings=set(), qEvidence=set(), qActions=set())
    if state["status"] != "done":
        return sets
    nodes = state["nodes"]
    for key, node in nodes.items():
        if (node["kind"] in {"goal", "question", "commitment"}
                and node["status"] in {"open", "limited", "suspended"}
                and node.get("host_requirement", {}).get("required", True)):
            sets["qOpen"].add(record(node=alias(key), at=node.get("recorded_at", 0),
                                     canAnswer=node["kind"] == "question" and node["status"] == "open"))
    if not sets["qOpen"]:
        return sets
    for key, node in nodes.items():
        if not node.get("targets") or node["status"] in {"invalidated", "withdrawn", "abandoned"}:
            continue
        at = node.get("recorded_at", 0)
        if node["kind"] == "finding":
            for target in node["targets"]:
                sets["qFindings"].add(record(node=alias(key), target=alias(target), at=at,
                                             supported=node["status"] == "supported"))
            for ref in node["refs"]:
                source = nodes[ref]
                origin = nodes[source.get("source_node", ref)]
                sets["qEvidence"].add(record(finding=alias(key), node=alias(ref), req=alias(source.get("request")),
                                             ok=all(n["status"] == "ok" and bool(n.get("receipt", {}).get("ref"))
                                                    for n in (source, origin))))
        elif node["kind"] in {"read", "external"}:
            for target in node["targets"]:
                sets["qActions"].add(record(target=alias(target), at=at,
                                            pending=node["status"] in {"planned", "running"},
                                            noticed="receipt" in node or node["status"] == "blocked",
                                            seen=node.get("observed_at", at), same=alias(node.get("same_view_as")),
                                            reused=alias(node.get("reused_from"))))
    return sets


def projection(state, patch, details, kind, alias, current_materials=False, current_guidance=False):
    binding, nodes = state["binding"], state["nodes"]
    rules = binding.get("selections") or {}
    phase = state["status"]
    claim = state["claim"] or {}
    result = state["result"]
    outcome = result["outcome"] if result is not None else "none"
    if (state["action_contract"] != "work-actions/1" or phase not in FLAGS
            or result is not None and outcome not in OUTCOMES):
        raise ValueError("Unrecognized work state")
    result = result or {}
    active = [(k, n) for k, n in nodes.items() if n["status"] == "running"]
    observed = {(alias(key), alias.fingerprint(nodes[key])) for key in claim.get("inputs", {}) if key in nodes}
    basis = {(alias(key), alias(d)) for key, d in claim.get("inputs", {}).items()}
    starts, received = set(), set()
    for key, n in patch.get("nodes", {}).items():
        if n["status"] == "running":
            rule = rules.get(n["tool"], {})
            starts.add(record(node=alias(key), req=alias(n["request"]), rev=n["revision"],
                              scope=alias.fingerprint(n["scope"]), direct=n["kind"] == "external",
                              tool=alias(n["tool"]), signature=alias.fingerprint(["direct", n["tool"], n["fingerprint"]]),
                              frozen=n.get("frozen_selection", False), until=alias(rule.get("until")),
                              retries=rule.get("max_retries", int(rule.get("retry_error", False)))))
        elif kind == "observed" and n.get("receipt") is not None:
            received.add(record(node=alias(n.get("part_of", key)), parent=alias(n.get("member_of")),
                                req=alias(n["request"]), rev=n["revision"], at=n["observed_at"],
                                identity=identity(alias, n)))
    history = {record(tool=alias(n["tool"]), signature=alias.fingerprint(["direct", n["tool"], n["fingerprint"]]),
                      rev=n["revision"], start=n["recorded_at"], at=n.get("observed_at", 0),
                      ok=n["status"] == "ok", failed=n["status"] == "error")
               for n in nodes.values() if n["kind"] == "external" and not n.get("member_of")
               and "fingerprint" in n and n["revision"] == state["revision"]}
    obligations = {(alias(k), alias(r["read"]), r["revision"]) for k, n in nodes.items()
                   if (r := n.get("host_requirement")) and not r["withdrawn"] and r["required"]}
    bound = {read for _, read, _ in obligations}
    necessary = [(alias(k), n) for k, n in nodes.items() if n.get("host_required") is True]
    obligations.update((k, k, n["revision"]) for k, n in necessary if k not in bound)
    confirmed = {(k, n["revision"]) for k, n in necessary if n["status"] == "ok" and n.get("receipt") is not None}
    citable = {(alias(k), alias.fingerprint(n["receipt"]["ref"])) for k, n in nodes.items()
               if n["status"] in {"ok", "gap", "partial", "conflict"} and "receipt" in n}
    core = {k: v for k, v in claim.items() if k not in ("dispatch", "permitted", "withdrawn")}
    policy = {k: binding.get(k) for k in (
        "run", "source", "authorization", "contracts", "selections", "direct", "guidance", "reports")}
    reports = {(alias(k), alias(n["tool"]), alias(n["request"])) for k, n in nodes.items()
               if n.get("report") is True and n["revision"] == state["revision"]}
    if any("report" in n and n["report"] is not True for n in nodes.values()):
        raise TraceError(state["seq"], "Report")
    lost = state.get("interruption") or {}
    repair = state.get("repair") or {}
    plan_policy = state["scope"].get("planning_policy")
    if plan_policy not in (None, "work-planning/1") or (
            plan_policy and type(state.get("planned")) is not bool):
        raise TraceError(state["seq"], "Planning")
    admitted = [r for r in patch.get("nodes", {}).values() if r.get("recorded_at") == state["seq"]]
    return dict(**acceptance(state, result, alias), **question_projection(state, alias),
                progress=progress_projection(state, result, alias, MEASUREMENT_TOOLS),
                **material_projection(state, result, alias, current_materials),
                **output_projection(state, result, details, alias),
                **recovery_projection(state, result, details),
                **reference_projection(state, alias), **guidance_projection(state, result, alias, current_guidance),
                reports=reports, reportTools=alias.many(binding.get("reports", ())),
                reportAlone=(len(nodes) == 1 and len(state["instructions"]) == 1 and not state.get("prior_direct")
                             and not state.get("retired_direct")
                             and all(not n.get("targets") and not n.get("depends") and not n.get("member_of")
                                     and n.get("author") == "host" and n.get("scope") == state["scope"]
                                     for n in nodes.values())),
                reportReceipt=alias(result.get("reported_from")),
                reportDelivery=details.get("reason") == "selected_report" and details.get("author") == "host",
                kind=kind, seq=state["seq"], rev=state["revision"], phase=phase, owner=alias.fingerprint(binding),
                policy=alias.fingerprint(policy), scope=alias.fingerprint(state["scope"]), reset=details.get("reset", False),
                models=state["model_count"], reads=state["read_count"],
                maxModels=state["max_models"], maxReads=state["max_reads"], capacity=details.get("capacity", 0),
                ready=alias.many(ready(nodes)), issue=bool(claim.get("ready_issues")),
                continuing=alias.many(claim.get("continuing", {})),
                planPolicy=bool(plan_policy), planned=state.get("planned", False),
                edits=bool(patch.get("nodes")), shifted=bool(patch.get("focus")),
                selectedRead=any(r["kind"] == "read" and r["status"] == "planned" for r in admitted),
                adopted=any(r.get("author") == "host" and r.get("rechecked") and r.get("receipt")
                            for r in admitted),
                repairStage=repair.get("stage", "clear"), since=repair.get("since", 0),
                constraintKey=alias(repair.get("constraint")), repeated=repair.get("repeated", False),
                reportedStage=details.get("recovery", "none") if kind == "rejected" else "none",
                rejectWake=state.get("wake") if kind == "rejected" else "none",
                diagnosis=alias.fingerprint(state["diagnostic"]) if kind == "rejected" and state.get("diagnostic") else 0,
                recentKeys=alias.many(state["recent"]), claimedKeys=alias.many(claim.get("recent", [])),
                ticket=alias(claim.get("request")), version=claim.get("revision", 0), through=claim.get("through", 0),
                core=alias.fingerprint(core), fullTicket=alias.fingerprint(state["claim"]), holder=alias(claim.get("dispatch_owner")),
                graph=alias.fingerprint([nodes, state["unresolved"], state["settled"], state["instructions"]]),
                exitMark=alias.fingerprint(lost) if lost else 0, lostOwner=alias(lost.get("owner")),
                lostAt=lost.get("through", 0), lostTicket=alias(lost.get("ticket")),
                lostStage=lost.get("model", "none"), reason=lost.get("reason", "none"),
                queue=alias(claim.get("dispatch")), permit=claim.get("permitted", False),
                withdrawn=claim.get("withdrawn", False), view=alias(claim.get("digest")), basis=basis, observed=observed,
                stamp=(details.get("revision", 0), details.get("through", 0), alias(details.get("digest"))),
                request=alias(details.get("request")), dispatch=alias(details.get("dispatch")),
                during=alias(details.get("during")), unsent=details.get("sent") is False,
                allowed=alias.many(binding.get("direct") or []), unrestricted=binding.get("direct") is None,
                blocked=alias.many(state.get("prior_direct", [])) | alias.many(state.get("retired_direct", {}).values()),
                frozen=alias.many(rules), history=history, starts=starts, sent=alias.many(details.get("requests", [])),
                received=received, settled=alias.many(state["settled"]), charged=alias.many(patch.get("settled", [])),
                running=alias.many(n["request"] for _, n in active), executing=alias.many(k for k, _ in active),
                owed={(alias(k), alias(n["request"]), identity(alias, n)) for k, n in nodes.items()
                      if n["status"] in ("running", "unknown") and n.get("request")},
                pending=bool(state["unresolved"]), changed=bool(state["recent"]),
                products={(alias(k), alias.fingerprint(n["receipt"]["ref"])) for k, n in nodes.items()
                          if n["kind"] in {"read", "external"} and n["status"] == "ok"
                          and n["revision"] == state["revision"] and n.get("receipt", {}).get("ref")},
                obligations=obligations, confirmed=confirmed, result=alias.fingerprint(result) if result else 0,
                visible=isinstance(result.get("text"), str) and bool(result["text"].strip()),
                outcome=outcome, limits=alias.many(result.get("limits", [])), citable=citable,
                cited={(alias(k), alias.fingerprint(ref)) for k, ref in result.get("references", {}).items()})

def record(**fields):
    return frozenset(fields.items())


def tla(value):
    """Serialize only the closed, sanitized alphabet. Fail closed on other values."""
    if type(value) is bool:
        return "TRUE" if value else "FALSE"
    if type(value) is int and 0 <= value < 2**31:
        return str(value)
    if type(value) is str and value in KINDS | FLAGS | OUTCOMES | STAGES | REASONS | REFERENCE_VALUES | RECOVERY | {"new", "reported"}:
        return json.dumps(value)
    if isinstance(value, tuple):
        return "<<" + ",".join(map(tla, value)) + ">>"
    if isinstance(value, set):
        return "{" + ",".join(sorted(map(tla, value))) + "}"
    if isinstance(value, (dict, frozenset)):
        return "[" + ", ".join(f"{k} |-> {tla(v)}" for k, v in sorted(dict(value).items())) + "]"
    raise ValueError("Invalid trace projection")


def project(events, *, current_materials=False, current_references=False, expected_reference=None,
            current_planning=False, current_guidance=False, current_drafts=False, current_scopes=False,
            current_assessments=False, expected_observation=None, history=None):
    if expected_reference not in (None, "recall", "refresh", "replacement"):
        raise ValueError("Unknown reference expectation")
    if expected_observation is not None:
        check_goal(expected_observation)
    state = {}
    alias = Aliases()
    rows = []
    total = 0
    for pos, event in enumerate(events, 1):
        try:
            patch = event["patch"]
            if pos == 1:
                parent = patch.get("predecessor") or {}
                rows.append(dict(phase="new", rev=parent.get("revision", 0), seq=0,
                                 models=0, reads=0, running=set(), settled=set(), result=0, planPolicy=False,
                                 kind="new", reports=set(), outputNode=0, outputSeal=0))
            for key, value in patch.items():
                if key in ("nodes", "instructions", "settled"):
                    state.setdefault(key, {}).update(value)
                else:
                    state[key] = value
            state["seq"] = event["seq"]
            row = projection(state, patch, event["details"], event["kind"], alias, current_materials,
                             current_guidance)
            row["expectedReference"] = expected_reference or "none"
            row["rangeTool"] = alias("agent_resource_read")
            row["rangePolicy"] = current_references or row["rangeTool"] in row["frozen"]
            if pos == len(events):
                row["observationGoal"] = (observation_goal(state, expected_observation, alias, MEASUREMENT_TOOLS, distinct)
                                          if expected_observation is not None else dict(enabled=False))
                row["publicationGoal"] = (publication_goal(state, history, alias) if history is not None
                                          else dict(enabled=False))
            row.update(draft_projection(state, row, current_drafts))
            row.update(staging_projection(state, alias, current_drafts))
            row["assessments"] = assessment_projection(state, alias, current_assessments)
            if current_scopes and "replacement" in state["scope"]:
                row["scopeChoice"] = True
            row["retroPlan"] = current_planning
            if current_references and state["scope"].get("reference_policy") == "work-reference/1":
                row["referencePriority"] = True
            if current_references:
                row["referenceAction"] = True
            total += len(tla(row))
            if total > MAX_BYTES:
                raise TraceError(pos, "ProjectionBudget")
            rows.append(row)
        except TraceError:
            raise
        except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
            raise TraceError(pos, "Projection") from None
    return rows


def _tlc_heap() -> str:
    raw = os.environ.get("CAPSTONE_TLC_XMX", "4g").strip()
    if not re.fullmatch(r"[1-9][0-9]*[mgMG]", raw):
        raise ValueError(f"Invalid CAPSTONE_TLC_XMX value: {raw!r}")
    return raw


def validate(rows, jar, *, closed=True, managed=True):
    jar = Path(jar).resolve()
    if hashlib.sha256(jar.read_bytes()).hexdigest() not in JAR_SHA256S:
        raise ValueError("Expected pinned TLC release")
    if len(rows) <= 1:
        raise TraceError(0, "Empty")
    if not closed and (rows[-1]["expectedReference"] != "none"
                       or any(rows[-1].get(k, {}).get("enabled") for k in ("observationGoal", "publicationGoal"))):
        raise TraceError(0, "GoalNeedsClosedTrace")
    content = ",\n".join(tla(row) for row in rows)
    if len(content) > MAX_BYTES:
        raise TraceError(0, "ProjectionBudget")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        shutil.copy(SPEC, root)
        (root / "Observed.tla").write_text(
            "---- MODULE Observed ----\nEXTENDS WorkTrace\nSample == <<\n" + content + "\n>>\n====\n")
        (root / "Observed.cfg").write_text(
            "CONSTANTS Rows <- Sample\nClosed = " + tla(closed) + "\nManaged = " + tla(managed)
            + "\nINIT Init\nNEXT Next\nINVARIANT Conforms\n")
        run = subprocess.run(["java", "-XX:+UseParallelGC", f"-Xmx{_tlc_heap()}", "-Xss8m", "-cp", str(jar),
                              "tlc2.TLC", "-workers", "1", "-noGenerateSpecTE", "-dumpTrace", "json",
                              "counterexample.json", "Observed"], cwd=root, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=600, text=True)
        if run.returncode == 12 and "Invariant Conforms is violated." in run.stdout:
            data = json.loads((root / "counterexample.json").read_text())
            failure = data["counterexample"]["state"][-1][1]
            raise TraceError(failure["pos"], failure["fault"])
        count = re.search(
            r"(?m)^[\d,]+ states generated, ([\d,]+) distinct states found, 0 states left on queue\.$",
            run.stdout,
        )
        if (run.returncode or "No error has been found" not in run.stdout or not count
                or int(count[1].replace(",", "")) != len(rows)):
            raise RuntimeError(f"TLC did not visit all {len(rows)} positions. {run.stdout[-1700:]}")


PRODUCT_SCRATCH_SUFFIXES = frozenset({
    ".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".ts", ".sql", ".log", ".tmp",
    ".pyc", ".pyo",
})
PRODUCT_SCRATCH_PREFIXES = ("_", "tmp_", "temp_")
PRODUCT_SCRATCH_ROOTS = frozenset({"tmp", "scratch", "scripts", "__pycache__"})
PRODUCT_TABLE_SUFFIXES = frozenset({".csv", ".xlsx"})
PRODUCT_ADMITTED_ROLES = frozenset({"primary", "support", "reproduction"})
PRODUCT_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}")


def _non_empty_str(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        if stripped:
            return stripped
    return None


def _is_scratch_product_name(file_name: str) -> bool:
    if not isinstance(file_name, str) or not file_name:
        return False
    posix = PurePosixPath(file_name.replace("\\", "/"))
    parts = [part.lower() for part in posix.parts if part not in ("", ".", "/")]
    if any(part.startswith(".") or part == "__pycache__" for part in parts):
        return True
    if any(part in PRODUCT_SCRATCH_ROOTS for part in parts[:-1]):
        return True
    name = posix.name
    lower_name = name.lower()
    if any(lower_name.startswith(prefix) for prefix in PRODUCT_SCRATCH_PREFIXES):
        return True
    return posix.suffix.lower() in PRODUCT_SCRATCH_SUFFIXES


def _has_verified_prior_reuse(
    payload: dict,
    *,
    attempt_id: str,
    prior_verified_table_attempts: set[str],
    prior_verified_table_artifact_ids: set[str],
) -> bool:
    if not any(att != attempt_id for att in prior_verified_table_attempts):
        return False

    def _is_valid_reuse_entry(entry: object, *, require_explicit_verified: bool) -> bool:
        if not isinstance(entry, dict):
            return False
        if require_explicit_verified:
            if entry.get("verified") is not True:
                return False
        else:
            if entry.get("verified", True) is not True:
                return False
        product_id = _non_empty_str(entry.get("product_id"))
        artifact_id_raw = entry.get("artifact_id")
        artifact_id = _non_empty_str(artifact_id_raw)
        ref_value = _non_empty_str(entry.get("ref"))
        if not (product_id or artifact_id or ref_value):
            return False
        if artifact_id_raw is not None:
            if artifact_id is None or artifact_id not in prior_verified_table_artifact_ids:
                return False
        return True

    single = payload.get("reuse_verified_product")
    if _is_valid_reuse_entry(single, require_explicit_verified=True):
        return True
    refs = payload.get("verified_prior_reuse_refs")
    if isinstance(refs, list):
        for ref in refs:
            if _is_valid_reuse_entry(ref, require_explicit_verified=False):
                return True
    return False


def check_product_delivery_events(
    events: list[dict],
    *,
    requires_table_attempts: set[str] | None = None,
) -> list[dict]:
    """Independently check public product-delivery events against PD1-PD6."""
    violations: list[dict] = []
    seen_terminal_seals: set[tuple[str, str, str, str]] = set()
    terminal_primaries_by_attempt_slot: dict[tuple[str, str], set[tuple[str, str]]] = {}
    terminal_primary_digests_by_attempt: dict[str, dict[str, str]] = {}
    prior_verified_table_attempts: set[str] = set()
    prior_verified_table_artifact_ids_by_attempt: dict[str, set[str]] = {}
    current_by_logical_key: dict[str, set[str]] = {}
    required_attempts = set(requires_table_attempts or ())

    for idx, event in enumerate(events, 1):
        if not isinstance(event, dict):
            continue
        seq = event.get("event_seq")
        event_seq = seq if type(seq) is int else idx
        event_type = event.get("event_type")
        visibility = event.get("visibility", "public")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}

        if event_type == "native_artifact_published":
            if visibility != "public":
                continue
            artifact = payload.get("artifact") if isinstance(payload.get("artifact"), dict) else {}
            attempt_id = str(event.get("attempt_id") or artifact.get("attempt_id") or "")
            artifact_id = str(artifact.get("artifact_id") or "")
            raw_sha256 = artifact.get("sha256")
            digest = raw_sha256 if isinstance(raw_sha256, str) else ""
            candidate_paths = [
                value
                for key in ("path", "relative_path", "file_name")
                if isinstance((value := artifact.get(key)), str) and value.strip()
            ]
            file_name = str(
                artifact.get("file_name")
                or artifact.get("relative_path")
                or artifact.get("path")
                or ""
            )
            source_status = str(artifact.get("source_status") or "")
            role = artifact.get("presentation_role")
            size_bytes = artifact.get("size_bytes")

            # PD1: WhitelistOnly — no scratch files (unless explicitly declared reproduction) and no invalid roles
            scratch_path = next(
                (candidate for candidate in candidate_paths if _is_scratch_product_name(candidate)),
                None,
            )
            is_scratch = scratch_path is not None
            if (is_scratch and role != "reproduction") or (
                role is not None and role not in PRODUCT_ADMITTED_ROLES
            ):
                violations.append({
                    "rule": "PD1",
                    "event_seq": event_seq,
                    "detail": (
                        f"scratch or unadmitted artifact published: "
                        f"{scratch_path or file_name or artifact_id} (role={role!r})"
                    ),
                })

            # PD3: NoPrematurePrimary — running captures may never hold primary role
            if source_status == "running" and role == "primary":
                violations.append({
                    "rule": "PD3",
                    "event_seq": event_seq,
                    "detail": f"running artifact {artifact_id or file_name} claimed primary role",
                })

            if source_status == "completed":
                # PD4: IdempotentTerminalSeal — at most one terminal seal per (attempt, artifact, sha256, status)
                seal_key = (attempt_id, artifact_id, digest, source_status)
                if seal_key in seen_terminal_seals:
                    violations.append({
                        "rule": "PD4",
                        "event_seq": event_seq,
                        "detail": (
                            f"duplicate terminal seal for attempt={attempt_id} "
                            f"artifact={artifact_id} sha256={digest}"
                        ),
                    })
                    continue
                seen_terminal_seals.add(seal_key)

                # PD2: UniquePrimaryPerSlot — at most one distinct terminal primary per (attempt, slot)
                # and distinct slots may not reuse the exact same digest (no duplicate-receipt padding).
                if role == "primary":
                    raw_slot = artifact.get("deliverable_slot")
                    slot = raw_slot.strip() if isinstance(raw_slot, str) and raw_slot.strip() else "default"
                    primaries = terminal_primaries_by_attempt_slot.setdefault((attempt_id, slot), set())
                    primaries.add((artifact_id, digest))
                    if len(primaries) > 1:
                        violations.append({
                            "rule": "PD2",
                            "event_seq": event_seq,
                            "detail": (
                                f"attempt {attempt_id} slot {slot} published multiple terminal primary "
                                f"artifacts (count={len(primaries)})"
                            ),
                        })
                    if digest:
                        digest_owners = terminal_primary_digests_by_attempt.setdefault(attempt_id, {})
                        prior_slot = digest_owners.get(digest)
                        if prior_slot is not None and prior_slot != slot:
                            violations.append({
                                "rule": "PD2",
                                "event_seq": event_seq,
                                "detail": (
                                    f"attempt {attempt_id} reused digest {digest} across distinct "
                                    f"primary slots ({prior_slot!r} and {slot!r})"
                                ),
                            })
                        else:
                            digest_owners[digest] = slot
                    suffix = PurePosixPath(file_name.replace("\\", "/")).suffix.lower()
                    non_empty = type(size_bytes) is int and size_bytes > 0
                    valid_sha256 = bool(PRODUCT_SHA256_RE.fullmatch(digest))
                    if not is_scratch and suffix in PRODUCT_TABLE_SUFFIXES and valid_sha256 and non_empty:
                        prior_verified_table_attempts.add(attempt_id)
                        clean_artifact_id = _non_empty_str(artifact.get("artifact_id"))
                        if clean_artifact_id is not None:
                            prior_verified_table_artifact_ids_by_attempt.setdefault(
                                attempt_id, set()
                            ).add(clean_artifact_id)

                # PD5: SingleCurrentVersion — at most one is_current=True per logical_key
                lineage = artifact.get("lineage")
                if not isinstance(lineage, dict):
                    lineage = payload.get("lineage") if isinstance(payload.get("lineage"), dict) else None
                is_current = lineage.get("is_current") if isinstance(lineage, dict) else artifact.get("is_current")
                if is_current is True:
                    logical_key = (
                        lineage.get("logical_key")
                        if isinstance(lineage, dict) and isinstance(lineage.get("logical_key"), str) and lineage.get("logical_key")
                        else f"{artifact.get('work_id') or 'work'}:{role or 'none'}:{file_name}"
                    )
                    version_id = f"{attempt_id}:{artifact_id}:{digest}"
                    currents = current_by_logical_key.setdefault(logical_key, set())
                    currents.add(version_id)
                    if len(currents) > 1:
                        violations.append({
                            "rule": "PD5",
                            "event_seq": event_seq,
                            "detail": (
                                f"logical_key {logical_key} has multiple current versions "
                                f"(count={len(currents)})"
                            ),
                        })

        elif event_type == "attempt_completed":
            attempt_id = str(event.get("attempt_id") or payload.get("attempt_id") or "")
            admission = payload.get("admission")
            admission_mode = admission.get("mode") if isinstance(admission, dict) else None
            work_fulfillment = payload.get("work_fulfillment")
            fulfillment_outcome = (
                work_fulfillment.get("outcome")
                if isinstance(work_fulfillment, dict)
                else None
            )
            delivery_status = (
                payload.get("delivery_status")
                or payload.get("outcome")
                or fulfillment_outcome
                or admission_mode
            )
            is_completed = not (
                isinstance(delivery_status, str)
                and delivery_status in {"limited", "needs_input"}
            )
            requires_table = (
                attempt_id in required_attempts
                or bool(payload.get("requires_table_delivery"))
                or bool(payload.get("claims_file_delivery"))
            )
            if is_completed and requires_table:
                has_table = attempt_id in prior_verified_table_attempts
                prior_artifact_ids = {
                    aid
                    for att, aids in prior_verified_table_artifact_ids_by_attempt.items()
                    if att != attempt_id
                    for aid in aids
                }
                has_reuse = _has_verified_prior_reuse(
                    payload,
                    attempt_id=attempt_id,
                    prior_verified_table_attempts=prior_verified_table_attempts,
                    prior_verified_table_artifact_ids=prior_artifact_ids,
                )
                if not has_table and not has_reuse:
                    violations.append({
                        "rule": "PD6",
                        "event_seq": event_seq,
                        "detail": (
                            f"attempt {attempt_id} completed without verified primary table "
                            "or verified prior reuse reference"
                        ),
                    })

    return violations


def private_input(path, limit):
    if path is None:
        return None
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise TraceError(0, "InputBudget")
    value = json.loads(data, object_pairs_hook=distinct)
    if not isinstance(value, dict):
        raise ValueError("Invalid private input")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, default=Path("runs/verification/tla2tools.jar"))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--journal", type=Path, help="One private Work SQLite journal, opened read-only.")
    source.add_argument("--stdin", action="store_true", help="Receive a private JSON array of database rows.")
    parser.add_argument("--prefix", action="store_true", help="Allow a still-active work stream.")
    parser.add_argument("--current-materials", action="store_true",
                        help="Also check a previous version's captions against the current release contract.")
    parser.add_argument("--current-references", action="store_true",
                        help="Check archived reference operations for redundant selections.")
    parser.add_argument("--current-planning", action="store_true",
                        help="Check archived decisions for repeated plans without action.")
    parser.add_argument("--current-guidance", action="store_true",
                        help="Apply file-work evidence rules to an archived attachment task.")
    parser.add_argument("--current-drafts", action="store_true",
                        help="Check archived attachment responses for early unsupported model answers.")
    parser.add_argument("--current-assessments", action="store_true",
                        help="Check previous measurement findings for unbound numeric claims.")
    parser.add_argument("--current-scopes", action="store_true",
                        help="Check archived scope changes for a missing or implicit choice after opening a file.")
    parser.add_argument("--expect-reference", choices=("recall", "refresh", "replacement"),
                        help="Check an independently specified single-result follow-up against its delivered citation.")
    parser.add_argument("--expect-observation", type=Path,
                        help="Require a private independent question and observation goal for the final result.")
    parser.add_argument("--history", type=Path, help="Compare the committed answer with its public Thread history page.")
    parser.add_argument("--unmanaged", action="store_true", help="Also accept legacy Kernel-only model claims.")
    args = parser.parse_args()
    try:
        if args.journal:
            events = open_rows(args.journal)
        else:
            body = sys.stdin.buffer.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise TraceError(0, "InputBudget")
            events = checked_events(json.loads(body, object_pairs_hook=distinct))
        rows = project(events, current_materials=args.current_materials, current_references=args.current_references,
                       expected_reference=args.expect_reference, current_planning=args.current_planning,
                       current_guidance=args.current_guidance, current_drafts=args.current_drafts,
                       current_scopes=args.current_scopes, current_assessments=args.current_assessments,
                       expected_observation=private_input(args.expect_observation, 65536),
                       history=private_input(args.history, MAX_BYTES))
        validate(rows, args.jar, closed=not args.prefix, managed=not args.unmanaged)
    except TraceError as exc:
        raise SystemExit(str(exc)) from None
    except (ValueError, sqlite3.Error, RecursionError, TypeError, KeyError, OSError, OverflowError):
        raise SystemExit("Invalid trace source") from None
    counts = Counter(row["kind"] for row in rows[1:])
    mode = "prefix" if args.prefix else "closed"
    goals = [name for name, spec in (("reference", args.expect_reference), ("observation", args.expect_observation),
                                    ("publication", args.history)) if spec]
    print(f"TLC checked {len(events)} events ({mode}). Final phase {rows[-1]['phase']}. "
          f"Model permits {counts['model_permit']}. Execution {rows[-1]['outcome']}. Scope {rows[-1]['review'][0]}."
          + (" Checked " + ", ".join(goals) + "." if goals else ""))


if __name__ == "__main__":
    main()
