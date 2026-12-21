"""Compare one-at-a-time proposals and an admitted dependency chain. No provider or service."""
from pathlib import Path
from tempfile import TemporaryDirectory

from capability_agent.runtime.work_graph import Grant, digest
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
from capstone_agent.native_work import NativeWork


def run(steps, *, planned, admitted=False, contracted=False):
    """Each step is a trusted, read-only fixture callable. Do not execute model code here."""
    with TemporaryDirectory() as tmp:
        journal = WorkJournal(Path(tmp) / "work.db", "test", "comparison")
        access = Access("s", "r", "l", "scope", "catalog",
                        {name: Grant("v1", (), lambda args: not args) for name in steps})
        work = Work(journal, lambda: access)
        keys = list(steps)
        need = dict(id="need", kind="question", status="open", text="Checked result", version=0)
        jobs = [dict(id=key, version=0, tool=key, arguments={}, targets=["need"],
                     depends=keys[i-1:i] if i else []) for i, key in enumerate(keys)]
        if not jobs:
            raise ValueError("Select at least one action")
        if admitted and not planned:
            raise ValueError("An admitted chain must use host dispatch")
        plan = None
        if admitted:
            # The application requires the final check. Its inputs are prerequisites.
            plan = [dict({k: v for k, v in job.items() if k != "targets"}, required=job["id"] == keys[-1])
                    for job in jobs]
        if contracted and not admitted:
            raise ValueError("The check must be an admitted read")
        requirements = [dict(id="deliverable", version=0, start=12, quote="checked result",
                             required=True, read=keys[-1])] if contracted else None
        work.instruct("start", "Produce the checked result", scope={}, expected=0, read_plan=plan,
                      requirements=requirements)
        if planned and not admitted:
            work.decide(work.claim()["request"], {"changes": [need, *jobs]})
        value = None
        executed = []
        for i, key in enumerate(keys):
            if planned:
                if work.next()["action"] != "execute":
                    raise ValueError("Unexpected model request before a planned action")
                call, = work.dispatch()
            else:
                call = dict(id=key, request=f"call{i}", tool=key, fingerprint=digest([key, {}]))
                work.decide(work.claim()["request"], {} if i else {"changes": [need]}, external=[call])
            if call["tool"] != key:
                raise ValueError("Order changed")
            executed.append(key)
            try:
                value = steps[key](value)
            except TimeoutError:
                work.observe(call["request"], status="error", summary="timeout", ref=f"receipt{i}")
                value = None
                break
            work.observe(call["request"], status="ok", summary="ready", ref=f"receipt{i}")
        claim = work.claim()
        records = None if value is None or admitted else [
            dict(id="checked", kind="finding", text="Checked", status="supported",
                 version=0, refs=executed, targets=["need"])]
        work.decide(claim["request"], {}, records=records,
                    build_answer=lambda nodes: NativeWork._delivery(
                        nodes, "Result available" if value is not None else "Computation incomplete", False))
        state = journal.load(replay=True)
        return dict(claims=state["model_count"], dispatched=state["read_count"],
                    executed=executed, value=value, outcome=state["result"]["outcome"],
                    limits=state["result"]["limits"])
