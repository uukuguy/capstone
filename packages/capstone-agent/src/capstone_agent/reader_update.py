"""Publish selected intent, state-view step progress, and host receipts without exposing raw tool data."""
from __future__ import annotations

import hashlib
import json
import re
import threading

from .ste_vocabulary import format_ste_outcome, normalize_ste_phrase

SCHEMA = "capstone-reader-update/1"
STEP_SNAPSHOT_SCHEMA = "capstone-work-step-snapshot/1"
_ACTIONS = {
    "check": ("我会核对{}。", "I’ll check {}."),
    "compare": ("我会核对{}是否指同一项，再决定能否合并。", "I’ll check whether {} refer to the same thing."),
    "definition": ("我会查清{}的定义。", "I’ll check how {} is defined."),
    "scope": ("我会核对{}适用的范围。", "I’ll check which scope applies to {}."),
    "coverage": ("我会检查现有资料能否覆盖{}。", "I’ll check whether the available sources cover {}."),
    "unit": ("我会核对{}的单位。", "I’ll check the units for {}."),
}
_FIELDS = {"schema", "id", "task_id", "attempt_id", "revision", "sequence", "through", "kind", "instruction_id"}
_STEP_PHASES = frozenset({"active", "done", "limited"})
_WAKE_REASONS = frozenset({"instruction", "results", "capability", "repair", "correction", "reuse"})
_OUTCOME_INT_KEYS = frozenset({"ok", "partial", "failed", "items", "points", "contracts", "verified", "non_converged"})
_OUTCOME_BOOL_KEYS = frozenset({"aligned", "reused"})


def _id(body):
    data = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    return "update-" + hashlib.sha256(data).hexdigest()[:24]


def _intent(value, source):
    if not isinstance(value, dict) or set(value) != {"action", "terms"}:
        return False
    action, terms = value["action"], value["terms"]
    # Quoted spans are from this instruction. Never quote an artifact, a
    # previous instruction, the decision note or process stream as user text.
    return (isinstance(action, str) and action in _ACTIONS
            and isinstance(terms, list) and len(terms) == (2 if action == "compare" else 1)
            and all(isinstance(t, str) and 1 <= len(t) <= 56 and t.strip() == t
                    and t.isprintable() and not re.search(r'[<>{}@"“”「」\x60]|://', t)
                    and any(c.isalnum() for c in t) and t in source for t in terms)
            and len(set(terms)) == len(terms))


def _label(value):
    return (isinstance(value, str) and 1 <= len(value) <= 64 and value.strip() == value
            and value.isprintable() and not re.search(r'[<>{}@"“”「」\x60\r\n\u202a-\u202e\u2066-\u2069]|://', value)
            and any(c.isalnum() for c in value))


def clean_label(raw, *, shared_prefixes=(), zh: bool = True):
    """Extract a bounded, safe, ASD-STE100-normalized single-clause label."""
    return normalize_ste_phrase(raw, shared_prefixes=shared_prefixes, zh=zh, max_len=48)


_PRIOR_EXP_KINDS = frozenset({"recipe", "card", "quirk"})
_PRIOR_ATLAS_KINDS = frozenset({"object", "metric", "object_type", "relation"})
_PRIOR_COUNT_KEYS = frozenset({"recipes", "cards", "quirks", "atlas"})


def _safe_prior_str(value, max_len: int) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= max_len and value.strip() == value
            and value.isprintable() and not re.search(r'[<>{\}\r\n\u202a-\u202e\u2066-\u2069]', value))


def _valid_prior(value) -> bool:
    if not isinstance(value, dict) or not {"counts", "experience", "atlas"} <= value.keys():
        return False
    if value.keys() - {"gateway", "counts", "experience", "atlas"}:
        return False
    if "gateway" in value and not _safe_prior_str(value["gateway"], 64):
        return False
    counts = value["counts"]
    if not isinstance(counts, dict) or set(counts) != _PRIOR_COUNT_KEYS:
        return False
    if any(type(counts[k]) is not int or not 0 <= counts[k] <= 100 for k in _PRIOR_COUNT_KEYS):
        return False
    if sum(counts.values()) < 1:
        return False
    exp = value["experience"]
    atlas = value["atlas"]
    if not isinstance(exp, list) or len(exp) > 6 or not isinstance(atlas, list) or len(atlas) > 8:
        return False
    if not exp and not atlas:
        return False
    for item in exp:
        if not isinstance(item, dict) or not {"kind", "title", "detail"} <= item.keys():
            return False
        if item.keys() - {"kind", "title", "detail", "status", "hit_count"}:
            return False
        if (item["kind"] not in _PRIOR_EXP_KINDS or not _safe_prior_str(item["title"], 80)
                or not _safe_prior_str(item["detail"], 180)):
            return False
        if "status" in item and item["status"] not in {"active", "stale"}:
            return False
        if "hit_count" in item and (type(item["hit_count"]) is not int or not 1 <= item["hit_count"] <= 100000):
            return False
    for item in atlas:
        if not isinstance(item, dict) or set(item) != {"kind", "title", "detail"}:
            return False
        if (item["kind"] not in _PRIOR_ATLAS_KINDS or not _safe_prior_str(item["title"], 80)
                or not _safe_prior_str(item["detail"], 180)):
            return False
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()) <= 4096


def _valid_outcome(value):
    if not isinstance(value, dict) or not value or value.keys() - (_OUTCOME_INT_KEYS | _OUTCOME_BOOL_KEYS):
        return False
    for key, item in value.items():
        if key in _OUTCOME_BOOL_KEYS:
            if type(item) is not bool:
                return False
        elif type(item) is not int or not 0 <= item <= 10000000:
            return False
    return True


def checked_step_snapshot(value, *, task, attempt):
    """Validate diagnostic per-step state snapshot for future execution-state graph views."""
    if not isinstance(value, dict):
        return None
    allowed = {
        "schema", "task_id", "attempt_id", "revision", "step", "phase", "wake_reason",
        "action", "depends_on_steps", "node_ids", "operations", "limits",
        "started_at_ms", "settled_at_ms",
    }
    required = {"schema", "task_id", "attempt_id", "revision", "step", "phase", "action"}
    if not required <= value.keys() or value.keys() - allowed:
        return None
    if (value["schema"] != STEP_SNAPSHOT_SCHEMA or value["task_id"] != task or value["attempt_id"] != attempt
            or type(value["revision"]) is not int or not 1 <= value["revision"] < 2**53
            or type(value["step"]) is not int or not 1 <= value["step"] <= 1000
            or value["phase"] not in _STEP_PHASES or not _label(value["action"])):
        return None
    if "wake_reason" in value and value["wake_reason"] not in _WAKE_REASONS:
        return None
    if "depends_on_steps" in value:
        deps = value["depends_on_steps"]
        if not isinstance(deps, list) or len(deps) > 16 or any(type(d) is not int or not 1 <= d < value["step"] for d in deps):
            return None
    if "node_ids" in value:
        nodes = value["node_ids"]
        if not isinstance(nodes, list) or len(nodes) > 32 or any(not isinstance(n, str) or not 1 <= len(n) <= 64 for n in nodes):
            return None
    if "operations" in value:
        ops = value["operations"]
        if not isinstance(ops, list) or len(ops) > 32:
            return None
        for op in ops:
            if not isinstance(op, dict) or op.keys() - {"call_id", "tool", "status", "items", "points", "reused", "duration_ms"}:
                return None
            if not isinstance(op.get("tool"), str) or not 1 <= len(op["tool"]) <= 128:
                return None
            if not isinstance(op.get("status"), str) or op["status"] not in {"ok", "partial", "error", "gap", "running"}:
                return None
    if "limits" in value:
        lims = value["limits"]
        if not isinstance(lims, list) or len(lims) > 16 or any(not isinstance(x, str) or len(x) > 160 for x in lims):
            return None
    for ts_key in ("started_at_ms", "settled_at_ms"):
        if ts_key in value and value[ts_key] is not None:
            if type(value[ts_key]) is not int or not 0 <= value[ts_key] < 2**53:
                return None
    return value


def checked_update(value, *, task, attempt, revision, instruction_id, source):
    """Check the wire contract again at the isolated host and at the worker."""
    if not isinstance(value, dict) or not _FIELDS <= value.keys():
        return None
    kind = value["kind"]
    if (value["schema"] != SCHEMA or value["task_id"] != task or value["attempt_id"] != attempt
            or value["instruction_id"] != instruction_id or not isinstance(source, str)
            or revision is not None and value["revision"] != revision
            or any(type(value[k]) is not int or not 1 <= value[k] < 2**53
                for k in ("revision", "sequence", "through"))):
        return None
    extra = {k: v for k, v in value.items() if k not in _FIELDS}
    if kind == "intent":
        if not _intent(extra, source):
            return None
    elif kind == "step":
        if not {"step", "phase", "action"} <= extra.keys():
            return None
        if extra.keys() - {"step", "phase", "action", "outcome", "wake_reason", "parent_step"}:
            return None
        if type(extra["step"]) is not int or not 1 <= extra["step"] <= 1000:
            return None
        if extra["phase"] not in _STEP_PHASES or not _label(extra["action"]):
            return None
        if "wake_reason" in extra and extra["wake_reason"] not in _WAKE_REASONS:
            return None
        if "parent_step" in extra:
            if type(extra["parent_step"]) is not int or not 1 <= extra["parent_step"] < extra["step"]:
                return None
        if extra["phase"] == "active":
            if "outcome" in extra:
                return None
        elif "outcome" in extra and not _valid_outcome(extra["outcome"]):
            return None
    elif kind == "progress":
        if extra == {"reused": True}:
            pass
        else:
            if not {"count"} <= extra.keys() or extra.keys() - {"count", "label", "items"}:
                return None
            if type(extra["count"]) is not int or not 1 <= extra["count"] <= 1000000:
                return None
            if "label" in extra and not _label(extra["label"]):
                return None
            if "items" in extra and (type(extra["items"]) is not int or not 1 <= extra["items"] <= 10000000):
                return None
    elif kind == "limit":
        if extra and (set(extra) != {"label"} or not _label(extra["label"])):
            return None
    elif kind == "prior":
        if set(extra) != {"prior"} or not _valid_prior(extra["prior"]):
            return None
    elif kind != "applied" or extra or instruction_id == task or value["revision"] <= 1:
        return None
    if value["id"] != _id({k: v for k, v in value.items() if k != "id"}):
        return None
    return value


class ReaderUpdates:
    """A decision never waits for a separate progress request."""

    def __init__(self, task, attempt, source, revision):
        self.task, self.attempt = task, attempt
        self.source, self.instruction_id = source, task
        self.revision, self.sequence = revision, 0
        self.pending = []
        self.seen = set()
        self.received = set()
        self.last_label: str | None = None
        self._progress_count = 0
        self._lock = threading.Lock()

    def _add(self, kind, through, **detail):
        self.sequence += 1
        value = dict(schema=SCHEMA, task_id=self.task, attempt_id=self.attempt,
                     instruction_id=self.instruction_id, revision=self.revision,
                     through=max(1, int(through)), sequence=self.sequence, kind=kind, **detail)
        event = dict(type="reader_update", reader_update=dict(value, id=_id(value)))
        self.pending.append(event)
        return event

    def job_progress(self, completed: int, total: int | None = None, *, point_count: int | None = None,
                     through: int = 1):
        """Build a thread-safe reader progress event for managed background polling."""
        if type(completed) is not int or completed < 0:
            return None
        zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
        if type(total) is int and total > 0:
            label = f"后台取数 {completed}/{total} 分片" if zh else f"Background fetch {completed}/{total} shards"
        else:
            label = f"后台取数 {completed} 分片" if zh else f"Background fetch {completed} shards"
        if not _label(label):
            return None
        with self._lock:
            self._progress_count = min(1000000, max(self._progress_count + 1, 1))
            detail: dict[str, object] = {"count": self._progress_count, "label": label}
            if type(point_count) is int and 1 <= point_count <= 10000000:
                detail["items"] = point_count
            return self._add("progress", max(1, int(through)), **detail)

    def selected(self, intent, selection):
        if (not selection or selection["revision"] != self.revision or not selection["actions"]
                or not _intent(intent, self.source)):
            self.pending.append({"type": "reader_update_omitted"})
            return
        key = (intent["action"], *sorted(intent["terms"]))
        if key not in self.seen:
            self.seen.add(key)
            self._add("intent", selection["through"], action=intent["action"], terms=list(intent["terms"]))

    def applied(self, identity, source, snapshot):
        self.source, self.instruction_id = source, identity
        self.revision = snapshot["revision"]
        self.seen.clear()
        self.received.clear()
        self.last_label = None
        with self._lock:
            self._progress_count = 0
            self._add("applied", snapshot["seq"])

    def prior_loaded(self, prior_hits, *, gateway_label: str | None = None, through: int = 1):
        """Emit one bounded advisory prior-hit summary at attempt start when hits matched."""
        if not isinstance(prior_hits, dict):
            return
        payload = {
            "counts": prior_hits.get("counts"),
            "experience": prior_hits.get("experience"),
            "atlas": prior_hits.get("atlas"),
        }
        if isinstance(gateway_label, str):
            cleaned_gw = re.sub(r'[\r\n\t\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069<>{}]+', ' ', gateway_label).strip()[:64]
            if cleaned_gw:
                payload["gateway"] = cleaned_gw
        if not _valid_prior(payload):
            return
        self._add("prior", through, prior=payload)

    def step_started(self, step, action, through, *, wake_reason="results", parent_step=None):
        zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
        safe_action = clean_label(action, zh=zh) or ("执行当前核查" if zh else "Run current check")
        detail: dict[str, object] = dict(step=step, phase="active", action=safe_action)
        if wake_reason in _WAKE_REASONS:
            detail["wake_reason"] = wake_reason
        if type(parent_step) is int and 1 <= parent_step < step:
            detail["parent_step"] = parent_step
        self._add("step", through, **detail)

    def step_settled(self, step, action, outcome, through, *, limited=False, wake_reason="results", parent_step=None):
        zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
        safe_action = clean_label(action, zh=zh) or ("执行当前核查" if zh else "Run current check")
        clean_outcome = {
            k: v for k, v in (outcome or {}).items()
            if (k in _OUTCOME_BOOL_KEYS and type(v) is bool and v)
            or (k in _OUTCOME_INT_KEYS and type(v) is int and 0 < v <= 10000000)
        }
        detail: dict[str, object] = dict(step=step, phase="limited" if limited else "done", action=safe_action)
        if clean_outcome:
            detail["outcome"] = clean_outcome
        if wake_reason in _WAKE_REASONS:
            detail["wake_reason"] = wake_reason
        if type(parent_step) is int and 1 <= parent_step < step:
            detail["parent_step"] = parent_step
        self._add("step", through, **detail)

    def step_snapshot(self, *, step, phase, action, wake_reason="results", depends_on_steps=(),
                      node_ids=(), operations=(), limits=(), started_at_ms=None, settled_at_ms=None):
        zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
        safe_action = clean_label(action, zh=zh) or ("执行当前核查" if zh else "Run current check")
        payload = {
            "schema": STEP_SNAPSHOT_SCHEMA,
            "task_id": self.task,
            "attempt_id": self.attempt,
            "revision": self.revision,
            "step": step,
            "phase": phase,
            "wake_reason": wake_reason if wake_reason in _WAKE_REASONS else "results",
            "action": safe_action,
            "depends_on_steps": [d for d in depends_on_steps if type(d) is int and 1 <= d < step][:16],
            "node_ids": [str(n)[:64] for n in node_ids if isinstance(n, str) and n][:32],
            "operations": list(operations)[:32],
            "limits": [str(x)[:160] for x in limits if isinstance(x, str) and x][:16],
            "started_at_ms": started_at_ms,
            "settled_at_ms": settled_at_ms,
        }
        self.pending.append({"type": "work_step_snapshot", "work_step_snapshot": payload})

    def observed(self, call_id, status, snapshot, *, label=None, items=None):
        # Count admitted source replies, not files, facts, intermediate model
        # messages, reused results, or a forecast of how many operations remain.
        zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
        safe_label = clean_label(label, zh=zh) if isinstance(label, str) else None
        safe_items = items if type(items) is int and 1 <= items <= 10000000 else None
        if status == "gap":
            limit_key = ("limit", safe_label) if safe_label else "limit"
            if limit_key not in self.seen:
                self.seen.add(limit_key)
                self._add("limit", snapshot()["seq"], **({"label": safe_label} if safe_label else {}))
        if status == "ok" and call_id not in self.received:
            self.received.add(call_id)
            stage_changed = bool(safe_label and self.last_label is not None and safe_label != self.last_label)
            if self.sequence == 0 or stage_changed or len(self.received) % 8 == 0:
                if safe_label:
                    self.last_label = safe_label
                with self._lock:
                    self._progress_count = min(1000000, max(self._progress_count + 1, len(self.received)))
                    self._add(
                        "progress", snapshot()["seq"], count=self._progress_count,
                        **({"label": safe_label} if safe_label else {}),
                        **({"items": safe_items} if safe_items else {}),
                    )

    def reused_session(self, through, *, as_step: bool = False):
        if self.sequence == 0 and not self.received and "reused" not in self.seen:
            self.seen.add("reused")
            if as_step:
                zh = bool(re.search(r"[\u3400-\u9fff]", self.source))
                action = "复用本会话已核验结果" if zh else "Reuse verified session results"
                self.step_settled(1, action, {"reused": True}, max(1, int(through)), wake_reason="reuse")
            else:
                self._add("progress", max(1, int(through)), reused=True)

    def drain(self):
        with self._lock:
            events, self.pending = self.pending, []
        return events


class ReaderProjection:
    """The worker owns thread binding, text and public event order."""

    def __init__(self, thread, attempt, task, source):
        self.thread, self.attempt, self.task = thread, attempt, task
        self.instruction_id, self.source = task, source
        # A resumed attempt can start after several earlier work revisions.
        self.revision, self.sequence, self.through = None, 0, 0
        self.chinese = bool(re.search(r"[\u3400-\u9fff]", source))
        self.admitted = {task}
        self.seen = set()
        self.count = 0

    def acknowledge(self, item):
        if (not isinstance(item, dict) or item.get("attempt_id") != self.attempt
                or item.get("state") != "admitted" or not isinstance(item.get("text"), str)
                or not isinstance(item.get("id"), str) or item["id"] in self.admitted):
            return
        self.instruction_id, self.source = item["id"], item["text"]
        self.admitted.add(self.instruction_id)
        if self.revision is not None:
            self.revision += 1
        self.seen.clear()
        self.count = 0

    def project(self, value):
        item = checked_update(value, task=self.task, attempt=self.attempt, revision=self.revision,
                              source=self.source, instruction_id=self.instruction_id)
        if (not item or item["sequence"] <= self.sequence or item["through"] < self.through
                or item["revision"] < len(self.admitted)):
            return None
        self.revision = item["revision"]
        kind, zh = item["kind"], self.chinese
        self.sequence, self.through = item["sequence"], item["through"]
        extra_public: dict[str, object] = {}
        if kind == "step":
            action = item["action"]
            phase = item["phase"]
            outcome_text = (
                format_ste_outcome(item["outcome"], zh=zh)
                if phase != "active" and "outcome" in item
                else ("受限待调整" if zh else "Limited") if phase == "limited"
                else ("已完成" if zh else "Completed") if phase == "done"
                else None
            )
            key = (kind, item["step"], phase, action, outcome_text)
            text = f"{action} · {outcome_text}" if outcome_text else action
            extra_public = {
                "step": item["step"],
                "phase": phase,
                "action": action,
                **({"outcome": outcome_text} if outcome_text else {}),
                **({"wake_reason": item["wake_reason"]} if "wake_reason" in item else {}),
                **({"parent_step": item["parent_step"]} if "parent_step" in item else {}),
            }
        elif kind == "intent":
            key = (item["action"], *sorted(item["terms"]))
            quoted = ("和" if zh else " and ").join(f"「{t}」" if zh else f"“{t}”" for t in item["terms"])
            text = _ACTIONS[item["action"]][0 if zh else 1].format(quoted)
        elif kind == "prior":
            prior = item["prior"]
            counts = prior["counts"]
            gw = prior.get("gateway")
            parts = []
            if counts["recipes"]:
                parts.append(f"{counts['recipes']} 条配方" if zh else f"{counts['recipes']} recipe(s)")
            if counts["cards"]:
                parts.append(f"{counts['cards']} 条口径" if zh else f"{counts['cards']} card(s)")
            if counts["quirks"]:
                parts.append(f"{counts['quirks']} 条特征" if zh else f"{counts['quirks']} quirk(s)")
            if counts["atlas"]:
                parts.append(f"{counts['atlas']} 项 Atlas 锚点" if zh else f"{counts['atlas']} Atlas anchor(s)")
            summary = " · ".join(parts)
            if zh:
                prefix = f"载入实例先验（{gw}）" if gw else "载入实例先验"
                text = f"{prefix}：{summary}" if summary else prefix
            else:
                prefix = f"Loaded instance prior ({gw})" if gw else "Loaded instance prior"
                text = f"{prefix}: {summary}" if summary else prefix
            key = (kind, gw, tuple(counts[k] for k in ("recipes", "cards", "quirks", "atlas")))
            extra_public = {"prior": prior}
        elif kind == "applied":
            key = kind
            text = ("已按补充更新范围，重新核验受影响项。" if zh else
                    "Scope updated. Rechecking affected items.")
        elif kind == "limit":
            label = item.get("label")
            key = (kind, label) if label else kind
            if label:
                text = (f"「{label}」未取得可用结果，已转入影响核验。" if zh else
                        f"“{label}” returned no usable result; verifying impact.")
            else:
                text = ("一次读取未取得可用结果，已转入影响核验。" if zh else
                        "One read returned no usable result; verifying impact.")
        elif item.get("reused") is True:
            key = (kind, "reused")
            text = ("已复用本会话稍早核验的读取结果，无需重复拉取源端。" if zh else
                    "Reused verified results from earlier in this session without re-fetching from the source.")
        else:
            if item["count"] <= self.count:
                return None
            self.count = item["count"]
            label, items = item.get("label"), item.get("items")
            key = (kind, self.count, label, items)
            if label:
                suffix = (f"（返回 {items} 项）" if zh else f" ({items} items)") if items else ""
                text = (f"已完成第 {self.count} 项读取：{label}{suffix}。" if zh else
                        f"Completed read {self.count}: {label}{suffix}.")
            elif self.count == 1:
                text = ("已收到首份读取结果。" if zh else "Received first read result.")
            else:
                text = (f"已收到 {self.count} 份读取结果。" if zh else f"{self.count} read results received.")
        if key in self.seen:
            return None
        self.seen.add(key)
        return {k: item[k] for k in ("schema", "id", "revision", "sequence", "kind", "attempt_id")} | dict(
            thread_id=self.thread, author="model" if kind == "intent" else "host", text=text,
            **({"instruction_id": self.instruction_id} if kind == "applied" else {}),
            **extra_public)
