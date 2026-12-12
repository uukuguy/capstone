# Current State

## Project Snapshot

工作台[统一副驾](../RUNBOOK.md#嵌入式副驾和重复取数)由工作空间外壳管理。任务与电网模块使用[公开场景接口](../../packages/capstone-app/src/copilot/scenes.tsx)注册。副驾会话单独执行，正式任务由主会话提交。

- Project: Capstone Agent Framework
- Current branch: `dev`
- Theme-level focus: Continuous task context, three-tier execution (ordinary instructions, Goals, Missions), streamed enterprise resources, bounded diagnosis, governed gateway data access, and large grid views
- Project route: managed
- Canonical worklist: `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`
- Active work package: None. The workspace hosts an on-demand copilot with an optional brief review example. Independent distribution remains open.
- Release baseline: `v1.1.0` accepted on `main` and tagged; `dev` owns active development and project control; cloud and demo stages keep separate sources and data

## Current Architecture

### Ownership Layers
- Ownership follows `Application -> Domain Pack -> Kernel -> registered Authority`.
- Applications select bindings, providers, public UI/CLI contracts, and compatibility projections.
- Domain Packs own semantic tools, contracts, policy, guides, execution, projection, and domain state (`pandapower-domain-pack`, `pypsa-*-domain-pack`, `inventory-domain-pack`, `enterprise-research-domain-pack`).
- The Kernel (`capability-agent-kernel`) owns neutral composition, bounded context, turns, trajectory, artifacts, replay, and neutral rolling execution queues.
- Registered Authorities (`grid-simulator`, `pypsa-model-authority`, `inventory-reference-service`) own model access, deterministic facts, revisions, results, and evidence. `pandapower-application` replaces the retired `grid-agent` distribution and CLI.

### Execution Paths and Control
- Supported execution paths are ordinary instructions, session Goals, and Missions; the separate research selector and rollout are retired while historical records remain readable.
- `capstone-control` owns durable Goal/Mission coordination, PostgreSQL connection pooling, operation receipts, event watermarks, mission origin indexing, and bounded organizer review intents. `Goal.revision` is CAS state; `objective_revision` binds delegated semantics; task verification and explicit user acceptance stay separate.
- `capstone-agent` owns originating conversations, delegated execution, version-scoped resource grants, continuous task-state revisions, instruction compaction/takeover, and cross-session continuation references.
- Native delivery and workflow recovery use PostgreSQL worker-exit records and original executor receipts; recovered planned Goal steps and bound Mission origins resume under their original Work revision, Attempt, and Control binding.
- Shared-store multi-instance deployments isolate execution via `execution_lane` and `owner_node_id` across API, native hosted workers (`native_hosted_worker.py`), and `capstone-control`, enabling dual-lane canary/stable topologies over one PostgreSQL and object-storage plane.
- Thread protocol version and Work content mode are distinct: a v2 Thread can hold task-style history, continuous conversation, or both without mutating history on read.

### Workspace UI, Auth, Navigation, and Diagnostics
- `capstone-app` keeps one shared conversation and composer, Editorial Warm Paper right-hand workbenches (`WorkbenchShell`, `WorkbenchInspectorDrawer`, `WorkspaceLayoutPresets` for 3-column/split/wide-right/fullscreen, refactored `ThreadProductsWorkspace` with multi-select ZIP bundling, dual-lens `ContextWorkbench`, `TaskPlanWorkbench` + 3-layer composer, `WorkspaceQuickPalette` `⌘K`, `GridInspectorDrawer`, and `WorkspaceStatusBanner`), application-owned workspace route navigation, managed multi-workspace switching (`WorkspaceSwitcher.tsx`), durable PostgreSQL workspace pins, deployment-revision header status (`/__capstone-build` in Vite dev, `/api/v1/deployment-version` in hosted lanes), lazy legacy routes, and request/context inspection drilldowns.
- Multi-user authentication and workspace RBAC (`CAPSTONE_AUTH_MODE=open|operator|account`) run behind `IdentityProvider` (`LocalPasswordProvider` with scrypt, configurable `CAPSTONE_AUTH_SESSION_COOKIE_NAME`, HttpOnly SameSite=Lax SHA-256 session cookies, and CSRF headers; `ProxyHeaderIdentityProvider` reserved for intranet SSO), opt-in pre-provisioned bookmark workspace seamless login (`CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON` -> `POST /api/v1/auth/seamless`, verifying enabled account + explicit workspace RBAC role before issuing a session cookie), additive PostgreSQL tables (`capstone_accounts`, `capstone_account_sessions`, `capstone_workspace_members`), role-gated personal/shared workspace access (`owner`/`editor`/`viewer`), `AuthGate.tsx`, `AccountMenu.tsx`, `AdminUsersModal.tsx`, member management and active-workspace preference sync in `WorkspaceSwitcher.tsx`, 403 identity + default-workspace / switch-account recovery, and read-only `viewer` enforcement. See [the deployment register](VERSION-CONTROL.md) for active revisions and access modes.
- Independent debug investigations provide read-only evidence references and explicit source synchronization without mutating production execution state.
- Optional thin-context execution and trusted Harness rule replay/review are available as governed backend configurations (thin context defaults off).

### Resources, Streaming Delivery, and Isolation
- Native Pi runs general tasks in isolated workspaces; general observations never become Authority evidence implicitly.
- Enterprise resource storage uses short Thread transactions, rebuildable PostgreSQL projections, chunked staging and part enumeration, upload verification, bounded range reads, streamed native artifact publication, and immutable thread-material and historical-product references.
- Continuing instructions pass frozen resource identities instead of copying prior products into new sandboxes; explicit reference reads enforce ownership, version, digest, and byte budgets.
- Native Thread workers use bounded process-local attempt slots over PostgreSQL leases; waiting unleased tasks cancel immediately while running cancellations preserve cleanup, fencing, and verified sibling files.

### Gateway Data Access, Tool Composition, and Grid Views

- The [reviewed retrieval adapter](../guides/reviewed-retrieval.md) re-reads selected calls for an authorized Attempt. Its host application supplies approval and current grants. Scope and snapshot changes invalidate reuse. Versioned Thread resources support deterministic claim checks and change reports. Unknown coverage cannot certify a table.
- Gateway discovery uses metadata summaries, on-demand exact schemas, catalog-admitted event provenance, paginated batch exports, host-call-bound response-loss projections, and runtime-consumed verified slice-view coverage with auto-catalog refresh and BM25F tool discovery.
- Shared gateway state lives in PostgreSQL: `gateway_registry_pg.py` manages global default connections and first-access per-thread gateway locking (`thread_gateway.py`), while `gateway_map_pg.py` stores workspace/connection/instance-partitioned discovery maps across execution lanes.
- The Data Map (`gateway_discovery_map.py`, `GatewayMap.tsx`) consumes provider-agnostic `gateway-directory-facts/1` (`provenance.directory_facts`) and on-open `gateway://directory-facts/v1` MCP resource bootstrap (preserving `epri-catalog` and `run_slice_view` `source_refs` compatibility), with multi-lens (`catalog`/`topology`/`session`/`ego`), shortest-path discovery, unit-grouped metrics, multi-receipt provenance, and bounded candidate sampling.
- Hosted gateway, grid-source, and network-policy routes enforce explicit workspace and backend authorization boundaries; browsers receive bounded projections and never receive provider or gateway credentials.
- External domain-neutral platform interfaces (`capstone-agent` + `packages/capstone-app/src/copilot/`) expose: model-free external Domain Pack wake/catalog grants (`requires_model=false`, `allowed_families`), zero-copy workspace domain-file/material channels, fail-closed `general-pi` readonly gateway control endpoints (`invoke-readonly` with `ReadonlyArtifactStore` spillover, `inspect-tools`, `run-retrieval-plan`, `profile-readonly`), host-verified `/gateway-calls` trace export, advisory `app_context` (`capstone-app-context/1`), canvas action proposals (`capstone-action-proposal/1`), external `/api/v1/gateway-knowledge/*` recall routes, and the embeddable React/TS Copilot SDK as an optional integration reference. The [application handoff](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md) separates the provider contract from independent business interfaces, workflows and acceptance.
- Tool composition supports independent requests and bounded dependent cursor chains (`tools.map`) with shared application leaf scheduling and separate process-local relay and source-adapter budgets. Published read-only calls may overlap; unknown or mutating calls run exclusively.
- Grid source views retain raw equipment identity, source relationships, selection rules, snapshots, and gaps via worker indexing and WebGL; calculation views require exact registered model context and admitted layers.

### Development and Recovery
- `dev` owns active worklists and project control; `main` holds release snapshots; `VERSION-CONTROL.md` owns branch and deployment identities.
- `local-dev` (`:5174`) serves development and tracks exact clean backend source revisions with cached backend resource image layers; `local-demo` follows its accepted demo source; intranet deployments use shared-store plus isolated dual-lane canary/stable Compose templates (`deploy/intranet/`, `deploy/canary_compatibility_guard.py`); cloud stages stay isolated.
- `JOURNAL.md` records append-only events; `RESUME-NEXT-SESSION.md` holds active-session intent, runtime identities, and next actions. Pre-grid-source transcripts are preserved in [the archived source](_archive/2026-10-26-pre-grid-source-state.txt).

## Open Problems (theme-level)

- Authority validation gap between raw source topology readiness and valid operating electrical models (state, parameters, scenario, mapping, boundaries, and reduction).
- End-to-end live verification coverage for real gateway data retrieval, interruption, continuation, and refresh recovery beyond unit checks and synthetic benchmarks.
- Full GB-scale enterprise resource storage, processing, and model-context budget gates under the accepted enterprise design.
- Secondary core-evolution architecture backlog, kept separate from active delivery order.

## Key Files

### Governance and Architecture
- [Repository contract](../../AGENTS.md), [framework architecture](../architecture/capstone-framework.md), [development lifecycle](../architecture/capstone-development-lifecycle.md)
- [Enterprise design](../superpowers/specs/2026-10-15-enterprise-design-final.md), [UI contract](../superpowers/specs/2026-10-15-enterprise-task-ui-design.md), [continuous task context](../superpowers/specs/2026-11-21-continuous-task-context-design.md), [grid view contract](../superpowers/specs/2026-10-25-grid-topology-view-requirements.md)
- [Canonical worklist](../superpowers/plans/2026-10-16-enterprise-unified-execution.md), [evolution notebook](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)

### State and Handoff
- [INDEX.md](INDEX.md) — `docs/status/` catalog
- [CURRENT-STATE.md](CURRENT-STATE.md) — this structural snapshot
- [RESUME-NEXT-SESSION.md](RESUME-NEXT-SESSION.md) — session handoff baton
- [JOURNAL.md](JOURNAL.md) — append-only event log
- [VERSION-CONTROL.md](VERSION-CONTROL.md), [DECISIONS.md](DECISIONS.md), [KNOWN-ISSUES.md](KNOWN-ISSUES.md)

### Implementation Entry Points
- `packages/capstone-agent/src/capstone_agent/thread_service.py`, `thread_work.py`, `thread_worker_capacity.py`, `native_hosted_worker.py`, `workspace_registry.py`, `workspace_http.py`, `user_auth_store.py`, `auth_providers.py`, `user_auth_http.py`: persistent Thread/Work state, lane claims, fencing, slot dispatch, user authentication, session store, and managed workspace RBAC
- `packages/capstone-app/src/ThreadWorkAdapter.tsx`, `WorkbenchShell.tsx`, `WorkspaceLayoutPresets.tsx`, `ThreadProductsWorkspace.tsx`, `ContextWorkbench.tsx`, `TaskPlanWorkbench.tsx`, `WorkspaceQuickPalette.tsx`, `GatewayMap.tsx`, `WorkspaceSwitcher.tsx`, `AuthGate.tsx`, `AccountMenu.tsx`, `AdminUsersModal.tsx`, `AppHeader.tsx`, `threadProjectionStore.ts`, `threadViewRouting.ts`, `GridSourceWorkspace.tsx`, `networkScene.worker.ts`, `networkSceneIndex.ts`: workspace conversation state, unified warm-paper workbenches, auth gate and account controls, quick palette, Data Map, workspace switching and member management, build status, routing, and WebGL grid views
- `packages/pandapower-application/`, `packages/pandapower-domain-pack/`, `packages/pypsa-*-domain-pack/`, `packages/grid-simulator/`, `packages/pypsa-model-authority/`: professional applications, Domain Packs, and registered Authorities

## Resume Instructions

1. Read `docs/status/CURRENT-STATE.md` for architecture, theme focus, and open problems.
2. Read `docs/status/RESUME-NEXT-SESSION.md` for active-session intent and immediate next action.
3. Run `git status --short` and `git log --oneline -5`.
4. Read `AGENTS.md` (and `CLAUDE.md` symlink) and `docs/status/INDEX.md` as needed.
