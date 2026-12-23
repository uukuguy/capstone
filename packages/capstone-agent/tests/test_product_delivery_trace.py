"""Tests for PD1-PD6 product delivery trace verification in trace_check.py."""
from __future__ import annotations

from pathlib import Path
import sys

HARNESS_VERIFICATION_DIR = Path(__file__).resolve().parents[3] / "tools" / "harness_verification"
if str(HARNESS_VERIFICATION_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_VERIFICATION_DIR))

from trace_check import check_product_delivery_events  # noqa: E402


def _artifact_event(
    *,
    seq: int,
    attempt_id: str,
    artifact_id: str,
    file_name: str,
    sha256: str,
    source_status: str,
    presentation_role: str | None,
    size_bytes: int = 1024,
    work_id: str = "work_1",
    lineage: dict | None = None,
) -> dict:
    artifact: dict = {
        "schema": "capstone-process-artifact/1",
        "scope": "instruction",
        "thread_id": "thread_1",
        "attempt_id": attempt_id,
        "work_id": work_id,
        "artifact_id": artifact_id,
        "file_name": file_name,
        "source_status": source_status,
        "sha256": sha256,
        "size_bytes": size_bytes,
    }
    if presentation_role is not None:
        artifact["presentation_role"] = presentation_role
    if lineage is not None:
        artifact["lineage"] = lineage
    return {
        "event_seq": seq,
        "event_type": "native_artifact_published",
        "visibility": "public",
        "attempt_id": attempt_id,
        "payload": {"artifact": artifact},
    }


def _completed_event(
    *,
    seq: int,
    attempt_id: str,
    delivery_status: str = "completed",
    reuse_verified_product: dict | None = None,
) -> dict:
    payload: dict = {
        "answer": "Result delivered.",
        "delivery_status": delivery_status,
    }
    if reuse_verified_product is not None:
        payload["reuse_verified_product"] = reuse_verified_product
    return {
        "event_seq": seq,
        "event_type": "attempt_completed",
        "visibility": "public",
        "attempt_id": attempt_id,
        "payload": payload,
    }


def _clean_two_turn_events() -> list[dict]:
    return [
        # Turn 1: running preview (role=None), terminal primary CSV, support long CSV, completed
        _artifact_event(
            seq=1,
            attempt_id="attempt_1",
            artifact_id="art_rank_v1",
            file_name="station_ranking.csv",
            sha256="a" * 64,
            source_status="running",
            presentation_role=None,
            size_bytes=512,
        ),
        _artifact_event(
            seq=2,
            attempt_id="attempt_1",
            artifact_id="art_rank_v1",
            file_name="station_ranking.csv",
            sha256="b" * 64,
            source_status="completed",
            presentation_role="primary",
            size_bytes=3187,
            lineage={
                "logical_key": "work_1:primary:table",
                "version_ordinal": 1,
                "supersedes_product_id": None,
                "is_current": False,
            },
        ),
        _artifact_event(
            seq=3,
            attempt_id="attempt_1",
            artifact_id="art_long_v1",
            file_name="power_long.csv",
            sha256="c" * 64,
            source_status="completed",
            presentation_role="support",
            size_bytes=52_417_266,
            lineage={
                "logical_key": "work_1:support:power_long.csv",
                "version_ordinal": 1,
                "supersedes_product_id": None,
                "is_current": True,
            },
        ),
        _completed_event(seq=4, attempt_id="attempt_1"),
        # Turn 2: terminal primary CSV superseding Turn 1, completed
        _artifact_event(
            seq=5,
            attempt_id="attempt_2",
            artifact_id="art_rank_v2",
            file_name="station_ranking_v2.csv",
            sha256="d" * 64,
            source_status="completed",
            presentation_role="primary",
            size_bytes=3412,
            lineage={
                "logical_key": "work_1:primary:table",
                "version_ordinal": 2,
                "supersedes_product_id": "art_rank_v1",
                "is_current": True,
            },
        ),
        _completed_event(seq=6, attempt_id="attempt_2"),
    ]


def test_clean_two_turn_events_have_zero_violations():
    violations = check_product_delivery_events(
        _clean_two_turn_events(),
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert violations == []


def test_injected_scratch_leak_reports_pd1():
    events = _clean_two_turn_events()
    events.insert(
        1,
        _artifact_event(
            seq=10,
            attempt_id="attempt_1",
            artifact_id="art_script",
            file_name="analyze_peak_valley.py",
            sha256="e" * 64,
            source_status="completed",
            presentation_role=None,
        ),
    )
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD1" and v["event_seq"] == 10 for v in violations)


def test_explicit_reproduction_script_is_allowed_but_tmp_csv_reports_pd1():
    allowed_events = _clean_two_turn_events()
    allowed_events.insert(
        3,
        _artifact_event(
            seq=11,
            attempt_id="attempt_1",
            artifact_id="art_repro",
            file_name="reproduce_ranking.py",
            sha256="1" * 64,
            source_status="completed",
            presentation_role="reproduction",
        ),
    )
    assert (
        check_product_delivery_events(
            allowed_events,
            requires_table_attempts={"attempt_1", "attempt_2"},
        )
        == []
    )

    tmp_leak_events = _clean_two_turn_events()
    tmp_leak_events.insert(
        3,
        _artifact_event(
            seq=12,
            attempt_id="attempt_1",
            artifact_id="art_tmp",
            file_name="_tmp_agg.csv",
            sha256="2" * 64,
            source_status="completed",
            presentation_role="support",
        ),
    )
    violations = check_product_delivery_events(
        tmp_leak_events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD1" and v["event_seq"] == 12 for v in violations)


def test_injected_multi_primary_reports_pd2():
    events = _clean_two_turn_events()
    events[2] = _artifact_event(
        seq=3,
        attempt_id="attempt_1",
        artifact_id="art_long_v1",
        file_name="power_long.csv",
        sha256="c" * 64,
        source_status="completed",
        presentation_role="primary",
        size_bytes=52_417_266,
    )
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD2" and v["event_seq"] == 3 for v in violations)


def test_injected_premature_primary_reports_pd3():
    events = _clean_two_turn_events()
    events[0] = _artifact_event(
        seq=1,
        attempt_id="attempt_1",
        artifact_id="art_rank_v1",
        file_name="station_ranking.csv",
        sha256="a" * 64,
        source_status="running",
        presentation_role="primary",
        size_bytes=512,
    )
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD3" and v["event_seq"] == 1 for v in violations)


def test_injected_duplicate_seal_reports_pd4():
    events = _clean_two_turn_events()
    duplicate = _artifact_event(
        seq=20,
        attempt_id="attempt_1",
        artifact_id="art_rank_v1",
        file_name="station_ranking.csv",
        sha256="b" * 64,
        source_status="completed",
        presentation_role="primary",
        size_bytes=3187,
    )
    events.insert(2, duplicate)
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert [v["rule"] for v in violations] == ["PD4"]
    assert violations[0]["event_seq"] == 20


def test_injected_dual_current_reports_pd5():
    events = _clean_two_turn_events()
    events[1]["payload"]["artifact"]["lineage"]["is_current"] = True
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD5" and v["event_seq"] == 5 for v in violations)


def test_injected_missing_table_complete_reports_pd6():
    events = [
        _completed_event(seq=1, attempt_id="attempt_1", delivery_status="completed"),
    ]
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 1 for v in violations)


def test_unverified_reuse_reports_pd6_and_verified_reuse_passes():
    unverified_events = [
        _artifact_event(
            seq=1,
            attempt_id="attempt_1",
            artifact_id="art_rank_v1",
            file_name="station_ranking.csv",
            sha256="b" * 64,
            source_status="completed",
            presentation_role="primary",
            size_bytes=3187,
        ),
        _completed_event(seq=2, attempt_id="attempt_1"),
        _completed_event(
            seq=3,
            attempt_id="attempt_2",
            delivery_status="completed",
            reuse_verified_product={"product_id": "art_rank_v1", "verified": False},
        ),
    ]
    violations = check_product_delivery_events(
        unverified_events,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 3 for v in violations)

    verified_events = list(unverified_events[:2]) + [
        _completed_event(
            seq=3,
            attempt_id="attempt_2",
            delivery_status="completed",
            reuse_verified_product={"product_id": "art_rank_v1", "verified": True},
        )
    ]
    assert (
        check_product_delivery_events(
            verified_events,
            requires_table_attempts={"attempt_1", "attempt_2"},
        )
        == []
    )


def test_reuse_omitted_or_none_verified_reports_pd6():
    base = [
        _artifact_event(
            seq=1,
            attempt_id="attempt_1",
            artifact_id="art_rank_v1",
            file_name="station_ranking.csv",
            sha256="b" * 64,
            source_status="completed",
            presentation_role="primary",
            size_bytes=3187,
        ),
        _completed_event(seq=2, attempt_id="attempt_1"),
    ]
    for reuse_payload in (
        {"product_id": "art_rank_v1"},
        {"product_id": "art_rank_v1", "verified": None},
        {"product_id": "art_rank_v1", "verified": 1},
        {"product_id": "   ", "verified": True},
    ):
        events = list(base) + [
            _completed_event(
                seq=3,
                attempt_id="attempt_2",
                delivery_status="completed",
                reuse_verified_product=reuse_payload,
            )
        ]
        violations = check_product_delivery_events(
            events,
            requires_table_attempts={"attempt_1", "attempt_2"},
        )
        assert any(v["rule"] == "PD6" and v["event_seq"] == 3 for v in violations), reuse_payload

    for bad_ref in (
        {"product_id": "art_rank_v1", "verified": None},
        {"product_id": "art_rank_v1", "verified": 0},
        {"product_id": "art_rank_v1", "verified": "true"},
        {"product_id": "   "},
    ):
        ev = _completed_event(seq=3, attempt_id="attempt_2", delivery_status="completed")
        ev["payload"]["verified_prior_reuse_refs"] = [bad_ref]
        violations = check_product_delivery_events(
            list(base) + [ev],
            requires_table_attempts={"attempt_1", "attempt_2"},
        )
        assert any(v["rule"] == "PD6" and v["event_seq"] == 3 for v in violations), bad_ref


def test_reuse_without_prior_verified_table_reports_pd6():
    events = [
        _completed_event(
            seq=1,
            attempt_id="attempt_1",
            delivery_status="completed",
            reuse_verified_product={"product_id": "art_rank_v1", "verified": True},
        ),
    ]
    violations = check_product_delivery_events(
        events,
        requires_table_attempts={"attempt_1"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 1 for v in violations)


def test_reuse_with_mismatched_artifact_id_reports_pd6_and_matched_passes():
    base = [
        _artifact_event(
            seq=1,
            attempt_id="attempt_1",
            artifact_id="art_rank_v1",
            file_name="station_ranking.csv",
            sha256="b" * 64,
            source_status="completed",
            presentation_role="primary",
            size_bytes=3187,
        ),
        _completed_event(seq=2, attempt_id="attempt_1"),
    ]
    mismatched = list(base) + [
        _completed_event(
            seq=3,
            attempt_id="attempt_2",
            delivery_status="completed",
            reuse_verified_product={"artifact_id": "art_other_999", "verified": True},
        )
    ]
    violations = check_product_delivery_events(
        mismatched,
        requires_table_attempts={"attempt_1", "attempt_2"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 3 for v in violations)

    matched = list(base) + [
        _completed_event(
            seq=3,
            attempt_id="attempt_2",
            delivery_status="completed",
            reuse_verified_product={"artifact_id": "art_rank_v1", "verified": True},
        )
    ]
    assert (
        check_product_delivery_events(
            matched,
            requires_table_attempts={"attempt_1", "attempt_2"},
        )
        == []
    )


def test_scratch_path_and_hidden_or_pycache_segments_report_pd1():
    ev = _artifact_event(
        seq=10,
        attempt_id="attempt_1",
        artifact_id="art_tmp_path",
        file_name="intermediate.csv",
        sha256="a" * 64,
        source_status="completed",
        presentation_role="support",
    )
    ev["payload"]["artifact"]["path"] = "tmp/intermediate.csv"
    violations = check_product_delivery_events([ev])
    assert any(v["rule"] == "PD1" and v["event_seq"] == 10 for v in violations)

    for rel_path in (
        ".hidden/result.csv",
        "pkg/__pycache__/cache.csv",
        "helper.pyc",
        "helper.pyo",
    ):
        ev_extra = _artifact_event(
            seq=11,
            attempt_id="attempt_1",
            artifact_id="art_extra",
            file_name="result.csv",
            sha256="b" * 64,
            source_status="completed",
            presentation_role="support",
        )
        ev_extra["payload"]["artifact"]["relative_path"] = rel_path
        extra_violations = check_product_delivery_events([ev_extra])
        assert any(v["rule"] == "PD1" and v["event_seq"] == 11 for v in extra_violations), rel_path


def test_missing_size_bytes_and_malformed_sha256_do_not_verify_table():
    missing_size_art = _artifact_event(
        seq=1,
        attempt_id="attempt_1",
        artifact_id="art_no_size",
        file_name="station_ranking.csv",
        sha256="b" * 64,
        source_status="completed",
        presentation_role="primary",
    )
    del missing_size_art["payload"]["artifact"]["size_bytes"]
    violations_size = check_product_delivery_events(
        [missing_size_art, _completed_event(seq=2, attempt_id="attempt_1")],
        requires_table_attempts={"attempt_1"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 2 for v in violations_size)

    for bad_digest in ("", "not-a-hex-digest", "a" * 63, "g" * 64):
        bad_sha_art = _artifact_event(
            seq=1,
            attempt_id="attempt_1",
            artifact_id="art_bad_sha",
            file_name="station_ranking.csv",
            sha256=bad_digest,
            source_status="completed",
            presentation_role="primary",
            size_bytes=2048,
        )
        violations_sha = check_product_delivery_events(
            [bad_sha_art, _completed_event(seq=2, attempt_id="attempt_1")],
            requires_table_attempts={"attempt_1"},
        )
        assert any(v["rule"] == "PD6" and v["event_seq"] == 2 for v in violations_sha), bad_digest


def test_non_dict_admission_work_fulfillment_limited_and_needs_input():
    non_dict_admission = {
        "event_seq": 1,
        "event_type": "attempt_completed",
        "visibility": "public",
        "attempt_id": "attempt_1",
        "payload": {"admission": "not-a-dict"},
    }
    violations = check_product_delivery_events(
        [non_dict_admission],
        requires_table_attempts={"attempt_1"},
    )
    assert any(v["rule"] == "PD6" and v["event_seq"] == 1 for v in violations)

    work_fulfillment_limited = {
        "event_seq": 2,
        "event_type": "attempt_completed",
        "visibility": "public",
        "attempt_id": "attempt_1",
        "payload": {"work_fulfillment": {"outcome": "limited"}},
    }
    assert (
        check_product_delivery_events(
            [work_fulfillment_limited],
            requires_table_attempts={"attempt_1"},
        )
        == []
    )

    needs_input_ev = {
        "event_seq": 3,
        "event_type": "attempt_completed",
        "visibility": "public",
        "attempt_id": "attempt_1",
        "payload": {"delivery_status": "needs_input"},
    }
    assert (
        check_product_delivery_events(
            [needs_input_ev],
            requires_table_attempts={"attempt_1"},
        )
        == []
    )
