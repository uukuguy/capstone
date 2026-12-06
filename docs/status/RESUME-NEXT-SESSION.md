# Live Session Checkpoint

> Updated: 2026-12-06 15:22 CST.

## TL;DR

- Merged [PR #618](https://github.com/uukuguy/capstone/pull/618) -> `dev` `5bbeb4cc` (`macOS shared-workspace-lanes` CI 4m22s), adding `CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON` -> `POST /api/v1/auth/seamless` (CSRF + enabled-account + workspace-RBAC guarded), `threadAccess.ts` automatic seamless entry for bookmarked `?workspace=` URLs in `account` mode, and `CAPSTONE_AUTH_*` pass-through in `compose.yaml` and `deploy/intranet/lane-compose.yaml`.
- Rolled out `5bbeb4cc` with `CAPSTONE_AUTH_MODE=account` across **all four active environments**:
  - `local-dev` (`:8767` / `:5174`, `sha256:30f7965253f6`): deleted 12 empty workspaces, archived 9 eval/test workspaces, kept `enterprise` (815 threads) active, bootstrapped `admin` (`owner` of `enterprise`), verified `AuthGate` + workspace list via Playwright.
  - `192.168.72.66` `dky3-dev` (`:5176`), `dky3-canary` (`:5175`), and `dky3-stable` (`:5173`) (backend `5bbeb4cc`, App `5bbeb4cc`, General Pi unchanged `27c92fca`): saved SQL backups under `/data/backups/`, deleted 2 empty workspaces (`空间-5a11f29a`, `空间-e26f1f20`), archived 5 trial workspaces, kept `enterprise` and real user workspace `空间-f5643e66` (`dky3-store` 4 threads, `dky3-dev` 3 threads) active, provisioned `admin` and `ndcc-auto` (`国调自动化处`, bound seamlessly to `空间-f5643e66` and isolated from `enterprise` `403`), and verified `/`, `/?workspace=空间-f5643e66`, and admin login across all three lanes via Playwright.
- Preserved repository boundaries (`data-gateway` self-managed; `local-demo` untouched) and root supervision WIP untouched.

## Where things stand

- **Capstone Git (`dev` = `origin/dev` = `5bbeb4cc` + docs alignment PR)**
  - Preserved local supervision WIP in `/Users/sujiangwen/sandbox/SGAI/capstone` (`docs/superpowers/specs/2026-12-02-dispatch-supervision-design.md`, `docs/调度监管智能体/`, `packages/capstone-agent/src/capstone_agent/supervision/`, `packages/capstone-agent/tests/test_supervision_corpus_ingest.py`, plus `AGENTS.md` and `2026-10-07-capstone-core-evolution-discussion.md` edits).
- **Live Environments (`CAPSTONE_AUTH_MODE=account` everywhere)**:
  - `local-dev` (`http://127.0.0.1:5174/`): `5bbeb4cc`, active workspace `enterprise` + `personal-admin` (`admin` bootstrapped).
  - `dky3-dev` (`http://192.168.72.66:5176/`): `5bbeb4cc`, active workspaces `enterprise` + `空间-f5643e66` + personal workspaces (`admin`, `ndcc-auto` seamless).
  - `dky3-canary` (`http://192.168.72.66:5175/`) & `dky3-stable` (`http://192.168.72.66:5173/`): `5bbeb4cc` over shared `dky3-store`, active workspaces `enterprise` + `空间-f5643e66` + personal workspaces (`admin`, `ndcc-auto` seamless).

## Next steps

1. When ready to connect intranet SSO/reverse-proxy authentication, wire `ProxyHeaderIdentityProvider` env configuration (`CAPSTONE_SSO_TRUSTED_PROXY=true`, header names, shared proxy secret).
2. Otherwise select the next delivery package from the canonical worklist (`docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`) or continue dispatch supervision work in the root checkout.
