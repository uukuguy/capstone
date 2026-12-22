from __future__ import annotations

from pathlib import Path
import pytest

from capstone_agent.structural_context import checked_authority_references
from pypsa_agent.domain_tools import PypsaDomainToolService


def test_pypsa_domain_tool_service_catalog_invoke_and_diagram(tmp_path: Path) -> None:
    svc = PypsaDomainToolService(workspace_root=tmp_path)
    cat = svc.catalog("pypsa-business-cases", "1.0.0")
    assert cat["schema"] == "capstone-domain-tool-catalog/1"
    assert cat["implementation_family"] == "pypsa"
    assert "pypsa_model_open" in cat["tools"]
    assert "pypsa_ops_dispatch" in cat["tools"]
    assert "handoff_ref" not in cat["tools"]["pypsa_ops_dispatch"]["inputSchema"].get("required", [])

    with pytest.raises(KeyError):
        svc.catalog("unknown-pack", "1.0.0")

    management = {"schema": "capstone-structural-context/1", "work_scope": "work-" + "a" * 40}
    opened = svc.invoke(
        {
            "task_id": "task_1",
            "call_id": "call_open",
            "name": "pypsa_model_open",
            "arguments": {"catalog_id": "regional-six-bus"},
            "management": management,
        }
    )
    assert opened["ok"] is True
    open_refs = checked_authority_references(opened["authority_references"])
    model_ref = opened["result"]["model_ref"]

    dispatched = svc.invoke(
        {
            "task_id": "task_1",
            "call_id": "call_dispatch",
            "name": "pypsa_ops_dispatch",
            "arguments": {"reference": model_ref},
            "management": management,
        }
    )
    assert dispatched["ok"] is True
    dispatch_refs = checked_authority_references(dispatched["authority_references"])
    assert dispatch_refs["result_refs"]

    view = svc.project_task_view({"management": management, "references": [open_refs, dispatch_refs]})
    assert view["schema"] == "capstone-network-view/2.0"
    assert view["diagram"]["model"]["id"] == "regional-six-bus"
    assert len(view["diagram"]["buses"]) == 6
    assert len(view["diagram"]["branches"]) == 7
