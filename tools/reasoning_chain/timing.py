"""Local-only timing projection from Capstone's authorized session handoff ZIPs.

Only read manifest.json and execution/capstone/events.jsonl. Emit aggregate
numbers, fixed labels and ordinal positions. Run one experiment arm at a time.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from math import ceil
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

EVENTS = "execution/capstone/events.jsonl"
FINAL = {"completed", "failed", "cancelled", "blocked"}
OUTCOMES = {"attempt_completed", "attempt_delivery_recovered", "attempt_failed",
            "attempt_cancelled", "attempt_interrupted"}
KINDS = ("main", "summary", "analysis")
USAGE = ("input", "output", "cacheRead", "cacheWrite")
INPUT_GROUPS = ("system", "tools", "messages", "tool_results")


def require(ok):
    if not ok:
        raise ValueError("inconsistent or unsupported timing evidence")


def read_events(path):
    """Check package identity and the event member, without unpacking other members."""
    with ZipFile(path) as archive:
        require(len(archive.namelist()) == len(set(archive.namelist())))
        require(archive.getinfo("manifest.json").file_size <= 16 * 1024**2)
        require(archive.getinfo(EVENTS).file_size <= 64 * 1024**2)
        manifest = json.loads(archive.read("manifest.json"))
        require(manifest["schema"] == "capstone-debug-session-handoff/1")
        package = manifest.pop("package_id")
        encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
        require(sha256(encoded).hexdigest() == package)
        member, = (m for m in manifest["members"] if m["path"] == EVENTS)
        raw = archive.read(EVENTS)
        require(member["size"] == len(raw) and sha256(raw).hexdigest() == member["sha256"])
    return package, (json.loads(line) for line in BytesIO(raw))


def _total(values):
    return sum(values) if values else None


def _busy(intervals):
    """Time covered by at least one started and finished pool request."""
    if not intervals:
        return None
    total = end = 0
    for start, finish in sorted(intervals):
        total += max(0, finish - max(start, end))
        end = max(end, finish)
    return total


def _clock(row):
    value = row.get("occurred_at")
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return round(parsed.timestamp() * 1000)
    return None


def _distribution(values):
    require(all(type(v) is int and 0 <= v <= 100_000_000 for v in values))
    return {"n": len(values), "sum": _total(values), "max": max(values, default=None)}


def _prefix_changes(contexts):
    # The key is local to a model runtime. Never report or compare raw fingerprints across attempts.
    prints = [row.get("prefix_fingerprint") for row in contexts if row["kind"] == "main"]
    adjacent = [(a, b) for a, b in zip(prints, prints[1:]) if a and b]
    return {"observed": sum(bool(v) for v in prints), "adjacent": len(adjacent),
            "changes": sum(a != b for a, b in adjacent)}


def _attempt(rows):
    pool, contexts = {}, {}
    start = finish = None
    outcome = "unknown"
    tools = errors = 0
    for row in rows:
        kind = row["event_type"]
        if kind == "attempt_started" and start is None:
            start = _clock(row)
        if kind in OUTCOMES:
            outcome, finish = kind, _clock(row)
        if kind != "runtime_event":
            continue
        tools += row.get("native_stage") == "tool_execution_start"
        errors += row.get("native_stage") == "tool_execution_end" and row.get("is_error") is True
        if "model_request_pool" in row:
            event = row["model_request_pool"]
            prev = pool.get(event["request_id"], {})
            require(prev.get("status") not in FINAL)
            for key in ("queued_at_ms", "started_at_ms", "first_content_at_ms", "finished_at_ms"):
                if key in event:
                    require(type(event[key]) is int and 0 <= event[key] < 2**53)
                    require(key not in prev or prev[key] == event[key])
            pool[event["request_id"]] = {**prev, **event}
        if "model_context_usage" in row:
            event = row["model_context_usage"]
            prev = contexts.get(event["request_id"], {})
            require(event["kind"] in KINDS and prev.get("state", "started") == "started")
            require(not prev or prev["kind"] == event["kind"])
            contexts[event["request_id"]] = {**prev, **event}

    intervals, queues, first, tail = [], [], [], []
    slowest = None
    for event in pool.values():
        q, s, f, e = (event.get(key) for key in (
            "queued_at_ms", "started_at_ms", "first_content_at_ms", "finished_at_ms"))
        times = [t for t in (q, s, f, e) if t is not None]
        require(times == sorted(times))
        require((e is not None) == (event["status"] in FINAL))
        if s is None:
            require(f is None and event["status"] != "completed")
            continue
        if q is not None:
            queues.append(s - q)
        if f is not None:
            first.append(f - s)
            if e is not None:
                tail.append(e - f)
        if e is not None:
            intervals.append((s, e))
            if slowest is None or e - s > slowest["duration_ms"]:
                slowest = {"duration_ms": e - s, "to_first_delta_ms": None if f is None else f - s,
                           "after_first_delta_ms": None if f is None else e - f,
                           "status": event["status"]}
                slowest_id = event["request_id"]

    done = [row for row in contexts.values() if row["state"] in {"completed", "failed"}]
    tokens = {key: _distribution([r["usage"][key] for r in done if key in r.get("usage", {})])
              for key in USAGE}
    if slowest is not None:
        linked = [r for r in done if r.get("dispatch_id") == slowest_id]
        if len(linked) == 1:
            slowest["kind"] = linked[0]["kind"]
            slowest["tokens"] = {key: linked[0].get("usage", {}).get(key) for key in USAGE}
    estimates = {key: _distribution([r["estimated_input"][key] for r in contexts.values()
                                     if key in r.get("estimated_input", {})])
                 for key in INPUT_GROUPS}

    return {
        "outcome": outcome,
        "attempt_ms": finish - start if start is not None and finish is not None and finish >= start else None,
        "tool_starts": tools, "tool_errors": errors,
        "observed_pool_requests": len(pool),
        "started": sum("started_at_ms" in v for v in pool.values()),
        "terminal": {state: sum(v["status"] == state for v in pool.values()) for state in sorted(FINAL)},
        "timed": len(intervals), "busy_ms": _busy(intervals),
        "request_sum_ms": _total([e - s for s, e in intervals]),
        "queue_n": len(queues), "queue_sum_ms": _total(queues),
        "first_delta_n": len(first), "to_first_delta_sum_ms": _total(first),
        "after_delta_n": len(tail), "after_first_delta_sum_ms": _total(tail),
        "observed_contexts": {k: sum(v["kind"] == k for v in contexts.values()) for k in KINDS},
        "tokens": tokens, "estimated_input": estimates, "main_prefix": _prefix_changes(contexts.values()),
        "slowest_timed_request": slowest,
    }


def summarize(events, *, prior_attempts=None):
    attempts = defaultdict(list)
    previous = 0
    for row in events:
        seq = row["event_seq"]
        require(type(seq) is int and seq > previous)
        previous = seq
        if row.get("attempt_id"):
            attempts[row["attempt_id"]].append(row)
    if prior_attempts is not None:
        require(prior_attempts.isdisjoint(attempts))
        prior_attempts.update(attempts)
    return [_attempt(rows) for rows in attempts.values()]


def report(paths):
    batches, known = [], set()
    prior_attempts = set()
    for path in paths:
        package, events = read_events(path)
        require(package not in known)
        known.add(package)
        batches.append(summarize(events, prior_attempts=prior_attempts))
    rows = [row for batch in batches for row in batch]
    # Do not turn missing timing or an unfinished request into a zero.
    quantiles = {}
    for key in ("attempt_ms", "busy_ms", "started", "tool_starts"):
        values = sorted(r[key] for r in rows if r[key] is not None
                        and (key not in {"busy_ms", "started"} or
                             r["observed_pool_requests"] and r["timed"] == r["started"]
                             and sum(r["terminal"].values()) == r["observed_pool_requests"]))
        n = len(values)
        quantiles[key] = {"n": n, **{f"p{p}": values[ceil(n*p/100)-1] if n else None for p in (50, 95)}}
    return {"schema": "capstone-local-timing/1", "attempts": len(rows),
            "nearest_rank": quantiles, "sessions": batches}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python3 timing.py SESSION.zip [SESSION.zip ...]")
    try:
        print(json.dumps(report(map(Path, sys.argv[1:])), allow_nan=False, indent=2))
    except (ValueError, BadZipFile, OSError, KeyError, TypeError, AttributeError, RuntimeError, OverflowError):
        raise SystemExit("Invalid, unreadable, inconsistent or duplicate local session package.") from None
