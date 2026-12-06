# Live Session Checkpoint

> Updated: 2026-12-06 14:05 CST.

## TL;DR

- Completed and merged Workspace Ownership & User Login ([PR #616](https://github.com/uukuguy/capstone/pull/616) -> `dev` `83194d2b`, macOS `shared-workspace-lanes` CI passed in 2m14s): `CAPSTONE_AUTH_MODE=open|operator|account`, `LocalPasswordProvider` + reserved `ProxyHeaderIdentityProvider`, additive PostgreSQL schema (`capstone_accounts`, `capstone_account_sessions`, `capstone_workspace_members`, workspace visibility/owner columns), pre-thread RBAC (`owner`/`editor`/`viewer`), and frontend `AuthGate` / `AccountMenu` / `AdminUsersModal` / upgraded `WorkspaceSwitcher` / 403 recovery / viewer read-only mode.
- Verified isolated real-PostgreSQL + Vite + headless Chrome `CAPSTONE_AUTH_MODE=account` E2E acceptance (`E2E_ACCOUNT_MODE_ACCEPTANCE_OK`, Steps A–I, 0 page/unexpected console errors) and rebuilt `local-dev` from `83194d2b` (`sha256:3a924c8dc65f9dc24771c16adc2a8ae484417a08c312d511cbd5f2807dbd63d7`, `:8767/health/ready` 200, default `open` mode regression-free).
- Preserved repository boundaries (`data-gateway` self-managed; `local-demo` and `192.168.72.66` `dky3-*` untouched at `27c92fca`) and root supervision WIP untouched.

## Where things stand

- **Capstone Git (`dev` = `origin/dev` = `83194d2b` + control alignment PR)**
  - Preserved local supervision WIP in `/Users/sujiangwen/sandbox/SGAI/capstone` (`docs/superpowers/specs/2026-12-02-dispatch-supervision-design.md`, `docs/调度监管智能体/`, `packages/capstone-agent/src/capstone_agent/supervision/`, `packages/capstone-agent/tests/test_supervision_corpus_ingest.py`, plus `AGENTS.md` and `2026-10-07-capstone-core-evolution-discussion.md` edits).
- **Live Local (`local-dev`)**:
  - API (`:8767`) and all 3 workers share image `sha256:3a924c8dc65f9dc24771c16adc2a8ae484417a08c312d511cbd5f2807dbd63d7` (`83194d2b`), `:5174/__capstone-build` returns `83194d2b`.
  - Default runtime remains `open` mode (`CAPSTONE_AUTH_MODE` unset + `CAPSTONE_THREAD_OPEN_ACCESS=true`).

## Next steps

1. To trial multi-user login on a development or staging lane, configure `CAPSTONE_AUTH_MODE=account` (with `CAPSTONE_AUTH_BOOTSTRAP_SECRET` for non-loopback deployments and `CAPSTONE_ALLOWED_ORIGINS` set cleanly) and complete first-run admin bootstrap.
2. When ready to connect enterprise SSO/reverse-proxy authentication, wire `ProxyHeaderIdentityProvider` env configuration (`CAPSTONE_SSO_TRUSTED_PROXY=true`, header names, shared proxy secret).
3. Otherwise select the next delivery package from the canonical worklist (`docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`) or continue dispatch supervision work in the root checkout.
