"""Process-local gateway-source-access/1 admission. No credentials, rows or result cache."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import json
import math
from threading import Lock
import time

SCHEMA = "gateway-source-access/1"
RESOURCE = "gateway://source-access/v1"


# The grant is immutable during a task. Another catalog refresh may add
# restrictions, but failure to fetch an optional resource cannot erase them.
_frozen: ContextVar[tuple[str, str] | None] = ContextVar("gateway_source_guard", default=None)


@contextmanager
def frozen_guard(catalog, tool):
    token = _frozen.set((catalog['revision'], tool))
    try:
        yield
    finally:
        _frozen.reset(token)


def is_protected(catalog, tool, current):
    return tool in current or _frozen.get() == (catalog["revision"], tool)


async def discover(connection, catalog):
    """An optional resource can only narrow the host's authenticated tool grant."""
    from .data_gateway_mcp import checked_instance_identity
    from pydantic import AnyUrl

    live = checked_instance_identity(getattr(connection, "instance_identity", None))
    frozen = catalog.get("instance") or {}
    if not live and "progressive" in catalog:
        live = checked_instance_identity((getattr(connection, "progressive", None) or {}).get("identity"))
    if not live or live["offline"] or live["instance_id"] != frozen.get("instance_id"):
        return frozenset()
    try:
        async with asyncio.timeout(2):
            session = getattr(connection, "session", connection)
            result = await session.read_resource(AnyUrl(RESOURCE))
        if len(result.contents) != 1:
            return frozenset()
        part, = result.contents
        if (getattr(part, "uri", None) is not None and str(part.uri) != RESOURCE
                or not isinstance(part.text, str) or len(part.text.encode()) > 65536):
            return frozenset()
        doc = json.loads(part.text)
        if (not isinstance(doc, dict) or doc.get("schema") != SCHEMA or doc.get("scope") != "gateway_process"
                or doc.get("auto_retry") is not False or type(doc.get("client_max_inflight")) is not int
                or doc["client_max_inflight"] != 1 or not isinstance(doc.get("protected_tools"), list)):
            return frozenset()
        names = doc["protected_tools"]
        if not all(isinstance(x, str) and x and len(x) <= 256 for x in names) or len(set(names)) != len(names):
            return frozenset()
        protected = set(names)
        return frozenset(key for key, item in catalog["tools"].items() if item["name"] in protected)
    except Exception:
        # Older gateways and unavailable optional resources keep their original controls.
        return frozenset()


def source_route(protected, busy, cooling):
    if not protected:
        return "local"
    if cooling:
        return "cooldown"
    return "in_flight" if busy else "acquire"


def cooldown_seconds(value):
    """Inspect only the attested protocol position, even on partial responses."""
    content = value.get("structuredContent") if isinstance(value, dict) else None
    provenance = content.get("provenance") if isinstance(content, dict) else None
    signal = provenance.get("source_access_policy") if isinstance(provenance, dict) else None
    if not isinstance(signal, dict) or signal.get("schema") != SCHEMA or signal.get("retryable") is not False:
        return 0
    delay = signal.get("retry_after_seconds")
    return delay if type(delay) is int and 1 <= delay <= 300 else 30


class SourceGate:
    """Atomic per-instance lease across HTTP loops. No waits and no automatic retries."""
    def __init__(self, *, clock=time.monotonic):
        self._clock = clock
        self._lock = Lock()
        self._active = set()
        self._until = {}

    def check(self, instance):
        from .data_gateway_mcp import GatewayError
        with self._lock:
            now = self._clock()
            self._until = {key: end for key, end in self._until.items() if end > now}
            route = source_route(instance is not None, instance in self._active, instance in self._until)
            if route in ("cooldown", "in_flight"):
                wait = math.ceil(self._until[instance] - now) if route == "cooldown" else 2
                raise GatewayError("gateway_operation_retry_blocked",
                                   source_limit={"reason": route, "retry_after_seconds": wait})

    async def run(self, instance, invoke):
        from .data_gateway_mcp import GatewayError
        with self._lock:
            now = self._clock()
            self._until = {key: end for key, end in self._until.items() if end > now}
            route = source_route(instance is not None, instance in self._active, instance in self._until)
            if route in ("cooldown", "in_flight"):
                wait = math.ceil(self._until[instance] - now) if route == "cooldown" else 2
                raise GatewayError("gateway_operation_retry_blocked",
                                   source_limit={"reason": route, "retry_after_seconds": wait})
            if route == "acquire":
                self._active.add(instance)
        if route == "local":
            return await invoke()
        delay = 30  # Unknown transport outcome or cancellation after dispatch.
        try:
            value = await invoke()
            delay = cooldown_seconds(value)
            return value
        except GatewayError as error:
            if error.result_unknown:
                error.source_limit = {"reason": "result_unknown", "retry_after_seconds": delay}
                error.retryable = False
            else:
                delay = 0
            raise
        finally:
            with self._lock:
                self._active.remove(instance)
                if delay:
                    self._until[instance] = self._clock() + delay


SOURCE_GATE = SourceGate()
