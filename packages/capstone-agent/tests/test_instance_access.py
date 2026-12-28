"""Two authenticated fixture clients, one process. Never use an upstream endpoint."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from capstone_agent.data_gateway_mcp import GatewayError
from capstone_agent.data_gateway_relay import DataGatewayAccess
from test_data_gateway_mcp import publication_gateway, Tool
from test_gateway_progressive import progressive_gateway

URI = "gateway://source-access/v1"
NAME = "data_gateway_new_action"
SECOND = "data_gateway_following_action"
LOCAL = "data_gateway_saved_result"
POLICY = dict(schema="gateway-source-access/1", scope="gateway_process",
              protected_tools=["new_action", "following_action"], client_max_inflight=1, auto_retry=False,
              max_pending=2, queue_seconds=2, failures_to_open=3, cooldown_seconds=300)


def install(client, session, load):
    original = getattr(session, "read_resource", None)
    session.reads = 0
    async def read(uri):
        if str(uri) != URI:
            return await original(uri)
        session.reads += 1
        doc = load()
        return SimpleNamespace(contents=[SimpleNamespace(text=json.dumps(doc))])
    session.read_resource = read


def classic(path, instance="demo", *, load=lambda: POLICY):
    path.mkdir(exist_ok=True)
    client, session = publication_gateway(path)
    session.instance = instance
    session.instance_identity = dict(schema_version=1, instance_id=instance, instance_name="Fixture",
        environment=dict(id="fixture", label="fixture"), data_source=dict(label="fixture"), offline=False)
    for tool in ("new_action", "following_action", "saved_result"):
        session.tools.append(Tool(tool))
        client.policy["allowed_tools"].append(tool)
    install(client, session, load)
    return client, session


def test_classic_and_progressive_share_only_instance_and_keep_local_operations(tmp_path):
    async def run():
        first, session = classic(tmp_path / "first", "instance")
        parent = tmp_path / "progressive"
        parent.mkdir()
        second, other, _ = progressive_gateway(parent, extra=True)
        install(second, other, lambda: POLICY)
        independent, outside = classic(tmp_path / "independent", "another")
        a, b, c = await asyncio.gather(first.prepare(), second.prepare(), independent.prepare())
        assert [s.reads for s in (session, other, outside)] == [1, 1, 1]
        assert first.protected_tools(a) == second.protected_tools(b) == frozenset((NAME, SECOND))
        assert "protected_tools" not in json.dumps(b)
        sent, entered, release = [], asyncio.Event(), asyncio.Event()
        original = session.call_tool
        async def hold(name, arguments):
            sent.append(name)
            if name == "new_action":
                entered.set()
                await release.wait()
            return await original(name, arguments)
        session.call_tool = hold
        pending = asyncio.create_task(first.call(NAME, {}, a))
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as blocked:
                await second.call(SECOND, {"value": 1}, b)
            assert blocked.value.source_limit == {"reason": "in_flight", "retry_after_seconds": 2}
            assert not any(op == "tools/call" for op, _ in other.requests)
            assert await first.call(LOCAL, {}, a)
            assert await independent.call(NAME, {}, c)
        finally:
            release.set()
            await pending
        assert await second.call(SECOND, {"value": 1}, b)
        assert len([op for op, _ in other.requests if op == "tools/call"]) == 1
        assert sent == ["new_action", "saved_result"]
        assert await second.refresh_catalog(b) == b and other.reads == 2
    asyncio.run(run())


@pytest.mark.parametrize("status,delay,expected", [("ok", 1, 1), ("partial", 287, 287), ("error", 300, 300),
                                                  ("partial", True, 30), ("error", 301, 30), ("error", -1, 30)])
def test_partial_and_terminal_cooldown_do_not_replay_or_hide_results(tmp_path, monkeypatch, status, delay, expected):
    from capstone_agent import instance_access
    clock = [123.0]
    monkeypatch.setattr(instance_access, "SOURCE_GATE", instance_access.SourceGate(clock=lambda: clock[0]))
    client, session = classic(tmp_path)
    catalog = asyncio.run(client.prepare())
    relay = DataGatewayAccess(client, catalog)
    relay.bind("task", "attempt", set(catalog["tools"]))
    sent = []
    async def call(name, arguments):
        sent.append(name)
        body = {"status": status, "data": {"available": [2], "job_id": "job"},
                "provenance": {"source_access_policy": {"schema": POLICY["schema"], "retryable": False,
                    "reason": "source_circuit_open", "retry_after_seconds": delay}}}
        return SimpleNamespace(model_dump=lambda **_: {"structuredContent": body, "isError": status == "error"})
    session.call_tool = call
    first = asyncio.run(relay.call("task", {"call_id": "first", "name": NAME, "arguments": {}}))
    assert json.loads(first["result_json"])["structuredContent"]["data"] == {"available": [2], "job_id": "job"}
    assert len(sent) == 1
    with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as blocked:
        asyncio.run(client.call(SECOND, {}, catalog))
    assert blocked.value.source_limit == {"reason": "cooldown", "retry_after_seconds": expected}
    assert asyncio.run(client.call(LOCAL, {}, catalog))
    assert sent == ["new_action", "saved_result"]
    clock[0] += expected
    assert len(sent) == 2
    # No background retry. An explicit new instruction may try again.
    assert asyncio.run(client.call(SECOND, {}, catalog))
    assert sent[-1] == "following_action"


@pytest.mark.parametrize("cancel", [True, False])
def test_cancel_and_unknown_transport_release_the_lease_and_preserve_status(tmp_path, monkeypatch, cancel):
    from capstone_agent import instance_access
    clock = [0]
    monkeypatch.setattr(instance_access, "SOURCE_GATE", instance_access.SourceGate(clock=lambda: clock[0]))
    async def run():
        client, session = classic(tmp_path)
        catalog = await client.prepare()
        relay = DataGatewayAccess(client, catalog)
        relay.bind("task", "attempt", set(catalog["tools"]))
        original = session.call_tool
        async def failed(name, arguments):
            if cancel:
                raise asyncio.CancelledError()
            raise TimeoutError("raw secret must stay private")
        session.call_tool = failed
        with pytest.raises(asyncio.CancelledError if cancel else GatewayError):
            await relay.call("task", dict(name=NAME, call_id="original", arguments={}))
        session.call_tool = original
        with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as blocked:
            await client.call(SECOND, {}, catalog)
        assert blocked.value.source_limit == {"reason": "cooldown", "retry_after_seconds": 30}
        assert await relay.call("task", dict(name=LOCAL, call_id="job", arguments={}))
        clock[0] += 31
        with pytest.raises(GatewayError, match="gateway_operation_retry_blocked"):
            await relay.call("task", dict(name=SECOND, call_id="same-turn", arguments={}))
        assert await client.call(SECOND, {}, catalog)
    asyncio.run(run())


@pytest.mark.parametrize("invalid", [
    {**POLICY, "schema": "gateway-source-access/2"}, {**POLICY, "auto_retry": True},
    {**POLICY, "client_max_inflight": True}, {**POLICY, "protected_tools": "new_action"},
    {**POLICY, "protected_tools": [1]}, {**POLICY, "protected_tools": ["data_gateway_new_action"]},
    {"schema": POLICY["schema"], "protected_tools": []}, None, "unavailable",
])
def test_legacy_fallback_keeps_grants_and_cannot_drop_observed_restrictions(tmp_path, invalid):
    def load():
        if setting[0] == "unavailable":
            raise OSError("offline")
        return setting[0]
    setting = [invalid]
    client, session = classic(tmp_path, load=load)
    catalog = asyncio.run(client.prepare())
    assert not client.protected_tools(catalog)
    setting[0] = POLICY
    assert asyncio.run(client.refresh_catalog(catalog)) == catalog
    assert client.protected_tools(catalog) == {NAME, SECOND}
    setting[0] = invalid
    assert asyncio.run(client.refresh_catalog(catalog)) == catalog
    assert session.reads == 3 and client.protected_tools(catalog) == {NAME, SECOND}
    assert asyncio.run(client.call(NAME, {}, catalog))
    with pytest.raises(GatewayError, match="gateway_tool_not_admitted"):
        asyncio.run(client.call("data_gateway_unpublished", {}, catalog))


def test_no_trusted_identity_never_probes_or_claims_cooperation(tmp_path):
    client, session = classic(tmp_path)
    session.instance_identity = None
    catalog = asyncio.run(client.prepare())
    assert session.reads == 0 and not client.protected_tools(catalog)
    assert asyncio.run(client.call(NAME, {}, catalog))


def test_frozen_protection_survives_refresh_and_task_group_does_not_hide_local_rejection(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager
    from capstone_agent import instance_access
    monkeypatch.setattr(instance_access, "SOURCE_GATE", instance_access.SourceGate())

    async def run():
        policy = [POLICY]
        client, session = classic(tmp_path, load=lambda: policy[0])
        catalog = await client.prepare()
        relay = DataGatewayAccess(client, catalog)
        relay.bind("task", "attempt", set(catalog["tools"]))

        @asynccontextmanager
        async def wrapped():
            try:
                yield session
            except GatewayError as error:
                raise ExceptionGroup("connection teardown", [error]) from None
        client.connect = wrapped
        async def conflict():
            with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as error:
                await client.call(NAME, {}, catalog)
            assert not error.value.result_unknown
            assert error.value.source_limit == {"reason": "in_flight", "retry_after_seconds": 2}
            policy[0] = None
            assert await client.refresh_catalog(catalog) == catalog
            assert client.protected_tools(catalog) == {NAME, SECOND}
            fresh = DataGatewayAccess(client, catalog)
            fresh.bind("fresh", "attempt", set(catalog["tools"]))
            with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as rejected:
                await fresh.call("fresh", dict(name=NAME, call_id="new", arguments={}))
            assert rejected.value.source_limit["reason"] == "in_flight"
            with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as denied:
                await relay.call("task", dict(name=SECOND, call_id="second", arguments={}))
            assert not denied.value.result_unknown
            assert denied.value.source_limit["reason"] == "in_flight"
            return {}
        await instance_access.SOURCE_GATE.run("demo", conflict)
        assert await relay.call("task", dict(name=LOCAL, call_id="status", arguments={}))
        with pytest.raises(GatewayError, match="gateway_operation_retry_blocked"):
            await relay.call("task", dict(name=NAME, call_id="same-turn", arguments={}))

    asyncio.run(run())


def test_protected_lease_is_shared_by_two_real_thread_event_loops():
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from capstone_agent.instance_access import SourceGate
    gate = SourceGate()
    entered, release = threading.Event(), threading.Event()

    async def hold():
        entered.set()
        assert release.wait(5)
        return {}

    async def fail():
        pytest.fail("duplicate transport submission")

    with ThreadPoolExecutor(max_workers=2) as pool:
        submitted = pool.submit(asyncio.run, gate.run("fixture", hold))
        try:
            assert entered.wait(3)
            blocked = pool.submit(asyncio.run, gate.run("fixture", fail))
            with pytest.raises(GatewayError, match="gateway_operation_retry_blocked"):
                blocked.result(3)
        finally:
            release.set()
        assert submitted.result(3) == {}


def test_source_gate_check_rejects_in_flight_and_cooldown_without_running_invoke():
    from capstone_agent.instance_access import SourceGate

    now = [100.0]
    gate = SourceGate(clock=lambda: now[0])
    gate.check(None)
    gate.check("alpha")

    async def cooldown_run():
        return {"structuredContent": {"provenance": {
            "source_access_policy": {"schema": "gateway-source-access/1", "retryable": False, "retry_after_seconds": 10},
        }}}

    assert asyncio.run(gate.run("alpha", cooldown_run))
    with pytest.raises(GatewayError, match="gateway_operation_retry_blocked") as blocked:
        gate.check("alpha")
    assert blocked.value.source_limit["reason"] == "cooldown"
    now[0] += 11.0
    gate.check("alpha")
