# Current State

## Project Snapshot

- Project: Capstone Agent Framework
- Current branch: `dev`
- Theme-level focus: Continuous task context, three-tier execution (ordinary instructions, Goals, Missions), streamed enterprise resources, bounded diagnosis, governed gateway data access, and large grid views
- Project route: managed
- Canonical worklist: `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`
- Active work package: none (review remediation round closed; select next item from the canonical worklist)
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
- Thread protocol version and Work content mode are distinct: a v2 Thread can hold task-style history, continuous conversation, or both without mutating history on read.

### Workspace UI, Navigation, and Diagnostics
- `capstone-app` keeps one shared conversation and composer, application-owned workspace route navigation, durable PostgreSQL workspace pins, lazy legacy routes, and request/context inspection drilldowns.
- Independent debug investigations provide read-only evidence references and explicit source synchronization without mutating production execution state.
- Optional thin-context execution and trusted Harness rule replay/review are available as governed backend configurations (thin context defaults off).

### Resources, Streaming Delivery, and Isolation
- Native Pi runs general tasks in isolated workspaces; general observations never become Authority evidence implicitly.
- Enterprise resource storage uses short Thread transactions, rebuildable PostgreSQL projections, chunked staging and part enumeration, upload verification, bounded range reads, streamed native artifact publication, and immutable thread-material and historical-product references.
- Continuing instructions pass frozen resource identities instead of copying prior products into new sandboxes; explicit reference reads enforce ownership, version, digest, and byte budgets.
- Native Thread workers use bounded process-local attempt slots over PostgreSQL leases; waiting unleased tasks cancel immediately while running cancellations preserve cleanup, fencing, and verified sibling files.

### Gateway Data Access, Tool Composition, and Grid Views
- Gateway discovery uses metadata summaries, on-demand exact schemas, catalog-admitted event provenance, paginated batch exports, host-call-bound response-loss projections, workspace/instance-partitioned discovery maps with real catalog/metric-series extraction, global session-switch view continuity, zoom-preserving anchored node focus, bounded multi-receipt provenance history with owning session jump and persistent right-drawer handoff, unit-grouped navigable metrics, non-sending prompt drafts (`对象+指标`/path/basket), additive focus history/trail, multi-lens (`catalog`/`topology`/`session`/`ego`) and shortest-path discovery, schema-driven `source_refs` slice-view & single-exact-match ingestion, and bulk-candidate boundaries (`PR #575`, `PR #582`, `PR #584`, `PR #586`, `PR #588`, `PR #589`, `PR #591`), and runtime-consumed verified slice-view coverage with auto-catalog refresh and BM25F tool discovery (`PR #577`).
- Hosted gateway, grid-source, and network-policy routes enforce explicit workspace and backend authorization boundaries; browsers receive bounded projections and never receive provider or gateway credentials.
- Tool composition supports independent requests and bounded dependent cursor chains (`tools.map`) with shared application leaf scheduling and separate process-local relay and source-adapter budgets. Published read-only calls may overlap; unknown or mutating calls run exclusively.
- Grid source views retain raw equipment identity, source relationships, selection rules, snapshots, and gaps via worker indexing and WebGL; calculation views require exact registered model context and admitted layers.

### Development and Recovery
- `dev` owns active worklists and project control; `main` holds release snapshots; `VERSION-CONTROL.md` owns branch and deployment identities.
- `local-dev` serves development and tracks exact clean backend source revisions with cached backend resource image layers; `local-demo` follows its accepted demo source; cloud stages stay isolated.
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
- `packages/capstone-agent/src/capstone_agent/thread_service.py`, `thread_work.py`, `thread_worker_capacity.py`: persistent Thread/Work state, claims, fencing, and slot dispatch
- `packages/capstone-agent/src/capstone_agent/general_pi_server.py`, `delegated_runtime.py`, `stream_progress.py`: isolated Pi execution, source admission, and bounded progress coalescing
- `packages/capstone-agent/src/capstone_agent/native_resource_staging.py`, `native_resource_references.py`, `resource_range_reads.py`, `thread_materials.py`: streamed staging, range reads, and immutable material/product references
- `packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py`, `data_gateway_views.py`, `gateway_diagnostics.py`, `grid_source_topology.py`, `grid_source_http.py`: gateway adapters, returned-action bindings, diagnostics, and protected grid-source projections
- `packages/capstone-agent/src/capstone_agent/debug_investigations.py`, `debug_sources.py`: read-only debug investigations and source synchronization
- `packages/capstone-control/src/capstone_control/service.py`, `store.py`, `mission.py`, `reconcile.py`: durable Goal/Mission control, PostgreSQL pool, receipts, and reconciliation
- `packages/capability-agent-kernel/src/capability_agent/runtime/execution_queue.py`, `packages/capstone-agent/src/capstone_agent/tool_execution_receipt.py`, `packages/capstone-app/src/toolExecutionReceipt.ts`: neutral rolling queues and owner-clock concurrency receipts
- `packages/capstone-app/src/ThreadWorkAdapter.tsx`, `threadProjectionStore.ts`, `threadViewRouting.ts`, `GridSourceWorkspace.tsx`, `networkScene.worker.ts`, `networkSceneIndex.ts`: workspace conversation state, routing, and WebGL grid views
- `packages/pandapower-application/`, `packages/pandapower-domain-pack/`, `packages/pypsa-*-domain-pack/`, `packages/grid-simulator/`, `packages/pypsa-model-authority/`: professional applications, Domain Packs, and registered Authorities

## Resume Instructions

1. Read `docs/status/CURRENT-STATE.md` for architecture, theme focus, and open problems.
2. Read `docs/status/RESUME-NEXT-SESSION.md` for active-session intent and immediate next action.
3. Run `git status --short` and `git log --oneline -5`.
4. Read `AGENTS.md` (and `CLAUDE.md` symlink) and `docs/status/INDEX.md` as needed.
