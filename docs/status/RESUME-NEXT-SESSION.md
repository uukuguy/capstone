# Live Session Checkpoint

> Updated: 2026-12-14 17:00 CST. M1 (PR #696), M2 (PR #698), and M3 (PR #700) merged into `dev`; ready for user confirmation to start M4 rollout (`local-dev` + `dky3-*`).

## TL;DR

- **`capstone-artifacts` M1–M3 merged into `dev`**:
  - Design Spec & M1 Plan: `fc0a96c4` (PR #695, macOS `docs` CI 56s passed)
  - M1 Foundation & Isolation: `f80d471c` (PR #696, CI `Run 49242250854` 3m21s passed + Docker `4900`/`4901` smoke; control sync PR #697 `0bd9aa4a`)
  - M2 All 9 Types, `artifact-editor` Copilot & Format Governance: `82c9bd94` (PR #698, CI `Run 49245895028` 3m15s passed; control sync PR #699 `da36fa45`)
  - M3 Authoritative Read-Only Injection, Staleness Alerts & GB-Scale Bounded Slices: `78dc96af` (PR #700, CI `Run 49248593366` 4m21s passed; `verify_capstone_artifacts_m3.sh`: 13 Node + 12 Pytest + `canary_compatibility_guard` + 83 Vitest + `tsc` + 174 governance tests)
- **Deployments unchanged**: `local-dev` (`:5174`, backend/Native `b318786b`, App `305d870d`) and `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) have NOT yet been redeployed with `capstone-artifacts`; legacy `成果` tab remains 100% intact.
- **Active next step (M4)**: Await user confirmation to begin `local-dev` live end-to-end rebuild/verification (`make capstone-local-rebuild` + `artifacts` Compose profile), then roll out progressively to `dky3-dev`/`canary`/`stable` and gate legacy `成果` tab replacement.

## Versions and Runtime

| Item | State |
|---|---|
| `dev` / `origin/dev` HEAD | `78dc96af` (prior to M3 closeout control sync PR) |
| `local-dev` (`http://127.0.0.1:5174/`) | Ready (`execution_lane: default`), backend/executor `b318786b`, App build `305d870d` (`artifacts` M1–M3 not yet deployed) |
| `192.168.72.66` (`dky3-dev :5176`, `dky3-canary :5175`, `dky3-stable :5173`) | App `305d870d`, backend/Native `b318786b`, rollback backups `runtime.env.bak-before-b318786b` and `runtime.env.bak-before-app-305d870d` kept |
| Cloud and demo stages | Unchanged |

## Next Steps (M4 Readiness Checklist)

1. Rebuild `local-dev` with `CAPSTONE_ARTIFACTS_ENABLED=true` and `artifacts` Compose profile (`4900`/`4901`), run end-to-end Playwright/Chrome checks across all 9 artifact types, Copilot Focus Chip + 3 Outcome Cards, pure-IP zero-Cookie sandbox, `from-product`, and `ArtifactSourcesDrawer`.
2. Roll out sequentially to `192.168.72.66` (`dky3-dev :5176` -> `dky3-canary :5175` -> `dky3-stable :5173`) verifying historical `ProductRef` compatibility and `account` mode cross-port Cookie isolation.
3. Gate legacy `成果` tab merge/replacement only after full M4 intranet acceptance passes.
