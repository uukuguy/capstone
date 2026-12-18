"""Re-execute recorded plans against fresh gridctl workspaces without a model."""

import json
from pathlib import Path
import sqlite3
from statistics import median
from uuid import uuid4

from .engine import require
from .grid import experiment


def records():
    data = Path(__file__).with_name("grid-trials.jsonl").read_text()
    return [json.loads(line) for line in data.splitlines()]


def verify(root, row):
    choices = iter(row["choices"])
    actual = experiment(root, row["model"], row["required"], lambda _: next(choices),
                        indexed=row["indexed"], auto_finish=row["auto_finish"])
    require(next(choices, None) is None, "unused model decision")
    require(actual["answer"]["answer"] == row["answer"], "display result changed")
    require(actual["solution"]["counts"] == row["counts"], "coverage changed")
    require(actual["solution"]["revision_ref"] == row["revision_ref"], "model revision changed")
    db = sqlite3.connect(root / "work.db")
    try:
        claims = db.execute("SELECT count(*) FROM log WHERE kind='model_claim'").fetchone()[0]
        require(claims == len(row["choices"]), "unaccounted model dispatch")
        require((actual["answer"].get("origin") == "host") == row["auto_finish"],
                "unexpected delivery owner")
        issued = [json.loads(v)["id"] for v, in db.execute(
            "SELECT body FROM log WHERE kind='dispatch' ORDER BY seq")]
    finally:
        db.close()
    require(issued == actual["resumed"] == row["dispatched"], "different dispatch sequence")
    require(len(set(issued)) == len(issued) and issued.count("solve") == 1, "duplicate work")
    return actual


def main():
    data = records()
    for indexed in (False, True):
        for finish in (False, True):
            group = [r for r in data if r["indexed"] == indexed and r["auto_finish"] == finish]
            print("Historical", "indexed" if indexed else "flat", "host" if finish else "model",
                  [len(r["usage"]) for r in group], "median seconds", median(r["seconds"] for r in group))
    directory = Path(__file__).resolve().parents[3] / "runs" / ("grid-loop-" + uuid4().hex)
    print("Fresh local receipts:", directory)
    for row in data:
        if row["indexed"] and row["auto_finish"]:
            result = verify(directory / row["name"], row)
            print(row["model"], row["required"], result["answer"]["answer"])


if __name__ == "__main__":
    main()
