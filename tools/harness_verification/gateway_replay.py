"""Offline cross-repository acceptance via a real MCP stdio handshake and calls.

The only subprocess is an explicitly supplied, trusted development checkout.
The provider has a synthetic directory and no upstream or private state.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

BUS = "data_gateway_discover_national_bus"
LOOKUP = "data_gateway_discover_national_measurements"
IDENTITY = "01234567-89ab-4cde-8012-3456789abcde"
WINDOW = dict(object_name="示例网", business_scope="调度口径", start_time="2025-01-01T00:00:00+08:00",
              end_time="2025-01-02T00:00:00+08:00")
PARTIAL_END = "2025-01-01T00:02:00+08:00"


def partial_archive(root, start, end):
    """Two expected minutes. One valid zero is neither a gap nor two observations."""
    with sqlite3.connect(root / "atlas.sqlite3") as db:
        db.executescript("""
            CREATE TABLE windows(source,id,method,obj,metric,step,lo,hi);
            CREATE TABLE samples(id,obj,stamp,quality,value);
        """)
        db.execute("INSERT INTO windows VALUES (?,?,?,?,?,?,?,?)",
                   ("s", "s", "PwrgridConMeasure", "0101000011", "555", 1, start, end))
        db.execute("INSERT INTO samples VALUES (?,?,?,?,?)", ("s", "0101000011", start, "valid", 0))


def serve(gateway_root):
    # The explicitly supplied checkout owns the code as well as its contracts.
    # A stale editable installation must not silently validate another tree.
    sys.path[:0] = [str(gateway_root / "src"), str(gateway_root / "providers/epri-national-dispatch-bus/src")]
    from data_gateway.instance_context import InstanceContext
    from data_gateway.server import create_server
    from epri_national_dispatch_bus import implementation
    from epri_national_dispatch_bus.operations import NationalBus
    from epri_national_dispatch_bus.private_replay import ReplayBus, millis
    from epri_national_dispatch_bus.source import HTTPBridge

    root = Path.cwd()
    os.environ.update(DATA_GATEWAY_STATE_DIR=str(root / "state"), DATA_GATEWAY_INSTANCE_ID=IDENTITY,
                      DATA_GATEWAY_DIAGNOSTICS_PATH=str(root / "events.jsonl"), DATA_GATEWAY_AGGREGATE_AUTOSTART="0")
    contracts = gateway_root / "providers/epri-national-dispatch-bus/contracts"
    config = root / "fixture.json"
    config.write_text(json.dumps({
        "toolset_sources": [str(contracts / f"national_{key}.json") for key in (
            "service_discovery", "measurement_data", "model_data", "structured_query")],
        "tool_connections": {"epri-national-dispatch-bus": {
            "state_path": str(root / "bus"), "token_file": str(root / "unused"),
            "url": "http://fixture.invalid", "source_fingerprint": "synthetic"}},
    }))
    metrics = [dict(MEAS_ID=identity, NAME_CHN=name, TABLE_NAME_ENG="SG_CON_PWRGRID_B") for identity, name in (
        ("555", "调度口径风电有功功率"), ("666", "含低压分布式口径光伏有功功率"))]
    partial_archive(root, millis(WINDOW["start_time"]), millis(PARTIAL_END))

    class FixtureBus(ReplayBus):
        def discover(self, **kwargs):
            if kwargs.get("end_time") == PARTIAL_END:
                self.archive = root
                return super().discover(**kwargs)
            return NationalBus.discover(self, **kwargs)

    with (patch.object(implementation, "NationalBus", FixtureBus),
          patch.object(HTTPBridge, "call", side_effect=AssertionError("Unexpected upstream")) as remote,
          patch.object(NationalBus, "query_model_records", return_value={
              "rows": [{"NAME": "示例网", "ID": "0101000011"}], "reported_count": 1}),
          patch.object(NationalBus, "search_directory", return_value={"rows": metrics})):
        try:
            create_server(InstanceContext.from_file(config)).run(transport="stdio")
        finally:
            if remote.called:
                (root / "unexpected-upstream").touch()


def check_sdk(packets):
    adapter = Path(__file__).resolve().parents[2] / "packages/capstone-agent/src/capstone_agent/resources/observed-action.mjs"
    program = """
      import {readFileSync} from 'node:fs';
      import assert from 'node:assert/strict';
      const {navigationState,observedAction,automaticContinuation}=await import(process.argv[1]);
      for (const [expected,source] of JSON.parse(readFileSync(0,'utf8'))){
        assert.equal(navigationState(source),expected);
        const records=new Map([['item',{ok:true,value:source}]]);
        const read=()=>observedAction(records,'item','/provenance/next_actions/0');
        if(['ready','review'].includes(expected))assert.equal(read().name,'discover_national_measurements');
        else assert.throws(read);
        // A suggestion about a different tool is not a page or a live job.
        assert.equal(automaticContinuation(source,x=>x),null);
      }
    """
    subprocess.run(["node", "--input-type=module", "-e", program, adapter.as_uri()],
                   input=json.dumps(packets), text=True, timeout=20, check=True)


async def exercise(root, session, init, progressive):
    from capstone_agent.data_gateway_mcp import DataGatewayMcp, GatewayError, InitializedGatewaySession
    from capstone_agent.gateway_metadata import read_metadata
    from capstone_agent.data_gateway_relay import DataGatewayAccess
    from capstone_agent.native_work import _gateway_view
    from capstone_agent.turn_policy import follow_permitted, navigation_incomplete, navigation_state
    experimental = init.capabilities.experimental

    @asynccontextmanager
    async def connect():
        yield InitializedGatewaySession(session, init.instructions, init.serverInfo.model_dump(),
            experimental["data-gateway/identity"],
            experimental["data-gateway/progressive-discovery"] if progressive else None)

    path = root / "unused-transport.json"
    path.write_text(json.dumps(dict(transport="streamable-http", url="http://fixture.invalid/mcp",
                                     headers={"Authorization": "Bearer synthetic-stdio-only"})))
    path.chmod(0o600)
    client = DataGatewayMcp(path, {"schema": "capstone-data-gateway/2", "resource_id": "data-gateway",
        "namespace": "data_gateway_", "admission": "trusted-service-safe-effects"}, connect=connect)
    catalog = await client.prepare()
    assert catalog["instance"]["instance_id"] == IDENTITY
    assert ("progressive" in catalog) == progressive
    assert {BUS, LOOKUP} <= client.protected_tools(catalog)
    # Offline retrieval from the same authenticated publication as the relay.
    # No search result is dispatched, even for the out-of-domain controls.
    publication = {key: value for key, value in catalog["tools"].items()
                   if value.get("_meta", {}).get("data-gateway/capability", {}).get("provider_id")
                   == "epri-national-dispatch-bus"}
    subprocess.run(["node", Path(__file__).with_name("gateway_search.mjs")],
                   input=json.dumps(publication, ensure_ascii=False), text=True, check=True, timeout=30)
    relay = DataGatewayAccess(client, catalog)
    relay.bind("fixture", "attempt", {BUS, LOOKUP})
    profile = await read_metadata(relay, IDENTITY)
    directory = await read_metadata(relay, IDENTITY, directory=True)
    assert profile and directory and profile["source_instance"] == "synthetic" and directory["object_types"]
    assert profile["catalog_revision"] != catalog["revision"]  # Two distinct revision domains.
    assert await read_metadata(relay, "other") == {}
    if progressive:
        await relay.resolve_contracts("fixture", [BUS, LOOKUP])
    packets = []
    for decision, goals in [("stop", {"business_goals": ["555"], "end_time": PARTIAL_END}),
                            ("clarify", {"business_goal": "666"}),
                            ("review", {"business_goals": ["555", "666"]}),
                            ("ready", {"business_goal": "555"})]:
        arguments = {**WINDOW, **goals}
        reply = await relay.call("fixture", {"name": BUS, "arguments": arguments, "call_id": decision})
        source = json.loads(reply["result_json"])["structuredContent"]
        provenance = source["provenance"]
        for field in ("provider_id", "source_instance", "catalog_revision", "schema_fingerprint"):
            assert profile[field] == directory[field] == provenance[field], (field, decision)
        assert provenance["source_requests"] == 0 and not provenance["source_accessed"]
        assert navigation_state(source) == decision, (decision, navigation_state(source))
        assert navigation_incomplete(source) == (decision != "ready")
        if decision == "stop":
            assert source["data"]["window_check"]["state"] == "incomplete"
            assert all(not row.get("next_actions") for row in source["data"]["business_resolutions"])
        _, view = _gateway_view(source, arguments, decision, [])
        assert view["navigation"]["decision"] == decision
        packets.append([decision, source])
        actions = provenance["next_actions"]
        assert len(actions) == int(decision in ("ready", "review"))
        if actions:
            action, = actions
            assert "666" not in str(action["arguments"])
            assert follow_permitted(source, action, automatic=False)
            assert follow_permitted(source, action, automatic=True) == (decision == "ready")
            assert not follow_permitted(source, {**action, "arguments": {}}, automatic=False)
            bad = {**source, "provenance": {**provenance, "navigation": {**provenance["navigation"], "action_count": 2}}}
            assert navigation_state(bad) == "invalid" and not follow_permitted(bad, action, automatic=False)
            packets.append(["invalid", bad])
        else:
            try:
                await relay.call("fixture", {"name": BUS, "arguments": {**arguments, "sample_minutes": 1},
                                             "call_id": "stale_" + decision})
            except GatewayError as error:
                assert str(error) == "gateway_operation_retry_blocked"
            else:
                raise AssertionError("replayed a closed discovery")
    check_sdk(packets)
    print(("progressive" if progressive else "classic") + " MCP: metadata binding, policy, stop/clarify/review/ready, two corruptions and repeat guard passed")


async def main(gateway_root):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        params = StdioServerParameters(command=str(gateway_root / ".venv/bin/python"),
            args=["-I", str(Path(__file__).resolve()), str(gateway_root), "--stdio"], cwd=root)
        async with asyncio.timeout(120):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    init = await session.initialize()
                    for progressive in (True, False):
                        await exercise(root, session, init, progressive)
        assert not (root / "unexpected-upstream").exists()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("gateway_root", type=Path)
    parser.add_argument("--stdio", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.stdio:
        serve(args.gateway_root.resolve())
    else:
        asyncio.run(main(args.gateway_root.resolve()))
