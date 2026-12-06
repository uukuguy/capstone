# Live Session Checkpoint

> Updated: 2026-12-06 15:54 CST.

## TL;DR

- Merged [PR #620](https://github.com/uukuguy/capstone/pull/620) -> `dev` `dc372e6a` (`macOS shared-workspace-lanes` CI 4m10s), adding per-deployment `CAPSTONE_AUTH_SESSION_COOKIE_NAME` cookie isolation, current-user identity + "切换账号" button on 403 workspace-forbidden screens, and active-workspace `default_workspace` persistence across logout and re-login (building on [PR #618](https://github.com/uukuguy/capstone/pull/618) `5bbeb4cc`).
- Upgraded and verified **all four active environments** at `dc372e6a` with `CAPSTONE_AUTH_MODE=account`:
  - `local-dev` (`:8767` / `:5174`, image `d2c4fec7eae6`, 12 empty workspaces deleted, 9 eval workspaces archived, `enterprise` active with 815 threads): verified switching `personal-admin -> enterprise`, logging out, logging back in restores `enterprise`.
  - `192.168.72.66` `dky3-dev` (`:5176`, `capstone_session_dky3_dev`), `dky3-canary` (`:5175`, `capstone_session_dky3_store`), and `dky3-stable` (`:5173`, `capstone_session_dky3_store`) (backend & App `dc372e6a`, General Pi `27c92fca`): shared-browser Chrome E2E verified zero cross-port session overwrite between `:5176` (`admin`) and `:5175`/`:5173` (`ndcc-auto` / `国调自动化处` via `/?workspace=空间-f5643e66`), 403 identity + instant account switch, and logout/re-login workspace persistence.
- Preserved repository boundaries (`data-gateway` self-managed; `local-demo` untouched) and root supervision WIP untouched.

## Where things stand

- **Capstone Git (`dev` = `origin/dev` = `dc372e6a` + docs alignment PR)**
  - Preserved local supervision WIP in `/Users/sujiangwen/sandbox/SGAI/capstone` (`docs/superpowers/specs/2026-12-02-dispatch-supervision-design.md`, `docs/调度监管智能体/`, `packages/capstone-agent/src/capstone_agent/supervision/`, `packages/capstone-agent/tests/test_supervision_corpus_ingest.py`, plus `AGENTS.md` and `2026-10-07-capstone-core-evolution-discussion.md` edits).
- **Live Environments (`CAPSTONE_AUTH_MODE=account` everywhere, revision `dc372e6a`)**:
  - `local-dev` (`http://127.0.0.1:5174/`): `dc372e6a`, `enterprise` + `personal-admin`.
  - `dky3-dev` (`http://192.168.72.66:5176/`, cookie `capstone_session_dky3_dev`): `dc372e6a`, `enterprise` + `空间-f5643e66` + personal workspaces (`admin`, `ndcc-auto` seamless).
  - `dky3-canary` (`http://192.168.72.66:5175/`) & `dky3-stable` (`http://192.168.72.66:5173/`, cookie `capstone_session_dky3_store`): `dc372e6a` over shared `dky3-store`, `enterprise` + `空间-f5643e66` + personal workspaces (`admin`, `ndcc-auto` seamless).

## Next steps

1. When ready to connect intranet SSO/reverse-proxy authentication, wire `ProxyHeaderIdentityProvider` env configuration (`CAPSTONE_SSO_TRUSTED_PROXY=true`, header names, shared proxy secret).
2. Otherwise select the next delivery package from the canonical worklist (`docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`) or continue dispatch supervision work in the root checkout.
