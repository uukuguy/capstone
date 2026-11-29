import json
from types import SimpleNamespace

import pytest

from grid_simulator.context_scope import SCOPE_FILE, require_context_scope


def test_scope_accepts_descendants_but_rejects_foreign_and_independent_models(tmp_path):
    (tmp_path / SCOPE_FILE).write_text(json.dumps({"schema": "grid-context-scope/1", "root_context_ref": "root"}))
    contexts = {
        "root": SimpleNamespace(context_ref="root", model_id="grid", parent_context_ref=None),
        "child": SimpleNamespace(context_ref="child", model_id="grid", parent_context_ref="root"),
        "foreign": SimpleNamespace(context_ref="foreign", model_id="other", parent_context_ref="root"),
        "unrelated": SimpleNamespace(context_ref="unrelated", model_id="grid", parent_context_ref=None),
    }
    store = SimpleNamespace(require=lambda reference: contexts[reference])
    require_context_scope(tmp_path, store, "analysis.run", {"context_ref": "child"})
    require_context_scope(tmp_path, store, "context.open", {"model_id": "grid"})
    for capability, arguments in (
        ("analysis.run", {"context_ref": "foreign"}),
        ("analysis.run", {"context_ref": "unrelated"}),
        ("context.open", {"model_id": "other"}),
        ("model.create", {}),
    ):
        with pytest.raises(ValueError):
            require_context_scope(tmp_path, store, capability, arguments)


@pytest.mark.parametrize("kind", ["bad-json", "wrong-schema", "symlink"])
def test_scope_rejects_invalid_host_configuration(tmp_path, kind):
    scope = tmp_path / SCOPE_FILE
    if kind == "symlink":
        scope.symlink_to(tmp_path / "missing")
    else:
        scope.write_text("{" if kind == "bad-json" else '{}')
    with pytest.raises(ValueError):
        require_context_scope(tmp_path, SimpleNamespace(), "environment.describe", {})


def test_scope_rejects_foreign_result_and_evidence_refs(tmp_path):
    from grid_simulator.evidence import canonical_json, fingerprint, write_json
    from grid_simulator.workspace import SimulatorWorkspace

    ws = SimulatorWorkspace(tmp_path)
    (tmp_path / SCOPE_FILE).write_text(json.dumps({"schema": "grid-context-scope/1", "root_context_ref": "root"}))
    contexts = {
        "root": SimpleNamespace(context_ref="root", model_id="grid", parent_context_ref=None),
        "child": SimpleNamespace(context_ref="child", model_id="grid", parent_context_ref="root"),
        "foreign": SimpleNamespace(context_ref="foreign", model_id="other", parent_context_ref=None),
    }
    store = SimpleNamespace(workspace=ws, require=lambda reference: contexts[reference])

    def write_result(context_ref: str) -> str:
        body = {
            "result_type": "analysis.operation",
            "operation": "powerflow.ac",
            "context_ref": context_ref,
            "revision_ref": "revision:sha256:" + "1" * 64,
            "datasets": {},
        }
        result_ref = "result:sha256:" + fingerprint(canonical_json(body))
        doc = {**body, "result_ref": result_ref}
        write_json(ws.result_document("result", result_ref.removeprefix("result:sha256:")), doc)
        return result_ref

    def write_evidence(context_ref: str) -> str:
        doc = {"context_ref": context_ref, "facts": []}
        payload = canonical_json(doc)
        digest = fingerprint(payload)
        ev_path = ws.root / "evidence" / "network-facts" / f"network-fact-{digest}.json"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        ev_path.write_text(payload, encoding="utf-8")
        return "evidence:sha256:" + digest

    child_res = write_result("child")
    foreign_res = write_result("foreign")
    child_ev = write_evidence("child")
    foreign_ev = write_evidence("foreign")

    require_context_scope(tmp_path, store, "result.dataset.query", {"result_ref": child_res})
    require_context_scope(tmp_path, store, "evidence.get", {"evidence_ref": child_ev})

    with pytest.raises(ValueError):
        require_context_scope(tmp_path, store, "result.dataset.query", {"result_ref": foreign_res})
    with pytest.raises(ValueError):
        require_context_scope(tmp_path, store, "result.compare", {"base_result_ref": child_res, "candidate_result_ref": foreign_res})
    with pytest.raises(ValueError):
        require_context_scope(tmp_path, store, "evidence.get", {"evidence_ref": foreign_ev})
