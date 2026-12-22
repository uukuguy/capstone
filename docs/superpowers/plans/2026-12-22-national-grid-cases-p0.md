# National Grid Cases (P0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the P0 real historical power-grid case discovery, `IEEE-39`-like opening, pandapower/PyPSA calculation loop, and Lean 4 + TLA+ formally verified control layer on top of Data Gateway r38+.

**Architecture:** Preserve Capstone's four ownership layers (`Application -> Domain Pack -> Kernel -> registered Authority`). Keep `capability-agent-kernel` strictly domain-neutral while reusing its `Work`, `WorkJournal`, `read_plan`, `Control.lean`, `Acceptance.lean`, and `Reference.lean` mechanisms; prove grid-case admission rules in `GridCasePolicy.lean` (generating shared Python + TypeScript finite tables) and verify multi-step switching/recovery/authority binding in `GridCase.tla` + replay.

**Tech Stack:** Python 3.12 (FastAPI, pytest, pandapower 3.4.0, PyPSA, uv), TypeScript + React 19 (Vitest, Vite), Lean 4.36.0 (`tools/harness_verification/`), TLA+ TLC 1.8.0 (`runs/verification/tla2tools.jar`).

## Global Constraints

- Design baseline: `docs/superpowers/specs/2026-12-22-national-grid-cases-design.md`.
- Preserve `Application -> Domain Pack -> Kernel -> registered Authority`; never put grid or gateway semantics in `packages/capability-agent-kernel/`.
- Never fabricate or fill missing/demo electrical parameters; `allow_demo` defaults to `False` everywhere.
- Never hardcode grid names, case lists, or timestamps; discover dynamically from the thread-bound Data Gateway.
- Never pass file paths, raw model bytes, or gateway credentials into model prompts or browser payloads.
- Separate upload/storage byte limits from processing/context budgets (`docs/superpowers/specs/2026-10-15-enterprise-design-final.md` §9).
- Every new Python module executed inside `general-pi` must be listed in `packages/capstone-agent/src/capstone_agent/general_pi_server.py` executor fingerprint sources.
- Online request paths never invoke Lean or TLC; they read generated finite decision tables and record replayable `WorkJournal` events.
- Non-release work targets `dev` via focused local verification and lightweight Linux PR CI; never trigger full release suites for feature PRs.

---

## File Structure

| Area | Files | Responsibility |
| --- | --- | --- |
| Formal Policy (Lean 4) | Create `tools/harness_verification/GridCasePolicy.lean`, `tools/harness_verification/grid_case_check.py`; generate `packages/capstone-agent/src/capstone_agent/grid_case_policy_generated.py`, `packages/capstone-app/src/gridCasePolicy.generated.json`; modify `Makefile` | Prove 8 admission theorems, verify negative fault mutations, generate identical Python/TS finite decision tables |
| Gateway Discovery & Filtering | Create `packages/capstone-agent/tests/fixtures/national_grid_cases/r38_cases.json`, `packages/capstone-agent/src/capstone_agent/grid_case_catalog.py`, `packages/capstone-agent/tests/test_grid_cases.py`; modify `packages/capstone-agent/src/capstone_agent/grid_source_http.py`, `packages/capstone-agent/src/capstone_agent/general_pi_server.py` | Session-bound `list_national_grid_cases` discovery, grid/type/timestamp filtering, quality validation, `allowed_actions` projection |
| Dynamic Model Workspace | Modify `packages/capstone-agent/src/capstone_agent/thread_model_workspace.py`, `packages/capstone-agent/tests/test_thread_model_workspace.py` | Optional immutable `source_case` (`capstone-gateway-case-entry/1`) on opened model entries, 100% compatible with `IEEE-39` / `PyPSA-39` |
| App Case Workspace & Directory | Create `packages/capstone-app/src/GridCaseWorkspace.tsx`, `packages/capstone-app/src/gridCases.css`, `packages/capstone-app/src/GridCaseWorkspace.test.tsx`, `packages/capstone-app/src/gridCasePolicy.ts`; modify `packages/capstone-app/src/ElectricalModelWorkspace.tsx`, `packages/capstone-app/src/ThreadModelDirectory.tsx`, `packages/capstone-app/src/ThreadWorkAdapter.tsx`, `packages/capstone-app/src/threadHttpTransport.ts` | Browse/filter real cases, enforce Lean-generated button states, open cases like `IEEE-39`, display authority-bound results |
| Host Artifact Broker & Section Recalc | Modify `packages/capstone-agent/src/capstone_agent/gateway_model_artifact.py`, `packages/capstone-agent/tests/test_gateway_model_artifact.py` | Stream `get_national_grid_case` + `read_national_grid_case` for pandapower ZIP & PyPSA NetCDF into `0700` task inputs; deterministic section recalculation |
| PyPSA Authority Import & AC PF | Create `packages/pypsa-model-authority/src/pypsa_model_authority/artifact_import.py`, `packages/pypsa-model-authority/tests/test_artifact_import.py`, `packages/pypsa-network-modeling-domain-pack/src/pypsa_network_modeling/resources/capabilities/model.artifact.import.json`, `packages/pypsa-power-operations-domain-pack/src/pypsa_power_operations/resources/capabilities/operations.ac_powerflow.json`; modify `packages/pypsa-model-authority/src/pypsa_model_authority/store.py`, `operations.py`, `power_operations.py` and PyPSA Domain Pack profiles | Bounded NetCDF import (`pypsa-model-revision/1.2`) and non-optimization AC power flow (`operations.ac_powerflow`) |
| State-Machine Wiring (`read_plan`) | Create `packages/capstone-agent/src/capstone_agent/grid_case_execution.py`, `packages/capstone-agent/tests/test_grid_case_execution.py`; modify `packages/capstone-agent/src/capstone_agent/grid_source_http.py`, `packages/capstone-app/src/ThreadModelPane.tsx` | Zero-wake deterministic `read_plan` open/import/solve/recalc, `Reference.lean` recall/refresh reuse, result projection |
| Formal State Machine (TLA+) | Create `tools/harness_verification/GridCase.tla`, `tools/harness_verification/GridCase.cfg`, `tools/harness_verification/grid_case_replay.py`; modify `tools/harness_verification/check.py` | Model check GC1–GC6 + replay 6 single-fault counterexamples against real Python/WorkJournal/`electricalElementMap` |

---

### Task 1: Lean 4 Capability Admission Spec and Generated Policy Tables

**Files:**
- Create: `tools/harness_verification/GridCasePolicy.lean`
- Create: `tools/harness_verification/grid_case_check.py`
- Create (generated): `packages/capstone-agent/src/capstone_agent/grid_case_policy_generated.py`
- Create (generated): `packages/capstone-app/src/gridCasePolicy.generated.json`
- Modify: `Makefile:259-265`
- Modify: `packages/capstone-agent/src/capstone_agent/general_pi_server.py:4572-4582`

**Interfaces:**
- Consumes: `tools/harness_verification/lean_check.py` (`checked_source`, `lean_binary`, `reject_mutations`, `verify_proofs`).
- Produces:
  - Python: `capstone_agent.grid_case_policy_generated.admit_case_action(gateway_bound: bool, case_kind: str, demo_only: bool, power_flow_ready: bool, real_power_flow_ready: bool, allow_demo: bool, engine_declared: bool, engine_admitted: bool, action: str) -> bool` and `GRID_CASE_POLICY` in `grid_case_policy_generated.py`.
  - Frontend JSON: `packages/capstone-app/src/gridCasePolicy.generated.json` keyed by `"<bound>|<kind>|<demo>|<pf>|<realPf>|<allowDemo>|<declared>|<admitted>|<action>" -> boolean`.

- [ ] **Step 1: Write `tools/harness_verification/GridCasePolicy.lean` with all 7 theorems**

```lean
import Std
set_option autoImplicit false

namespace GridCasePolicy

inductive CaseKind where
  | topology | branch | section | full
  deriving Repr, DecidableEq

inductive CaseAction where
  | open_topology | run_ac_powerflow | run_section_recalc | claim_full_operating_case
  deriving Repr, DecidableEq

def qualityConsistent (demoOnly pfReady realPfReady : Bool) : Bool :=
  !realPfReady || (pfReady && !demoOnly)

def demoPermitted (demoOnly allowDemo : Bool) : Bool :=
  !demoOnly || allowDemo

def admitCaseAction
    (gatewayBound : Bool)
    (kind : CaseKind)
    (demoOnly pfReady realPfReady allowDemo engineDeclared engineAdmitted : Bool)
    (action : CaseAction) : Bool :=
  if !gatewayBound then false
  else if !demoPermitted demoOnly allowDemo then false
  else if !qualityConsistent demoOnly pfReady realPfReady then false
  else
    match action with
    | .open_topology =>
        match kind with
        | .topology | .branch | .full => true
        | .section => false
    | .run_ac_powerflow =>
        match kind with
        | .branch | .full => pfReady && engineDeclared && engineAdmitted
        | .topology | .section => false
    | .run_section_recalc =>
        kind == .section
    | .claim_full_operating_case =>
        kind == .full && realPfReady && !demoOnly

theorem unboundDenied (k : CaseKind) (d p r a ed ea : Bool) (act : CaseAction) :
    admitCaseAction false k d p r a ed ea act = false := by
  cases k <;> cases act <;> rfl

theorem demoBlockedByDefault (b : Bool) (k : CaseKind) (p r ed ea : Bool) (act : CaseAction) :
    admitCaseAction b k true p r false ed ea act = false := by
  cases b <;> cases k <;> cases p <;> cases r <;> cases ed <;> cases ea <;> cases act <;> decide

theorem contradictoryQualityBlocked
    (b : Bool) (k : CaseKind) (d p a ed ea : Bool) (act : CaseAction)
    (h : p = false ∨ d = true) :
    admitCaseAction b k d p true a ed ea act = false := by
  rcases h with rfl | rfl <;>
    cases b <;> cases k <;> cases d <;> cases a <;> cases ed <;> cases ea <;> cases act <;> decide

theorem topologyCannotSolve (b d p r a ed ea : Bool) :
    admitCaseAction b .topology d p r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b .topology d p r a ed ea .claim_full_operating_case = false ∧
    admitCaseAction true .topology false false false false false false .open_topology = true := by
  refine ⟨?_, ?_, rfl⟩ <;>
    cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

theorem notPowerFlowReadyCannotSolve (b : Bool) (k : CaseKind) (d r a ed ea : Bool) :
    admitCaseAction b k d false r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b k d false r a ed ea .claim_full_operating_case = false := by
  refine ⟨?_, ?_⟩ <;>
    cases b <;> cases k <;> cases d <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

theorem sectionOnlyRecalc (b d p r a ed ea : Bool) :
    admitCaseAction b .section d p r a ed ea .run_ac_powerflow = false ∧
    admitCaseAction b .section d p r a ed ea .claim_full_operating_case = false ∧
    admitCaseAction true .section false false false false false false .run_section_recalc = true := by
  refine ⟨?_, ?_, rfl⟩ <;>
    cases b <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;> decide

theorem localExperimentNoOverclaim (b : Bool) (k : CaseKind) (d p a ed ea : Bool) :
    admitCaseAction b k d p false a ed ea .claim_full_operating_case = false := by
  cases b <;> cases k <;> cases d <;> cases p <;> cases a <;> cases ed <;> cases ea <;> decide

theorem engineMustMatchBothSides (b : Bool) (k : CaseKind) (d p r a ed ea : Bool)
    (h : admitCaseAction b k d p r a ed ea .run_ac_powerflow = true) :
    ed = true ∧ ea = true ∧ p = true ∧ b = true := by
  cases b <;> cases k <;> cases d <;> cases p <;> cases r <;> cases a <;> cases ed <;> cases ea <;>
    simp_all [admitCaseAction, demoPermitted, qualityConsistent]

end GridCasePolicy

#print axioms GridCasePolicy.unboundDenied
#print axioms GridCasePolicy.demoBlockedByDefault
#print axioms GridCasePolicy.contradictoryQualityBlocked
#print axioms GridCasePolicy.topologyCannotSolve
#print axioms GridCasePolicy.notPowerFlowReadyCannotSolve
#print axioms GridCasePolicy.sectionOnlyRecalc
#print axioms GridCasePolicy.localExperimentNoOverclaim
#print axioms GridCasePolicy.engineMustMatchBothSides

def kindName : GridCasePolicy.CaseKind → String
  | .topology => "topology"
  | .branch => "branch"
  | .section => "section"
  | .full => "full"

def actionName : GridCasePolicy.CaseAction → String
  | .open_topology => "open_topology"
  | .run_ac_powerflow => "run_ac_powerflow"
  | .run_section_recalc => "run_section_recalc"
  | .claim_full_operating_case => "claim_full_operating_case"

def main : IO Unit := do
  let kinds : List GridCasePolicy.CaseKind := [.topology, .branch, .section, .full]
  let actions : List GridCasePolicy.CaseAction :=
    [.open_topology, .run_ac_powerflow, .run_section_recalc, .claim_full_operating_case]
  for b in [false, true] do
    for k in kinds do
      for d in [false, true] do
        for p in [false, true] do
          for r in [false, true] do
            for a in [false, true] do
              for ed in [false, true] do
                for ea in [false, true] do
                  for act in actions do
                    let ok := GridCasePolicy.admitCaseAction b k d p r a ed ea act
                    IO.println s!"{b}|{kindName k}|{d}|{p}|{r}|{a}|{ed}|{ea}|{actionName act}={ok}"
```

- [ ] **Step 2: Write `tools/harness_verification/grid_case_check.py` (verifier + mutation gate + Python/JSON table generator)**

```python
"""Check and generate the shared national-grid-case admission tables from Lean."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import subprocess

from lean_check import checked_source, lean_binary, reject_mutations, verify_proofs

SPEC = Path(__file__).with_name("GridCasePolicy.lean").resolve()
PY_TABLE = SPEC.parents[2] / "packages/capstone-agent/src/capstone_agent/grid_case_policy_generated.py"
APP_TABLE = SPEC.parents[2] / "packages/capstone-app/src/gridCasePolicy.generated.json"
KINDS = ("topology", "branch", "section", "full")
ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc", "claim_full_operating_case")
THEOREMS = {
    "unboundDenied",
    "demoBlockedByDefault",
    "contradictoryQualityBlocked",
    "topologyCannotSolve",
    "notPowerFlowReadyCannotSolve",
    "sectionOnlyRecalc",
    "localExperimentNoOverclaim",
    "engineMustMatchBothSides",
}


def render_python(table: dict[str, bool]) -> str:
    entries = []
    for key, value in table.items():
        b, k, d, p, r, a, ed, ea, act = key.split("|")
        tuple_key = (
            b == "true", k, d == "true", p == "true", r == "true",
            a == "true", ed == "true", ea == "true", act,
        )
        entries.append(f"    {tuple_key!r}: {value!r},")
    return "\n".join([
        '"""Generated by tools/harness_verification/grid_case_check.py from GridCasePolicy.lean."""',
        "",
        "GRID_CASE_POLICY: dict[tuple[bool, str, bool, bool, bool, bool, bool, bool, str], bool] = {",
        *entries,
        "}",
        "",
        "",
        "def admit_case_action(",
        "    gateway_bound: bool,",
        "    case_kind: str,",
        "    demo_only: bool,",
        "    power_flow_ready: bool,",
        "    real_power_flow_ready: bool,",
        "    allow_demo: bool,",
        "    engine_declared: bool,",
        "    engine_admitted: bool,",
        "    action: str,",
        ") -> bool:",
        "    return bool(",
        "        GRID_CASE_POLICY.get(",
        "            (",
        "                bool(gateway_bound),",
        "                case_kind,",
        "                bool(demo_only),",
        "                bool(power_flow_ready),",
        "                bool(real_power_flow_ready),",
        "                bool(allow_demo),",
        "                bool(engine_declared),",
        "                bool(engine_admitted),",
        "                action,",
        "            ),",
        "            False,",
        "        )",
        "    )",
        "",
    ])


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    lean, source = lean_binary(), checked_source(SPEC)
    output = subprocess.check_output([lean, "--run", str(SPEC)], text=True, timeout=60)
    rows = verify_proofs(output.splitlines(), "GridCasePolicy", THEOREMS)
    expected_keys = [
        f"{b}|{k}|{d}|{p}|{r}|{a}|{ed}|{ea}|{act}"
        for b, k, d, p, r, a, ed, ea, act in product(
            ("false", "true"), KINDS, ("false", "true"), ("false", "true"),
            ("false", "true"), ("false", "true"), ("false", "true"), ("false", "true"), ACTIONS,
        )
    ]
    if len(rows) != len(expected_keys):
        raise AssertionError(f"Expected {len(expected_keys)} rows, got {len(rows)}")
    table: dict[str, bool] = {}
    for expected_key, line in zip(expected_keys, rows, strict=True):
        key, sep, raw_val = line.partition("=")
        if sep != "=" or key != expected_key or raw_val not in ("false", "true"):
            raise AssertionError(f"Unexpected policy row: {line}")
        table[key] = raw_val == "true"

    reject_mutations(lean, source, [
        ("unboundDenied", "if !gatewayBound then false", "if false then false"),
        ("demoBlockedByDefault", "!demoOnly || allowDemo", "true"),
        ("contradictoryQualityBlocked", "!realPfReady || (pfReady && !demoOnly)", "true"),
        ("topologyCannotSolve", "| .topology | .section => false", "| .section => false\n        | .topology => true"),
        ("notPowerFlowReadyCannotSolve", "pfReady && engineDeclared && engineAdmitted", "engineDeclared && engineAdmitted"),
        ("sectionOnlyRecalc", "kind == .section", "true"),
        ("localExperimentNoOverclaim", "kind == .full && realPfReady && !demoOnly", "kind == .full && !demoOnly"),
        ("engineMustMatchBothSides", "pfReady && engineDeclared && engineAdmitted", "pfReady && engineDeclared"),
    ], "GridCasePolicy")

    py_text = render_python(table)
    app_text = json.dumps(table, indent=2) + "\n"
    if args.write:
        PY_TABLE.write_text(py_text, encoding="utf-8")
        APP_TABLE.write_text(app_text, encoding="utf-8")
    if not PY_TABLE.exists() or PY_TABLE.read_text(encoding="utf-8") != py_text:
        raise AssertionError("Python grid_case_policy_generated.py differs from Lean")
    if not APP_TABLE.exists() or APP_TABLE.read_text(encoding="utf-8") != app_text:
        raise AssertionError("App gridCasePolicy.generated.json differs from Lean")
    print(f"Verified 8 GridCasePolicy theorems, 8 fault mutations, and {len(table)} decisions.")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run check in read-only mode first to confirm it fails before generation**

Run: `uv run --project packages/capstone-agent python tools/harness_verification/grid_case_check.py`
Expected: FAIL with `AssertionError: Python grid_case_policy_generated.py differs from Lean` (proving theorems and mutations pass before tables exist).

- [ ] **Step 4: Generate tables, wire into `Makefile` and `general_pi_server.py` fingerprint sources**

Run: `uv run --project packages/capstone-agent python tools/harness_verification/grid_case_check.py --write`
Expected: `Verified 8 GridCasePolicy theorems, 8 fault mutations, and 2048 decisions.`

Update `Makefile` under `check-harness-lean:` to append:
```makefile
	uv run --project packages/capstone-agent python tools/harness_verification/grid_case_check.py
```

Add `'grid_case_policy_generated.py'` to the executor fingerprint list in `packages/capstone-agent/src/capstone_agent/general_pi_server.py:4572-4582`.

- [ ] **Step 5: Run `make check-harness-lean` and commit**

Run: `make check-harness-lean`
Expected: PASS (all existing Lean checks + `GridCasePolicy` pass).

```bash
git add tools/harness_verification/GridCasePolicy.lean tools/harness_verification/grid_case_check.py \
  packages/capstone-agent/src/capstone_agent/grid_case_policy_generated.py \
  packages/capstone-app/src/gridCasePolicy.generated.json \
  Makefile packages/capstone-agent/src/capstone_agent/general_pi_server.py
git commit -m "Verify national grid case capability policy in Lean 4 and generate shared tables"
```

---

### Task 2: r38 Contract Fixtures and Upgraded Session-Bound Case Discovery (`grid_case_catalog.py`)

**Files:**
- Create: `packages/capstone-agent/tests/fixtures/national_grid_cases/r38_cases.json`
- Create: `packages/capstone-agent/src/capstone_agent/grid_case_catalog.py`
- Create: `packages/capstone-agent/tests/test_grid_cases.py`
- Modify: `packages/capstone-agent/src/capstone_agent/grid_source_http.py:810-821`
- Modify: `packages/capstone-agent/src/capstone_agent/general_pi_server.py:3415-3425` and `4572-4582`

**Interfaces:**
- Consumes: `capstone_agent.grid_case_policy_generated.admit_case_action`, `capstone_agent.data_gateway_mcp.GatewayError`, `capstone_agent.grid_source_topology.EXCHANGE_SECONDS`.
- Produces:
  - `case_page(access, args, *, admitted_engines=("pandapower", "pypsa")) -> dict`: validates `args` (`kind` in `("topology", "branch", "section", "full")`, `page` int `1..10000`, optional `grid`, optional `history_at`), verifies `list_national_grid_cases` read-only hash, projects each case with `capability_tier` (`"topology_only" | "local_experiment" | "full_operating_case"`) and `allowed_actions` derived from `admit_case_action`.
  - HTTP route: `POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases` (session-only; `404` without `thread_id`, `409` if unbound).

- [ ] **Step 1: Reconcile r38 tool schemas (pre-flight gate) and save sanitized contract fixture**

Before coding `grid_case_catalog.py`, confirm the live r38 schemas for `list_national_grid_cases`, `get_national_grid_case`, and `read_national_grid_case` via an authorized session (or user-provided sanitized schema JSON) and save sanitized representative examples (`topology`, `branch`, `section`, `full`) in `packages/capstone-agent/tests/fixtures/national_grid_cases/r38_cases.json`:

```json
{
  "schema": "national-grid-products/1",
  "cases": {
    "topology": {
      "case_id": "1111111111111111111111111111111111111111111111111111111111111111",
      "name": "测试省网 220kV 拓扑模型",
      "grid": "测试省网",
      "kind": "topology",
      "observation_time": "2026-12-20T23:59:00+08:00",
      "demo_only": false,
      "power_flow_ready": false,
      "real_power_flow_ready": false,
      "engines": [],
      "preview": {"model_ref": "grid:test-province", "station_count": 12, "branch_count": 28}
    },
    "branch": {
      "case_id": "2222222222222222222222222222222222222222222222222222222222222222",
      "name": "测试省网 220kV 线路甲",
      "grid": "测试省网",
      "kind": "branch",
      "observation_time": "2026-12-20T23:59:00+08:00",
      "demo_only": false,
      "power_flow_ready": true,
      "real_power_flow_ready": false,
      "engines": ["pandapower", "pypsa"],
      "preview": {
        "ends": ["1001", "1002"],
        "node_ids": ["2001", "2002"],
        "vn_kv": 220,
        "measured": [[120.5, 18.2, 320.1, 224.8], [-118.9, -15.0, 318.4, 221.3]]
      }
    },
    "section": {
      "case_id": "3333333333333333333333333333333333333333333333333333333333333333",
      "name": "测试断面甲",
      "grid": "测试省网",
      "kind": "section",
      "observation_time": "2026-12-20T23:59:00+08:00",
      "demo_only": false,
      "power_flow_ready": false,
      "real_power_flow_ready": false,
      "engines": [],
      "preview": {"member_count": 3, "reported": 412.6}
    },
    "full": {
      "case_id": "4444444444444444444444444444444444444444444444444444444444444444",
      "name": "测试省网 完整历史断面",
      "grid": "测试省网",
      "kind": "full",
      "observation_time": "2026-12-20T23:59:00+08:00",
      "demo_only": false,
      "power_flow_ready": true,
      "real_power_flow_ready": true,
      "engines": ["pandapower", "pypsa"],
      "preview": {"bus_count": 120, "branch_count": 185, "model_ref": "grid:test-province"}
    }
  }
}
```

- [ ] **Step 2: Write failing tests in `packages/capstone-agent/tests/test_grid_cases.py`**

```python
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from capstone_agent.grid_case_catalog import case_page, GatewayError
from capstone_agent.grid_source_http import register_grid_source_routes

FIXTURE = Path(__file__).parent / "fixtures/national_grid_cases/r38_cases.json"


def _access_for(kind: str, rows: list[dict], *, next_page=None, read_only=True):
    tool = {
        "name": "list_national_grid_cases",
        "annotations": {"readOnlyHint": read_only, "destructiveHint": False},
        "inputSchema": {
            "type": "object",
            "properties": {
                "case_kind": {"type": "string"},
                "page_index": {"type": "integer"},
                "page_size": {"type": "integer"},
                "grid": {"type": "string"},
                "history_at": {"type": "string"},
            },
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
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_grid_cases.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'capstone_agent.grid_case_catalog'`).

- [ ] **Step 4: Implement `grid_case_catalog.py`, wire `grid_source_http.py` and `general_pi_server.py`**

Create `packages/capstone-agent/src/capstone_agent/grid_case_catalog.py`:

```python
"""Read-only case discovery and capability projection on an authorized thread gateway."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import math
import re

from .data_gateway_mcp import GatewayError
from .grid_case_policy_generated import admit_case_action
from .grid_source_topology import EXCHANGE_SECONDS

CASE_KINDS = ("topology", "branch", "section", "full")
KNOWN_ENGINES = ("pandapower", "pypsa")
ALL_ACTIONS = ("open_topology", "run_ac_powerflow", "run_section_recalc", "claim_full_operating_case")


def _require(condition: bool) -> None:
    if not condition:
        raise GatewayError("gateway_connection_input_invalid")


def _number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _timestamp(raw: object) -> str:
    _require(isinstance(raw, str) and 0 < len(raw) <= 64)
    stamp = datetime.fromisoformat(raw)
    _require(
        stamp.utcoffset() == timedelta(hours=8)
        and stamp.second == 0
        and stamp.microsecond == 0
    )
    return stamp.isoformat()


def _capability_tier(kind: str, pf_ready: bool, real_pf_ready: bool) -> str:
    if kind == "full" and real_pf_ready:
        return "full_operating_case"
    if kind == "topology" or (kind != "section" and not pf_ready):
        return "topology_only"
    return "local_experiment"


def project_case(row: object, kind: str, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    _require(isinstance(row, dict) and row.get("kind") == kind)
    demo_only = row.get("demo_only")
    pf_ready = row.get("power_flow_ready")
    real_pf_ready = row.get("real_power_flow_ready")
    _require(all(type(flag) is bool for flag in (demo_only, pf_ready, real_pf_ready)))
    _require(demo_only is False)
    _require(not (real_pf_ready and (not pf_ready or demo_only)))
    _require(
        all(
            isinstance(row.get(f), str) and 0 < len(row[f]) <= 160
            for f in ("name", "grid", "case_id", "observation_time")
        )
    )
    _require(
        re.fullmatch("[0-9a-f]{64}", row["case_id"]) is not None
        and re.fullmatch(r"[\w·（）().-]+", row["grid"]) is not None
    )
    engines = row.get("engines", [])
    _require(isinstance(engines, list) and all(isinstance(e, str) and e in KNOWN_ENGINES for e in engines))
    _require(len(set(engines)) == len(engines))
    preview = row.get("preview")
    _require(isinstance(preview, dict))

    out: dict = {
        "case_id": row["case_id"],
        "name": row["name"],
        "grid": row["grid"],
        "kind": kind,
        "observation_time": _timestamp(row["observation_time"]),
        "demo_only": demo_only,
        "power_flow_ready": pf_ready,
        "real_power_flow_ready": real_pf_ready,
        "engines": list(engines),
        "capability_tier": _capability_tier(kind, pf_ready, real_pf_ready),
    }

    if kind == "branch":
        _require(pf_ready is True and len(engines) >= 1)
        for key in ("ends", "node_ids"):
            ids = preview.get(key)
            _require(
                isinstance(ids, list)
                and len(ids) == 2
                and all(isinstance(i, str) and re.fullmatch(r"[0-9]{1,40}", i) for i in ids)
                and ids[0] != ids[1]
            )
        values = preview.get("measured")
        _require(
            _number(preview.get("vn_kv"))
            and preview["vn_kv"] > 0
            and isinstance(values, list)
            and len(values) == 2
            and all(isinstance(v, list) and len(v) == 4 and all(_number(i) for i in v) for v in values)
        )
        out.update(
            ends=preview["ends"],
            node_ids=preview["node_ids"],
            vn_kv=preview["vn_kv"],
            measured=values,
        )
    elif kind == "section":
        _require(_positive_int(preview.get("member_count")) and _number(preview.get("reported")))
        out.update(member_count=preview["member_count"], reported=preview["reported"])
    elif kind == "topology":
        _require(pf_ready is False and real_pf_ready is False)
        model_ref = preview.get("model_ref")
        _require(isinstance(model_ref, str) and 0 < len(model_ref) <= 256)
        out["model_ref"] = model_ref
        for stat_key in ("station_count", "branch_count"):
            if stat_key in preview:
                _require(_positive_int(preview[stat_key]))
                out[stat_key] = preview[stat_key]
    else:
        _require(kind == "full" and pf_ready is True and real_pf_ready is True and len(engines) >= 1)
        if "model_ref" in preview:
            _require(isinstance(preview["model_ref"], str) and 0 < len(preview["model_ref"]) <= 256)
            out["model_ref"] = preview["model_ref"]
        for stat_key in ("bus_count", "branch_count"):
            if stat_key in preview:
                _require(_positive_int(preview[stat_key]))
                out[stat_key] = preview[stat_key]

    has_admitted_engine = any(engine in admitted_engines for engine in engines)
    allowed_actions = [
        action
        for action in ALL_ACTIONS
        if admit_case_action(
            True, kind, demo_only, pf_ready, real_pf_ready, False,
            bool(engines), has_admitted_engine, action,
        )
    ]
    out["allowed_actions"] = allowed_actions
    return out


async def case_page(access, args, *, admitted_engines: tuple[str, ...] = KNOWN_ENGINES) -> dict:
    _require(isinstance(args, dict))
    allowed_keys = {"kind", "page", "grid", "history_at"}
    _require({"kind", "page"} <= set(args) <= allowed_keys)
    _require(args["kind"] in CASE_KINDS and type(args["page"]) is int and 1 <= args["page"] <= 10000)

    call_args: dict = {"case_kind": args["kind"], "page_index": args["page"], "page_size": 50}
    if "grid" in args and args["grid"] is not None:
        _require(isinstance(args["grid"], str) and re.fullmatch(r"[\w·（）().-]{1,160}", args["grid"]) is not None)
        call_args["grid"] = args["grid"]
    if "history_at" in args and args["history_at"] is not None:
        call_args["history_at"] = _timestamp(args["history_at"])

    catalog = access.catalog
    names = [k for k, v in catalog["tools"].items() if v.get("name") == "list_national_grid_cases"]
    _require(len(names) == 1)
    name = names[0]
    tool = catalog["tools"][name]
    annotations = tool.get("annotations", {})
    _require(
        annotations.get("readOnlyHint") is True
        and annotations.get("destructiveHint") is False
        and bool(catalog.get("tool_hashes", {}).get(name))
    )
    schema_props = (tool.get("inputSchema") or {}).get("properties") or {}
    filtered_call = {k: v for k, v in call_args.items() if not schema_props or k in schema_props}

    async with asyncio.timeout(EXCHANGE_SECONDS):
        reply = await access.client.call(name, filtered_call, catalog)
    packet = reply.get("structuredContent") or {}
    data = packet.get("data") or {}
    _require(
        not reply.get("isError")
        and packet.get("status") == "ok"
        and data.get("schema") == "national-grid-products/1"
        and data.get("case_kind") == args["kind"]
        and isinstance(data.get("cases"), list)
        and len(data["cases"]) <= 50
    )
    rows = [project_case(row, args["kind"], admitted_engines=admitted_engines) for row in data["cases"]]
    if "grid" in call_args and "grid" not in filtered_call:
        rows = [row for row in rows if row["grid"] == call_args["grid"]]
    if "history_at" in call_args and "history_at" not in filtered_call:
        rows = [row for row in rows if row["observation_time"] == call_args["history_at"]]
    _require(
        len({row["case_id"] for row in rows}) == len(rows)
        and data.get("next_page") in (None, args["page"] + 1)
    )
    return {
        "cases": rows,
        "more": data.get("next_page") is not None,
        "server_filtered": set(filtered_call) == set(call_args),
    }
```

Wire in `packages/capstone-agent/src/capstone_agent/grid_source_http.py` right before line 815 (`if thread_service is not None:`):
```python
    @app.post('/api/v1/threads/{thread_id}/grid-sources/data-gateway/cases')
    async def national_cases(request: Request):
        authorize(request)
        query = await body(request)
        try:
            binding = await run_in_threadpool(session_binding, request)
            if not binding or not binding.get('instance_id'):
                raise HTTPException(409, 'gateway_bound_instance_unavailable')
            result = await run_in_threadpool(
                executor_provider().session_grid_source, binding, 'national_cases', query
            )
            if not isinstance(result, dict) or len(json.dumps(result, allow_nan=False).encode()) > PAGE_BYTES:
                raise ValueError()
            return result
        except HTTPException:
            raise
        except (PiHTTPFailure, httpx.HTTPError, ValueError, RuntimeError, OSError, TimeoutError):
            raise HTTPException(503, 'grid_cases_unavailable') from None
```

Wire in `packages/capstone-agent/src/capstone_agent/general_pi_server.py` at line 3416 (before `if document['operation'] == 'discovery_map':`) and add `'grid_case_catalog.py'` to the fingerprint list at line 4572:
```python
            if document['operation'] == 'national_cases':
                from .grid_case_catalog import case_page
                return run_http(case_page(access, document['arguments']))
```

- [ ] **Step 5: Run tests and commit**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_grid_cases.py packages/capstone-agent/tests/test_grid_source_http.py`
Expected: PASS.

```bash
git add packages/capstone-agent/tests/fixtures/national_grid_cases/r38_cases.json \
  packages/capstone-agent/src/capstone_agent/grid_case_catalog.py \
  packages/capstone-agent/tests/test_grid_cases.py \
  packages/capstone-agent/src/capstone_agent/grid_source_http.py \
  packages/capstone-agent/src/capstone_agent/general_pi_server.py
git commit -m "Add session-bound national grid case discovery and capability projection"
```

---

### Task 3: Dynamic Gateway Case Entries in `ThreadModelWorkspace`

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/thread_model_workspace.py:20-103`
- Modify: `packages/capstone-agent/tests/test_thread_model_workspace.py`

**Interfaces:**
- Consumes: `capstone_agent.grid_case_catalog.CASE_KINDS`, `KNOWN_ENGINES`.
- Produces:
  - `validate_source_case(value: Any) -> dict[str, Any]` (validates `capstone-gateway-case-entry/1` with exact keys `schema`, `gateway_connection_id`, `gateway_instance_id`, `case_id`, `grid`, `case_kind`, `observation_time`, `engines`, `capability_tier`, `demo_only`, `power_flow_ready`, `real_power_flow_ready`, `artifact_ref`).
  - `validate_workspace(value)` accepts optional `"source_case"` on entries while keeping existing `IEEE-39` / `PyPSA-39` entries untouched.

- [ ] **Step 1: Write failing tests in `packages/capstone-agent/tests/test_thread_model_workspace.py`**

```python
def test_workspace_accepts_gateway_source_case_entry_and_blocks_demo():
    from capstone_agent.thread_model_workspace import validate_workspace
    from capstone_agent.thread_protocol import ThreadProtocolError

    entry = {
        "entry_id": "mdl_gatewaycase000000000001",
        "model_id": "gateway-case/222222222222",
        "model_revision": "2026-12-20T23:59:00+08:00",
        "implementation_family": "pandapower",
        "authority_model_ref": "gateway:case:222222222222",
        "display_name": "测试省网 · 线路甲 · 2026-12-20 23:59",
        "diagram_provider_id": "data-gateway",
        "last_active_seq": 3,
        "work_context": None,
        "source_case": {
            "schema": "capstone-gateway-case-entry/1",
            "gateway_connection_id": "conn-1",
            "gateway_instance_id": "inst-r38",
            "case_id": "2" * 64,
            "grid": "测试省网",
            "case_kind": "branch",
            "observation_time": "2026-12-20T23:59:00+08:00",
            "engines": ["pandapower", "pypsa"],
            "capability_tier": "local_experiment",
            "demo_only": False,
            "power_flow_ready": True,
            "real_power_flow_ready": False,
            "artifact_ref": None,
        },
    }
    validated = validate_workspace({"models": [entry], "current_entry_id": entry["entry_id"]})
    assert validated["models"][0]["source_case"]["case_id"] == "2" * 64

    bad = dict(entry, source_case={**entry["source_case"], "demo_only": True})
    with pytest.raises(ThreadProtocolError):
        validate_workspace({"models": [bad], "current_entry_id": bad["entry_id"]})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_thread_model_workspace.py -k gateway_source_case`
Expected: FAIL (`ThreadProtocolError: opened model is invalid`).

- [ ] **Step 3: Implement `validate_source_case` in `thread_model_workspace.py`**

```python
_SOURCE_CASE_FIELDS = {
    "schema", "gateway_connection_id", "gateway_instance_id", "case_id",
    "grid", "case_kind", "observation_time", "engines", "capability_tier",
    "demo_only", "power_flow_ready", "real_power_flow_ready", "artifact_ref",
}


def validate_source_case(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != _SOURCE_CASE_FIELDS:
        raise ThreadProtocolError("source case entry is invalid")
    if value["schema"] != "capstone-gateway-case-entry/1":
        raise ThreadProtocolError("source case schema is invalid")
    if value["case_kind"] not in {"topology", "branch", "section", "full"}:
        raise ThreadProtocolError("source case kind is invalid")
    if value["capability_tier"] not in {"topology_only", "local_experiment", "full_operating_case"}:
        raise ThreadProtocolError("source case tier is invalid")
    for field in ("gateway_connection_id", "gateway_instance_id", "grid", "observation_time"):
        if not isinstance(value[field], str) or not value[field].strip() or len(value[field]) > 256:
            raise ThreadProtocolError("source case field is invalid")
    if not isinstance(value["case_id"], str) or len(value["case_id"]) != 64 or any(c not in "0123456789abcdef" for c in value["case_id"]):
        raise ThreadProtocolError("source case id is invalid")
    if not isinstance(value["engines"], list) or any(e not in {"pandapower", "pypsa"} for e in value["engines"]):
        raise ThreadProtocolError("source case engines are invalid")
    if value["demo_only"] is not False or type(value["power_flow_ready"]) is not bool or type(value["real_power_flow_ready"]) is not bool:
        raise ThreadProtocolError("source case quality flags are invalid")
    if value["real_power_flow_ready"] and not value["power_flow_ready"]:
        raise ThreadProtocolError("source case quality flags contradict")
    if value["artifact_ref"] is not None and (not isinstance(value["artifact_ref"], str) or not 0 < len(value["artifact_ref"]) <= 128):
        raise ThreadProtocolError("source case artifact_ref is invalid")
    return dict(value)
```

In `validate_workspace`, allow `set(entry) <= _ENTRY_FIELDS | {"work_context", "source_case"}` and `_ENTRY_FIELDS <= set(entry)`, and when `"source_case"` is present and not `None`, run `validate_source_case(entry["source_case"])`.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_thread_model_workspace.py`
Expected: PASS (all existing `IEEE-39` / `PyPSA-39` tests + new gateway source_case test pass).

```bash
git add packages/capstone-agent/src/capstone_agent/thread_model_workspace.py \
  packages/capstone-agent/tests/test_thread_model_workspace.py
git commit -m "Support gateway source_case entries in ThreadModelWorkspace"
```

---

### Task 4: Frontend Real Case Workspace with Lean Policy Enforcement

**Files:**
- Create: `packages/capstone-app/src/gridCasePolicy.ts`
- Create: `packages/capstone-app/src/GridCaseWorkspace.tsx`
- Create: `packages/capstone-app/src/gridCases.css`
- Create: `packages/capstone-app/src/GridCaseWorkspace.test.tsx`
- Modify: `packages/capstone-app/src/threadHttpTransport.ts:950-960`
- Modify: `packages/capstone-app/src/ElectricalModelWorkspace.tsx:1-15,125-135,345-365`
- Modify: `packages/capstone-app/src/ThreadWorkAdapter.tsx:1570-1580`

**Interfaces:**
- Consumes: `packages/capstone-app/src/gridCasePolicy.generated.json`, `POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases`.
- Produces:
  - `admitCaseAction(...)` in `gridCasePolicy.ts` (reads Lean-generated JSON table).
  - `GridCaseWorkspace` with grid/type/timestamp filters, capability badges (`仅拓扑模型` / `局部计算实验` / `完整运行算例`), topology open callback, direct solve/recalc callback, and chat draft fallback.

- [ ] **Step 1: Write failing test `packages/capstone-app/src/GridCaseWorkspace.test.tsx`**

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { HttpThreadTransport } from './threadHttpTransport'
import GridCaseWorkspace from './GridCaseWorkspace'

afterEach(cleanup)

it('enforces Lean policy: disables AC solve on topology-only cases and enables solve on ready branch cases', async () => {
  const topologyRow = {
    case_id: '1'.repeat(64),
    grid: '测试省网',
    kind: 'topology' as const,
    name: '测试省网 220kV 拓扑模型',
    observation_time: '2026-12-20T23:59:00+08:00',
    demo_only: false,
    power_flow_ready: false,
    real_power_flow_ready: false,
    engines: [],
    capability_tier: 'topology_only' as const,
    allowed_actions: ['open_topology'],
    model_ref: 'grid:test-province',
  }
  const branchRow = {
    case_id: '2'.repeat(64),
    grid: '测试省网',
    kind: 'branch' as const,
    name: '线路甲',
    observation_time: '2026-12-20T23:59:00+08:00',
    demo_only: false,
    power_flow_ready: true,
    real_power_flow_ready: false,
    engines: ['pandapower', 'pypsa'],
    capability_tier: 'local_experiment' as const,
    allowed_actions: ['open_topology', 'run_ac_powerflow'],
    vn_kv: 220,
    ends: ['11', '12'],
    node_ids: ['21', '22'],
    measured: [[10, 2, 3, 4], [-9, 5, 6, 7]],
  }
  const gridCasePage = vi.fn().mockImplementation((query: { kind: string }) =>
    Promise.resolve({ cases: query.kind === 'topology' ? [topologyRow] : [branchRow], more: false, server_filtered: true })
  )
  const onOpenTopology = vi.fn()
  const onSolve = vi.fn()
  const transport = { gridCasePage } as unknown as HttpThreadTransport

  render(<GridCaseWorkspace transport={transport} back={vi.fn()} onOpenTopology={onOpenTopology} onSolve={onSolve} draft={vi.fn()} />)
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: branchRow.case_id } })
  expect(screen.getByText('局部计算实验')).toBeTruthy()
  expect((screen.getByRole('button', { name: '导入并执行交流潮流' }) as HTMLButtonElement).disabled).toBe(false)

  fireEvent.change(screen.getByRole('combobox', { name: '算例类别' }), { target: { value: 'topology' } })
  fireEvent.change(await screen.findByRole('combobox', { name: /选择历史算例/ }), { target: { value: topologyRow.case_id } })
  expect(screen.getByText('仅拓扑模型')).toBeTruthy()
  expect(screen.queryByRole('button', { name: '导入并执行交流潮流' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '打开电网拓扑' }))
  expect(onOpenTopology).toHaveBeenCalledWith(topologyRow)
})
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npm --prefix packages/capstone-app test -- GridCaseWorkspace.test.tsx`
Expected: FAIL (`Cannot find module './GridCaseWorkspace'`).

- [ ] **Step 3: Implement `gridCasePolicy.ts`, `GridCaseWorkspace.tsx`, `gridCases.css`, and wire transport & workspaces**

Create `packages/capstone-app/src/gridCasePolicy.ts`:
```ts
import policyTable from './gridCasePolicy.generated.json'

export type CaseKind = 'topology' | 'branch' | 'section' | 'full'
export type CaseAction = 'open_topology' | 'run_ac_powerflow' | 'run_section_recalc' | 'claim_full_operating_case'

const table = policyTable as Record<string, boolean>

export function admitCaseAction(params: {
  gatewayBound: boolean
  caseKind: CaseKind
  demoOnly: boolean
  powerFlowReady: boolean
  realPowerFlowReady: boolean
  allowDemo?: boolean
  engineDeclared: boolean
  engineAdmitted: boolean
  action: CaseAction
}): boolean {
  const key = [
    params.gatewayBound,
    params.caseKind,
    params.demoOnly,
    params.powerFlowReady,
    params.realPowerFlowReady,
    params.allowDemo ?? false,
    params.engineDeclared,
    params.engineAdmitted,
    params.action,
  ].join('|')
  return table[key] === true
}
```

Create `packages/capstone-app/src/GridCaseWorkspace.tsx` implementing:
- Filters: `kind` (`topology` / `branch` / `section` / `full`), `grid` text filter, `history_at` exact minute filter, pagination.
- Lean-checked capability badges (`仅拓扑模型` / `局部计算实验` / `完整运行算例`) and button visibility via `admitCaseAction(...)`.
- Two-terminal `BranchDiagram` for `branch` cases with exact measured P/Q/I/V and `open_topology` / `run_ac_powerflow` / `run_section_recalc` triggers.
- Add `gridCasePage` to `packages/capstone-app/src/threadHttpTransport.ts` and hook the "真实电网算例" entry in `ElectricalModelWorkspace.tsx` and `ThreadWorkAdapter.tsx`.

- [ ] **Step 4: Run Vitest, TypeScript check, and commit**

Run: `npm --prefix packages/capstone-app test -- GridCaseWorkspace.test.tsx ElectricalModelWorkspace.test.tsx && npm --prefix packages/capstone-app run typecheck`
Expected: PASS.

```bash
git add packages/capstone-app/src/gridCasePolicy.ts packages/capstone-app/src/GridCaseWorkspace.tsx \
  packages/capstone-app/src/gridCases.css packages/capstone-app/src/GridCaseWorkspace.test.tsx \
  packages/capstone-app/src/threadHttpTransport.ts packages/capstone-app/src/ElectricalModelWorkspace.tsx \
  packages/capstone-app/src/ThreadWorkAdapter.tsx
git commit -m "Add GridCaseWorkspace with Lean-backed capability guards and filtering"
```

---

### Task 5: Extend Host Artifact Broker for `get_national_grid_case` / `read_national_grid_case` and Section Recalc

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/gateway_model_artifact.py:121-310`
- Modify: `packages/capstone-agent/tests/test_gateway_model_artifact.py`

**Interfaces:**
- Consumes: `GatewayModelArtifactBroker`, `install_binding`, `ModelArtifactError`.
- Produces:
  - `GatewayModelArtifactBroker.stage_national_case(case_query, workspace, task_id, attempt_id, *, engine, allow_demo=False, expires_at) -> dict`: calls `get_national_grid_case` + chunked `read_national_grid_case`, validates SHA256, bytes, quality flags, and `gateway-element-map/1` (for pandapower ZIP) or NetCDF payload (for PyPSA), stages into private `0700` `inputs/` and returns immutable `input_ref` grant (`authority`: `"grid-simulator"` or `"pypsa-model-authority"`).
  - `recalculate_section_case(packet: dict) -> dict`: deterministic sum of member active powers vs reported section power with exact difference and member breakdown.

- [ ] **Step 1: Write failing tests in `packages/capstone-agent/tests/test_gateway_model_artifact.py`**

```python
def test_stage_national_case_supports_pandapower_and_pypsa_and_blocks_demo(tmp_path):
    # Test 1: pandapower branch ZIP staged via get_national_grid_case + read_national_grid_case -> authority='grid-simulator'
    # Test 2: pypsa NetCDF staged via get_national_grid_case + read_national_grid_case -> authority='pypsa-model-authority'
    # Test 3: demo_only=True with allow_demo=False raises ModelArtifactError('model_artifact_demo_not_authorized')
    from capstone_agent.gateway_model_artifact import (
        GatewayModelArtifactBroker, ModelArtifactError, install_binding, recalculate_section_case,
    )
    import hashlib, base64, asyncio
    from datetime import datetime, timedelta, timezone

    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    install_binding(ws, "task-1", "att-1", authority="pypsa-model-authority")
    nc_bytes = b"CDF\x01" + b"\x00" * 64
    nc_sha = hashlib.sha256(nc_bytes).hexdigest()
    art_ref = "a" * 64
    exp_ts = (datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()
    exp_iso = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")

    async def transport(tool, args):
        if tool == "get_national_grid_case":
            return {
                "status": "ok",
                "data": {
                    "case_id": "2" * 64,
                    "artifact_ref": art_ref,
                    "sha256": nc_sha,
                    "bytes": len(nc_bytes),
                    "package_format": "netcdf",
                    "target_format": "pypsa",
                    "engine_version": "0.35.0",
                    "expires_at": exp_ts,
                    "transport": {"tool": "read_national_grid_case", "encoding": "base64", "max_chunk_bytes": 64},
                    "baseline": {"model_ref": "grid:test", "model_revision": "b" * 64},
                    "quality": {"demo_only": False, "power_flow_ready": True, "real_power_flow_ready": False},
                    "source_gaps": [],
                },
            }
        assert tool == "read_national_grid_case"
        chunk = nc_bytes[args["offset"]: args["offset"] + args["length"]]
        return {
            "status": "ok",
            "data": {
                "artifact_ref": art_ref,
                "sha256": nc_sha,
                "offset": args["offset"],
                "total_bytes": len(nc_bytes),
                "bytes": len(chunk),
                "content_base64": base64.b64encode(chunk).decode("ascii"),
            },
        }

    broker = GatewayModelArtifactBroker(transport, chunk_bytes=32)
    grant = asyncio.run(
        broker.stage_national_case(
            {"grid": "测试省网", "case_kind": "branch", "history_at": "2026-12-20T23:59:00+08:00", "expected_case_id": "2" * 64},
            ws, "task-1", "att-1", engine="pypsa", expires_at=exp_iso,
        )
    )
    assert grant["authority"] == "pypsa-model-authority"
    assert grant["bundle_sha256"] == nc_sha

    recalc = recalculate_section_case({"reported": 100.5, "members": [{"id": "l1", "p_mw": 60.2}, {"id": "l2", "p_mw": 40.0}]})
    assert recalc["computed_sum_mw"] == pytest.approx(100.2)
    assert recalc["delta_mw"] == pytest.approx(-0.3)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_gateway_model_artifact.py -k stage_national_case`
Expected: FAIL (`AttributeError: 'GatewayModelArtifactBroker' object has no attribute 'stage_national_case'`).

- [ ] **Step 3: Implement `stage_national_case`, authority parameter on `install_binding`, and `recalculate_section_case`**

Update `install_binding(workspace, task_id, attempt_id, *, authority='grid-simulator')` (validating `authority in {'grid-simulator', 'pypsa-model-authority'}` with default `'grid-simulator'` preserving all existing callers), add `stage_national_case` supporting both `pandapower` ZIP + `element-map.json` and `pypsa` NetCDF (`package_format == 'netcdf'` or `'zip'`), and add `recalculate_section_case`.

- [ ] **Step 4: Run tests and commit**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_gateway_model_artifact.py`
Expected: PASS.

```bash
git add packages/capstone-agent/src/capstone_agent/gateway_model_artifact.py \
  packages/capstone-agent/tests/test_gateway_model_artifact.py
git commit -m "Extend GatewayModelArtifactBroker for national grid cases and section recalculation"
```

---

### Task 6: PyPSA Authority Bounded NetCDF Import and Non-Optimization AC Power Flow

**Files:**
- Create: `packages/pypsa-model-authority/src/pypsa_model_authority/artifact_import.py`
- Create: `packages/pypsa-model-authority/tests/test_artifact_import.py`
- Create: `packages/pypsa-network-modeling-domain-pack/src/pypsa_network_modeling/resources/capabilities/model.artifact.import.json`
- Create: `packages/pypsa-power-operations-domain-pack/src/pypsa_power_operations/resources/capabilities/operations.ac_powerflow.json`
- Modify: `packages/pypsa-model-authority/src/pypsa_model_authority/store.py:109-166`
- Modify: `packages/pypsa-model-authority/src/pypsa_model_authority/operations.py:21-80`
- Modify: `packages/pypsa-model-authority/src/pypsa_model_authority/power_operations.py:1-60,240-260`
- Modify: `packages/pypsa-network-modeling-domain-pack/src/pypsa_network_modeling/profile.py`
- Modify: `packages/pypsa-power-operations-domain-pack/src/pypsa_power_operations/profile.py`

**Interfaces:**
- Consumes: `application-model-input-binding.json` (`authority == "pypsa-model-authority"`) and `inputs/grants/<sha>.json` (`grid-model-input-grant/1`).
- Produces:
  - `model.artifact.import` in `pypsa-model-authority`: takes `{"input_ref": "input:sha256:..."}` and persists immutable `pypsa-model-revision/1.2` (`source_kind="granted-gateway-netcdf"`), returning `model_ref`, `import_receipt_ref`, `artifact_ref`, `quality` flags.
  - `operations.ac_powerflow` in `pypsa-model-authority`: takes `{"model_ref": "pypsa-model:sha256:..."}`, runs `network.pf(use_seed=True)` (no optimization), and persists `pypsa-operation-result/1.0` (`formulation="standalone-ac-power-flow/1.0"`, `bus_voltage_pu`, `line_active_power_mw`, `line_reactive_power_mvar`, `converged`).

- [ ] **Step 1: Write failing tests in `packages/pypsa-model-authority/tests/test_artifact_import.py`**

```python
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pypsa
import pytest

from pypsa_model_authority.operations import execute, ModelCapabilityError
from pypsa_model_authority.power_operations import execute_operation, OperationError


def _stage_pypsa_grant(root: Path, *, demo_only=False, power_flow_ready=True, symlink=False) -> str:
    net = pypsa.Network()
    net.add("Bus", "b0", v_nom=220)
    net.add("Bus", "b1", v_nom=220)
    net.add("Generator", "g0", bus="b0", control="Slack", p_set=10.0)
    net.add("Load", "d1", bus="b1", p_set=10.0, q_set=2.0)
    net.add("Line", "l0", bus0="b0", bus1="b1", r=0.5, x=2.5, s_nom=100.0)
    (root / "inputs/objects").mkdir(parents=True, mode=0o700)
    (root / "inputs/grants").mkdir(parents=True, mode=0o700)
    nc_path = root / "inputs/objects/sample.nc"
    net.export_to_netcdf(nc_path)
    raw = nc_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    target = root / "inputs/objects" / f"{sha}.nc"
    if symlink:
        target.symlink_to(nc_path)
    else:
        nc_path.rename(target)
    binding = {"schema": "grid-model-input-binding/1", "task_id": "t1", "attempt_id": "a1", "authority": "pypsa-model-authority"}
    (root / "application-model-input-binding.json").write_text(json.dumps(binding), encoding="utf-8")
    grant = {
        "schema": "grid-model-input-grant/1",
        "task_id": "t1", "attempt_id": "a1", "authority": "pypsa-model-authority",
        "artifact_ref": "a" * 64, "bundle_sha256": sha, "bundle_bytes": len(raw),
        "engine": "pypsa", "engine_version": pypsa.__version__,
        "model_id": "gateway-case/test", "model_revision": "b" * 64,
        "scenario_revision": "c" * 64, "map_sha256": "d" * 64,
        "allow_demo": False,
        "quality": {"demo_only": demo_only, "power_flow_ready": power_flow_ready, "real_power_flow_ready": False},
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "revoked": False,
    }
    grant_id = hashlib.sha256(json.dumps(grant, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    grant["input_ref"] = f"input:sha256:{grant_id}"
    (root / "inputs/grants" / f"{grant_id}.json").write_text(json.dumps(grant), encoding="utf-8")
    return grant["input_ref"]


def test_pypsa_artifact_import_and_ac_powerflow(tmp_path):
    ws = tmp_path / "run-1"
    ws.mkdir(mode=0o700)
    input_ref = _stage_pypsa_grant(ws)
    imported = execute("model.artifact.import", {"input_ref": input_ref}, ws, run_id="run-1")
    assert imported["model_ref"].startswith("pypsa-model:sha256:")
    assert imported["demo_only"] is False
    result = execute_operation("operations.ac_powerflow", {"model_ref": imported["model_ref"]}, ws, source_root=ws, run_id="run-1")
    assert result["details"]["converged"] is True
    assert "b1" in result["details"]["bus_voltage_pu"]


def test_pypsa_artifact_import_rejects_demo_and_symlink(tmp_path):
    ws_demo = tmp_path / "run-demo"
    ws_demo.mkdir(mode=0o700)
    demo_ref = _stage_pypsa_grant(ws_demo, demo_only=True)
    with pytest.raises(ModelCapabilityError) as exc:
        execute("model.artifact.import", {"input_ref": demo_ref}, ws_demo, run_id="run-demo")
    assert exc.value.code == "model_import_rejected"

    ws_sym = tmp_path / "run-sym"
    ws_sym.mkdir(mode=0o700)
    sym_ref = _stage_pypsa_grant(ws_sym, symlink=True)
    with pytest.raises(ModelCapabilityError) as exc2:
        execute("model.artifact.import", {"input_ref": sym_ref}, ws_sym, run_id="run-sym")
    assert exc2.value.code == "model_import_rejected"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/pypsa-model-authority python -m pytest -q packages/pypsa-model-authority/tests/test_artifact_import.py`
Expected: FAIL (`ModelCapabilityError: unsupported capability`).

- [ ] **Step 3: Implement `artifact_import.py`, `store.py` v1.2, `operations.py`, `power_operations.py` (`operations.ac_powerflow`), and Domain Pack capability JSONs**

Implement `packages/pypsa-model-authority/src/pypsa_model_authority/artifact_import.py` mirroring `grid_simulator/artifact_import.py` (strict symlink checks, private dir checks, binding/grant verification, expiry & revocation checks, quality consistency checks, `allow_demo=False` default, bounded NetCDF read, immutable `pypsa-model-revision/1.2` persistence) and wire `operations.ac_powerflow` in `power_operations.py` calling `network.pf(use_seed=True)`.

- [ ] **Step 4: Run PyPSA authority & domain pack tests and commit**

Run: `uv run --project packages/pypsa-model-authority python -m pytest -q packages/pypsa-model-authority/tests/test_artifact_import.py packages/pypsa-model-authority/tests/test_power_operations.py`
Expected: PASS.

```bash
git add packages/pypsa-model-authority/ packages/pypsa-network-modeling-domain-pack/ packages/pypsa-power-operations-domain-pack/
git commit -m "Add bounded NetCDF artifact import and standalone AC power flow to PyPSA authority"
```

---

### Task 7: State-Machine Wiring (`read_plan` Zero-Wake Open/Solve + Authority Result Projection)

**Files:**
- Create: `packages/capstone-agent/src/capstone_agent/grid_case_execution.py`
- Create: `packages/capstone-agent/tests/test_grid_case_execution.py`
- Modify: `packages/capstone-agent/src/capstone_agent/grid_source_http.py:810-821`
- Modify: `packages/capstone-agent/src/capstone_agent/general_pi_server.py:4572-4582`
- Modify: `packages/capstone-app/src/GridCaseWorkspace.tsx`
- Modify: `packages/capstone-app/src/ThreadModelPane.tsx`

**Interfaces:**
- Consumes: `grid_case_policy_generated.admit_case_action`, `GatewayModelArtifactBroker.stage_national_case`, `recalculate_section_case`, `Work` / `WorkJournal` (`read_plan` + `Reference.lean` recall/refresh reuse).
- Produces:
  - `execute_national_case_action(work_journal, binding, case_item, *, action, engine, broker, solver, force_refresh=False) -> dict`:
    1. Checks `admit_case_action(...)` first; fails closed with explicit gap + legal `next_offers` if blocked.
    2. Checks `WorkJournal` for existing verified receipt matching `(binding, case_id, observation_time, engine, action)`; if hit and `not force_refresh`, returns `mode="recall"` without re-downloading, re-solving, or waking the LLM (`model_wakes == 0`).
    3. Otherwise builds a deterministic `read_plan`, executes `stage_national_case` -> Authority import -> AC power flow (or `recalculate_section_case`), records receipts in `WorkJournal`, and returns Authority-bound projection (`case_id`, `observation_time`, `artifact_ref`, `authority_ref`, `run_ref`, `solver_status`, `metrics`, `next_offers`, `model_wakes=0`).
  - HTTP route: `POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases/execute`.

- [ ] **Step 1: Write failing tests in `packages/capstone-agent/tests/test_grid_case_execution.py`**

```python
def test_zero_wake_solve_reuses_receipt_on_recall_and_blocks_stale_revision():
    from capstone_agent.grid_case_execution import execute_national_case_action

    # Verify:
    # 1. Explicit branch AC power flow runs with model_wakes == 0 and returns authority_ref + run_ref.
    # 2. Second identical call returns mode == "recall" without calling broker/solver again.
    # 3. Switching observation_time triggers mode == "refresh" and advances revision.
    # 4. Non-converged solve returns limited delivery with diagnostic evidence and legal next_offers, never converged=True.
    # 5. Topology-only case rejects run_ac_powerflow with model_wakes == 0.
    calls = {"stage": 0, "solve": 0}
    journal = []
    binding = {"connection_id": "c1", "instance_id": "inst-r38"}
    case_item = {
        "case_id": "2" * 64, "grid": "测试省网", "kind": "branch",
        "observation_time": "2026-12-20T23:59:00+08:00",
        "demo_only": False, "power_flow_ready": True, "real_power_flow_ready": False,
        "engines": ["pandapower"],
    }

    def broker(query, engine):
        calls["stage"] += 1
        return {"input_ref": "input:sha256:" + "e" * 64, "artifact_ref": "a" * 64}

    def solver(grant, engine):
        calls["solve"] += 1
        return {
            "authority_ref": "registered:grid-simulator",
            "run_ref": f"run-{calls['solve']}",
            "solver_status": "converged",
            "metrics": {"loss_mw": 1.6},
        }

    first = execute_national_case_action(journal, binding, case_item, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver)
    assert first["mode"] == "refresh"
    assert first["model_wakes"] == 0
    assert first["solver_status"] == "converged"

    second = execute_national_case_action(journal, binding, case_item, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver)
    assert second["mode"] == "recall"
    assert second["model_wakes"] == 0
    assert calls == {"stage": 1, "solve": 1}

    switched = {**case_item, "case_id": "5" * 64, "observation_time": "2026-12-21T00:00:00+08:00"}
    third = execute_national_case_action(journal, binding, switched, action="run_ac_powerflow", engine="pandapower", broker=broker, solver=solver)
    assert third["mode"] == "refresh"
    assert calls == {"stage": 2, "solve": 2}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_grid_case_execution.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'capstone_agent.grid_case_execution'`).

- [ ] **Step 3: Implement `grid_case_execution.py`, wire HTTP route and App result display**

Implement `grid_case_execution.py` enforcing `admit_case_action`, deterministic `WorkJournal` receipt lookup (`recall` vs `refresh`), non-convergence limited delivery with legal `next_offers`, and `model_wakes=0`. Wire `POST /api/v1/threads/{thread_id}/grid-sources/data-gateway/cases/execute` in `grid_source_http.py`, register `'grid_case_execution.py'` in `general_pi_server.py` fingerprint sources, and display the Authority result card in `GridCaseWorkspace.tsx` / `ThreadModelPane.tsx`.

- [ ] **Step 4: Run backend + frontend tests and commit**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_grid_case_execution.py packages/capstone-agent/tests/test_grid_cases.py && npm --prefix packages/capstone-app test -- GridCaseWorkspace.test.tsx`
Expected: PASS.

```bash
git add packages/capstone-agent/src/capstone_agent/grid_case_execution.py \
  packages/capstone-agent/tests/test_grid_case_execution.py \
  packages/capstone-agent/src/capstone_agent/grid_source_http.py \
  packages/capstone-agent/src/capstone_agent/general_pi_server.py \
  packages/capstone-app/src/GridCaseWorkspace.tsx packages/capstone-app/src/ThreadModelPane.tsx
git commit -m "Wire zero-wake national grid case execution and authority result projection"
```

---

### Task 8: TLA+ State Machine (`GridCase.tla`), Counterexample Replay, and r38 Live Acceptance

**Files:**
- Create: `tools/harness_verification/GridCase.tla`
- Create: `tools/harness_verification/GridCase.cfg`
- Create: `tools/harness_verification/grid_case_replay.py`
- Modify: `tools/harness_verification/check.py`

**Interfaces:**
- Consumes: `runs/verification/tla2tools.jar`, `capstone_agent.grid_case_execution`, `capstone_agent.grid_case_policy_generated`.
- Produces: TLC verification of GC1–GC6 + automated single-fault counterexample replay against real Python execution code.

- [ ] **Step 1: Write `tools/harness_verification/GridCase.tla` and `GridCase.cfg`**

Model bounded state:
- `bound \in BOOLEAN`, `revision \in 1..2`, `activeCase \in {"c1", "c2"}`, `caseKind \in {"topology", "branch"}`, `inFlight \in {"none", "r1", "r2"}`, `deliveredRev \in 0..2`, `solverStatus \in {"none", "converged", "not_converged"}`, `modelWakes \in 0..1`, `recovered \in BOOLEAN`, `fault \in {"none", "gc1_unbound", "gc2_topology_solve", "gc3_stale_deliver", "gc4_spurious_wake", "gc5_nonconv_overlay", "gc6_lose_receipt"}`.
- Invariants:
  - `GC1_GatewayLocked`: `~bound => deliveredRev = 0 /\ inFlight = "none"`
  - `GC2_CapabilityEnforced`: `caseKind = "topology" => solverStatus = "none"`
  - `GC3_NoStalePollution`: `deliveredRev /= 0 => deliveredRev = revision`
  - `GC4_NoSpuriousWake`: `modelWakes = 0`
  - `GC5_AuthorityBound`: `deliveredRev /= 0 => solverStatus = "converged"`
  - `GC6_RecoveryPreservesReceipts`: `recovered => (deliveredRev /= 0 => solverStatus = "converged")`

- [ ] **Step 2: Write `tools/harness_verification/grid_case_replay.py` and wire into `check.py`**

Run TLC on `GridCase.tla` with `fault = "none"` (must pass with 0 violations), then run all 6 single-fault variants (`gc1_unbound`..`gc6_lose_receipt`), verify each produces a TLC counterexample, and replay each counterexample's transition sequence against `execute_national_case_action` and `admit_case_action` to assert the real runtime rejects the fault.

- [ ] **Step 3: Run formal verification suite**

Run:
```bash
make check-harness-lean
uv run --project packages/capstone-agent python tools/harness_verification/grid_case_replay.py runs/verification/tla2tools.jar
```
Expected: PASS (0 violations on nominal model, 6/6 fault counterexamples caught in TLC and rejected in real Python runtime).

- [ ] **Step 4: Run focused local verification + `local-dev` r38 acceptance**

```bash
uv run --project packages/capstone-agent python -m pytest -q \
  packages/capstone-agent/tests/test_grid_cases.py \
  packages/capstone-agent/tests/test_gateway_model_artifact.py \
  packages/capstone-agent/tests/test_thread_model_workspace.py \
  packages/capstone-agent/tests/test_grid_case_execution.py
uv run --project packages/grid-simulator python -m pytest -q packages/grid-simulator/tests/test_artifact_import.py
uv run --project packages/pypsa-model-authority python -m pytest -q packages/pypsa-model-authority/tests/test_artifact_import.py
npm --prefix packages/capstone-app test -- GridCaseWorkspace.test.tsx ElectricalModelWorkspace.test.tsx electricalElementMap.test.ts
npm --prefix packages/capstone-app run build
```

Then rebuild `local-dev` via `make capstone-local-rebuild` and verify against live本机 r38:
1. Open 1 real topology model (confirm topology view loads and solve is disabled).
2. Open 1 real local historical branch case and solve with both **pandapower** and **PyPSA** (confirm Authority receipts, measured comparison, and recall reuse).
3. Open 1 real transmission section case (confirm deterministic member sum vs reported delta).
4. Regression-check `IEEE-39` and `PyPSA-39` open + solve.

- [ ] **Step 5: Commit Task 8**

```bash
git add tools/harness_verification/GridCase.tla tools/harness_verification/GridCase.cfg \
  tools/harness_verification/grid_case_replay.py tools/harness_verification/check.py
git commit -m "Add GridCase.tla model check and runtime counterexample replay"
```
