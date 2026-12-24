"""Generic numerical & RequirementDelivery evaluator for offline blind tests."""
from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

from capstone_agent.requirement_delivery_policy import evaluate_requirement_set


PointKey = tuple[str, str, str, int, str]  # (object_id, metric_id, data_source_id, step_minutes, bj_minute)


def compare_numeric_points(
    expected_points: Mapping[PointKey, float],
    actual_points: Mapping[PointKey, float],
    *,
    abs_tol: float = 1e-6,
) -> dict[str, Any]:
    """Compare candidate numeric series against held-out truth preserving exact sign."""
    expected_keys = set(expected_points)
    actual_keys = set(actual_points)
    missing = sorted(expected_keys - actual_keys)
    extra = sorted(actual_keys - expected_keys)
    matched = 0
    mismatched: list[dict[str, Any]] = []
    sign_flipped = 0

    for key in sorted(expected_keys & actual_keys):
        exp = float(expected_points[key])
        act = float(actual_points[key])
        if math.isfinite(exp) and math.isfinite(act) and abs(exp - act) <= abs_tol:
            matched += 1
        else:
            if (exp < 0 < act) or (act < 0 < exp):
                sign_flipped += 1
            mismatched.append({
                "key": key,
                "expected": exp,
                "actual": act,
                "delta": act - exp,
            })

    total = len(expected_keys)
    passed = (matched == total) and not missing and not mismatched
    return {
        "passed": passed,
        "total_expected": total,
        "matched": matched,
        "missing_count": len(missing),
        "extra_count": len(extra),
        "mismatch_count": len(mismatched),
        "sign_flipped_count": sign_flipped,
        "sample_missing": missing[:10],
        "sample_mismatched": mismatched[:10],
    }


def evaluate_blind_submission(
    *,
    required_items: list[str] | tuple[str, ...],
    receipts_by_item: Mapping[str, Mapping[str, Any]],
    current_revision: int,
    expected_points: Mapping[PointKey, float],
    actual_points: Mapping[PointKey, float],
    abs_tol: float = 1e-6,
) -> dict[str, Any]:
    """Jointly score formal delivery receipts (Lean policy) and numeric accuracy."""
    delivery = evaluate_requirement_set(
        required_items,
        receipts_by_item,
        current_revision=current_revision,
    )
    numeric = compare_numeric_points(expected_points, actual_points, abs_tol=abs_tol)
    causality_all = all(
        item["causality_verified"] is True for item in delivery["items"].values()
    ) and bool(delivery["items"])
    return {
        "delivery_passed": delivery["overall"] == "all_delivered",
        "numeric_passed": numeric["passed"],
        "causality_verified": causality_all,
        "autonomous_passed": delivery["overall"] == "all_delivered" and numeric["passed"],
        "delivery": delivery,
        "numeric": numeric,
    }
