# Live Session Checkpoint

> Updated: 2026-12-14 16:25 CST. M1 merged into `dev` via PR #696; advancing into M2 on branch `feat/capstone-artifacts-m2`.

## TL;DR

- **`capstone-artifacts` Design & M1 Plan** merged into `dev` at `fc0a96c4` (PR #695, macOS `docs` CI 56s passed).
- **`capstone-artifacts` M1 Foundation & Isolation** merged into `dev` at `f80d471c` (PR #696, macOS `capstone-artifacts` CI `Run 49242250854` 3m21s passed, `verify_capstone_artifacts_m1.sh` and Docker `4900`/`4901` smoke verified).
- **Deployments unchanged**: `local-dev` (`:5174`, backend/Native `b318786b`, App `305d870d`) and `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) were not redeployed in M1.
- **Active next step**: Implement M2 (`docs/superpowers/plans/2026-12-14-capstone-artifacts-m2.md`) in isolated worktree `.worktrees/capstone-artifacts-m2` (`feat/capstone-artifacts-m2`).

## Versions and Runtime

| Item | State |
|---|---|
| `dev` / `origin/dev` HEAD | `f80d471c` (prior to M1 closeout control sync PR) |
| `local-dev` (`http://127.0.0.1:5174/`) | Ready (`execution_lane: default`), backend/executor `b318786b`, App build `305d870d` (artifacts M1 not yet deployed) |
| `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) | App `305d870d`, backend/Native `b318786b`, rollback backups `runtime.env.bak-before-b318786b` and `runtime.env.bak-before-app-305d870d` kept |
| Cloud and demo stages | Unchanged |

## Delivered Since Last Handoff (`305d870d..f80d471c`)

- `fc0a96c4` (PR #695): merged `docs/superpowers/specs/2026-12-14-capstone-artifacts-design.md`, `docs/superpowers/plans/2026-12-14-capstone-artifacts-m1.md`, and top-level registration in `2026-10-16-enterprise-unified-execution.md`.
- `f80d471c` (PR #696): merged M1 (`services/capstone-artifacts/` vendored Apache-2.0 `open-artifacts` `@ 44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8`, pure-IP zero-Cookie port `4901` isolation + strict CSP, contract-compliant `capstone-auth-plugin.mjs`, additive PG/SQLite `ArtifactStore`, HMAC ticket/HTTP routes, `ArtifactStudioWorkspace` coexistence tab, Compose + `canary_compatibility_guard` + focused `capstone-artifacts` CI).

## Next Steps (Immediate, Action-Level)

1. Merge M1 closeout control sync PR (`docs/capstone-artifacts-m1-closeout-20261214`) into `dev`.
2. Create isolated worktree `.worktrees/capstone-artifacts-m2` on `feat/capstone-artifacts-m2` and implement M2:
   - All 9 artifact types enabled (`slides`, `design`, `design-system`, `whiteboard`, `sheets`, `data`, `docs`, `motion`, `page`) + typed `postMessage` embed bridge.
   - `ArtifactCopilotScene.tsx` (`artifact-editor` scene with Single Focus Chip + Three Outcome Cards) and State B smart 3-column collapse (`< 1600px`).
   - Deterministic semantic title extraction & multi-turn same-filename guard (`explicit_artifact_id`), HTML single-file `page` ingestion, `.md` intranet local image resolver & offline export inlining, `成果 -> 制品工坊` one-click conversion (`POST .../from-product`), `publish` / `revisions` / `export` / `dispatch-comments`, and `general-pi` `capstone-artifacts` skill.
3. Advance after M2 into M3 (authoritative `reviewed-retrieval` & `pandapower`/`pypsa` read-only injection, Sources staleness badge, GB-scale bounded slices) and M4 (`local-dev` + `dky3-*` rollout & replacing legacy `成果` tab).

## Invariants to Preserve

- Keep legacy `成果` tab (`ThreadProductsWorkspace.tsx`) 100% functional alongside `制品工坊` until M4 acceptance.
- Keep `3th-party/open-artifacts/` untouched; never modify sibling repositories (`capstone-supervision`, `data-gateway`).
- Never pass `allow-same-origin` on untrusted artifact `<iframe sandbox>` in pure-IP mode or mint/leak secrets into browser logs.
