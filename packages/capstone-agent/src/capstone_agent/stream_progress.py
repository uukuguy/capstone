"""Bounded text coalescing for diagnostic progress, never for final answers."""
from collections import deque
from collections.abc import Callable
import json
from time import monotonic
from math import isfinite


def event_step(individual: bool, slot: bool, space: bool) -> str:
    if not individual:
        return "reject"
    return "publish" if slot and space else "wait"


def can_acknowledge(floor: int, after: int, cursor: int) -> bool:
    return type(after) is int and floor <= after <= cursor


class TaskEventBuffer:
    """Single task, one acknowledged cursor. The host serializes updates under its lock.

    Retain immutable JSON frames so a later mutation cannot change the receipt.
    json.dumps uses ASCII and a two-byte separator. Each frame contributes its
    length plus two bytes, including the brackets for the first frame.
    """

    def __init__(self):
        self._frames: deque[str] = deque()
        self._used = 0
        self.cursor = 0
        self._closed = False

    def close(self):
        self._closed = True

    @property
    def byte_size(self) -> int:
        return self._used or 2

    def publish(self, payload: dict, max_count: int, max_bytes: int) -> bool:
        if self._closed:
            raise InterruptedError("event delivery stopped with task")
        sequence = self.cursor + 1
        frame = json.dumps({**payload, "event_id": f"event-{sequence}"}, allow_nan=False)
        cost = len(frame) + 2
        step = event_step(cost <= max_bytes, len(self._frames) < max_count, self._used + cost <= max_bytes)
        if step == "reject":
            from .application_capacity import CapacityExceeded, current_capacity
            # No acknowledgement could ever make this frame fit.
            raise CapacityExceeded("event_buffer_bytes", cost, max_bytes, "event_delivery", mode=current_capacity().mode)
        if step == "wait":
            return False
        self._frames.append(frame)
        self._used += cost
        self.cursor = sequence
        return True

    def page(self, after: int | None) -> tuple[str, ...]:
        if after is not None:
            floor = self.cursor - len(self._frames)
            if not can_acknowledge(floor, after, self.cursor):
                raise ValueError("event acknowledgement is invalid")
            for _ in range(after - floor):
                self._used -= len(self._frames.popleft()) + 2
        return tuple(self._frames)


def thinking_delta_buffer(emit: Callable[[str], None], *, preview: bool, clock=monotonic):
    """Use display cadence only when a separate durable writer is enabled."""
    return TextDeltaBuffer(emit, clock=clock,
                           interval_seconds=.075 if preview else 1.0,
                           max_chars=256 if preview else 4096)


class IdleFlushCallback:
    """Keep the native callback callable and expose its display idle deadline."""
    def __init__(self, emit, flush_due, *, poll_instructions=None):
        self.emit, self.flush_due = emit, flush_due
        self.poll_instructions = poll_instructions

    def __call__(self, event):
        self.emit(event)

    def on_idle(self):
        self.flush_due()


class TextDeltaBuffer:
    def __init__(self, emit: Callable[[str], None], *, clock=monotonic,
                 interval_seconds: float = 1.0, max_chars: int = 4096):
        if not isfinite(interval_seconds) or interval_seconds <= 0:
            raise ValueError('Text flush interval must be positive and finite')
        if type(max_chars) is not int or not 1 <= max_chars <= 4096:
            raise ValueError('Text event size must be between 1 and 4096 characters')
        self.emit = emit
        self.clock = clock
        self.interval = interval_seconds
        self.max_chars = max_chars
        self.pending = ''
        self.last_sent: float | None = None
        self.failed = False

    def push(self, text: str) -> None:
        while text:
            take = self.max_chars - len(self.pending)
            self.pending += text[:take]
            text = text[take:]
            if (len(self.pending) == self.max_chars or self.last_sent is None
                    or self.clock() - self.last_sent >= self.interval):
                self.flush()

    def flush(self) -> None:
        if self.pending and not self.failed:
            try:
                self.emit(self.pending)
            except BaseException:
                self.failed = True
                raise
            self.pending = ''
            self.last_sent = self.clock()

    def flush_due(self) -> None:
        if self.pending and (self.last_sent is None or self.clock() - self.last_sent >= self.interval):
            self.flush()
