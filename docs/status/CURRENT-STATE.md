# Current State

## Project Snapshot

- Project: Capstone Agent Framework
- Current branch: `dev`
- Theme-level focus: Continuous enterprise work across conversations, Goals and Missions, with on-demand Copilot support, governed data access and grid analysis.
- Project route: managed
- Canonical worklist: `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`
- Active work package: `shared-agent`
- [Autonomous reasoning and execution](../superpowers/specs/2026-12-18-autonomous-reasoning.md) records explicit business judgments and read receipts in the runtime work journal.
- Release baseline: `v1.1.0` accepted on `main` and tagged; `dev` owns active development and project control; cloud and demo stages keep separate sources and data

## Current Architecture

- [研究与交付](../reviews/2026-12-27-research-recovery.md)支持一次响应中的多次只读目录查询。研究图只替换已确认失败且仍属当前版本的执行。封存前检查正文，实时交付和恢复共用同一读取器。网关观测索引只表示本轮实际读取，数值和业务解释另行核查。
- [默认轻量对话](../reviews/2026-12-27-conversation-entry.md)共享一个任务和模型预算。主模型首轮可直接完成，也可请求授权目录。普通工具独立执行。研究概览获准后，Worker 才打开研究通道。交付须匹配当前轮次的已提交回执。UI 取消“仅回答”选项，旧接口和旧草稿仍保留显式禁用工具的约束。
- [指令与网关 P0](../reviews/2026-12-27-p0-verification.md)保留显式经典模式与受限指令的兼容校验。静默先验按需装载，已知实例的回源受进程内互斥和冷却约束。每次续页重验原始建议和终止信号。历史表格复用核对宿主回执与版本。
- [形式化验证](../../tools/harness_verification/README.md)新增 Turn 权限、单步后继、未完成判定、冷却进展和复用条件。Refresh 检查连接重建和乱序探测，EventBuffer 检查容量、取消及确认前缀，Claim 检查双 Worker 的领取、转交、终态原子性和失败恢复。求解适配器只从指定包装载，模型与证据仍归注册的 Authority。源码与部署能力分开确认。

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
- [Offline geography](../superpowers/specs/2026-12-25-grid-geography.md) in `tools/grid_geography/` supplies map resources under ignored `data/grid-twin/geography/`. The [oscillation baseline](../superpowers/specs/2026-12-24-grid-oscillation-report.md) in `tools/grid_oscillation/` owns the simulation and report. A navigation map alone establishes neither electrical coverage nor a validated simulation.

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
- [Repository guide](../../AGENTS.md), [framework architecture](../architecture/capstone-framework.md), [development lifecycle](../architecture/capstone-development-lifecycle.md)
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

Start with the [handoff](RESUME-NEXT-SESSION.md) and check the actual branch, changes and relevant receipts as described in the [index](INDEX.md). The branch above identifies the integration line. A local checkout can be on another branch.
