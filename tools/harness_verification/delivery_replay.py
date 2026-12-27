"""Exercise projection, commit and repeated readback against real Thread events."""

from dataclasses import replace
from itertools import product
import json
import os
from pathlib import Path
from unittest.mock import patch

from capstone_agent.answer_layout import decide_reader
from capstone_agent.answer_presentation import UNCONFIRMED
from capstone_agent.thread_management import history_page, reader_event
from capstone_agent.thread_protocol import ThreadProtocolError
from capstone_agent.thread_service import ThreadExecutionError, _prepare_terminal_transition
from session_replay import THREAD, command, session

# Expected strings are deliberately independent of the production renderer.
BODIES = {
    "prose": ("Saved", "Saved", None),
    "wrapped": ("<capstone-answer>Saved</capstone-answer>", "Saved", None),
    "mixed": ("<capstone-answer>Private</capstone-answer>tail", UNCONFIRMED, None),
    "correctable": ('{"answer":', "Saved", None),
    "envelope": ('{"answer":"Saved","summary":"Saved"}', "Saved", "Saved"),
    "view": ('{"schema":"capstone-answer-view/1","verdict":"Saved"}', "**Saved**", "**Saved**"),
    "broken": ('{"answer":"lost","summary":', UNCONFIRMED, None),
    "blank": ("  ", UNCONFIRMED, None),
    "data": ('{"n":12}', '{"n":12}', None),
}
BRIEFS = {"none": None, "clean": "Brief", "broken": '{"answer":'}


def exercise(kind, core, gap, fault=None, *, sample=None):
    service = session()
    assert service.submit_command(command(service, "send_message", "first")).status == "accepted"
    claim = service.claim_attempt("delivery", 60)
    assert claim is not None
    before = service.snapshot(THREAD)
    raw, body, derived = BODIES[kind] if sample is None else (sample, UNCONFIRMED, None)
    if kind == "correctable":
        # The live gate may request a new field. A sealed receipt may never do this.
        assert decide_reader(raw, core=True, sealed=False, correctable=True).action == "correct"
        assert decide_reader(raw, core=True, sealed=True, correctable=True).action == "limited"
        assert service.snapshot(THREAD) == before
        raw = "<capstone-answer>Saved</capstone-answer>"
    summary = derived or ("Brief" if core == "clean" and body != UNCONFIRMED else None)
    payload = {"answer": raw, "admission": {"mode": "offline_information", "assurance": "general_knowledge"},
               "work_fulfillment": {"outcome": "limited" if gap else "complete", "gap_count": int(gap)}}
    if core != "none":
        payload["answer_core_summary"] = BRIEFS[core]
    original = json.dumps(payload, sort_keys=True)
    if fault == "owner":
        wrong = replace(claim, attempt=replace(claim.attempt, attempt_id="attempt_stale"))
        try:
            _prepare_terminal_transition(before, wrong, "completed", payload)
        except (ThreadExecutionError, ThreadProtocolError):
            pass
        else:
            raise AssertionError("Foreign attempt created a terminal transition")
    # A proposed terminal transition may be discarded and reconstructed before commit.
    candidate, prepared, _ = _prepare_terminal_transition(before, claim, "completed", payload)
    assert service.snapshot(THREAD) == before
    assert not any(e.event_type == "attempt_completed" for e in service.read_events(THREAD, 0).events)
    assert json.dumps(payload, sort_keys=True) == original
    assert prepared["answer"] == body, (kind, core, gap, "body")
    assert prepared.get("answer_core_summary") == summary, (kind, core, gap, "summary")
    expected = "limited" if gap or body == UNCONFIRMED else "complete"
    assert candidate.works[0]["task_state"]["fulfillment"]["outcome"] == expected
    if body == UNCONFIRMED:
        assert prepared["admission"]["mode"] == "limited"
        assert prepared["delivery_status"] == "limited"
        assert prepared["limitation_code"] == "reader_answer_unconfirmed"
    service.finish_attempt(claim, phase="completed", payload=payload)
    sealed = service.snapshot(THREAD)
    if fault in ("duplicate", "loss", "stuck"):
        try:
            service.finish_attempt(claim, phase="completed", payload={"answer": "Changed"})
        except (ThreadExecutionError, ThreadProtocolError):
            pass
        assert service.snapshot(THREAD) == sealed
    stored, = [e for e in service._events if e.event_type == "attempt_completed"]
    assert stored.attempt_id == claim.attempt.attempt_id and stored.payload["answer"] == body
    assert "work_fulfillment" not in stored.payload
    assert reader_event(stored) == stored
    recovered = reader_event(replace(stored, event_type="attempt_delivery_recovered", payload=dict(payload)))
    assert (recovered.payload["answer"], recovered.payload.get("answer_core_summary")) == (body, summary)
    for _ in range(2):
        forward, = [e for e in service.read_events(THREAD, 0).events if e.event_type == "attempt_completed"]
        history = history_page(THREAD, stored.event_seq + 1, [stored], 1)
        assert forward == stored and history["events"][0]["payload"] == stored.to_document()["payload"]
        assert service.snapshot(THREAD) == sealed


@patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-test"}, clear=True)
def compare_delivery(traces):
    for kind, core, gap in product(BODIES, BRIEFS, (False, True)):
        exercise(kind, core, gap)
    print(f"Delivery {len(BODIES)*len(BRIEFS)*2} publication combinations checked before commit, after commit and on both reads")
    cases = json.loads(Path(__file__).with_name("reader_cases.json").read_text())
    rejected = cases["internal"] + cases["invalid"]
    for raw in rejected:
        exercise("broken", "clean", False, sample=raw)
    print(f"Delivery {len(rejected)} malformed or private replies isolated across commit and recovery")
    for fault, states in traces.items():
        start, end = states[0], states[-1]
        assert all((s["input"], s["core"], s["requiredOpen"]) ==
                   (start["input"], start["core"], start["requiredOpen"]) for s in states)
        if fault == "early":
            assert end["count"] and not end["saved"]["owner"]
        if fault in ("drift", "loss", "stuck"):
            assert end["restarted"]
        if fault == "duplicate":
            assert end["count"] == 2
        exercise(start["input"], start["core"], start["requiredOpen"], fault)
        print("Delivery", fault, "-> preserved one admitted reply")
