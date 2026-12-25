# Current State

## Project Snapshot

- 2026-12-25 · [P0-G 地理底图](../superpowers/specs/2026-12-25-grid-geography.md)完成离线构建与检查。全国两档各 154 个分块，首批八个省级入口。工具位于 `tools/grid_geography/`，数据在忽略目录 `data/grid-twin/geography/`。尚未加载全国业务网架或接入产品。

- 2026-12-25 · [电网振荡传播推演](../superpowers/specs/2026-12-24-grid-oscillation-report.md)为电网算例扩展方向；P0 离线基准（Lean 4 / TLA+ 门禁、线性化摇摆求解、静态布局与零外联 HTML/UTF-8 ZIP 打包回读）位于 `tools/grid_oscillation/`，尚未接入产品入口或部署。

- Project: Capstone Agent Framework
- Current branch: `dev`
- Theme-level focus: Continuous enterprise work across conversations, Goals and Missions, with on-demand Copilot support, governed data access and grid analysis.
- Project route: managed
- Canonical worklist: `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`
- Active work package: `shared-agent` — [autonomous reasoning and execution](../superpowers/specs/2026-12-18-autonomous-reasoning.md). The work journal owns explicit business judgments and read receipts. See the [canonical worklist](../superpowers/plans/2026-10-16-enterprise-unified-execution.md).
- Release baseline: `v1.1.0` accepted on `main` and tagged; `dev` owns active development and project control; cloud and demo stages keep separate sources and data

## Current Architecture

### Ownership Layers
- Ownership follows `Application -> Domain Pack -> Kernel -> registered Authority`.
- Applications select bindings, providers, public UI/CLI contracts, and compatibility projections.
- Domain Packs own semantic tools, contracts, policy, guides, execution, projection, and domain state (`pandapower-domain-pack`, `pypsa-*-domain-pack`, `inventory-domain-pack`, `enterprise-research-domain-pack`).
- The Kernel (`capability-agent-kernel`) owns neutral composition, bounded context, turns, trajectory, artifacts, replay, and neutral rolling execution queues.
- Its [work runtime](../reviews/2026-12-18-work-runtime.md) persists versioned judgments, read dependencies, model decision requests and replayable events. The host schedules admitted actions, waits for relevant receipts and checks authorization before sending a model request. Independent reads may continue during a local decision.
- The [native executor](../reviews/2026-12-18-work-harness.md) uses this path for eligible aligned instructions when explicitly enabled. A selected history carries work identity under current grants. It does not grant access to a previous workspace. Applications control source access, visible progress, delivery and confirmation.
- Registered Authorities (`grid-simulator`, `pypsa-model-authority`, `inventory-reference-service`) own model access, deterministic facts, revisions, results, and evidence. `pandapower-application` replaces the retired `grid-agent` distribution and CLI.

### Execution Paths and Control
- Supported execution paths are ordinary instructions, session Goals, and Missions; the separate research selector and rollout are retired while historical records remain readable.
- `capstone-control` owns durable Goal/Mission coordination, PostgreSQL connection pooling, operation receipts, event watermarks, mission origin indexing, and bounded organizer review intents. `Goal.revision` is CAS state; `objective_revision` binds delegated semantics; task verification and explicit user acceptance stay separate.
- `capstone-agent` owns originating conversations, delegated execution, version-scoped resource grants, continuous task-state revisions, instruction compaction/takeover, and cross-session continuation references.
- Native delivery and workflow recovery use PostgreSQL worker-exit records and original executor receipts; recovered planned Goal steps and bound Mission origins resume under their original Work revision, Attempt, and Control binding.
- Shared-store multi-instance deployments isolate execution via `execution_lane` and `owner_node_id` across API, native hosted workers (`native_hosted_worker.py`), and `capstone-control`, enabling dual-lane canary/stable topologies over one PostgreSQL and object-storage plane.
- Thread protocol version and Work content mode are distinct: a v2 Thread can hold task-style history, continuous conversation, or both without mutating history on read.

### Workspace UI, Auth, Navigation, and Diagnostics
- The [SGAI workspace](../design/sgai-family-ui-design-guide.md) shares a conversation and composer across task, resource and grid views. The browser title is `智能体工作台`. The legacy grid entry uses `电网分析 · 智能体工作台`.
- The workspace shell scopes Copilot scenes to the user, workspace and main conversation. Task and grid views publish bounded context and available actions. The host validates proposals and requests confirmation before applying them.
- [Copilot](../RUNBOOK.md#嵌入式副驾和重复取数) opens on demand. The first message creates a separate conversation. Dismissal preserves the draft and execution subscription. Clear resets the interaction. Users submit formal tasks in the main conversation.
- `CAPSTONE_AUTH_MODE` selects `open`, `operator` or `account`. In account mode, the backend checks workspace membership and enforces owner, editor and viewer permissions. Optional seamless login requires an enabled account and an explicit workspace role.
- The App reads build identity from `/__capstone-build` in local development and `/api/v1/deployment-version` in hosted environments. The [deployment register](VERSION-CONTROL.md) tracks deployed revisions and access modes.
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
- `local-dev` (`:5174`) serves development and tracks exact clean backend source revisions with cached backend resource image layers; `local-demo` follows its accepted demo source; intranet deployments use shared-store plus isolated dual-lane canary/stable Compose templates (`deploy/intranet/`, `deploy/intranet/incremental_build.py`, `deploy/canary_compatibility_guard.py`); cloud stages stay isolated.
- `JOURNAL.md` records append-only events; `RESUME-NEXT-SESSION.md` holds active-session intent, runtime identities, and next actions. Pre-grid-source transcripts are preserved in [the archived source](_archive/2026-10-26-pre-grid-source-state.txt).

## Open Problems (theme-level)

- Independent distribution of the embedded Copilot and end-to-end UI acceptance in `account` mode.
- Validation of operating electrical models from raw topology, including equipment state, parameters, scenario, mapping and network boundaries.
- End-to-end live verification coverage for real gateway data retrieval, interruption, continuation, and refresh recovery beyond unit checks and synthetic benchmarks.
- The [open-task evaluation](../reviews/2026-12-18-work-validation.md) still has gaps in source coverage and dependable plan selection. Default activation and broader collaboration remain separate decisions.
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
- [App](../../packages/capstone-app/src/App.tsx) and [workspace shell](../../packages/capstone-app/src/WorkspaceNavigationFrame.tsx) own entry selection, navigation and Copilot scope.
- [Workspace Copilot](../../packages/capstone-app/src/WorkspaceCopilot.tsx), [scene registration](../../packages/capstone-app/src/copilot/scenes.tsx) and [public exports](../../packages/capstone-app/src/copilot/index.ts) connect host views to the optional client.
- `ThreadWorkAdapter.tsx`, `AuthGate.tsx`, `WorkspaceSwitcher.tsx`, `GatewayMap.tsx` and `GridSourceWorkspace.tsx` cover conversation state, access, workspace selection, data discovery and grid views.
- `packages/pandapower-application/`, `packages/pandapower-domain-pack/`, `packages/pypsa-*-domain-pack/`, `packages/grid-simulator/`, `packages/pypsa-model-authority/`: professional applications, Domain Packs, and registered Authorities

## Resume Instructions

1. Read `docs/status/CURRENT-STATE.md` for architecture, theme focus, and open problems.
2. Read `docs/status/RESUME-NEXT-SESSION.md` for active-session intent and immediate next action.
3. Run `git status --short` and `git log --oneline -5`.
4. Read `AGENTS.md` (and `CLAUDE.md` symlink) and `docs/status/INDEX.md` as needed.
