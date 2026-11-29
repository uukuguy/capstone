from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def _invoke(tmp_path: Path, request: object) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.pop("POLARS_MAX_THREADS", None)
    return subprocess.run(
        [sys.executable, "-m", "pypsa_model_authority.cli", "request",
         "--workspace", str(tmp_path / "authority"), "--run-id", "run-one"],
        input=json.dumps(request) + "\n", text=True, capture_output=True,
        timeout=30, check=False, env=environment,
    )


def test_cli_emits_one_protocol_object_for_real_open_and_invalid_request(tmp_path: Path) -> None:
    request = {
        "protocol": "pypsa-model-capability", "protocol_version": "1.0",
        "request_id": "req-1", "capability": "model.open",
        "arguments": {"catalog_id": "two-bus"},
    }
    opened = _invoke(tmp_path, request)
    assert opened.returncode == 0, opened.stderr
    lines = opened.stdout.splitlines()
    assert len(lines) == 1
    response = json.loads(lines[0])
    assert response["request_id"] == "req-1" and response["ok"] is True
    assert response["result"]["model_ref"].startswith("pypsa-model:sha256:")

    malformed = _invoke(tmp_path, {**request, "protocol_version": "0.9"})
    assert malformed.returncode == 0
    error_lines = malformed.stdout.splitlines()
    assert len(error_lines) == 1
    assert json.loads(error_lines[0])["error"]["code"] == "invalid_request"


def test_plan_and_sector_clis_reject_missing_or_forged_handoff(tmp_path: Path) -> None:
    environment = dict(os.environ)
    environment.pop("POLARS_MAX_THREADS", None)
    cases = [
        ("pypsa_model_authority.plan_cli", "pypsa-planning-capability", "planning.capacity_expand"),
        ("pypsa_model_authority.sector_cli", "pypsa-sector-capability", "sector.hydrogen_balance"),
    ]
    for module, protocol, capability in cases:
        for bad_args, expected_code in [
            ({"model_ref": "pypsa-model:sha256:" + "0" * 64}, "invalid_arguments"),
            ({"reference": "pypsa-model:sha256:" + "0" * 64, "handoff_ref": "handoff:sha256:" + "0" * 64}, "invalid_handoff"),
        ]:
            proc = subprocess.run(
                [
                    sys.executable, "-m", module, "request",
                    "--workspace", str(tmp_path / "target"),
                    "--source-workspace", str(tmp_path / "source"),
                    "--run-id", "run-one",
                ],
                input=json.dumps({
                    "protocol": protocol,
                    "protocol_version": "1.0",
                    "request_id": "req-authz",
                    "capability": capability,
                    "arguments": bad_args,
                }) + "\n",
                text=True, capture_output=True, timeout=30, check=False, env=environment,
            )
            assert proc.returncode == 0, proc.stderr
            response = json.loads(proc.stdout.splitlines()[0])
            assert response["ok"] is False
            assert response["error"]["code"] == expected_code
