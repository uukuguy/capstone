"""Private, independent expectations for a closed native Work trace.

No product policy, application parser or answer generator is imported here.
Only local identity aliases and the indices of matched facts go to TLC.
"""
import hashlib
import json
import math
import re


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _number(value):
    return type(value) in (int, float) and abs(value) <= 1e100 and math.isfinite(value)


def _digest(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value))


def check_goal(goal):
    """Require an independent question and either no reads or one set of facts."""
    base = {"schema", "instruction_sha256", "mode"}
    if (not isinstance(goal, dict) or goal.get("schema") != "work-observation-goal/1"
            or not _digest(goal.get("instruction_sha256"))):
        raise ValueError("Invalid observation goal")
    if goal.get("mode") == "no_reads" and set(goal) == base:
        return
    if (set(goal) != base | {"source_sha256", "facts"} or goal["mode"] != "measurement"
            or not _digest(goal["source_sha256"]) or not isinstance(goal["facts"], list)
            or not 1 <= len(goal["facts"]) <= 64):
        raise ValueError("Invalid measurement goal")
    seen = set()
    for fact in goal["facts"]:
        if not isinstance(fact, dict) or set(fact) - {"path", "value", "absolute_error"} or "value" not in fact:
            raise ValueError("Invalid fact")
        steps, value = fact.get("path"), fact["value"]
        if (not isinstance(steps, list) or not 1 <= len(steps) <= 12
                or any(not (type(s) is int and 0 <= s <= 65535 or isinstance(s, str) and 1 <= len(s) <= 128)
                       for s in steps) or tuple(steps) in seen):
            raise ValueError("Invalid fact path")
        seen.add(tuple(steps))
        if "absolute_error" in fact:
            tolerance = fact["absolute_error"]
            if not (_number(value) and _number(tolerance) and tolerance >= 0):
                raise ValueError("Invalid absolute error")
        elif not (_number(value) or value is None or type(value) is bool or isinstance(value, str) and len(value) <= 512):
            raise ValueError("Invalid expected scalar")


def _matches(body, fact):
    for key in fact["path"]:
        if isinstance(body, list) and type(key) is int and key < len(body):
            body = body[key]
        elif isinstance(body, dict) and isinstance(key, str) and key in body:
            body = body[key]
        else:
            return False
    value = fact["value"]
    if _number(value):
        return _number(body) and abs(body - value) <= fact.get("absolute_error", 0)
    return type(body) is type(value) and body == value


def observation_goal(state, goal, alias, tools, distinct):
    candidates = set()
    facts = goal.get("facts", [])
    for key, node in state["nodes"].items():
        if (node["revision"] != state["revision"] or node.get("scope") != state["scope"]
                or node.get("tool") not in tools or node["status"] != "ok"):
            continue
        receipt = node["receipt"]
        outline = receipt["outline"]
        source, = outline["program_inputs"]
        body = json.loads(receipt["summary"], object_pairs_hook=distinct)
        matched = tuple(i for i, fact in enumerate(facts) if _matches(body, fact))
        candidates.add((alias(key), alias.fingerprint(receipt["ref"]), alias(source["sha256"]),
                        alias(body.get("sha256")), alias(outline["calculation"]["result_digest"]),
                        alias.fingerprint(body), matched))
    return dict(enabled=True, independent=goal["mode"] == "no_reads",
                instruction=alias(sha(state["instruction"])), requested=alias(goal["instruction_sha256"]),
                source=alias(goal.get("source_sha256")), observations=candidates, required=tuple(range(len(facts))))


def publication_goal(state, page, alias):
    """Compare the private delivery with the public terminal event for this exact attempt."""
    if (not isinstance(page, dict) or page.get("schema") not in {"capstone-thread-history/1",
                                                                 "capstone-conversation-history/1"}
            or not isinstance(page.get("events"), list) or not 1 <= len(page["events"]) <= 4096):
        raise ValueError("Invalid public history page")
    owner = state["scope"].get("instruction")
    binding = state["binding"]
    finals = []
    for e in page["events"]:
        if (e.get("visibility") == "public" and isinstance(e.get("attempt_id"), str)
                and owner == "pi-" + sha(e["attempt_id"] + "\0conversation")
                and e.get("event_type") in {"attempt_completed", "attempt_failed", "attempt_cancelled"}):
            finals.append(e)
    delivered = (state.get("result") or {}).get("text")
    public = None
    if len(finals) == 1:
        event = finals[0]
        if (event["event_type"] == "attempt_completed" and owner == binding["lease"]
                and binding["run"] == event["attempt_id"] and page.get("thread_id")
                and event.get("thread_id") == page["thread_id"] == binding["session"]):
            public = event["payload"].get("answer")
    return dict(enabled=True, count=len(finals), delivered=alias(delivered),
                published=alias(public) if isinstance(public, str) and public.strip() else 0)
