"""Treat decoder, admission and reader transport as separate failure boundaries."""
import json
from pathlib import Path

import pytest

from capstone_agent.answer_layout import admit_native_answer, checked_reader_payload, reader_text
from capstone_agent.answer_presentation import UNCONFIRMED

PRIVATE = "UNPUBLISHED"
CASES = json.loads((Path(__file__).resolve().parents[3] / "tools/harness_verification/reader_cases.json").read_text())


@pytest.mark.parametrize("source", CASES["internal"])
def test_internal_fields_never_become_prose_after_wrapping_or_truncation(source):
    for _ in range(4):
        for candidate in (source, "附件说明\n" + source, "\ufeff " + source, "图表\n```json\n" + source + "\n```"):
            assert not reader_text(candidate)
            assert admit_native_answer(candidate, core=True) is None
            for terminal in (True, False):
                submitted = dict(answer=candidate, answer_core_summary="old", result_refs=["saved"])
                result = checked_reader_payload(submitted, terminal=terminal)
                assert result["answer"] == UNCONFIRMED and result["result_refs"] == ["saved"]
                assert "answer_core_summary" not in result and PRIVATE not in str(result)
                assert checked_reader_payload(result, terminal=terminal) == result
                assert checked_reader_payload(dict(answer="正文", answer_core_summary=candidate),
                                              terminal=terminal) == {"answer": "正文"}
        source = json.dumps(source, ensure_ascii=True)


def test_only_a_closed_legacy_bundle_can_be_projected():
    raw = r'{"\u0061nswer":"保留正式结论","summary":"简报"}'
    approved = checked_reader_payload({"answer": raw}, terminal=True)
    assert approved == {"answer": "保留正式结论", "answer_core_summary": "简报"}
    for s in ("说明\n" + raw, json.dumps(raw), raw + raw, '{"extra":1,' + raw[1:]):
        assert checked_reader_payload({"answer": s}, terminal=True)["answer"] == UNCONFIRMED


@pytest.mark.parametrize("body", CASES["invalid"] + ["invalid\ud800"])
def test_structured_decode_failure_has_no_fallback(body):
    assert checked_reader_payload({"answer": body}, terminal=True)["answer"] == UNCONFIRMED


@pytest.mark.parametrize("body", CASES["visible"])
def test_public_markdown_and_data_preserve_the_original_text(body):
    assert reader_text(body)
    assert checked_reader_payload({"answer": body}, terminal=True) == {"answer": body}


@pytest.mark.parametrize("kind", ["attempt_failed", "attempt_cancelled", "attempt_interrupted"])
def test_broken_diagnostic_detail_stays_in_private_ledger(kind):
    from capstone_agent.thread_management import reader_event
    from capstone_agent.thread_protocol import EventEnvelope

    payload = dict(message=CASES["internal"][0], error=CASES["invalid"][0], reason="已超时")
    event = EventEnvelope("event", 1, kind, 1, "thread", "run", None, "attempt", None, None,
                          "2026-12-22T00:00:00Z", "public", payload)
    assert reader_event(event).payload == {"reason": "已超时"}
    assert PRIVATE in event.payload["message"]


def test_an_alignment_card_has_its_own_summary_but_cannot_embed_a_private_reply():
    card = dict(schema="capstone-alignment-checkpoint/2", checkpoint_id="acp_" + "1" * 20,
                source_attempt_id="attempt_1", reason="ambiguity", summary="已定位相关台区，请确认统计口径。",
                decisions=[dict(id="scope", title="确认范围", multi_select=False, recommended=[],
                                options=[dict(id="a", label="全部"), dict(id="b", label="本区域")])])

    def fence(**fields):
        return "请确认。\n```capstone-alignment-checkpoint\n" + json.dumps({**card, **fields}) + "\n```"

    public = fence()
    assert reader_text(public)
    for bad in (fence(summary=CASES["internal"][0]), fence(answer=PRIVATE), public + public,
                public + "\n" + CASES["internal"][0], fence(decisions=[]), public[:-3]):
        assert checked_reader_payload({"answer": bad}, terminal=True)["answer"] == UNCONFIRMED


def test_every_escaped_position_of_reserved_fields_at_multiple_nested_depths():
    for key in ("answer", "summary", "findings", "metrics", "decision",
                "summary_points", "task_state_report", "verdict"):
        for index, char in enumerate(key):
            name = key[:index] + f"\\u{ord(char):04x}" + key[index + 1:]
            fragment = '{"' + name + '":"UNPUBLISHED"'
            for _ in range(5):
                assert not reader_text("说明\n" + fragment)
                assert not reader_text('{"payload":' + fragment + '}}')
                fragment = json.dumps(fragment)
