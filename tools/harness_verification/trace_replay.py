"""Drive the independent specification from real writes, then introduce one fault at a time."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import WorkJournal
from capability_agent.runtime.work_runtime import Access, Work
from trace_check import TraceError, checked_events, encode, open_rows, project, stamp, tla, validate


def example(path: Path):
    """Use real storage, including a recovery and one known failing direct operation."""
    access = Access("private-session", "private-run", "private-owner", "private-access", "private-source",
                    {"compute": Grant("v1", (), lambda args: not args)},
                    selections={"open": {"max_retries": 1}}, direct=frozenset({"open"}))

    def reopen():
        return Work(WorkJournal(path, "private-ws", "private-work", checkpoint_every=3), lambda: access)

    def claim(work, token):
        call = work.claim(managed=True)
        work.bind_dispatch(call["request"], token)
        assert work.permit_dispatch(call["request"], token, call["digest"])
        return call["request"]

    work = reopen()
    work.instruct("input", "Verify private-material", expected=0, scope={"test": "private-data"},
                  read_plan=[dict(id="measure", tool="compute", arguments={}, version=0, required=True)],
                  requirements=[dict(id="verify", version=0, required=True, read="measure", start=0,
                                     quote="Verify private-material")])
    step, = work.dispatch()
    assert work.observe(step["request"], status="ok", ref="private-verified", summary="private-result")
    # First dispatch followed by one authorized retry. A third attempt is invalid.
    selected = dict(tool="open", fingerprint="private-args")
    for i in range(2):
        action = dict(selected, id=f"op{i}", request=f"private-op{i}")
        work.decide(claim(work, f"private-ticket{i}"), {}, external=[action])
        assert work.observe(action["request"], status="error", ref=f"private-ref{i}", summary="private-error")
        work = reopen()
    request = claim(work, "private-final")
    try:
        work.decide(request, {}, external=[dict(selected, id="third", request="private-another")])
    except InvalidPlan:
        pass
    else:
        raise AssertionError("Recovery renewed the retry budget")
    work.decide(request, {"answer": dict(text="private-answer", refs=["measure"], outcome="limited",
                                         limits=["op0", "op1"])})
    access = replace(access, lease="private-next")
    work.attach(expected=work.journal.load()["seq"])
    return open_rows(path)


def check_scope(root, jar):
    """Hold execution constant. Change the declared scope and delivered references."""
    access = Access("session", "run", "owner", "access", "source",
                    {tool: Grant("v1", (), lambda args: not args) for tool in ("open", "compute")})
    text = "Inspect. Recommend."
    for variant in ("empty", "partial", "uncited", "full"):
        path = root / f"{variant}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        quotes = {"empty": [], "partial": ["Inspect."], "uncited": [text],
                  "full": ["Inspect. ", "Recommend."]}[variant]
        work.instruct("input", text, expected=0, scope={"acceptance_policy": "work-acceptance/1"},
                      read_plan=[dict(id="source", tool="open", arguments={}, version=0, required=True),
                                 dict(id="measure", tool="compute", arguments={}, version=0,
                                      required=True, depends=["source"])],
                      requirements=[dict(id=f"need{i}", version=0, required=True, read="measure",
                                         start=text.index(q), quote=q) for i, q in enumerate(quotes)])
        opened, = work.dispatch()
        assert work.observe(opened["request"], status="ok", ref="input", summary="opened")
        job, = work.dispatch()
        assert work.observe(job["request"], status="ok", ref="verified", summary="checked")
        work.deliver(dict(text="Answer", refs=[] if variant == "uncited" else ["measure"]))
        events = open_rows(path)
        validate(project(events), jar)
        review = events[-1]["patch"]["result"]["acceptance"]
        assert review["verdict"] == ("complete" if variant == "full" else "reported")
        if variant == "full":
            denied = deepcopy(events)
            denied[2]["patch"]["nodes"]["source"]["status"] = "gap"
            try:
                validate(project(checked_events(reseal(denied))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Dispatch", 4), str(exc)
            else:
                raise AssertionError("Dependent read started after a missing input")
        review.update(verdict="reported" if variant == "full" else "complete")
        try:
            validate(project(checked_events(reseal(events))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Scope", len(events)), str(exc)
        else:
            raise AssertionError(f"Unverified scope verdict {variant}")
    print("WorkTrace checked four deliveries and rejected four scope substitutions and one blocked dependency")


def interrupted_sample(path, jar):
    """Exercise the revocation path. A permit must survive as uncertainty."""
    access = Access("session", "run", "owner", "access", "source", {})
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    work.instruct("input", "Verify exit", expected=0, scope={})
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "channel")
    assert work.permit_dispatch(call["request"], "channel", call["digest"])
    owner = stamp(access.binding())
    access = None
    assert work.interrupt(owner=owner, reason="timeout")
    events = open_rows(path)
    validate(project(events), jar)
    events[-1]["patch"]["interruption"]["model"] = "none"
    try:
        validate(project(checked_events(reseal(events))), jar)
    except TraceError as exc:
        assert (exc.rule, exc.position) == ("Interruption", len(events)), str(exc)
    else:
        raise AssertionError("A permit disappeared during interruption")
    print("WorkTrace checked interrupted execution and rejected a lost permit")


def timeout_sample(path, jar):
    """A timeout may preserve checked work. It cannot turn into success."""
    access = Access("session", "run", "owner", "access", "source", {"measure": Grant("v1", (), lambda a: not a)})
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    work.instruct("input", "Explain measurement", expected=0, scope={"acceptance_policy": "work-acceptance/1"},
                  read_plan=[dict(id="sample", tool="measure", arguments={}, version=0, required=True)])
    job, = work.dispatch()
    work.observe(job["request"], status="ok", ref="verified", summary="measured")
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "channel")
    assert work.permit_dispatch(call["request"], "channel", call["digest"])
    work.deliver_timeout(call["request"], "channel", lambda _: dict(
        text="Partial answer", outcome="limited", refs=["sample"]))
    events = open_rows(path)
    validate(project(events), jar)

    def promote(event):
        # Also forge the derived assessment. Only the timeout rule can reject this.
        event["patch"]["result"].update(outcome="complete")
        event["patch"]["result"]["acceptance"].update(verdict="reported")

    controls = (
        ("Ticket", lambda e: e["details"].update(dispatch="wrong")),
        ("Delivery", lambda e: e["patch"]["result"]["references"].update(sample="wrong")),
        ("Interruption", lambda e: e["patch"]["result"].update(references={})),
        ("Interruption", lambda e: e["patch"]["interruption"].update(ticket="lost")),
        ("Interruption", lambda e: e["patch"]["interruption"].update(reason="cancelled")),
        ("Interruption", promote),
    )
    for rule, change in controls:
        bad = deepcopy(events)
        change(bad[-1])
        try:
            validate(project(checked_events(reseal(bad))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == (rule, len(events)), str(exc)
        else:
            raise AssertionError(f"Invalid model timeout passed {rule}")
    print(f"WorkTrace verified a limited timeout delivery and rejected {len(controls)} substitutions")


def reseal(events):
    """Rebuild checksums for semantic negative controls. Never write to a database."""
    previous = ""
    for i, event in enumerate(events, 1):
        event["previous"] = previous
        previous = stamp(event)
        yield event["stream"], i, encode(event), previous


def compare_observations(jar):
    with TemporaryDirectory() as tmp:
        check_scope(Path(tmp), jar)
        interrupted_sample(Path(tmp) / "interrupted.sqlite3", jar)
        timeout_sample(Path(tmp) / "timeout.sqlite3", jar)
        path = Path(tmp) / "events.sqlite3"
        events = example(path)
        saved = path.read_bytes()
        rows = project(events)
        if "private-" in tla(tuple(rows)):
            raise AssertionError("Private content reached the TLC boundary")
        validate(rows, jar)
        assert path.read_bytes() == saved
    print(f"WorkTrace checked {len(events)} committed events including restart, retry and transfer")
    tampered = list(reseal(deepcopy(events)))
    tampered[1] = (*tampered[1][:-1], "bad")
    try:
        checked_events(tampered)
    except TraceError as exc:
        assert (exc.rule, exc.position) == ("Ledger", 2)
    else:
        raise AssertionError("Invalid checksums escaped the input validator")

    positions = {typ: [n for n, e in enumerate(events, 1) if e["kind"] == typ]
                 for typ in {e["kind"] for e in events}}
    def at(key):
        return positions[key][0]

    controls = (
        ("Lifecycle", 1, 1, lambda e: e["patch"].update(revision=2)),
        ("Budget", at("model_claim"), at("model_claim"), lambda e: e["patch"].update(model_count=4)),
        ("Ticket", at("model_claim"), at("model_claim"), lambda e: e["patch"]["claim"].pop("dispatch_owner")),
        ("Ticket", at("model_permit"), at("model_permit"), lambda e: e["details"].update(revision=9)),
        ("Dispatch", at("decision"), at("decision"), lambda e: e["patch"]["nodes"]["op0"].update(tool="foreign")),
        ("Receipt", 3, 3, lambda e: e["details"].update(request="foreign")),
        ("Retry", 1, positions["decision"][1], lambda e: e["patch"]["binding"]["selections"]["open"].update(max_retries=0)),
        ("Delivery", positions["decision"][-1], positions["decision"][-1],
         lambda e: e["patch"]["result"]["references"].update(measure="stale")),
        ("Delivery", positions["decision"][-1], positions["decision"][-1],
         lambda e: e["patch"].setdefault("nodes", {}).update(
             measure=dict(events[2]["patch"]["nodes"]["measure"], status="error"))),
    )
    for rule, index, expected, change in controls:
        altered = deepcopy(events)
        change(altered[index - 1])
        if rule == "Retry":
            # The policy is part of the owner digest. Preserve all valid dispatch tickets.
            old = stamp(events[0]["patch"]["binding"])
            new = stamp(altered[0]["patch"]["binding"])
            for event in altered:
                ticket = event["patch"].get("claim")
                if ticket and ticket.get("dispatch_owner") == old:
                    ticket["dispatch_owner"] = new
        forged = checked_events(reseal(altered))
        try:
            validate(project(forged), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == (rule, expected), (rule, expected, str(exc))
        else:
            raise AssertionError(f"Missing {rule} counterexample")
    prefix = project(events[:at("model_permit")])
    validate(prefix, jar, closed=False)
    try:
        validate(prefix, jar)
    except TraceError as exc:
        assert exc.rule == "Unfinished" and exc.position == at("model_permit")
    else:
        raise AssertionError("An open request was mistaken for completed work")
    print(f"WorkTrace rejected {len(controls)} semantic faults, a corrupt chain and a premature close")
