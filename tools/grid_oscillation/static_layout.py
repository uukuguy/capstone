"""Fixed-camera time-independent station label layout engine.

Ranks visible stations strictly by static topology degree (unique neighbors) and
full-horizon peak response, protects disturbance source and selected station, and
guarantees zero label position changes across all animation frames under a fixed camera.
"""
from __future__ import annotations

from typing import Any

from tools.grid_oscillation.oscillation_policy_generated import admit_fixed_camera_labels


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def compute_fixed_camera_labels(
    projected_points: dict[str, tuple[float, float]],
    sim_result: dict[str, Any],
    *,
    viewport: tuple[int, int] = (1380, 850),
    selected_station_id: str | None = None,
    ranking_mode: str = "static_topology_full_horizon",
    fixed_camera: bool = True,
    reserved_boxes: list[tuple[float, float, float, float]] | None = None,
) -> dict[str, Any]:
    """Compute time-independent label placements for a fixed viewport/camera."""
    decision = admit_fixed_camera_labels(fixed_camera, ranking_mode)
    if decision != "admit_fixed_camera":
        raise ValueError(f"Label ranking rejected by Lean policy: {decision} ({ranking_mode})")

    validated = sim_result["validated"]
    neighbors: dict[str, list[str]] = validated["unique_neighbors"]
    stations_out: dict[str, dict[str, Any]] = sim_result["stations"]
    source_id = sim_result.get("source_station_id")
    width, height = viewport

    def rank_key(sid: str) -> tuple[int, int, int, float, str]:
        rec = stations_out.get(sid, {})
        peak = rec.get("peak_abs_freq_hz")
        peak_num = float(peak) if isinstance(peak, (int, float)) else -1.0
        return (
            0 if sid == source_id else 1,
            0 if sid == selected_station_id else 1,
            -len(neighbors.get(sid, ())),
            -peak_num,
            sid,
        )

    placed_boxes: list[tuple[float, float, float, float]] = list(reserved_boxes or ())
    placements: dict[str, dict[str, Any]] = {}
    offsets = [(10, -18), (10, 8), (-88, -18), (-88, 8), (14, -34), (-92, -34)]

    for sid in sorted(projected_points, key=rank_key):
        px, py = projected_points[sid]
        if not (0.0 <= px <= width and 0.0 <= py <= height):
            continue
        name = stations_out.get(sid, {}).get("name", sid)
        box_w = max(56.0, min(140.0, len(name) * 11.0 + 16.0))
        box_h = 20.0
        for dx, dy in offsets:
            x0, y0 = px + dx, py + dy
            x1, y1 = x0 + box_w, y0 + box_h
            if x0 < 4.0 or y0 < 4.0 or x1 > width - 4.0 or y1 > height - 4.0:
                continue
            cand = (x0, y0, x1, y1)
            if not any(_boxes_overlap(cand, existing) for existing in placed_boxes):
                placed_boxes.append(cand)
                placements[sid] = {
                    "station_id": sid,
                    "name": name,
                    "x": round(x0, 2),
                    "y": round(y0, 2),
                    "w": round(box_w, 2),
                    "h": round(box_h, 2),
                    "protected": sid in {source_id, selected_station_id},
                }
                break

    return {
        "policy_decision": decision,
        "ranking_mode": ranking_mode,
        "viewport": [width, height],
        "visible_station_ids": list(placements.keys()),
        "placements": placements,
    }


def frame_label_styles(
    layout: dict[str, Any],
    sim_result: dict[str, Any],
    frame_index: int,
) -> dict[str, dict[str, Any]]:
    """Compute per-frame visual styling without changing visible IDs or label coordinates."""
    stations_out: dict[str, dict[str, Any]] = sim_result["stations"]
    threshold = float(sim_result["parameters"]["arrival_threshold_hz"])
    styles: dict[str, dict[str, Any]] = {}
    for sid, box in layout["placements"].items():
        rec = stations_out.get(sid, {})
        series = rec.get("freq_hz")
        if isinstance(series, list) and 0 <= frame_index < len(series):
            val = abs(float(series[frame_index]))
            brightness = round(min(1.0, 0.35 + val / max(threshold * 4.0, 1e-6)), 3)
            underline = val >= threshold
        else:
            brightness = 0.25
            underline = False
        styles[sid] = {
            "x": box["x"],
            "y": box["y"],
            "brightness": brightness,
            "underline": underline,
        }
    return styles


def verify_zero_layout_drift(
    layout: dict[str, Any],
    sim_result: dict[str, Any],
) -> dict[str, Any]:
    """Verify that visible station IDs and (x, y) coordinates change 0 times across all frames."""
    frame_count = len(sim_result["times_s"])
    baseline_coords = {
        sid: (box["x"], box["y"]) for sid, box in layout["placements"].items()
    }
    changes = 0
    underline_signatures: set[tuple[str, ...]] = set()
    for idx in range(frame_count):
        styles = frame_label_styles(layout, sim_result, idx)
        coords = {sid: (st["x"], st["y"]) for sid, st in styles.items()}
        if coords != baseline_coords:
            changes += 1
        underline_signatures.add(tuple(sorted(sid for sid, st in styles.items() if st["underline"])))
    return {
        "frames_checked": frame_count,
        "visible_label_count": len(baseline_coords),
        "layout_changes": changes,
        "underline_combinations": len(underline_signatures),
        "stable": changes == 0,
    }
