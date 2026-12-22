"""Explicit application scope, distinct from an attachment advertisement or model proposal."""

from copy import deepcopy

import pytest

from capstone_agent.thread_input import InputRejected, validate_submission
from capstone_agent.work_selection import checked_selection, compile_selection
from test_enterprise_normal_chat import chat_store
from test_thread_postgres import postgres_thread_service

TEXT = "🧭核对这段。核对这段。"
SOURCE = dict(resource_id="resource_001", version=7, sha256="1"*64, size_bytes=1000)
ITEM = dict(id="measurement", start=6, quote="核对这段", resource_id=SOURCE["resource_id"],
            version=7, sha256=SOURCE["sha256"], operation="series", parameters={"columns": [2], "band_hz": [.1, 1]})
SELECTION = {"schema": "work-selection/1", "requirements": [ITEM]}
REPORT_ITEM = dict(ITEM, start=0, quote=TEXT)
REPORT = {"schema": "work-selection/2", "delivery": "report", "requirements": [REPORT_ITEM]}


def validate(value, **fields):
    payload = dict(work_mode="aligned", text=TEXT, work_selection=value)
    return validate_submission({**payload, **fields}, mode="capstone", objects=[])


def test_application_selection_has_exact_unicode_source_and_no_raw_tool_or_path():
    frozen = validate(SELECTION)["work_selection"]
    assert frozen == SELECTION and frozen is not SELECTION
    other = dict(SOURCE, resource_id="other")
    plan, requirements = compile_selection(frozen, TEXT, [other, SOURCE])
    assert [op["tool"] for op in plan] == ["agent_resource_open", "agent_series_analyze"]
    assert plan[1]["depends"] == [plan[0]["id"]]
    assert plan[1]["arguments"] == {"columns": [2], "band_hz": [.1, 1], "input": "CAPSTONE_INPUT_2"}
    assert requirements[0]["read"] == plan[1]["id"] and requirements[0]["start"] == 6
    assert requirements[0]["required"] and requirements[0]["version"] == 0
    assert "work_selection" not in validate_submission({"text": TEXT, "work_mode": "aligned"},
                                                       mode="capstone", objects=[])


@pytest.mark.parametrize("change", [
    {"start": 2}, {"start": True}, {"id": "../files"}, {"quote": "胡说"}, {"version": 0},
    {"parameters": {"command": "x"}}, {"parameters": {"input": "CAPSTONE_INPUT_1"}},
    {"parameters": {"band_hz": [1, 0]}}, {"parameters": {"sample_rate_hz": float('nan')}},
    {"parameters": {"columns": [2, 2]}}, {"parameters": {"last_seconds": -1}},
    {"operation": "bash"}, {"required": False}, {"withdraw": True}, {"sha256": "malformed"},
    {"parameters": {"fresh": 1}}, {"parameters": {"revalidated": True}},
])
def test_selection_rejects_model_fields_and_invalid_source(change):
    with pytest.raises(InputRejected):
        validate(dict(SELECTION, requirements=[{**ITEM, **change}]))


def test_selection_does_not_add_a_grant_or_bind_a_new_version():
    for resources in ([], [dict(SOURCE, version=8)], [dict(SOURCE, sha256="4"*64)], [SOURCE, SOURCE]):
        with pytest.raises(ValueError):
            compile_selection(SELECTION, TEXT, resources)
    with pytest.raises(InputRejected):
        validate(SELECTION, work_mode="standard")
    with pytest.raises(InputRejected):
        validate(dict(SELECTION, schema="work-selection/2"))
    with pytest.raises(InputRejected):
        validate(dict(SELECTION, requirements=[ITEM, ITEM]))


def test_independent_requirements_can_share_a_single_read_and_keep_separate_anchors():
    request = deepcopy(SELECTION)
    request["requirements"].append(dict(ITEM, id="source", start=1, operation="preview", parameters={}))
    plan, requirements = compile_selection(request, TEXT, [SOURCE])
    assert len(plan) == 2 and len(requirements) == 2
    assert requirements[1]["read"] == plan[0]["id"]
    assert checked_selection(request, instruction=TEXT, resources=[SOURCE]) == request


def test_transport_ownership_and_single_value_are_verified_separately():
    from hashlib import sha256
    from capstone_agent.native_materials import _program_body

    text = {"type": "text", "text": "body"}
    ref = "native-observation:owner:" + sha256(b"request").hexdigest()
    source = {"task_id": "owner", "tool_call_id": "request", "source_ref": ref}
    trailer = {"type": "text", "text": "Host observation reference: " + ref}
    details = {"native_research_source": source}
    assert _program_body([text], {}, "owner", "request") == "body"
    assert _program_body([text, trailer], details, "owner", "request") == "body"
    for content, metadata in (([text, trailer], {}), ([text], details), ([text, trailer, text], details),
                              ([text, text], details), ([text, trailer], {"native_research_source": {}})):
        with pytest.raises(ValueError):
            _program_body(content, metadata, "owner", "request")
    for task, call in (("other", "request"), ("owner", "other")):
        with pytest.raises(ValueError):
            _program_body([text, trailer], details, task, call)


def test_report_requires_exact_scope_a_single_result_and_an_explicit_contract():
    assert validate(REPORT)["work_selection"] == REPORT
    for invalid in (dict(REPORT, schema=SELECTION["schema"]), dict(REPORT, delivery="auto"),
                    dict(REPORT, fallback=True), dict(REPORT, requirements=[ITEM]),
                    dict(REPORT, requirements=[dict(REPORT_ITEM, quote=TEXT[:-1])]),
                    dict(REPORT, requirements=[REPORT_ITEM, dict(REPORT_ITEM, id="second")]),
                    dict(REPORT, requirements=[dict(REPORT_ITEM, operation="preview", parameters={})])):
        with pytest.raises(InputRejected):
            validate(invalid)
    line = "只看最后 60 秒。"
    chosen = dict(REPORT_ITEM, quote=line, parameters={"last_seconds": 60})
    exact = dict(REPORT, requirements=[chosen])
    assert validate(exact, text=line)["work_selection"] == exact
    for args in ({}, {"last_seconds": 90}):
        with pytest.raises(InputRejected):
            validate(dict(REPORT, requirements=[dict(chosen, parameters=args)]), text=line)
    for attached in (["other"], ["other", ITEM["resource_id"]]):
        with pytest.raises(ValueError):
            checked_selection(REPORT, resources=[SOURCE], attached=attached)


@pytest.mark.parametrize("selection", [SELECTION, REPORT])
def test_selected_read_is_frozen_for_the_same_attempt_in_both_stores(chat_store, selection):
    from capstone_agent.artifacts import MemoryObjectStore
    from capstone_agent.native_task_context import native_context_for
    from capstone_agent.native_work import SCHEMA as WORK_SCHEMA
    from capstone_agent.thread_resources import ResourceUploads
    from test_enterprise_normal_chat import native_executor
    from test_thread_work_execution import command

    service, thread = chat_store
    service._material_objects = MemoryObjectStore()
    uploads = ResourceUploads(service, service._material_objects, chunk_bytes=4)
    uid = uploads.begin(thread, 'data.csv', 4, 'scope', True)['upload_id']
    uploads.part(thread, uid, 0, b'abcd')
    resource = uploads.complete(thread, uid)
    item = {**selection["requirements"][0], **{k: resource[k] for k in ("resource_id", "version", "sha256")}}

    def send(identity, selected):
        payload = dict(work_mode="aligned", attachment_refs=[resource["resource_id"]],
                       text=TEXT, work_selection=dict(selection, requirements=[selected]))
        return service.submit_command(command(service, thread, 'send_message', identity, payload=payload))

    executor = native_executor()
    service.set_native_executor(executor)
    assert send("unsupported", item).status == "rejected"
    executor.capability = {**executor.capability, 'work_runtime': {'schema': WORK_SCHEMA},
                           'work_selection_schema': SELECTION['schema']}
    service.set_native_executor(executor)
    if selection == REPORT:
        assert send("legacy", item).status == "rejected"
        executor.capability = {**executor.capability, "work_report_schema": REPORT["schema"]}
        service.set_native_executor(executor)
    assert send("mismatch", dict(item, version=item["version"] + 1)).status == "rejected"
    assert uploads.resources(thread) == []
    receipt = send("selected", item)
    assert receipt.status == "accepted"
    claim = service.claim_attempt("selection", 30, "native")
    assert claim.task_context.binding.work_id == receipt.target["id"]
    binding = service._native_binding
    context = native_context_for(claim, binding)
    assert context["work_selection"]["schema"] == selection["schema"]
    assert context["work_selection"]["requirements"] == [item]
    assert context["work_inputs"] == {"schema": "work-inputs/1", "attached": [item["resource_id"]]}
    from capstone_agent.native_task_context import checked_native_context
    for invalid in (dict(attached=["foreign"]), dict(attached=[item["resource_id"]] * 2),
                    dict(attached="all"), dict(schema="other"), dict(active=True)):
        with pytest.raises(ValueError):
            checked_native_context(dict(context, work_inputs=context["work_inputs"] | invalid))
    with pytest.raises(ValueError):
        checked_native_context({k: v for k, v in context.items() if k != "session_work"})
    assert context["resource_manifests"][0]["sha256"] == item["sha256"]
    with pytest.raises(ValueError):
        native_context_for(claim, {**binding, 'capability': {**binding['capability'], 'work_runtime': {}}})


@pytest.mark.parametrize(("instruction", "expected"), [
    ("Analyze the selected data.", {}),
    ("只看最后 60 秒。", {"last_seconds": 60}),
    ("只看最后60秒。只看最后30秒。", {}),
    ("不要只看最后60秒。", {}),
    ("Use the last 40 seconds.", {"last_seconds": 40}),
    ("Last 12.5 seconds\nBand 0.1–4 Hz", {"last_seconds": 12.5, "band_hz": [0.1, 4]}),
    ("频带 0.1 至 5 Hz。", {"band_hz": [0.1, 5]}),
    ("简要说明 0.1–5 Hz 是什么意思", {}),
    ("Compare the last 40 seconds to the last 20 seconds.", {}),
    ("解释说明，不计算。\n> 只看最后 60 秒。", {}),
])
def test_series_reference_uses_only_unambiguous_quantity_directives(instruction, expected):
    from capstone_agent.work_selection import series_reference

    assert series_reference(instruction) == expected


def test_reference_and_comparison_are_separate_selections():
    from capstone_agent.work_selection import series_action

    request = dict(input="CAPSTONE_INPUT_1", time_column=1, columns=[2], band_hz=[0.05, 0.2], last_seconds=60)
    primary = dict(input="CAPSTONE_INPUT_1", time_column=1)
    assert series_action(request, {}, comparison=False) == primary
    assert series_action(request, {}, comparison=True) == request
    narrowed = dict(last_seconds=40, band_hz=[.1, 4])
    assert series_action(request, narrowed, comparison=False) == dict(primary, **narrowed)
    assert series_action(request, narrowed, comparison=True) == dict(request, **narrowed)
    assert series_action(primary, {"last_seconds": 15}, comparison=False)["last_seconds"] == 15
    for bad in (dict(request, unknown=True), dict(input="elsewhere"), dict(last_seconds=-60),
                dict(columns=[3, 3]), dict(fresh=1), dict(band_hz=[4, 1])):
        with pytest.raises(ValueError):
            series_action(bad, {}, comparison=False)


@pytest.mark.parametrize("instruction", [
    "只看最后60秒。", "Last 60 seconds", "频带 0.25 至 1.5 Hz。", "Band: 0.1-2 Hz",
])
def test_parameter_edit_rebinds_one_verified_operation_without_selecting_a_new_service(instruction):
    from capstone_agent.work_selection import parameter_edit, series_reference
    source = dict(id=SOURCE["resource_id"], version=SOURCE["version"], sha256=SOURCE["sha256"])
    product = dict(source=source, options=dict(time_column=1, last_seconds=40, band_hz=[0, 4]),
                   proof={"slot": "recheck_0"})
    args = dict(products=[product], inputs=dict(schema="work-inputs/1", attached=[]),
                resources=[SOURCE], planned=False, settled=True)

    def compile(text=instruction, **edits):
        return parameter_edit(text, **{**args, **edits})

    compiled = compile()
    assert compiled is not None
    plan, rules, origin = compiled
    assert len(plan) == 2 and len(rules) == 1 and origin
    assert rules[0]["quote"] == instruction and rules[0]["read"] == plan[1]["id"]
    assert plan[1]["arguments"] == {**product["options"], **series_reference(instruction), "input": "CAPSTONE_INPUT_1"}
    for change in (dict(products=[]), dict(products=[product, product]), dict(inputs=None),
                   dict(inputs=dict(schema="work-inputs/1", attached=[source["id"]])), dict(planned=True),
                   dict(resources=[]), dict(resources=[dict(SOURCE, version=8)]), dict(settled=False)):
        assert compile(**change) is None
    for other in ("", "分析这份附件。", "给我讲讲阻尼比。", "不要只看最后60秒。", "last 5 seconds?",
                  "只看最后60秒。\n继续", "最后 0 秒", "最后 60 秒还是 30 秒", "频带 10-1 Hz", "“最后60秒”"):
        assert compile(other) is None
