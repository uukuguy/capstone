# Product Delivery Formal Closure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the state-machine-driven formally-verified execution loop by adding Lean 4 + TLA+ product delivery verification (`PD1`–`PD7`), deterministic host whitelist/unique-primary/idempotent-seal/cross-turn-lineage/table-gate enforcement, minimal frontend lineage compatibility, and full 16-station `station-ranking-v1` end-to-end acceptance on `local-dev`.

**Architecture:** Keep Kernel neutral (zero Kernel changes) and keep existing `Control.lean`, `Reader.lean`, `Delivery.tla`, and `Session.tla` untouched. Add an independent `ProductDelivery.lean` + `ProductDelivery.tla` verification module (matching the `GridCasePolicy` pattern) that generates `product_delivery_policy.py` for runtime enforcement across `native_product_roles.py`, `general_pi_executor.py`, `native_artifact_projection.py`, `delegated_runtime.py`, `thread_service.py`, `thread_products.py`, and a dedicated `product_delivery_gate.py`, plus minimal read-only lineage projection in `ThreadProductsWorkspace.tsx`.

**Tech Stack:** Lean 4.36.0 (`elan` / `lean`), TLA+ TLC 1.8.0 (`runs/verification/tla2tools.jar`), Python 3.12 (`uv`, `pytest`, FastAPI, PostgreSQL), Node.js (`general-sdk.mjs`), React/TypeScript (`vitest`), Docker Compose (`local-dev`).

## Global Constraints

- Preserve `Application -> Domain Pack -> Kernel -> registered Authority`; make **zero** changes to `packages/capability-agent-kernel`.
- Do **not** modify or revert pre-existing local edits (`data_gateway_mcp.py`, `gateway_source_access.py`, `.observations/`).
- Do **not** add keyword-based topic routing; all policy decisions must use structural contracts, explicit manifests, file extensions, sizes, and Lean-generated lookup tables.
- All formal checks (`make check-harness-lean`, `make check-harness`) must pass with standard axioms only and all injected fault mutations/counterexamples rejected.
- Non-release branch integration uses focused local checks only (do not run full release suites or `release=true`).
- Browser verification reuses the existing Chrome `local-dev` tab (`http://127.0.0.1:5174/?workspace=personal-admin...`); never open extra tabs.
- Never print secrets/tokens from `deploy/local.env`.

---

## File Map

| File | Action | Responsibility |
| --- | --- | --- |
| `tools/harness_verification/ProductDelivery.lean` | Create | Lean 4 specification & 7 proved theorems (`PD1`–`PD6`) + exhaustive table emitter |
| `tools/harness_verification/product_delivery_check.py` | Create | Lean axiom check, 7 fault mutations, exhaustive table verification & generator |
| `packages/capstone-agent/src/capstone_agent/product_delivery_policy.py` | Create (generated + pure helpers) | Generated lookup tables + deterministic `classify_workspace_file`, `converge_unique_primary`, `check_table_delivery_gate` |
| `tools/harness_verification/ProductDelivery.tla` & `.cfg` | Create | Bounded 2-turn TLA+ specification with 7 injected faults + liveness |
| `tools/harness_verification/product_delivery_replay.py` | Create | Maps TLC counterexample traces to real Python interfaces |
| `tools/harness_verification/check.py` | Modify | Wire `ProductDelivery` suite into `make check-harness` |
| `tools/harness_verification/trace_check.py` | Modify | Add PD1–PD6 product-event trace verification (`check_product_delivery_events`) |
| `Makefile` | Modify | Add `product_delivery_check.py` to `check-harness-lean` |
| `packages/capstone-agent/src/capstone_agent/resources/product-path-policy.json` | Modify | Declare scratch script suffixes & scratch filename prefixes/roots |
| `packages/capstone-agent/src/capstone_agent/native_product_roles.py` | Modify | Add `resolve_workspace_product_roles` using `product_delivery_policy.py` |
| `packages/capstone-agent/src/capstone_agent/general_pi_executor.py` | Modify | Enforce whitelist (`PD1`), unique primary (`PD2`), no premature primary (`PD3`) in `collect_artifacts` |
| `packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs` | Modify | Instruct single-primary manifest convention in product manifest template |
| `packages/capstone-agent/src/capstone_agent/native_artifact_projection.py` | Modify | Enforce `PD3` (strip `primary` on `source_status='running'`) |
| `packages/capstone-agent/src/capstone_agent/delegated_runtime.py` | Modify | Deduplicate incremental/terminal publishes (`PD4`) and wire `PD6` terminal table gate |
| `packages/capstone-agent/src/capstone_agent/thread_service.py` | Modify | Transactional idempotency + `PD2`/`PD3` guard on `native_artifact_published` in `append_runtime_event` (memory + PG) |
| `packages/capstone-agent/src/capstone_agent/product_delivery_gate.py` | Create | Deterministic `evaluate_table_delivery_gate` + CSV/XLSX non-empty byte/SHA-256 verification (`PD6`) |
| `packages/capstone-agent/src/capstone_agent/thread_products.py` | Modify | Deterministic cross-turn `lineage` (`logical_key`, `version_ordinal`, `supersedes_product_id`, `is_current`), `running` folding, and `current_only` query parameter (`PD5`) |
| `packages/capstone-app/src/threadProducts.ts` | Modify | Parse optional `lineage` metadata on `ProductEntry` |
| `packages/capstone-app/src/ProductDirectoryRail.tsx` & `ThreadProductsWorkspace.tsx` | Modify | Render `vN · 当前` / `vN · 历史` badges, prioritize current primary, fold historical versions & superseded `running` entries |
| `packages/capstone-agent/tests/test_product_delivery_*.py` | Create | Unit & integration tests for Tasks 1–6 |

---

### Task 1: Lean 4 `ProductDelivery.lean`, Checker, and Generated Policy Table

**Files:**
- Create: `tools/harness_verification/ProductDelivery.lean`
- Create: `tools/harness_verification/product_delivery_check.py`
- Create: `packages/capstone-agent/src/capstone_agent/product_delivery_policy.py`
- Modify: `Makefile:259-266`
- Test: `packages/capstone-agent/tests/test_product_delivery_policy.py`

**Interfaces:**
- Consumes: `tools/harness_verification/lean_check.py` (`checked_source`, `lean_binary`, `reject_mutations`, `verify_proofs`)
- Produces:
  - `admit_publish_role(declared: bool, scratch_path: bool, source_status: str, requested_role: str, has_primary_already: bool) -> str` returning `'primary' | 'support' | 'reproduction' | 'none' | 'reject'`
  - `admit_seal_event(is_terminal: bool, already_sealed: bool) -> str` returning `'emit' | 'noop'`
  - `settle_table_delivery(requires_table: bool, claims_file: bool, has_verified_primary_table: bool, has_verified_prior_reuse: bool) -> str` returning `'completed' | 'limited'`
  - `select_unique_primary_index(candidates: list[dict], *, requires_table_delivery: bool) -> int | None`

- [ ] **Step 1: Write failing unit tests for `product_delivery_policy.py`**

Create `packages/capstone-agent/tests/test_product_delivery_policy.py`:

```python
import pytest

from capstone_agent.product_delivery_policy import (
    admit_publish_role,
    admit_seal_event,
    select_unique_primary_index,
    settle_table_delivery,
)


def test_pd1_scratch_never_publishes():
    assert admit_publish_role(False, True, "completed", "none", False) == "reject"
    assert admit_publish_role(False, True, "completed", "primary", False) == "reject"
    assert admit_publish_role(False, True, "running", "support", False) == "reject"


def test_pd2_second_primary_demotes_to_support():
    assert admit_publish_role(True, False, "completed", "primary", False) == "primary"
    assert admit_publish_role(True, False, "completed", "primary", True) == "support"


def test_pd3_running_never_gets_primary():
    assert admit_publish_role(True, False, "running", "primary", False) == "none"
    assert admit_publish_role(True, False, "running", "support", False) == "support"


def test_pd4_terminal_seal_is_idempotent():
    assert admit_seal_event(True, False) == "emit"
    assert admit_seal_event(True, True) == "noop"
    assert admit_seal_event(False, False) == "emit"


def test_pd6_missing_required_table_forces_limited():
    assert settle_table_delivery(True, False, False, False) == "limited"
    assert settle_table_delivery(False, True, False, False) == "limited"
    assert settle_table_delivery(True, True, True, False) == "completed"
    assert settle_table_delivery(True, False, False, True) == "completed"
    assert settle_table_delivery(False, False, False, False) == "completed"


def test_select_unique_primary_total_order():
    candidates = [
        {"path": "power_long.csv", "size_bytes": 52_417_266, "declared_index": 0},
        {"path": "station_max_peak_valley_ranking.csv", "size_bytes": 3_187, "declared_index": 1},
    ]
    assert select_unique_primary_index(candidates, requires_table_delivery=True) == 1
    assert select_unique_primary_index(candidates, requires_table_delivery=False) == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_policy.py`  
Expected: FAIL (`ModuleNotFoundError: No module named 'capstone_agent.product_delivery_policy'`).

- [ ] **Step 3: Write `tools/harness_verification/ProductDelivery.lean`**

Create `tools/harness_verification/ProductDelivery.lean` defining `SourceStatus` (`running | completed`), `RequestedRole` (`primary | support | reproduction | none`), `AdmittedRole` (`primary | support | reproduction | none | reject`), `SealAction` (`emit | noop`), `Settlement` (`completed | limited`), the pure functions `admitPublishRole`, `admitSealEvent`, `settleTableDelivery`, and 7 theorems:
1. `scratchNeverAdmitted` (PD1)
2. `secondPrimaryDemoted` (PD2)
3. `runningNeverPrimary` (PD3)
4. `terminalSealIdempotent` (PD4)
5. `missingRequiredTableLimited` (PD6a)
6. `claimedFileWithoutTableLimited` (PD6b)
7. `verifiedTableOrReuseCompletes` (PD6c)

Emit `#print axioms` for all 7 theorems and print all exhaustive rows (`ROLE|...`, `SEAL|...`, `SETTLE|...`) in `main`.

- [ ] **Step 4: Write `tools/harness_verification/product_delivery_check.py` and generate `product_delivery_policy.py`**

Create `tools/harness_verification/product_delivery_check.py`:
- Runs `lean --run ProductDelivery.lean`
- Calls `verify_proofs` on all 7 theorems
- Calls `reject_mutations` with 7 fault mutations (one per theorem)
- Writes `packages/capstone-agent/src/capstone_agent/product_delivery_policy.py` on `--write`, containing the generated `PUBLISH_ROLE_TABLE`, `SEAL_EVENT_TABLE`, `TABLE_SETTLEMENT_TABLE`, lookup wrappers `admit_publish_role`, `admit_seal_event`, `settle_table_delivery`, and pure deterministic `select_unique_primary_index`.
- Wire `uv run --project packages/capstone-agent python tools/harness_verification/product_delivery_check.py` into `Makefile` under `check-harness-lean`.

- [ ] **Step 5: Generate table, run Lean checker and unit tests**

Run:
```bash
uv run --project packages/capstone-agent python tools/harness_verification/product_delivery_check.py --write
make check-harness-lean
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_policy.py
```
Expected: All 7 Lean theorems + 7 mutations verified; `make check-harness-lean` exits 0; 6 pytest tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/harness_verification/ProductDelivery.lean tools/harness_verification/product_delivery_check.py packages/capstone-agent/src/capstone_agent/product_delivery_policy.py packages/capstone-agent/tests/test_product_delivery_policy.py Makefile
git commit -m "feat(verify): prove ProductDelivery Lean policy and generate runtime tables"
```

---

### Task 2: TLA+ `ProductDelivery.tla`, Fault Counterexample Replay, and `trace_check.py` Extension

**Files:**
- Create: `tools/harness_verification/ProductDelivery.tla`
- Create: `tools/harness_verification/ProductDelivery.cfg`
- Create: `tools/harness_verification/product_delivery_replay.py`
- Modify: `tools/harness_verification/check.py`
- Modify: `tools/harness_verification/trace_check.py`
- Test: `packages/capstone-agent/tests/test_product_delivery_trace.py`

**Interfaces:**
- Consumes: `product_delivery_policy.py` (`admit_publish_role`, `admit_seal_event`, `settle_table_delivery`), `tools/harness_verification/check.py` (`suite`)
- Produces:
  - `PRODUCT_DELIVERY_FAULTS` in `check.py` (7 faults: `scratch_leak`, `multi_primary`, `premature_primary`, `duplicate_seal`, `dual_current`, `missing_table_complete`, `unverified_reuse_complete`)
  - `compare_product_delivery(traces)` in `product_delivery_replay.py`
  - `check_product_delivery_events(events: list[dict], *, requires_table_attempts: set[str] | None = None) -> list[dict]` in `trace_check.py` returning list of structured violation dicts (`{"rule": "PD1".."PD6", "event_seq": int, "detail": str}`)

- [ ] **Step 1: Write failing test for `check_product_delivery_events` in `trace_check.py`**

Create `packages/capstone-agent/tests/test_product_delivery_trace.py` testing:
1. Clean 2-turn event sequence (Turn 1 running preview `role=None` + terminal `primary` CSV + `support` long CSV + `attempt_completed`; Turn 2 terminal `primary` CSV superseding Turn 1 + `attempt_completed`) -> 0 violations.
2. Injected `scratch_leak` (`.py` file with `role=None`) -> reports `PD1`.
3. Injected `multi_primary` (two terminal `primary` files in one attempt) -> reports `PD2`.
4. Injected `premature_primary` (`source_status='running'`, `presentation_role='primary'`) -> reports `PD3`.
5. Injected `duplicate_seal` (two identical terminal `native_artifact_published`) -> reports `PD4`.
6. Injected `missing_table_complete` (attempt in `requires_table_attempts` completes with 0 primary tables and no reuse ref) -> reports `PD6`.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_trace.py`  
Expected: FAIL (`ImportError: cannot import name 'check_product_delivery_events'`).

- [ ] **Step 3: Write `ProductDelivery.tla`, `ProductDelivery.cfg`, and `product_delivery_replay.py`**

- `ProductDelivery.tla` models 2 turns (`turn \in 1..2`), `scratchPublished`, `runningPrimaryCount`, `terminalPrimaryCount`, `sealCount`, `currentVersionCount`, `settledStatus`, `requiresTable`, `hasVerifiedTable`, `hasVerifiedReuse`, `online`, `restarted`, with actions `CaptureRunning`, `SealTerminal`, `SettleTurn`, `NextTurn`, `Crash`, `Recover`, and invariants:
  - `PD1_WhitelistOnly == ~scratchPublished`
  - `PD2_UniquePrimaryPerAttempt == terminalPrimaryCount <= 1`
  - `PD3_NoPrematurePrimary == runningPrimaryCount = 0`
  - `PD4_IdempotentTerminalSeal == sealCount <= 1`
  - `PD5_SingleCurrentVersion == currentVersionCount <= 1`
  - `PD6_RequiredTableGate == (settledStatus = "completed" /\ requiresTable) => (hasVerifiedTable \/ hasVerifiedReuse)`
- `product_delivery_replay.py` verifies every TLC fault trace against `product_delivery_policy` and `check_product_delivery_events`.
- Wire `PRODUCT_DELIVERY_FAULTS` and `compare_product_delivery` into `tools/harness_verification/check.py`.
- Implement `check_product_delivery_events` in `tools/harness_verification/trace_check.py`.

- [ ] **Step 4: Run `test_product_delivery_trace.py` and `make check-harness`**

Run:
```bash
uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_trace.py
make check-harness
```
Expected: All trace tests PASS; `ProductDelivery` TLC clean + all 7 faults detected and replayed; `make check-harness` exits 0.

- [ ] **Step 5: Commit**

```bash
git add tools/harness_verification/ProductDelivery.tla tools/harness_verification/ProductDelivery.cfg tools/harness_verification/product_delivery_replay.py tools/harness_verification/check.py tools/harness_verification/trace_check.py packages/capstone-agent/tests/test_product_delivery_trace.py
git commit -m "feat(verify): add ProductDelivery TLA+ model, counterexample replay, and trace check"
```

---

### Task 3: Host Whitelist Filtering & Unique Primary Convergence (`PD1`, `PD2`, `PD3`)

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/resources/product-path-policy.json`
- Modify: `packages/capstone-agent/src/capstone_agent/native_product_roles.py`
- Modify: `packages/capstone-agent/src/capstone_agent/general_pi_executor.py:172-240`
- Modify: `packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs` (manifest template guidance)
- Test: `packages/capstone-agent/tests/test_product_delivery_roles.py`

**Interfaces:**
- Consumes: `product_delivery_policy.py` (`admit_publish_role`, `select_unique_primary_index`)
- Produces:
  - `is_scratch_product_path(path: str | PurePosixPath) -> bool` in `native_product_roles.py`
  - `resolve_workspace_product_roles(files: list[dict], declared_roles: dict[str, str], *, source_status: str, requires_table_delivery: bool = False) -> dict[str, str | None]` in `native_product_roles.py` (keys are ONLY publishable paths; `scratch` paths are excluded; at most one `primary` on `completed`; zero `primary` on `running`)

- [ ] **Step 1: Write failing tests for whitelist & unique-primary convergence**

Create `packages/capstone-agent/tests/test_product_delivery_roles.py` testing:
1. `collect_artifacts` excludes undeclared `analyze_peak_valley.py`, `regenerate.py`, `_checks.csv`, `_tmp_agg.csv` (`PD1`).
2. Explicitly registered `reproduction` script in `.capstone-products.json` IS published with `presentation_role='reproduction'`.
3. When `.capstone-products.json` declares both `power_long.csv` (52 MB) and `station_max_peak_valley_ranking.csv` (3 KB) as `primary` with `requires_table_delivery=True`, `collect_artifacts` seals ONLY `station_max_peak_valley_ranking.csv` as `primary` and demotes `power_long.csv` to `support` (`PD2`).
4. When `collect_artifacts` runs in live capture mode (`unchanged is not None`, `source_status='running'`), no artifact carries `presentation_role='primary'` (`PD3`).
5. When `.capstone-products.json` exists with explicit declarations, extra undeclared intermediate `.csv` files in workspace are treated as `scratch` and excluded.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_roles.py`  
Expected: FAIL.

- [ ] **Step 3: Implement whitelist policy, `resolve_workspace_product_roles`, and wire `collect_artifacts` + `general-sdk.mjs`**

- Extend `resources/product-path-policy.json` with `scratch_suffixes` (`.py`, `.sh`, `.bash`, `.zsh`, `.js`, `.mjs`, `.ts`, `.sql`, `.log`, `.tmp`), `scratch_name_prefixes` (`_`, `tmp_`, `temp_`), and `scratch_roots` (`tmp`, `scratch`, `scripts`).
- Implement `is_scratch_product_path` and `resolve_workspace_product_roles` in `native_product_roles.py` backed by `admit_publish_role` and `select_unique_primary_index`.
- Update `collect_artifacts` in `general_pi_executor.py` (accept optional `requires_table_delivery: bool = False`, default `False`) to filter out `scratch` files and apply `resolve_workspace_product_roles` before returning artifact descriptors.
- Update `general-sdk.mjs` `.capstone-products.json` prompt/template guidance to state: declare at most one `primary` final deliverable, put supporting long tables / comparisons under `support`, and only register scripts as `reproduction` when explicitly requested.

- [ ] **Step 4: Run focused backend tests**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_roles.py packages/capstone-agent/tests/test_general_pi_executor.py packages/capstone-agent/tests/test_native_product_roles.py` (only existing files that match)  
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-agent/src/capstone_agent/resources/product-path-policy.json packages/capstone-agent/src/capstone_agent/native_product_roles.py packages/capstone-agent/src/capstone_agent/general_pi_executor.py packages/capstone-agent/src/capstone_agent/resources/general-sdk.mjs packages/capstone-agent/tests/test_product_delivery_roles.py
git commit -m "feat(products): enforce whitelist, scratch isolation, and unique primary convergence"
```

---

### Task 4: Idempotent Single-Seal Publication & Running-Preview Isolation (`PD2`, `PD3`, `PD4`)

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/native_artifact_projection.py:122-145`
- Modify: `packages/capstone-agent/src/capstone_agent/delegated_runtime.py:864-935`
- Modify: `packages/capstone-agent/src/capstone_agent/thread_service.py:3185-3200, 6375-6392`
- Test: `packages/capstone-agent/tests/test_product_delivery_idempotency.py`

**Interfaces:**
- Consumes: `product_delivery_policy.py` (`admit_seal_event`, `admit_publish_role`)
- Produces:
  - Transactional idempotency in `ThreadService.append_runtime_event` and `PostgresThreadService.append_runtime_event` for `native_artifact_published`:
    - Strips `presentation_role='primary'` if `source_status == 'running'` (`PD3`).
    - Demotes a 2nd terminal `primary` for the same `attempt_id` to `support` (`PD2`).
    - Returns the existing `EventEnvelope` (no duplicate row written) if `(attempt_id, artifact_id, sha256, source_status, presentation_role)` was already published (`PD4`).

- [ ] **Step 1: Write failing tests for idempotency & running-preview isolation**

Create `packages/capstone-agent/tests/test_product_delivery_idempotency.py` testing:
1. `project_native_artifact_capture` (`source_status='running'`) strips `presentation_role='primary'` (`PD3`).
2. Calling `ThreadService.append_runtime_event` twice with the same `completed` `native_artifact_published` returns the original `EventEnvelope` and leaves exactly 1 public event (`PD4`).
3. Calling `ThreadService.append_runtime_event` with `running` followed by `completed` for the same `artifact_id` emits 1 `running` (`role=None`) and 1 `completed` (`role='primary'`); a 2nd `completed` is a no-op.
4. Attempting to emit a 2nd distinct `completed` `primary` in the same `attempt_id` is demoted to `support` (`PD2`).
5. `delegated_runtime._publish_artifact_descriptors` deduplicates duplicate descriptors in memory before emitting.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_idempotency.py`  
Expected: FAIL.

- [ ] **Step 3: Implement guards in `native_artifact_projection.py`, `delegated_runtime.py`, and `thread_service.py`**

- In `native_artifact_projection.py`: when `document['status'] == 'running'` and `metadata.get('presentation_role') == 'primary'`, omit `presentation_role` (keep `None`).
- In `delegated_runtime.py`: track `self._published_artifact_keys` per run in `_incremental_artifact_transfers` and `_publish_artifact_descriptors`, skipping already-emitted `(artifact_id, sha256, source_status, presentation_role)`.
- In `thread_service.py`: add shared helper `_admit_or_dedupe_native_artifact(existing_artifacts, payload)` used by both `ThreadService.append_runtime_event` (in-memory) and `PostgresThreadService.append_runtime_event` (inside the existing `FOR UPDATE` transaction) enforcing `PD2`, `PD3`, and `PD4`.

- [ ] **Step 4: Run focused backend tests**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_idempotency.py packages/capstone-agent/tests/test_thread_service.py` (matching existing thread tests)  
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-agent/src/capstone_agent/native_artifact_projection.py packages/capstone-agent/src/capstone_agent/delegated_runtime.py packages/capstone-agent/src/capstone_agent/thread_service.py packages/capstone-agent/tests/test_product_delivery_idempotency.py
git commit -m "feat(products): enforce idempotent terminal sealing and running-preview isolation"
```

---

### Task 5: Cross-Turn Immutable Lineage & Session Current Projection (`PD5`)

**Files:**
- Modify: `packages/capstone-agent/src/capstone_agent/thread_products.py:210-335, 723-736`
- Test: `packages/capstone-agent/tests/test_product_lineage.py`

**Interfaces:**
- Consumes: `native_artifact_published` immutable events in `thread_products.py`
- Produces:
  - `derive_logical_key(work_id: str | None, presentation_role: str | None, file_name: str, *, supersedes_logical_key: str | None = None) -> str`
  - `attach_product_lineage(entries: list[dict]) -> list[dict]` adding `entry['lineage'] = {'logical_key': str, 'version_ordinal': int, 'supersedes_product_id': str | None, 'is_current': bool}` (and mirroring into `entry['source']['lineage']` only if needed—keep `entry['lineage']` clean on top-level `ProductEntry`)
  - Folding superseded `running` entries when a `completed` entry exists for the same `(attempt_id, artifact_id)`
  - Optional `current_only: bool = False` query parameter on `product_index(...)` and `GET /api/v1/threads/{thread_id}/product-index`

- [ ] **Step 1: Write failing tests for cross-turn lineage, `running` folding, and `current_only`**

Create `packages/capstone-agent/tests/test_product_lineage.py` testing:
1. Turn 1 `ranking.csv` (`primary`), Turn 2 `ranking_v2.csv` (`primary`), Turn 4 `ranking_peaks.csv` (`primary`) in the same `work_id` share `logical_key == f"{work_id}:primary:table"`, get `version_ordinal` 1, 2, 3, `supersedes_product_id` chaining cleanly, and **only** v3 has `is_current=True` (`PD5`).
2. `support` files (`power_long.csv`) form their own independent lineage (`f"{work_id}:support:power_long.csv"`) and do not collide with `primary:table`.
3. When both `running` and `completed` events exist for the same `(attempt_id, artifact_id)`, `product_index` folds away the `running` entry and returns only the `completed` entry.
4. `product_index(..., current_only=True)` returns only `is_current=True` entries (and non-versioned entries like `process_record` if not filtered out, or only current deliverables).

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_lineage.py`  
Expected: FAIL.

- [ ] **Step 3: Implement lineage derivation, `running` folding, and `current_only` in `thread_products.py`**

- Compute lineage chronologically (ascending `event_seq`) across all scanned `completed` `native_file` products in `_index_page`, attach `lineage` dict to each `completed` `native_file` entry, fold any `running` entry whose `(attempt_id, artifact_id)` has a `completed` entry, and apply `current_only` filtering when requested.
- Wire `current_only: bool = False` into `list_products` route (`GET /api/v1/threads/{thread_id}/product-index`).

- [ ] **Step 4: Run focused backend tests**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_lineage.py packages/capstone-agent/tests/test_thread_products.py`  
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-agent/src/capstone_agent/thread_products.py packages/capstone-agent/tests/test_product_lineage.py
git commit -m "feat(products): derive cross-turn immutable lineage and fold superseded previews"
```

---

### Task 6: Answer–Primary-Table Consistency Terminal Gate (`PD6`)

**Files:**
- Create: `packages/capstone-agent/src/capstone_agent/product_delivery_gate.py`
- Modify: `packages/capstone-agent/src/capstone_agent/delegated_runtime.py:730-805`
- Modify: `packages/capstone-agent/src/capstone_agent/harness.py` (surface `delivery_limitations` / `limited` status when `PD6` triggers)
- Test: `packages/capstone-agent/tests/test_product_delivery_gate.py`

**Interfaces:**
- Consumes: `product_delivery_policy.py` (`settle_table_delivery`), artifact store / workspace file bytes + SHA-256
- Produces:
  - `verify_table_artifact_nonempty(path: Path, expected_sha256: str) -> bool` (verifies SHA-256 and non-empty CSV header+>=1 row or non-empty XLSX active sheet)
  - `detect_table_delivery_claim(answer_text: str) -> bool` (structural filename `.csv`/`.xlsx` delivery assertion check excluding explicit negation phrases like “未生成/未修改/沿用上一轮/无需补列”)
  - `evaluate_table_delivery_gate(*, requires_table_delivery: bool, answer_text: str, published_artifacts: list[dict], verified_table_ids: set[str], verified_prior_reuse_refs: list[dict]) -> dict` returning `{"status": "completed" | "limited", "limitation_code": str | None, "limitation_message": str | None}`

- [ ] **Step 1: Write failing tests for `product_delivery_gate.py`**

Create `packages/capstone-agent/tests/test_product_delivery_gate.py` testing:
1. Answer says “已生成 `station_max_peak_valley_ranking.csv`” with 0 published artifacts -> `status == "limited"`, `limitation_code == "missing_required_primary_table"`.
2. Answer says “已按上一轮交付表核对，无需补列、未做任何修改” with valid `verified_prior_reuse_refs` -> `status == "completed"`.
3. `requires_table_delivery=True` with valid non-empty CSV verified by SHA-256 as `primary` -> `status == "completed"`.
4. `requires_table_delivery=True` with header-only (0 data rows) CSV -> `verify_table_artifact_nonempty` returns `False` -> `status == "limited"`.
5. Plain prose Q&A (`requires_table_delivery=False`, no CSV/XLSX delivery claim) -> `status == "completed"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_gate.py`  
Expected: FAIL.

- [ ] **Step 3: Implement `product_delivery_gate.py` and wire into `delegated_runtime.py` + `harness.py`**

- Implement `verify_table_artifact_nonempty`, `detect_table_delivery_claim`, and `evaluate_table_delivery_gate` (calling Lean-generated `settle_table_delivery`).
- Wire `evaluate_table_delivery_gate` at terminal settlement in `delegated_runtime.py`: when `status == "limited"`, preserve the answer text & artifacts, append a visible limitation notice and emit a diagnostic `validation_observation` (`stage='product_delivery_gate'`, `status='limited'`, `code='missing_required_primary_table'`), and mark the delivery outcome as `limited` (never false `completed`).

- [ ] **Step 4: Run focused backend tests**

Run: `uv run --project packages/capstone-agent python -m pytest -q packages/capstone-agent/tests/test_product_delivery_gate.py packages/capstone-agent/tests/test_delegated_runtime.py`  
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/capstone-agent/src/capstone_agent/product_delivery_gate.py packages/capstone-agent/src/capstone_agent/delegated_runtime.py packages/capstone-agent/src/capstone_agent/harness.py packages/capstone-agent/tests/test_product_delivery_gate.py
git commit -m "feat(products): enforce PD6 answer-primary-table consistency gate"
```

---

### Task 7: Frontend Minimal Lineage Compatibility, `local-dev` Rebuild, and 16-Station `station-ranking-v1` End-to-End Acceptance

**Files:**
- Modify: `packages/capstone-app/src/threadProducts.ts`
- Modify: `packages/capstone-app/src/ProductDirectoryRail.tsx`
- Modify: `packages/capstone-app/src/ThreadProductsWorkspace.tsx`
- Test: `packages/capstone-app/src/ThreadProductsWorkspace.test.tsx`

**Interfaces:**
- Consumes: `lineage?: { logical_key: string; version_ordinal: number; supersedes_product_id: string | null; is_current: boolean }` from `GET /api/v1/threads/{thread_id}/product-index`
- Produces: Version badge (`vN · 当前` / `vN · 历史`), current-primary-first ordering, collapsible historical versions, and collapsed superseded `running` previews.

- [ ] **Step 1: Add failing Vitest assertions in `ThreadProductsWorkspace.test.tsx`**

Test:
1. Two versions of the same `logical_key` (`v1` `is_current=false`, `v2` `is_current=true`) render `v2 · 当前` in the primary section and tuck `v1 · 历史` into a collapsible historical section that expands on click.
2. When both `running` and `completed` entries share `(attempt_id, artifact_id)`, only the `completed` entry is rendered.

- [ ] **Step 2: Run Vitest to verify failure**

Run: `npm --prefix packages/capstone-app exec vitest run src/ThreadProductsWorkspace.test.tsx`  
Expected: FAIL.

- [ ] **Step 3: Implement minimal frontend compatibility**

- Parse optional `lineage` in `threadProducts.ts` (zero-break fallback when absent).
- Render `vN · 当前` / `vN · 历史` badges in `ProductDirectoryRail.tsx` and group historical versions (`is_current === false`) into a collapsible `<details>` / toggle section while keeping current `primary` products first.
- Deduplicate superseded `running` entries by `(attempt_id, artifact_id)` in `ThreadProductsWorkspace.tsx`.

- [ ] **Step 4: Run full focused verification suite (`make check-harness` + pytest + Vitest + frontend build)**

Run:
```bash
make check-harness
uv run --project packages/capstone-agent python -m pytest -q \
  packages/capstone-agent/tests/test_product_delivery_policy.py \
  packages/capstone-agent/tests/test_product_delivery_trace.py \
  packages/capstone-agent/tests/test_product_delivery_roles.py \
  packages/capstone-agent/tests/test_product_delivery_idempotency.py \
  packages/capstone-agent/tests/test_product_lineage.py \
  packages/capstone-agent/tests/test_product_delivery_gate.py
npm --prefix packages/capstone-app exec vitest run src/ThreadProductsWorkspace.test.tsx src/nativeArtifacts.test.ts src/InstructionFiles.test.tsx
npm --prefix packages/capstone-app run build
```
Expected: All PASS.

- [ ] **Step 5: Commit frontend changes**

```bash
git add packages/capstone-app/src/threadProducts.ts packages/capstone-app/src/ProductDirectoryRail.tsx packages/capstone-app/src/ThreadProductsWorkspace.tsx packages/capstone-app/src/ThreadProductsWorkspace.test.tsx
git commit -m "feat(app): display product version lineage badges and fold historical/running entries"
```

- [ ] **Step 6: Rebuild `local-dev` and run 16-station `station-ranking-v1` end-to-end acceptance**

1. Run `make capstone-local-rebuild` and verify `curl -fsS http://127.0.0.1:5174/api/v1/deployment-version` matches HEAD across App/API/worker.
2. Reuse existing Chrome `local-dev` tab (`http://127.0.0.1:5174/?workspace=personal-admin...`), create a new session, upload all 16 verified CSVs from `.grid-agent/acceptance/station-ranking-v1/`, and run:
   - **Phase A**: 6-turn historical regression (`manifest.json` turns 1–6) -> assert 16/16 stations, 0 scratch `.py`/`_tmp_*` leaks (`PD1`), `<= 1` terminal `primary` per attempt (`PD2`), 0 `running` `primary` (`PD3`), 0 duplicate terminal seals (`PD4`), clean `v1 → v2 → ...` single-current lineage (`PD5`), valid `PD6` settlement.
   - **Phase B**: 1 explicit-criterion alignment turn (“请改用 4 秒滑动窗口（步长 40 ms，每窗 100 点）重算，且仅跳过该时刻全站所有 -00P 测点全为 0 的无效行，输出含排名、场站、设备、最大峰谷值、峰值、峰值时间、谷值、谷值时间的 CSV 主表”) -> verify resulting `is_current=true` primary CSV passes `.grid-agent/acceptance/station-ranking-v1/station_ranking.py` `check_rows` against `reference.csv` with **0 errors** across all 16 stations!
   - **Phase C**: Run `trace_check.py` `check_product_delivery_events` on the real session event stream -> verify **0 violations** (`PD7`).
3. Record verification report and prepare branch for PR merge into `dev` + control-graph alignment.
