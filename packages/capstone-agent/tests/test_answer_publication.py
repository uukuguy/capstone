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

@pytest.mark.parametrize("terminal", [False, True])
def test_only_the_readable_view_of_this_body_can_replace_the_visible_answer(terminal):
    from capstone_agent.answer_layout import resolve_answer_layout, verify_reader_payload

    source = dict(schema="capstone-answer-view/1", verdict="已核对。", items={"entries": ["** 【接入层】 ** 说明。"]})
    raw = json.dumps(source, ensure_ascii=False)
    layout = resolve_answer_layout(raw)
    assert layout
    saved = dict(answer=layout.formal_markdown, answer_view=layout.view, result_refs=["saved"])
    assert checked_reader_payload(saved, terminal=terminal) == saved
    for unrelated in (dict(layout.view, verdict="另一轮。"), {"verdict": "其他内容"}, None,
                      dict(layout.view, metrics=[dict(label="值", value='{"answer":"UNPUBLISHED"}')])):
        changed = dict(saved, answer_view=unrelated)
        assert checked_reader_payload(changed, terminal=terminal) == dict(answer=saved["answer"], result_refs=["saved"])
        with pytest.raises(ValueError):
            verify_reader_payload(changed, terminal=terminal)
    for invalid in (UNCONFIRMED, '{"answer":"unterminated', None):
        result = checked_reader_payload(dict(saved, answer=invalid), terminal=terminal)
        assert result["answer"] == UNCONFIRMED and "answer_view" not in result
        assert result["result_refs"] == ["saved"]
    assert checked_reader_payload({"answer_view": layout.view}, terminal=terminal) == {}
    # Only a server projection can reconstitute a legacy answer. An independent view never wins.
    restored = checked_reader_payload(dict(answer=raw, answer_view=dict(layout.view, verdict="stale")), terminal=terminal)
    assert restored["answer"] == saved["answer"] and restored["answer_view"] == layout.view
    assert checked_reader_payload(restored, terminal=terminal) == restored


def test_recovered_tables_keep_their_basis_and_never_display_embedded_protocol_fields():
    source = dict(schema="capstone-answer-view/1", verdict="已核对。",
                  table={"columns": ["项目"], "rows": [["站点"]]}, items={"entries": ["继续复核"]})
    raw = json.dumps(source, ensure_ascii=False)
    for delivered in [raw + "\n\n依据：evidence:sha256:" + "a" * 64, raw.replace(']]}, "items"', ']], "items"')]:
        read = checked_reader_payload(dict(answer=delivered), terminal=True)
        assert read["answer_view"]["items"]["entries"] == ["继续复核"]
        assert read["answer_view"]["table"]["rows"] == [["站点"]]
        assert "schema" not in read["answer"]
        assert checked_reader_payload(read, terminal=True) == read
    for field in ('{"answer":"UNPUBLISHED"}', '["UNPUBLISHED"]', '{"k":', '<capstone-work>UNPUBLISHED'):
        invalid = dict(source, items={"entries": [field]})
        rejected = checked_reader_payload({"answer": json.dumps(invalid)}, terminal=True)
        assert "answer_view" not in rejected and "UNPUBLISHED" not in str(rejected)


@pytest.mark.parametrize('raw,body', [
    ('<capstone-answer>96 points, 119 MW</capstone-answer>', '96 points, 119 MW'),
    ('<capstone-answer> {"answer":"Current result","summary":"Brief"} </capstone-answer>', 'Current result'),
    ('<capstone-answer>{"schema":"capstone-answer-view/1","verdict":"Saved"}</capstone-answer>', '**Saved**'),
    ('<capstone-answer>["A","B"]</capstone-answer>', '["A","B"]'),
    ('  plain Markdown **report**  ', 'plain Markdown **report**'),
])
def test_live_and_recovered_reader_use_the_identical_portable_decoder(monkeypatch, raw, body):
    import sys
    from capstone_agent.answer_layout import decide_reader
    from capstone_agent.native_work import _presentation_admitted

    monkeypatch.setitem(sys.modules, 'capability_agent.application', None)
    monkeypatch.setitem(sys.modules, 'capability_agent.application.answer_format', None)
    submitted = {'answer': raw, 'work_fulfillment': {'outcome': 'reported', 'gap_count': 0}}
    live = decide_reader(raw, core=True, sealed=False, correctable=True)
    restored = decide_reader(raw, core=True, sealed=True)
    assert live == restored and restored.action == 'publish'
    assert restored.bundle.answer == body and reader_text(body)
    assert _presentation_admitted(body, 'formal-and-core/1')
    sealed = checked_reader_payload(submitted, terminal=True)
    assert sealed['answer'].strip() == body
    assert checked_reader_payload(sealed, terminal=True) == sealed
    assert 'delivery_status' not in sealed


@pytest.mark.parametrize('raw', [
    '<capstone-answer>Private', 'Private</capstone-answer>', '<capstone-answer> </capstone-answer>',
    '<capstone-answer>Private</capstone-answer><capstone-answer>Other</capstone-answer>',
    '<capstone-answer><capstone-answer>Private</capstone-answer></capstone-answer>',
    'preamble <capstone-answer>Private</capstone-answer>',
    '<capstone-answer>Private</capstone-answer>tail',
    '<capstone-answer>Private<capstone-work>{}</capstone-work></capstone-answer>',
    '<capstone-answer>{"answer":"Private","answer":"Other"}</capstone-answer>',
    '<capstone-answer>{"answer":"Private","summary":</capstone-answer>',
    '<capstone-answer>{"answer":"Private","extra":42}</capstone-answer>',
    '<capstone-answer>{"answer":"Private"}{"answer":"Other"}</capstone-answer>',
])
def test_only_unsealed_invalid_drafts_can_be_corrected(raw):
    from capstone_agent.answer_layout import decide_reader

    for sealed in (False, True):
        for budget in (False, True):
            for saved in (False, True):
                d = decide_reader(raw, core=True, sealed=sealed, correctable=budget, saved=saved)
                assert d.action == ('correct' if budget and not sealed else 'saved' if saved else 'limited')
                assert d.bundle is None
    public = checked_reader_payload({'answer': raw, 'answer_core_summary': 'old', 'result_refs': ['saved'],
                                     'work_fulfillment': {'outcome': 'complete', 'gap_count': 0}}, terminal=True)
    assert public['answer'] == UNCONFIRMED and public['result_refs'] == ['saved']
    assert public['delivery_status'] == public['work_fulfillment']['outcome'] == 'limited'
    assert public['limitation_code'] == 'reader_answer_unconfirmed'
    assert 'answer_core_summary' not in public and 'Private' not in str(public)
    assert checked_reader_payload(public, terminal=True) == public


@pytest.mark.parametrize("outcome,gaps,expected", [
    ("complete", 0, 1), ("reported", 0, 1), ("limited", 3, 3),
])
def test_verified_file_notice_preserves_instruction_receipt_without_certifying_answer(outcome, gaps, expected):
    from types import SimpleNamespace
    from capstone_agent.answer_layout import verify_reader_payload
    from capstone_agent.harness import _terminal_projection

    notice = "已保存过程文件。"
    application = {"revision": 2}
    runtime = SimpleNamespace(_presentation_blocked=True, work_application=application,
                              work_fulfillment=(notice, {"outcome": outcome, "gap_count": gaps}))
    public, body, admission = _terminal_projection(runtime, None, notice, notice, notice, False,
                                                   ("saved",), (), ())
    assert admission == {"mode": "limited", "assurance": "limited"}
    assert body == public["answer"] == notice and public["result_refs"] == ["saved"]
    assert public["work_application"] == application
    assert public["work_fulfillment"] == {"outcome": "limited", "gap_count": expected}
    assert public["limitation_code"] == "reader_answer_unconfirmed"
    assert checked_reader_payload(dict(public, answer_core_summary="draft"), terminal=True) == public
    with pytest.raises(ValueError):
        verify_reader_payload(dict(public, delivery_status="completed"), terminal=True)


def test_unconfirmed_delivery_downgrades_complete_or_reported_with_nonzero_gaps_or_extra_keys():
    from capstone_agent.answer_layout import checked_reader_payload

    for outcome, gaps, extra, expected_gaps in (
        ('reported', 2, {'source': 'work'}, 2),
        ('complete', 0, {'note': 'x'}, 1),
        ('reported', None, {}, 1),
    ):
        public = checked_reader_payload({
            'answer': '<capstone-work>corrupted</capstone-work>',
            'work_fulfillment': {'outcome': outcome, 'gap_count': gaps, **extra},
        }, terminal=True)
        assert public['answer'] == UNCONFIRMED
        assert public['limitation_code'] == 'reader_answer_unconfirmed'
        assert public['delivery_status'] == 'limited'
        assert public['work_fulfillment'] == {'outcome': 'limited', 'gap_count': expected_gaps, **extra}


def test_legacy_envelope_accepts_null_task_state_report():
    import json
    from capstone_agent.answer_layout import checked_reader_payload

    public = checked_reader_payload({
        'answer': json.dumps({'answer': 'Valid legacy answer.', 'summary': 'Brief', 'task_state_report': None}),
    }, terminal=True)
    assert public['answer'] == 'Valid legacy answer.'
    assert public['answer_core_summary'] == 'Brief'
