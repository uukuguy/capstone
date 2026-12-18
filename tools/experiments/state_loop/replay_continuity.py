"""Offline replay of normalized action selections. Timings come from the archived trials."""

from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import json

from .continuity import REQUIRED, open_work, run
from .engine import require


def trials():
    path = Path(__file__).with_name("continuity-trials.jsonl")
    for line in path.read_text().splitlines():
        row = json.loads(line)
        if "reads_by_revision" in row:
            if row["phase"] == "corrected":
                row["outcomes"] = False  # Captured before the outcome index existed.
            yield row


def verify(path, row):
    # Replay targets only. No generated private deliberation, retries or model calls.
    actions = iter(call["action"] for call in row["calls"])

    def recorded(_):
        action = next(actions)
        if isinstance(action, str):
            return {"select": action, "refs": sorted(REQUIRED)}
        return {"issue": "replay", "hypothesis": "check observations", "plan": action, "basis": []}

    current = run(path, row["source"], "linked", False, recorded,
                  typed=True, autonomous=True, outcomes=row["outcomes"])
    require(next(actions, None) is None and current["revision"] == 2, "incomplete trace")
    require(current["answer"] == row["answer"] and set(current["refs"]) == set(row["refs"]),
            "answer or reference mismatch")
    expected = {"signed": "D2|818|signed", "ledger": "D2|810|ledger"}
    require(current["answer"].splitlines()[0] == expected[row["source"]], "wrong resolution")
    loop = open_work(path, row["source"])
    issued = []
    try:
        claims = loop.db.execute("SELECT count(*) FROM log WHERE kind='model_claim'").fetchone()[0]
        require(claims == len(row["calls"]), "unaccounted model dispatch")
        for kind, body in loop.db.execute("SELECT kind,body FROM log ORDER BY seq"):
            if kind == "instruction":
                issued.append([])
            if kind == "dispatch":
                issued[-1].append(json.loads(body)["id"])
    finally:
        loop.db.close()
    require(issued == row["reads_by_revision"], "dispatch history changed")
    first, second = issued
    require(len(first) + len(second) == 49 and current["dispatches"] == 49, "unexpected volume")
    require(len([k for k in first if k.startswith("qty")]) == 6 and len(set(first)) == len(first),
            "invalid correction boundary")
    contracts = [k for k in first + second if k.startswith("terms")]
    require(Counter(contracts) == Counter(f"terms{i:02}" for i in range(1, 21)), "contract reuse failed")
    require(all(second.count(f"qty{i:02}") == 1 for i in range(1, 21)), "stale or duplicate balance")


def main():
    records = list(trials())
    with TemporaryDirectory() as folder:
        for i, row in enumerate(records):
            verify(Path(folder) / f"{i}.db", row)
    print("Offline replay passed.", len(records), "traces. Historical medians follow.")
    for indexed in (False, True):
        group = [r for r in records if r["outcomes"] == indexed]
        print("Outcome index" if indexed else "Flat list",
              "requests", median(len(r["usage"]) for r in group),
              "seconds", round(median(r["seconds"] for r in group), 4),
              "input", median(sum(i for i, _, _ in r["usage"]) for r in group),
              "uncached", median(sum(i - c for i, _, c in r["usage"]) for r in group))


if __name__ == "__main__":
    main()
