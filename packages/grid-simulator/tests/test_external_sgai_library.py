from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandapower as pp
import pytest

from grid_simulator.engine import Pandapower340Engine
from grid_simulator.model_catalog import ModelCatalogError, load_external_model_catalog
from grid_simulator.models import ModelRegistry
from grid_simulator.operations import dispatch
from grid_simulator.protocol import GridCapabilityRequest
from grid_simulator.workspace import SimulatorWorkspace


def _sample_sgai_network_json() -> str:
    net = pp.create_empty_network(name="SGAI-TEST4", sn_mva=100, f_hz=50)
    b0 = pp.create_bus(net, 500, name="敬亭站")
    b1 = pp.create_bus(net, 500, name="宣城站")
    pp.create_ext_grid(net, b0, vm_pu=1.02, name="敬亭平衡")
    pp.create_line_from_parameters(
        net, b0, b1, length_km=50.0, r_ohm_per_km=0.02, x_ohm_per_km=0.28, c_nf_per_km=12.0, max_i_ka=float("nan"), name="敬宣线"
    )
    pp.create_load(net, b1, p_mw=120.0, q_mvar=20.0, name="宣城负荷")
    return pp.to_json(net)


def _write_library(root: Path, *, tamper: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    payload = _sample_sgai_network_json().encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    (root / "SGAI-TEST4.json").write_bytes(payload if not tamper else payload + b" ")
    manifest = {
        "schema": "capstone-grid-model-library/1",
        "engine": "pandapower",
        "engine_version": "3.4.0",
        "models": [
            {
                "model_id": "SGAI-TEST4",
                "title": "SGAI-TEST4 · 测试等值算例",
                "aliases": ["SGAI-TEST4", "测试等值算例"],
                "source": "sgai:SGAI-TEST4",
                "catalog_group": "SGAI",
                "file": "SGAI-TEST4.json",
                "sha256": digest,
                "observation_time": "2026-12-18T12:38:00+08:00",
                "scope_note": "两站等值实验，未核实热稳限值。",
            }
        ],
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return root


def test_empty_library_dir_returns_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAPSTONE_GRID_MODEL_LIBRARY_DIR", str(tmp_path))
    assert load_external_model_catalog() == ()


def test_tampered_sgai_asset_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_library(tmp_path, tamper=True)
    monkeypatch.setenv("CAPSTONE_GRID_MODEL_LIBRARY_DIR", str(tmp_path))
    with pytest.raises(ModelCatalogError, match="digest mismatch"):
        load_external_model_catalog()


def test_external_sgai_preset_runs_open_diagram_and_ac_powerflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = _write_library(tmp_path / "library")
    monkeypatch.setenv("CAPSTONE_GRID_MODEL_LIBRARY_DIR", str(library))

    engine = Pandapower340Engine()
    registry = ModelRegistry(engine)
    model = registry.get("SGAI-TEST4")
    assert model.catalog_group == "SGAI"
    assert model.scope_note == "两站等值实验，未核实热稳限值。"
    assert registry.operator_diagram_unavailable_reason("SGAI-TEST4") is None

    workspace = tmp_path / "workspace"
    listed = dispatch(GridCapabilityRequest(request_id="req-1", capability="model.list", arguments={}), workspace)
    assert listed.ok and listed.result is not None
    sgai_row = next(row for row in listed.result["models"] if row["model"] == "SGAI-TEST4")
    assert sgai_row["catalog_group"] == "SGAI"
    assert sgai_row["source"] == "sgai:SGAI-TEST4"

    opened = dispatch(
        GridCapabilityRequest(request_id="req-2", capability="context.open", arguments={"model_id": "SGAI-TEST4"}), workspace
    )
    assert opened.ok and opened.result is not None
    assert opened.result["model"] == "SGAI-TEST4"
    assert opened.result["scope_note"] == "两站等值实验，未核实热稳限值。"
    assert opened.result["counts"]["buses"] == 2

    diagram = dispatch(
        GridCapabilityRequest(request_id="req-3", capability="operator.diagram.get", arguments={"context_ref": opened.result["context_ref"]}),
        workspace,
    )
    assert diagram.ok and diagram.result is not None
    assert len(diagram.result["buses"]) == 2
    assert len(diagram.result["branches"]) == 1

    pf = dispatch(
        GridCapabilityRequest(request_id="req-4", capability="analysis.powerflow.ac.run", arguments={"context_ref": opened.result["context_ref"]}),
        workspace,
    )
    assert pf.ok and pf.result is not None
    assert pf.result["converged"] is True
