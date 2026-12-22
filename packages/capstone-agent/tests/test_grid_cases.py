import asyncio
import json
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from capstone_agent.grid_case_catalog import case_page, GatewayError
from capstone_agent.grid_source_http import register_grid_source_routes
from capstone_agent.pi_delegation import PiHTTPFailure

FIXTURE = Path(__file__).parent / "fixtures/national_grid_cases/r38_cases.json"


def _access_for(
    kind: str,
    rows: list[dict],
    *,
    next_page=None,
    read_only=True,
    schema_props=None,
):
    if schema_props is None:
        schema_props = {
            "case_kind": {"type": "string"},
            "page_index": {"type": "integer"},
            "page_size": {"type": "integer"},
            "grid": {"type": "string"},
            "history_at": {"type": "string"},
        }
    tool = {
        "name": "list_national_grid_cases",
        "annotations": {"readOnlyHint": read_only, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": schema_props,
        },
    }
    return SimpleNamespace(
        catalog={"tools": {"list": tool}, "tool_hashes": {"list": "digest"}},
        client=SimpleNamespace(
            call=AsyncMock(
                return_value={
                    "structuredContent": {
                        "status": "ok",
                        "data": {
                            "schema": "national-grid-products/1",
                            "case_kind": kind,
                            "cases": rows,
                            "next_page": next_page,
                        },
                    }
                }
            )
        ),
    )


def test_session_only_case_route_and_filters():
    calls = []
    service = SimpleNamespace(
        read_thread_gateway=lambda tid: {"connection_id": tid, "instance_id": "bound"}
    )
    executor = SimpleNamespace(
        thread_gateway_publication=lambda saved: {
            "connection_id": saved["connection_id"],
            "identity": saved,
        },
        session_grid_source=lambda binding, op, query: (
            calls.append((binding, op, query)) or {"cases": [], "more": False}
        ),
    )
    app = FastAPI()
    register_grid_source_routes(
        app,
        executor_provider=lambda: executor,
        authorize=lambda req: None,
        thread_service=service,
    )
    query = {
        "kind": "branch",
        "page": 1,
        "grid": "测试省网",
        "history_at": "2026-12-20T23:59:00+08:00",
    }
    with TestClient(app) as client:
        assert client.post("/api/v1/threads/t1/grid-sources/data-gateway/cases", json=query).status_code == 200
        assert client.post("/api/v1/grid-sources/data-gateway/cases", json=query).status_code == 404
    assert calls == [({"connection_id": "t1", "instance_id": "bound"}, "national_cases", query)]


def test_session_case_route_rejects_unbound_invalid_body_and_executor_failure():
    service = SimpleNamespace(read_thread_gateway=lambda tid: {"connection_id": tid})
    executor = SimpleNamespace(
        thread_gateway_publication=lambda saved: {
            "connection_id": saved["connection_id"],
            "identity": {},
        },
        session_grid_source=lambda binding, op, query: {"cases": [], "more": False},
    )
    app = FastAPI()
    register_grid_source_routes(
        app,
        executor_provider=lambda: executor,
        authorize=lambda req: None,
        thread_service=service,
    )
    with TestClient(app) as client:
        unbound = client.post("/api/v1/threads/t1/grid-sources/data-gateway/cases", json={"kind": "branch", "page": 1})
        assert unbound.status_code == 409
        assert unbound.json()["detail"] == "gateway_bound_instance_unavailable"

        bad_body = client.post("/api/v1/threads/t1/grid-sources/data-gateway/cases", content="not-json")
        assert bad_body.status_code == 400

    for protocol_code, expected_status, expected_detail in (
        ("gateway_connection_input_invalid", 400, "gateway_connection_input_invalid"),
        ("gateway_bound_instance_unavailable", 409, "gateway_bound_instance_unavailable"),
        ("gateway_upstream_unavailable", 503, "grid_cases_unavailable"),
    ):
        failing_executor = SimpleNamespace(
            thread_gateway_publication=lambda saved: {
                "connection_id": saved["connection_id"],
                "identity": {"instance_id": "bound"},
            },
            session_grid_source=lambda binding, op, query, status=expected_status, code=protocol_code: (_ for _ in ()).throw(
                PiHTTPFailure(status, code)
            ),
        )
        app_fail = FastAPI()
        register_grid_source_routes(
            app_fail,
            executor_provider=lambda ex=failing_executor: ex,
            authorize=lambda req: None,
            thread_service=service,
        )
        with TestClient(app_fail) as client:
            failed = client.post("/api/v1/threads/t1/grid-sources/data-gateway/cases", json={"kind": "branch", "page": 1})
            assert failed.status_code == expected_status
            assert failed.json()["detail"] == expected_detail


@pytest.mark.parametrize(
    ("kind", "expected_tier", "expected_actions"),
    [
        ("topology", "topology_only", ["open_topology"]),
        ("branch", "local_experiment", ["open_topology", "run_ac_powerflow"]),
        ("section", "local_experiment", ["run_section_recalc"]),
        ("station_equivalent", "station_equivalent_experiment", ["open_topology", "run_ac_powerflow"]),
        ("full", "full_operating_case", ["open_topology", "run_ac_powerflow", "claim_full_operating_case"]),
    ],
)
def test_projects_all_four_case_kinds_with_lean_actions(kind, expected_tier, expected_actions):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    row = dict(fixture["cases"][kind], extra_unprojected="drop-me")
    access = _access_for(kind, [row])
    page = asyncio.run(case_page(access, {"kind": kind, "page": 1, "grid": row["grid"]}))
    assert len(page["cases"]) == 1
    item = page["cases"][0]
    assert "extra_unprojected" not in item
    assert item["capability_tier"] == expected_tier
    assert item["allowed_actions"] == expected_actions
    assert page["server_filtered"] is True
    assert page["more"] is False


def test_rejects_demo_only_and_contradictory_quality():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    demo_row = dict(fixture["cases"]["branch"], demo_only=True)
    with pytest.raises(GatewayError):
        asyncio.run(case_page(_access_for("branch", [demo_row]), {"kind": "branch", "page": 1}))

    bad_row = dict(fixture["cases"]["full"], power_flow_ready=False, real_power_flow_ready=True)
    with pytest.raises(GatewayError):
        asyncio.run(case_page(_access_for("full", [bad_row]), {"kind": "full", "page": 1}))

    with pytest.raises(GatewayError):
        asyncio.run(case_page(_access_for("section", [fixture["cases"]["section"]], read_only=False), {"kind": "section", "page": 1}))


def test_client_side_filter_fallback_pagination_and_admitted_engines():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    branch_match = dict(fixture["cases"]["branch"])
    branch_other_grid = dict(
        fixture["cases"]["branch"],
        case_id="5555555555555555555555555555555555555555555555555555555555555555",
        grid="其他省网",
    )
    access = _access_for(
        "branch",
        [branch_match, branch_other_grid],
        next_page=2,
        schema_props={
            "case_kind": {"type": "string"},
            "page_index": {"type": "integer"},
            "page_size": {"type": "integer"},
        },
    )
    page = asyncio.run(
        case_page(
            access,
            {"kind": "branch", "page": 1, "grid": "测试省网", "history_at": "2026-12-20T23:59:00+08:00"},
            admitted_engines=("pandapower",),
        )
    )
    assert page["server_filtered"] is False
    assert page["more"] is True
    assert [row["case_id"] for row in page["cases"]] == [branch_match["case_id"]]
    assert page["cases"][0]["allowed_actions"] == ["open_topology", "run_ac_powerflow"]

    unadmitted_branch = dict(fixture["cases"]["branch"], engines=["pypsa"])
    page_unadmitted = asyncio.run(
        case_page(
            _access_for("branch", [unadmitted_branch]),
            {"kind": "branch", "page": 1},
            admitted_engines=("pandapower",),
        )
    )
    assert page_unadmitted["cases"][0]["allowed_actions"] == ["open_topology"]

    with pytest.raises(GatewayError):
        asyncio.run(
            case_page(
                _access_for("branch", [branch_match], next_page=99),
                {"kind": "branch", "page": 1},
            )
        )

    with pytest.raises(GatewayError):
        asyncio.run(
            case_page(
                _access_for("branch", [branch_match]),
                {"kind": "branch", "page": 1, "history_at": "not-a-timestamp"},
            )
        )


def test_general_pi_server_dispatches_national_cases_through_bound_registry(tmp_path):
    from capstone_agent.general_pi_server import GeneralPiHost, make_server
    from capstone_agent.pi_delegation import HttpGeneralPiExecutor

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    access = _access_for("full", [fixture["cases"]["full"]])
    registry = SimpleNamespace(
        access_for=lambda cid, iid: (
            assert_eq(cid, "conn-1") or assert_eq(iid, "inst-1") or ("conn-1", access)
        )
    )

    def assert_eq(actual, expected):
        assert actual == expected
        return None

    identity = {"engine": "pi", "config_revision": "test"}
    host = GeneralPiHost(root=tmp_path, identity=identity, run_task=lambda *_: ("Answer", {}))
    server = make_server(
        host,
        control_token="host-secret",
        address=("127.0.0.1", 0),
        runner=SimpleNamespace(gateway_registry=registry),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        executor = HttpGeneralPiExecutor(
            f"http://127.0.0.1:{server.server_port}",
            identity=identity,
            capability={},
            control_token="host-secret",
        )
        result = executor.session_grid_source(
            {"connection_id": "conn-1", "instance_id": "inst-1"},
            "national_cases",
            {"kind": "full", "page": 1},
        )
        assert len(result["cases"]) == 1
        assert result["cases"][0]["capability_tier"] == "full_operating_case"
        assert result["cases"][0]["allowed_actions"] == [
            "open_topology",
            "run_ac_powerflow",
            "claim_full_operating_case",
        ]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.mark.parametrize(
    "bad_reply",
    [
        ["not", "a", "dict"],
        "plain-string",
        42,
        {"structuredContent": ["not", "a", "dict"]},
        {"structuredContent": "not-a-dict"},
        {"structuredContent": {"status": "ok", "data": ["not", "a", "dict"]}},
        {"structuredContent": {"status": "ok", "data": 123}},
    ],
)
def test_rejects_non_dict_upstream_reply_shapes(bad_reply):
    access = _access_for("branch", [])
    access.client.call = AsyncMock(return_value=bad_reply)
    with pytest.raises(GatewayError) as exc_info:
        asyncio.run(case_page(access, {"kind": "branch", "page": 1}))
    assert str(exc_info.value) == "gateway_connection_input_invalid"


def test_progressive_catalog_resolves_exact_input_schema_and_filters_client_side():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    branch_match = dict(fixture["cases"]["branch"])
    branch_other = dict(
        fixture["cases"]["branch"],
        case_id="6666666666666666666666666666666666666666666666666666666666666666",
        grid="其他省网",
    )
    progressive_tool = {
        "name": "list_national_grid_cases",
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
        "progressive": {"tool_key": "list_national_grid_cases", "tool_contract_revision": "rev-1"},
    }
    exact_schema = {
        "type": "object",
        "properties": {
            "case_kind": {"type": "string"},
            "page_index": {"type": "integer"},
            "page_size": {"type": "integer"},
        },
    }
    catalog = {
        "tools": {"data_gateway_list_national_grid_cases": progressive_tool},
        "tool_hashes": {"data_gateway_list_national_grid_cases": "rev-1"},
        "progressive": {"version": "1"},
    }
    call_mock = AsyncMock(
        return_value={
            "structuredContent": {
                "status": "ok",
                "data": {
                    "schema": "national-grid-products/1",
                    "case_kind": "branch",
                    "cases": [branch_match, branch_other],
                    "next_page": None,
                },
            }
        }
    )
    exact_mock = AsyncMock(
        return_value={
            "data_gateway_list_national_grid_cases": {
                **progressive_tool,
                "inputSchema": exact_schema,
            }
        }
    )
    access = SimpleNamespace(
        catalog=catalog,
        client=SimpleNamespace(
            cached_exact_contracts=lambda names, cat: {},
            exact_contracts=exact_mock,
            call=call_mock,
        ),
    )

    page = asyncio.run(
        case_page(
            access,
            {"kind": "branch", "page": 1, "grid": "测试省网", "history_at": "2026-12-20T23:59:00+08:00"},
        )
    )
    exact_mock.assert_awaited_once_with(["data_gateway_list_national_grid_cases"], catalog)
    call_mock.assert_awaited_once_with(
        "data_gateway_list_national_grid_cases",
        {"case_kind": "branch", "page_index": 1, "page_size": 50},
        catalog,
    )
    assert page["server_filtered"] is False
    assert [row["case_id"] for row in page["cases"]] == [branch_match["case_id"]]


def test_duplicate_case_id_before_filter_strict_next_page_and_deep_copy():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    branch_match = dict(fixture["cases"]["branch"])
    dup_other_grid = dict(
        fixture["cases"]["branch"],
        case_id="7777777777777777777777777777777777777777777777777777777777777777",
        grid="其他省网",
    )
    access_dup = _access_for(
        "branch",
        [branch_match, dup_other_grid, dict(dup_other_grid)],
        schema_props={
            "case_kind": {"type": "string"},
            "page_index": {"type": "integer"},
            "page_size": {"type": "integer"},
        },
    )
    with pytest.raises(GatewayError):
        asyncio.run(case_page(access_dup, {"kind": "branch", "page": 1, "grid": "测试省网"}))

    with pytest.raises(GatewayError):
        asyncio.run(
            case_page(
                _access_for("branch", [branch_match], next_page=2.0),
                {"kind": "branch", "page": 1},
            )
        )

    source_row = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]["branch"]
    page = asyncio.run(case_page(_access_for("branch", [source_row]), {"kind": "branch", "page": 1}))
    projected = page["cases"][0]
    projected["ends"].append("9999")
    projected["node_ids"].append("9999")
    projected["measured"][0][0] = -999.0
    assert source_row["preview"]["ends"] == ["1001", "1002"]
    assert source_row["preview"]["node_ids"] == ["2001", "2002"]
    assert source_row["preview"]["measured"][0][0] == 120.5


def test_station_equivalent_projection_capability_degradation_and_validation():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    se_row = dict(fixture["cases"]["station_equivalent"])

    # r38 gateway schema (without station_equivalent in enum) degrades gracefully:
    # omits station_equivalent from supported_case_kinds and rejects station_equivalent requests.
    r38_schema = {
        "case_kind": {"type": "string", "enum": ["topology", "branch", "section"]},
        "page_index": {"type": "integer"},
        "page_size": {"type": "integer"},
        "grid": {"type": "string"},
        "history_at": {"type": "string"},
    }
    r38_page = asyncio.run(
        case_page(
            _access_for("branch", [fixture["cases"]["branch"]], schema_props=r38_schema),
            {"kind": "branch", "page": 1},
        )
    )
    assert r38_page["supported_case_kinds"] == ["topology", "branch", "section"]
    assert "station_equivalent" not in r38_page["supported_case_kinds"]

    with pytest.raises(GatewayError):
        asyncio.run(
            case_page(
                _access_for("station_equivalent", [se_row], schema_props=r38_schema),
                {"kind": "station_equivalent", "page": 1},
            )
        )

    # Absent enum never advertises station_equivalent for ordinary kinds.
    no_enum_page = asyncio.run(
        case_page(_access_for("branch", [fixture["cases"]["branch"]]), {"kind": "branch", "page": 1})
    )
    assert no_enum_page["supported_case_kinds"] == ["topology", "branch", "section", "full"]

    # r39 gateway schema publishing station_equivalent in case_kind.enum advertises and projects it cleanly.
    r39_schema = {
        "case_kind": {"type": "string", "enum": ["topology", "branch", "section", "station_equivalent"]},
        "page_index": {"type": "integer"},
        "page_size": {"type": "integer"},
        "grid": {"type": "string"},
        "history_at": {"type": "string"},
    }
    r39_page = asyncio.run(
        case_page(
            _access_for("station_equivalent", [se_row], schema_props=r39_schema, next_page=2),
            {"kind": "station_equivalent", "page": 1},
        )
    )
    assert "station_equivalent" in r39_page["supported_case_kinds"]
    assert r39_page["more"] is True
    projected = r39_page["cases"][0]
    assert projected["capability_tier"] == "station_equivalent_experiment"
    assert projected["allowed_actions"] == ["open_topology", "run_ac_powerflow"]
    assert "run_section_recalc" not in projected["allowed_actions"]
    assert "claim_full_operating_case" not in projected["allowed_actions"]
    assert projected["series_code"] == "SGAI-AH4"
    assert projected["series_version"] == "r39-v1"
    assert projected["reference_case"] is True
    assert projected["analysis"] == "station_equivalent_ac_replay"
    assert projected["model_ref"] == "grid:sgai-ah4"
    assert projected["preview"] == {
        "stations": ["站甲", "站乙", "站丙", "站丁"],
        "buses": 4,
        "lines": 6,
        "voltage_kv": 500,
        "boundaries": 27,
        "model_ref": "grid:sgai-ah4",
    }
    assert "ends" not in projected and "node_ids" not in projected

    # Validation rejects demo_only, real_power_flow_ready=True, empty stations, bad counts, and local paths.
    for bad in (
        {**se_row, "demo_only": True},
        {**se_row, "power_flow_ready": False},
        {**se_row, "real_power_flow_ready": True},
        {**se_row, "engines": []},
        {**se_row, "preview": {**se_row["preview"], "stations": []}},
        {**se_row, "preview": {**se_row["preview"], "stations": ["/Users/alice/station"]}},
        {**se_row, "preview": {**se_row["preview"], "buses": 0}},
        {**se_row, "preview": {**se_row["preview"], "lines": 0}},
        {**se_row, "preview": {**se_row["preview"], "voltage_kv": -500}},
        {**se_row, "preview": {**se_row["preview"], "boundaries": -1}},
        {**se_row, "limitations": ["参考 /Users/alice/secret.md"]},
        {**se_row, "limitations": ["见 ../design/doc.md"]},
    ):
        with pytest.raises(GatewayError):
            asyncio.run(
                case_page(
                    _access_for("station_equivalent", [bad], schema_props=r39_schema),
                    {"kind": "station_equivalent", "page": 1},
                )
            )


def test_live_r39_integer_series_version_model_scope_and_library_topology():
    fixture = json.loads(FIXTURE.read_text())
    r39_schema = {
        "case_kind": {"type": "string", "enum": ["topology", "branch", "section", "station_equivalent"]},
        "page_index": {"type": "integer"},
        "page_size": {"type": "integer"},
        "grid": {"type": "string"},
        "history_at": {"type": "string"},
    }
    se_live_row = {
        **fixture["cases"]["station_equivalent"],
        "series_version": 1,
        "model_scope": "四站500 kV单母线等值实验。未核实开关初态、高抗口径和外网响应，仅供交流潮流复核。",
    }
    se_live_row.pop("limitations", None)
    se_live_row["preview"] = {k: v for k, v in se_live_row["preview"].items() if k != "model_ref"}

    page = asyncio.run(
        case_page(
            _access_for("station_equivalent", [se_live_row], schema_props=r39_schema),
            {"kind": "station_equivalent", "page": 1},
        )
    )
    projected = page["cases"][0]
    assert projected["series_version"] == "1"
    assert projected["limitations"] == se_live_row["model_scope"]
    assert projected["allowed_actions"] == ["open_topology", "run_ac_powerflow"]

    # Live r38/r39 topology returns national-grid-library/1 with mounted_provinces and rejects grid/history_at args.
    calls = []

    class LibraryClient:
        async def call(self, name, args, catalog):
            calls.append(dict(args))
            if "grid" in args or "history_at" in args:
                return {"isError": True, "structuredContent": {"status": "error", "message": "按名称和历史分钟筛选需要 branch 或 section"}}
            return {
                "isError": False,
                "structuredContent": {
                    "status": "ok",
                    "data": {
                        "schema": "national-grid-library/1",
                        "mounted_provinces": [
                            {
                                "grid_id": "340000",
                                "name": "安徽电网",
                                "case_id": "a" * 64,
                                "level": "省级",
                                "observation_time": "2026-12-20T23:59:00+08:00",
                                "real_power_flow_ready": False,
                            },
                            {
                                "grid_id": "320000",
                                "name": "江苏电网",
                                "case_id": "b" * 64,
                                "level": "省级",
                                "observation_time": "2026-12-20T23:59:00+08:00",
                                "real_power_flow_ready": False,
                            },
                        ],
                        "grids": [],
                        "next_page": 2,
                        "total": 100,
                    },
                },
            }

    catalog = {
        "tools": {
            "data_gateway_list_national_grid_cases": {
                "name": "list_national_grid_cases",
                "annotations": {"readOnlyHint": True, "destructiveHint": False},
                "inputSchema": {"type": "object", "properties": r39_schema},
            }
        },
        "tool_hashes": {"data_gateway_list_national_grid_cases": "hash-1"},
    }
    access = SimpleNamespace(client=LibraryClient(), catalog=catalog)
    topo_page = asyncio.run(case_page(access, {"kind": "topology", "page": 1, "grid": "安徽电网"}))
    assert calls == [
        {"case_kind": "topology", "page_index": 1, "page_size": 50, "grid": "安徽电网"},
        {"case_kind": "topology", "page_index": 1, "page_size": 50},
    ]
    assert topo_page["server_filtered"] is False
    assert topo_page["more"] is False
    assert len(topo_page["cases"]) == 1
    assert topo_page["cases"][0]["model_ref"] == "grid:340000"
    assert topo_page["cases"][0]["grid"] == "安徽电网"
    assert topo_page["cases"][0]["allowed_actions"] == ["open_topology"]
