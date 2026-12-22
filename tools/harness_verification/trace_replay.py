"""Drive the independent specification from real writes, then introduce one fault at a time."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from capability_agent.runtime.work_graph import Grant, InvalidPlan
from capability_agent.runtime.work_journal import PLANNING, WorkJournal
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


def output_sample(root, jar):
    """Use a real selection and journal. Replay altered inputs with valid event checksums."""
    from capstone_agent.native_series_report import output_notice
    from capstone_agent.work_selection import compile_selection, selected_report

    resource = dict(resource_id="private-source", version=7, sha256="a" * 64)
    text = "Last 60 seconds."
    selection = {"schema": "work-selection/2", "delivery": "report", "requirements": [
        dict(resource, id="selected", start=0, quote=text, operation="series", parameters=dict(last_seconds=60))]}
    plan, rules = compile_selection(selection, text, [resource])
    target = rules[0]["read"]
    inputs = dict(schema="work-inputs/1", attached=[resource["resource_id"]])
    scope = dict(acceptance_policy="work-acceptance/1", product_policy="measurement-delivery/5",
                 material_policy="material-receipt/3", output_read=target, work_inputs=stamp(inputs),
                 output_selection=selected_report(selection, text, inputs))
    access = Access("session", "run", "owner", "grant", "source", {
        "agent_resource_open": Grant("v1", (), lambda args: True),
        "agent_series_analyze": Grant("v1", None, lambda args: True)})
    source = dict(id=resource["resource_id"], version=resource["version"], sha256=resource["sha256"])
    for mode in ("success", "blocked", "short"):
        path = root / f"output-{mode}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        work.instruct("ins", text, scope=scope, expected=0, read_plan=plan, requirements=rules)
        job, = work.dispatch()
        assert work.next()["action"] == "wait"
        if mode == "blocked":
            assert work.observe(job["request"], status="error", summary="Not available.", ref="error")
        else:
            assert work.observe(job["request"], status="ok", summary="Opened", ref="private-open",
                                outline=dict(material=dict(source, coverage="preview", bytes=4096)))
            call, = work.dispatch()
            if mode == "success":
                assert work.observe(call["request"], status="ok", summary="Checked", ref="private-result",
                                    outline=dict(program_inputs=[source], calculation=dict(options=call["arguments"])))
            else:
                assert work.observe(call["request"], status="error", summary="Not enough data", ref="error",
                                    outline=dict(rejected="window_too_long"))
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        state = work.journal.load()
        if mode == "success":
            work.deliver(dict(text="Checked.", refs=[target]), expected=state["seq"])
        else:
            extra = [plan[0]["id"]] if mode == "short" else []
            work.finish_limit(output_notice(state), capacity=1, expected=state["seq"], additional_limits=extra)
        events = open_rows(path)
        rows = project(events)
        assert isinstance(scope["output_selection"], str)
        assert not any(v in tla(tuple(rows)) for v in (text, "private-", scope["output_selection"]))
        validate(rows, jar)
        for mutation in ("author", "outcome", "source" if mode == "success" else "caption"):
            changed = deepcopy(events)
            at = len(changed)
            if mutation == "author":
                changed[-1]["details"]["author"] = "model"
            elif mutation == "outcome":
                changed[-1]["details"]["reason"] = "no_progress"
            elif mutation == "source":
                at -= 1
                observed = changed[at - 1]["patch"]["nodes"][target]
                observed["receipt"]["outline"]["program_inputs"][0]["version"] += 1
            else:
                changed[-1]["patch"]["result"]["text"] += " A private answer."
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Output", at), str(exc)
            else:
                raise AssertionError("Invalid selected output passed replay")
    print("WorkTrace checked three selected outputs after restart and rejected nine substitutions.")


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


def draft_sample(path, jar):
    """A model may explain a concept but cannot pass off a guess or stop at a usable header."""
    from trace_check import draft_quantity
    from trace_goal import sha
    from capstone_agent.native_series_report import bind_report, check_draft
    from capstone_agent.reader_notation import unbound_number
    opener, series = "agent_resource_open", "agent_series_analyze"
    access = Access("session", "run", "owner", "access", "source",
                    {opener: Grant("v1", None, lambda args: "resource_id" in args)},
                    selections={series: {}}, direct=frozenset({series}))
    notation = (r"$$\ddot{x} + 2\zeta\omega_n\dot{x} + \omega_n^2 x = 0$$" + "\n"
                "- 指标为 0：甲。\n- 指标在 0 和 1 之间：乙。\n- 指标等于 1：丙。\n- 指标大于 1：丁。")
    for body in (notation, notation.replace("指标等于", "另一项等于"), notation.replace("2\\zeta", "2.5\\zeta"),
                 notation.replace("= 0$$", "= 0.789$$"), notation.replace("2\\zeta", "2 Hz"), "1. Heading",
                 r"$0 < \eta < 1$, $\eta = 1$.", "0 < x < 1, x = 1 Hz"):
        for independent in (False, True):
            for placed in (body, body + "\n1.234 Hz", "0.789\n" + body):
                actual = unbound_number(placed, independent=independent)
                assert actual == draft_quantity(placed, independent=independent)
                if placed != body:
                    assert actual
    for source in ("attached", "preview", "previous"):
        prepared, previous = source == "preview", source == "previous"
        scope = dict(material_policy="material-receipt/3", draft_policy="file-draft/4", series_reference="{}",
                     work_inputs=stamp({"schema": "work-inputs/1", "attached": [] if previous else ["private-input"]}))
        if previous:
            scope["recheck_0"] = stamp("previous")
        store = path.with_name(f"draft-{source}.sqlite3")
        work = Work(WorkJournal(store, "ws", "work"), lambda: access)
        plan = [dict(id="open", tool=opener, arguments={"resource_id": "private-input"}, version=0,
                     required=False)] if prepared else []
        work.instruct("input", "Explain", expected=0, scope=scope, read_plan=plan)
        if prepared:
            call, = work.dispatch()
            material = dict(id="private-input", version=1, sha256="a"*64, coverage="preview", bytes=4096,
                            variable="private-name", clock=dict(column=1, step_us=20000))
            work.observe(call["request"], status="ok", ref="private-ref", summary="Opened.", outline=dict(material=material))
        claim = work.claim(managed=True)
        work.bind_dispatch(claim["request"], "token")
        assert work.permit_dispatch(claim["request"], "token", claim["digest"])
        state = work.journal.load()
        answer = (r"1. When 0 < x < 1 the boundaries are x = 0, x = 1. $$x=\frac{a}{2\sqrt{bc}}$$"
                  r" $0 < \zeta < 1$, $\zeta = 1$, $\zeta = 0$.")
        if prepared:
            answer = "I can stop here."
        else:
            if previous:
                answer = notation
            check_draft(state, answer)
        result = bind_report(state["nodes"], dict(text=answer, outcome="complete", refs=[]), "Explain")
        # Compose a deliberately premature final decision at the Kernel boundary,
        # bypassing the host. The trace checker must still find it.
        work.decide(claim["request"], {"answer": result})
        events = open_rows(store)
        if not prepared:
            goal = dict(schema="work-observation-goal/1", instruction_sha256=sha("Explain"), mode="no_reads")
            validate(project(events, expected_observation=goal), jar)
            limited = deepcopy(events)
            limited[-1]["patch"]["result"].update(outcome="limited", text="No further action was available.")
            try:
                validate(project(checked_events(reseal(limited)), expected_observation=goal), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("ObservationGoal", len(events)), str(exc)
            else:
                raise AssertionError("A limited stop was counted as an independent answer")
        if prepared:
            invalid = [answer]
        elif previous:
            invalid = [notation + "\n1.234 Hz", "0.789\n" + notation, notation.replace("指标为", "别名为")]
        else:
            invalid = ["1.234 Hz", "1. ０.７８９", "x = 1e-3", "0 < x < 1, x = 0.789",
                       r"$0 < \zeta < 1$, $\zeta = 0.789$", notation]
        for body in invalid:
            try:
                check_draft(state, body)
            except InvalidPlan:
                pass
            else:
                raise AssertionError("Host admitted an unsupported answer")
            fault = deepcopy(events)
            if not prepared:
                fault[-1]["patch"]["result"]["text"] = body
            try:
                validate(project(checked_events(reseal(fault))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Draft", len(events)), str(exc)
            else:
                raise AssertionError("Premature draft passed the trace check")
    print("Host and WorkTrace rejected ten unsupported, mixed or premature deliveries.")


def guidance_sample(path, jar):
    """Use a real control receipt and replay substitutions of its answer and citation."""
    from capstone_agent.native_series_report import bind_report
    name = "agent_runtime_tools"
    access = Access("session", "run", "owner", "access", "source", {name: Grant("v1", None, lambda args: True)},
                    guidance=frozenset({name}))
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    work.instruct("input", "Check", expected=0, scope={"material_policy": "material-receipt/3"},
                  read_plan=[dict(id="guide", tool=name, arguments={}, version=0, required=False)])
    call, = work.dispatch()
    work.observe(call["request"], status="ok", ref="private-record", summary="Private")
    delivery = bind_report(work.journal.load()["nodes"], dict(text="Invalid", outcome="complete", refs=[]), "Check")
    work.deliver(delivery)
    events = open_rows(path)
    validate(project(events), jar)
    for patch in (dict(text="Invalid"), dict(references={"guide": "private-record"}), dict(limits=[])):
        changed = deepcopy(events)
        changed[-1]["patch"]["result"].update(patch)
        try:
            validate(project(checked_events(reseal(changed))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Guidance", len(events)), str(exc)
        else:
            raise AssertionError("A directory was allowed to stand in for evidence")
    print("WorkTrace rejected three directory-only delivery substitutions.")


def material_sample(path, jar):
    """Drive the real coverage renderer. TLC uses its own versioned caption grammar."""
    from capstone_agent.native_series_report import bind_report
    name = "agent_resource_open"
    access = Access("session", "run", "owner", "access", "source",
                    {name: Grant("v1", (), lambda args: set(args) == {"resource_id"})})
    for count in (1, 2):
        store = path.with_name(f"material-{count}.sqlite3")
        work = Work(WorkJournal(store, "ws", "work"), lambda: access)
        instruction = "只看最后60秒。" if count == 1 else "Compare both sources."
        plan = [dict(id=f"open{i}", tool=name, arguments=dict(resource_id=f"file{i}"), version=0, required=True)
                for i in range(count)]
        work.instruct("input", instruction, expected=0, scope={"material_policy": "material-receipt/2"}, read_plan=plan)
        for i, call in enumerate(work.dispatch(count)):
            item = dict(id=call["arguments"]["resource_id"], version=3, sha256=str(i)*64,
                        coverage="preview", bytes=4096)
            assert work.observe(call["request"], status="ok", ref=f"preview{i}", summary="Opened.",
                                outline={"material": item})
        original = "The full 60 seconds were processed."
        reply = bind_report(work.journal.load()["nodes"], dict(outcome="complete", text=original, refs=[]), instruction)
        caption = reply["text"]
        assert isinstance(caption, str) and caption != original and reply["outcome"] == "limited"
        work.deliver(reply)
        events = open_rows(store)
        validate(project(events), jar)
        change = ("4096", "4095") if count == 1 else ("2 file", "1 file")
        for body in (original, caption.replace(*change), original + "\n\n" + caption):
            changed = deepcopy(events)
            changed[-1]["patch"]["result"]["text"] = body
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Material", len(changed)), str(exc)
            else:
                raise AssertionError("A claim replaced an independently checked result")
    print("WorkTrace checked two preview captions and rejected six substituted answers")


def range_sample(path, jar):
    """Request IDs and catalog navigation never reset verified input coverage."""
    tool = "agent_resource_read"
    for archived in (False, True):
        access = Access("session", "run", "owner", "access", "source", {}, direct=frozenset({tool}),
                        selections={} if archived else {tool: {"max_retries": 1}})
        db = path.with_name(f"ranges-{archived}.sqlite3")
        work = Work(WorkJournal(db, "ws", "work"), lambda: access)
        work.instruct("input", "Read an interval", expected=0, scope={"material_policy": "material-receipt/3"})
        for i, offset in enumerate((0, 0) if archived else (0, 0, 128)):
            request = work.claim(managed=True)
            work.bind_dispatch(request["request"], "channel")
            assert work.permit_dispatch(request["request"], "channel", request["digest"])
            sig = stamp({"resource_id": "private-input", "offset": offset, "length": 128})
            key = f"read{i}"
            work.decide(request["request"], {}, external=[dict(tool=tool, request=key, id=key, fingerprint=sig)])
            if i or archived:
                material = dict(id="private-input", version=1, sha256="a" * 64, coverage="range", bytes=128, offset=offset)
                assert work.observe(key, status="ok", ref=key, summary="Staged", outline={"material": material})
            else:
                assert work.observe(key, status="error", ref=key, summary="Input unavailable")
        work.deliver(dict(text="Partial input.", outcome="limited", refs=[], limits=[]))
        events = open_rows(db)
        validate(project(events), jar)
        if archived:
            try:
                validate(project(events, current_references=True), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("RangeRead", len(events)-2), str(exc)
            else:
                raise AssertionError("A successful range was read twice")
    print("WorkTrace accepted a confirmed retry and a new range. Rejected a repeated successful range.")

    from capstone_agent.native_series_report import bind_report
    for matched in (False, True):
        db = path.with_name(f"stage-{matched}.sqlite3")
        access = Access("session", "run", "owner", "access", "source", {}, direct=frozenset({tool}),
                        selections={tool: {"max_retries": 1}})
        work = Work(WorkJournal(db, "ws", "work"), lambda: access)
        scope = dict(material_policy="material-receipt/3", draft_policy="file-draft/3", series_reference="{}",
                     recheck_0="c" * 64, staged_source=stamp(["c" * 64, "private-input", 1, "a" * 64]))
        instruction = "核对文件" if matched else "Check the file"
        work.instruct("input", instruction, expected=0, scope=scope)
        call = work.claim(managed=True)
        work.bind_dispatch(call["request"], "channel")
        assert work.permit_dispatch(call["request"], "channel", call["digest"])
        work.decide(call["request"], {}, external=[dict(tool=tool, request="part", id="part",
            fingerprint=stamp(dict(resource_id="private-input", offset=0, length=128)))])
        material = dict(id="private-input", version=1 if matched else 2, sha256="a" * 64, coverage="range",
                        bytes=128, offset=0)
        assert work.observe("part", status="ok", ref="old", summary="Staged", outline=dict(material=material))
        answer = bind_report(work.journal.load()["nodes"], dict(text="Unsafe draft", outcome="complete", refs=[]),
                             instruction)
        assert answer["outcome"] == "limited" and "Unsafe draft" not in answer["text"] and not answer["refs"]
        work.deliver(answer)
        events = open_rows(db)
        rows = project(events)
        assert rows[-1]["stagedPointer"] == matched and rows[-1]["stagedNotice"] != matched
        validate(rows, jar)
        for edits in (dict(text="Done."), dict(limits=[])):
            changed = deepcopy(events)
            changed[-1]["patch"]["result"].update(edits)
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Staging", len(events)), str(exc)
            else:
                raise AssertionError("Staged input accepted an unsupported answer")
    print("WorkTrace checked both staging notices and rejected four substituted outcomes.")


def progress_sample(root, jar):
    """Two separate receipts need their own source, result range and offered step."""
    from capstone_agent.native_series_report import POLICY, _basis, _next_step, measurement_assessment
    from handoff_agreement import compare_handoffs

    compare_handoffs(jar)

    name = "agent_series_analyze"
    access = Access("private-session", "private-run", "private-owner", "access", "source",
                    {name: Grant("v1", None, lambda args: True)})
    for zh in (False, True):
        path = root / f"progress-{zh}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        plan = [dict(id=f"p{i}", tool=name, arguments={"window": i}, version=0, required=True) for i in (1, 2)]
        work.instruct("input", "继续分析" if zh else "Continue", expected=0, scope={"product_policy": POLICY},
                      read_plan=plan)
        panels, steps, sources = [], [], []
        heading = "#### 下一步" if zh else "#### Next step"
        for call in work.dispatch(2):
            i = call["arguments"]["window"]
            source = dict(id=f"private-file-{i}", version=i, sha256=str(i) * 64)
            data: dict = dict(schema="sampled-series/2", sha256=source["sha256"], start_row=1, source_rows=100, samples=100,
                              sample_rate_hz=i * 50, coverage_seconds=2 / i)
            if zh:
                data["replay"] = dict(first_confirmed_s=24 if i == 1 else None, first_candidate_s=22)
            elif i == 1:
                data["replay"] = dict(first_confirmed_s=None, first_candidate_s=None)
            assert work.observe(call["request"], status="ok", ref=f"private-result-{i}",
                                summary=encode(data).decode(), outline=dict(program_inputs=[source],
                                                                          calculation=dict(result_digest=stamp(data))))
            sources.append(_basis(source, zh))
            steps.append(_next_step(data, zh))
            panels.append("\n\n".join(["### 已核对的计算结果" if zh else "### Checked measurements",
                                       "第 1–100 行，共 100 点，等间隔采样。" if zh else
                                       "Data rows 1–100 contain 100 uniform samples at a fixed rate.",
                                       sources[-1], heading, steps[-1]]))
        text = "\n\n".join(panels)
        ticket = work.claim(managed=True)
        work.bind_dispatch(ticket["request"], "review")
        assert work.permit_dispatch(ticket["request"], "review", ticket["digest"])
        finding = measurement_assessment(
            dict(id="f", version=0, kind="finding", refs=["p1"], status="supported", text="58 Hz"),
            work.journal.load()["nodes"], "继续分析" if zh else "Continue")
        answer = dict(text=text, refs=["p1", "p2"], outcome="limited", limits=["f"])
        verified: dict = dict(id="g", version=0, kind="finding", refs=["p1"], status="supported",
                        text="采样率 50 Hz，共 100 点，覆盖 2 秒。" if zh else
                             "Sample rate 50 Hz. 100 samples cover 2 s.")
        work.decide(ticket["request"], {}, records=[finding, verified], require_assessments=True,
                    build_answer=lambda _: answer)
        events = open_rows(path)
        rows = project(events)
        assert len(rows[-1]["assessments"]) == 2 and finding["status"] == "limited"
        assert rows[-1]["progress"]["enabled"] and len(rows[-1]["progress"]["selected"]) == 2
        assert all(v not in tla(tuple(rows)) for v in ("private-", *sources, *steps, "111111111111"))
        validate(rows, jar)
        for target, wrong in [("f", dict(text="58 Hz", status="supported")), ("f", dict(text="０.５８ Hz")),
                              ("f", dict(status="supported")), ("g", dict(refs=["p2"])),
                              ("g", dict(text=verified["text"].replace("Hz", "kHz"))),
                              ("g", dict(text=verified["text"].replace("50", "500")))]:
            changed = deepcopy(events)
            changed[-1]["patch"]["nodes"][target].update(wrong)
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Assessment", len(events)), str(exc)
            else:
                raise AssertionError("An unbound measurement judgment passed")
        appendix = "\n\n### 解读与建议\n\n" if zh else "\n\n### Interpretation and next steps\n\n"
        for wrong in [panels[0], text.replace(sources[0], sources[1]), "\n\n".join(reversed(panels)),
                      text + appendix + "---", text + appendix + "Check.\n\n---",
                      text.replace("\n\n" + heading + "\n\n" + steps[1], ""),
                      text.replace(steps[0], steps[1]), text.replace(steps[0], "Monitoring is active."),
                      text.replace("1–100", "2–100"), text + "\n\n" + heading + "\n\n" + steps[-1]]:
            changed = deepcopy(events)
            changed[-1]["patch"]["result"]["text"] = wrong
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Handoff", len(events)), str(exc)
            else:
                raise AssertionError("A broken result handoff passed")
    print("WorkTrace checked two bilingual handoffs and rejected twenty substitutions and twelve assessment faults.")


def observation_sample(path, jar):
    """Two valid receipts cannot cover each other's missing facts."""
    from trace_goal import check_goal, sha

    tool, attempt, text = "agent_series_analyze", "private-attempt", "private-display"
    instruction = "private-compare"
    owner = "pi-" + sha(attempt + "\0conversation")
    access = Access("private-thread", attempt, owner, "access", "source", {tool: Grant("v1", None, lambda a: True)})
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    plan = [dict(id=f"test{i}", tool=tool, arguments={"window": i}, version=0, required=False) for i in (1, 2)]
    work.instruct(owner, instruction, expected=0, scope=dict(instruction=owner), read_plan=plan)
    source = dict(id="private-source", version=1, sha256="a" * 64)
    for call in work.dispatch(2):
        i = call["arguments"]["window"]
        body = dict(sha256=source["sha256"], count=i * 100, rows=[dict(peak=1.25 / i)], recorded=True)
        assert work.observe(call["request"], status="ok", ref=f"private-{i}", summary=encode(body).decode(),
                            outline=dict(program_inputs=[source], calculation=dict(result_digest=stamp(body))))
    work.deliver(dict(text=text, outcome="complete", refs=["test1", "test2"], limits=[]))
    events = open_rows(path)
    public = dict(thread_id="private-thread", attempt_id=attempt, event_type="attempt_completed",
                  visibility="public", payload=dict(answer=text))
    page = dict(schema="capstone-thread-history/1", thread_id="private-thread", events=[public])
    base = dict(schema="work-observation-goal/1", instruction_sha256=sha(instruction))
    count = dict(path=["count"], value=100)
    peak = dict(path=["rows", 0, "peak"], value=1.25001, absolute_error=.0001)
    ok = dict(path=["recorded"], value=True)
    goal = dict(base, mode="measurement", source_sha256=source["sha256"], facts=[count, peak, ok])
    rows = project(events, expected_observation=goal, history=page)
    assert isinstance(source["sha256"], str)
    assert all(secret not in tla(tuple(rows)) for secret in ("private-", "peak", owner, source["sha256"]))
    validate(rows, jar)
    try:
        validate(rows, jar, closed=False)
    except TraceError as exc:
        assert exc.rule == "GoalNeedsClosedTrace"
    else:
        raise AssertionError("A prefix cannot establish a terminal goal")

    def rejected(rows, rule):
        try:
            validate(rows, jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == (rule, len(events)), str(exc)
        else:
            raise AssertionError("An invalid observation passed")

    for change in (dict(instruction_sha256=sha("other")), dict(source_sha256="b" * 64),
                   dict(facts=[dict(count, value=200), peak]), dict(facts=[dict(peak, absolute_error=0)]),
                   dict(facts=[dict(ok, value=1)]), dict(facts=[dict(path=["missing"], value=None)])):
        rejected(project(events, expected_observation=dict(goal, **change)), "ObservationGoal")
    rejected(project(events, expected_observation=dict(base, mode="no_reads")), "ObservationGoal")
    # Isolate the independent requirement from the internal delivery check.
    for field in ("cited", "products"):
        changed = deepcopy(rows)
        valid = next(ref[:2] for ref in changed[-1]["observationGoal"]["observations"] if len(ref[-1]) == 3)
        changed[-1][field].discard(valid)
        if field == "products":
            changed[-1]["cited"].discard(valid)
        rejected(changed, "ObservationGoal")
    for terminal in ([dict(public, attempt_id="foreign")], [dict(public, payload=dict(answer="different"))],
                     [public, public], [dict(public, thread_id="other")], [dict(public, event_type="attempt_failed")]):
        rejected(project(events, history=dict(page, events=terminal)), "PublicationGoal")
    for facts in ([], [ok, ok], [dict(count, path=[False])], [dict(count, path=[-1])],
                  [dict(count, value=float("nan"))], [dict(count, absolute_error=-1)], [dict(ok, absolute_error=1)]):
        try:
            check_goal(dict(goal, facts=facts))
        except ValueError:
            continue
        raise AssertionError("Goal admitted a malformed fact")
    print("WorkTrace checked the independent question, single receipt and public delivery.")


def reference_sample(path, jar):
    """Real dispatch, observation and delivery with an opaque, synthetic saved measurement."""
    from capstone_agent.native_materials import bind_reference, result_ref

    name = "agent_series_analyze"
    source = dict(id="private-input", version=7, sha256="a" * 64)
    parent = dict(work_id="private-work", run="prior", revision=1, through=3, digest="c" * 64)
    options = {"last_seconds": 60}
    saved = dict(predecessor=stamp(parent), node="private-read", method="d" * 64,
                 slot="recheck_0", result_digest=stamp({"synthetic": True}))
    item = dict(source=source, options=options, proof=saved,
                stamp=stamp(["calculation-recheck/1", saved, source, options]), body='{"synthetic":true}')
    variable = "CAPSTONE_INPUT_1"
    scope = dict(reference_policy="work-reference/2", recheck_0=item["stamp"],
                 bind_recheck_0=stamp([item["stamp"], variable]), series_reference="{}")
    access = Access("session", "run", "owner", "access", "source", {name: Grant("v1", None, lambda args: True)},
                    direct=frozenset({name}))
    from types import SimpleNamespace
    inputs = SimpleNamespace(variables={source["id"]: variable}, admits=lambda obj: obj == source)
    for mode in ("reuse", "change", "refresh"):
        store = path.with_name(f"reference-{mode}.sqlite3")
        work = Work(WorkJournal(store, "ws", "work"), lambda: access)
        args = dict(input=variable, last_seconds=30 if mode == "change" else 60)
        if mode == "refresh":
            args["fresh"] = True
        operation = "refresh" if mode == "refresh" else "calculate"
        host, binding = bind_reference(inputs, item, operation, args)
        assert host["reference"]["result_ref"] == result_ref(item)
        work.instruct("input", "Read", expected=0, scope=scope, predecessor=parent, read_plan=[
            dict(id="measure", tool=name, arguments=args, version=0, required=True)])
        call, = work.dispatch()
        ref: dict = host["reference"]
        ref["effects"] = ["lookup"] if "body" in binding else ["bind", "run"]
        calculation = dict(options=args, variable=variable, result_digest=saved["result_digest"],
                           **{k: v for k, v in host.items() if k != "source"})
        assert work.observe(call["request"], status="ok", ref="private-ref", summary=item["body"],
                            outline=dict(program_inputs=[source], calculation=calculation))
        work.deliver(dict(text="Done.", outcome="complete", refs=["measure"], limits=[]))
        events = open_rows(store)
        rows = project(events)
        assert "private-" not in tla(tuple(rows))
        validate(rows, jar)
        if mode in {"reuse", "refresh"}:
            goal = "recall" if mode == "reuse" else "refresh"
            required = project(events, expected_reference=goal)
            validate(required, jar)
            for substitution in (dict(rawReads={1}), dict(selectedCalculations=set()),
                                 dict(expectedReference="refresh" if mode == "reuse" else "recall")):
                changed = [*required[:-1], dict(required[-1], **substitution)]
                try:
                    validate(changed, jar)
                except TraceError as exc:
                    assert (exc.rule, exc.position) == ("ReferenceGoal", len(events)), str(exc)
                else:
                    raise AssertionError("A successful task missed its reference goal")
        mutants = [dict(effects=["preview", *ref["effects"]]), dict(effects=["model", *ref["effects"]]),
                   dict(route="evaluate" if mode == "reuse" else "saved"), dict(result_ref="private-other")]
        for edits in mutants:
            changed = deepcopy(events)
            obs = next(row for row in changed if row["kind"] == "observed")
            proof = obs["patch"]["nodes"]["measure"]["receipt"]["outline"]["calculation"]
            proof["reference"].update(edits)
            try:
                validate(project(checked_events(reseal(changed))), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Reference", obs["seq"]), str(exc)
            else:
                raise AssertionError("An invalid reference effect was accepted")
    print("WorkTrace checked lookup, changed scope and refresh. Rejected twelve reference substitutions.")

    # This direct action is irrevocably a display before observation. Even
    # a valid fresh measurement cannot fulfill it.
    show = "agent_show_saved_result"
    display = Access("session", "run", "owner", "access", "source", {}, direct=frozenset({show}),
                     reports=frozenset({show}))
    work = Work(WorkJournal(path, "ws", "work"), lambda: display)
    work.instruct("input", "Display", expected=0, scope=dict(scope, acceptance_policy="work-acceptance/1",
                                                             reference_policy="work-reference/3"),
                  predecessor=parent)
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "channel")
    assert work.permit_dispatch(call["request"], "channel", call["digest"])
    args = dict(input=variable, **options)
    host, binding = bind_reference(inputs, item, "recall", args)
    assert binding["body"] == item["body"]
    work.decide(call["request"], {}, external=[
        dict(tool=show, request="private-request", id="show", fingerprint=stamp(args), report=True)])
    proof = dict(options=args, variable=variable, role="result", result_digest=saved["result_digest"],
                 reference=dict(host["reference"], effects=["lookup"]), revalidation=saved)
    assert work.observe("private-request", status="ok", ref="private-receipt", summary=item["body"],
                        outline=dict(program_inputs=[source], calculation=proof))
    selected = work.next()
    assert selected["action"] == "report"
    work.report(dict(text="Done.", outcome="complete", refs=["show"], limits=[]),
                target=selected["target"], expected=selected["through"])
    events = open_rows(path)
    validate(project(events, expected_reference="recall"), jar)
    for change in ("compute", "missing", "preview"):
        bad = deepcopy(events)
        calc = bad[-2]["patch"]["nodes"]["show"]["receipt"]["outline"]["calculation"]
        if change == "missing":
            calc.pop("revalidation")
            calc.pop("reference")
        elif change == "compute":
            calc["reference"].update(operation="refresh", route="evaluate", effects=["bind", "run"])
            calc["repetition"] = calc.pop("revalidation")
            calc["options"]["fresh"] = True
        else:
            calc["reference"]["effects"].insert(0, "preview")
        try:
            validate(project(checked_events(reseal(bad))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("ShowSaved", len(events) - 1), str(exc)
        else:
            raise AssertionError("Saved display accepted a substituted operation")
    print("WorkTrace checked a saved display. Rejected calculation, missing receipt and preview.")

    # Keep both outcomes of the real failure. The second lookup is useful only
    # if the newly computed digest differs. The live adapter would stop the
    # redundant call, so submit the two selections directly to the Kernel.
    for equal, omitted in ((False, False), (True, False), (False, True)):
        store = path.with_name(f"comparison-{equal}-{omitted}.sqlite3")
        work = Work(WorkJournal(store, "ws", "work"), lambda: access)
        work.instruct("input", "Compare", expected=0, scope=dict(scope, reference_policy="work-reference/3"),
                      predecessor=parent)
        for index, operation in enumerate(("refresh", "recall")):
            request = work.claim(managed=True)
            token = f"private-ticket-{index}"
            work.bind_dispatch(request["request"], token)
            assert work.permit_dispatch(request["request"], token, request["digest"])
            args = dict(input=variable, last_seconds=60)
            if not index or not omitted:
                args["fresh"] = not index
            host, _ = bind_reference(inputs, item, operation, args)
            comparison: dict = host["reference"]
            comparison["effects"] = ["lookup"] if index else ["bind", "run"]
            call = dict(tool=name, request=f"private-request-{index}", id=f"r{index}", fingerprint=stamp(args))
            work.decide(request["request"], {}, external=[call])
            body = dict(synthetic=bool(index or equal))
            calculation = dict(options=args, variable=variable, result_digest=stamp(body), role="result",
                               **{k: v for k, v in host.items() if k != "source"})
            assert work.observe(call["request"], status="ok", ref=f"private-ref-{index}", summary=encode(body).decode(),
                                outline=dict(program_inputs=[source], calculation=calculation))
        work.deliver(dict(text="Compared.", outcome="complete", refs=["r0", "r1"], limits=[]))
        events = open_rows(store)
        try:
            validate(project(events), jar)
        except TraceError as exc:
            assert (equal or omitted) and (exc.rule, exc.position) == ("Reference", len(events) - 1), str(exc)
        else:
            assert not equal and not omitted, "A comparison needs a distinct, explicit selection"
    print("WorkTrace kept the unequal comparison. Rejected a redundant lookup and an omitted choice.")


def replacement_sample(path, jar, *, resumed=False):
    """A second input can copy a window, never a value or an old axis."""
    from capstone_agent.native_materials import (CHOICE_POLICY, NativeMaterials, replacement_scope, series_fingerprint,
                                                verify_predecessor)
    tool = "agent_series_analyze"
    access = Access("session", "run", "owner", "access", "source", {}, direct=frozenset({tool}),
                    reports=frozenset({tool}))
    parent = dict(work_id="private-work", run="prior", revision=1, through=3, digest="c" * 64)
    previous = dict(source=dict(id="old", version=1, sha256="a" * 64), options=dict(time_column=2, last_seconds=60),
                    proof=dict(predecessor=stamp(parent), method="d" * 64))
    inputs = dict(schema="work-inputs/1", attached=["new"])
    materials = NativeMaterials(dict(resourceReferences=[dict(resource_id="new", version=1, sha256="b" * 64)],
                                applicationPolicy=dict(allowed_tools=["bash"])), {"agent_resource_open"}, inputs)
    offered = replacement_scope(materials, inputs, [previous], None, settled=True, bounds={})
    assert offered and offered["route"] == "offer"
    chosen = offered["offer"]["scope_ref"]
    accepted = replacement_scope(materials, inputs, [previous], chosen, settled=True, bounds={})
    assert accepted and accepted == dict(offered, route="evaluate")
    origin = accepted["origin"]
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    scope = dict(work_inputs=stamp(inputs), replacement=accepted["stamp"], series_reference="{}",
                 scope_choice=CHOICE_POLICY, planning_policy=PLANNING, acceptance_policy="work-acceptance/1")
    if resumed:
        # Reconstruct two failed turns. Neither was a selection in the current turn.
        empty = stamp(dict(schema="work-inputs/1", attached=[]))
        for run in ("closed-1", "closed-2"):
            parent = dict(parent, run=run)
            origin = dict(origin, via=[*origin.get("via", []), origin["parent"]], parent=stamp(parent))
            ticket = stamp(["series-scope/1", origin, empty])
            scope.update(resume_scope=scope["replacement"], resume_target=stamp(origin["source"]),
                         replacement=ticket, work_inputs=empty)
        chosen = "scope_" + scope["replacement"][:32]
    work.instruct("input", "Change input", expected=0, scope=scope, predecessor=parent)
    call = work.claim(managed=True)
    work.bind_dispatch(call["request"], "channel")
    assert work.permit_dispatch(call["request"], "channel", call["digest"])
    parameters, current_source = origin["parameters"], origin["source"]
    assert isinstance(parameters, dict) and isinstance(current_source, dict)
    options = dict(parameters, input=origin["variable"])
    choice = dict(ticket=scope["replacement"], route="carried")
    work.decide(call["request"], {}, external=[
        dict(tool=tool, request="private-request", id="new", fingerprint=series_fingerprint(options, choice), report=True)])
    result = dict(sha256=current_source["sha256"], synthetic=True)
    transfer = dict(origin=origin, scope_ref=chosen, route=accepted["route"], effects=["bind", "run"], axis={})
    proof = dict(options=options, variable=origin["variable"], result_digest=stamp(result),
                 role="replacement", replacement=transfer, scope_choice=choice)
    assert work.observe("private-request", status="ok", ref="private-receipt", summary=encode(result).decode(),
                        outline=dict(program_inputs=[origin["source"]], calculation=proof))
    selected = work.next()
    assert selected["action"] == "report"
    work.report(dict(text="Done.", outcome="complete", refs=["new"], limits=[]),
                target=selected["target"], expected=selected["through"])
    verify_predecessor(work.journal.load(replay=True))
    events = open_rows(path)
    validate(project(events, expected_reference="replacement"), jar)
    if resumed:
        for change in (dict(resumeTicket=0), dict(resumeTarget=0), dict(history=tuple(range(1, 10))),
                       dict(history=(1, 1)), dict(selected=0), dict(grant=0)):
            rows = project(events)
            replacement, = rows[-2]["replacements"]
            rows[-2] = dict(rows[-2], replacements={frozenset(dict(dict(replacement), **change).items())})
            try:
                validate(rows, jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Replacement", len(events) - 1), str(exc)
            else:
                raise AssertionError("Accepted an invalid resume")
        print("WorkTrace checked two resumed choices and rejected six invalid bindings.")
        return
    for change in ("missing", "different", "ticket"):
        changed = deepcopy(events)
        calculation = changed[-2]["patch"]["nodes"]["new"]["receipt"]["outline"]["calculation"]
        if change == "missing":
            calculation.pop("scope_choice")
        elif change == "different":
            calculation["scope_choice"]["route"] = "independent"
        else:
            calculation["scope_choice"]["ticket"] = "c"*64
        try:
            validate(project(checked_events(reseal(changed))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("ScopeChoice", len(events) - 1), str(exc)
        else:
            raise AssertionError("Replacement accepted an unbound scope")
    for change in (dict(effects=["lookup"]), dict(scope_ref="wrong"), dict(axis={"time_column": 2}),
                   dict(origin=dict(origin, parent="f" * 64))):
        changed = deepcopy(events)
        changed[-2]["patch"]["nodes"]["new"]["receipt"]["outline"]["calculation"]["replacement"].update(change)
        try:
            validate(project(checked_events(reseal(changed))), jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Replacement", len(events) - 1), str(exc)
        else:
            raise AssertionError("Replacement accepted an invalid transfer")
    for row, change in ((-1, dict(reportDelivery=False)), (-1, dict(reportReceipt=0)),
                        (-1, dict(cited=set())), (-2, dict(reportAlone=False)),
                        (-3, dict(reportTools=set()))):
        rows = project(events)
        rows[row] = dict(rows[row], **change)
        try:
            validate(rows, jar)
        except TraceError as exc:
            expected = len(events) - 2 if row == -3 else len(events)
            assert (exc.rule, exc.position) == ("Report", expected), str(exc)
        else:
            raise AssertionError("Selected report bypassed a delivery guard")
    print("WorkTrace rejected three choice, four scope and five report substitutions.")


def planning_sample(root, jar):
    """Exercise the archived loop and a live plan, operation and delivery."""
    access = Access("session", "run", "owner", "access", "source", {"read": Grant("v1", (), lambda _: True)})

    def submit(work, choice, token):
        call = work.claim(managed=True)
        work.bind_dispatch(call["request"], token)
        assert work.permit_dispatch(call["request"], token, call["digest"])
        work.decide(call["request"], choice)

    def plan(key):
        return dict(changes=[dict(id=key, version=0, kind="question", status="open", text="Private")])

    for current in (False, True):
        path = root / f"planning-{current}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        work.instruct("input", "Check", expected=0, scope={"planning_policy": PLANNING} if current else {})
        submit(work, plan("first"), "one")
        if current:
            submit(work, dict(changes=[dict(id="collect", version=0, tool="read", arguments={})]), "two")
            job, = work.dispatch()
            work.observe(job["request"], status="ok", ref="private", summary="Private")
        submit(work, plan("next"), "three")
        submit(work, {"answer": dict(text="Saved.", outcome="limited", limits=["first", "next"])}, "end")
        events = open_rows(path)
        rows = project(events)
        validate(rows, jar)
        if current:
            rows[6] = dict(rows[6], planned=False)
            position = 6
        else:
            rows = project(events, current_planning=True)
            position = 9
        try:
            validate(rows, jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Planning", position), str(exc)
        else:
            raise AssertionError("The trace allowed a second plan before work advanced")
    print("WorkTrace rejected a repeated archived plan and a forged plan reset.")


def recovery_hint_sample(root, jar):
    from capstone_agent.native_series_report import recovery_notice

    access = Access("session", "run", "owner", "access", "source", {})
    parent = dict(work_id="private-work", run="prior", revision=1, through=3, digest="c"*64)
    for pending in (True, False):
        path = root / f"notice-{pending}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        scope = dict(recovery_policy="work-recovery-notice/1",
                     work_inputs=stamp(dict(schema="work-inputs/1", attached=["new"] if pending else [])))
        if pending:
            scope.update(replacement="d"*64, scope_choice="series-scope-choice/1")
        else:
            scope.update(recheck_0="a"*64, staged_source="b"*64)
        work.instruct("input", "换文件。" if pending else "Review it.", expected=0, scope=scope, predecessor=parent)
        for index in range(3):
            assert not recovery_notice(work.journal.load())
            call = work.claim(managed=True)
            token = f"private-channel-{index}"
            work.bind_dispatch(call["request"], token)
            assert work.permit_dispatch(call["request"], token, call["digest"])
            work.reject(call["request"], "private-diagnostic")
        before = work.journal.load()
        body = recovery_notice(before)
        assert body and "private" not in body
        work.finish_limit(body, expected=before["seq"], capacity=1)
        events = open_rows(path)
        rows = project(events)
        validate(rows, jar)
        for mutant in (dict(hintHost=False), dict(hintIdle=False),
                       dict(hintPending=not pending, hintPrevious=pending)):
            edited = [*rows[:-1], dict(rows[-1], **mutant)]
            try:
                validate(edited, jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("RecoveryHint", len(events)), str(exc)
            else:
                raise AssertionError("Incorrect recovery notice")
    print("WorkTrace checked both recovery notices and rejected six substitutions.")


def rejection_sample(path, jar):
    """Check recovery from a real rejection through restart and bounded delivery."""
    grant = Grant("v1", (), lambda args: not args)
    access = Access("session", "run", "owner", "access", "source", {"read": grant})

    def reopen():
        return Work(WorkJournal(path, "ws", "work"), lambda: access)

    work = reopen()
    work.instruct("input", "Check", expected=0, scope={},
                  read_plan=[dict(id="sample", tool="read", arguments={}, version=0, required=True)])
    job, = work.dispatch()
    work.observe(job["request"], status="ok", ref="private-data", summary="private-result")
    for i, reason in enumerate(("private-a", "private-a", "private-b")):
        call = work.claim(managed=True)
        token = f"private-channel-{i}"
        work.bind_dispatch(call["request"], token)
        assert work.permit_dispatch(call["request"], token, call["digest"])
        work.reject(call["request"], reason)
        work = reopen()
    assert work.next() == {"action": "limited", "reason": "no_progress"}
    work.finish_limit("Saved.", expected=work.journal.load()["seq"], capacity=1, references=["sample"])
    events = open_rows(path)
    rows = project(events)
    validate(rows, jar)
    assert "private-" not in tla(tuple(rows))
    first, second, third = [e["seq"] for e in events if e["kind"] == "rejected"]
    for position, change in ((first, dict(repairStage="replan", reportedStage="replan", rejectWake="replan")),
                             (first, dict(recentKeys=set())), (first, dict(graph=0)),
                             (second - 1, dict(repairStage="clear")), (second, dict(repeated=False)),
                             (second, dict(since=0)), (third, dict(reportedStage="changed")),
                             (third, dict(diagnosis=0))):
        edited = list(rows)
        edited[position] = dict(edited[position], **change)
        try:
            validate(edited, jar)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Recovery", position), str(exc)
        else:
            raise AssertionError(f"Recovery accepted a substitution at {position}")
    print("WorkTrace preserved the verified result across three rejections and rejected eight recovery faults.")
    try:
        validate(project(events, expected_reference="recall"), jar)
    except TraceError as exc:
        assert (exc.rule, exc.position) == ("ReferenceGoal", len(events)), str(exc)
    else:
        raise AssertionError("A bounded failure cannot satisfy an unfulfilled request")


def question_sample(root, jar):
    """One observation and four findings do not establish four question links."""
    from capability_agent.runtime.work_journal import reduce_event

    access = Access("session", "run", "owner", "access", "source",
                    {"read": Grant("v1", (), lambda args: not args)})
    keys = ["scope", "method", "tracking", "response"]

    def claim(work, channel):
        ticket = work.claim(managed=True)
        work.bind_dispatch(ticket["request"], channel)
        assert work.permit_dispatch(ticket["request"], channel, ticket["digest"])
        return ticket["request"]

    for linked in (False, True):
        path = root / f"questions-{linked}.sqlite3"
        work = Work(WorkJournal(path, "ws", "work"), lambda: access)
        work.instruct("input", "Review the material", expected=0, scope={"acceptance_policy": "work-acceptance/1"})
        steps: list[dict] = [dict(id=k, kind="question", text="Check " + k, version=0, status="open")
                             for k in keys]
        steps.append(dict(id="sample", version=0, tool="read", arguments={}, targets=keys))
        work.decide(claim(work, "start"), {"changes": steps})
        job, = work.dispatch()
        work.observe(job["request"], status="ok", ref="private", summary="Checked")
        findings = [dict(id="f_" + k, kind="finding", text="Observed " + k, version=0, status="supported",
                         refs=["sample"], targets=[k] if linked else []) for k in keys]
        answer = dict(text="Current observations", outcome="complete" if linked else "limited",
                      refs=["sample"], limits=[] if linked else keys)
        work.decide(claim(work, "assess"), {}, records=findings, require_assessments=True, build_answer=lambda _: answer)
        events = open_rows(path)
        validate(project(events), jar)
        for fault in (("unlinked", "duplicate", "empty", "stale", "weak") if linked else ("missing", "promoted")):
            changed = deepcopy(events)
            patch = changed[-1]["patch"]
            row = patch["nodes"]["f_response"]
            if fault == "missing":
                patch["result"]["limits"].pop()
            elif fault == "promoted":
                patch["result"].update(limits=[], outcome="complete")
                patch["result"]["acceptance"]["verdict"] = "reported"
            elif fault == "unlinked":
                row["targets"] = []
            elif fault == "duplicate":
                row["targets"] = ["method"]
            elif fault == "empty":
                row["refs"] = []
            elif fault == "stale":
                row["recorded_at"] = 1
            else:
                row["status"] = "limited"
            updated = checked_events(reseal(changed))
            state = {}
            try:
                for event in updated:
                    reduce_event(state, event)
            except InvalidPlan as exc:
                assert str(exc) == "Unreported open work" and state["seq"] == len(events) - 1
            else:
                raise AssertionError(f"Journal accepted an invalid question link: {fault}")
            try:
                validate(project(updated), jar)
            except TraceError as exc:
                assert (exc.rule, exc.position) == ("Questions", len(events)), str(exc)
            else:
                raise AssertionError(f"TLC accepted an invalid question link: {fault}")
    print("WorkTrace checked linked and open questions and rejected seven substitutions.")


def parallel_sample(path, jar):
    """Recheck an independent continuation under a live managed permit."""
    grant = Grant("v1", (), lambda args: set(args) == {"q"}, reusable=True)
    access = Access("session", "run", "owner", "access", "source", {"read": grant})
    work = Work(WorkJournal(path, "ws", "work"), lambda: access)
    work.instruct("input", "Check both", expected=0, scope={})

    def claim(token):
        call = work.claim(capacity=2, managed=True)
        work.bind_dispatch(call["request"], token)
        assert work.permit_dispatch(call["request"], token, call["digest"])
        return call

    changes: list[dict] = [dict(id=k, kind="question", text="Check " + k, version=0, status="open")
                           for k in ("a", "b")]
    for key, target, deps in (("issue", "a", []), ("source", "b", []), ("then", "b", ["source"])):
        changes.append(dict(id=key, version=0, tool="read", arguments={"q": key}, targets=[target], depends=deps))
    work.decide(claim("start")["request"], {"changes": changes})
    jobs = {item["id"]: item["request"] for item in work.dispatch(2)}
    work.observe(jobs["issue"], status="conflict", ref="issue", summary="Check")
    review = claim("second")
    work.observe(jobs["source"], status="ok", ref="input", summary="Checked")
    active = work.journal.load()
    assert "then" in active["claim"]["continuing"]
    work.dispatch(2, during=review["request"])
    events = open_rows(path)
    assert events[-1]["kind"] == "dispatch"
    validate(project(events), jar, closed=False)
    from capability_agent.runtime.work_journal import _verify_reads
    _verify_reads(active, events[-1]["patch"], events[-1]["details"])
    for case in ("removed", "withdrawn"):
        changed = deepcopy(events)
        damaged = deepcopy(active)
        if case == "removed":
            damaged["claim"]["continuing"] = {}
            for event in changed:
                ticket = event["patch"].get("claim")
                if ticket and ticket["request"] == review["request"]:
                    ticket["continuing"] = {}
        else:
            damaged["claim"]["withdrawn"] = True
            withdrawal = dict(changed[-1], kind="model_superseded",
                patch=dict(claim=dict(active["claim"], withdrawn=True)),
                details=dict(request=review["request"], dispatch="second", sent=False))
            changed.insert(-1, withdrawal)
            changed[-1]["seq"] += 1
        try:
            _verify_reads(damaged, events[-1]["patch"], events[-1]["details"])
        except InvalidPlan:
            pass
        else:
            raise AssertionError("The journal allowed an unauthorized parallel read")
        try:
            validate(project(checked_events(reseal(changed))), jar, closed=False)
        except TraceError as exc:
            assert (exc.rule, exc.position) == ("Dispatch", len(changed)), str(exc)
        else:
            raise AssertionError("An unauthorized parallel read escaped validation")
    print("WorkTrace checked a parallel read and rejected missing or withdrawn authorization")
    work.reject(review["request"], "Recheck the request")
    updated = open_rows(path)
    assert updated[-1]["details"]["recovery"] == "changed"
    validate(project(updated), jar, closed=False)


def reseal(events):
    """Rebuild checksums for semantic negative controls. Never write to a database."""
    previous = ""
    for i, event in enumerate(events, 1):
        event["previous"] = previous
        previous = stamp(event)
        yield event["stream"], i, encode(event), previous


def compare_observations(jar):
    with TemporaryDirectory() as tmp:
        question_sample(Path(tmp), jar)
        progress_sample(Path(tmp), jar)
        planning_sample(Path(tmp), jar)
        observation_sample(Path(tmp) / "observations.sqlite3", jar)
        range_sample(Path(tmp) / "ranges.sqlite3", jar)
        rejection_sample(Path(tmp) / "rejected.sqlite3", jar)
        recovery_hint_sample(Path(tmp), jar)
        reference_sample(Path(tmp) / "reference.sqlite3", jar)
        replacement_sample(Path(tmp) / "replacement.sqlite3", jar)
        replacement_sample(Path(tmp) / "resumed.sqlite3", jar, resumed=True)
        parallel_sample(Path(tmp) / "parallel.sqlite3", jar)
        material_sample(Path(tmp) / "materials.sqlite3", jar)
        guidance_sample(Path(tmp) / "guidance.sqlite3", jar)
        draft_sample(Path(tmp) / "draft.sqlite3", jar)
        check_scope(Path(tmp), jar)
        output_sample(Path(tmp), jar)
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


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Replay the delivery contract with synthetic receipts and a pinned TLC jar.")
    parser.add_argument("--handoff", required=True, type=Path, metavar="TLA2TOOLS_JAR")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        progress_sample(Path(directory), args.handoff)
