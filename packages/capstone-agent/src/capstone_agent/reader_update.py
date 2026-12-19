"""Publish selected intent and host receipts without exposing model prose or raw tool data."""
from __future__ import annotations

import hashlib
import json
import re

SCHEMA = "capstone-reader-update/1"
_ACTIONS = {
    "check": ("我会核对{}。", "I’ll check {}."),
    "compare": ("我会核对{}是否指同一项，再决定能否合并。", "I’ll check whether {} refer to the same thing."),
    "definition": ("我会查清{}的定义。", "I’ll check how {} is defined."),
    "scope": ("我会核对{}适用的范围。", "I’ll check which scope applies to {}."),
    "coverage": ("我会检查现有资料能否覆盖{}。", "I’ll check whether the available sources cover {}."),
    "unit": ("我会核对{}的单位。", "I’ll check the units for {}."),
}
_FIELDS = {"schema", "id", "task_id", "attempt_id", "revision", "sequence", "through", "kind", "instruction_id"}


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
            and value.isprintable() and not re.search(r'[<>{}@"“”「」\x60\r\n]|://', value)
            and any(c.isalnum() for c in value))


def clean_label(raw):
    """Extract a bounded, safe single-clause label from host-published tool metadata."""
    if not isinstance(raw, str):
        return None
    text = re.split(r'[。;\；\r\n]|\.\s', raw.strip(), maxsplit=1)[0].strip().rstrip(".。，,;；:：")
    if len(text) > 36:
        clause = re.split(r'[，,]', text, maxsplit=1)[0].strip()
        if len(clause) >= 6:
            text = clause
    text = re.sub(r'[<>{}@"“”「」\x60]', "", text)
    text = re.sub(r'\s+', " ", text).strip()
    if len(text) > 48:
        text = text[:48].rstrip(".。，,;；:： ")
    return text if _label(text) else None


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

    def _add(self, kind, through, **detail):
        self.sequence += 1
        value = dict(schema=SCHEMA, task_id=self.task, attempt_id=self.attempt,
                     instruction_id=self.instruction_id, revision=self.revision,
                     through=through, sequence=self.sequence, kind=kind, **detail)
        self.pending.append(dict(type="reader_update", reader_update=dict(value, id=_id(value))))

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
        self._add("applied", snapshot["seq"])

    def observed(self, call_id, status, snapshot, *, label=None, items=None):
        # Count admitted source replies, not files, facts, intermediate model
        # messages, reused results, or a forecast of how many operations remain.
        safe_label = clean_label(label) if isinstance(label, str) else None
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
                self._add(
                    "progress", snapshot()["seq"], count=len(self.received),
                    **({"label": safe_label} if safe_label else {}),
                    **({"items": safe_items} if safe_items else {}),
                )

    def reused_session(self, through):
        if self.sequence == 0 and not self.received and "reused" not in self.seen:
            self.seen.add("reused")
            self._add("progress", max(1, int(through)), reused=True)

    def drain(self):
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
        if kind == "intent":
            key = (item["action"], *sorted(item["terms"]))
            quoted = ("和" if zh else " and ").join(f"「{t}」" if zh else f"“{t}”" for t in item["terms"])
            text = _ACTIONS[item["action"]][0 if zh else 1].format(quoted)
        elif kind == "applied":
            key = kind
            text = ("已按你的补充更新任务。我会重新核对受影响的部分。" if zh else
                    "I’ve applied your update. I’ll recheck the affected work.")
        elif kind == "limit":
            label = item.get("label")
            key = (kind, label) if label else kind
            if label:
                text = (f"「{label}」未取得可用结果，正在核对影响范围。" if zh else
                        f"“{label}” yielded no usable result; checking its impact.")
            else:
                text = ("一次读取没有取得可用结果。我会检查这会影响哪些结论。" if zh else
                        "One read yielded no usable result. I’ll check which conclusions this affects.")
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
                text = ("已收到首份读取结果。我会核对它能支持哪些结论。" if zh else
                        "I’ve received the first read result. I’ll check which conclusions it supports.")
            else:
                text = (f"已收到 {self.count} 份读取结果。" if zh else f"I’ve received {self.count} read results.")
        if key in self.seen:
            return None
        self.seen.add(key)
        return {k: item[k] for k in ("schema", "id", "revision", "sequence", "kind", "attempt_id")} | dict(
            thread_id=self.thread, author="model" if kind == "intent" else "host", text=text,
            **({"instruction_id": self.instruction_id} if kind == "applied" else {}))
