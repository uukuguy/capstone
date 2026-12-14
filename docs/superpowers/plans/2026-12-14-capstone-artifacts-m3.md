# Capstone Artifacts M3 Implementation Plan

> **Baseline**: `dev` @ `da36fa45` (M2 PR #698 + Control Sync PR #699 merged)
> **Design Spec**: [2026-12-14-capstone-artifacts-design.md](../specs/2026-12-14-capstone-artifacts-design.md)
> **Target Branch**: `feat/capstone-artifacts-m3` -> `dev`

## Scope

M3 delivers authoritative read-only data injection from `reviewed-retrieval`/`general-pi` and `pandapower`/`pypsa` Authorities (`result_id`, `evidence_refs`, `model_revision`, `resource_id+version+digest`), cryptographic `immutable_fingerprint` protection separating `verified` upstream sources from `human_or_copilot_edited` layers, staleness detection with explicit `gap` warnings and atomic rebind, and GB-scale anti-OOM bounded slice guards.

## Task Breakdown

1. **Task 4.1 — M3 Implementation Plan**: Record schema invariants and acceptance gates in this plan document.
2. **Task 4.2 — Backend Authoritative Source Engine (`capstone-agent`)**:
   - `packages/capstone-agent/src/capstone_agent/artifacts_sources.py`:
     - `MAX_INJECTED_SLICE_BYTES = 512 * 1024`, `MAX_INJECTED_ROWS = 1000`, `VALID_SOURCE_KINDS`.
     - `compute_source_fingerprint`, `build_verified_grid_source`, `build_verified_retrieval_source` (with GB-scale bounded slice and base64 rejection), `verify_verified_sources_preserved`, `evaluate_sources_freshness`.
   - `packages/capstone-agent/src/capstone_agent/artifacts_store.py`:
     - `bind_verified_source`, `rebind_verified_source`, and immutability enforcement inside `create_or_revise_artifact`.
   - `packages/capstone-agent/src/capstone_agent/artifacts_http.py`:
     - `GET .../sources`, `POST .../sources/inject`, `POST .../sources/rebind`, plus internal `/api/internal/artifacts/tool` `inject_source` & `sources`.
   - `packages/capstone-agent/tests/test_artifacts_sources.py`.
3. **Task 4.3 — Frontend `ArtifactSourcesDrawer.tsx`, Staleness Alerts & Copilot Context**:
   - Extend `artifactStudioClient.ts` (`listSources`, `injectSource`, `rebindSource`).
   - Create `ArtifactSourcesDrawer.tsx` & `ArtifactSourcesDrawer.test.tsx`.
   - Integrate into `ArtifactStudioWorkspace.tsx` and `ArtifactCopilotScene.tsx` (`has_stale_sources`, `verified_source_count`, header badge, rebind & main-thread escalation).
4. **Task 4.4 — Skill Update, M3 Verification Gate & CI Routing**:
   - Update `configs/runtime/general-pi/skills/capstone-artifacts/SKILL.md`.
   - Create `scripts/verify_capstone_artifacts_m3.sh`.
   - Update `tools/ci_scope.py`, `tools/tests/test_artifacts_ci_scope.py`, and `.github/workflows/verify.yml`.
