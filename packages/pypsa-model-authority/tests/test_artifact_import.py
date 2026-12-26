"""Bounded NetCDF artifact import and standalone AC power flow tests."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pypsa
import pytest

from pypsa_model_authority.operations import ModelCapabilityError, execute
from pypsa_model_authority.power_operations import OperationError, execute_operation
from pypsa_model_authority.references import verify_operation_evidence, verify_operation_result
from pypsa_model_authority.store import ModelStore, ModelStoreError


def _build_two_bus_net(*, load_p_mw: float = 10.0, load_q_mvar: float = 2.0) -> pypsa.Network:
    net = pypsa.Network()
    net.add("Bus", "b0", v_nom=220)
    net.add("Bus", "b1", v_nom=220)
    net.add("Generator", "g0", bus="b0", control="Slack", p_set=load_p_mw)
    net.add("Load", "d1", bus="b1", p_set=load_p_mw, q_set=load_q_mvar)
    net.add("Line", "l0", bus0="b0", bus1="b1", r=0.5, x=2.5, s_nom=100.0)
    return net


def _stage_pypsa_grant(
    root: Path,
    *,
    net: pypsa.Network | None = None,
    demo_only: bool = False,
    power_flow_ready: bool = True,
    real_power_flow_ready: bool = False,
    allow_demo: bool = False,
    symlink: bool = False,
    zipped: bool = False,
    extra_zip_members: dict[str, bytes] | None = None,
    authority: str = "pypsa-model-authority",
    binding_authority: str | None = None,
    binding_task_id: str = "t1",
    revoked: bool = False,
    expires_delta: timedelta = timedelta(minutes=10),
    tamper_object: bool = False,
    forged_grant_id: bool = False,
) -> tuple[str, str]:
    network = _build_two_bus_net() if net is None else net
    (root / "inputs" / "objects").mkdir(parents=True, exist_ok=True, mode=0o700)
    (root / "inputs" / "grants").mkdir(parents=True, exist_ok=True, mode=0o700)
    sample_nc = root / "inputs" / "objects" / "sample.nc"
    network.export_to_netcdf(sample_nc)
    nc_bytes = sample_nc.read_bytes()

    if zipped:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("model.nc", nc_bytes)
            for name, payload in (extra_zip_members or {}).items():
                archive.writestr(name, payload)
        raw = buf.getvalue()
        suffix = ".zip"
        sample_nc.unlink()
    else:
        raw = nc_bytes
        suffix = ".nc"

    sha = hashlib.sha256(raw).hexdigest()
    target = root / "inputs" / "objects" / f"{sha}{suffix}"
    if symlink:
        if zipped:
            backing = root / "inputs" / "objects" / "backing.zip"
            backing.write_bytes(raw)
            target.symlink_to(backing)
        else:
            target.symlink_to(sample_nc)
    else:
        if zipped:
            target.write_bytes(raw)
        else:
            sample_nc.rename(target)
        if tamper_object:
            corrupted = bytearray(raw)
            corrupted[-1] ^= 0xFF
            target.write_bytes(bytes(corrupted))

    binding = {
        "schema": "grid-model-input-binding/1",
        "task_id": binding_task_id,
        "attempt_id": "a1",
        "authority": authority if binding_authority is None else binding_authority,
    }
    (root / "application-model-input-binding.json").write_text(
        json.dumps(binding), encoding="utf-8"
    )
    grant: dict[str, object] = {
        "schema": "grid-model-input-grant/1",
        "task_id": "t1",
        "attempt_id": "a1",
        "authority": authority,
        "artifact_ref": "a" * 64,
        "bundle_sha256": sha,
        "bundle_bytes": len(raw),
        "engine": "pypsa",
        "engine_version": pypsa.__version__,
        "model_id": "gateway-case/test",
        "model_revision": "b" * 64,
        "scenario_revision": "c" * 64,
        "map_sha256": "d" * 64,
        "allow_demo": allow_demo,
        "quality": {
            "demo_only": demo_only,
            "power_flow_ready": power_flow_ready,
            "real_power_flow_ready": real_power_flow_ready,
        },
        "expires_at": (datetime.now(timezone.utc) + expires_delta).isoformat().replace("+00:00", "Z"),
        "revoked": revoked,
    }
    grant_id = hashlib.sha256(
        json.dumps(grant, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if forged_grant_id:
        grant_id = "f" * 64
    grant["input_ref"] = f"input:sha256:{grant_id}"
    (root / "inputs" / "grants" / f"{grant_id}.json").write_text(
        json.dumps(grant), encoding="utf-8"
    )
    return str(grant["input_ref"]), sha


def test_registered_grid_case_solver_verifies_real_two_bus_result(tmp_path: Path) -> None:
    from importlib.metadata import distribution

    entry, = distribution("pypsa-model-authority").entry_points.select(
        group="capstone.grid_case_solver.v1", name="pypsa"
    )
    source = tmp_path / "runs" / "run-1" / "domains" / "model"
    source.mkdir(parents=True, mode=0o700)
    input_ref, _ = _stage_pypsa_grant(source)
    receipt = entry.load()(workspace_dir=source, input_ref=input_ref, run_id="run-1")
    assert receipt["authority_ref"] == "registered:pypsa-model-authority"
    assert receipt["solver_status"] == "converged"
    assert receipt["metrics"]["bus_count"] == 2
    assert receipt["metrics"]["line_count"] == 1
    verified = verify_operation_result(source.parent / "operations", source, "run-1", receipt["run_ref"])
    assert verified.document["details"]["converged"] is True


def test_pypsa_artifact_import_and_ac_powerflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "runs" / "run-1" / "domains" / "model"
    target = source.parent / "operations"
    source.mkdir(parents=True, mode=0o700)
    target.mkdir(parents=True, mode=0o700)

    input_ref, bundle_sha = _stage_pypsa_grant(source)
    imported = execute("model.artifact.import", {"input_ref": input_ref}, source, run_id="run-1")
    assert imported["model_ref"].startswith("pypsa-model:sha256:")
    assert imported["result_ref"].startswith("pypsa-result:sha256:")
    assert imported["import_receipt_ref"].startswith("import-receipt:sha256:")
    assert imported["artifact_ref"] == "a" * 64
    assert imported["demo_only"] is False
    assert imported["power_flow_ready"] is True
    assert imported["real_power_flow_ready"] is False
    assert imported["quality"] == {
        "demo_only": False,
        "power_flow_ready": True,
        "real_power_flow_ready": False,
    }
    assert execute("model.artifact.import", {"input_ref": input_ref}, source, run_id="run-1") == imported

    source_store = ModelStore(source, run_id="run-1")
    revision = source_store.load_model(imported["model_ref"])
    assert revision["schema"] == "pypsa-model-revision/1.2"
    assert revision["source_kind"] == "granted-gateway-netcdf"
    assert revision["source_sha256"] == bundle_sha
    assert revision["source_object_relpath"] == f"imported/{bundle_sha}.nc"
    assert revision["artifact_ref"] == "a" * 64
    assert revision["model_id"] == "gateway-case/test"
    assert revision["model_revision"] == "b" * 64
    assert revision["scenario_revision"] == "c" * 64
    assert revision["map_sha256"] == "d" * 64
    assert revision["pypsa_version"] == pypsa.__version__

    # Inspect, validate, and topology work on v1.2 revisions.
    inspected = execute("model.inspect", {"model_ref": imported["model_ref"]}, source, run_id="run-1")
    assert inspected["component_counts"]["Bus"] == 2
    validated = execute("model.validate", {"model_ref": imported["model_ref"]}, source, run_id="run-1")
    assert validated["valid"] is True
    topology = execute("model.topology", {"model_ref": imported["model_ref"]}, source, run_id="run-1")
    assert len(topology["buses"]) == 2

    # Standalone AC power flow must NOT invoke optimization.
    from pypsa.optimization.optimize import OptimizationAccessor

    def no_optimize(*_args, **_kwargs):
        pytest.fail("operations.ac_powerflow must not call network.optimize")

    monkeypatch.setattr(OptimizationAccessor, "__call__", no_optimize)

    result = execute_operation(
        "operations.ac_powerflow",
        {"model_ref": imported["model_ref"]},
        target,
        source,
        run_id="run-1",
    )
    assert result["converged"] is True
    assert result["status"] == "ok"
    assert result["condition"] == "converged"
    assert result["objective_kind"] == "not_applicable"
    assert result["objective"] is None
    assert "b1" in result["bus_voltage_pu"]
    assert "l0" in result["line_active_power_mw"]
    assert "l0" in result["line_reactive_power_mvar"]
    assert result["bus_voltage_pu"]["b1"][0] == pytest.approx(1.0, abs=0.05)

    verified = verify_operation_result(target, source, "run-1", result["result_ref"])
    assert verified.document["formulation"] == "standalone-ac-power-flow/1.0"
    assert verified.document["solver"]["name"] == "pypsa-ac-pf"
    assert verified.document["details"]["converged"] is True
    assert "b1" in verified.document["details"]["bus_voltage_pu"]
    verify_operation_evidence(target, source, "run-1", result["evidence_refs"][0])


def test_pypsa_artifact_import_supports_bounded_zip_with_single_nc(tmp_path: Path) -> None:
    source = tmp_path / "runs" / "run-zip" / "domains" / "model"
    target = source.parent / "operations"
    source.mkdir(parents=True, mode=0o700)
    target.mkdir(parents=True, mode=0o700)

    input_ref, _ = _stage_pypsa_grant(source, zipped=True)
    imported = execute("model.artifact.import", {"input_ref": input_ref}, source, run_id="run-zip")
    assert imported["model_ref"].startswith("pypsa-model:sha256:")

    result = execute_operation(
        "operations.ac_powerflow",
        {"model_ref": imported["model_ref"]},
        target,
        source,
        run_id="run-zip",
    )
    assert result["converged"] is True
    assert "b1" in result["bus_voltage_pu"]

    # Reject ZIP with multiple .nc members.
    source_multi = tmp_path / "runs" / "run-zip-bad" / "domains" / "model"
    source_multi.mkdir(parents=True, mode=0o700)
    bad_ref, _ = _stage_pypsa_grant(
        source_multi, zipped=True, extra_zip_members={"second.nc": b"CDF\x01extra"},
    )
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": bad_ref}, source_multi, run_id="run-zip-bad")
    assert exc.value.code == "model_import_rejected"


def test_pypsa_artifact_import_rejects_demo_and_symlink(tmp_path: Path) -> None:
    ws_demo = tmp_path / "run-demo"
    ws_demo.mkdir(mode=0o700)
    demo_ref, _ = _stage_pypsa_grant(ws_demo, demo_only=True, allow_demo=False)
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": demo_ref}, ws_demo, run_id="run-demo")
    assert exc.value.code == "model_import_rejected"

    ws_sym = tmp_path / "run-sym"
    ws_sym.mkdir(mode=0o700)
    sym_ref, _ = _stage_pypsa_grant(ws_sym, symlink=True)
    with pytest.raises(ModelCapabilityError) as exc2:
        execute("model.artifact.import", {"input_ref": sym_ref}, ws_sym, run_id="run-sym")
    assert exc2.value.code == "model_import_rejected"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"demo_only": True, "allow_demo": True, "power_flow_ready": True, "real_power_flow_ready": True},
        {"demo_only": False, "power_flow_ready": False, "real_power_flow_ready": True},
    ],
)
def test_pypsa_artifact_import_rejects_contradictory_quality(tmp_path: Path, kwargs: dict[str, object]) -> None:
    ws = tmp_path / "run-qual"
    ws.mkdir(mode=0o700)
    ref, _ = _stage_pypsa_grant(ws, **kwargs)
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": ref}, ws, run_id="run-qual")
    assert exc.value.code == "model_import_rejected"


def test_pypsa_artifact_import_rejects_tampered_sha256_and_post_import_tampering(tmp_path: Path) -> None:
    ws_tamper = tmp_path / "run-tamper"
    ws_tamper.mkdir(mode=0o700)
    tampered_ref, _ = _stage_pypsa_grant(ws_tamper, tamper_object=True)
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": tampered_ref}, ws_tamper, run_id="run-tamper")
    assert exc.value.code == "model_import_rejected"

    # Tampering or symlinking the persisted imported object after import is detected by ModelStore.
    source = tmp_path / "runs" / "run-post" / "domains" / "model"
    source.mkdir(parents=True, mode=0o700)
    ref, sha = _stage_pypsa_grant(source)
    imported = execute("model.artifact.import", {"input_ref": ref}, source, run_id="run-post")
    stored_nc = source / "imported" / f"{sha}.nc"
    original_bytes = stored_nc.read_bytes()
    stored_nc.write_bytes(original_bytes[:-1] + bytes([original_bytes[-1] ^ 0xFF]))
    store = ModelStore(source, run_id="run-post")
    with pytest.raises(ModelStoreError):
        store.load_model(imported["model_ref"])

    decoy = tmp_path / "decoy.nc"
    decoy.write_bytes(original_bytes)
    stored_nc.unlink()
    stored_nc.symlink_to(decoy)
    with pytest.raises(ModelStoreError):
        store.load_model(imported["model_ref"])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expires_delta": timedelta(minutes=-5)},
        {"revoked": True},
        {"authority": "grid-simulator"},
        {"binding_authority": "grid-simulator"},
        {"binding_task_id": "t-other"},
        {"forged_grant_id": True},
    ],
)
def test_pypsa_artifact_import_rejects_invalid_grant_lifecycle_and_binding(
    tmp_path: Path, kwargs: dict[str, object],
) -> None:
    ws = tmp_path / "run-grant-bad"
    ws.mkdir(mode=0o700)
    ref, _ = _stage_pypsa_grant(ws, **kwargs)
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": ref}, ws, run_id="run-grant-bad")
    assert exc.value.code == "model_import_rejected"


def test_ac_powerflow_rejects_non_convergence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "runs" / "run-nc" / "domains" / "model"
    target = source.parent / "operations"
    source.mkdir(parents=True, mode=0o700)
    target.mkdir(parents=True, mode=0o700)
    input_ref, _ = _stage_pypsa_grant(source)
    imported = execute("model.artifact.import", {"input_ref": input_ref}, source, run_id="run-nc")

    for bad_value in (False, float("nan")):
        def bad_pf(self, *args, _val=bad_value, **kwargs):
            return {"converged": pd.DataFrame([[_val]], index=self.snapshots, columns=["0"])}

        monkeypatch.setattr(pypsa.Network, "pf", bad_pf)
        with pytest.raises(OperationError) as exc:
            execute_operation(
                "operations.ac_powerflow",
                {"model_ref": imported["model_ref"]},
                target,
                source,
                run_id="run-nc",
            )
        assert exc.value.code == "ac_not_converged"
        assert not (target / "results").exists()


def test_ac_powerflow_bounds_large_network_payload(tmp_path: Path) -> None:
    net = pypsa.Network()
    bus_count = 140
    net.add("Bus", "b000", v_nom=220.0)
    net.add("Generator", "g000", bus="b000", control="Slack", p_set=10.0)
    for index in range(1, bus_count):
        bus_id = f"b{index:03d}"
        net.add("Bus", bus_id, v_nom=220.0)
        net.add("Load", f"d{index:03d}", bus=bus_id, p_set=0.1, q_set=0.02)
        net.add("Line", f"l{index:03d}", bus0="b000", bus1=bus_id, r=0.5, x=2.5, s_nom=100.0)

    source = tmp_path / "runs" / "run-large" / "domains" / "model"
    target = source.parent / "operations"
    source.mkdir(parents=True, mode=0o700)
    target.mkdir(parents=True, mode=0o700)
    input_ref, _ = _stage_pypsa_grant(source, net=net)
    imported = execute("model.artifact.import", {"input_ref": input_ref}, source, run_id="run-large")

    result = execute_operation(
        "operations.ac_powerflow",
        {"model_ref": imported["model_ref"]},
        target,
        source,
        run_id="run-large",
    )
    assert result["converged"] is True
    assert result["bus_count"] == 140
    assert result["line_count"] == 139
    assert result["snapshot_count"] == 1
    assert result["omitted_bus_count"] == 12
    assert result["omitted_line_count"] == 11
    assert result["omitted_snapshot_count"] == 0
    assert len(result["bus_voltage_pu"]) == 128
    assert len(result["line_active_power_mw"]) == 128
    assert len(result["line_reactive_power_mvar"]) == 128
    assert result["min_voltage_pu"] <= result["max_voltage_pu"]
    assert result["max_line_loading_mw"] >= 0.0
    assert result["total_line_active_loss_mw"] >= 0.0

    loaded = ModelStore(target, run_id="run-large").load(result["result_ref"], "result")
    assert loaded["details"]["omitted_bus_count"] == 12
    assert loaded["details"]["omitted_line_count"] == 11
    verify_operation_result(target, source, "run-large", result["result_ref"])
    verify_operation_evidence(target, source, "run-large", result["evidence_refs"][0])


def test_ac_powerflow_rejects_not_power_flow_ready_and_demo_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_pf(*_args, **_kwargs):
        pytest.fail("AC power flow must reject ineligible models before running network.pf")

    monkeypatch.setattr(pypsa.Network, "pf", no_pf)

    # power_flow_ready=False
    source_nr = tmp_path / "runs" / "run-nr" / "domains" / "model"
    target_nr = source_nr.parent / "operations"
    source_nr.mkdir(parents=True, mode=0o700)
    target_nr.mkdir(parents=True, mode=0o700)
    ref_nr, _ = _stage_pypsa_grant(source_nr, power_flow_ready=False)
    imp_nr = execute("model.artifact.import", {"input_ref": ref_nr}, source_nr, run_id="run-nr")
    with pytest.raises(OperationError) as exc_nr:
        execute_operation(
            "operations.ac_powerflow",
            {"model_ref": imp_nr["model_ref"]},
            target_nr,
            source_nr,
            run_id="run-nr",
        )
    assert exc_nr.value.code == "model_not_power_flow_ready"
    assert not (target_nr / "results").exists()

    # demo_only=True (admitted with allow_demo=True, still blocked for operational AC power flow)
    source_demo = tmp_path / "runs" / "run-demo-pf" / "domains" / "model"
    target_demo = source_demo.parent / "operations"
    source_demo.mkdir(parents=True, mode=0o700)
    target_demo.mkdir(parents=True, mode=0o700)
    ref_demo, _ = _stage_pypsa_grant(source_demo, demo_only=True, allow_demo=True)
    imp_demo = execute("model.artifact.import", {"input_ref": ref_demo}, source_demo, run_id="run-demo-pf")
    with pytest.raises(OperationError) as exc_demo:
        execute_operation(
            "operations.ac_powerflow",
            {"model_ref": imp_demo["model_ref"]},
            target_demo,
            source_demo,
            run_id="run-demo-pf",
        )
    assert exc_demo.value.code == "demo_model_not_allowed"
    assert not (target_demo / "results").exists()
