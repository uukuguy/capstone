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

    failing_executor = SimpleNamespace(
        thread_gateway_publication=lambda saved: {
            "connection_id": saved["connection_id"],
            "identity": {"instance_id": "bound"},
        },
        session_grid_source=lambda binding, op, query: (_ for _ in ()).throw(
            PiHTTPFailure(503, {"protocol_code": "gateway_connection_input_invalid"})
        ),
    )
    app_fail = FastAPI()
    register_grid_source_routes(
        app_fail,
        executor_provider=lambda: failing_executor,
        authorize=lambda req: None,
        thread_service=service,
    )
    with TestClient(app_fail) as client:
        failed = client.post("/api/v1/threads/t1/grid-sources/data-gateway/cases", json={"kind": "branch", "page": 1})
        assert failed.status_code == 503
        assert failed.json()["detail"] == "grid_cases_unavailable"


@pytest.mark.parametrize(
    ("kind", "expected_tier", "expected_actions"),
    [
        ("topology", "topology_only", ["open_topology"]),
        ("branch", "local_experiment", ["open_topology", "run_ac_powerflow"]),
        ("section", "local_experiment", ["run_section_recalc"]),
        ("full", "full_operating_case", ["open_topology", "run_ac_powerflow", "claim_full_operating_case"]),
    ],
)
def test_projects_all_four_case_kinds_with_lean_actions(kind, expected_tier, expected_actions):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    row = dict(fixture["cases"][kind], extra_unprojected="drop-me")
    access = _access_for(kind, [row])
    page = asyncio.run(case_page(access, {"kind": kind, "page": 1, "grid": "测试省网"}))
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
