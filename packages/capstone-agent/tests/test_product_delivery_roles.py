"""Tests for host whitelist filtering, scratch isolation, and unique primary convergence (PD1-PD3)."""
from __future__ import annotations

import json
from hashlib import sha256
from pathlib import PurePosixPath

from capstone_agent.general_pi_executor import collect_artifacts
from capstone_agent.native_product_roles import (
    delivery_presentation,
    is_scratch_product_path,
    resolve_workspace_product_roles,
)


def test_is_scratch_product_path_classifies_scripts_prefixes_and_roots():
    for path in (
        "analyze_peak_valley.py",
        "regenerate.py",
        "run.sh",
        "helper.bash",
        "setup.zsh",
        "tool.js",
        "runner.mjs",
        "script.ts",
        "query.sql",
        "run.log",
        "cache.tmp",
        "_checks.csv",
        "_tmp_agg.csv",
        "tmp_merged.csv",
        "temp_rows.csv",
        "out/_intermediate.csv",
        "tmp/stage.csv",
        "scratch/draft.html",
        "scripts/export.csv",
        "out/tmp/partial.csv",
        PurePosixPath("scripts/analyze.py"),
    ):
        assert is_scratch_product_path(path) is True, path

    for path in (
        "station_max_peak_valley_ranking.csv",
        "power_long.csv",
        "out/report.html",
        "summary.xlsx",
        "chart.svg",
        PurePosixPath("out/station_ranking.csv"),
    ):
        assert is_scratch_product_path(path) is False, path


def test_pd1_collect_artifacts_excludes_undeclared_scratch_files(tmp_path):
    (tmp_path / "analyze_peak_valley.py").write_text("print('compute')\n")
    (tmp_path / "regenerate.py").write_text("print('regen')\n")
    (tmp_path / "_checks.csv").write_text("station,ok\nS1,true\n")
    (tmp_path / "_tmp_agg.csv").write_text("station,val\nS1,1.0\n")
    (tmp_path / "tmp").mkdir()
    (tmp_path / "tmp" / "scratch_out.csv").write_text("a,b\n1,2\n")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "helper.sh").write_text("#!/bin/sh\n")
    (tmp_path / "station_max_peak_valley_ranking.csv").write_text("station,delta\nS1,12.5\n")

    # Without manifest: non-scratch deliverable promotes to primary on completed; all scratch files are excluded.
    unmanifested = collect_artifacts(tmp_path, "task_pd1", "attempt_pd1")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in unmanifested] == [
        ("station_max_peak_valley_ranking.csv", "primary"),
    ]

    # With manifest: declared primary survives; all undeclared scratch files remain excluded.
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "station_max_peak_valley_ranking.csv", "role": "primary"},
                ],
            }
        )
    )
    manifested = collect_artifacts(tmp_path, "task_pd1", "attempt_pd1")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in manifested] == [
        ("station_max_peak_valley_ranking.csv", "primary"),
    ]


def test_explicit_reproduction_script_is_published_and_other_scratch_roles_rejected(tmp_path):
    (tmp_path / "report.html").write_text("<h1>Report</h1>\n")
    (tmp_path / "analyze_peak_valley.py").write_text("def run():\n    return 1\n")
    (tmp_path / "regenerate.py").write_text("def regen():\n    return 2\n")
    (tmp_path / "bad_primary.py").write_text("print('not primary')\n")
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "report.html", "role": "primary"},
                    {"path": "analyze_peak_valley.py", "role": "reproduction"},
                    {"path": "bad_primary.py", "role": "primary"},
                ],
            }
        )
    )

    artifacts = collect_artifacts(tmp_path, "task_repro", "attempt_repro")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in artifacts] == [
        ("report.html", "primary"),
        ("analyze_peak_valley.py", "reproduction"),
    ]


def test_explicit_reproduction_preserved_with_delivery_presentation(tmp_path):
    task, attempt = "task_pres", "attempt_pres"
    owner = {
        "thread_id": "thr_pres",
        "work_id": "work_pres",
        "research_id": "research_pres",
        "goal_revision": 1,
    }
    products = []
    for name, body in [
        ("report.html", "<html>final</html>"),
        ("analyze.py", "print('repro')\n"),
    ]:
        (tmp_path / name).write_text(body)
        digest = sha256(body.encode()).hexdigest()
        size = len(body.encode())
        ref = "workspace-product:" + sha256(
            json.dumps([name, digest, size], separators=(",", ":")).encode()
        ).hexdigest()
        products.append(
            {
                "path": name,
                "sha256": digest,
                "bytes": size,
                "ref": ref,
                "status": "ready",
                "attempt_id": attempt,
            }
        )
    call = "final-assess"
    note = (
        "runtime.checkpoint."
        + sha256(task.encode()).hexdigest()[:20]
        + "."
        + sha256(("call:" + call).encode()).hexdigest()[:24]
    )
    saved = {
        "schema": "capstone-enterprise-cycle-checkpoint/1",
        "runId": task,
        "status": "done",
        "cycleCall": {"id": call},
        "products": products,
        "snapshot": {
            "owner": owner,
            "attempt_id": attempt,
            "phase": "done",
            "pending_action": None,
            "objectives": [{"id": "deliver", "product_paths": ["report.html"]}],
            "active_products": [{"path": p["path"], "ref": p["ref"]} for p in products],
            "delivery_products": [{"path": p["path"], "ref": p["ref"]} for p in products],
            "limitations": [],
        },
    }
    view = {"research_revision": 2, "state": {"notes": [{"note_id": note, "text": json.dumps(saved)}]}}
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [{"path": "analyze.py", "role": "reproduction"}],
            }
        )
    )
    receipt = delivery_presentation(view, task_id=task, attempt_id=attempt, owner=owner)
    artifacts = collect_artifacts(tmp_path, task, attempt, presentation=receipt)
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in artifacts] == [
        ("report.html", "primary"),
        ("analyze.py", "reproduction"),
    ]


def test_pd2_multiple_primaries_converge_to_compact_table_and_demote_long_table(tmp_path):
    # Direct policy resolution with realistic 52 MB vs 3 KB sizes.
    resolved = resolve_workspace_product_roles(
        [
            {"path": "power_long.csv", "size_bytes": 52 * 1024 * 1024},
            {"path": "station_max_peak_valley_ranking.csv", "size_bytes": 3 * 1024},
        ],
        {
            "power_long.csv": "primary",
            "station_max_peak_valley_ranking.csv": "primary",
        },
        source_status="completed",
        requires_table_delivery=True,
    )
    assert resolved == {
        "station_max_peak_valley_ranking.csv": "primary",
        "power_long.csv": "support",
    }

    # End-to-end collect_artifacts with real 52 MB long table and 3 KB ranking table.
    long_csv = tmp_path / "power_long.csv"
    with long_csv.open("wb") as handle:
        handle.write(b"station,ts,power\n")
        handle.truncate(52 * 1024 * 1024)
    ranking_csv = tmp_path / "station_max_peak_valley_ranking.csv"
    ranking_csv.write_bytes(b"station,peak_valley\n" + (b"S1,12.34\n" * 340))
    assert 2_500 <= ranking_csv.stat().st_size <= 4_000
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "power_long.csv", "role": "primary"},
                    {"path": "station_max_peak_valley_ranking.csv", "role": "primary"},
                ],
            }
        )
    )

    artifacts = collect_artifacts(
        tmp_path,
        "task_pd2",
        "attempt_pd2",
        requires_table_delivery=True,
    )
    by_path = {item["metadata"]["path"]: item["metadata"] for item in artifacts}
    assert by_path["station_max_peak_valley_ranking.csv"]["presentation_role"] == "primary"
    assert by_path["power_long.csv"]["presentation_role"] == "support"
    primaries = [
        item["metadata"]["path"]
        for item in artifacts
        if item["metadata"].get("presentation_role") == "primary"
    ]
    assert primaries == ["station_max_peak_valley_ranking.csv"]
    assert artifacts[0]["metadata"]["path"] == "station_max_peak_valley_ranking.csv"


def test_pd3_live_capture_never_emits_primary_role(tmp_path):
    (tmp_path / "station_max_peak_valley_ranking.csv").write_text("station,delta\nS1,10.0\n")
    (tmp_path / "power_long.csv").write_text("station,ts,p\nS1,00:00,5.0\n")
    (tmp_path / "report.md").write_text("# Draft\n")
    (tmp_path / "analyze.py").write_text("print('scratch')\n")
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "station_max_peak_valley_ranking.csv", "role": "primary"},
                    {"path": "power_long.csv", "role": "support"},
                    {"path": "report.md", "role": "primary"},
                ],
            }
        )
    )

    stamps = {}
    live = collect_artifacts(
        tmp_path,
        "task_pd3",
        "attempt_pd3",
        unchanged={},
        fingerprints=stamps,
        requires_table_delivery=True,
    )
    assert live
    assert all(item["metadata"].get("presentation_role") != "primary" for item in live)
    by_path = {item["metadata"]["path"]: item["metadata"] for item in live}
    assert "analyze.py" not in by_path
    assert "presentation_role" not in by_path["station_max_peak_valley_ranking.csv"]
    assert by_path["power_long.csv"]["presentation_role"] == "support"

    resolved_running = resolve_workspace_product_roles(
        [
            {"path": "station_max_peak_valley_ranking.csv", "size_bytes": 100},
            {"path": "power_long.csv", "size_bytes": 200},
        ],
        {
            "station_max_peak_valley_ranking.csv": "primary",
            "power_long.csv": "support",
        },
        source_status="running",
        requires_table_delivery=True,
    )
    assert resolved_running == {
        "station_max_peak_valley_ranking.csv": None,
        "power_long.csv": "support",
    }


def test_undeclared_intermediate_csvs_excluded_when_manifest_declares_products(tmp_path):
    (tmp_path / "station_max_peak_valley_ranking.csv").write_text("station,delta\nS1,12.5\n")
    (tmp_path / "power_long.csv").write_text("station,ts,p\nS1,00:00,5.0\n")
    (tmp_path / "intermediate_stage1.csv").write_text("station,raw\nS1,1\n")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "unregistered_dump.csv").write_text("a,b\n1,2\n")
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "station_max_peak_valley_ranking.csv", "role": "primary"},
                    {"path": "power_long.csv", "role": "support"},
                ],
            }
        )
    )

    artifacts = collect_artifacts(
        tmp_path,
        "task_extra_csv",
        "attempt_extra_csv",
        requires_table_delivery=True,
    )
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in artifacts] == [
        ("station_max_peak_valley_ranking.csv", "primary"),
        ("power_long.csv", "support"),
    ]


def test_unmanifested_single_file_promotes_primary_on_completed_and_none_on_running(tmp_path):
    files = [{"path": "report.html", "size_bytes": 128}]
    assert resolve_workspace_product_roles(
        files,
        {},
        source_status="completed",
        manifest_present=False,
    ) == {"report.html": "primary"}
    assert resolve_workspace_product_roles(
        files,
        {},
        source_status="running",
        manifest_present=False,
    ) == {"report.html": None}

    (tmp_path / "report.html").write_text("<h1>Summary</h1>\n")
    (tmp_path / "helper.py").write_text("print('scratch')\n")

    live = collect_artifacts(tmp_path, "task_single", "attempt_single", unchanged={})
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in live] == [
        ("report.html", None),
    ]

    completed = collect_artifacts(tmp_path, "task_single", "attempt_single")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in completed] == [
        ("report.html", "primary"),
    ]


def test_unmanifested_multiple_files_converge_deterministically_on_completed(tmp_path):
    # Table delivery mode: picks smallest non-empty table regardless of input order, demotes others to support.
    table_resolved = resolve_workspace_product_roles(
        [
            {"path": "z_notes.md", "size_bytes": 500},
            {"path": "power_long.csv", "size_bytes": 52 * 1024 * 1024},
            {"path": "station_max_peak_valley_ranking.csv", "size_bytes": 3 * 1024},
            {"path": "analyze.py", "size_bytes": 100},
        ],
        {},
        source_status="completed",
        requires_table_delivery=True,
        manifest_present=False,
    )
    assert table_resolved == {
        "station_max_peak_valley_ranking.csv": "primary",
        "power_long.csv": "support",
        "z_notes.md": "support",
    }

    # Non-table delivery mode: picks lexicographically first POSIX path regardless of input order.
    path_resolved = resolve_workspace_product_roles(
        [
            {"path": "z_notes.md", "size_bytes": 100},
            {"path": "a_report.html", "size_bytes": 9_000},
            {"path": "m_chart.svg", "size_bytes": 4_000},
        ],
        {},
        source_status="completed",
        requires_table_delivery=False,
        manifest_present=False,
    )
    assert path_resolved == {
        "a_report.html": "primary",
        "m_chart.svg": "support",
        "z_notes.md": "support",
    }

    # Running status never promotes any unmanifested file to primary.
    running_resolved = resolve_workspace_product_roles(
        [
            {"path": "z_notes.md", "size_bytes": 100},
            {"path": "a_report.html", "size_bytes": 9_000},
        ],
        {},
        source_status="running",
        requires_table_delivery=False,
        manifest_present=False,
    )
    assert running_resolved == {
        "z_notes.md": None,
        "a_report.html": None,
    }

    # End-to-end collect_artifacts with multiple unmanifested files.
    (tmp_path / "z_notes.md").write_text("# Notes\n")
    (tmp_path / "a_report.html").write_text("<h1>Report</h1>\n")
    (tmp_path / "scratch.py").write_text("x = 1\n")
    collected = collect_artifacts(tmp_path, "task_multi", "attempt_multi")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in collected] == [
        ("a_report.html", "primary"),
        ("z_notes.md", "support"),
    ]


def test_manifest_present_without_declared_entries_leaves_files_unclassified(tmp_path):
    assert resolve_workspace_product_roles(
        [
            {"path": "report.html", "size_bytes": 128},
            {"path": "analyze.py", "size_bytes": 64},
        ],
        {},
        source_status="completed",
        manifest_present=True,
    ) == {"report.html": None}

    (tmp_path / "report.html").write_text("<h1>Draft</h1>\n")
    (tmp_path / "analyze.py").write_text("print('scratch')\n")

    # Invalid JSON manifest -> unclassified, no claimed primary.
    manifest = tmp_path / ".capstone-products.json"
    manifest.write_text("{invalid")
    invalid_artifacts = collect_artifacts(tmp_path, "task_inv", "attempt_inv")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in invalid_artifacts] == [
        ("report.html", None),
    ]

    # Empty products list -> unclassified, no claimed primary.
    manifest.write_text(json.dumps({"schema": "capstone-workspace-products/1", "products": []}))
    empty_artifacts = collect_artifacts(tmp_path, "task_empty", "attempt_empty")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in empty_artifacts] == [
        ("report.html", None),
    ]

    # Symlink manifest (broken target) -> unclassified, no claimed primary.
    manifest.unlink()
    manifest.symlink_to(tmp_path / "does_not_exist.json")
    symlink_artifacts = collect_artifacts(tmp_path, "task_sym", "attempt_sym")
    assert [(item["metadata"]["path"], item["metadata"].get("presentation_role")) for item in symlink_artifacts] == [
        ("report.html", None),
    ]


def test_resolve_roles_filters_invalid_declared_roles_and_rejects_unsafe_paths():
    # Invalid declared roles do not count toward has_declared or declared_order.
    resolved_only_invalid = resolve_workspace_product_roles(
        [
            {"path": "ranking.csv", "size_bytes": 120},
            {"path": "notes.md", "size_bytes": 80},
        ],
        {"ranking.csv": "invalid_role"},
        source_status="completed",
        requires_table_delivery=True,
        manifest_present=False,
    )
    assert resolved_only_invalid == {
        "ranking.csv": "primary",
        "notes.md": "support",
    }

    # Unsafe paths are rejected; ./ prefixes are normalized consistently across files and declared_roles.
    resolved_paths = resolve_workspace_product_roles(
        [
            {"path": "../escape.csv", "size_bytes": 10},
            {"path": "sub/../escape.csv", "size_bytes": 10},
            {"path": r"win\path.csv", "size_bytes": 10},
            {"path": "/etc/passwd", "size_bytes": 10},
            {"path": "./out/report.html", "size_bytes": 200},
            {"path": "out/report.html", "size_bytes": 200},
            {"path": "./summary.csv", "size_bytes": 50},
        ],
        {
            "../escape.csv": "primary",
            r"win\path.csv": "primary",
            "/etc/passwd": "primary",
            "out/report.html": "primary",
            "./summary.csv": "support",
        },
        source_status="completed",
    )
    assert resolved_paths == {
        "out/report.html": "primary",
        "summary.csv": "support",
    }


def test_s1_multi_slot_dual_primary_json_deliverables_and_slot_uniqueness(tmp_path):
    """S1 calibration: two distinct logical slots admit both primary JSONs while same-slot duplicates demote."""
    from capstone_agent.native_product_roles import verify_input_binding, verify_multi_slot_delivery
    from capstone_agent.thread_products import attach_product_lineage

    (tmp_path / "场站电压幅值.json").write_text('{"stations": 104}\n', encoding="utf-8")
    (tmp_path / "线路有功峰谷差.json").write_text('{"pairs": 126, "lines": 249}\n', encoding="utf-8")
    (tmp_path / "场站电压幅值_old.json").write_text('{"stations": 104, "old": true}\n', encoding="utf-8")
    (tmp_path / "scratch.py").write_text("print('scratch')\n", encoding="utf-8")
    (tmp_path / ".capstone-products.json").write_text(
        json.dumps(
            {
                "schema": "capstone-workspace-products/1",
                "products": [
                    {"path": "场站电压幅值.json", "role": "primary", "slot": "voltage_ranking"},
                    {"path": "场站电压幅值_old.json", "role": "primary", "slot": "voltage_ranking"},
                    {"path": "线路有功峰谷差.json", "role": "primary", "slot": "power_ranking"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    artifacts = collect_artifacts(tmp_path, "task_s1", "attempt_s1")
    summary = [
        (item["metadata"]["path"], item["metadata"].get("presentation_role"), item["metadata"].get("deliverable_slot"))
        for item in artifacts
    ]
    assert ("场站电压幅值.json", "primary", "voltage_ranking") in summary
    assert ("线路有功峰谷差.json", "primary", "power_ranking") in summary
    assert ("场站电压幅值_old.json", "support", None) in summary
    assert not any(path == "scratch.py" for path, _, _ in summary)

    # Multi-slot verification passes with two distinct verified digests, rejects duplicate digest padding.
    completed_items = [
        {
            "source_status": "completed",
            "presentation_role": item["metadata"].get("presentation_role"),
            "deliverable_slot": item["metadata"].get("deliverable_slot"),
            "sha256": item["metadata"]["sha256"],
            "size_bytes": item["metadata"]["size_bytes"],
        }
        for item in artifacts
        if item["metadata"].get("presentation_role") == "primary"
    ]
    settlement, info = verify_multi_slot_delivery(2, completed_items)
    assert settlement == "completed"
    assert info["verified_slots"] == ["power_ranking", "voltage_ranking"]
    assert info["distinct_digests"] is True

    dup_items = [completed_items[0], {**completed_items[0], "deliverable_slot": "power_ranking"}]
    dup_settlement, _ = verify_multi_slot_delivery(2, dup_items)
    assert dup_settlement == "limited"

    # Cross-turn lineage keeps both slots independently current (PD5).
    lineage_entries = attach_product_lineage(
        [
            {
                "ref": {"origin": "native_file", "product_id": "p_volt", "work_id": "w_s1", "event_seq": 10},
                "title": "场站电压幅值.json",
                "source_status": "completed",
                "source": {"file_name": "场站电压幅值.json", "presentation_role": "primary", "deliverable_slot": "voltage_ranking"},
            },
            {
                "ref": {"origin": "native_file", "product_id": "p_power", "work_id": "w_s1", "event_seq": 11},
                "title": "线路有功峰谷差.json",
                "source_status": "completed",
                "source": {"file_name": "线路有功峰谷差.json", "presentation_role": "primary", "deliverable_slot": "power_ranking"},
            },
        ]
    )
    assert all(entry["lineage"]["is_current"] is True for entry in lineage_entries)
    assert lineage_entries[0]["lineage"]["logical_key"] != lineage_entries[1]["lineage"]["logical_key"]

    # S1 counterexample 1: stale revision / wrong digest blocked by verified Lean input binding.
    corrected_sha = "e90124575f275aa63d0b6b7727ea95aca97fdab99ed06ac60aadb251d218f3fd"
    stale_sha = "0" * 64
    assert verify_input_binding(expected_version=2, actual_version=2, expected_sha256=corrected_sha, actual_sha256=corrected_sha)
    assert not verify_input_binding(expected_version=2, actual_version=1, expected_sha256=corrected_sha, actual_sha256=corrected_sha)
    assert not verify_input_binding(expected_version=2, actual_version=2, expected_sha256=corrected_sha, actual_sha256=stale_sha)
