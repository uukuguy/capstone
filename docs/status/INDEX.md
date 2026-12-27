# docs/status INDEX

## 如何接手

1. 先读[下一次交接](RESUME-NEXT-SESSION.md)的 TL;DR。在仓库根目录用 `git status -sb`、`git log -5 --oneline` 核对分支和本地改动。根据本次请求选择要继续的任务。
2. 怀疑交接滞后时，查看 `git log -1 -- docs/status/RESUME-NEXT-SESSION.md` 之后的提交、未提交差异和[日志](JOURNAL.md)末尾。重检目标实例后再引用运行状态。文件修改时间会随检出变化。
3. 有新证据或排除的路径，在日志末尾按日期追加短条目，纠错也另记。交接时更新同一份 RESUME，写清目标、已验证的版本与范围、阻塞项、下一步和复验入口。长任务中断前标记为检查点。并行工作按主题合并，保留其他人未完的事项。
4. 结构或工作包变化时更新[结构快照](CURRENT-STATE.md)，长期取舍写入[决策](DECISIONS.md)，增删专题时维护本索引。按需查阅下方资料，无需在每次会话加载全部历史。

直接读写 Markdown 即可交接。原有 `project-state` 和可选的 `project-handoff` 沿用相同文件，一次会话只需一种方式。跨仓只同步契约、版本和待对方验证的事项，各仓独立记录结果。

工作包归[统一执行计划](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。分支、交付或部署事实变更时维护[版本台账](VERSION-CONTROL.md)及生成的总览。普通会话交接不需要重绘总览。

**Status legend**:
- 🟢 **active** — current reference, consult by topic
- 🟡 **current working theory / active reference** — retained in `docs/status/` as open backlog or active cross-referenced record
- 🔴 **superseded / archived** — moved to `_archive/<label>/`

## Active references

- [研究恢复与正文交付](../reviews/2026-12-27-research-recovery.md)记录同题 Flash 对照、受限交付、状态机验证、合成提供方与内网验收。
- [DeepSeek Flash 端到端验证](../reviews/2026-12-27-live-model-timing.md)覆盖普通问答、单点读取、同工作写诗、研究图恢复与交付，以及模型调用次数和等待时间。
- [默认轻量对话](../reviews/2026-12-27-conversation-entry.md)记录首轮直答、工具授权、研究状态机启动条件和内网验证步骤。普通文本直接发送。
- [P0 验收](../reviews/2026-12-27-p0-verification.md)包括普通问答、工具导航、表格复用、形式化检查和内网升级顺序。早期对照见[联合诊断](../reviews/2026-12-26-agent-gateway-diagnosis.md)。

- [推理执行链重设计](../superpowers/specs/2026-12-21-reasoning-execution.md)记录职责、迁移顺序和验证边界。
- [交付原则的 TLA+ 和 Lean 实例](../../tools/harness_verification/HANDOFF.md)说明如何核对本轮成果、来源和下一步。设计决策见 [DECISIONS.md](DECISIONS.md)。

- [附件计算与答复交付](../reviews/2026-12-21-attachment-delivery.md)区分合成数据验收、原附件复跑和独立复算。

- [三区开发版切换与实测](../reviews/2026-12-20-dky3-dev.md)记录当前候选、回退和未通过的交付项。

- [自主工作内核验证](../reviews/2026-12-18-work-runtime.md)记录可修改执行图、局部唤醒和恢复的验收范围。

| File | Status | Purpose |
| --- | --- | --- |
| [CURRENT-STATE.md](CURRENT-STATE.md) | 🟢 active | Structural project snapshot (architecture, layers, open problems, key files). |
| [RESUME-NEXT-SESSION.md](RESUME-NEXT-SESSION.md) | 🟢 active | Session handoff baton and verified runtime status. |
| [JOURNAL.md](JOURNAL.md) | 🟢 active | Append-only durable event log (`2026-11` onward; earlier months archived). |
| [INDEX.md](INDEX.md) | 🟢 active | This discovery hub. |
| [VERSION-CONTROL.md](VERSION-CONTROL.md) | 🟢 active | Canonical branch, PR, and deployment register. |
| [2026-12-18-agent-execution-research.md](../reviews/2026-12-18-agent-execution-research.md) | 🟢 active | 复测复盘、论文与工程对照。 |
| [自主推理架构](../superpowers/specs/2026-12-18-autonomous-reasoning.md) | 🟢 active | 五项核心问题、四个架构支柱、八项验收。 |
| [首批认知状态与决策视图](../reviews/2026-12-18-cognition.md) | 🟢 active | 认知变更、局部投影、修订和回放。 |
| [2026-12-18-state-wake.md](../reviews/2026-12-18-state-wake.md) | 🟢 active | 状态驱动调度、请求身份和故障恢复。 |
| [2026-12-18-alignment-dialogue.md](../superpowers/specs/2026-12-18-alignment-dialogue.md) | 🟢 active | 协作对齐 2.0 主会话进展和纠偏试验。 |
| [2026-12-18-intent-loop.md](../reviews/2026-12-18-intent-loop.md) | 🟢 active | 委托准入、缺项追问、跨进程求解接回。 |
| [2026-12-18-grid-loop.md](../reviews/2026-12-18-grid-loop.md) | 🟢 active | 注册电网、异步接回、三跳证据与缺项交付。 |
| [2026-12-18-long-work.md](../reviews/2026-12-18-long-work.md) | 🟢 active | 跨修订长任务、反事实对照与逐事件回放。 |
| [2026-12-18-state-loop.md](../reviews/2026-12-18-state-loop.md) | 🟢 active | 独立自主循环与四组真实模型对照，未上线。 |
| [2026-12-18-decision-replay.md](../reviews/2026-12-18-decision-replay.md) | 🟢 active | 离线执行与真实模型受控对照。 |
| [2026-12-18-decision-execution.md](../superpowers/specs/2026-12-18-decision-execution.md) | proposal | 业务决策与执行，尚未上线。 |
| [PROJECT-OVERVIEW.html](PROJECT-OVERVIEW.html) | 🟢 active | Generated visual overview snapshot (`tools/render_project_overview.py`). |
| [DECISIONS.md](DECISIONS.md) | 🟢 active | Architectural decisions and rationale. |
| [KNOWN-ISSUES.md](KNOWN-ISSUES.md) | 🟢 active | Known runtime, coverage, and acceptance gaps. |
| [DEPLOYMENT-FUNCTION-SCOPE.md](DEPLOYMENT-FUNCTION-SCOPE.md) | 🟢 active | Live-to-local function scope comparison. |
| [USER-LOCAL-VERSIONS.tsv](USER-LOCAL-VERSIONS.tsv) | 🟢 active | Verified self-install release catalog. |
| [climb/research-tree.md](climb/research-tree.md) | 🟢 active | Generated Workstream C inventory scoring summary. |
| [climb/session-state.json](climb/session-state.json) | 🟢 active | Workstream C completion state (`in_flight: null`). |

## Current working theory & active topic records

| File | Status | Purpose |
| --- | --- | --- |
| [capstone-scope-cleanup-backlog.md](capstone-scope-cleanup-backlog.md) | 🟡 current working theory | Open scope cleanup candidates held for separate evaluation (no immediate deletion). |
| [2026-11-30-capstone-review-remediation-handoff.md](2026-11-30-capstone-review-remediation-handoff.md) | 🟡 active reference | Remediation handoff actively referenced by `VERSION-CONTROL.md` and December plans. |

## Key external anchors

| Document | Role |
| --- | --- |
| [2026-10-16-enterprise-unified-execution.md](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | Canonical managed worklist for enterprise execution, Copilot, `capstone-artifacts`, and `national-grid-cases`. |
| [2026-12-22-national-grid-cases-design.md](../superpowers/specs/2026-12-22-national-grid-cases-design.md) | P0 design baseline for Data Gateway real historical grid cases and state-machine formal verification. |
| [2026-10-15-enterprise-design-final.md](../superpowers/specs/2026-10-15-enterprise-design-final.md) | Accepted enterprise design baseline and GB-scale acceptance gates (Section 9). |
| [2026-10-07-capstone-core-evolution-discussion.md](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md) | Secondary core-evolution discussion notebook. |
| [capstone-framework.md](../architecture/capstone-framework.md) | Four-layer architecture and current-run evidence contract. |
| [capstone-development-lifecycle.md](../architecture/capstone-development-lifecycle.md) | Development, cloud-dev, and release lifecycle norm. |
| [2026-12-15-full-history-opening.md](../reviews/2026-12-15-full-history-opening.md) | E1 on-demand history local and `dky3-*` deployment verification. |
| [2026-12-12-capstone-supervision-contract-handoff.md](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md) | Provider vs consumer boundary with sibling `capstone-supervision` project. |

## Archived

PR #747 撤回了[上下文试验](../superpowers/specs/2026-12-18-agent-turns.md)。保留[原始记录](../reviews/2026-12-18-gateway-observations.md)。

| Bucket | Contents | Notes |
| --- | --- | --- |
| [`_archive/2026-12/`](_archive/2026-12/INDEX-pre-harvest-2026-12.txt) | 7 archived topic files + `INDEX-pre-harvest-2026-12.txt` (1,202 lines) | 2026-12 harvest: 1 decision extracted to `DECISIONS.md`; 6 superseded historical records moved verbatim (`.txt` keeps original relative links intact). |
| [`_archive/journal/2026-12.txt`](_archive/journal/2026-12.txt) | `JOURNAL.md` entries from `2026-08` through `2026-10` (6,640 lines) | Cut cleanly before `## 2026-11-01`. |
| [`_archive/2026-10-26-pre-grid-source-state.txt`](_archive/2026-10-26-pre-grid-source-state.txt) | Pre-grid-source state snapshot | Historical transcript snapshot. |
