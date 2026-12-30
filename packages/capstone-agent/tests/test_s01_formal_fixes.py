"""Sanitized counterexample regressions for formal material binding, TLC count parsing, and work diagnostics."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest


def _make_materials(root: Path, records: list[dict]):
    from capstone_agent.native_materials import NativeMaterials

    cfg = {
        "resourceReferences": records,
        "resourceInputRoot": str(root),
        "applicationPolicy": {"allowed_tools": ["bash", "agent_resource_open"]},
    }
    return NativeMaterials(cfg, {"agent_resource_open"})


def _rec(rid: str, name: str, sha: str, version: int = 1) -> dict:
    return {
        "resource_id": rid,
        "file_name": name,
        "media_type": "application/json",
        "version": version,
        "size_bytes": 12345,
        "sha256": sha,
    }


def test_material_binding_soundness_and_bulk_intersection(tmp_path):
    from capstone_agent.native_materials import program_inputs
    from capstone_agent.reader_policy import MATERIAL_BINDING_ROUTES

    # Verify Lean-generated table invariants directly.
    assert MATERIAL_BINDING_ROUTES[(False, False, False, False)] == "none"
    assert MATERIAL_BINDING_ROUTES[(True, False, False, False)] == "specific"
    assert MATERIAL_BINDING_ROUTES[(False, True, False, False)] == "specific"
    assert MATERIAL_BINDING_ROUTES[(True, False, True, False)] == "bulk"
    assert MATERIAL_BINDING_ROUTES[(False, False, False, True)] == "bulk"

    root = tmp_path / "inputs" / "pi-task-1"
    r1 = _rec("resource_1111111111111111", "old.json", "a" * 64, version=1)
    r2 = _rec("resource_2222222222222222", "corrected.json", "b" * 64, version=2)
    r3 = _rec("resource_3333333333333333", "batch1.zip", "c" * 64, version=1)
    mat = _make_materials(root, [r1, r2, r3])

    # Unrelated commands never bind any resource.
    assert mat.bindings("date") == []
    assert mat.bindings("python3 -c 'print(1 + 1)'") == []
    assert mat.bindings("ls -la .") == []

    # Literal CAPSTONE_INPUT_2 binds ONLY r2 (multi-version isolation).
    assert mat.bindings('python3 -c "import os; print(open(os.environ[\'CAPSTONE_INPUT_2\']).read())"') == [
        {"id": r2["resource_id"], "version": 2, "sha256": r2["sha256"]},
    ]

    # Exact server-issued resource_id literal binds ONLY r2.
    assert mat.bindings(f"cat {root}/resources/{r2['resource_id']}/corrected.json") == [
        {"id": r2["resource_id"], "version": 2, "sha256": r2["sha256"]},
    ]

    # Dynamic CAPSTONE_INPUT_ prefix iteration binds all records, intersected with opened nodes only.
    bulk_env = mat.bindings("python3 -c \"import os; [open(v) for k, v in os.environ.items() if k.startswith('CAPSTONE_INPUT_')]\"")
    assert [item["id"] for item in bulk_env] == [r1["resource_id"], r2["resource_id"], r3["resource_id"]]

    # Dynamic f-string CAPSTONE_INPUT_{i} also triggers bulk mode.
    bulk_fstr = mat.bindings("python3 -c \"import os; [os.environ.get(f'CAPSTONE_INPUT_{i}') for i in range(1, 4)]\"")
    assert len(bulk_fstr) == 3

    # Explicit task resources/ root glob triggers bulk mode.
    bulk_root = mat.bindings(f"python3 -c \"import glob; print(glob.glob('{root}/resources/*/*.zip'))\"")
    assert len(bulk_root) == 3

    # program_inputs MUST intersect bulk bindings with actually opened nodes (r1 unopened -> excluded!).
    nodes = {
        "n1": {
            "status": "ok",
            "tool": "agent_resource_open",
            "receipt": {
                "outline": {
                    "material": {
                        "id": r2["resource_id"],
                        "version": 2,
                        "sha256": r2["sha256"],
                        "variable": "CAPSTONE_INPUT_2",
                        "coverage": "preview",
                        "bytes": 4096,
                    }
                }
            },
        },
        "n2": {
            "status": "ok",
            "tool": "agent_resource_open",
            "receipt": {
                "outline": {
                    "material": {
                        "id": r3["resource_id"],
                        "version": 1,
                        "sha256": r3["sha256"],
                        "variable": "CAPSTONE_INPUT_3",
                        "coverage": "preview",
                        "bytes": 4096,
                    }
                }
            },
        },
    }
    admitted = program_inputs(nodes, bulk_env)
    assert [item["id"] for item in admitted] == [r2["resource_id"], r3["resource_id"]]


def test_short_resource_ids_do_not_false_match_ordinary_commands(tmp_path):
    root = tmp_path / "inputs" / "pi-short"
    r_a = _rec("A", "a.csv", "a" * 64)
    r_b = _rec("B", "b.csv", "b" * 64)
    mat = _make_materials(root, [r_a, r_b])

    # Ordinary shell text containing "A" or "B" must NOT bind resources A or B.
    assert mat.bindings("echo A B") == []
    # Explicit resources/A path segment DOES bind A only.
    assert mat.bindings("cat resources/A/a.csv") == [{"id": "A", "version": 1, "sha256": "a" * 64}]


def test_tlc_final_distinct_states_regex_ignores_intermediate_progress():
    trace_check_src = (
        Path(__file__).resolve().parents[3] / "tools/harness_verification/trace_check.py"
    ).read_text(encoding="utf-8")
    pattern = r"(?m)^[\d,]+ states generated, ([\d,]+) distinct states found, 0 states left on queue\.$"
    assert pattern in trace_check_src

    tlc_stdout = (
        "TLC2 Version 2.18 of Day Month 20??\n"
        "Progress(91) at 2026-12-24 13:51:00: 91 states generated, 91 distinct states found, 1 states left on queue.\n"
        "Model checking completed. No error has been found.\n"
        "146 states generated, 146 distinct states found, 0 states left on queue.\n"
    )
    match = re.search(pattern, tlc_stdout)
    assert match is not None
    assert int(match[1].replace(",", "")) == 146

    # Unfinished queue must NOT match.
    incomplete_stdout = (
        "Progress(91) at 2026-12-24 13:51:00: 91 states generated, 91 distinct states found, 1 states left on queue.\n"
    )
    assert re.search(pattern, incomplete_stdout) is None


def test_actionable_work_diagnostics_name_offending_fields_and_tools(tmp_path):
    from types import SimpleNamespace
    from capability_agent.runtime.work_graph import InvalidPlan
    from capstone_agent.native_work import NativeWork

    cfg = {
        "input": {"text": "Check diagnostics"},
        "alignment": {},
        "resourceReferences": [],
        "applicationPolicy": {"allowed_tools": ["bash", "read", "write", "agent_work"]},
    }
    req = SimpleNamespace(
        task_id="task_diag",
        managed_workspace="ws_diag",
        parent_attempt_id="att_diag",
        native_context=None,
    )
    port = NativeWork(
        root=tmp_path,
        request=req,
        config=cfg,
        gateway=None,
        cancelled=lambda: False,
        storage=None,
    )
    step = port._next()
    assert step["action"] == "model"

    # Unexpected field in proposal names the key explicitly.
    with pytest.raises(InvalidPlan, match="bogus_key"):
        port._choose({"request": port.claim, "proposal": {"bogus_key": 1}, "calls": []})

    # Disallowed concurrent tool alongside agent_work names bash explicitly.
    with pytest.raises(InvalidPlan, match="bash"):
        port._choose(
            {
                "request": port.claim,
                "proposal": {"questions": [{"id": "q1", "text": "Check"}]},
                "calls": [{"id": "c1", "tool": "bash", "fingerprint": "0" * 64}],
            }
        )

    # Unexpected action field in changes names the offending key explicitly before Kernel.
    with pytest.raises(InvalidPlan, match="extra_bad_field"):
        port._edits({"changes": [{"id": "r1", "tool": "bash", "arguments": {}, "extra_bad_field": True}]})


def test_compact_work_exposes_multi_slot_manifest_and_readonly_file_access():
    sdk_src = (
        Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/general-sdk.mjs"
    ).read_text(encoding="utf-8")
    work_src = (
        Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/native-work.mjs"
    ).read_text(encoding="utf-8")

    assert '"schema":"capstone-workspace-products/1"' in sdk_src
    assert '"slot":"<id>"' in sdk_src
    assert "read_only:true" in work_src
    assert "Never extract or write files inside the input directory" in work_src
    assert "Invalid agent_work arguments:" in work_src
    assert "allowWorkDeliver" in work_src
    assert "unopened_notice" in work_src
    assert "config.workMenu.allowedWorkKeys=Object.keys" in sdk_src
    assert "tabularOpened" in work_src and "tabularOpened" in sdk_src
    trace_src = (Path(__file__).resolve().parents[3] / "tools/harness_verification/trace_check.py").read_text(encoding="utf-8")
    assert "CAPSTONE_TLC_XMX" in trace_src
    assert "timeout=600" in trace_src


def test_allow_work_deliver_matches_lean_policy():
    from capstone_agent.reader_policy import ALLOW_WORK_CHANGES, ALLOW_WORK_DELIVER

    # Draft advance or pending reads ALWAYS block agent_work.deliver (matches Reader.pendingBlocksDeliver).
    for has_basis in (False, True):
        for indexed in (False, True):
            for pending in (False, True):
                assert ALLOW_WORK_DELIVER[(has_basis, indexed, pending, True)] is False
                expected = has_basis and indexed and not pending
                assert ALLOW_WORK_DELIVER[(has_basis, indexed, pending, False)] is expected

    # Pure local-file compact mode ALWAYS omits agent_work.changes (op/reason/bind/follow).
    for grants in (False, True):
        for indexed in (False, True):
            assert ALLOW_WORK_CHANGES[(True, False, grants, indexed)] is False
            assert ALLOW_WORK_CHANGES[(False, False, grants, indexed)] is True
            assert ALLOW_WORK_CHANGES[(True, True, grants, indexed)] is (grants or indexed)


def test_simulated_tool_transcript_rejected_by_commit_gate():
    from capability_agent.runtime.work_graph import InvalidPlan
    from capstone_agent.native_work import _enforce_commit_gate, _presentation_admitted

    # Sanitized S01 Track B Turn 5 counterexample: plain-text simulated TOOL(...) transcript.
    fake_tool = (
        "I will continue parsing the XML file.\n\n"
        'TOOL (agent_tool_load, parameters: {"names":["agent_resource_open"]}) -> '
        '{"work_node":"t107_0","status":"ok","observation_ref":"call_1"}'
    )
    assert _presentation_admitted(fake_tool, "formal-and-core/1") is False
    with pytest.raises(InvalidPlan, match="simulated tool-call transcript"):
        _enforce_commit_gate({"scope": {}, "nodes": {}}, fake_tool, "formal-and-core/1")

    # Clean reader-facing text still passes.
    assert _presentation_admitted("已完成解析，共提取 104 个厂站与 126 对互联线路。", "formal-and-core/1") is True


def test_materials_available_prioritizes_original_inputs_over_historical_products(tmp_path):
    from capstone_agent.native_materials import NativeMaterials

    # Simulate 25 historical extracted CSVs listed BEFORE 10 user-uploaded ZIPs + 1 G-file.
    historical = [_rec(f"hist_{i:016d}", f"station_{i}.csv", f"{i:064x}") for i in range(25)]
    uploaded = [_rec(f"upload_{i:014d}", f"batch_{i}.zip", f"{100+i:064x}") for i in range(10)]
    g_file = _rec("upload_gfile_00001", "grid.g", "f" * 64)
    cfg = {
        "resourceReferences": [*historical, *uploaded, g_file],
        "resourceOrigins": [{"resource_id": r["resource_id"]} for r in historical],
        "resourceInputRoot": str(tmp_path / "inputs" / "pi-order"),
        "applicationPolicy": {"allowed_tools": ["bash", "agent_resource_open"]},
    }
    mat = NativeMaterials(cfg, {"agent_resource_open"}, {"attached": [g_file["resource_id"]]})
    directory = mat.available()
    ids = [row["resource_id"] for row in directory["available"]]

    # Attached G-file must be first, followed by ALL 10 original uploaded ZIPs, before historical products.
    assert ids[0] == g_file["resource_id"]
    for u in uploaded:
        assert u["resource_id"] in ids[:11]
    assert len(ids) == 16


def test_silent_discovery_gateway_sets_published_false_until_active():
    sdk_src = (
        Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/general-sdk.mjs"
    ).read_text(encoding="utf-8")
    work_src = (
        Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/native-work.mjs"
    ).read_text(encoding="utf-8")

    assert "const gatewayActive=Boolean(config.dataGateway)&&(" in sdk_src
    assert "published:gatewayActive" in sdk_src
    assert "./tmp/ (excluded from published products)" in work_src
    assert "instead of querying unrelated external catalogs" in work_src


def test_repair_route_matches_lean_and_prevents_local_bash_recompute():
    import subprocess
    from capstone_agent.reader_policy import ALLOW_WORK_DELIVER, REPAIR_ROUTES
    from capability_agent.runtime.work_graph import InvalidPlan
    from capstone_agent.native_work import _enforce_commit_gate

    # Lean policy table invariants:
    # - Local bash task with completed basis (has_basis=True, indexed=False, pending=False, draft_advance=False)
    #   must route to directTextOnly (never toolOnly, never workOrDirectText).
    assert REPAIR_ROUTES[(True, False, False, False)] == "directTextOnly"
    for has_basis in (False, True):
        for indexed in (False, True):
            for pending in (False, True):
                for draft_adv in (False, True):
                    route = REPAIR_ROUTES[(has_basis, indexed, pending, draft_adv)]
                    if not has_basis or draft_adv:
                        assert route == "toolOnly"
                    elif ALLOW_WORK_DELIVER[(has_basis, indexed, pending, draft_adv)]:
                        assert route == "workOrDirectText"
                    else:
                        assert route == "directTextOnly"

    # Verify JS repairRoute matches Lean REPAIR_ROUTES on all 16 boolean combinations.
    work_mjs = Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/native-work.mjs"
    js_check = (
        f"import {{ repairRoute }} from {work_mjs.as_uri()!r};\n"
        "const out = {};\n"
        "for (const b of [false, true])\n"
        "  for (const i of [false, true])\n"
        "    for (const p of [false, true])\n"
        "      for (const a of [false, true])\n"
        "        out[`${b},${i},${p},${a}`] = repairRoute(b, i, p, a);\n"
        "console.log(JSON.stringify(out));\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", js_check], capture_output=True, text=True, check=True)
    js_routes = json.loads(proc.stdout)
    for (b, i, p, a), expected in REPAIR_ROUTES.items():
        key = f"{str(b).lower()},{str(i).lower()},{str(p).lower()},{str(a).lower()}"
        assert js_routes[key] == expected

    # Verify control-tag rejection explicitly warns against re-running completed computations.
    with pytest.raises(InvalidPlan) as exc_info:
        _enforce_commit_gate(
            {"scope": {}, "nodes": {}},
            "<capstone-work>{}</capstone-work>\n已完成计算。",
            "formal-and-core/1",
            check_metadata=False,
        )
    assert "Do NOT re-run completed computations" in str(exc_info.value)


def test_open_tool_loader_and_bash_head_tail_preview(tmp_path):
    import subprocess
    from capstone_agent.reader_policy import ALLOW_OPEN_TOOL_LOADER

    # Silent discovery local session (compact=True, published=False, catalogSearched=False)
    # MUST keep agent_tool_load restricted to unloaded local tools (allowOpenToolLoader=False).
    assert ALLOW_OPEN_TOOL_LOADER[(True, True, False, False)] is False
    assert ALLOW_OPEN_TOOL_LOADER[(True, True, False, True)] is True
    assert ALLOW_OPEN_TOOL_LOADER[(True, True, True, False)] is True

    work_mjs = Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/native-work.mjs"
    ctx_mjs = Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/tool-result-context.mjs"
    js_check = (
        f"import {{ allowOpenToolLoader }} from {work_mjs.as_uri()!r};\n"
        f"import {{ boundToolResult }} from {ctx_mjs.as_uri()!r};\n"
        "const table = {};\n"
        "for (const c of [false, true])\n"
        "  for (const h of [false, true])\n"
        "    for (const p of [false, true])\n"
        "      for (const s of [false, true])\n"
        "        table[`${c},${h},${p},${s}`] = allowOpenToolLoader(c, h, p, s);\n"
        "const big = 'HEAD_MARKER\\n' + 'x'.repeat(14000) + '\\nTAIL_SUMMARY_OK';\n"
        f"const res = await boundToolResult({{ content: [{{ type: 'text', text: big }}], isError: false }}, "
        f"{{ cwd: {str(tmp_path)!r}, toolName: 'bash', callId: 'c1', maxChars: 6000, reader: 'agent_observation_read' }});\n"
        "const parsed = JSON.parse(res.content[0].text);\n"
        "console.log(JSON.stringify({ table, preview: parsed.preview, truncated: parsed.preview_truncated }));\n"
    )
    proc = subprocess.run(["node", "--input-type=module", "-e", js_check], capture_output=True, text=True, check=True)
    data = json.loads(proc.stdout)
    for (c, h, p, s), expected in ALLOW_OPEN_TOOL_LOADER.items():
        key = f"{str(c).lower()},{str(h).lower()},{str(p).lower()},{str(s).lower()}"
        assert data["table"][key] == expected
    assert data["truncated"] is True
    assert "HEAD_MARKER" in data["preview"]
    assert "TAIL_SUMMARY_OK" in data["preview"]


def test_resource_read_and_bash_integer_coercion_fingerprint_alignment():
    work_src = (
        Path(__file__).resolve().parents[1] / "src/capstone_agent/resources/native-work.mjs"
    ).read_text(encoding="utf-8")
    assert "if(c.name==='agent_resource_read')selection=coerceInt(selection,['offset','length']);" in work_src
    assert "if(c.name==='bash')selection=coerceInt(selection,['timeout']);" in work_src


def test_historical_previous_product_preview_excluded_from_uncovered_previews_and_bind_report(tmp_path):
    from capstone_agent.native_materials import NativeMaterials, OPEN, uncovered_previews
    from capstone_agent.native_series_report import bind_report

    hist_id = "resource_" + "a" * 32
    hist_rec = {
        "resource_id": hist_id,
        "file_name": "summary-report.md",
        "media_type": "text/markdown",
        "version": 1,
        "size_bytes": 7106,
        "sha256": "b" * 64,
    }
    root = tmp_path / "inputs" / "pi-hist"
    expected_path = root / "resources" / hist_id / hist_rec["file_name"]
    cfg = {
        "resourceReferences": [hist_rec],
        "resourceOrigins": [{"resource_id": hist_id}],
        "resourceInputRoot": str(root),
        "applicationPolicy": {"allowed_tools": ["bash", OPEN]},
    }
    mat = NativeMaterials(cfg, {OPEN}, {"attached": []})
    from capability_agent.runtime.work_graph import digest
    call = {"arguments": {"resource_id": hist_id}, "fingerprint": digest({"resource_id": hist_id})}
    result = {
        "details": {
            "capability": OPEN,
            "ok": True,
            "result": {
                "ok": True,
                "resource": hist_rec,
                "path": str(expected_path),
                "preview": {"bytes_read": 4096, "truncated": True, "text": "# Summary\n" + "x" * 100},
            },
        }
    }
    _, outline = mat.receipt(OPEN, call, result)
    assert outline["material"]["coverage"] == "preview"
    assert outline["material"]["historical"] is True

    nodes = {
        "t1_0": {
            "kind": "external",
            "tool": OPEN,
            "status": "ok",
            "observed_at": 5,
            "receipt": {"ref": "c1", "outline": outline},
        }
    }
    assert uncovered_previews(nodes) == []
    real_answer = "这是完整的业务核查结论。"
    delivered = bind_report(nodes, {"text": real_answer, "outcome": "complete", "refs": ["t1_0"], "limits": []}, "解释历史报告")
    assert delivered["text"] == real_answer
    assert delivered["outcome"] == "complete"



