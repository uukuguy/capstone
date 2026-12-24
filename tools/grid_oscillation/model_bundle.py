"""Versioned GridModelBundle validation, component discovery, and disturbance source selection.

Strictly separates topology/model admission from dynamic data admission, never
upgrades source readiness claims, distinguishes parallel circuits from unique
neighbor stations, and requires explicit disambiguation for invalid user sources.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import hashlib
import json
import math
from typing import Any

from tools.grid_oscillation.oscillation_policy_generated import (
    allow_upgrade_source_readiness,
    select_disturbance_source,
)


@dataclass(frozen=True)
class StationSpec:
    station_id: str
    name: str
    voltage_kv: float
    lon: float | None = None
    lat: float | None = None
    inertia_m: float = 4.0
    damping_d: float = 0.8
    capacity_mw: float | None = None
    station_type: str = "substation"
    region: str = ""


@dataclass(frozen=True)
class LineSpec:
    line_id: str
    name: str
    from_station_id: str
    to_station_id: str
    voltage_kv: float
    coupling_k: float = 12.0
    length_km: float | None = None
    in_service: bool = True


@dataclass(frozen=True)
class GridModelBundle:
    grid_name: str
    model_revision: str
    source_authority: str
    source_readiness: str
    stations: tuple[StationSpec, ...]
    lines: tuple[LineSpec, ...]
    timezone: str = "Asia/Shanghai"
    snapshot_time: str = ""
    cross_layer_transformers_verified: bool = False
    has_terrain_data: bool = False
    has_historical_measurements: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def content_digest(self) -> str:
        payload = {
            "grid_name": self.grid_name,
            "model_revision": self.model_revision,
            "source_authority": self.source_authority,
            "source_readiness": self.source_readiness,
            "stations": [s.__dict__ for s in self.stations],
            "lines": [l.__dict__ for l in self.lines],
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def validate_grid_bundle(
    bundle: GridModelBundle,
    *,
    target_voltage_kv: float | None = None,
) -> dict[str, Any]:
    """Validate stations/lines, preserve original readiness, and compute connected components."""
    exclusions: list[dict[str, Any]] = []
    valid_stations: dict[str, StationSpec] = {}
    duplicate_station_ids: list[str] = []

    for st in bundle.stations:
        sid = st.station_id.strip()
        if not sid:
            exclusions.append({"kind": "station", "reason": "empty_station_id", "name": st.name})
            continue
        if sid in valid_stations:
            duplicate_station_ids.append(sid)
            exclusions.append({"kind": "station", "id": sid, "reason": "duplicate_station_id"})
            continue
        if target_voltage_kv is not None and abs(st.voltage_kv - target_voltage_kv) > 1e-6:
            exclusions.append({
                "kind": "station",
                "id": sid,
                "reason": "outside_target_voltage_layer",
                "voltage_kv": st.voltage_kv,
            })
            continue
        if st.lon is not None and (not math.isfinite(st.lon) or not (-180.0 <= st.lon <= 180.0)):
            exclusions.append({"kind": "station", "id": sid, "reason": "invalid_longitude"})
            continue
        if st.lat is not None and (not math.isfinite(st.lat) or not (-90.0 <= st.lat <= 90.0)):
            exclusions.append({"kind": "station", "id": sid, "reason": "invalid_latitude"})
            continue
        valid_stations[sid] = st

    valid_lines: list[LineSpec] = []
    seen_line_ids: set[str] = set()
    unique_neighbors: dict[str, set[str]] = {sid: set() for sid in valid_stations}
    parallel_circuit_counts: dict[str, int] = {sid: 0 for sid in valid_stations}
    pair_circuit_counts: dict[tuple[str, str], int] = {}

    for line in bundle.lines:
        if not line.in_service:
            exclusions.append({"kind": "line", "id": line.line_id, "reason": "out_of_service"})
            continue
        if line.line_id in seen_line_ids:
            exclusions.append({"kind": "line", "id": line.line_id, "reason": "duplicate_line_id"})
            continue
        seen_line_ids.add(line.line_id)
        if target_voltage_kv is not None and abs(line.voltage_kv - target_voltage_kv) > 1e-6:
            exclusions.append({
                "kind": "line",
                "id": line.line_id,
                "reason": "outside_target_voltage_layer",
                "voltage_kv": line.voltage_kv,
            })
            continue
        u, v = line.from_station_id.strip(), line.to_station_id.strip()
        if u not in valid_stations or v not in valid_stations:
            exclusions.append({
                "kind": "line",
                "id": line.line_id,
                "reason": "unmapped_endpoint",
                "from_station_id": u,
                "to_station_id": v,
            })
            continue
        if u == v:
            exclusions.append({"kind": "line", "id": line.line_id, "reason": "same_station_loop"})
            continue
        if (
            not bundle.cross_layer_transformers_verified
            and abs(valid_stations[u].voltage_kv - valid_stations[v].voltage_kv) > 1e-6
        ):
            exclusions.append({
                "kind": "line",
                "id": line.line_id,
                "reason": "unverified_cross_layer_link",
            })
            continue
        if not math.isfinite(line.coupling_k) or line.coupling_k <= 0.0:
            exclusions.append({"kind": "line", "id": line.line_id, "reason": "invalid_coupling"})
            continue
        valid_lines.append(line)
        unique_neighbors[u].add(v)
        unique_neighbors[v].add(u)
        parallel_circuit_counts[u] += 1
        parallel_circuit_counts[v] += 1
        edge_key = (u, v) if u < v else (v, u)
        pair_circuit_counts[edge_key] = pair_circuit_counts.get(edge_key, 0) + 1

    # Connected components sorted by descending size, then smallest station ID
    visited: set[str] = set()
    components: list[list[str]] = []
    for sid in sorted(valid_stations):
        if sid in visited:
            continue
        comp: list[str] = []
        queue = deque([sid])
        visited.add(sid)
        while queue:
            cur = queue.popleft()
            comp.append(cur)
            for nxt in sorted(unique_neighbors[cur]):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        components.append(sorted(comp))
    components.sort(key=lambda c: (-len(c), c[0]))

    station_to_component: dict[str, int] = {}
    for idx, comp in enumerate(components):
        for sid in comp:
            station_to_component[sid] = idx

    has_geo = all(st.lon is not None and st.lat is not None for st in valid_stations.values())
    return {
        "grid_name": bundle.grid_name,
        "model_revision": bundle.model_revision,
        "content_digest": bundle.content_digest(),
        "source_authority": bundle.source_authority,
        "source_readiness_preserved": bundle.source_readiness,
        "source_readiness_upgraded": allow_upgrade_source_readiness("synthetic_demo"),
        "target_voltage_kv": target_voltage_kv,
        "geometry_mode": "geographic_schematic" if has_geo else "non_geographic_layout",
        "valid_stations": valid_stations,
        "valid_lines": valid_lines,
        "unique_neighbors": {k: sorted(v) for k, v in unique_neighbors.items()},
        "parallel_circuit_counts": parallel_circuit_counts,
        "pair_circuit_counts": pair_circuit_counts,
        "components": components,
        "station_to_component": station_to_component,
        "largest_component": components[0] if components else [],
        "exclusions": exclusions,
        "duplicate_station_ids": duplicate_station_ids,
        "summary": {
            "valid_station_count": len(valid_stations),
            "valid_line_count": len(valid_lines),
            "component_count": len(components),
            "largest_component_size": len(components[0]) if components else 0,
            "excluded_count": len(exclusions),
        },
    }


def _shortest_path_metrics(
    source_id: str,
    neighbors: dict[str, list[str]],
    component: list[str],
) -> tuple[int, float]:
    dist: dict[str, int] = {source_id: 0}
    queue = deque([source_id])
    while queue:
        cur = queue.popleft()
        for nxt in neighbors.get(cur, ()):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                queue.append(nxt)
    reached = len(dist)
    avg_hops = (sum(dist.values()) / max(1, reached - 1)) if reached > 1 else 0.0
    return reached, round(avg_hops, 4)


def rank_candidate_sources(validated: dict[str, Any]) -> list[dict[str, Any]]:
    """Rank explainable demonstration stations using unique neighbors, reachability, and centrality."""
    valid_stations: dict[str, StationSpec] = validated["valid_stations"]
    neighbors: dict[str, list[str]] = validated["unique_neighbors"]
    parallel_counts: dict[str, int] = validated["parallel_circuit_counts"]
    largest = set(validated["largest_component"])
    total_valid = max(1, len(valid_stations))

    candidates: list[dict[str, Any]] = []
    for sid in sorted(largest):
        st = valid_stations[sid]
        reached, avg_hops = _shortest_path_metrics(sid, neighbors, validated["largest_component"])
        unique_deg = len(neighbors[sid])
        candidates.append({
            "station_id": sid,
            "name": st.name,
            "station_type": st.station_type,
            "unique_neighbor_count": unique_deg,
            "parallel_circuit_count": parallel_counts[sid],
            "reachable_stations": reached,
            "reachable_ratio": round(reached / total_valid, 4),
            "avg_hop_distance": avg_hops,
            "capacity_mw": st.capacity_mw if st.capacity_mw is not None else "unknown",
            "role_note": "candidate_demonstration_source_not_verified_incident_source",
        })
    candidates.sort(
        key=lambda item: (
            -item["reachable_stations"],
            -item["unique_neighbor_count"],
            item["avg_hop_distance"],
            item["station_id"],
        )
    )
    return candidates


def resolve_disturbance_source(
    validated: dict[str, Any],
    *,
    requested_source: str | None = None,
) -> dict[str, Any]:
    """Resolve user-specified or recommended disturbance source under Lean policy.

    Explicitly specified sources take strict priority; missing, ambiguous, or
    disconnected specified sources block for disambiguation and never silently substitute.
    """
    valid_stations: dict[str, StationSpec] = validated["valid_stations"]
    largest = set(validated["largest_component"])
    candidates = rank_candidate_sources(validated)

    if requested_source is not None and requested_source.strip():
        needle = requested_source.strip()
        exact_id = [sid for sid in valid_stations if sid == needle]
        exact_name = [sid for sid, st in valid_stations.items() if st.name == needle]
        matches = exact_id if exact_id else exact_name
        if not matches:
            verdict = select_disturbance_source("specified_missing")
            return {
                "verdict": verdict,
                "status": "specified_missing",
                "selected_station_id": None,
                "candidates": candidates[:5],
                "reason": f"指定的扰动源 '{needle}' 不在当前已核验网架中，需消歧确认，禁止静默替换。",
            }
        if len(matches) > 1:
            verdict = select_disturbance_source("specified_ambiguous")
            return {
                "verdict": verdict,
                "status": "specified_ambiguous",
                "selected_station_id": None,
                "ambiguous_matches": sorted(matches),
                "candidates": candidates[:5],
                "reason": f"指定的扰动源 '{needle}' 存在多个重名厂站 {sorted(matches)}，需消歧确认，禁止静默替换。",
            }
        chosen = matches[0]
        if chosen not in largest and len(validated["components"]) > 1:
            verdict = select_disturbance_source("specified_disconnected")
            return {
                "verdict": verdict,
                "status": "specified_disconnected",
                "selected_station_id": None,
                "matched_station_id": chosen,
                "candidates": candidates[:5],
                "reason": f"指定的扰动源 '{chosen}' 不在主连通分量中，需用户确认目标分量，禁止静默替换。",
            }
        verdict = select_disturbance_source("specified_valid")
        return {
            "verdict": verdict,
            "status": "specified_valid",
            "selected_station_id": chosen,
            "candidates": candidates[:5],
            "reason": f"使用用户显式指定的厂站 '{chosen}'。",
        }

    if not candidates:
        verdict = select_disturbance_source("no_candidate")
        return {
            "verdict": verdict,
            "status": "no_candidate",
            "selected_station_id": None,
            "candidates": [],
            "reason": "当前网架无可计算的连通厂站。",
        }
    verdict = select_disturbance_source("auto_recommended")
    return {
        "verdict": verdict,
        "status": "auto_recommended",
        "selected_station_id": candidates[0]["station_id"],
        "candidates": candidates[:5],
        "reason": "用户未指定扰动源，按连通可达率与独立邻站数推荐可解释演示站（非事故归因结论）。",
    }
