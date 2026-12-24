"""Isolated read-only measurement replay adapter for offline blind evaluation.

Serves bounded measurement queries strictly from an explicit JSONL snapshot
directory. Never exposes local paths, reference directories, or evaluator
rules, and never fabricates zeros for missing or unverified windows.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from capstone_agent.data_gateway_mcp import measurement_source_error
from capstone_agent.requirement_delivery_policy import (
    admit_source_binding,
    evaluate_observation_state,
)

BJ_TZ = timezone(timedelta(hours=8))


def _to_bj_minute(ts: str) -> str:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(BJ_TZ)
    return dt.strftime("%Y-%m-%d %H:%M")


def _infer_step_minutes(record: dict[str, Any]) -> int | None:
    pts = record.get("points")
    if isinstance(pts, list) and len(pts) >= 2:
        t0 = datetime.fromisoformat(pts[0][0].replace("Z", "+00:00"))
        t1 = datetime.fromisoformat(pts[1][0].replace("Z", "+00:00"))
        delta = int(round((t1 - t0).total_seconds() / 60.0))
        if delta > 0:
            return delta
    if record.get("count") == 60:
        return 1
    if record.get("count") in (16, 96):
        return 15
    return None


class OfflineMeasurementReplayAdapter:
    """Strict read-only replay adapter over a directory of measurement JSONL snapshots."""

    def __init__(self, measurements_dir: Path | str, *, declared_tables: set[str] | None = None):
        root = Path(measurements_dir)
        if not root.is_dir():
            raise ValueError("measurements_dir must be an existing directory")
        self._tables = {t.strip().casefold() for t in (declared_tables or set()) if isinstance(t, str) and t.strip()}
        self._object_ids: set[str] = set()
        self._source_index: dict[tuple[str, str, str], set[str]] = {}
        self._series_by_key: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
        self._jobs: dict[str, list[dict[str, Any]]] = {}
        self._verified_series_count = 0
        self._verified_point_count = 0

        for path in sorted(root.glob("*.jsonl")):
            for raw_line in path.read_bytes().splitlines():
                if not raw_line.strip():
                    continue
                rec = json.loads(raw_line)
                if not isinstance(rec, dict):
                    continue
                obj = rec.get("object")
                metric = rec.get("metric")
                day = rec.get("day")
                if isinstance(obj, str) and obj.strip():
                    self._object_ids.add(obj.strip().casefold())
                if isinstance(obj, str) and isinstance(metric, str) and isinstance(day, str):
                    if isinstance(rec.get("sources"), list):
                        bucket = self._source_index.setdefault((obj, metric, day), set())
                        for src in rec["sources"]:
                            if isinstance(src, str) and src.strip():
                                bucket.add(src.strip())
                    src = rec.get("src")
                    status = rec.get("status")
                    if isinstance(src, str) and isinstance(status, str):
                        self._source_index.setdefault((obj, metric, day), set()).add(src)
                        self._series_by_key.setdefault((obj, metric, src, day), []).append(rec)
                        if isinstance(rec.get("job"), str) and rec["job"]:
                            self._jobs.setdefault(rec["job"], []).append(rec)
                        if status == "verified_numeric_grid" and isinstance(rec.get("points"), list):
                            self._verified_series_count += 1
                            self._verified_point_count += len(rec["points"])

    @property
    def summary(self) -> dict[str, int]:
        return {
            "declared_keys": len(self._source_index),
            "series_groups": len(self._series_by_key),
            "jobs": len(self._jobs),
            "verified_series": self._verified_series_count,
            "verified_points": self._verified_point_count,
        }

    def list_sources(self, object_id: str, metric_id: str, day: str) -> dict[str, Any]:
        key = (object_id, metric_id, day)
        if key not in self._source_index:
            return {
                "status": "not_covered_in_snapshot",
                "message": "样本未覆盖该对象、指标或日期的目录记录。",
                "sources": [],
            }
        sources = sorted(self._source_index[key])
        return {
            "status": "ok",
            "object_id": object_id,
            "metric_id": metric_id,
            "day": day,
            "sources": sources,
            "key_count": len(sources),
        }

    def _project_record(
        self,
        record: dict[str, Any],
        *,
        start_bj: str | None = None,
        end_bj: str | None = None,
    ) -> dict[str, Any]:
        status = record.get("status")
        if status == "verified_numeric_grid":
            step = _infer_step_minutes(record)
            points = []
            for ts, val, quality in record.get("points", []):
                bj = _to_bj_minute(ts)
                if start_bj is not None and bj < start_bj:
                    continue
                if end_bj is not None and bj >= end_bj:
                    continue
                points.append({
                    "timestamp_bj": bj,
                    "value": float(val),
                    "quality": quality,
                })
            return {
                "status": "ok",
                "observation_state": "verified_points",
                "numeric_claim_verdict": evaluate_observation_state("verified_points"),
                "object_id": record["object"],
                "metric_id": record["metric"],
                "data_source_id": record["src"],
                "day": record["day"],
                "job_id": record.get("job"),
                "unit": record.get("unit"),
                "step_minutes": step,
                "count": len(points),
                "points": points,
            }
        if status == "not_available_yet":
            return {
                "status": "pending",
                "observation_state": "pending",
                "numeric_claim_verdict": evaluate_observation_state("pending"),
                "object_id": record["object"],
                "metric_id": record["metric"],
                "data_source_id": record["src"],
                "day": record["day"],
                "job_id": record.get("job"),
                "points": [],
                "message": "原任务尚未返回结果，请按 job_id 查回原任务，禁止补零。",
            }
        if status == "empty_unverified":
            return {
                "status": "empty_unverified",
                "observation_state": "empty_set",
                "numeric_claim_verdict": evaluate_observation_state("empty_set"),
                "object_id": record["object"],
                "metric_id": record["metric"],
                "data_source_id": record["src"],
                "day": record["day"],
                "job_id": record.get("job"),
                "points": [],
                "message": "该时间窗未核实到量测点（empty_unverified），禁止写成实测零。",
            }
        return {
            "status": "unavailable",
            "observation_state": "unavailable",
            "numeric_claim_verdict": evaluate_observation_state("unavailable"),
            "points": [],
            "message": "样本未覆盖或状态不可用。",
        }

    def query_series(
        self,
        *,
        object_id: str,
        metric_id: str,
        data_source_id: str,
        day: str,
        step_minutes: int | None = None,
        start_bj: str | None = None,
        end_bj: str | None = None,
    ) -> dict[str, Any]:
        # Enforce the exact same source-binding guard as production data_gateway_mcp.
        err = measurement_source_error(
            {"object_id": object_id, "metric_id": metric_id, "data_source_id": data_source_id},
            self._tables,
            self._object_ids,
        )
        if err is not None:
            rule = err["rule"]
            kind = "object_table" if rule == "object_table_is_not_measurement_source" else "object_id"
            assert admit_source_binding(kind) == "reject"
            return {
                "status": "rejected",
                "error_code": rule,
                "points": [],
                "message": "参数被拒：data_source_id 误用了对象表名或对象编号，未执行查询。",
            }

        records = self._series_by_key.get((object_id, metric_id, data_source_id, day))
        if not records:
            return {
                "status": "not_covered_in_snapshot",
                "observation_state": "unavailable",
                "numeric_claim_verdict": evaluate_observation_state("unavailable"),
                "points": [],
                "message": "样本未覆盖该对象、指标、数据源与日期组合。",
            }

        if step_minutes is not None:
            matched = [r for r in records if _infer_step_minutes(r) == step_minutes]
            if not matched:
                return {
                    "status": "not_covered_in_snapshot",
                    "observation_state": "unavailable",
                    "numeric_claim_verdict": evaluate_observation_state("unavailable"),
                    "points": [],
                    "message": f"样本未覆盖步长 {step_minutes} 分钟的序列。",
                }
            records = matched

        # Prefer verified_numeric_grid over an earlier pending record for the same key.
        ordered = sorted(
            records,
            key=lambda r: 0 if r.get("status") == "verified_numeric_grid" else (1 if r.get("status") == "empty_unverified" else 2),
        )
        return self._project_record(ordered[0], start_bj=start_bj, end_bj=end_bj)

    def read_job(self, job_id: str, *, include_pending: bool = False) -> dict[str, Any]:
        records = self._jobs.get(job_id)
        if not records:
            return {
                "status": "not_covered_in_snapshot",
                "points": [],
                "message": "样本未覆盖该任务编号。",
            }
        verified = [r for r in records if r.get("status") == "verified_numeric_grid"]
        if verified and not include_pending:
            return self._project_record(verified[0])
        return self._project_record(records[0])
