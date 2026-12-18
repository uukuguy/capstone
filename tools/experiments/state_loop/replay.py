"""Replay one normalized decision trace offline, closing the journal after each step."""

import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .cases import anhui
from .engine import Loop, require

HERE = Path(__file__).parent


def replay(path):
    goal, dims, reads = anhui()
    require(not path.exists(), "use a new journal")
    choices = iter(json.loads((HERE / "decisions.json").read_text()))
    while True:
        loop = Loop(path, "offline", "fixtures-1", reads)
        try:
            if not loop.state:
                loop.instruct(goal, dims)
            elif loop.state["answer"]:
                return loop.state["answer"]
            elif not loop.step():
                view = loop.view()
                choice = next(choices)
                print(view["reason"], sorted(view["evidence"]), "→", choice.get("plan", "answer"))
                loop.decide(loop.seq, choice)
        finally:
            loop.db.close()


def summary():
    records = [json.loads(line) for line in (HERE / "trials.jsonl").read_text().splitlines()]
    for arm in "ABCD":
        rows = [row for row in records if row["case"] == "anhui" and row["arm"] == arm]
        for row in rows:
            require(set(row["refs"]) == set(row["reads"]) ==
                    {"definitions", "object", "mapping", "partition", "alternate"}, "different coverage")
            require(len(row["usage"]) == len(row["plans"]) + 1, "unaccounted model request")
        yield (arm, [len(r["usage"]) for r in rows], median(r["seconds"] for r in rows),
               median(sum(i for i, _, _ in r["usage"]) for r in rows),
               median(sum(i - h for i, _, h in r["usage"]) for r in rows))


if __name__ == "__main__":
    print("Offline replay. Historical observations only.")
    with TemporaryDirectory() as directory:
        print(replay(Path(directory) / "work.db")["answer"])
    print("Historical medians. Arm, requests by trial, seconds, input, uncached input")
    for values in summary():
        print(*values)
