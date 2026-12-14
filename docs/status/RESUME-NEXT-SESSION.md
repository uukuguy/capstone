# Live Session Checkpoint

> Updated: 2026-12-14 16:48 CST. M1 (PR #696) and M2 (PR #698) merged into `dev`; advancing into M3 on branch `feat/capstone-artifacts-m3`.

## TL;DR

- **`capstone-artifacts` Design & M1** merged into `dev`: `fc0a96c4` (PR #695) and `f80d471c` (PR #696, M1 closeout PR #697 `0bd9aa4a`).
- **`capstone-artifacts` M2** merged into `dev` at `82c9bd94` (PR #698, macOS `capstone-artifacts` CI `Run 49245895028` 3m15s passed; `verify_capstone_artifacts_m2.sh`: 13 Node + 9 Pytest + `canary_compatibility_guard` + 81 Vitest + `tsc` + 174 governance tests).
- **Deployments unchanged**: `local-dev` (`:5174`, backend/Native `b318786b`, App `305d870d`) and `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) have not been redeployed yet.
- **Active next step**: Implement M3 (authoritative `reviewed-retrieval` & `pandapower`/`pypsa` read-only injection, `immutable_fingerprint` guard, `Sources` staleness detection & UI drawer, GB-scale bounded slices) in isolated worktree `.worktrees/capstone-artifacts-m3` (`feat/capstone-artifacts-m3`).

## Versions and Runtime

| Item | State |
|---|---|
| `dev` / `origin/dev` HEAD | `82c9bd94` (prior to M2 closeout control sync PR) |
| `local-dev` (`http://127.0.0.1:5174/`) | Ready (`execution_lane: default`), backend/executor `b318786b`, App build `305d870d` (artifacts M1/M2 not yet deployed) |
| `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) | App `305d870d`, backend/Native `b318786b`, rollback backups `runtime.env.bak-before-b318786b` and `runtime.env.bak-before-app-305d870d` kept |
| Cloud and demo stages | Unchanged |

## Next Steps (Immediate, Action-Level)

1. Merge M2 closeout control sync PR (`docs/capstone-artifacts-m2-closeout-20261214`) into `dev`.
2. Implement M3 on `.worktrees/capstone-artifacts-m3` (`feat/capstone-artifacts-m3`):
   - `packages/capstone-agent/src/capstone_agent/artifacts_sources.py` + endpoints (`GET .../sources`, `POST .../sources/inject`, `POST .../sources/rebind`) + internal `inject_source` / `sources` actions.
   - `ArtifactSourcesDrawer.tsx` + `ArtifactStudioWorkspace.tsx` staleness badge + `rebind` & `发给主会话重算` escalation.
3. After M3 PR merges into `dev`, advance into M4 (`local-dev` + `dky3-dev`/`canary`/`stable` rollout & replacing legacy `成果` tab).

## Invariants to Preserve

- Keep legacy `成果` tab (`ThreadProductsWorkspace.tsx`) 100% functional alongside `制品工坊` until M4 acceptance.
- Keep `3th-party/open-artifacts/` untouched; never modify sibling repositories (`capstone-supervision`, `data-gateway`).
- Verified upstream Authority & retrieval sources are read-only with immutable SHA-256 fingerprints; human/Copilot edits never forge Authority truth.
