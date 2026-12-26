"""Apply TLC schedules to the registry. Only transport completion is controlled."""
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from capstone_agent.gateway_connections import GatewayConnectionRegistry


class PendingProbes:
    """Record dispatched I/O as already running. Retirement cannot cancel its reply."""
    def __init__(self):
        self.jobs = {}

    def submit(self, check, item, ticket):
        assert check.__name__ == "_check" and item["id"] == "one" and ticket["status"] == "checking"
        future = Future()
        assert future.set_running_or_notify_cancel()
        self.jobs[len(self.jobs) + 1] = future
        return future

    def finish(self, index):
        self.jobs[index].set_result({"status": "connected", "probe": index})

    def shutdown(self, *, wait, cancel_futures):
        # At shutdown the real executor waits for outstanding calls to return.
        # Deliver those replies after _closed is set, in reverse order.
        assert wait and cancel_futures
        for index, future in reversed(self.jobs.items()):
            if not future.done():
                self.finish(index)


def registration(epoch):
    return {"id": "one", "label": "offline", "connection": {
        "transport": "streamable-http", "url": f"http://endpoint-{epoch % 2}.example/mcp",
        "headers": {"Authorization": "Bearer offline-test"}}}


def replay(registry, pool, trace, fault):
    registry.refresh()
    assert registry.snapshot()["checking"] and len(pool.jobs) == 1
    for pre, post in zip(trace, trace[1:]):
        finished = set(pre["running"]) - set(post["running"])
        if post["epoch"] != pre["epoch"]:
            registry.sync_document({"schema": "capstone-gateway-registry/1", "revision": post["epoch"],
                                    "entries": [registration(post["epoch"])] if post["present"] else []})
        elif post["superseded"] != pre["superseded"]:
            registry.access_for("one")
        elif post["closed"] and not pre["closed"]:
            registry.close()
        elif finished:
            index, = finished
            if not pool.jobs[index].done():
                pool.finish(index)
        elif post["issued"] != pre["issued"]:
            registry.refresh()
        else:
            raise AssertionError(f"unrecognized {fault} counterexample")
    snap = registry.snapshot()
    if fault == "duplicate":
        assert len(pool.jobs) == 1 and snap["checking"]
    elif fault == "drop_other":
        assert snap["checking"] and registry._checks["one"] is pool.jobs[2]
        pool.finish(2)
        assert not registry.snapshot()["checking"] and registry.snapshot()["entries"][0]["probe"] == 2
    elif fault == "old_ticket":
        assert "probe" not in registry._health.get("one", {})
        if not trace[-1]["present"]:
            assert "one" not in registry._health and snap["entries"] == []
    elif fault == "lost_foreground":
        assert not snap["checking"] and snap["entries"][0]["identity"]["instance_id"] == "foreground"
    elif fault in ("after_close", "stuck"):
        assert registry._closed and not snap["checking"]
        assert all(job.done() for job in pool.jobs.values())
        assert "probe" not in registry._health.get("one", {})
    else:
        raise AssertionError(f"unexpected fault {fault}")


def compare_refresh(counterexamples):
    for fault, trace in counterexamples.items():
        with TemporaryDirectory() as root:
            registry = GatewayConnectionRegistry(Path(root), {}, seeds=[registration(1)])
            registry._executor.shutdown()
            pool = PendingProbes()
            registry._executor = pool
            registry._prepare = lambda config: SimpleNamespace(
                publication=lambda: {"identity": {"instance_id": "foreground"}})
            try:
                replay(registry, pool, trace, fault)
            finally:
                registry.close()
    print(f"Registry replay rejected {len(counterexamples)} TLC counterexamples.")
