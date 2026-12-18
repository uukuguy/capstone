"""Replay semantic decisions. Stop one process between solve and journal receipt."""

import json
from multiprocessing import get_context
from pathlib import Path
from uuid import uuid4

from .engine import Loop, encode, require
from .grid import deliver, grid_reads, scoped_reads
from .intent import resolve
from .intent_cases import GRANTS, QUESTIONS


def trials():
    lines = Path(__file__).with_name("intent-trials.jsonl").read_text().splitlines()
    for i, line in enumerate(lines):
        row = json.loads(line)
        require(row["i"] == i, "wrong question")
        yield QUESTIONS[i], row["proposal"]


def advance(root, question, proposal, grants, *, start):
    action, request = resolve(question, lambda _: proposal, grants)
    require(action == "rank", "no authority dispatch")
    model, kinds = request
    reads = scoped_reads(grid_reads(root), kinds)
    loop = Loop(root / "work.db", root.name, "intent-1", reads)
    try:
        if start:
            require(not loop.state, "work exists")
            loop.instruct(question, {"model": model})
            loop.decide(loop.seq, dict(plan=list(kinds), issue=question, basis=[],
                                       hypothesis="等待核验"), include_inputs=True)
            require(loop.step() and loop.state["receipts"]["network"]["status"] == "ok",
                    "network unavailable")

            def save(ref, run, scope, inputs):
                # Private completion store stands in for a queryable job service.
                outcome = run(scope, inputs)
                with (root / "completed.json").open("x") as file:
                    file.write(encode([root.name, loop.seq, ref, inputs, outcome]))

            require(loop.step(submit=save) and set(loop.state["pending"]) == {"solve"},
                    "expected pending solve")
            return

        state = loop.state
        require(state.get("goal") == question and state["scopes"] == {"model": model}
                and not state["stopped"] and set(state["pending"]) == {"solve"},
                "task changed or no pending solve")

        def collect(ref):
            saved = root / "completed.json"
            if not saved.exists():
                raise TimeoutError
            work, seq, identity, inputs, outcome = json.loads(saved.read_text())
            network = loop._original(state["receipts"]["network"])
            require((work, seq, identity, inputs) == (root.name, loop.seq, ref, {"network": network}),
                    "wrong completion")
            result = outcome[2]
            require(all(result[k] == v for k, v in network.items()), "source changed")
            from pandapower_domain.authority import ContentReferenceVerifier

            errors = ContentReferenceVerifier(root).audit_answer_references(
                tuple(result["evidence_refs"]), (result["result_ref"],))
            require(not errors, "invalid result references")
            return outcome

        require(loop.step(collect=collect) and state["receipts"]["solve"]["status"] == "ok",
                "cannot reconcile solve")
        while loop.step():
            pass
        loop.decide(loop.seq, deliver(loop, list(kinds), kinds))
        issued = [json.loads(body)["id"] for body, in loop.db.execute(
            "SELECT body FROM log WHERE kind='dispatch' ORDER BY seq")]
        require(len(set(issued)) == len(issued) and issued.count("solve") == 1, "duplicate dispatch")
        return state["answer"]["answer"], issued
    finally:
        loop.db.close()


def main():
    directory = Path(__file__).resolve().parents[3] / "runs" / ("intent-" + uuid4().hex)
    print(directory)
    for i, (question, proposal) in enumerate(trials()):
        action, request = resolve(question, lambda _: proposal, GRANTS)
        if action != "rank":
            print(i, action)
            continue
        root = directory / str(i)
        root.mkdir(parents=True)
        args = (root, question, proposal, GRANTS)
        worker = get_context("spawn").Process(target=advance, args=args, kwargs={"start": True})
        worker.start()
        worker.join()
        require(worker.exitcode == 0, "initial worker failed")
        print(i, request, advance(*args, start=False))


if __name__ == "__main__":
    main()
