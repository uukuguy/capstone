"""Check the bounded routing policies in Python and the shipped JavaScript adapter."""
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

from capstone_agent.conversation_entry import _Completion
from capstone_agent.instance_access import source_route
from capstone_agent.model_capability import CapstoneModelCapabilityCatalog
from capstone_agent.model_capability_context import ModelCapabilityContextOwner
from capstone_agent.session_title_summary import schedule_completed_title
from capstone_agent.stream_progress import can_acknowledge, event_step
from capstone_agent.thread_protocol import AttemptSnapshot, ModelContextSnapshot
from capstone_agent.thread_service import AttemptClaim, _claim_context_matches
from capstone_agent.turn_policy import (
    answer_admitted, can_follow, can_repeat, continuation_allowed, knowledge_route, follow_permitted,
    navigation_incomplete, navigation_state, probe_current, prior_eligible,
)
from capstone_model_capability_spi import ModelCapabilityRegistry
from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("Turn.lean").resolve()
SDK = SPEC.parents[2] / "packages/capstone-agent/src/capstone_agent/resources/observed-action.mjs"
PROOFS = {"eventPublish", "noImpossibleWait", "ackRange", "retainedSuffix",
          "modelClaimExact", "emptyClaimExact",
          "conflictBeforeEviction", "pinnedPreserved", "idleEviction",
          "priorExact", "probeExact", "retiredCannotCommit", "answerExact", "directoryExact", "directReplyExact", "titleExact", "skippedWithoutAuthority",
          "immediateOnlyWhenAdmitted", "deferredOnlyOnDemand", "selectedOnly", "automaticExact", "closedNeverFollows",
          "unknownNeverReplayed", "navigationOnlyFromCache", "exclusive", "localAvailable",
          "readyRequiresUnambiguousAction", "noActionOnStop", "clarifyWithoutAction",
          "candidateForDelivery", "refusedPageIncomplete", "reuseExact", "noImplicitReuseWithoutDelivery"}
FAULTS = [
    ("directoryExact", "toolStop && call && authorized", "call && authorized"),
    ("directoryExact", "toolStop && call && authorized", "toolStop && authorized"),
    ("directoryExact", "toolStop && call && authorized", "toolStop && call"),
    ("directReplyExact", "!toolStop && !call && nonempty", "!toolStop && nonempty"),
    ("directReplyExact", "!toolStop && !call && nonempty", "!call && nonempty"),
    ("directReplyExact", "!toolStop && !call && nonempty", "!toolStop && !call"),
    ("titleExact", "completed && !restricted && !userNamed", "!restricted && !userNamed"),
    ("titleExact", "!userNamed && !automatic", "!userNamed"),
    ("titleExact", "completed && !restricted && !userNamed", "completed && !userNamed"),
    ("titleExact", "completed && !restricted && !userNamed", "completed && !restricted"),
    ("modelClaimExact", "active && target && identity", "target && identity"),
    ("modelClaimExact", "active && target && identity", "active && identity"),
    ("modelClaimExact", "then !absent", "then true"),
    ("emptyClaimExact", "target && identity && revision", "target && revision"),
    ("emptyClaimExact", "identity && revision &&", "identity &&"),
    ("emptyClaimExact", "absent && native", "native"),
    ("emptyClaimExact", "absent && native", "absent"),
    ("conflictBeforeEviction", 'if conflict then "reject"', 'if false then "reject"'),
    ("pinnedPreserved", "!pinned && (expired", "true && (expired"),
    ("idleEviction", "pressure && !selected", "pressure"),
    ("idleEviction", "expired || (pressure", "false || (pressure"),
    ("eventPublish", "slot && space", "slot"),
    ("eventPublish", "slot && space", "space"),
    ("noImpossibleWait", 'if !individual then "reject"', 'if !individual then "wait"'),
    ("ackRange", "floor ≤ after ∧ after ≤ cursor", "after ≤ cursor"),
    ("ackRange", "floor ≤ after ∧ after ≤ cursor", "floor ≤ after"),
    ("priorExact", "active && sameSource", "sameSource"),
    ("priorExact", "active && sameSource", "active"),
    ("priorExact", "sameRevision && sameSchema", "sameRevision"),
    ("priorExact", "sameRevision && sameSchema", "sameSchema"),
    ("probeExact", "!closed && sameEntry && latest", "sameEntry && latest"),
    ("probeExact", "!closed && sameEntry && latest", "!closed && latest"),
    ("probeExact", "!closed && sameEntry && latest", "!closed && sameEntry"),
    ("answerExact", "emptyGrant && !external && !executable", "emptyGrant && !external"),
    ("answerExact", "&& emptyGrant &&", "&& true &&"),
    ("reuseExact", "!claimsFile && !wrote", "!wrote"),
    ("reuseExact", "!claimsFile && !wrote", "!claimsFile"),
    ("reuseExact", "!wrote && valid", "!wrote"),
    ("reuseExact", "delivered && sameDigest", "delivered"),
    ("noImplicitReuseWithoutDelivery", "valid && delivered && sameDigest", "valid && sameDigest"),
    ("skippedWithoutAuthority", "!bound || !granted", "!granted"),
    ("skippedWithoutAuthority", "!bound || !granted", "!bound"),
    ("deferredOnlyOnDemand", "work && silent", "work"),
    ("immediateOnlyWhenAdmitted", "work && silent", "silent"),
    ("selectedOnly", "!terminal && offered", "!terminal"),
    ("automaticExact", "unique && !review", "unique"),
    ("automaticExact", "unique && !review", "!review"),
    ("closedNeverFollows", "admitted && !terminal", "admitted"),
    ("unknownNeverReplayed", "!unknown && !prohibited", "!prohibited"),
    ("navigationOnlyFromCache", "cached && !live", "cached"),
    ("exclusive", 'else if busy then "in_flight"', 'else if false then "in_flight"'),
    ("exclusive", 'else if cooling then "cooldown"', 'else if false then "cooldown"'),
    ("localAvailable", 'if !protectedTool then "local"', 'if !protectedTool && !cooling then "local"'),
    ("candidateForDelivery", "busy || unresolved", "unresolved"),
    ("candidateForDelivery", "unresolved || gap", "unresolved"),
    ("candidateForDelivery", "busy || unresolved", "busy"),
    ("refusedPageIncomplete", "more && stopped", "more && !stopped"),
    ("readyRequiresUnambiguousAction", 'state == "ready" && !choice', 'state == "ready"'),
    ("noActionOnStop", 'then state == "review"', 'then state == "stop" || state == "review"'),
    ("clarifyWithoutAction", 'if choice then "clarify"', 'if !choice then "clarify"'),
]


def word(value):
    return str(value).lower()


def entry(tool_stop, call, authorized, nonempty):
    response = _Completion(lambda event: None)
    delta = {"content": "agent_open_tools" if nonempty else ""}
    if call:
        delta["tool_calls"] = [{"id": "call", "type": "function", "function": {
            "name": "agent_open_tools" if authorized else "bash", "arguments": '{"query":"task"}'}}]
    response.feed({"choices": [{"message": delta, "finish_reason": "tool_calls" if tool_stop else "stop"}]})
    try:
        result = response.finish(None)
    except ValueError:
        return "reject"
    return "directory" if result.search else "answer"


def title(completed, restricted, user_named, automatic):
    calls = []
    service = SimpleNamespace(_title_summary_scheduler=SimpleNamespace(submit=lambda *args: calls.append(args)))
    submission = {"work_mode": "answer_only" if restricted else "aligned", "input": {"kind": "text"}}
    if automatic:
        submission["_native_execution"] = {"capability": {"conversation_entry": "capstone-conversation-entry/1"},
            "application_profile": {"profile_id": "enterprise-research", "profile_version": "1.20.0"}}
    claim = SimpleNamespace(submission=submission)
    snapshot = SimpleNamespace(session_title=SimpleNamespace(source="user" if user_named else "automatic"))
    schedule_completed_title(service, claim, "completed" if completed else "failed", snapshot)
    if len(calls) > 1:
        raise AssertionError("Duplicate title request")
    return bool(calls)


def cases():
    for args in product(range(4), repeat=3):
        yield "ack", args, can_acknowledge
    for a, b, c in product((False, True), repeat=3):
        yield "event", (a, b, c), event_step
        yield "probe", (a, b, c), probe_current
        yield "source", (a, b, c), source_route
        for d in (False, True):
            yield "entry", (a, b, c, d), entry
            yield "title", (a, b, c, d), title
            yield "prior", (a, b, c, d), prior_eligible
            yield "knowledge", (a, b, c, d), knowledge_route
            for e in (False, True):
                yield "answer", (a, b, c, d, e), answer_admitted
                yield "reuse", (a, b, c, d, e), continuation_allowed
                yield "repeat", (a, b, c, d, e), can_repeat
                yield "incomplete", (a, b, c, d, e), incomplete
                yield "resident", (a, b, c, d, e), resident
                for f in (False, True):
                    yield "follow", (a, b, c, d, e, f), can_follow
                    for g in (False, True):
                        yield "claim", (a, b, c, d, e, f, g), claim_context
    for state in ("review", "ready", "stop", "clarify", "done", "unknown"):
        for choice, actions in product((False, True), repeat=2):
            yield "navigation", (state, choice, actions), valid_navigation


def claim_context(present, absent, active, target, identity, revision, native):
    model = ModelContextSnapshot("ctx_1", "sample", "r1", "pandapower", "sel_1")
    context = model if present else None
    context_id = (model.id if present else None) if identity else "other"
    selection = (model.selection_revision if present else None) if revision else "stale"
    return _claim_context_matches(
        context, context if active else replace(model, model_revision="r2"),
        absent=absent, context_id=context_id, selection=selection,
        target=context_id if target else "wrong",
        submission={"_native_execution": {"binding_id": "sample"}} if native else {},
    )


def resident(conflict, pinned, expired, selected, pressure):
    # Exercise the real owner through public transitions. Vary the resource
    # revision to change the cache key without changing model identity.
    registry = ModelCapabilityRegistry()
    now = 0.0
    owner = ModelCapabilityContextOwner(
        CapstoneModelCapabilityCatalog(registry), max_contexts=2, idle_seconds=1,
        clock=lambda: now, memory_pressure=lambda: pressure,
    )
    registry.seal()
    owner.seal()
    model = ModelContextSnapshot("ctx_1", "sample", "revision:sha256:" + "a" * 64,
                                 "pandapower", "sel_1", ())
    claim = AttemptClaim(
        thread_id="thr_1", run_id="run_1",
        attempt=AttemptSnapshot("turn_1", "attempt_1", "running", "ctx_1"),
        kind="send_ordinary", instruction="inspect", model_context_id="ctx_1",
        selection_revision="sel_1", lease_token="lease_1", model_context=model,
    )
    current = owner.acquire(claim) if pinned else owner.prepare(claim)
    now = 1.0 if expired else 0.0
    if conflict:
        claim = replace(claim, model_context=replace(model, model_revision="revision:sha256:" + "b" * 64))
    if not selected:
        claim = replace(claim, submission={"professional_resource": {"key": "other"}})
    try:
        successor = owner.prepare(claim)
        if (successor is current) != (selected and not current.closed):
            raise AssertionError("Unexpected resident context identity")
        return "evict" if current.closed else "keep"
    except ValueError as error:
        if str(error) != "model capability context snapshot drift" or current.closed:
            raise
        if owner.resource_counts() != {"retained": 1, "active": int(pinned)}:
            raise AssertionError("Snapshot rejection altered the resident set") from error
        return "reject"
    finally:
        if pinned:
            owner.release(current)
        owner.close()


def receipt(state, choice, actions):
    offers = [{"tool": "selected", "arguments": {"cursor": 1}}] if actions else []
    return {"provenance": {"navigation": {"schema": "gateway-navigation/1", "decision": state,
            "action_count": len(offers), "requires_choice": choice, "repeat_same_input": False}, "next_actions": offers}}


def valid_navigation(state, choice, actions):
    return navigation_state(receipt(state, choice, actions)) == state


def incomplete(busy, unresolved, gap, more, stopped):
    source = receipt("review" if unresolved else "ready", False, True)
    source["data"] = {"has_more": more}
    if busy:
        source["provenance"]["source_access_policy"] = {"retryable": False}
    if gap:
        source["data"]["window_check"] = {"state": "no_common_source"}
    if stopped:
        source["data"]["retry_same_request"] = False
    return navigation_incomplete(source)


def control_cases():
    # Exercise both adapters at the protocol boundary as well as their
    # decision tables. Review allows an explicit safe item, approval never does.
    for layer in ("source", "data", "provenance", "guidance", "action"):
        for flag in ({"requires_confirmation": True}, {"approval_required": True},
                     {"cost_exceeded": True}, {"requires_approval": True}, {"replan_required": True},
                     {"execution_allowed": False}, {"retry_same_request": False}, {"choice_points": ["scope"]}, {}):
            source = dict(receipt("ready", False, True), status="ok", data={"has_more": True})
            provenance = source["provenance"]
            action = provenance["next_actions"][0]
            controls = {"source": source, "data": source["data"], "provenance": provenance,
                        "guidance": provenance.setdefault("agent_guidance", {}), "action": action}
            controls[layer].update(flag)
            expected = [not flag or "choice_points" in flag, not flag]
            actual = [follow_permitted(source, action, automatic=auto) for auto in (False, True)]
            if actual != expected:
                raise AssertionError(f"Unexpected {layer} {flag} decision")
            yield ["control", source, expected]


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    lean = lean_binary()
    source = checked_source(SPEC)
    output = subprocess.check_output([lean, "--run", str(SPEC)], text=True, timeout=45)
    lines = verify_proofs(output.splitlines(), "Turn", PROOFS)
    sdk_cases = []
    for (name, args, function), line in zip(cases(), lines, strict=True):
        actual = function(*args)
        if line != " ".join([name, *map(word, args), word(actual)]):
            raise AssertionError(f"Python conformance failed at {line}")
        if name == "follow":
            sdk_cases.append([name, args, actual])
        if name == "navigation":
            sdk_cases.append([name, receipt(*args), args[0] if actual else "invalid"])
    sdk_cases.extend(control_cases())
    program = """
        import {readFileSync} from 'node:fs';
        const {canFollow,navigationState,observedAction,automaticContinuation}=await import(process.argv[1]);
        for (const [name,input,expected] of JSON.parse(readFileSync(0,'utf8'))){
            if(name==='control'){
                const refs = new Map([['ref',{ok:true,value:input}]]);
                let granted;
                try{granted=!!observedAction(refs,'ref','/provenance/next_actions/0');}
                catch{granted=false;}
                const automatic=!!automaticContinuation(input,x=>x);
                if(granted!==expected[0]||automatic!==expected[1])throw Error(JSON.stringify(input));
                continue;
            }
            const result=name==='follow'?canFollow(...input):navigationState(input);
            if(result!==expected)throw Error(name+' '+JSON.stringify(input));
        }"""
    subprocess.run(["node", "--input-type=module", "-e", program, SDK.as_uri()],
                   input=json.dumps(sdk_cases), text=True, check=True, timeout=30)
    reject_mutations(lean, source, FAULTS, "Turn")
    print(f"Turn verified {len(PROOFS)} theorems, {len(lines)} Python and {len(sdk_cases)} SDK decisions.")


if __name__ == "__main__":
    main()
