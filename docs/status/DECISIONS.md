# Architectural Decisions

## 2026-12-27 研究恢复与正文提交

- [目录与研究状态机](../reviews/2026-12-27-research-recovery.md)分开处理模型选择与宿主许可。并行目录请求必须整批有效。主模型可在同次请求说明独立核查意图，读取概览获准后才开启研究。发布的候选只帮助选择。每次读取仍核对当前实例和授权。
- 经确认失败的委派执行可由精确动作标识申请新修订。原失败保留在历史中，兄弟结果保留，过期、未决或结局未知的回执不能触发重试。成功交付须重新验证当前依赖、来源、覆盖和结果归属。
- 研究图提交前由宿主核验唯一正文。正文格式修正沿用已核实结果，不能重新派发业务。封存后只读恢复，已保存文件、已应用指令和未完成项独立保留。读取器和 UI 共同阻止缺失正文被旧摘要或视图替代。证明范围见[交付验证](../../tools/harness_verification/README.md)。

## 2026-12-27 普通对话按需打开工具与研究

- [入口设计与实测](../reviews/2026-12-27-conversation-entry.md)取代 #865 的手动模式选择。保留 `aligned` 传输兼容，用户直接发送。主模型同一次生成可交付正文或结构化申请目录。宿主不扫描题目关键词，不解析正文中的工具指令，不为路由或标题另开模型请求。
- 目录检索只提供候选。工具仍需通过原有授权。研究只能由获准的概览读取启动，须核对活跃任务、未撤销授权和首次启动。子任务共享请求额度，图交付核对本轮已提交的完成调用。取消、失败与不完整响应不能触发重放。
- 附件、显式执行任务与对齐回复沿用原契约。旧客户端和草稿的 `answer_only` 禁令继续生效。保留排障用经典模式。

## 2026-12-27 本轮授权、实例导航与证据复用

- 文本省略模式沿用默认对齐，显式 `standard` 保持经典。“仅回答”是本轮受限能力。遇到不兼容的引用、技能、授权或工作状态时拒绝请求。输入、重试、执行器与 SDK 不能把它扩大为工具任务。完成时也不派发模型生成标题的后台请求。常规对齐允许首轮直接交付，避免在模型前增加串行意图判断。
- 发布方核对业务口径和有效动作。宿主校验身份、权限、实际观测、续页唯一性与不确定结果。缺测、待选、受阻和损坏回执不能变成已完成。实例先验仅用于导航。两个进程的限流范围分开，不假定具有全局租约。
- 自动沿用历史文件须有本轮送达回执及同一摘要。显式引用须唯一对应已完成主表。读取事件或模型自述不证明文件已交付。专业适配器调用注册 Authority，并核对原件、计算和结果的证据关系。详见[P0 设计及验收](../reviews/2026-12-27-p0-verification.md)。
- 注册表以同一组待完成任务报告检查状态和受理再次刷新。旧回调无法认领新登记，前台权威结果优先。工作区默认配置不等同于会话已经绑定。
- 断面联动只接纳时刻完全相同、唯一合格的候选。数值显示的精度不能反向改变关联条件。是否可声明越限还需独立的额定值验证。
- 实例知识分开核对工具发布版本和业务目录版本。自动召回还须匹配来源和结构。失效经验可在页面手工复核。元数据存在冲突时不得回退到无来源的旧记录。
- 事件缓冲器按实际 JSON 字节计费，只接受连续前缀的确认，关闭后禁止追加。连接刷新用登记对象和探测票据识别过期回调。`check-release` 接入 [Lean、TLC 和运行时对照](../../tools/harness_verification/README.md)，Lean 编译器和 TLC 不进入业务镜像。
- 每次领取先核对冻结模型、当前模型和目标身份，再一次性提交启动事件、租约和运行态。SQL 空值和损坏的 JSON 必须区分。转交清除旧执行权，迟到回写不得生效。终态与后继指令一起提交。常驻模型快照冲突在任何回收前拒绝，身份不依赖缓存是否命中。
- 通用 Pi 在首个任务前必须安装完整的内核出站规则。启动时仅在 `reject` 规则被内核明确拒绝的情况下尝试等范围的 `drop`。不跳过网络隔离，切换失败不得发布新状态。
- 内部控制请求按已登记服务地址直连，拒绝代理转发和重定向。外部模型和业务来源不共用这条内部策略。后台及 Worker 的容器必须回收已退出的孤儿进程。

## 2026-12-22 — Preserve useful progress with traceable results and available next actions

- Capstone supports decisions over enterprise data. Users can act on checked
  results while a question remains open. The user judges when the result is
  sufficient. A run ending does not settle that question.
- The state machine owns progression and authorization. The verification
  layer checks that selected results retain their source and public content.
  For pending work, each selected item needs a next action supported by its
  state. An action proposal has no execution authority.
- The first adapter covers versioned time-series reports. The App also gates
  progress entries by attempt and public visibility. An internal diagnostic
  count cannot stand in for a list of outstanding business tasks.
  See the [executable example](../../tools/harness_verification/HANDOFF.md).

## 2026-12-22 — Check recurring execution failures against a formal specification first

- The state machine selects the next step. The verification layer constrains
  permitted transitions. For each recurring failure, capture a counterexample
  and identify the facts that a program can decide. Specify the safety or
  progress property before selecting a repair.
- For a finite decision, prefer a table derived from a proved specification.
  For ordering, concurrency and recovery, check the state model and replay
  real event sequences. Include a failing mutation, online enforcement and
  an end-to-end check of the user's task.
- Record assumptions and remaining semantic questions. A valid partial
  delivery does not prove that the original task succeeded. See the
  [verification pipeline](../../tools/harness_verification/README.md) and
  [execution contract](../superpowers/specs/2026-12-21-harness-task-contract.md).

## 2026-09-22 — Capstone Domain Packs integrate business APIs/frameworks rather than replacing agent orchestrators

- **Decision:** Capstone Domain Packs encapsulate existing business APIs, domain frameworks (such as pandapower/PyPSA), and authority rules—comparable to Semantic Kernel Plugins, SAP CAP `@cap-js/mcp`, and Composio/Arcade—rather than competing as a generic agent orchestrator or workflow engine.
- **Rationale:** Generic orchestration frameworks (such as Pydantic AI `Capability` or LangGraph) serve only as internal-mechanism references, while AiiDA informs provenance modeling; domain semantics and authority guarantees stay owned by Domain Packs and registered Authorities.
- **Evidence:** `docs/status/_archive/2026-12/2026-09-22-capstone-opensource-research.txt`.

## 2026-12-06 — Workspace Ownership, User Authentication, and Repository Ownership Boundary

- **Decision (Auth & Provider Boundary):** Support `CAPSTONE_AUTH_MODE=open|operator|account` (defaulting to existing `open`/`operator` compatibility). In `account` mode, authenticate via local username/password (`hashlib.scrypt` + `HttpOnly; SameSite=Lax` session cookies storing SHA-256 token hashes in PostgreSQL `capstone_accounts` / `capstone_account_sessions`) behind an `IdentityProvider` abstraction (`LocalPasswordProvider` implemented, `ProxyHeaderIdentityProvider` reserved for intranet SSO). Because legacy `capstone_users(user_id, created_at)` already exists with `capstone_threads.user_id` FK references, new account auth uses `capstone_accounts` and `capstone_account_sessions` rather than altering `capstone_users`.
- **Decision (Workspace Visibility & RBAC):** Support auto-provisioned personal private workspaces (`visibility='private'`, `is_personal=true`) plus team shared workspaces (`visibility='shared'`) with member roles (`owner`, `editor`, `viewer`) in `capstone_workspace_members`. Legacy unowned `shared` workspaces grant `editor` to authenticated members and `owner` to admins until claimed. All SQL additions are strictly additive (`deploy/canary_compatibility_guard.py` compliant).
- **Decision (Repository Boundary):** `data-gateway` is self-managed in its own repository; Capstone tracks only Capstone code, contracts, and deployments.

## 2026-12-05 — Provider-agnostic Data Map contract (`gateway-directory-facts/1`)

- **Decision:** data providers emit canonical `object_types`, declared `relations`, `objects`, and `metrics` through `provenance.directory_facts` (`gateway-directory-facts/1`) and expose zero-source-call baseline directory schemas via MCP resource `gateway://directory-facts/v1`. Capstone consumes that contract neutrally (`gateway_discovery_map.py`) and bootstraps baseline types on map open (`grid_source_http.py`, `general_pi_server.py`) while keeping `epri-catalog` and `run_slice_view` `source_refs` compatibility. First-page model/result queries emit a bounded candidate sample (`<= 25` rows) while `page_index > 1` is ignored.
- **Rejected:** provider-specific national-bus dialect parsing inside `capstone-agent` (PR `#605`, replaced by PRs `#607`–`#608`) and coupling trial gateways (`三区试用` `18007`) to Dameng DB / `epri-catalog`.
- **Boundary:** provider-owned directory projection never mutates `Result.data`; Capstone enforces the `<= 25` candidate list cap and never reads provider credentials in the browser.

## 2026-12-05 — Shared-store multi-workspace and dual-lane execution isolation

- **Decision:** multi-instance deployments share PostgreSQL and private object storage while isolating execution via `execution_lane` and `owner_node_id` across API, native hosted workers (`native_hosted_worker.py`), and `capstone-control`. Managed workspaces (`workspace_registry.py`), gateway registry with global default and first-access per-thread lock (`gateway_registry_pg.py`, `thread_gateway.py`), and gateway discovery maps (`gateway_map_pg.py`) persist in PostgreSQL rather than container-local SQLite.
- **Boundary:** every worker claiming attempts on a named lane must pass its `execution_lane` and `executor_node_id` explicitly; intranet Compose lanes use `CAPSTONE_DEPLOYMENT_STAGE=local` and guard schema compatibility via `deploy/canary_compatibility_guard.py`.

## 2026-10-21 — Model-owned graphs and immutable task-result references

- **Decision:** the model declares and revises steps, branches, dependencies and joins. The orchestrator validates and executes that exact graph, preserving node identities and per-step tool/result ownership. Public process records show the committed graph and actual paths, waits, concurrency, joins, changes and recovery.
- **Result reuse:** declare output producers/slots and consumer dependencies in the plan. Retain completed reads and calculations as bounded context plus durable result references, with source/method/coverage and producer identity. Downstream binds the actual immutable version it consumed. Recalculation creates a new version and explicit supersession; preserve old refs and replay. No silent overwrite, latest-version rebinding or automatic promotion to Authority evidence.
- **Rejected direction:** App1.9 host-ready coalescing synthesized replacement objectives and superseded model steps. Withdraw this as the repair direction. The full real three-child run used one model-declared objective and does not validate cross-objective scheduling.
- **Boundary:** no host-hardcoded planning/source/analysis/report business stages. Initial model waiting is separate telemetry, not environment preparation. Internal checkpoint JSON stays private, including historical UI replay.
- **Implementation state:** checkpoint projection/replay fix verified and deployed locally. Per-node ready actions, graph projection and declared immutable result consumption remain active work. See [repair record](../reviews/2026-10-20-subtask-orchestration-repair.md).

## 2026-10-20 — Locked image installs precede volatile source

- **Status:** implemented in b87ac5d2/e8bfb5ae and merged through PR #56 as dev e72722fc. Local rebuild and directed entry verification are in progress; no cloud/demo change.
- **Decision:** the backend image installs locked dependencies, Pi, and pinned model assets before `COPY packages/ packages/`. The native image installs the hashed scientific packages before the backend image copy and before volatile source. A source-only change must leave those install layers cached.
- **Reason:** one install step after a full source copy repeats large downloads on every source edit. The native smoke test needs `capstone-report`, `tsc`, and `tsx`, so it stays after those links. The scientific-package install stays before them.
- **Boundary:** Pi installs through `deploy/install_pinned_pi.py` and does not import the full kernel package. The native runtime interpreter is installed in place. A copied interpreter whose alias points at `/app` is rejected. Served source identity is the content hash in `deploy/source-identity.txt`, not `CAPSTONE_SOURCE_REVISION`.
- **Check:** `tools/tests/test_image_layer_order.py`.

## 2026-10-01 — CLI/TUI is a transport client, not a Python application boundary

- **Decision:** the public `capstone` CLI/TUI is a client of the Capstone HTTP/JSON/SSE Thread contract. It must not be structurally tied to Python, Pi, DSH, Domain Packs, Authorities, or Provider credentials.
- **Implementation staging:** the current Textual implementation and `capstone-agent tui` command are the reference client while the contract stabilizes. A future Rust, Go, TypeScript, or single-file client may replace or complement it without changing the server application.
- **Boundary:** `capstone-agent` remains the server-side application host and may provide a transitional client entry point, but client code must use typed snapshots, event pages, and command envelopes only.
- **Rationale:** once the CLI requires a running API service, embedding the application runtime in the CLI adds coupling without capability. Independent clients can serve local, cloud, and future language-specific terminal workflows against one recovery and authentication contract.

## 2026-10-01 — Current Python TUI is a protocol reference, not the final client

- **Decision:** the current Textual TUI is frozen as a functional protocol/reference client only. Its present layout and visual treatment are not the target Capstone client and must not be expanded by incremental styling.
- **Target:** the production `capstone` client must provide a first-class terminal interaction experience: dense but readable conversation, streaming progress, keyboard-first navigation, command palette and contextual controls, model-page coordination, bounded diagnostics, and high-quality grid visualization with graceful terminal fallback.
- **Implementation consequence:** finish protocol correctness and recovery tests in the reference TUI, then design and evaluate the independent client framework before production UI implementation. Candidate frameworks may be non-Python; the client remains bound only to the public Thread HTTP/JSON/SSE contract.
- **Rationale:** a low-level Textual shell is useful for proving event and command semantics, but polishing its current structure would lock in the wrong information hierarchy and waste effort before the interaction model and rendering strategy are settled.

## 2026-09-29 — Freeze grid-agent application growth under the unified Capstone application

- **Decision:** `capstone-agent` is the canonical application host for all new CLI/TUI, Thread, Run, current-model, Case-batch, API, Web, and Pi/DSH runtime-switching capabilities. `grid-agent` application-level behavior is frozen.
- **Compatibility:** `grid-agent` remains the pandapower compatibility adapter with its exact `run`, `analysis`, and `report` stdout contract and simulator/evidence boundary. Necessary security, dependency, correctness, and compatibility maintenance remains allowed; new application orchestration does not go there.
- **TUI consequence:** `capstone-tui` is a shorthand for the unified Capstone CLI's terminal UI mode, not a new agent application or package by definition. The existing `capstone-agent run` and line-oriented `chat` are reusable foundations; a rich TUI needs the public Thread/event client before UI implementation.
- **Rationale:** one application core prevents divergent Thread/Run/Turn, Authority admission, evidence, and runtime behavior across Web, CLI, and terminal UI while preserving the stable grid compatibility surface.
- **Discussion record:** `docs/superpowers/specs/2026-09-29-agent-interaction-discussion.md`.

## 2026-09-29 — Historical peer-agent names converge on one Capstone application

- **Decision:** the existing `capstone-agent`, `pandapower-agent`, and `pypsa-agent` names must not define three peer agent applications. The target is one Capstone application with model-compatible capability profiles, Domain Packs, and Authority adapters inside it.
- **Compatibility:** retain current package/entrypoint names temporarily where needed for migration and the frozen `grid-agent` compatibility surface. Do not introduce new features into historical peer application paths.
- **Rationale:** the names obscure the ownership direction and invite divergent orchestration, Thread/Run semantics, and evidence behavior. A unified Capstone application is the only public application boundary; domain names describe packs/adapters, not agent products.
- **Open:** choose the final single public executable/distribution name and migration aliases after the Thread/harness contracts stabilize.
- **Discussion record:** `docs/superpowers/specs/2026-09-29-agent-interaction-discussion.md`.

- **Package inventory:** there is no separate `pandapower-agent` distribution today; its historical application code is mainly in `grid-agent` alongside the correctly named `pandapower-domain-pack`. `pypsa-agent` is a real trusted application assembly package. Their migration must follow ownership boundaries rather than a symmetric rename.
- **Refactoring direction:** keep model-family capability assemblies inside Capstone or use separately installed profile distributions where pandapower/PyPSA environment isolation requires it. Exact package names remain open. Do not create new `*-agent` peer product names. Keep existing Domain Pack and Authority names.

- **Compatibility stance:** Capstone has no real external application consumers, so current internal package, registry, worker, session, and API shapes may be refactored. The historical `grid-agent` stdout contract remains a separately frozen repository boundary until deliberately retired; it does not constrain the new Capstone design.

## 2026-09-29 — Model Capability Profiles follow user-selected grid models

- **User-facing rule:** users choose a registered Grid Model. The catalog resolves its implementation family and Authority-owned revision. Capstone then presents eligible ModelCapabilityProfiles/Domain Packs and activates the user-selected set. The system does not claim to know semantic overlap in advance. Profiles and Domain Packs are internal capabilities, not separate user-facing applications.
- **Model switch:** one Thread and its v1 Run may switch between pandapower-backed and PyPSA-backed models. Each switch closes the previous Model Context and opens a new one, recording model/revision and resolved profile identities. Old tools and evidence do not automatically become current-model capabilities or facts.
- **Thread model timing:** Thread creation resolves the default IEEE-39 model to exact Authority-owned revision and implementation family, recording them in initial ModelContext metadata. Provider sessions, Profile handles, and tool catalog preparation are lazy before first execution. Failed revision resolution rejects creation; later preparation failure retains the pinned Thread/model identity for retry. Catalog updates never silently rebind an existing Thread.
- **Persistent data model:** Thread owns the ordered conversation/event stream and current Run/ModelContext pointers; the v1 Run owns multiple Turns and an ordered ModelContext sequence. Each ModelContext has a stable identity, model/revision/implementation family, and enabled package selection revisions. A model switch creates a new context; a package change retains the context identity and advances its selection revision at a Turn boundary. Tool calls, results, evidence, and replay bind to the effective context snapshot.
- **Run lifecycle:** Run uses durable logical states `created → open → closing → closed`, with `failed` reserved for unrecoverable Run-level persistence, integrity, or security errors. Close drains or cancels the active Turn and prevents new queued work. Ordinary tool/Provider/Turn failures, interruptions, and Worker retries leave Run open. Worker execution states remain separate and cannot close Run or change model/capability selection.
- **Turn retry model:** A Turn is one logical user request with one or more immutable Attempts. Each Attempt freezes the effective Model Context, capability selection revision, tool catalog, Provider/model, and Harness runtime snapshot. Retries create new Attempts under the same Turn; at most one Attempt commits answer/evidence. Failed or cancelled Attempt output remains diagnostic only, and idempotency keys return an existing committed result for duplicate submissions.
- **ModelContext controls:** Model switching and capability selection changes are first-class Run control operations in the ordered event stream. Active Attempts keep their snapshot; pending controls apply after the Turn reaches a terminal state. Model switching prepares the new Authority revision, implementation family, exact profile versions, and handles before retiring the old Context; failure preserves the old active Context. A successful switch creates a new Context identity, while package selection changes advance `selection_revision` on the existing Context. One v1 Run has one active Context.
- **Context continuity:** Within one Thread/Run, the same model and revision reuse the active Authority context; ordinary wording such as “打开 IEEE-39” must not invoke a second `context.open` or replace the active context. A user-explicit fresh request such as “重新打开”“从干净模型开始” or “重置当前模型” creates a new Context identity, records the old context as historical, and atomically activates the new clean context. The fresh operation is an application/Harness control, not an unqualified model tool retry. Same-model reuse and explicit fresh-open must be visible in normalized events so clients can distinguish `context_reused` from `context_activated`.
- **Naming correction:** `Application Binding` and `capstone-binding-spi` are superseded design names. The accepted name is `ModelCapabilityProfile`; the intended independent package is `capstone-model-capability-spi`. Existing Kernel `DomainBinding` retains its historical meaning.
- **Four-concern baseline:** the neutral SPI owns descriptor, registry, factory, and exact selection contracts. It has no host, Kernel, Domain Pack, Authority, Pi, DSH, or current-tool imports. Model catalog, Case, network projection, Authority, and tool-catalog shapes are not mandatory SPI fields.
- **Two-layer rationale:** a neutral factory returns a lightweight `ModelCapabilityProfileHandle`; a trusted `CapstoneModelCapabilityAdapter` converts it into current Kernel or future Capstone assembly. This prevents the public SPI from inheriting today's `ApplicationProfile`/`DomainBinding` assumptions and keeps credentials, Authority admission, evidence, and runtime policy in the host and owning Domain Packs.
- **Adapter output:** `CapstoneModelCapabilityAdapter` returns a prepared profile-scoped capability contribution containing bounded tools, execution/admission bindings, and optional projections. The Harness composes contributions and owns public control/events; the new SPI does not expose Kernel `ApplicationProfile` as its output, and raw authority model objects never cross the boundary.
- **Trust/version:** descriptor fields are limited to `profile_id`, `profile_version`, and `spi_version`. Trust belongs to the Registry registration record. A trusted bootstrap registers approved factories and seals the Registry; runtime resolution is exact and read-only, with no implicit latest/range selection. Invalid or mismatched registration fails closed.
- **Lifetimes:** registration is process-scoped, a profile handle belongs to one active Model Context within a Prepared Run, Worker lease belongs to one task, and Thread/Run history is persistent. A Run may sequence different profile handles as models change. Persistent state stores exact model/revision/profile identities, not live handles.
- **Tool-choice correction:** users enable or disable packages at the ModelCapabilityProfile/Domain Pack boundary; all tools from enabled packages are available. Individual tool toggles are unnecessary. Overlap is permitted because semantic conflict may only be recognized by a professional user during tool descriptions, calls, or results. A model-specific default package set may be supplied for common models, and users may temporarily disable packages at a Turn boundary.
- **Tool provenance:** every tool-call and admitted-result projection must show stable tool identity, source profile/version, Domain Pack/version when available, implementation family, model context, and selection revision. This provenance is the primary troubleshooting surface for unexpected or conflicting behavior.
- **Public structure:** standardize these fields as `ToolSourceRef` and attach it to tool lifecycle events plus admitted result/evidence references. It is diagnostic provenance shared by CLI, TUI, SDK, API, and Web, with existing secret and evidence screening unchanged.
- **Harness protocol:** `HarnessPiClient` and `HarnessDSHClient` implement the replaceable low-level runtime client interface; `capstone-harness` owns the public Capstone event Envelope and control commands consumed by CLI, SDK, API, and Web. Native Pi/DSH events remain restricted diagnostics and never bypass Authority admission.
- **Pure runtime parity:** Pi/DSH reference paths share controls, normalized events, persistence, reconnect, and replay, but remain business-isolated with empty capability Contexts by default. They do not load Domain Packs or Authorities, and events carry explicit `runtime_mode` and `authority_mode` markers.
- **Reference context isolation:** `runtime_mode`/`authority_mode` are Attempt-snapshot fields. Reference output remains historical and visibly non-authoritative, excluded from Capstone business memory/evidence unless explicitly quoted as unverified user text. Returning to Capstone restores the previous ModelContext and selection.
- **Event persistence:** one append-only Thread-scoped Capstone event stream is the source for publication, reconnect, replay, and App projections. Normalized public text deltas, bounded tool progress, lifecycle/control, answer, result, and evidence events persist before publication; native Pi/DSH events remain optional diagnostics. Replay never reruns Provider/Authority work, and admitted result/evidence plus final answer persistence precedes committed-event publication.
- **App layout status:** the current three-column App layout is temporary until a scenario-driven interaction design is completed. The earlier conversation/model/context three-pane arrangement is only a candidate hypothesis and must not constrain the new UI design.
- **Replay cursor:** historical viewing uses a client-local read-only cursor. It changes displayed projections without modifying Thread/Run state, current ModelContext, or execution; rerun from history is a future explicit multi-Run operation.
- **Public read models:** all clients share typed `ThreadSnapshot` and `EventPage` semantics for initial load, current state, reconnect, live catch-up, and historical reads. Presentation adapters may differ, while business state interpretation stays shared and rebuildable from the event stream.
- **Control commands:** all public controls use a command envelope with command ID, idempotency key, expected event sequence/state version, bounded payload, and actor/source. Validation returns accepted/rejected; asynchronous terminal state is emitted on the canonical event stream. Duplicate and stale commands are deterministic and do not create duplicate work.
- **Approval and partial execution:** policy-gated tool calls emit bounded `approval_requested` events and accept idempotent, expiring approve/deny commands. Cancellation establishes an admission cutoff; later output is diagnostic. Earlier admitted results remain historical but do not commit a cancelled Attempt or auto-promote into later Attempts. Partial output is diagnostic unless a Domain Pack admits a typed partial result with completeness metadata.
- **Event classification:** state events rebuild Thread/Run/Context/Turn snapshots, interaction events support streaming and replay, and diagnostic events remain separately controlled. Verified snapshots carry base sequence/schema/hash; replay uses explicit upcasters and fails closed on integrity or illegal transition errors.
- **Event schema/retention:** Envelopes and events use explicit schema/type versions and upcasters; protected business events and v1 replay interaction events follow the business retention policy, while raw runtime/Provider/Worker diagnostics use restricted storage and independent TTL. Filtering precedes persistence, and compaction never deletes protected canonical events.
- **ModelContext resources:** Contexts use `declared → preparing → active → retiring → closed` with atomic activation and idempotent close. Persistent state stores identities/versions, Worker leases borrow per-Attempt resources, and failed preparation closes partial resources while preserving a prior active Context.
- **Strict recovery:** no best-effort continuation of a lost Attempt. Unless a future durable checkpoint proves runtime/session, event, Context hash, tool state, and Authority idempotency continuity, the Attempt becomes `interrupted` and recovery creates a clean new Attempt. Fencing tokens prevent stale Workers from writing; old partial output is diagnostic only.
- **Runtime session scope:** Pi/DSH session semantic state is Attempt-scoped and never reused across retries or Turns. Capstone reconstructs continuity from durable events and approved memory; Workers may cache only process-local read-only resources. Lease/fencing tokens are Attempt-scoped and stale-token events are rejected.
- **Worker recovery:** lease loss marks Attempt `interrupted`, advances a fencing epoch, and rejects late old-token business writes. v1 has no silent automatic retry; explicit `retry_attempt` creates a new Attempt/session and durable retry relation. Any future automatic retry remains visible and follows the same rule.
- **Tool operation safety:** tool calls carry `tool_call_id`, `operation_id`, and idempotency key. Safety metadata is optional in the neutral SPI but required at execution/admission; undeclared operations default to unknown, are not auto-resent after ambiguity, and are deduplicated by operation plus payload hash.
- **Error projection:** stable error classes, retryability, related IDs, last safe sequence, and action hints are shared by all clients. Command rejection, context preparation failure, ordinary Provider/Authority/Tool errors, Attempt interruption, admission failure, and Run integrity failure retain their distinct scopes; raw diagnostics remain restricted.
- **Intent gating:** classification only routes into a `TurnPlan`; it never grants permission. Tool catalog allowlisting, result/evidence admission, and final claim binding are authoritative gates. Misrouted ordinary/professional/mixed turns are re-planned or bounded with `capability_required`, and routing/replan events are observable.
- **TurnPlan:** retain a minimal auditable plan with route, bounded confidence, capability hints, Context snapshot, source, and revision. Hints are not permissions; plan revisions and hard-gate outcomes are replayable without persisting hidden classifier prompts/reasoning.
- **Jev experiment:** optional `TurnRouter` adapter with deployment modes `off`, `heuristic`, `jev_shadow`, and `jev_active`; default off, Run-snapshotted mode/model/schema, Attempt immutability, server-side protected credentials, minimized redacted input, and explicit safe fallback. Jev remains outside Kernel and Model Capability SPI.
- **Jev fallback/payload boundary:** shadow failure is diagnostic only; active failure returns typed `DecisionUnavailable`. Explicit ordinary may continue as ordinary, explicit professional still requires hard gates, and an unspecified mode becomes clarification/deterministic-policy flow. Slow LLM fallback is opt-in and recorded. A server-side `JevPayloadBuilder` sends only bounded instruction/mode/context summaries, rejects raw networks, tool/evidence data, secrets, paths, transcripts, and hidden reasoning, and stores hashes/metadata rather than raw payloads.
- **Jev evaluation timing:** R&D/demo uses FakeDecisionRouter and protocol fixtures without Jev credentials or a labeled dataset; optional experiments may collect redacted metadata; full stratified evaluation is a promotion gate before broad active/default use and is not a core runtime dependency.
- **TurnRouter SPI:** `capstone-harness` owns a minimal asynchronous router contract with sanitized input and typed decision output. Fake, heuristic, Jev, and LLM comparison routers share it; failures are typed `DecisionUnavailable`, and routers never grant tools or enter Kernel/Model Capability SPI.
- **Event access:** durable `read_events` is the foundation for replay, recovery, pagination, and every client; `subscribe_events` is an optional low-latency adapter that can duplicate or gap and must repair through the same cursor-based read path.
- **Cursor resynchronization:** an unavailable or unverifiable `after_seq` returns explicit `resync_required` with a verified `ThreadSnapshot.base_event_seq`; clients rebuild from that snapshot and continue, never silently skip retained events.
- **Reasoning visibility:** public execution always streams bounded progress/status by default; `trace_level=detailed` adds rate-limited, redacted explanation summaries. Active Attempts snapshot the level, changes apply at Turn boundaries, and raw hidden chain-of-thought or unrestricted Provider reasoning is never public.
- **Web runtime:** production Web uses assistant-ui with a Capstone-owned `CapstoneThreadClient` over the public read/command protocol. `@assistant-ui/react-pi` is retained only for Pi comparison experiments; browsers never connect directly to Pi/DSH clients or native runtime channels.
- **Web transport staging:** v1 uses HTTP JSON plus SSE and cursor recovery. WebSocket is reserved for an advanced version with true bidirectional/high-frequency flows such as human-in-the-loop steering, voice/multimodal input, collaboration, or interactive simulation; it never replaces the event ledger or recovery protocol.
- **Capstone CLI:** one public `capstone` executable defaults to `tui`; explicit `tui`, `chat`, and headless `run` modes share the Thread/Harness protocol. `capstone-tui` is a mode name, and frozen `grid-agent` compatibility commands remain separate.
- **TUI and external clients:** the v1 reference TUI uses Textual Python inside `capstone-agent` during contract stabilization; this is an implementation staging choice, not a public client binding. Other language frameworks and a single-file client may use HTTP JSON + SSE and the public recovery/auth contracts, but never embed runtime/domain/authority internals or Provider credentials.
- **Headless output:** `capstone run` emits one final JSON object by default, with progress and diagnostics on stderr; `--events` explicitly emits canonical JSONL events. Frozen `grid-agent` compatibility commands keep their separate exact stdout envelope.
- **TUI projection:** Textual uses one `ThreadProjectionStore` for snapshots, events, cursor/reconnect state, and command receipts. Widgets only render and dispatch commands; local state is limited to presentation details such as focus and scroll position.
- **TUI workspace/pages:** the primary layout is two columns, grid workspace left and Thread conversation right, with hideable drawers for navigation, capabilities, evidence, and diagnostics. A new Thread creates its default IEEE-39 page immediately with explicit loading/ready/unavailable projection status. There is exactly one page per distinct Grid Model identity in a Thread; `active_grid_page_id` selects and highlights the current model wherever it appears. New models append and become active; reopening an existing model reuses its page, while an explicit revision/Context change updates that page without duplication or reordering. Concurrent v1 model execution remains disabled.
- **TUI grid rendering:** Ghostty/iTerm2 sessions prefer Kitty/TGP image rendering from the bounded `GridDiagramProjection`; Unicode/ANSI is the fallback. Image placement and refresh are presentation details and cannot become model/evidence truth.
- **TUI terminal capability detection:** TUI startup performs a bounded terminal capability probe; TGP is used only after a successful probe, runtime failures fall back to Unicode/ANSI, and rendered images use a local cache. Probe details, placement IDs, and cache paths stay inside TUI.
- **Run termination:** Turn completion, retries, model/Context changes, and package selection do not close a Run. Explicit `close_run` drains active work and makes the v1 single-Run Thread read-only; only unrecoverable persistence, integrity, or security faults use `failed`, while future multi-Run support may reopen work through a new Run.
- **Catalog ownership:** user-facing profile labels/descriptions, selectable profile references, implementation-family association, and default package selections belong to a Capstone Model Capability Catalog. Authorities retain model/revision truth; the neutral profile SPI remains presentation- and default-policy-independent.
- **Model-to-Profile resolution:** Authority/Grid Model Catalog resolves model identity, exact revision, implementation family, and model facts; Capstone Model Capability Catalog resolves eligible user-facing profiles, exact approved versions, and optional defaults; the neutral SPI registry plus trusted adapter prepares the selected handles and runtime assembly. Preparation is atomic, semantic overlap is not auto-detected, empty selection is valid for ordinary conversation, and failed preparation leaves the prior Context active.
- **Empty context:** an empty enabled profile set is valid. Capstone can support ordinary conversation, model/capability discovery, context switching, and UI state without domain tools; professional claims, tool calls, admitted results, and evidence require an applicable enabled package. Pure Pi/DSH can use the empty context as a no-domain-tool interaction/event baseline, with no authority or Capstone evidence semantics.
- **Selection control:** expose structured `enable_profile`, `disable_profile`, and `replace_selection` commands. A running Turn freezes its selection revision; changes become pending and apply after terminal completion/cancellation. An empty selection supports ordinary conversation, while professional analysis requires an applicable enabled package. Validation covers exact trusted model-compatible identities and leaves semantic overlap to the user.
- **Historical audit:** the existing `ApplicationRegistry` resolves complete Kernel `ApplicationProfile` objects, while Kernel `DomainRegistry` and `DomainBinding` encode current domain/tool details. The new SPI is independent and uses migration adapters rather than renaming these registries.
- **Discussion record:** `docs/superpowers/specs/2026-09-29-agent-interaction-discussion.md`.

## 2026-09-29 — Capstone is the public brand and default executable

- **Decision:** `Capstone` is the product brand and default command-line program name. `capstone-agent` is the canonical internal name for the single intelligent-agent application layer; it is not the public brand and not a peer application to a domain pack.
- **Naming guidance:** `capstone-harness` names the Capstone-aware execution layer; `capability-agent-kernel` remains the neutral Kernel package; `capstone-app` remains the Web presentation package; Domain Pack names carry domain semantics without an `-agent` product suffix.
- **Rejected:** `capstone-application` and `capstone-application-host` are longer and conflict conceptually with the existing `capstone-app` Web package. No `capstone-agent` rename is planned.
- **Discussion record:** `docs/superpowers/specs/2026-09-29-agent-interaction-discussion.md`.

## 2026-09-25 — Capability-named PyPSA packs and multi-binding composition

- **Decision:** an application may explicitly assemble multiple independently installable Domain Packs. PyPSA's Network modeling is its own pack; operations, capacity planning, and sector coupling are separately named packs. Each new distribution name includes `pypsa`, while the existing pandapower distribution remains compatible.
- **Reason:** PyPSA combines modeling, operating, planning and cross-carrier workflows. A shared, authority-owned immutable `model_ref` lets packs compose without exposing a Python `Network` or coupling their internal state. A single-binding runtime cannot serve the selected multi-pack application.
- **Sequence:** implement multi-binding preparation, Pi routing and per-binding evidence first; then the typed model-ref sharing protocol and Network modeling pack; then activate operations, planning and sector coupling one at a time. Unimplemented package shells expose no tools or binding.
- **Compatibility:** `grid-agent` retains its two-field stdout projection and simulator evidence boundary. Dynamic plugin discovery and enterprise write governance remain separate work.
- **Specification and plan:** `docs/superpowers/specs/2026-09-25-pypsa-multibinding-domain-packs-design.md` and `docs/superpowers/plans/2026-09-25-multi-binding-application-implementation.md` supersede the earlier deferral of Workstream E as the next approved work item; code remains feature-gated until implementation passes its acceptance.

## 2026-09-05 — Delivery closes in the main application checkout

- **Correction:** branch/worktree acceptance is intermediate, not user delivery. Unless explicitly requested otherwise, integrate accepted commits into main and verify its actual application entry point and local runtime before claiming completion.
- **Action:** main fast-forwarded to1c32c0a; OP13 uncommitted changes remain excluded. Main recovery-baton edit is preserved in the named pre-integration stash; unrelated guide and ignored runtime/user data remain intact. Post-integration regression is required and tracked in the canonical plan.
- **Precedence:** supersedes the earlier branch-only closure wording. Does not authorize deleting deferred work, paid provider calls, remote publication or new-domain implementation.
- **Verification:** main import paths and public application factory confirmed; doctor/test/application2/2 passed. First E2E30/31 exposed an unpinned test model; two explicit test environment settings fixed it without changing production logic or user configuration. Focused1 and fullE2E31, business7/10/8 and coverage24/24 passed; continuation79559 exit0.

## 2026-09-05 — Framework-first optimization scope supersedes service scaling

- **Decision:** the user's product correction governs optimization v2: prioritize public Kernel SPI, independently installable business capability packs, common agent orchestration and current-run authority evidence. Enterprise service capacity is not the target.
- **Disposition:** OP08's arbitrary-JSON bounded parser and OP13's complex segmented writer/recovery are DEFERRED, not implemented or proven unnecessary. Keep the legacy default and isolate unaccepted changes. Existing prototypes and peripheral mechanisms are recorded for later cleanup, not deleted now.
- **Acceptance:** OP14 reconciles normal framework, package, compatibility and evidence gates. Inventory remains a cross-domain conformance proof; C.2 remains an unselected candidate with no automatic external research or paid validation.
- **Evidence:** canonical optimization plan v2 and `capstone-scope-cleanup-backlog.md`. This decision overrides the earlier conditional rule that OP12 scale measurements automatically require OP13 productionization.
- **Closure:** OP14 accepted against7e9b10c executable source: doctor/check-release exit0, real authority application validation2/2, business suites7/10/8 and capability24/24. Final document review conflicts corrected. Keep the feature branch and excluded OP13 work intact; no automatic merge, publication, new domain or cleanup.

## 2026-09-05 — Version report optionality in the owning domain contract

- **Decision:** OP-03 keeps `capability-agent-output/1.0` and the exact grid compatibility stdout unchanged, while revising the pandapower payload schema to `pandapower-static-analysis-output/1.1`.
- **Reason:** the existing domain `1.0` validator requires an admitted report reference. Silently permitting null under that identity would violate strict readers' legitimate expectations and keep presentation coupled to primary completion.
- **Contract:** retain the five payload fields and count/mode checks; an absent or explicit-null context report yields a null payload reference. A non-null report must still have the artifact reference format and current-run admission. No placeholder artifact, weakened authority check or rewritten historical output is permitted.
- **Failure semantics:** ordinary report/observer faults produce fixed run-scoped diagnostic artifacts and refs, or sanitized stderr if diagnostic storage also fails. Required answer/context transactions and BaseException cancellation remain fail closed/propagating. Safe report publication pins parent descriptors and verifies stage identity before and after publication.
- **Control:** exact file scope, tests, review and closure remain in the OP-03 section of the canonical optimization plan. Historical C.1 specs and synthetic compatibility `1.0` inputs remain historical evidence.

## 2026-09-05 — Close framework assurance and verification before C.2

- **Status:** optimization direction accepted; current implementation status belongs to the canonical plan.
- **Decision:** execute OP-01–OP-14 from `docs/superpowers/plans/2026-09-05-capstone-optimization.md`; retain direct project routing and use that document as the sole optimization execution ledger.
- **Rationale:** review found zero-reference answer admission and legacy run submission gaps, report failures blocking accepted answers, incomplete default gates, and scaling costs; these undermine the guarantees a second production domain would inherit.
- **Assurance boundary:** current-run lineage is not proof of freeform prose semantics. Domain-owned admission must distinguish deterministic information, authority-backed lineage and limitations; no grid keyword heuristics in Kernel and no model-owned answer submission.
- **Failure boundary:** mandatory evidence/answer persistence fails closed; report, preview, cache and progress failures are diagnostic and cannot revoke an accepted primary answer.
- **Scope:** preserve public grid compatibility, single binding, existing runs and C.1 historical evidence. Inventory remains conformance infrastructure. Segmented storage is conditional on measured OP-12 budgets; Pi risk expiry remains a release gate.
- **Precedence:** replaces the prior immediate next action of C.2 selection; does not select GitHub as the second domain or authorize online provider runs.
- **Evidence:** `docs/status/_archive/2026-12/2026-09-05-capstone-design-code-review.txt`.

## 2026-08-29 — A read-only inventory authority is the cross-domain conformance proof

- **Decision:** instantiate a second, independently packaged domain with `inventory-reference-service` and `inventory-domain-pack`, using only the public Kernel Domain Pack SPI and unchanged generic Pi transport.
- **Reason:** a non-grid authority with its own protocol, resources, projectors, and current-run evidence proves reuse more strongly than another in-memory fixture while avoiding premature write-governance and multi-domain routing concerns.
- **Boundary:** inventory capabilities are read-only and remain a conformance/reference product, not a runtime-selectable `grid-agent` mode. Dynamic discovery and multi-domain composition remain Workstream E; governed mutations remain Workstream D.
- **Protection:** `capability-agent-kernel`, `pi-capability-tools`, and `trajectory-workbench` are digest-pinned protected paths. Package and release gates reject changes, reverse dependencies, and source-layout coupling.
- **Specification:** `docs/superpowers/specs/2026-08-29-workstream-c-inventory-reference-domain-design.md`
- **Plan:** `docs/superpowers/plans/2026-08-29-workstream-c-inventory-reference-domain.md`

## 2026-08-19 — Answer submission is controller-owned

- **Decision:** Pi/LLM may use only project-defined grid tools and `grid_guide_open`; after tool use it returns ordinary reader-facing final text. `grid-agent` deterministically commits that text and binds the current turn's consumed and produced result/evidence lineage.
- **Rationale:** provider and model tool-call behavior must not decide whether a valid analysis answer is persisted. Moving submission into the controller makes online `run` and continuous `analysis` provider-independent while preserving the simulator boundary.
- **Superseded report consequence:** reports were initially documented as evidence-first projections with recorded simulator/tool results before model prose. The 2026-08-19 readable trajectory decision below supersedes only that presentation order; failed-turn evidence preservation and diagnostic boundaries remain.
- **Specification:** `docs/superpowers/specs/2026-08-18-controller-owned-answer-submission-and-evidence-first-report-design.md`
- **Plan:** `docs/superpowers/plans/2026-08-19-controller-owned-answer-submission-and-evidence-first-report.md`

## 2026-08-19 — Reports are answer-first with a bounded observable trajectory

- **Decision:** Each question renders answer, simulation context, compact observable agent trajectory, then execution status/evidence. Simulator results appear inside the step that produced them; raw JSON remains in the linked detailed trace.
- **Rationale:** A result-first JSON dump obscured answers, removed useful context, and weakened causal diagnosis. Generic capability labels were too repetitive to explain inputs, results, recovery, or reuse.
- **Boundary:** The renderer uses recorded actions, arguments, results, lineage, failures, and optional declared decisions. It does not expose or invent private chain-of-thought and does not require a model narration tool.
- **Density:** Target six milestones and 20–25 trajectory lines per question; failures and distinct safety-relevant findings are never dropped to meet the target.
- **Supersedes:** The report-order consequence in the 2026-08-19 controller-owned submission decision; controller-owned submission itself is unchanged.
- **Specification:** `docs/superpowers/specs/2026-08-19-readable-agent-analysis-trajectory-report-design.md`
- **Plan:** `docs/superpowers/plans/2026-08-19-readable-agent-analysis-trajectory-report.md`

## 2026-08-18 — Model-facing contracts must publish exact composition syntax

- **Decision:** dynamic creator contracts publish the exact `{"element_ref":"<earlier_local_id>"}` encoding and transaction ordering rule; guide tools enumerate only the resource IDs present in the generated guide index.
- **Reason:** a boolean “accepts reference” marker and unconstrained guide string forced the LLM to guess encodings and resource names even though the execution capability already existed.
- **Boundary:** this is contract discovery, not a question-specific shortcut; creator execution remains allowlisted and all network construction remains inside `gridctl`.
- **Validation:** the standard seven-question provider analysis passes, and a focused provider regression performs first-attempt local-reference model creation without audit findings.

## 2026-08-18 — Full pandapower static-analysis capability is current scope

- **Decision:** all pandapower 3.4.0 capabilities relevant to static power-system analysis are current release scope, not future WP-B work. Test questions probe the capability surface and never define it.
- **Architecture:** publish a contract-driven model/revision/dataset/analysis/result substrate and bind complete static-analysis families behind `gridctl`; Pi tools are generated from the same contracts.
- **Boundary:** raw Python, DataFrames, pandapowerNet objects, arbitrary file/database I/O, plotting, time-series/control simulation and unpinned optional external solver runtimes remain intentionally excluded.
- **Release:** every `in_scope` row in `configs/capabilities/pandapower-3.4.0-static-analysis.json` must reach 100% deterministic release coverage.
- **Specification:** `docs/superpowers/specs/2026-08-18-pandapower-static-analysis-full-capability-design.md`
- **Plan:** `docs/superpowers/plans/2026-08-18-pandapower-static-analysis-full-capability.md`

## 2026-08-17 — Unified LLM runtime boundary

- **Decision:** Provider-specific request and response fields remain exclusively
  inside `pi-ai` adapters. Pi exposes the final provider-independent invocation
  before network I/O, and trajectory records the exact canonical request rather
  than the raw provider payload.
- **Reason:** Raw `before_provider_request` capture made valid provider evolution
  capable of terminating the core `make analysis` flow. The repository already
  depends on a multi-provider normalization layer; the framework must consume its
  stable contract instead of duplicating provider logic.
- **Replay:** A request is durably committed before provider I/O with its canonical
  context, tools, public options, correlations, runtime/adapter versions, and hash.
  Wire-level diagnostics remain adapter-owned and non-authoritative.
- **Specification:**
  `docs/superpowers/specs/2026-08-17-unified-llm-runtime-boundary-design.md`

## 2026-08-14 — Unified trajectory event spine and workbench

- **Status:** approved design; implementation not started
- **Decision:** make a typed, append-only, hash-chained native run event spine the authoritative chronology, with independent Agent, Business, Context, and Artifact projections.
- **Rationale:** the `v0.2` artifacts already prove execution and evidence but are split across related timelines. One durable chronology supports replay, exact model-input reconstruction, event-level context time travel, and a polished business-first workbench without weakening simulator or evidence authority.
- **Constraints:** DeepSeek Harness is prior art only; hidden chain-of-thought is excluded; historical runs remain immutable; the UI and API are read-only; numerical and network claims remain under `gridctl` and current-run evidence contracts.
- **Specification:** `docs/superpowers/specs/2026-08-14-unified-trajectory-workbench-design.md`

## 2026-08-14 — Dependency-ordered trajectory delivery

- **Status:** approved plan; implementation not started
- **Decision:** deliver the platform through five gated plans in order: event spine, native capture, projections plus immutable `v0.2` import, loopback read-only API, then React Workbench.
- **Rationale:** each layer establishes a typed interface and focused regression gate before a consumer depends on it; the UI cannot become an alternate source of truth or force historical artifacts to be rewritten.
- **Technology boundary:** Python/Pydantic own chronology and replay; FastAPI/uvicorn expose fixed read-only loopback routes; React/TypeScript/Vite/TanStack Virtual implement the operator workbench; Vitest and Playwright cover interaction, accessibility, and visual states.
- **Roadmap:** `docs/superpowers/plans/2026-08-14-unified-trajectory-implementation-roadmap.md`
