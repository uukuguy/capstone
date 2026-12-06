# Live Session Checkpoint

> Updated: 2026-12-06 13:15 CST. **Session remains active — not a final handoff.**

## TL;DR

- Synced root `dev` to `origin/dev` (`0e6bda4f`, PRs `#610`–`#614` Enterprise Workbench Waves 1–4 + protocol header alignment), rebuilt `local-dev` (`sha256:bb441e20b968`), and passed headless Chrome acceptance (`1440px`/`1280px`/`390px` zero overflow, ZIP bundle `4,512,252` bytes, `⌘K` palette, TaskPlan, workspace switching).
- Confirmed repository boundary (`data-gateway` is self-managed) and DB schema baseline (legacy `capstone_users` has 358 rows + FK from `capstone_threads.user_id`, so new auth uses `capstone_accounts` + `capstone_account_sessions`).
- Immediate next action: publish the control-state alignment PR into `dev`, then design and implement Workspace Ownership & User Login (`CAPSTONE_AUTH_MODE=open|operator|account`, `LocalPasswordProvider` + reserved `ProxyHeaderIdentityProvider`, private/shared workspaces + `owner`/`editor`/`viewer` RBAC).

## Where things stand

- **Capstone Git (`dev` = `origin/dev` = `0e6bda4f`)**:
  - Preserved local supervision WIP untouched (`docs/superpowers/specs/2026-12-02-dispatch-supervision-design.md`, `docs/调度监管智能体/`, `packages/capstone-agent/src/capstone_agent/supervision/`, `packages/capstone-agent/tests/test_supervision_corpus_ingest.py`, plus `AGENTS.md` and `2026-10-07-capstone-core-evolution-discussion.md` local edits).
- **Live Local (`local-dev`)**:
  - API (`:8767`) and all 3 workers share image `sha256:bb441e20b96860f0f7868838ce052131e5f2b3ea62e3bf10baec57f7c9ad7f8f` (`0e6bda4f`), `:5174` serves `0e6bda4f`.
  - `local-demo` and `192.168.72.66` (`dky3-stable :5173`, `dky3-canary :5175`, `dky3-dev :5176` at `27c92fca`) are untouched.

## Next steps (immediate, action-level)

1. Merge the control-state alignment PR (`VERSION-CONTROL.md`, `INDEX.md`, `CURRENT-STATE.md`, `DECISIONS.md`, `JOURNAL.md`, `RESUME-NEXT-SESSION.md`, `PROJECT-OVERVIEW.html`) into `dev`.
2. Implement Phase 3 (Workspace Ownership & User Login) on `feat/workspace-user-auth-20261206`: design spec -> backend auth (`capstone_accounts`) -> workspace RBAC -> frontend (`AuthGate`, `AccountMenu`, `AdminUsersModal`, upgraded `WorkspaceSwitcher`) -> `canary_compatibility_guard.py` + tests + local `account`-mode acceptance -> PR into `dev`.
