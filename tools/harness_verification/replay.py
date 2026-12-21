"""Project TLC witnesses onto the actual Work journal and native delivery adapter."""
from pathlib import Path
from tempfile import TemporaryDirectory

from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
from capstone_agent.native_work import NativeWork


def replay(states, path, *, register=True, admitted=False, contracted=False):
    access = Access("session", "run", "lease", "scope", "catalog",
                    {"compute": Grant("v1", ("period",), lambda args: not args)})

    def reopen():
        return Work(WorkJournal(path, "ws", "work"), lambda: access)

    work = reopen()
    calls = {}
    claim = None
    for previous, state in zip([None] + states, states):
        revision = state["rev"]
        if not previous or revision != previous["rev"]:
            plan = [dict(id=f"job{revision}", version=0, tool="compute", arguments={},
                         required=state["required"])] if admitted else None
            requirements = [dict(id="analysis", version=revision-1, start=0, quote="Analyze selected samples",
                                 required=state["required"], read=None)] if contracted else None
            work.instruct(f"input{revision}", "Analyze selected samples",
                          scope={"period": str(revision)}, expected=revision-1, read_plan=plan,
                          requirements=requirements)
        elif state["offline"] != previous["offline"]:
            if not state["offline"]:
                saved = work.journal.load()
                work = reopen()
                assert saved == work.journal.load(replay=True) == work.journal.load()
                assert saved["nodes"][f"job{revision}"]["status"] == "ok"
        elif not state["authorized"] and previous["authorized"]:
            access = None
            continue
        elif previous["phase"] == "plan":
            if admitted:
                assert work.next()["action"] == "execute"
                continue
            assert work.next()["action"] == "model"
            edits = []
            job = dict(id=f"job{revision}", tool="compute", arguments={}, version=0)
            if register and state["required"]:
                key = f"need{revision}"
                edits.append(dict(id=key, kind="question", text="Compute result", version=0, status="open"))
                job["targets"] = [key]
            work.decide(work.claim()["request"], {"changes": [*edits, job]})
            assert work.next()["action"] == "execute"
        elif previous["phase"] == "ready":
            if state["wakes"] > previous["wakes"]:
                try:
                    work.claim()
                except InvalidPlan:
                    assert work.next()["action"] == "execute"
                    return "rejected wake"
                raise AssertionError("Model displaced an executable action")
            if not state["authorized"]:
                try:
                    work.dispatch()
                except PermissionError:
                    return "rejected dispatch"
                raise AssertionError("Dispatched after revocation")
            calls[revision], = work.dispatch()
            assert work.next()["action"] == "wait"
        elif set(state["settled"]) != set(previous["settled"]):
            request, = set(state["settled"]) - set(previous["settled"])
            ok = request in state["succeeded"]
            receipt = dict(status="ok" if ok else "error", summary="data" if ok else "timeout",
                           ref=f"receipt{request}")
            accepted = work.observe(calls[request]["request"], **receipt)
            if request != revision:
                assert not accepted and work.next()["action"] == "wait"
                return "ignored stale result"
            assert accepted
        elif state["phase"] == previous["phase"] and state["wakes"] > previous["wakes"]:
            saved = work.journal.load()
            assert not work.observe(calls[revision]["request"], **receipt)
            assert work.journal.load() == saved
            return "ignored duplicate"
        elif previous["phase"] == "review":
            claim = work.claim()["request"]
        elif state["phase"] == "done":
            work.decide(claim, {}, build_answer=lambda nodes: NativeWork._delivery(
                nodes, "I will calculate it.", False))
            return work.next()["result"]["outcome"]
        else:
            raise AssertionError((previous, state))
    return "restored" if previous["offline"] and not state["offline"] else "unexpected end"


def compare(traces):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    with TemporaryDirectory() as name:
        directory = Path(name)
        for fault, expected in dict(wake="rejected wake", grant="rejected dispatch",
                                    stale="ignored stale result", duplicate="ignored duplicate",
                                    restore="restored", timeout="limited").items():
            actual = replay(traces[fault], directory / fault)
            assert actual == expected, (fault, actual)
            print(f"Work replay {fault} -> {actual}")
        timeout = traces["timeout"]
        optional = [dict(state, required=False) for state in timeout]
        assert replay(optional, directory / "optional") == "complete"
        missing = replay(timeout, directory / "missing", register=False)
        print(f"Required timeout with omitted registration -> {missing}")
        assert missing == "complete"  # Negative control. No host contract and no question.
        assert replay(timeout, directory / "required", register=False, admitted=True) == "limited"
        assert replay(optional, directory / "nonessential", register=False, admitted=True) == "complete"
        print("Host plan without model registration: required timeout limited, optional timeout complete.")
        assert replay(timeout, directory / "unbound", register=False, contracted=True) == "limited"
        print("Confirmed requirement without a bound read or model question: limited.")
