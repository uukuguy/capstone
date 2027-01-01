# Unified Enterprise Execution Implementation Plan

## 2026-12-27 · shared-agent 普通问答与国调 P0

[诊断](../../reviews/2026-12-26-agent-gateway-diagnosis.md)与[离线验收](../../reviews/2026-12-27-p0-verification.md)覆盖显式授权、按需先验、网关发现、每页准入、受限交付与历史复用。新增 Lean 决策对照、TLC 安全和停滞反例及双目录 MCP 回放。P1 先在内网核对同组版本的真实意图与时延，强化后续指令修订、批次依赖和同源跨进程预算。保留 Sample 02 双场盲测及电网专题原任务。

## 2026-12-25 · 电网振荡传播推演与汇报网页

- 归属 national-grid-cases 专业扩展，见[设计与分阶段验收](../specs/2026-12-24-grid-oscillation-report.md)。P0 工具基准已合入 #858。浙江 V4 为受限离线样本。
- [P0-G 全国底图](../specs/2026-12-25-grid-geography.md)由离线地理工具负责，`feat/grid-geography-p0g` → `dev`。验收全国双层分块、跨省裁剪和浙江、江西、安徽、宁夏、四川、河北、辽宁、北京离线浏览。后续 P1 核对真实模型覆盖、轨迹裁剪与三维联动。
- 2027-01-02 已完成八省区市离线缓存核查和受限样本本地归档复验。核查覆盖站线关联、分电压层连通性、坐标及参数缺项。现网授权与最新模型版本仍待核对。
- P1 以浙江为回归基准，优先选安徽验证异地模型。先确认求解和分发权限，复用已核验缓存，仅按缺项补取。验收指定源、推荐源、不可达分量、地形匹配及网页和压缩包回读，再扩展到其他省网。
- 省内独立推演和跨省联合传播分开验收。联合求解须核实联络通道、边界等值、统一运行断面及动态参数。后续验收原会话恢复、汇报与对比。文件服务、专业动态计算及 PMU 分别准入。

## 2026-12-22 · national-grid-cases 数据网关真实电网算例专业分析能力（长期建设）

将基于数据网关（r38 及后续版本）国调总线与 Atlas 的真实历史电网算例确立为 Capstone 的长期专业分析能力。双方边界：数据网关负责真实数据、模型构建、历史断面、算例版本与质量声明；Capstone 负责算例工作区、宿主制品桥、计算引擎（`grid-simulator`、`pypsa-model-authority`）、专业智能体分析与拓扑结果可视化，确保后续新增算例自动发现和使用、无需逐个适配。所有可判定准入、状态切换与交付绑定均接入状态机驱动与 Lean 4 / TLA+ 形式化验证执行链，严禁自行填充演示参数。

- **设计基线**：[数据网关电网算例接入与状态机可验证执行设计（P0）](../specs/2026-12-22-national-grid-cases-design.md)
- **P0 实施计划**：[数据网关电网算例 P0 实施计划](2026-12-22-national-grid-cases-p0.md)
- **前置归档参考**：`archive/20261222/case-workbench`（`618340180`）
- **负责范围与目的地**：`capstone-agent` / `capstone-app` / `grid-simulator` / `pandapower-domain-pack` / `pypsa-model-authority` / `pypsa-*-domain-pack` / `tools/harness_verification`；目标分支 `dev`；**P0（Tasks 1–8）与网关 r39 `station_equivalent`（`SGAI-AH4`，Task 9）已通过 PR #819 合入 `dev`（`18d074f45`，Kernel 零改动，Lean 4 9 定理 / 2,560 判定、TLA+ `GridCase.tla` GC1–GC6 6/6、全套聚焦测试与独立终审通过），`local-dev` 已重建并核验前后端同版 `18d074f45`**；待本机 r39 真实联调验收后进入 P1 拓扑着色联动。

| 阶段 | 范围与重点 | 依赖与边界 | 关闭所需证据 |
| --- | --- | --- | --- |
| P0-A 算例发现与形式化能力准入 | 授权实查 r38 三个算例工具契约并固化脱敏夹具；新增 `GridCasePolicy.lean` 与前后端生成判定表；合入并升级 `618340180`，支持按电网/类型/历史时刻筛选、三类算例（拓扑模型/局部实验/完整算例）区分与类 `IEEE-39` 打开 | 保持 Kernel 领域中立；默认 `allow_demo=False`；禁止补全演示参数 | `make check-harness-lean` 通过（7 定理 + 负向变体 + 前后端表一致）、`test_grid_cases.py` / `test_thread_model_workspace.py` / Vitest 通过、r38 脱敏夹具校验 |
| P0-B pandapower 与 PyPSA 计算闭环 | 宿主制品桥接入 `get_national_grid_case` / `read_national_grid_case`；接通 `grid-simulator` 导入计算；在 `pypsa-model-authority` 新增 NetCDF 制品导入与非优化交流潮流；支持输电断面复算；落地 `GridCase.tla` + 回放（GC1–GC6） | 机械操作零模型唤醒；复用 `Reference.lean` 回执复用与 `Reader.lean` 权威绑定交付；与 `IEEE-39` 零退化 | `GridCase.tla` 正反例回放通过、pandapower + PyPSA 权威导入求解单测通过、`local-dev` 对接本机 r38 实测拓扑/单线双引擎潮流/断面复算通过 |
| P1 电网拓扑与计算结果联动 | 打开算例自动联动对应电网拓扑；设备选择、量测查看、元件定位与上下游关联；通过 `gateway-element-map/1` 将潮流方向/功率/电压/损耗叠加至拓扑图；图选设备发起智能体分析；切换算例或历史时刻同步更新拓扑与计算上下文 | 依赖 P0-B；严格复用 GC3（切换零串扰）与 GC5（权威收敛绑定） | 拓扑自动联动与结果叠加组件测试、切换竞态与不收敛阻断验证、`local-dev` 浏览器实测截图 |
| P2 持续扩展专业分析能力 | 多时刻历史断面对比、潮流变化与瓶颈分析、运行方式调整与情景模拟、N-1 安全校核、PyPSA 优化调度与规划分析、自动兼容后续国调权威完整运行算例 | 依赖 P1；保持零逐个算例适配与 Authority 证据约束 | 按专题沉淀独立设计、权威复算验证与真实算例回放 |

## 2026-12-22 · shared-agent 新版推理执行链

用户指定在本地推进两级状态机及独立验证。依次实施会话只读对照、指令生效与交付绑定、修订隔离和调度、任务核销与判断视图、统一交付、基于反例的跨层验证和真实任务。每段同时检查正常、迟到、重启及权限变化。沿用下方指令级与会话级设计。[本地记录](../../reviews/2026-12-22-harness-verification.md)区分历史投影、模拟响应、实际模型和部署验收。

当前落实至[交付和来源切换契约](../specs/2026-12-21-harness-task-contract.md)第 22 节。时序报告现按选定成果、依据和可行下一步逐段核对，界面按本轮答复显示进展。已实现单项交付、跨轮拒绝后的分段复核、新凭据签发及回放。原始附件九轮及隔离服务重启后的继续已通过指定目标。已核对拒绝后的可见说明、指令导航以及未结问题在提交和恢复时的一致性。本地已在模型判断生效前检查测量依据。发现未绑定的十进制数字时，保留计算表和关联问题，等待复核。后续应在适用的应用或领域契约核对具体字段、单位和对象。继续核查无效条件、开放式解释和可支持的证据范围。把无读取、实际完成、语义质量和交付读回分别判定。扩大使用前继续核查多类任务与故障恢复。

## 2026-12-21 · shared-agent 推理执行链重设计

将[指令级 P1–P6](../specs/2026-12-21-harness-instruction-architecture.md)与[会话级实施顺序](../specs/2026-12-21-harness-session-architecture.md)并行评审。会话首项只读关联 Thread 事件、指令队列、工作修订和公开交付，列出无法证明生效或答复归属的记录。随后检查 S1–S9 及双存储对照，再接管明确操作和语义关联。七轮 WAMS 样例为拟验收项，尚未执行。

按[整体控制设计](../specs/2026-12-21-harness-task-contract.md)第 0 节调整实施顺序。先验证宿主生命周期及独立提交与重放检查，再接入调度和外部动作、语义和证据核销、公开交付及跨层验收。当前处于整体评审，未接管线上路径。

[任务契约架构基线](../specs/2026-12-21-harness-task-contract.md)已进入实施。已验证同一工作流内的原文位置、稳定身份、版本冲突、计划更换、缺口和重启。首轮可选来源引用只建立文字关联。下一步实施应用确认与风险触发的语义复核，覆盖目标纠偏、冲突和授权变化。不得因未关联标点或普通问答强制追加模型调用。

已实现受信应用显式传入只读计划的入口。内核按依赖派发，核销必做回执。SDK 回环验证首次模型请求前完成已选动作。开放式入口不预设计划。下一项检查同一首次判断中的要求覆盖、用户更正和新增要求，保留独立工作，避免用工具可用性代替意图。

已在本地接入原生回执与公开任务状态，验证宿主重启、工作进程退出、恢复后继续及旧结果隔离。接下来验证必做要求从准入到核销的连续性，以及依赖已明确时的宿主调度。原附件仅做历史日志回放，候选版本尚未进行模型全程对照。

[本地审计及对照](../../reviews/2026-12-21-reasoning-chain.md)已核对两轮真实工作日志与输出。先验证受限结果跨层传递，覆盖旧记录、恢复与读回。再扩展已确认要求的登记与核销。内网离线期间仅在本地研发。

按[重设计提案](../specs/2026-12-21-reasoning-execution.md)第七节分步验收。[有限模型与回放](../../../tools/harness_verification/README.md)已发现要求缺失的反例。下一步先关联工作修订、动作、判断需求与公开终态。重放缺数据时标记未知，不从调用次数猜测。

`research/reasoning-execution-1221` 面向 dev。主线为执行链职责、状态和调度重设计。形式化验证只承担其中的性质检查。先用真实内核重放错误交付，再确定如何登记任务要求、安排确定性动作、保留修复依据和发起判断。研究分支不改线上行为。

`fix/dky3-inline-bold-1221` 从 `6fd9564c1` 修正结构化答复中的行内加粗，验证折叠、展开、表格与字面量。`docs/inline-bold-1221` 向 dev 记录三区验收。dev 尚未采用该视图，保留修复来源，不引入独立功能分支。

## 2026-12-21 · shared-agent 附件计算与答复交付

`docs/attachment-replay-1221` 向 dev 记录原任务复跑。验收核对原始字节、模型配置、指令顺序、工具计算、正式答复和接口读回。只记录脱敏结论。保留原会话和私有数据。

`fix/dky3-delivery-1221` 从三区实际版本 `f03f6990b` 修复。三区和本机已验证 `6fd9564c1`。PR #807 向 dev 回流答复解析、恢复和文件计算。`docs/delivery-receipts-1221` 向 dev 同步恢复导入修正及[部署核验](../../reviews/2026-12-21-attachment-delivery.md)。继续排查重复运算与工具错误，保留原始会话。

## 2026-12-20 · shared-agent 三区候选验证

`fix/work-wake-activation-limits-20261219` 面向 dev。`f6581d0f2` 已部署 local-dev 与 dky3-dev，尚未合入。见[实测与限制](../../reviews/2026-12-20-dky3-dev.md)。验收须区分取数、状态回放和实际交付。优先复现工具参数错误重复、制品修订与恢复问题，再验证同口径多轮、目录查询、预览和直接生成 PPTX。`docs/dky3-dev-verification-1220` 只向 dev 登记运行版本和验证证据，核对来源连线后关闭。

## 2026-12-18 · shared-agent 业务决策与确定性执行

- PR #747 已撤回 #741–#745 的实现。dev 和 local-dev 已恢复试验前行为，非文档树与 6c9ad31e2 相同。保留[复测记录](../../reviews/2026-12-18-gateway-observations.md)。

- PR #748 已交付[研究复盘](../../reviews/2026-12-18-agent-execution-research.md)与[提案](../specs/2026-12-18-decision-execution.md)。
- PR #749 的[受控实验](../../reviews/2026-12-18-decision-replay.md)已结束。业务接口小样不能证明推理循环的变化。
- PR #750 已交付[四组短任务研究](../../reviews/2026-12-18-state-loop.md)。默认运行时未变。
- PR #751 已交付[跨修订实验](../../reviews/2026-12-18-long-work.md)和八条完整轨迹。
- PR #752 已交付注册电网求解、异步接回、缺项和三跳引用验收。
- PR #753 已交付[委托准入和进程恢复](../../reviews/2026-12-18-intent-loop.md)。
- PR #754 已交付[协作对齐 2.0](../specs/2026-12-18-alignment-dialogue.md)离线回放。正式协作交互延后。
- PR #755 已交付[状态驱动执行](../../reviews/2026-12-18-state-wake.md)隔离验证。
- PR #756 已交付[认知对象与决策视图实验](../../reviews/2026-12-18-cognition.md)。保留冲突误述反例。
- PR #757 已交付[内核 A 至 E](../../reviews/2026-12-18-work-runtime.md)。覆盖无聊天恢复、局部计划修订、慢分支并行决策和迟到结果隔离。
- PR #758 交付 [F 原生执行接入](../../reviews/2026-12-18-work-harness.md)。已通过真实 SDK 回环测试。
- PR #759 处理 [G 第一组对照](../../reviews/2026-12-18-work-validation.md)发现的重复找数和缺少工作索引。第二组仍发生重复回读。
- PR #760 保留跨决策材料、嵌套网关原件和读取字段位置。第三组在 23 次字段检查后超限。保留全部失败记录。
- PR #761 交付业务判断依据与按回执接续。实模与模拟源验证了分页和纠错。
- PR #762 交付以新材料和执行限制生成决策视图。实模回环通过，正式网关对照另行记录。
- PR #763 交付改令后重核独立成果。撤权、原件变化和迟到结果测试通过。
- PR #764 交付同轮交接判断与依据。缺少模型说明时也能恢复选择，正式网关试验单独记录。
- PR #765 交付核验后交接原请求。预览、已选读取和需审批三种模拟场景均按条件停止。
- PR #766 交付按原件判断重复检查。改令后回读、复核与换字段通过。
- PR #767 交付核准后发布关键进展。同次决策与会话回环通过。安徽原题尚未收敛。
- PR #768 交付主会话保留关键进展。主会话、断线重放、逐页历史与回放截图通过。真实任务仍有无效查看。
- PR #769 交付从原件生成读取位置和可选执行请求。内核、执行器和已签发原件回环通过。需要实模核对执行选择和原题收敛。
- PR #770 交付核对重大分歧的用户选择。旧版只读，不设倒计时。SDK、HTTP、数据库与主会话回放通过。默认仍待业务验收。
- PR #771 交付关联读取合并唤醒与确认接续。同目标和同一原件的读取等待收齐，独立冲突可先处理。重开存储只取回获准的旧判断。
- PR #772 交付交付问题、关联原件与同轮判断。问题按新材料重新打开，最终回答可同轮补记依据。前版真实改令与跨会话通过，日期确认后仍超预算。
- PR #773 交付把正式交付和判断放在一次决策中。选择和依据按成功回执绑定，改令优先。真实模型在合成来源上一次决策读取四页。
- PR #774 交付跨会话交接核验与首份读取进展。G10 原题失准、单日超限。实测接续跨日，选择后按指定日交付。
- PR #775 交付隔离执行器独立核验交接。原冻结记录在独立运行环境可核验。增加无数据库模块的测试。
- PR #776 交付把授权能力用途与适用条件纳入决策视图。模型根据发布目录自行选路。权限、原件和证据资格保持独立。
- PR #777 交付按选择接续同源异名状态查询。宿主核验已签发状态、终态和最新请求，严格解析一次交付。真实模型和合成来源验证等待与预览，G12 业务对照未通过。
- PR #778 交付区分已读取和本轮可见的材料。保留点选原件与未展示清单，五条轨迹重放。安徽分母候选进入最终判断，实模复测另记。
- PR #779 交付同一决策内核对返回集合。按签发范围核对集合、重数与顺序。保留原件和快照限制。合成对照完成，默认未变。
- PR #780 交付正式交付前核验带编号的判断。同一失败声明重放保留全部引用，修正提示与活动记录隔离被拒草稿。
- PR #781 交付按会话保留显式关闭协作对齐的选择。区分关闭和未设置，能力撤去时保留选择，现有默认不变。
- PR #782 交付判断依据适用范围。已通过局部回读、受限原件和混合判断回归。单题时延不作调度验收依据。
- PR #783 交付局部决策与条件等待。四回执 24 种顺序、冷恢复、重复发送及正式 SDK 等待交错通过。未切默认。
- PR #784 交付主模型发送前确认。发送前由宿主核对工作修订、租约、视图摘要和排队身份。两种写入失败时本机模型端零访问。
- PR #785 交付局部推理期间的独立执行。真实 SDK 和同步屏障验证已选依赖链与条件补救。改令、凭据变化、预算和权限均受控。
- PR #786 交付更正与交接中的未决操作核对。核对发送资格、未决工具和迟到回执，通过内核、正式执行器与重放检查。
- PR #787 交付补救路径可执行性与在途保护。通过 17 种顺序和暂停对照。内核、运行器、原生执行器及远端聚焦验证通过。
- PR #788 交付按工作进展控制纠错与受限交付。拒绝、改选、独立回执、交付前改令和可用原件均有回环验证。
- PR #789 交付复用回执和异常优先级。已验证重复命名、真实后继、新失败及不同授权接手。
- PR #790 交付工作区访问限制与诊断分离。原生执行器保留原始回执和诊断额度。九项视图检查、37 项诊断检查与执行器聚焦检查通过。
- `docs/work-control-verification` → dev。shared-agent 汇总[八项验收和实测范围](../../reviews/2026-12-18-work-runtime.md)。合入后关闭控制分支。
- `fix/work-wake-activation-limits-20261219` 交付能力激活独立唤醒视图（`reason: "capability"` 与 `work_view.activation`）及依据解除历史限制（已回答问题的旧限制自动清除与 `findings[].resolves` 校验）。内核 176 项、原生 SDK 322 项、`tool-discovery` 47 项、类型检查及 720 条交错复查通过。

### 2026-12-19 状态驱动执行的验收范围

| 阶段 | 实现与验证 | 保留边界 |
| --- | --- | --- |
| A 至 E | 认知状态、决策视图、推理与执行图、局部唤醒、恢复和改令进入内核。已验证冷重放和发送前许可 | 未决外部调用只按原请求核对。多节点所有权转移仍需单独验证 |
| F | [正式 Pi 与主请求池](../../reviews/2026-12-18-work-harness.md)已接入，本机显式开启 | 标准模式、深度研究和独立专业入口保持现有路径 |
| G | [业务和授权对照](../../reviews/2026-12-18-work-validation.md)有正例及失败样本 | 保留原题作回归。先核对范围、覆盖和证据，单次耗时及调用数的细小变化不触发修改 |
| H | 主会话关键进展、重大分歧选择、明确关闭及授权接手已有实现 | 持续协作的其余体验后置。默认模式未切换，云端和试用环境未发布 |

后续研发以可复现的工作状态错误或开放业务实质性失败为入口。先保存回执、修订、许可和触发条件，再构造与题目无关的回放。每次更改都要保留正常判断及独立行动的能力。

- `fix/atlas-observations` 、`fix/gateway-decision-context` 和 `fix/gateway-reference-preflight` 已通过 PR #736–#738 合入 dev。范围包括压缩预览、按授权读取建议、按物理分区证据停止重复探索。依赖当前任务的网关契约与不可变回执。
- `docs/atlas-regression` → dev。验收按[本机回归记录](../../reviews/2026-12-18-gateway-observations.md)逐轮核对口径、同源缺口、独立来源及拒绝虚构数值。范围限本机，保留副驾与 M4 原计划。

## Capstone Artifacts 内网统一交互制品底座（2026-12-14）

构建自有 `capstone-artifacts` 服务（`services/capstone-artifacts/`），引入 Apache-2.0 `open-artifacts`（`44d2bc7828b0dbbde7090afa3d6ab5f49dd596f8`）全部 9 类能力，打通主会话、工作台副驾与右栏「制品工坊」的一体化编辑、分级管理（简洁版/完整版/逻辑目录/防同名碰撞）与发布链路，保证纯 IP 内网隔离与数据零外联。

- **设计规范**：[capstone-artifacts 设计规范](../specs/2026-12-14-capstone-artifacts-design.md)
- **M1 实施计划**：[capstone-artifacts M1 实施计划](2026-12-14-capstone-artifacts-m1.md)
- **M2 实施计划**：[capstone-artifacts M2 实施计划](2026-12-14-capstone-artifacts-m2.md)
- **M3 实施计划**：[capstone-artifacts M3 实施计划](2026-12-14-capstone-artifacts-m3.md)
- **负责范围与目的地**：`capstone-artifacts` / `capstone-agent` / `capstone-app`；目标分支 `dev`；**M1（PR #696，`f80d471c`）、M2（PR #698，`82c9bd94`）与 M3（PR #700，`78dc96af`，macOS `capstone-artifacts` 门禁 `Run 49248593366` 4m21s 通过，13 项 Node / 12 项 Pytest / 83 项前端 Vitest / 174 项路由治理通过）均已合入 `dev`，未部署变更**；**M4 待用户确认后启动 `local-dev` / `dky3-*` 上线验证与旧「成果」分页替换**

| 里程碑 | 范围与重点 | 关闭所需证据 |
|---|---|---|
| M1 底座与安全闭环 | 上游固化、纯 IP 零 Cookie 隔离、零外联 CSP、RBAC 票据插件、增量 PostgreSQL/S3 桥、共存期「制品工坊」分页（`docs`/`slides`/`sheets`/`data`） | 离线镜像、纯 IP 零 Cookie、CSP 零外联、`viewer` 403、`canary_compatibility_guard`、多轮首屏无退化 |
| M2 全 9 类与副驾一体 | 全部 9 类启用、`artifact-editor` 副驾（单一焦点芯片 + 三类回执卡）、同名防碰撞、HTML 单文件一等成品与 `.md` 本地图片渲染、`成果 → 工坊` 转入 | 三通道共建热刷新、多轮同名不串版本、1440/1280/390px 零溢出 |
| M3 权威数据注入 | 数据探索（`reviewed-retrieval`）与电网分析（`pandapower`/`pypsa`）只读注入、Sources 溯源过期提示、GB 级有界切片 | 上游 `verified` 指纹不可变、过期提醒、GB 级切片不入编辑器全量内存 |
| M4 内网三泳道与替换 | `dky3-dev` / `canary` / `stable` 内网验收并合并替换旧「成果」分页 | 历史 `ProductRef` 100% 兼容、`account` 模式全端验证通过 |

## Capstone 三条演进主线（2026-12-12）

目标是让一项真实指令在中断后能继续，让结论可以沿授权来源复查，让不同宿主按同一版本契约接入。以本节管理后续交付。下方 R1–R4、C1–C4 是已有基础，旧的应用分支协作计划不决定本节顺序。

| 阶段与包 | 责任与依赖 | 交付范围 | 关闭所需证据 |
|---|---|---|---|
| 基础 E1 执行连续性 | App 与 Thread 服务，基于 C1 | 主会话并发提交、回执丢失、刷新重试、断流续读和切换隔离 | 相同请求仅产生一次执行。相同键不同内容被拒绝。刷新复用原请求，按水位补齐无重漏，切换后旧回执不污染新会话。实际模型和账本对照。 |
| 基础 V1 授权与来源 | 服务端复核适配器，基于 R1–R3 | 回放中复核授权、签认、来源修订、覆盖与资源版本 | 撤权和漂移阻止失效结果进入结论。未知覆盖不能证明全集。独立步骤按权限继续。内存与 PostgreSQL 回归及网关反例。 |
| 基础 K1 通用契约 | App 客户端与提供方，基于 C2–C4 | 公开入口、上下文、提案、回执、通知的版本基线和兼容矩阵 | 脱敏正反例、旧宿主兼容检查、未知版本安全失败、迁移和回退说明可复现。 |
| 深化 E2 长任务恢复 | Agent 与 Control，依赖 E1 | Instruction、Goal、Mission 恢复和跨会话显式续接 | 注入 worker 退出、API 重启、结果未知和用户停止。原 Attempt、授权和预算可核对，未决副作用不重放，独立任务继续，保存成果可取。 |
| 深化 V2 方法与结论 | Agent 与资源服务，依赖 V1、K1 | 方法候选、演练、签认、变更、失效、历史版本回查，结论到来源的依赖与局部重算 | 对真实版本化数据分别变更参数、来源、授权和依赖。受影响集合与全量对照一致，未知依赖扩大重算，失败保留上次有效版本及诊断。 |
| 深化 K2 独立客户端 | App 公共组件，依赖 K1、E1 | 从现有公共入口构建有版本的独立制品，提供客户端、Hook、面板与最小宿主示例 | 干净环境从本地制品安装，类型、样式、运行、取消与恢复通过。无私有 App 路径、凭据或隐式宿主依赖。验证降级，外部发布另行决定。 |
| 规模 E3 持续运行 | Agent 与 Control，依赖 E2 | 并发、队列、长时运行和故障恢复 | 按容量合同记录负载、持续时间、峰值、等待和恢复时间。无重复执行、丢失成果或越权续接。实际账户切换、刷新与重连实页验证。 |
| 规模 V3 真实专题 | 资源与 Authority，依赖 V2、E2 | GB 级分片和限量读取、真实网关专题、受控电网情景比较 | 分开核对存储、处理和上下文预算。实测中断续传、哈希、版本、逐项复核、局部与全量成本。正式模型和结果须有 Authority 证据。输入缺失只记缺口。 |
| 规模 K3 多宿主 | 提供方契约，依赖 K2、V2 | 在仓内两个独立宿主验证升级、回退、权限及宿主动作 | 固定旧版与候选版交叉运行，核对上下文隔离、通知顺序、确认只生效一次、失败回执与旧版本恢复。保留制品摘要与矩阵。 |

### 执行与验收

- E1、V1、K1 已合入。E1 和 K1 使用同一 App 检查。V1 单独运行提供方检查。见[基础阶段验收](../../reviews/2026-12-12-evolution-foundation.md)。后续持续验证真实账户及跨宿主升级。
- 深化阶段实现已通过 #682、#683、#684 合入 `bda6b002`。E3 的账户故障隔离与 K3 的双宿主验证通过 #687 和 #686 合入。V3 已实测文件续传、版本化样本、真实模型抽样和注册电网情景。见[深化交付与规模验证](../../reviews/2026-12-12-evolution-scale.md)。未声明的在线覆盖保留为未知。
- 2026-12-13 本地联合验证通过。原始指令在 API 更新后重试，回执、执行次数与有界读取的摘要一致。对同一资源核对撤权、局部重算和全量结果，三个客户端轮次均恢复原答案。隔离账本另外完成十分钟双提交试验。见[同一指令的跨版本复核](../../reviews/2026-12-12-evolution-scale.md#同一指令的跨版本复核)。
- 2026-12-13 E1 追加项已合入 #689。分页会话先显示最近一页，再按游标恢复历史。切换后忽略旧会话迟到的响应。复测需挂起可选绑定和第二页，核对首屏与最终消息顺序。见[多轮会话打开验证](../../reviews/2026-12-13-thread-open.md)。
- 2026-12-15 E1 第二轮由 `capstone-app` 负责，PR #715 已合入 `dev` `48bf52344`。切换复用工作区访问模式，首屏挂载前选定已有会话。分段计时、慢请求隔离、8 条历史消息顺序和定向 macOS CI 均已核对。后续可分开测量富文本、消息组件和布局提交。见[第二轮实测](../../reviews/2026-12-15-thread-open-round2.md)。
- 2026-12-15 E1 完整历史打开由 `capstone-app` 负责，PR #717 合入 `dev` `05c356765`。稳定样本全部历史、正文顺序与往返滚动通过，macOS 门禁通过。后续优化边界为有权限的长历史按页读取和传输。见[完整历史与滚动实测](../../reviews/2026-12-15-full-history-opening.md)。
- 2026-12-15 E1 渐进历史与主动定位由 `capstone-app` 负责，PR #719 合入 `dev` `5b4938603`。稳定样本最早一页及六类可选请求挂起时仍可滚动。第二页挂起时，成果可以直接定位尚未加载的原指令。[实测](../../reviews/2026-12-15-full-history-opening.md#渐进阅读与主动定位)。
- 2026-12-15 E1 按需历史由 `capstone-app` 与 Capstone Thread API 共同负责。PR #721 和 #722 合入 `dev`，交付来源 `77becf9d2`。验收覆盖静置只读一页、向上滚动直到第一条消息、跨过仅含附件的页、按所选指令读取执行明细和旧接口兼容。见[按需历史实测](../../reviews/2026-12-15-full-history-opening.md#按需读取长历史)。
- 2026-12-15 E1 按需历史部署验收完成。`local-dev` 与 `dky3-dev`、`dky3-canary`、`dky3-stable` 精确回读 `77becf9d2`。研发真实模型任务、共享库历史及制品摘要通过。部署与滚动回执见[内网部署复核](../../reviews/2026-12-15-full-history-opening.md#内网部署复核)。
- 2026-12-17 PR #725（`5511bff40`）合入提供方 HTTP 200 SSE 流中断自动重试与脱敏失败诊断，并在 `local-dev`（`:5174`）与 `dky3-dev`（`:5176`）验证通过，`dky3-canary`/`dky3-stable` 保持 `77becf9d2`；PR #727（`a7c449a45`）合入内网离线源码增量构建器（`deploy/intranet/incremental_build.py`）与轻量 CI 门禁瘦身。
- 剩余边界按输入分别处理。E3 的持续试验使用模拟执行内容，真实模型吞吐须另测。V3 在线来源的完整性依赖来源声明与合法签认。K3 只验仓内两宿主和共有接口，独立发行由发布决策触发。不得将上述证据扩展为生产容量、在线全集或外部应用验收。
- 每个包记录实现提交、定向检查、PR、实际运行环境、可复查回执、未通过项和恢复动作。分开记录已实现、已验证、已合入和已部署。一个阶段内所有包满足关闭条件才算完成。最后以同一指令从宿主提交到故障恢复、授权回放、结论更新和版本回退的贯通实测收口。
- 按[开发生命周期](../../architecture/capstone-development-lifecycle.md)和[企业资源设计第 9 节](../specs/2026-10-15-enterprise-design-final.md)执行。真实模型、数据库及浏览器验收不能用替身结果代替。容量缺口、环境限制和外部依赖保留为未验收，继续独立工作。应用业务签认、生产发布与消费者验收由各自所有者决定。

## 2026-12-12　Capstone 自身演进与应用分工

本清单只安排 Capstone 的工作。[应用契约交接单](../../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)供 capstone-supervision 自主评估。业务副驾、案卷、配方、审批、业务试点和部署不在 Capstone 排期中。提供方能力已验证与接收方已集成分别记录。

| Capstone 后续方向 | 在本项目内判断是否完成 |
|---|---|
| 执行连续性 | 同一指令重试只执行一次，事件可续读，切换上下文后不串用旧结果。 |
| 授权与可复核结果 | 失效授权、来源漂移、未知覆盖均有明确结果。精确资源版本可复查，未知依赖扩大重算范围。 |
| 通用契约演进 | 以本仓库测试和脱敏样例说明兼容性。破坏性变更先约定迁移与回退方式。 |

### SGAI 家族 UI 统一与副驾体验升级（Wave A–D）

**副驾跨会话显示**　`fix/copilot-visibility` 经 [PR #678](https://github.com/uukuguy/capstone/pull/678) 合入 `dev`。同一工作空间切换主会话保持副驾打开或收起。草稿、选段和场景引用按会话隔离。工作空间或身份变化时重新检查权限。

参照 `docs/design/sgai-family-ui-design-guide.md` 与家族设计体系收敛前端样式与副驾交互，按四波推进（目标分支 `dev`）：

| 包 | 状态与分支 | 范围与验收边界 |
|---|---|---|
| Wave A：SGAI Token 底座、品牌同源与五态语义 | 已完成（本地全量验证通过）· `feat/sgai-ui-copilot-wave-ab` | 新增 `sgai-tokens.css`（`--sg-*` 与 `[data-theme="dark"]`、五态 `.sg-badge--*`）；升级 `favicon.svg` 与共享 `KeystoneMark`；将 `--enterprise-*` / `--wb-*` / `--mm-*` 映射至 `--sg-*`。 |
| Wave B：统一副驾深度视觉与交互升级 | 已完成（本地全量验证通过）· `feat/sgai-ui-copilot-wave-ab` | 合并双层头栏、新增 `清空` 重置与上下文恢复、Enter 发送、默认收起调试区、场景卡片与五态回执徽章、左缘调宽、顶栏唤起与近场选区浮层、中等屏浮层与外部点击收起。 |
| Wave C：壳层对齐与全局 `⌘K` 增强 | 已完成（本地全量验证通过）· `feat/sgai-ui-copilot-wave-ab` | 深岩青 `--sg-rail-bg` 双态侧栏（`220px ↔ 56px`）、统一 `56px` 毛玻璃顶栏、可选兄弟系统入口插槽、`⌘K` `role="option"` 无障碍与副驾/紧凑栏命令。 |
| Wave D：数据导图 SVG Token 化与遗留样式收口 | 已完成（本地全量验证通过）· `feat/sgai-ui-copilot-wave-ab` | `GatewayMap.tsx` SVG 硬编码色值迁移至 `--sg-*`、焦点实体色带与连线中点胶囊、检查点/调试/认证样式与极小字号治理。 |

**C4 补充验证通过**　[PR #666](https://github.com/uukuguy/capstone/pull/666) 合入 `271a135a`。即使模型回复缺少有效操作，用户也可在侧栏选择线路、定位、恢复，无需重新提问。165 项本地回归、macOS App 1943 项及构建 6m15s 通过。已在 5174 复核两条路径。

**C4 统一副驾已合入**　[PR #665](https://github.com/uukuguy/capstone/pull/665) 合入 `ec54c921`。任务和电网模块共享侧栏，支持固定引用、明确确认、操作回执和独立会话。164 项本地回归、macOS App 1942 项及构建 4m26s 通过。local-dev 已规范重建，隔离实页验证任务进度和线路定位。[接入方式](../../RUNBOOK.md#嵌入式副驾和重复取数)。

**C3 随时唤起的副驾已完成**　PR #662 合入 `62aaf996`。工作空间支持侧栏直接提问、引用选区、收起续行与调试。简报审读作为可选示例。42 项本地回归、1930 项 macOS App 测试及构建通过。[使用说明](../../RUNBOOK.md#嵌入式副驾和重复取数)。

**C2 嵌入式副驾定制与通信已完成**　PR #660 合入 `5d791208`。宿主可自定义局部界面、编辑快捷草稿并接收版本化状态通知。[接入示例](../../RUNBOOK.md#宿主如何定制副驾)说明三种入口。70 项回归、真实模型断流和窄屏实页通过。独立制品分发仍待决策。

**C1 会话恢复隔离已完成**　基于 R4，PR #658 已合入 `4c7b2c52`。通用副驾校验 Thread、指定 Work 和 Run。67 项测试通过，真实指令丢回执后只启动一次。已在 local-dev 重建后复核历史与文件。主工作台入口不变。下一候选为主会话区的指令重试和刷新恢复，待核对实际路径。

下表保留已实施的评审工作。历史专题仅作为技术对照，不自动生成新任务。

## 2026-12-12　从探索到可复核交付

以[设计与代码评审](../../reviews/2026-12-12-capstone-design-code-and-strategy-review.md)为范围，沿用[四层架构](../../architecture/capstone-framework.md)与[企业资源合同](../specs/2026-10-15-enterprise-design-final.md)。按下列依赖顺序实施，修复、上线和业务签认分别记录。

| 包 | 状态与依赖 | 交付与验收 |
|---|---|---|
| R1 外部应用可信执行 | PR #651 合入 795aef02，local-dev 真实文件与恢复通过，冻结轨迹身份已由 R3 修复 | P0-1 至 P0-4、P1-1 至 P1-3、P2。真实宿主命令与事件恢复、PostgreSQL 提案并发与重试、完整契约与来源修订、分段轨迹、时间画像、受限临时存储。用评审反例、存储双实现、实际副驾与真实网关结果核验。 |
| R2 专业答案保证 | PR #652 合入 d2f81c8f，本地 183 项和 macOS 定向检查通过 | P1-4。核对混合指南、无状态发现、失败工具与真实模型读取的保证级别，跑专业准入回归。 |
| R3 方法复用与逐项复核 | PR #653 合入 af01c550，[服务端适配器](../../guides/reviewed-retrieval.md)已在两种存储验证，新宿主已回放并下载版本化资源 | 用已选择的步骤形成可追溯方法，重新授权、回放与签认。关联版本化资源、关键结论及报告，比较局部更新与完整重算。核对局部失败与续行。跨用户业务复核由接收方自行安排。 |
| R4 专题验证 | PR #654 合入 c096cd8e，[技术试点](../../reviews/2026-12-12-capstone-review-implementation.md)已核对，人工用时未测量 | 已用抽蓄、迎峰度夏历史样本检查缺口和口径。人工用时及业务漏算率留给采用方评估。缺少模型输入时只列出缺口，情景对照必须经正式 Authority。 |

## 数据导图收口（2026-12-04）

PR #579 合入 `9a98d7a6`，画布修复 PR #580 合入 `8b09fb59`。两个 macOS 定向门禁通过；local-dev 重建、目录折叠、搜索与来源、指标关联、窄屏焦点和 Vivaldi 刷新通过。跨会话 1008 节点及增量提示已观察。Session A 在 22 次不同搜索调用后取消，调用次数原因留作独立诊断；本轮没有重跑。部署身份和验证范围见[版本台账](../../status/VERSION-CONTROL.md)。

## DeepSeek Flash 薄上下文与校验器收口

PR267 合入 `774a49f5`。薄上下文作为可选配置接入 dev。注册 case14 的未缓存输入在单组对照中下降 56%。报告和同 Work 追问样本的总耗时上升，因此默认关闭。真实 DeepSeek Flash 候选交付了正式证据表和独立 HTML，原生正式答复异常外壳的线程落盘回归通过。[定向验收与开关](2026-11-25-deepseek-flash-thin-context.md)。

PR266 合入 `989cab73`。Harness 支持从可信源恢复历史校验、对照候选处理器、核对发布与回退字节，已用实际 DeepSeek Flash 私有归档演练。规则发布继续经 dev PR。[规则审查与回退](../../harness-rule-review.md)。

四批优化前的 dev 回退标签为 `dev-pre-qwen-integration-20261125-b78924c1`。本轮未切换常用 5174 或 5274 隔离试验运行来源。

## 持续任务上下文与三级执行（backlog）

用户选择顶层机制，Mission 自主选择子会话数量及委派机制。交付范围、依赖与真实验收见[系统设计](../specs/2026-11-21-continuous-task-context-design.md)及[工作计划](2026-11-21-continuous-task-context.md)。首包为自由 Instruction 的持久上下文。

## Durable task context and user decisions

Accepted design. Ordinary instructions, Goals and Missions share a versioned
task context for continuation, recovery and authorized handoff between sessions.
Keep the original conversation durable and link to exact messages and executions
for inspection. Restore from the structured record and read the original
conversation on demand.

The record carries task identity, revision, current user direction and
constraints, completed and open items, defects and blockers, exact result and
evidence references, the execution binding and recovery position, and explicit
user decisions. Each execution records what it delivered and what remains.
Continue from the admitted version and preserve earlier versions for replay.
Cross-session access requires an explicit grant. Authority references retain
their owners, versions and admission rules.

Execution completion and user acceptance are independent. A review can record
findings and propose next steps. The user can accept, redirect, pause or stop
the task. New instructions can continue work after execution completes.

First delivery slice: recover an interrupted Mission organizer review through
its original Control binding. Verify the saved result and any required sources
before settlement. Retain unresolved items and honor user pause and stop.
Acceptance requires an interrupted live review, recovery under the same binding,
and proof that user stop prevents automatic continuation. Shared task versions
and cross-session handoff remain subsequent delivery work.

### Mission organizer recovery accepted

PR #176 merged at `01f7a07c`. Scoped macOS CI `44674377200` passed in
3 minutes 34 seconds. An isolated live fault interrupted the real review
after the native result was saved. Control settled the recovered reply
under the original binding and retained the interruption. The PostgreSQL
tests cover repeated and concurrent processing, pause, and cancellation.
The live receipt is in `runs/mission-organizer-recovery/live.json`.

The next package defines the versioned task-state contract and its first
consumer. User acceptance remains an explicit decision.

### Goal, Mission and cross-session continuation

Goal publishes its latest Attempt outcome with the current Work, objective,
plan, step and review references. An automatic step or a later user direction
can read the preceding Attempt. Mission publishes the current Control revision,
its plan revision, organizer condition, unfinished tasks and versioned delivery
and verification records. An organizer can read its preceding Attempt after a
restart. Neither projection adds a user action between steps.

From a settled source, copy the continuation reference and paste it in another
session in the same workspace. Write the new instruction on the next line.
For a Mission, copy the reference from its status panel to select the Control
revision as well. The application freezes the Work and Attempt revision, the
optional Mission revision, and the source event boundary when it accepts the
command. The new execution can read the versioned state and the original
public execution records, including admitted output references. Authority and
material access continue to use the destination's grants and current-run rules.
Later instructions can continue from the destination Work. The source
conversation and its delivery records remain in their original session.

PR #186 merged at `f9edde5e`. Scoped macOS CI `44801937892` passed.
The live receipt records the original and new files and both versioned workflow handoffs.


### Shared task-state contract and first consumer

Owner is the enterprise application. The existing Attempt `TaskContext`
continues to freeze Work identity, model selection and resource grants.
The durable task-state revision records delivery and unresolved work. Reuse
the existing Work, Attempt and Control ledgers for writes and replay. A
second writable task ledger would require duplicate settlement and recovery.

The projection has a stable task reference and an immutable revision reference.
It links each completed item, unresolved item, defect or blocker to the
execution and exact admitted sources that support it. It carries the latest
explicit user direction and decision separately from the execution outcome.
An execution can finish with open items. A task with no recorded user decision
has an undecided acceptance state. Keep original messages and replies in
the existing event ledger and refer to them by their exact coordinates.

Start with same-Work continuation after an ordinary instruction. In the
transaction that settles its Attempt, commit a task-state revision with the
outcome and admitted references. On the next instruction, resolve the last
committed revision in that Work and freeze the selected revision in the
new Attempt. Preserve it on retries and use the existing authorization checks
when resolving an underlying reference. Older Work can start from its first
newly committed task-state revision. Historical messages remain available.

Acceptance for this slice requires a real instruction that saves a usable
result and records an uncompleted item, a second instruction that uses the
exact saved result and changes direction, and recovery from the same task state
after restart. Test exact binding, duplicate terminal writes, stale revisions,
missing reference authorization, and independence of execution completion and
user acceptance. Then add Goal and Mission adapters and explicit cross-session
handoff. PR #186 delivers those adapters and the shared user-facing projection.

### Ordinary Work task state accepted

Product presentation correction. The task-state record supports recovery and
handoff. Show material open items, defects and blockers below the answer that
reported them. Ordinary replies need no status prompt. Users can send another
instruction directly. The conversation has no routine approval action.
Previously recorded decisions remain available in the ledger. Mission results
can be used when available. Only the step that requires a missing input,
permission or business decision must wait.

PR #178 merged at `36380406`. Scoped macOS CI `44702425603` passed.
A real enterprise follow-up changed the draft label and preserved an unresolved
signed-source requirement. The existing conversation settings displayed
the report and recorded the user's decision against the exact version.
The decision left the original report intact and started no execution.
The PostgreSQL checks cover stale decisions, command replay, restart,
and state persistence after a recorded worker exit.

Goal should project its admitted plan and review from the Work ledger.
Mission should project its admitted tasks and deliveries from Control.
Cross-session continuation needs a version-bound grant from the owning
application. Each adapter must preserve its existing reference admission.

## Retire the separate research mode

PR #174 merged at `db141b0a`. macOS CI 44650512239 passed. The composer no
longer sends a research-mode selection. A legacy field can be read during
command replay and never selects a separate execution mode. The real local
test submitted the legacy field, saved and downloaded the requested native
file, and checked that the formal answer gave the result without an internal
mode banner. Receipt: `runs/research-mode-retirement/live.json`.

Ordinary instructions, Goals and Missions are the supported execution paths.
Use discovered evidence and gaps to guide further research within those paths.
Historical research reports and saved session records remain readable.
The separate research rollout and direct-delivery plan are closed.


## Recover Mission child delivery after worker exit

Owner is the Control Agent adapter. PR #172 merged to dev `0c6a68fc`.
Control accepts a recovered single-task delivery through its original
delegation when the child ledger proves the original start command and
a recovered answer. A previously observed interruption remains in history.
An eligible Mission verifies the saved delivery and queues the resulting
organizer boundary. Pause, cancel, deadline and required reference checks
still apply. Organizer Attempt recovery remains a separate settlement path.

The scoped gate passed 298 backend and 95 App checks locally. macOS CI
44639210986 passed. The real native worker saved a child file before a test
fault blocked the terminal reply write. The Mission verified the recovered
answer and file under the same delegation generation and Attempt. The file
download matched the original bytes and SHA-256. See
`runs/mission-child-delivery-recovery/live.json`.

## Keep independent files available after delivery fails

Owner is the shared agent runtime. PR #170 merged to dev `6ca5d471`.
Try all independent files before retrying an unavailable transfer. Verify byte
length and SHA-256. Record a separate diagnostic for a file that fails verification.
A failed Attempt with saved files has a partial outcome and a formal reply with
the saved file count. The App keeps the verified files available for download.

The scoped gate passed 662 backend and 150 App checks locally, plus macOS CI
44528279753. A real native model run created two files. A separate process used
the actual native receipts and injected corruption in one read. The second
file was retained with matching content and hash. The formal failure reply is
covered by the Harness regression test. Local receipt:
`runs/independent-artifact-delivery/live.json`.

## Recover briefing table overflow

Owner is the Capstone native presentation renderer. PR #168 merged to dev
`49444e8d`. Focused macOS CI 44516985397 passed.
When the default table and explanation layout does not fit, the renderer
checks a side-by-side or adaptive stacked layout in the same template. It
retains the source rows, visible explanation, font sizes and page count.
The receipt records the adjusted page. Content that cannot fit still returns
the bounded overflow diagnostic without publishing a substitute file.

The original saved briefing input reproduced a table requiring 3.27 inches
in a 3.25-inch frame. The new renderer produced ten slides from the same
input and assets. Page eight used a side-by-side layout. The deck was opened
and the adjusted page was inspected. The focused local gate passed 95 checks.
The deployed renderer returned successful PPTX and PDF receipts. Local record:
`runs/presentation-layout-recovery/deployed-receipt.json`.


## Keep follow-up instructions available after Goal review stops

Owner is capstone-agent and capstone-app. PR #166 merged to dev `c1e86a6e`.
A paused, waiting or terminal Goal permits a new ordinary instruction in
the same conversation. The instruction uses the normal input and artifact
contracts. Its outcome leaves the earlier Goal plan, review and execution
budget intact. Active execution and review still use their existing admission
rules. The Goal panel makes saved-result review and a new instruction distinct.

The reported case had two completed planned steps. The final review did not
cover every required criterion. The composer then hit the legacy Goal control
guard. The fix admits the new instruction independently of that review.
The reader sees distinct reasons for missing criteria, unsupported references
and invalid next-step instructions. Execution limits sit in the settings
disclosure. Local verification passed 267 backend checks and 213 App checks.
Scoped macOS CI 44505934884 passed. The blocked follow-up was accepted once
in the original Thread, preserving the Goal at two admitted Attempts.
The native run later stopped at the no-progress guard. It had saved the HTML
report and slide specification. Both report bytes and slide dependencies
were read from the original ledger and verified. The standard renderer
produced and rendered the 10-page PPTX. The report retains open analysis
limits. Local receipt: `runs/goal-followup-user-session/delivery.json`.
Follow-up engineering should preserve independent artifact delivery when
one requested render or continuation stops making progress.


## Reconnect recovered native delivery to Goal and Mission review

Owner is capstone-agent. PR #164 merged at dev `6861df87`. The recovery transaction
updates the workflow only when the interrupted Work revision, Attempt and
frozen Work context still match. The same transaction saves the public reply
and verified products. The ledger keeps its original interruption event.

A planned Goal passes the saved answer and product references to the regular
step review. Review selects the exact next instruction or admits completion
against all acceptance criteria. The review prompt distinguishes the next
executable step from requirements for final acceptance.

An explicitly bound Mission origin Work can restore its delivery so that
Control can admit an existing pending organizer review. Control still owns
the binding, its review budget and acceptance. Recovery of a delegated
child or an interrupted organizer review requires its own settlement path.
Changed Work state, user pause and newer execution keep the workflow
unchanged while the recovered delivery remains in history.

The local gate passed 615 backend checks, 150 App checks and type checking.
PostgreSQL checks covered a Goal that proceeds to its next planned instruction,
a paused Goal and one admission of an existing Mission review after recovery.
Scoped macOS CI 44500563439 passed. A real-model Goal recovered its first reply
after a fixture-only terminal write failure, ran the second planned instruction
once, and completed acceptance with two verified files. The report gave a sum
of 71. A canonical rebuild from dev preserved the completed Goal and both
download hashes. Local receipt: `runs/native-workflow-recovery/live-goal.json`.


## Durable native receipt lookup after executor restart

Owner is capstone-agent. PR #162 merged to `dev` at `561df5ee`.
Scoped macOS CI 44495574558 passed. The authenticated Pi task
status read can use the saved terminal receipt when the live record is absent.
The lookup checks the stored request hash and task and executor identity.
The worker validates the parent Attempt from its frozen binding. The same
private artifact read verifies the retained file against its saved digest.
A receipt with an unknown outcome stays unchanged. The restarted host does
not recreate an event cursor or execute the instruction again.

The HTTP regression covers a fresh host with the same receipt storage, wrong
parent identity, missing terminal receipt, authentication, and the file bytes.
The focused local gate passed 603 tests with 33 conditional skips.
The real model completed Attempt `attempt_fff6b0339cb43271`. The protected
read returned the same receipt hash and the same 19-byte file after the
executor process restarted with the same configuration. A separate read
across an executor identity change was rejected. Local receipt:
`runs/native-durable-receipt/after-restart.json`. A canonical rebuild from
the merged dev checkout passed and returned the same hashes.


## Native delivery recovery after a recorded worker exit

Owner is capstone-agent with the capstone-app conversation view. PR #160
merged to `dev` at `cef82ba4`. Scoped macOS CI 44462572461 passed.
Recover an ordinary
native reply and its files from the completed receipt bound to the original
Attempt. Check the recorded worker exit and receipt identity. Verify and save
the file bytes before appending one delivery event under the Attempt row lock.
The original interruption remains in history. The conversation displays the
saved reply under the original instruction.

The local isolated fault injection blocked the normal reply write and file
publication for one test Thread. The configured Provider finished native
Attempt `attempt_871a3b662da37d32`. The worker recovered its reply and published
`native-delivery-proof.md` with the exact expected bytes. The API read back one
recovery event and the file hash matched the saved descriptor. Focused checks
covered two recovery writers, corrupt transfer, a running owner, and the
conversation projection. Local receipt:
`runs/native-delivery-recovery/live.json`. The same reply and bytes were
read again after the canonical local rebuild from `dev`.

The section above records durable receipt lookup after executor restart.
Follow-up acceptance covers the evidence and review contracts for professional,
Goal, and Mission results.


## Native recovery observation after interrupted contact

Owner capstone-agent with the capstone-app status view. Branch
`fix/native-owner-recovery-observation-20261119` targets `dev`. A worker can
read a terminal status from the executor already bound to an overdue Attempt.
The task identity, parent Attempt, executor identity and owner token must match.
If the original worker renews contact during the lookup, the result is discarded.
Missing or unreachable tasks remain unknown. Terminal native status can appear
in the conversation without advancing or settling the parent Attempt.
Scoped macOS CI 44442555748 passed and PR #158 merged to dev `f612dcc6`.
The read-only observation matched the real native receipt for Attempt
`attempt_c708f442ff68ed09` and found one artifact. After a canonical dev
rebuild, the original formal reply and published artifact were readable.
The confirmed-exit delivery path is recorded in the section above.


## Attempt ownership and heartbeat recovery

Owner capstone-agent with the capstone-app status view. Branch
`fix/worker-interruption-reply-20261119` targets `dev`. A missed heartbeat
records visible status while retaining the current owner. The Attempt row lock,
owner token and running phase govern writes. Only a recorded exit for the
current owner allows failure settlement. Confirmed recovery preserves saved
products and rejects old writes. An exact repeat of a terminal commit is safe.
Acceptance covers a real missed-contact run, PostgreSQL concurrency, compatible
stored Attempts and reply restoration. Scoped macOS CI 44436940120 passed and
PR #156 merged to dev `afe26f91`. The real Attempt `attempt_bf48b3d11e676082`
remained under the same owner after an injected overdue heartbeat. It saved
`owner-proof.md` and one terminal reply. The same records were readable
after the actual dev rebuild.

## Session Goal planning and execution

Owner capstone-agent with capstone-app. Branch `feat/session-goal-planning-20261119`
targets `dev` from PR #152. The main Agent plans and reviews in the same session.
Harness executes one admitted instruction. Mission can coordinate multiple Agents
across sessions. The Goal plan, stage results and accepted references survive
refresh. An invalid review can be retried without executing the saved step again.

Acceptance requires real planning and two distinct instructions, exact first-step
product delivery to the second step, per-criterion acceptance and diagnosis of a
terminal write failure. The rebuilt local runtime completed two real instructions and four acceptance
criteria. The second step read the first step’s exact saved source. The next
action is to use the accepted dev flow for business feedback. PR #153 passed
scoped macOS CI and merged to dev `8861d4ae`. After a canonical rebuild,
the completed Goal and report remained available.
[Implementation plan](2026-11-19-session-goal-planning.md).


## Dedicated enterprise workspace entry

Owner capstone-app. PR146 merged to dev `68857937` after scoped macOS App
CI `44236252574`. The first Task 5 slice uses the approved prototype and
shared conversation components. It adds a dedicated route, read-only Thread
recovery, and separate layout preferences. Local acceptance covers real
submit and stop, product reading, refresh without duplicate commands, and
screenshots at 1440 and 390 pixels. The remaining Task 5 scope stays open.
[Implementation plan](2026-11-18-enterprise-workspace-entry.md).

## Mission registered skill equipment

Owner capstone-agent with capstone-control. PR144 merged to dev `f22ea11c`
after focused macOS CI `44229048684`. Real acceptance covers exact registered
skill selection and load, a verified saved product, rejection of an unknown
version before plan mutation, and generation 2 at the same frozen skill version.
[Implementation plan](2026-11-18-mission-registered-skills.md).

## Mission versioned business resources

Owner capstone-agent, with capstone-control and capstone-app. PR142 merged to
dev `8d402bed` after focused macOS CI `44223654353`. Delivery covers immutable
resource versions and destination Work read grants. Local acceptance verified
exact source bytes in the first delegation and in generation 2 after published
replacement. An invalid version was rejected before the plan changed.
[Implementation plan](2026-11-18-mission-versioned-resources.md).

## Mission conversation — local acceptance complete, 2026-11-18

Owner capstone-control with agent/App adapters. Branch feat/mission-foundation-20261118
targets dev38a9e77f. [Delivery boundary](2026-11-18-mission-conversation.md): rough
intent creation, progressive Task planning, bounded organizer reviews and registered
task equipment. Actual child-product content must drive the next planning decision.
Source941afaee passed same-input real model acceptance: one submission, two Tasks,
two automatic reviews, unchanged source identity and actual measured products.
All three current criteria are met; final user acceptance remains separate.
91 Control/485 backend/200 scope/94 App checks pass. Scoped macOS CI and actualdev
integration are the remaining closeout steps; their final receipt is
`runs/mission-conversation-20261118/closeout.json`. Skill/resource equipment
adapters are deferred and reject unsupported grants. Existing material grants stay
under their current contracts. No cloud/demo release is requested.

## Durable instruction admission — accepted, 2026-11-18

Owner capstone-agent; accepted PR140 merged into dev38a9e77f.
[Implementation boundary](2026-11-18-durable-instruction-admission.md)
maps Thread command transactions, Harness lease/cancel checks and native stdin
transport.416 backend,123 scope,198 App and8 Node checks passed. Real model/product
tests covered direction changes, refresh, delivery uncertainty on stop and constraints
retained in later turns. Scoped CI44156164744 passed266seconds. Actual dev rebuilt
and verified; final receipt runs/durable-instruction-admission-20261118/closeout.json.
PR138/139 are also accepted; the candidate entries below are historical records.

## Conversation intervention — combined reader local candidate

Implementation branch feat/execution-details-20261117 (capstone-app, destination dev)
reuses the process/answer components in one right-panel tab. 158 focused App checks
and typecheck pass; canonical rebuild/final browser checks are in progress.
Next finish local reader acceptance; durable instruction admission is still pending.
No CI, integration or cloud acceptance is claimed.

Owner capstone-app with capstone-agent/harness admission dependencies; destination dev.
Design branch docs/conversation-intervention-20261117 starts from accepted PR137
merge4e81c5f6. [Design](../specs/2026-11-17-conversation-intervention-design.md)
and [delivery boundary](2026-11-17-conversation-intervention.md) record user decisions:
reuse main conversation, combined right-panel execution/answer reader plus products,
compact composer status strip, durable boundary-admitted instructions and distinct
Goal/Mission ownership. Planning only; no runtime or CI acceptance claimed.
Next: extract/reuse current execution reader and verify manual history retention;
enable concurrent send only after durable admission and cancellation tests pass.
PR137 final acceptance is retained in runs/control-runtime-views-20261117/closeout.json;
the following candidate entries are historical, not outstanding PR137 integration.

## Control runtime views — active, 2026-11-17

Owner capstone-app. feat/control-runtime-views-20261117 targets dev dc6ada7b.
[Plan](2026-11-17-control-runtime-views.md): three perspectives in the existing
Control sheet, stable board selection, fixed-prefix event reads, runtime task
lanes and exact Control-event diagnostic links. Agent trace reconstruction and
the full workspace shell remain future slices. Local types and 85 App checks,
123 scope checks pass; candidate5174 browser and real event navigation are next.
No new CI approval, merge or candidate deployment.

## Control persistent events — accepted, 2026-11-17

Owner capstone-control; capstone-agent owns the HTTP adapter.
PR136 merged dc6ada7b; tested41db18f5, product4db1fb1a.
[Plan](2026-11-17-control-events.md): atomic events and bounded scoped reads,
stable source identities and explicit incomplete legacy coverage. This is the
backend foundation for runtime lanes and linked diagnostics. 65 focused checks
including PostgreSQL pass; macOS CI44080297410 passed in135 seconds. Actualdev
canonical rebuild/imagebb1799d6 and scoped read smoke of six old Goals passed;
no execution commands, states unchanged. Source branch closed; cloud/demo unchanged.

## Control task board — accepted, 2026-11-17

Owner capstone-app; PR135 merged into dev a7fb27d4, product 3ff3f515.
User accepted task board, runtime lanes and diagnostic trace perspectives.
[Plan](2026-11-17-control-task-board.md): first connect real Goal/Task data and
existing session/product navigation. Keep uncertain commands and version boundaries.
74 App/types and 143 scope/graph tests passed; macOS CI44073188596 passed.
Actualdev canonical rebuild and 5173 real Goal/Thread navigation passed, with
zero execution commands. Source branch closed; cloud/demo unchanged.
The full workspace shell remains later work.

## Compatible session restoration — accepted correction, 2026-11-17

Owner capstone-app, fix/compatible-session-restoration-20261117 targets dev58782e03.
Newest15 inspected Threads contain task-style history; selected=new hid it behind
the welcome view. [Plan](2026-11-17-compatible-session-restoration.md). Default
restore now respects scoped reading/drafts/pending requests, then prefers continuous
conversation or latest task history.137 App/types and191 governance pass. PR133
merged6714d223 after exact-head macOS CI44034580886; canonical actualdev rebuild
and5173/Vivaldi historical restoration pass, original snapshots/pins unchanged.
[Acceptance](../../reviews/2026-11-17-compatible-session-restoration.md). Only
docs/compatible-session-closeout-20261117 remains for control closeout. Never
convert records or start execution while reading.

Accepted future backlog, not active implementation: inventory important old records,
explicit conversion preserving lineage/products/evidence and byte-level replay,
settle in-flight/uncertain requests, retire old writers, account for remaining
archives/readers, then remove deprecated compatibility. New-session v2 and content
mode are separate axes. See the shared evolution notebook for the accepted direction.

## Persistent workspace navigation — accepted in actual dev, 2026-11-17

The user rejects the prior symptom-only acceptance. Selection must update only
sidebar highlight; the navigation DOM/list/scroll remain mounted while content
switches. Owner capstone-app, fix/persistent-workspace-navigation-20261117 targets
dev from3ef7d5b2. [Plan](2026-11-17-persistent-workspace-navigation.md).
Cold-preparation DOM identity and post-auth catalog regressions failed first;
Queued wheel/route99→87 also failed before persistent scroll handling.132 direct
App checks/types and190 scope checks pass. PR131/head6eb7c637 passed macOS
CI44026102168 and merged into8d5fa71d. Actualdev canonical rebuild/imagef3bb77d2,
readiness/identity/cache maintenance and real5173 strict DOM/coordinates/100px
scroll probes pass: row mutations0, catalog GET0. Vivaldi passes four switches;
original10 pin IDs and saved products remain. Only docs/persistent-navigation-
closeout-20261117 records final control acceptance; final own receipts stay ignored.
No cloud/demo or backend behavior change. This supersedes metadata-only acceptance.

## Session sidebar stability — earlier metadata-only correction, 2026-11-17

Owner capstone-app; fix/session-sidebar-stability-20261117 targets dev in the
initialized historical-input-receipts worktree. Existing5173 reproduces10→3→10
pinned rows during navigation. Durable pins remain intact; component-local
older-row metadata is lost on remount. [Plan](2026-11-17-session-sidebar-stability.md).
Acceptance: cold/warm switching preserves resolved rows/order and shared scroll,
namespace isolation and removed-row invalidation; real existing-browser trial,
focused macOS CI and actualdev integration.399f90f3 passes125 App/types,145
governance and canonical rebuild. Five candidate cold/warm browser switches retain10
pins and order with correct headings; screenshots inspected. PR128/head4ff09235
passed macOS CI43941305783 and merged into actualdev f818d2e9. Actualdev canonical
rebuild/readiness/identity/cache maintenance and repeated5173 switches passed;
original10 exact pin IDs remain equal. Only docs/session-sidebar-closeout-20261117
control acceptance targets dev. Final own CI/merge/HEAD receipts stay ignored.
No backend or Authority behavior change.

## Control delegation — accepted in dev, control closeout, 2026-11-17

User goal: 完成阶段二. Owner capstone-control; consumers capstone-agent/capstone-app.
[StageB plan](2026-11-17-control-delegation.md) delivers persistent Goal/Tasks,
public Agent delegation, fresh-Thread original-resource handoff, versioned
revocation/idempotency and exact user acceptance. Agent still owns each Work's
autonomous Attempts. StageA remains integrated through PR125/dev4f511d46.

PR126 merged87e780df after final-head0529e059 macOS CI43929754196 passed127s.
183 focused backend/governance and71 App checks plus types passed. Real
two-stage original-byte downloads, explicit browser acceptance, browser creation/
refresh, stage-boundary native-worker restart, API restart, pause/resume/revise/
cancel/exact replay, delegation budget and active-single deadline stop passed.
Failed native-input and CI configuration trials remain recorded. Direct source
review found/fixed active expiry; independent reviewer tooling could not start.

Actual dev87e780df canonical rebuild passed readiness, API/three-worker identity
at image2c105d56 and scoped cache maintenance. Existing5173 restored both accepted
Goals/exact products, four original downloads, control/budget/deadline states,
the bound phase2 conversation/report after refresh and all10 original pins.
Candidate5174 stopped; implementation branch closed after ancestry/PR checks.
[Acceptance](../../reviews/2026-11-17-control-delegation-local.md).

Only canonical control closeout remains in docs/control-delegation-closeout-20261117,
owner project-control, destinationdev, acceptance docs-focused macOS CI/PR and
actualdev graph/clean-state receipt. Final own commit/merge receipts stay ignored,
so this does not start another documentation cycle. CI is authorized directly.
No successor implementation is selected; stagesC/D and cloud/demo are unchanged.

## Agent goal mode — locally accepted, dev PR pending, 2026-11-17

Owner capstone-agent/capstone-harness, consumer capstone-app. Branch
feat/agent-goal-mode-20261116 targets dev in the initialized historical-input-receipts
worktree. [Approved design](../specs/2026-11-16-capstone-control-design.md) and
[stage-A plan](2026-11-16-agent-goal-mode.md) define acceptance: explicit autonomous
Work goals, bounded continuation, pause/revise/cancel, durable recovery and saved
products verified with real models. Local acceptance covers controls, two-Attempt
execution, exact historical bytes, API/worker restart, budget stop and saved products.
[Evidence](../../reviews/2026-11-17-agent-goal-mode-local.md). PR125 targets dev;
CI43905965730 passed an earlier head. User authorized direct focused macOS CI.
Next: current-head checks and merge, then actualdev runtime/control verification.
Cloud/demo unchanged. Control delegation,
shared task boards and external triggers remain dependent future stages.

## Durable workspace pins — active, 2026-11-16

Owner capstone-agent/capstone-app; branch fix/durable-session-pins-20261116,
destination dev. User requires backend persistence after repeated apparent pin
loss. Ten original pins survive under the old browser origin and all ten Threads
exist. [Design](../specs/2026-11-16-durable-session-pins-design.md) and
[plan](2026-11-16-durable-session-pins.md) cover PostgreSQL state, additive legacy
import, explicit unpin tombstones, error retention and cleanup protection.
Product981ddc3d passed86 backend/83 App checks,272 governance checks, final
canonical rebuild47cc7638, exact original-pin recovery across two browser origins,
API restart and independent review. [Acceptance](../../reviews/2026-11-16-durable-session-pins-local.md).
Next: one approved focused macOS CI and PR integration. No CI is approved.

## Project-control clean closeout — approved, 2026-11-16

Owner project-control tooling, branch fix/project-control-clean-closeout-20261116,
destination dev. User approved the optional ignored live-state sidecar. Preserve
the committed offline snapshot and all9 pending acceptance/control corrections;
refresh current HEAD/Git graph through --live without changing tracked files.
The [design](../specs/2026-11-16-project-control-clean-closeout-design.md) and
[plan](2026-11-16-project-control-clean-closeout.md) define finite acceptance:
merged through an approved scoped PR, both worktrees clean, source branch retired,
existing browser graph current, final self-merge receipts in ignored runs only.
No application/runtime/deployment behavior changes. The final delivery state is
proved by Git/PR state and runs/project-overview/closeout-receipt.json; no further
tracked edit is required merely to describe this package's own commit or merge.

## Recoverable long-task capability — accepted locally and integrated, 2026-11-16

User goal: 建立可恢复的长任务执行能力. Owner capstone-agent/capstone-harness;
destination dev. [Proposed capability design](../specs/2026-11-16-recoverable-long-task-design.md)
defines bounded executor authority, durable recovery boundaries, safe retry and
whole-chain acceptance. User approved the design. Implementation branch
feat/recoverable-long-tasks-20261116 targets dev in the initialized
historical-input-receipts worktree. [Implementation plan](2026-11-16-recoverable-long-tasks.md).
PR120 is merged as44abf3c5 after approved macOS CI43806396571 passed116seconds.
It closes captured-file recovery only. Native termination, restart reconciliation
and whole long-task acceptance remain open. State machine70beeab3, HTTP renewal6abb3aa9, blocked-output guardbd1a16bc and
idle reaperf577d6f0 have focused local evidence. Real worker SIGKILL now produces
automatic native stop, idle ledger interruption and stale-write rejection without
public Thread reads. Distinct continuation read143 original bytes and delivered
a verified2340-byte report; Vivaldi refresh preserved incomplete draft and report.
Candidate6c4c87d9 passed API restart and6.268s outage with the same attempt.
Candidate44fc1293 passed executor restart to typed unknown outcome without
readmission, then exact240-byte draft continuation and2944-byte report. Cleanup
uncertainty keeps capacity reserved; expired tombstones remain expired.
Candidate40ddb637 fixes pinned UID cleanup and exact terminal receipt retries.
Current real cancellation cleared four processes, retained the28-byte draft and
admitted no final.583 scoped PostgreSQL checks passed/33 skipped;94 context
checks passed/1 skipped. Focused macOS gate prepared at014e6733.
PR121 merged as00999b8a after the one approved macOS CI43839482466
passed240seconds (583 focused/271 governance checks passed; skips recorded).
Actual dev rebuilt/image46c1b66d; new explicit attempt read the28-byte cancelled
draft and wrote a verified1425-byte report, without old wait/final replay.
Actual dev browser refresh retained the original source and new report;
independent read-only review found no clear actionable defect. Control-document
PR122 merged as2cc689af after separately approved macOS docs CI43845523515
passed62seconds. Actual dev is synchronized, both delivery branches closed, and
runtime remains source00999b8a. No successor package or cloud/demo release is
implicitly selected. Final own-merge receipt and graph snapshot are recovery
metadata; do not open an endless CI cycle to record their own commit identity.
The single approved CI run is consumed; any documentation PR that starts CI
requires fresh explicit approval. No release/Linux scope. [Evidence](../../reviews/2026-11-16-recoverable-long-task-local.md).

## Worker interruption product recovery — integrated, 2026-11-16

PR120 integrated this file-recovery slice into dev44abf3c5 after explicitly
approved macOS CI43806396571 passed116seconds. Its historical source branch
is no longer an implementation stream; retain its exact refs until branch
retirement checks finish. Native lifetime recovery now belongs to the active
recoverable-long-task package above. The following records its local evidence.

Owner capstone-agent; branch fix/worker-interruption-products-20261115 targets
dev. Real SIGKILL verification: lease expired to interrupted and stale renew,
event and completion writes rejected. Native execution nevertheless completed
independently; its late final file did not enter Thread products. Published
draft stayedrunning and was omitted from next instruction's historical inputs;
real follow-up confirmed it could not read the retained draft.
Repair boundary: reuse existing incomplete-capture sealing in the atomic lease
reaper and admit interrupted attempts' terminal files into the same-Work history.
Preserve original bytes and running events; do not import late native results.
Acceptance: memory/PostgreSQL regression, stale fencing, real recovery reading
and Vivaldi restoration passed for candidatef0976baf. API/three workers share
8952043d after canonical rebuild. Fresh interrupted draft28bytes/hash preserved,
new instruction read it and delivered recovery report; existing Vivaldi refresh
passed. Native task was stillrunning and was manually cancelled in the probe;
automatic orphan-execution stop needs separate lifecycle design and remains
open at that baseline. Later file-recovery integration is recorded above;
the new long-task package has no CI approval yet.
[Evidence](../../reviews/2026-11-15-worker-loss-product-recovery.md).

## Harness cancellation/restoration verification — 2026-11-15

Owner capstone-agent/capstone-app; existing normal-conversation acceptance,
not a new runtime feature. Evidence branch docs/harness-cancellation-acceptance-20261115
delivered to dev and is closed; shared-agent owns control closeout. Real running-tool cancellation
reachedcancelled in observed0.548s; incomplete draft preserved; distinct follow-up,
API restart and existing Vivaldi refresh restored correct terminals and exact
files.24 focused tests including PostgreSQL passed with no skips. No runtime
change. [Evidence](../../reviews/2026-11-15-harness-cancellation-restoration.md).
Evidence integrated through PR119/devfffc881e after separately approved macOS
docs CI43723280469 passed111seconds. Source branch closed; recoverybcde2615
preserves drafts. No runtime change or new deployment; worker crash/expired
lease verification remains a separate unmet acceptance item.

## Historical input delivery receipts — integrated, 2026-11-15

Owner capstone-agent/capstone-app; branch `feat/historical-input-receipts-20261115`,
destination dev. User approved the [receipt design](../specs/2026-11-15-historical-input-receipts-design.md).
Acceptance: exact acknowledged delivery, durable idempotent receipts and existing
execution-detail restoration, without asserting analysis or product derivation.
Canonical rebuild and real two-turn continuation passed. Two exact delivery
receipts restore in the existing Vivaldi tab after reload; seven downloads and
CSV totals31/62 verified. Local focused gate104 backend/73App and types passed.
Approved macOS historical-inputs CI43704515136 passed149seconds; PR117 merged
5798dad6 into actual dev. Source branch closed; recovery52561c4c preserves root
drafts. Actual dev rebuild, same-image identity and default Vivaldi/5173 two
receipt/seven-download restoration passed. Documentation/control
closeout completed through PR118/devd718050c; separately approved macOS docs
CI43708007107 passed125seconds. Both source branches are closed; recovery
69739de9 preserves final drafts. No active successor is selected. Runtime remains
verified5798dad6; no cloud/demo update or release acceptance is recorded.
Evidence: [local verification](../../reviews/2026-11-15-historical-input-delivery-local.md).

## Resource range reading — active implementation, 2026-11-15

Owner capstone-agent/capstone-app. Bounded uploaded-resource reads and durable receipts are accepted in dev through PR115/f185c080, tested6f5605d4. Approved focused macOS CI43686809091 passed229seconds. Actual dev canonical rebuild and default5173 report/source restoration passed; API/three workers share image5517fe25971f. Real1,077,936,128-byte upload, model12288-byte sample, exact report/source recovery and source hash passed. [Plan](2026-11-15-resource-range-reads.md), [design](../specs/2026-11-15-resource-range-read-design.md) and [acceptance](../../reviews/2026-11-15-resource-range-local.md) retain exact evidence. Source branches are closed with recovery worktree/stashes preserved. Closeout PR116 is merged at e0fc951e after separately approved macOS docs CI43689071826 passed77seconds. All source branches are closed; the actual dev checkout and control graph are synchronized. No active successor implementation is selected. Full processing checkpoints, sharded indexes and remote scale acceptance remain separate unmet requirements.

## Structured result row references — 2026-11-15

Owner capstone-agent/capstone-app; accepted into dev dc2aa71a through PR113, source acc3bd30. Accepted [design](../specs/2026-11-15-result-row-selection-design.md) and [implementation plan](2026-11-15-result-row-selection.md). Exact rows and columns flow through existing professional Work admission, frozen historical input and report sources. Real IEEE39 selection, model analysis, corrected report comparison/adoption and refresh/session recovery passed. Approved macOS CI43650887728 passed in 212 seconds. Actual dev canonical rebuild and App5173 report/source recovery passed. PR114 integrated closeout at51fc1cc1; separately approved docs CI43678586237 passed130seconds. All implementation/design/closeout branches are closed; recovery worktree and drafts preserved. [Measured evidence](../../reviews/2026-11-15-result-row-local.md). Package complete; no cloud/demo promotion. GB locator sharding remains unimplemented and oversized indexes reject explicitly.

## Independent workspace research — 2026-11-14

Owner: enterprise application interaction research. Branch: `research/capstone-app-workspace-20261114`, based on dev `9c855eb2`; first research commit `128f778b`.
Scope and evidence: [code mapping](../../capstone-app/2026-11-14-code-mapping.md).
Destination: reviewed design conclusions to dev. Acceptance: entity mapping, exact object references, instruction scope and a real validation slice.
Current implementation: runtime source `a65b35b6` provides fixed paragraph indexes, persistent jobs, bounded parsing, local-selection admission and existing preview/composer integration. The temporary local-dev candidate passed three real-model turns, independent material identities, exact retry, original-file digest preservation and Vivaldi refresh restoration. `7ef73be1` also verifies retry and execution after source deletion. Evidence is in the research worktree `runs/paragraph-validation-20261114`.
Next: scoped dev PR and control-draft integration. This package is not merged; no CI approval or cloud/demo release exists. Independent review remains unavailable; keyboard-only and unsent-draft coverage, GB-scale chunk processing, hard parser memory isolation and source I/O deadlines remain open requirements.

## Accepted release return to dev

Goal: return the accepted source release and its control record through dev's PR.
Architecture: reuse recorded full release verification only when the exact annotated
product-version tag is origin/main, the proposed head contains that source, dev's
base is its ancestor, and all later changes belong to existing control paths.
Keep main and explicit-release gates full. Any missing proof or product delta
uses normal classification. This enforces the existing proportional-gate rule;
it does not add a product execution path or infer deployment from a branch.

- [x] Add Git-fixture regressions in tools/tests/test_ci_scope.py: accepted return,
  lightweight/missing/wrong tags, missing main, divergent base/head and product
  changes or renames after the tag. Verify the positive case fails first.
- [x] Implement the proof in tools/ci_scope.py; select existing governance gate
  only with complete Git proof, preserving main/release behavior.
- [x] Scope/governance checks:270passed/3skipped in8.42s; independent review found no important issue. Doctor/link/whitespace are repeated at the final freeze.
- [x] Reconcile source acceptance, exact deployment identity and current branch
  state in the dev-owned register/graph; inspect the actual page.
- [x] Frozen7b4081e6 accepted through PR106 at20b6cbc0; approved macOS
  governance CI43570026586 passed118seconds. Actual dev canonical rebuild,
  default App1.1.0 and8new/47historical product hash checks passed.
- [x] Final release acceptance records integrated through PR107 at0d682556;
  separately approved macOS docs CI43571511523 passed.
- [x] Preserved historical documentation and9design originals integrated through
  PR108 at9c855eb2; separately approved macOS governance CI43573233405 passed
  in118seconds. Actual dev synchronized,22document paths match the candidate,
  and the temporary branch is closed. Final post-merge control snapshot is local
  metadata, retained without another self-referential CI/commit cycle.

## v1.1.0 首轮发布CI补修

PR105首轮43559147625的Linux在28并发背压检查连接重置，3306通过/224跳过/1失败；
macOS47分07秒后SDK654通过/1固定轮询失败，本轮不计发布接受。fcc55dbc修复TCP backlog5与既有256连接预算不一致；
3308完整后端、160定向、类型、实际Linux60轮、真实续接12.27秒和8新/47历史工件hash通过。
153d19ae将SDK测试固定轮询替换为公开结果等待/事件同步，受控400ms对照先红后绿，655项本地通过，生产JS未改。
首轮已结束，无旧任务待取消；补修未推送，第二次双平台完整CI需单独批准，预计45–60分钟。

## 2026-11-14 v1.1.0发布基线（用户指定）

用户要求重要tag并合入main，版本明确为v1.1.0。候选release/v1.1.0基于已收口dev8d97596c，
版本与锁3690e8ff已准备，59f1411b修复完整门禁16项类型问题；全局类型与直接调用方检查通过。
04f127e4完整本地check-release退出0（26分56秒），正式App构建及真实续接/历史文件hash通过。
86599cf1仅补齐CI正式App构建及合同检查；main PR、macOS/Linux发布CI和tag待逐次CI明确批准。
发布说明见[范围与兼容](../../releases/v1.1.0.md)。不部署cloud/demo，不改local-demo；
发布通过后版本与修复通过受保护PR回流dev，保持控制台账归dev。

## 2026-11-14 PPT与研发分支已收口

PR104已合入dev8d97596c，第二次定向macOS CI43496930369通过4分08秒；
受检b089faa6与合并树一致。首次清理预算用例失败、600ms注入复现和测试补修均保留。
PPT默认国网、模板库与选择、冻结源包/PDF、渲染器身份、执行统计及直接调用方已归dev。
旧PPT和引用研究仅保留原SHA归档/恢复标签，工作树及未提交文档不变；当前无活动研发分支。
剩余引用出境投影归设计待办，不新增DR运行链；不自动推进IG2–IG4或研究实验。
实际dev规范重建后的任务/产品恢复、47条下载摘要及默认App实页通过，云端和demo未变。
详见[收口回执](../../reports/2026-11-14-presentation-integration.md)。以下段落记录过程边界。

## 2026-11-14 已批准的 PPT 集成与引用研究归档

用户批准将已验证的 PPT 模板库、默认国网入口、同源 PDF、执行统计和直接调用方
增量合入 dev；当前候选 29c0ce72 基于 b4992b94，本地定向检查通过；最终ddc3df02规范重建与真实四轮/47条下载摘要通过，
尚未批准 CI 或合入。保留 dev 的发现、上下文、退役和 Hook 修复。
引用研究无独立运行实现：唯一组合试验已移植到当前轻量链并通过。原 2bd086af 已归档，
剩余出境投影与真实引用闭环进入核心演进设计待办，不保留活动研究分支。
详见[核对回执](../../reports/2026-11-14-presentation-integration.md)。旧段落记录当时边界。

## 2026-11-14 分支归属审计（不扩展功能实施范围）

依据[分支归属报告](../../reports/2026-11-14-branch-ownership-audit.md)，当前只有PPT综合候选
等待按功能切片进入dev；其中演示文稿、执行观察和App维护分别归现有模块，不整体合并旧历史。
引用执行研究按用户此前决定独立暂停，归核心演进笔记，不进入本主线交付清单。
Research Model只有R1–R5设计，R0是历史实验：设计与证据保留为研究待办，不保留空实施线。
旧Work草稿PR50已关闭，当前Work与native归dev；旧模板实现已由dev承接，增量归PPT候选。
已合入、等价吸收及明确撤回的旧分支均保存精确恢复引用；不把改分支名当作代码集成。
本次只核查归属与整理引用，不自动实施PPT或R1，也不启动CI；IG1接受条件保持不变。

## 2026-11-14 架构改进与旧包退役（本轮已收口）

按[实施计划](2026-11-13-architecture-improvements.md)推进资源事务、状态投影、
附件生命周期、共享状态转换、真实任务性能量测、架构文档及pandapower运行归属迁移。
候选b5356998包含锁外分块写入、迟到重复确认、附件读取取消和PostgreSQL增量投影。
87项后端检查、168项App检查及类型通过；1.078GB真实HTTP往返验证通过，
详见[资源验证](../../reports/2026-11-13-resource-projection.md)。
上述实现及分页、预览总预算、工具按需发现和旧发行包退役已通过PR101合入dev0616023f。
获批macOS CI43443261387通过1分58秒；实际dev规范重建、默认App5173、真实任务恢复和
成果下载哈希通过。最终回执、代理规则及控制文档已随PR102合入4b857ac9，
文档macOS CI43473293838通过2分08秒；此处记录合并后回执，不为自身状态循环启动CI。
IG1整体接受与云端资源规模仍开放，
不转IG2–IG4。每次新增CI仍需明确批准。

## 自由探索与按需帮助（2026-11-08，用户授权持续推进）

按[设计](../specs/2026-11-08-adaptive-investigation-guidance-design.md)复用现有会话与任务记录，不设固定向导。

| 包 | 状态 | 依赖 | 接受条件 |
| --- | --- | --- | --- |
| IG1 | active：独立评审REQUEST CHANGES，需整改 | 六技能2badb1ee及其7ea164de依赖 | 406c7d7b原技术验证保留；按[评审](../../reviews/2026-11-08-session-skill-scope-independent-review.md)修排除传递、内容身份与恢复，再做实页验收，不关闭 |
| IG2 | planned | IG1接口稳定 | 新会话可编辑示例；草稿保护、无自动业务扫描、现有实页验收 |
| IG3 | planned | IG1、IG2 | 建议绑定证据与范围版本；用户发送才执行、过期不误用、真实继续 |
| IG4 | planned | IG3 | 调查连续、改向和局部恢复；旧返回隔离、真实刷新与成果复用 |

当前用户指定先local-dev连接“三区研发”；无CI授权，不推送或合并触发CI。

2026-11-07：网关动态能力与专业动作分解已由PR98合入dev9689c434。分段契约两轮复验完整读取31→0；未知规模超预算和分页/采样混淆在本例纠正。跨指令精确能力上下文复用、实际生产执行与性能接受仍待验证；不以研究分支替代主线交付。见[复验](../../reports/2026-11-07-gateway-sectioned-contract-recheck.md)。

2026-11-07 用户将“引用与执行过程原语”指定为独立创新研究。
研究在 reference-execution-research 专项工作区推进，不属于本主线交付清单，
不阻塞实际开发，不自动合入 dev，不更新现有开发部署。接受的局部成果另行评审集成。

2026-11-03锁竞争补修：PR91收口后，真实PG单/双槽位复现行锁释放后无新唤醒而停等。
8dd51d0b增加匹配待执行状态确认，100项线程/租约检查及类型/独立审查通过，本机候选重建通过。
补修经独立批准的macOS CI41629449461通过3分05秒，PR92合dev7ad2529a；
不重复模型任务，不变更远端部署。见[补修回执](../../reports/2026-11-03-capacity-wake-followup.md)。

2026-11-03用户优先选择执行可靠性与跨会话并发。按[已接受设计](../specs/2026-11-03-execution-reliability-and-session-capacity-design.md)
及[实施计划](2026-11-03-execution-reliability-and-session-capacity.md)推进。
复用已有批次预检、观察复用、表格与报告校验；补大观察预算失败的可执行恢复，
以及native有界槽位和等待中立即取消。候选在feat/execution-capacity-20261103，
产品b7dd440c通过PR91合入dev c3a0c472；macOS定向CI4分02秒通过。
本机411项Python/216项App、真实双会话/继续读取/等待取消及最终页面刷新通过；
实际dev规范重建与历史产物哈希保持。睡眠失败另存，不算性能依据；远端部署不在本轮范围。
见[验收记录](../../reports/2026-11-03-execution-capacity.md)；研发服务器保持断开。

2026-10-31当前切片：按用户确认的边界移除网关业务工具名、提供方名和工具集名的
执行分支。具体实例由当前发现结果及返回动作取得；任务状态与ready视图分开处理。
见[动态绑定设计](../specs/2026-10-31-gateway-dynamic-bindings-design.md)、
[实施计划](2026-10-31-gateway-dynamic-binding.md)和
[验证报告](../../reports/2026-10-31-gateway-dynamic-bindings.md)。PR81已合入dev
61ec56c6，规范本地重建、目录CSV和视图读取/恢复验证通过；目录任务模型往返20轮，
性能仍待优化。云端/demo未更新，不关闭企业研究分析模式的独立交付。

2026-10-30收口：用户批准默认轻量链直接调用模型，LLM请求池与独立分析池仅留显式
实验；工具并行、计时、制品即时发布保留。ad03a4b2已实现，定向220通过32跳过，
App58通过，类型与doctor通过；真实本地重建验证和PR71合入dev仍待完成。
后续产品方向为[企业数据研究分析](../specs/2026-10-30-enterprise-data-research-analysis.md)，
按[问题驱动多轮研究路线图](2026-10-30-enterprise-analysis-roadmap.md)推进。
研究任务结果必须由用户明确接受；这项后续模式尚未实现，不以本轮集成宣称完成。

2026-10-28当前切片：用户批准并已实现轻量链/DR执行节点共享的程序化工具组合与
语义数据包。逐调用授权、契约、来源回执与事件保留；不同节点显式交接，缺失可选
语义字段记录unknown，不拒绝整个可用包。并发保存和取消真实Python子进程已验证。
新Vivaldi会话实测两次北京一周分析、DR资料→报告和后续包复用；后两消费者网关
调用为0。60Node/133Python及类型检查通过，独立审查的重要问题已修正。
详见[设计](../specs/2026-10-28-tool-composition-design.md)、
[实施计划](2026-10-28-tool-composition.md)与
[真实验证](../../reports/2026-10-28-tool-composition-validation.md)。
PR71集成待必需开发CI；不把本地功能验证当作整体提速或云发布接受。
历史记录：曾采用逐指令选择。该模式已退役。

2026-10-26 历史交付：统一智能体循环曾包含研究模式切换。该模式已退役。
取消新建会话分类选择；过程记录根据实际 Thinking、工具与已接纳任务组织事件切换。
实现候选在 feat/unified-agent-loop（PR67）：271d752c、2b67b2e3、6f61185f。
针对性 Python190、graph/SDK133、App41、类型检查通过；本地真实验收及dev整合尚待完成。
下一步：同一 Vivaldi 页面验证简单查询不建图、后续周期升级复用来源、停止与新指令隔离、刷新恢复。
再记录端到端耗时、完成dev入口验证及控制图同步；不运行无关专业全量或发布门禁。

2026-10-26已整合切片：PR62/64将Thinking与本轮状态、按实际执行选择视图、逐指令资源、
原生会话模型退出和有界失败诊断合入dev。华北10W+源元素、连续业务五份文件、57/56
站内元件图及主5173刷新恢复通过；source视图保留精确原始筛选，不作为电气等值。
一次华北模型构建在质量检查返回数据及构建缺口，无数值结果。此项不关闭下文独立
grid-analysis新Profile和组合业务验收。见[源图计划](2026-10-26-grid-scale-view.md)及
[真实验证](../../reviews/2026-10-26-grid-scale-source.md)。云端/demo/main不变。

2026-10-25研发校验校准：产品尚在定型，按修改部分和直接消费者执行定向检查，
复用源码与契约未变的已通过结果；不在每次迭代、PR或控制文档更新时重复完整专业应用、
求解器和发布套件。明确发布、基线或实际跨层契约变更时再执行相应广域验收。
检查必须记录耗时并有终止上限；范围选错应修正范围，不以长时间等待作为必要质量成本。

2026-10-25用户约束：统一会话整合继续推进，按本轮实际执行分别突出thinking、通用工具链、
业务任务规划。企业研究质量节点默认记录缺口并放行，依靠多轮用户反馈逐步对齐；电网节点
按专业客观契约严格交接，但修复重试必须有界。重试允许有理由的重复调用，不能一概拒绝。
同一链按节点能力选择校核政策，保留权限、来源、证据及必要持久化硬约束。
共享systematic-debugging方法和诊断工具已按
[已接受设计](../specs/2026-10-25-unified-conversation-diagnostics-design.md)实施。
本地真实验证贯通直接回答、通用工具、业务取数和同一Work显式选择注册模型计算；
停止后新指令不续跑旧任务，诊断记录可复用已有产物并保留缺口。
实现与本地验收详见[验证记录](../../reviews/2026-10-25-unified-conversation-diagnostics.md)；
dev整合、云端部署及旧整链性能验收分别记录，不以本切片覆盖旧未完成事项。

2026-10-22当前校准：规划策略属于共享执行层，应用/Pack仅适配授权能力、来源、领域约束与交付。App1.13/Pack1.11先验证研究入口，电网/复杂聊天未接通。原始请求235939三路并行64.165秒，但218.375秒按failure收口、无报告，不通过146秒（145.914727秒）基线。步骤号和标题行计量已修订，282项App检查/类型通过；独立复审未完成，无Git/cloud/demo变更。以ROOT最新RESUME和编排修复记录为恢复入口，不继续采用旧263.896秒口径。

2026-10-17当前纵向切片：按[持续工作会话计划](2026-10-17-continuous-work-session.md)细化Task 2–6。
优先组织对象、阶段任务、指令过程制品（含失败）、显式引用及用户按需多次发起的任务级交付。
标题栏仅呈现这一主链路的状态，不作为核心能力替代；交付不是会话结束或默认文字总结。

> For agentic workers: execute this plan task-by-task, with review and focused verification after each task. Use the applicable implementation and review skills. Do not treat the design prototype as production code.

**Goal:** 在保留已有业务能力和数据的基础上，将专用与通用执行接入同一个长程自主组织机制。

**Delivery line:** 原Pi成果已通过PR #31合入dev db167184，后续沿dev执行，产品方向为企业自主执行；Pi是底层生态，不是长期产品分支。
已发布对话应用在main维护，后续研究按具体问题开短期分支。

**Status:** 实施契约修订中。Demo1/Demo2是外部说明与评测实例，不是本计划的应用开发任务。
所有限制须遵循[持续推进审查](../../reviews/2026-10-16-enterprise-progress-constraints-review.md)：局部失败不默认终止任务。
执行前须闭合[边界审查](../../reviews/2026-10-16-enterprise-scenario-boundary-review.md)及此前协议评审问题。
wire协商、对象CAS、命令生效与检查来源采用[协议决定](../specs/2026-10-16-enterprise-protocol-decisions.md)。
2026-10-16前置离线基线：Pi工作树doctor、43项既有协议/研究测试及SDK离线探针通过；
仅完成基线采集，不代表Task 1完整执行桥已实现。

**Architecture:** 复用Thread服务/事件/worker、HarnessRuntime、ResearchController及专业执行和投影。
新增Work目标关联、无模型TaskContext、原生资源及通用成果能力；应用选择Profile，Pack/Authority保留业务语义。

**Tech Stack:** 现有Python/FastAPI/PostgreSQL/私有对象存储、Pi SDK 0.84.4、React/TypeScript/Vite；不新增第二套框架。

## 全局约束

### 2026-10-21活动修正：忠实编排与执行路径

当前执行入口：[整链契约修复计划](2026-10-21-graph-execution-chain-repair.md)。
653.118秒/119响应取消已判定机制验收失败；用户已明确要求贯通整条链，
按完整节点契约、结构化结果准入、语义判断与拒绝/恢复/交付状态推进，不再用局部通过代替完成。
112412小任务199.794秒已交付且实际引用字节一致，P/A提案需手工兜底，严格链未过。
活动修正增加原child结束前的提案校验反馈，保留累计预算/用量、未知原请求恢复及不可变版本；
先完成该接缝的源码复核和真实提案链，再启动完整同输入基线比较。
正常契约小任务120512已通过typed记录、父显式评估与确切版本摘要复用；完整121539仍在653.573秒取消未交付。
实际completed漏槽记录先结束行动、后在评估拒绝，导致恢复绕路；活动清单新增父settlement前完整record纯预演。
该预演已独立复审并部署52e5/8a97，181JS/52Python和33部署源码检查通过，真实模型待验收。
两个graph上下文hook把未变摘要/输入映射每轮移到尾端的问题已复现；活动修正为共享稳定位置，
新状态或版本仍即时更新，保留工具配对、压缩恢复及exact请求守卫，不据此宣称Provider提速。
用户当前验收为完整应用、真实并行子编排、忠实任务步骤/工具/状态和不过大回归的总耗时；
报告可用并说明限制即可。执行图仅为内部实现，取消面向用户的内部图示要求，主视图展示
任务目的和真实执行展开，内部ID/图版本等放诊断详情。补取消终态叠层及精确步骤区间，
不以新增父模型逐节点用量契约或高质量报告扩大当前门槛。
聚合CSV的84项数值核对通过不等于交付或性能通过；并行零分支是本轮模型选择父级连续图，不解释全部耗时。

- [x] 盘点Git与保留恢复引用；原文/四同SHA资料完成557.789秒实测。三路重叠108.129秒，但较263.896秒慢111.367%，未接受新性能/质量基线。
- 2026-10-21当前状态覆盖：内部图执行、完整子契约、typed提案、父record预检、稳定上下文和用户任务步骤已实现并局部验证，local-dev部署5143/319f；仍未合dev、未云端验收。142026于379.306秒因异常消耗取消、报告未开始；真实自动并发成立，但分支各承担完整分析/作图，实际256+8轮预算未收束，limited结果无法供下游汇总。下一切片为Application自主规划、有界生产者/诚实部分交接及显式确切limited输入，见[整链修正](../specs/2026-10-21-graph-execution-chain-repair.md)。正式验收不得附加技术并行提示；以下未勾选项保留整链验收未通过含义，不否认已验证的局部实现。
- [x] 源码修复内部runtime.dispatch检查点进入公开进展；历史重放也过滤，恢复字节保留。待规范重建及实际界面验证。
- [ ] 撤出宿主host-ready合并目标策略；保留模型原步骤、依赖与汇合，由编排器执行声明图。不得新增固定“计划/资料/分析/报告”业务步骤。
- [ ] 复用enterprise-cycle-state、enterprise-research-runtime、delegation-scheduler与task_steps；记录就绪/执行/等待/汇合及准确工具归属，按声明依赖传递前置观察。
- [ ] 图中声明生产者/输出槽/消费者，结果与有界摘要写入既有任务上下文；下游取引用。重算新增不可变版本和替代关系，绑定消费版本，保留旧执行重放，不静默覆盖或重绑。
- [ ] 经native_research_bridge受检投影有版本的公开编排记录；复用TaskStepProcess及现有工作台交互，展示实际路径和修订，不展示私有检查点。
- [ ] 先用保留原节点/边、真实并发、依赖未满足不启动、步骤工具绑定、失败/取消/恢复及历史重放回归，再运行同输入完整实测；记录首次模型等待、前置轮次、各分支和汇总成本。

涉及文件：capstone-agent/resources/enterprise-cycle-state.mjs、enterprise-research-runtime.mjs、general-sdk.mjs、delegation-tool.mjs；native_research_bridge.py、task_steps.py、execution_stages.py；capstone-app/taskProgress.ts、TaskStepProcess.tsx及对应测试。当前只完成检查点公开投影修复，不能把设计或已有三路试验写成多步骤编排闭环。

后续实现遵守定稿“2026-10-21已接受”节；不强制固定阶段，不削弱事实准入、权限、产品版本绑定或持久化。

- 以[定稿v1](../specs/2026-10-15-enterprise-design-final.md)为准，修订旧文档中的平行Work控制面提案。
- Thread event_seq、现有命令幂等/回执及worker领取机制继续作为真相来源；Work状态是关联聚合。
- 所有新增生产模块落在现有包中；原型、schema和验收数据属于设计/测试资产，不能直接注册成电力业务工具。
- 专业语义工具、结果准入、当前运行证据和数据隔离不能削弱；不删除var、旧Thread或证据。
- 不因“兼容”保留永久的两套组织循环；以Task 6的统一执行退出条件收敛。
- 每个任务先补对应测试、实现、运行针对性检查，再提交任务所属文件；不提交无关控制模板改动。
- 新工作树按仓库要求setup/install-pi/doctor；当前设计检查不调用Provider或部署。

## 接口映射和任务依赖

三线组织已接受：dev负责共同基座与集成；`feat/business-analysis`负责企业研究与分析；
`feat/model-decision`负责电网分析与决策。分支起点、首阶段范围与回流规则见
[三线推进计划](2026-10-16-three-line-delivery.md)。本文件仍是共享接口和Task 1–6的唯一实施清单。

### 共同基座与应用推进控制（2026-10-16已接受）

本计划的共同基座改造同时服务对话应用和企业自主执行，不是企业应用专属基础设施。
任务编号和既有依赖保持；每个实现切片标记归属、受益应用、受影响入口、验证收据和发布状态。

| 工作包 | 当前任务归属 | 交付与验收 |
| --- | --- | --- |
| 共同智能体基座 | Task 1–4及Task 5的共享通信、状态与成果组件；Task 6组合验收 | 保留已有专业链路；验证对话入口及自主执行入口的受影响行为，包含简单回答、工具执行、恢复和依据展示 |
| 智能体对话应用维护 | 贯穿各任务的回归和适用修复，不另开大改版 | 保留既有对话体验和数据；不强制新工作台、复杂任务计划或文件成果；共享增强按实际影响验证后单独发布 |
| 企业自主执行应用 | Task 2最小入口、Task 3持续执行装配、Task 5任务工作台及Task 6验收 | 共用组织链路；“企业研究与分析”和“电网分析与决策”分别记录能力与视图验收，最后验证跨类组合 |

先完成共同基座的最小纵向闭环，持续回归专业业务，再逐步扩展两类工作视图；
不等待大而全基座，也不为两个应用另建组织循环。共享修改只验证受影响范围，
不把可选专业资源或另一应用尚未完成的功能作为所有修复的阻塞条件。
Task 6收口须有两个实际应用入口的适用验证，不能用底层单测或企业入口替代对话入口。
Demo数据、业务口径和专业模型由外部契约提供，不纳入Capstone专用接口开发。
工作包状态与Git分支分开；dev集成、应用验收、main发布、用户更新分别记录。

Task 1→2→3→4；Task 2同步交付最小前端协议适配与版本协商，Task 5再完成工作台扩展；Task 6整体验收。
共享新增类型放在capstone_agent/enterprise_context.py，禁止各任务重复定义Work或资源身份。

```python
# Target dataclasses; existing Run/Turn/Attempt identities stay unchanged.
@dataclass(frozen=True)
class WorkBinding:
    work_id: str
    thread_id: str
    goal_revision: int
    research_id: str

@dataclass(frozen=True)
class TaskContext:
    binding: WorkBinding
    initial_snapshot_id: str
    resource_refs: tuple[str, ...]
    model_contexts: tuple[ModelContextSnapshot, ...]
```

ModelContextSnapshot导入现有thread_protocol，空tuple合法；专业执行自行要求匹配资源。
操作语义参照schema，实际wire字段由现有parser扩展且显式版本化。不得复制新的commands/SSE服务。

## Task 1：固化已跑通基线与接缝约束

2026-10-16：执行provider接缝与真实SDK离线测试已实现（62f44366）；14项通过，既有Python基线101通过/1跳过。
[基线报告](../../reviews/2026-10-16-shared-execution-baseline.md)区分已验证接缝和未接入生产的许可/租约/完整工具装配。
复用既有Python基线，不新增重复fixture；Task 1尚不代表前端闭环已交付。

**Files:** 复用既有Thread/研究/原生执行Python基线；新增
`packages/pi-grid-tools/test/enterprise-bridge.test.mjs`；读取现有`thread_worker.py`、`thread_service.py`、
`thread_application.py`、`resources/general-sdk.mjs`。本任务不替换专业运行器。

**Consumes:** 现有Thread/Attempt接口、固定SDK、已有pandapower/PyPSA验证案例。
**Produces:** `enterprise-baseline`验证回执和桥前置拦截契约；不用新Agent服务。

- [x] 记录真实入口、既有案例、结果/证据身份、报告和网络投影；从现有fixture复用输入，不复制业务逻辑。范围见基线报告及其既有验收引用。
- [x] 增加参数被扩展修改后的执行边界测试：最终参数须重新验证；拒绝调用时执行计数保持0。

```javascript
// Test the real SDK runner path and the host execution guard, without a Provider.
assert.equal(blockReceipt.block, true);
assert.equal(executeCount, 0);
assert.notEqual(proposedDigest, mutatedDigest);
assert.equal(finalGuard.accepted, false);
```

- [x] 验证持久session重开、消息追加、abort后的实际操作回执；持久对象放临时私有目录，测试结束清理。
- [x] Run `node docs/design/probe-pi-design.mjs`；再运行新增`node --test packages/pi-grid-tools/test/enterprise-bridge.test.mjs`。
  前者验证SDK接缝存在，后者覆盖宿主provider包装边界；生产完整装配及许可检查在Task 3验收，二者不可互相替代。
- [x] 验证原生read/bash/edit/write及扩展工具均可在副作用前拦截。Task 3仍须验证实际装配的完整工具清单，不降为日志后审计。
- [x] 按仓库现有专业测试路径运行并保存基线，提交测试和回执；本地集成、注册案例及24/24能力覆盖通过。

## Task 2：泛化身份与Profile装配，保持同一执行账本

- [ ] 实现应用级`grid-analysis`（电网分析与决策）Profile组合，复用现有pandapower/PyPSA配置与注册能力；保留原专业标识、事实来源和对话应用行为。与`enterprise-research`通过共同组织机制组合，不复制执行器。

- [ ] 按2026-10-17已接受决定注册缺省`enterprise-research`（企业研究与分析）Profile。缺省仅使用获准内网资源，公网检索关闭；联网增强需部署支持、获准服务及显式使能。配置快照保留选择与可用性，通用研究路线不写死。验证缺省不调用公网检索、内网HTTP/MCP可用、可选增强失败只影响相关信息获取；前端沿既定能力组配置展示，不能只做UI开关。

2026-10-16首个切片055a335f：WorkBinding/TaskContext、Work归属研究存储及Harness内部投影已实现，
独立评审通过；44项身份/研究测试及1332项后端测试通过。PR #41经双平台CI38898130414合入dev85b6706f，合并树与受检08556cc2一致。见[切片报告](../../reviews/2026-10-16-work-research-identity.md)。
该切片之后继续接生产Claim、历史关联迁移及Profile；v2存储/协议和最小前端见下方当前切片。Task 2整体仍在实施。

2026-10-16协议准备切片2d3f86c6：现有HTTP服务、Python客户端及App接入v1版本协商；
未知版本在执行前拒绝，App显示升级原因并保留已加载会话和草稿。旧跨域服务不支持新增头时，
浏览器沿用缺省v1，收到服务端明确声明后才发送版本头，不为探测重发写操作。
此历史切片仅实现v1；v2、无模型Thread和对象CAS见下方当前切片。
PR #44经双平台CI38907004425通过后合入32f18d24，合并树与受检1a695af4一致；
local-dev运行源码a2efb791已规范重建并完成同源/浏览器检查。见[协议切片报告](../../reviews/2026-10-16-thread-version-negotiation.md)。

后续接入按当前源码定位成套修改，避免只放宽单个解析器：

- `host_api.py`才是服务端Thread路由；`thread_http.py`是Python客户端。创建入口当前会解析默认模型并安排专业模型准备，v2无模型入口必须绕开这两项无关动作。
- `thread_service.py`同时包含内存实现、PostgreSQL实现、ThreadCreator及DDL。现有模型列为NOT NULL；按协议决定增加Work/最低协议版本关联，迁移应保留旧数据和命令幂等回查。不能仅在Python对象上将模型设为空。
- `domain/manifest.py`与`domain/profile.py`目前都含Authority专用必填字段；Profile公共声明及native/authority可判别配置需要一起拆分，专业配置缺件不自动降级为native。
- 前端真实入口为`ThreadLiveEntry.tsx`，传输为`threadHttpTransport.ts`，状态为`threadProjectionStore.ts`，协议为`threadProtocol.ts`；复用现有对话/成果组件。请求与流式事件都必须协商版本，不能只改快照读取。
- 下一切片验收覆盖旧专业Thread可读、无模型Thread创建/Work提交、对象CAS与同键重试、刷新恢复及明确的旧客户端升级提示；完整持续Pi组织仍归Task 3，不扩大本切片为新报告工作台。

**Files:** 新建`packages/capstone-agent/src/capstone_agent/enterprise_context.py`；修改
`thread_protocol.py`、`thread_service.py`、`attempt_research.py`、`thread_application.py`及
`packages/capability-agent-kernel/src/capability_agent/domain/profile.py`、`application/profile.py`、相关composition装配；
新建`packages/capstone-agent/tests/test_enterprise_context.py`。

**Consumes:** Task 1基线，既有Claim、Profile、Binding、ReferenceGrant。
**Produces:** WorkBinding/TaskContext；`bind_task_context(claim) -> TaskContext`；
专业配置与native配置的严格判别装配，二者共享任务组织接口。

### 当前实施切片：Work绑定真实Attempt与研究状态

2026-10-17用户明确：本切片仅为内部基座集成，不构成应用交付。
下一可交付切片必须先完成企业入口的正常对话闭环，再推进复杂成果工作区：
新建任务就是新会话，两个入口仅预配置ApplicationProfile；统一发送即真实执行，
撤掉保存任务后再开始的界面和第二次启动操作，沿原账本原子接纳输入及执行。
无电网模型即可真实回答、连续追问保持上下文、停止、刷新恢复和会话切换正常。
沿已有Pi执行、Thread/worker及成熟对话组件接通，不另建总规划器或简化聊天应用。
保存成功、开始按钮可用及注入事件测试不能代替真实问答验收。
Task 2的native选择/Claim接缝与Task 3的最小执行路径按这一纵向闭环一起推进；
完整持续组织、图表/报告及两个Profile组合的剩余范围继续分别验收。

从dev885b2c14继续。v2 Work先复用已注册专业执行链，验证真实生产接缝；不是新建专业执行器，也不宣称无模型持续执行已完成。

- [x] 沿同一Thread commands增加中性的Work执行请求，使用Work对象修订及原幂等回执；复用现有Attempt入队、单主Attempt约束、租约和终结事务。
- [x] 保留可停止性：cancel_work适配现有取消请求和worker安全停止；只允许取消该Work当前Attempt，接收请求不冒充终结。复用既有前端停止组件，不扩大为完整暂停/恢复设计。
- [x] 固定当前目标、WorkBinding和实际应用能力选择到Attempt，Claim必须消费此快照；复用既有Profile描述与准备校验，不存无效配置标签，不伪造模型。无对应运行能力时保留任务和可读状态，不创建失败占位Attempt。
- [x] 生产研究以Work身份保存、恢复并投影；原历史路径与证据保持不动，关联必须显式，不按相同模型或相似文本合并不同目标。
- [x] 现有共享对话组件展示真实执行状态、历史和结果；执行动作由真实可用性决定，保留同键重试、跨会话草稿和晚到响应隔离。不得另建任务页或聊天组件。
- [ ] 覆盖内存与真实Postgres队列/重启/旧租约拒绝、同Work重试与不同Work隔离、固定选择不漂移、旧专业路径回归；本地重建、实际入口观察及双平台适用CI后合入dev并同步推进图。

`enterprise-research`和`grid-analysis`应用组合注册继续按Task 2设计实施；本片不能用现有专业Profile的别名冒充已完成两个新Profile。持续Pi组织仍属Task 3。

### 已完成切片：生产Work账本与无模型入口

前端必须对照[定稿](../specs/2026-10-15-enterprise-design-final.md)、[交互设计](../specs/2026-10-15-enterprise-task-ui-design.md)和[原型](../../design/enterprise-workspace-prototype.html)。企业工作台复用现有对话区及交互，不另建简化任务应用；最小切片不是偏离整体设计的许可。35e014df/da3ddfb1独立任务页已否决，前端验收重新打开。

从dev 12cc9875继续。复用Thread服务、命令幂等账本和事件流，按既定v2协议同时接通存储与最小前端。

- [x] 后端：`thread_service.py`、`thread_protocol.py`、`host_api.py`及客户端增加无模型Thread、Work关联、对象修订和版本适配；内存/Postgres共用语义。以同键重试、历史读取、无关事件不触发CAS冲突和重启恢复测试验收。
- [x] 前端（e58ef9a4撤掉独立任务页，复用既有对话组件及定稿布局；537项App通过）：`ThreadLiveEntry.tsx`、`threadProtocol.ts`、`threadHttpTransport.ts`和`threadProjectionStore.ts`接入新契约，沿用会话导航与对话组件，提供明确的任务保存/执行状态，刷新不重发命令。
- [ ] 后续切片接生产Claim/Profile固定快照及研究路径关联；本片只持久化Work，不添加未被生产执行使用的Claim参数。持续执行仍由Task 3独立验收。
- [x] PR #48已合入dev d86cc4ef；独立评审、1427后端/537前端、本地规范重建与浏览器通过，双平台CI38930597623通过；合并树同受检ed0e2e19。同步推进图实际节点及两条准备分支。

### 已完成切片：Profile声明、选择与按需准备

- [x] 在Kernel公共SPI抽出Pack身份声明，增加独立native配置；专业DomainRuntimeProfile保留现有Authority必需字段，不用空值或伪Authority适配。
- [x] 同一DomainBinding/ApplicationProfile/Registry接受两类配置。`prepare_application(required_binding_ids=...)`只解析并准备本次选择；空选择不启动资源，未知身份在副作用前失败。保留完整Profile及跨Binding授权，不能用准备子集覆盖使能组合。
- [x] native准备经应用注入SPI返回来源明确的资源回执；capstone-agent适配现有Pi执行器发布的受控资源Profile。Kernel不解释技能/MCP业务内容，不改写原始工具schema。未使用的资源不参与准备门禁。
- [x] 准备结果区分authority/native。旧专业runner在资源或Provider启动前拒绝本次选中的native，不静默过滤；只选择专业时保留原路径。部分准备失败按已有清理语义收回已准备资源。
- [x] 测试混合选择、无模型native准备、未选Authority不探活、授权声明保留、错误配置不降级、清理和旧runner零副作用拒绝；Kernel及应用依赖检查、独立评审、规范重建和双平台foundation CI通过，PR #46合入9eb84a34，控制图记录实际节点。此片不声称v2/无模型Thread或持续Pi循环完成。[验收报告](../../reviews/2026-10-16-application-pack-selection.md)。

- [x] 测试无电网资源仍能建立TaskContext；研究归属由work_id固定；两次Attempt同目标复用研究，两个目标不串状态。此项为组件验收，生产Claim接入仍待下述协议/存储切片。

```python
assert first.binding.research_id == resumed.binding.research_id
assert first.model_contexts == ()
assert first.binding.research_id != other_work.binding.research_id
```

- [ ] 将AttemptResearch的owner由模型归属改为WorkBinding；历史文件保留原路径，新增显式关联记录，不直接重命名旧目录。
- [ ] 将专业依赖校验保留在authority配置，native只检查当前行动所需依赖；缺失Authority仅使对应专业能力不可用，
  不阻断其余获准能力。测试资料不齐时仍能发现资源和开展独立工作。
- [ ] 在现有Postgres服务增加必要元数据和索引；沿用lease_token条件更新、event_seq与幂等键。
  新旧记录读取测试覆盖无Work的历史数据；不能用空模型填充。同步修改前端threadProtocol解析与最小入口，
  固定新旧wire映射和回退能力范围；旧客户端不能理解的无模型任务须明确返回不支持，不能伪造模型。
  使用Capstone-Thread-Version协商，minimum_protocol_version阻止旧解析器误读新记录；
  v2对象CAS不使用event_seq，持续进展不能使补充答复反复冲突。
- [ ] Run `uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_enterprise_context.py packages/capstone-agent/tests/test_thread_application_transition.py`。
- [ ] 运行Task 1专业基线，提交身份/装配改造。此时新能力仍受应用配置控制。

## Task 3：让原生Pi参与共同研究循环

**Files:** 修改`intent_runtime.py`、`general_pi_executor.py`、`resources/general-sdk.mjs`、
`thread_application.py`、`attempt_research.py`、`thread_worker.py`；
新增`packages/capstone-agent/src/capstone_agent/enterprise_actions.py`和`tests/test_enterprise_actions.py`。

**Consumes:** TaskContext、现有HarnessRuntime/PiPromptSession、ResearchController。
**Produces:** `admit_action(context, proposal) -> ActionPermit`、`record_receipt(permit, receipt) -> ObservationRef`。
ActionPermit字段为action_id、snapshot_id、lease_token、tool_ref、argument_digest、grant_refs；
ObservationRef字段为ref、source_kind、producer_action_id、input_refs。

- [ ] 测试同目标先直接问答、再检索、再分析，保留Work/研究身份；不启动另一个总规划器。
- [ ] 将原生行动与专业子执行都接入现有研究更新/准入；不同来源类型不可互换。
- [ ] 工具参数最终校验后登记Action、检查当前租约/撤销并执行；晚回执只入记录，不恢复旧worker控制权。

```python
assert receipt.producer_action_id == permit.action_id
assert resumed_work.work_id == original_work.work_id
assert late_worker.can_dispatch is False
assert native_observation.source_kind != "authority"
```

- [ ] 实现安全边界steer/pause及预算预留；不将abort返回当作外部副作用撤回证明。
  测试unknown副作用及冲突分支保持隔离，无关获准读取继续；正常工具拒绝返回可修正观察，不直接failed整个Work。
  input.respond落库后waiting可排队，paused保持暂停；答复已生效不等于业务问题已解决。
- [ ] Run `uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_enterprise_actions.py packages/capstone-agent/tests/test_worker.py`。
- [ ] 在共同循环跑Task 1既有专业案例，保存新旧行为对照，提交。

## Task 4：通用资源、成果与恢复

**Files:** 新增`enterprise_resources.py`、`enterprise_artifacts.py`于capstone_agent；
修改现有`host_api.py`、`artifacts.py`、`general_pi_executor.py`和Thread服务索引；
新建`tests/test_enterprise_resources.py`、`tests/test_enterprise_recovery.py`。

**Consumes:** ActionPermit/ObservationRef、既有对象存储及授权、D2 ResourceCapture。
**Produces:** `finalize_capture(upload_id) -> ResourceRef`、`publish_revision(work_id, manifest) -> ArtifactRevision`、
`restore_checkpoint(work_id, checkpoint_ref) -> TaskContext`；字段以定稿/D2–D5及语义schema为准。

- [ ] 先测试分页中断、只读输入、摘要不符、超限文件、跨租户引用、对象写入失败；任何未finalized对象不可下载。
- [ ] 复用现有存储后端流式交付和授权读取；移除4MiB/64项静默跳过，改为配置配额及对象级失败，
  测试局部导出失败仍保留已保存回答和其他成果；必要答案/证据持久化失败仍不可假成功。
- [ ] 实现工作文件、Pi消息历史、研究/目标修订和未决动作的检查点；恢复按D4顺序核对。

```python
assert partial_capture.completeness == "partial"
assert failed_publish.visible_in_catalog is False
assert restored_input.digest == saved_input.digest
assert external_side_effect_count == 1  # retry after unknown outcome must reconcile first
```

- [ ] 将图表bundle、报告引用和逐项交付检查接入现有报告/产物路径，输入变化递归标记依赖失效。
  检查仅针对实际交付依赖；未指定独立核验时缺检查器可交付并说明局限，指定时保留partial而非自动删要求。
- [ ] Run `uv run --project packages/capstone-agent pytest packages/capstone-agent/tests/test_enterprise_resources.py packages/capstone-agent/tests/test_enterprise_recovery.py`。
- [ ] 使用可替换的外部资料包验证资源发现、原生schema、定义引用、分析产物及来源关联。
  示例数据规模和业务字段不成为生产常量；Demo1数值核对仅属于独立外部评测。提交。

## Task 5：在现有前端重组统一工作台

**Files:** 修改`ThreadLiveEntry.tsx`、`ThreadFixtureApp.tsx`、`ThreadControls.tsx`、`threadProtocol.ts`、
`threadProjectionStore.ts`、`workbenchPreparation.ts`；新增`WorkspaceCapabilities.tsx`、`TaskArtifacts.tsx`、
`TaskContextHeader.tsx`及相应`.test.tsx`。复用`NetworkView.tsx`、`ResultExplorer.tsx`、`ResearchEvidence.tsx`。

**Consumes:** 现有Thread快照/事件/回执扩展，TaskContext及通用产物目录。
**Produces:** 全宽工作台、任务切换/资料/成果交互、可扩展可信视图注册与解析。
报告和现有专业模型视图是首批复用示例，不是封闭的两类任务枚举；按产物schema/版本匹配，未知类型安全回退。

- [ ] 从现有`ThreadLiveEntry`/`ThreadFixtureApp`及`CapstoneAssistantThread`抽出布局与成果区，不另建聊天store或复制Thread传输。
- [ ] 按状态原型补上传、待决答复、冲突、断线、unknown和不可用能力测试；命令accepted不提前显示applied。
  加入失败附件保留、先发送文本/就绪资料和局部检查失败不显示整会话失败的交互测试。
- [ ] 无模型任务不加载IEEE-39、不等待无关专业worker；专业任务按真实资源打开既有图表组件。

```typescript
expect(screen.queryByRole('img', { name: '电网拓扑' })).toBeNull() // general task
expect(store.snapshot.lastEventSeq).toBe(serverSnapshot.lastEventSeq)
expect(commandDispatchCount).toBe(1) // reconnect does not resend
expect(selectedResult.attemptId).toBe(selectedCandidate.attemptId)
```

- [ ] 同Work保存成果版本和面板偏好；新成果不抢焦点，输入失效同步标记图表和报告。
- [ ] Run `npm --prefix packages/capstone-app run check`、`npm --prefix packages/capstone-app test`、`npm --prefix packages/capstone-app run build`。
- [ ] 在1440/1600桌面及390手机检查统一入口、已注册视图与未知类型回退；加入现有专业任务真实入口验收后提交。

## Task 6：统一机制验收与旧分流退出

**Files:** 新建`packages/capstone-agent/tests/test_enterprise_acceptance.py`；扩展现有validation用例入口；
更新`docs/reviews/`验收回执、`docs/status/VERSION-CONTROL.md`和生成图。保留企业输入为外部fixture。

**Consumes:** Tasks 1–5、enterprise-acceptance.json及真实注册专业资源。
**Produces:** 统一组织机制验收回执与旧分流移除条件；不将静态原型作为业务通过证据。

- [ ] 框架门禁覆盖原生输入协议、缺口/变更、问答升级、恢复、多Pack交接和已有专业任务回归。
- [ ] 外部质量评测至少更换两类业务资料和任务，保持生产代码不变；只按目标、结果和依据判分，不按工具顺序判分。
  Demo1可作为其中一个实例，oracle不注入执行上下文；完整资料评测与缺口处理评测分别记录。
- [ ] 专业扩展协议复用实际已注册能力，检查相同资源/结果修订的投影关联。Demo2如被选作外部评测，
  所需模型、求解和独立验证能力由资源提供者声明。缺少时记录案例不可运行，不把新增该业务能力纳入框架任务。
- [ ] 真实模型质量评估按已有授权执行，至少三轮记录全部结果；未获授权时保留“质量验证未执行”，不冒称验收。
- [ ] Run仓库集成门禁`make doctor`、`make test`、`make test-e2e`、`make validate`。
- [ ] API/worker/App有改动后执行`make capstone-local-rebuild`，在真实入口跑新旧场景并核对源码/镜像身份。
- [ ] 全部准入通过后，移除按普通/专业选择不同主组织流程的分支；保留专业执行器和结果准入。
- [ ] PR目标dev，合入后验证真实入口并同步控制图。云验证/发布按既有生命周期另行进行，不把本地通过写成部署。

## 失败回退与计划完成标准

任一切片破坏已有专业业务时停在该切片修复，不通过保留两套永久组织框架掩盖问题。
生产切换使用已验证的应用装配与协议版本组合；加法数据结构不代表旧解析器自动兼容。
回退须保留新旧任务及证据，未被旧版本支持的任务保持可恢复，不回滚删除用户数据。
实施完成须覆盖每个切片和所有R1–R7关闭证据；设计资产检查通过仅证明本计划输入一致。

## Explicit source selection for model graph nodes (2026-10-21)

The real graph smoke completed but did not pass result-reuse acceptance: a result-only consumer still read an original file already read by another node. The child loader advertised all task sources to every node. Model intent must therefore declare each node's raw source refs, including an explicit empty selection for a consumer of retained results. Validate each selection against the graph/application grants and freeze its source versions with the action. Child context contains only selected raw-source manifests and exact upstream result handles. A node that needs another existing result returns a precise missing-input condition; the parent revises the graph to consume that retained version. Source changes use the existing explicit revision/recomputation contract and never mutate old versions.

Graph-specific execution guidance distinguishes the host-bound assignment from untrusted source contents. Filtering model context is not a per-node filesystem sandbox: the shared task UID and native bash remain. Acceptance must inspect actual reads and exact bindings, not infer isolation from prompt filtering or the task-UID immutability test. Real timing must distinguish native child execution from parent record/assessment and include actual parent plus child model responses. The smoke proves A/B overlap and C release before B assessment; it does not prove C/B native overlap.

Implementation and real acceptance remain open. The focused source-scope brief is in ignored operator evidence; final requirements remain owned here and by the enterprise design.


## 2026-11-08 local candidate: execution lifecycle and queue control

- Accepted design: [generic owner lifecycle](../specs/2026-11-08-tool-execution-lifecycle-design.md).
- Executable supplement: [implementation plan](2026-11-08-tool-execution-lifecycle.md).
- Status: implemented and verified locally; dev integration and separately approved
  focused macOS CI remain pending. No package or release closure is inferred.
- Scope: rolling application/relay/source budgets, real process nodes, durable
  receipts, whole native-turn batches and accurate unknown-state projection.
- Evidence: [local real-model verification](../../reports/2026-11-08-tool-execution-lifecycle.md).

## 2026-11-08 user-directed report compilation and later evidence planning

Accepted 2026-11-08: first compile the main briefing from existing admitted data
and products. Use a chapter argument, agenda, evidence/interpretation/implication
on each opinion page, synthesized conclusions and a branded closing. Do not use
a fixed 14-page target or rerun business data acquisition for this compilation.
The scoped [compilation plan](2026-11-08-briefing-report-compilation.md) owns this
unit. It does not close IG1 or the full template-library/PDF requirements.

- [x] Finish and visually verify the real Capstone main report from existing
  immutable inputs; retain old products and trace source/renderer identity.
  V12 is a fresh original-only16-page local benchmark with13 visible explanations,
  three actual isolated critiques and autonomous revisions. All16 developer
  previews and input/output digests are checked; ready for user comparison with
  v6. No human chapter outline, prior v6 text or per-page feedback is supplied.
- [ ] Later implement report-led acquisition planning: audience/decision and
  chapter questions map to candidate claims, evidence requirements, metrics,
  comparators/windows/units, sources, planned visuals and explicit gap conditions.
  Save and revise the plan before relevant acquisition. Verify on a new real task
  and a second topic; do not hardcode the current case or a fixed tool sequence.
  This item is recorded and accepted, but is not implemented by the current
  post-analysis report compilation.
- [x] Capstone's runtime report generator owns autonomous topic classification,
  chapter organization, page arguments and composition. Developers supply generic
  mechanisms/quality criteria. Guided v2's three-part outline proves guided
  compilation only. V12 uses a fresh Work without supplied chapter names/count/
  order and retains the generator's own argument plan. Do not hardcode this case's
  categories. This verifies the existing-results benchmark, not universal quality.
  V6 is reviewed with human feedback; fresh autonomous v7/v9 fail opinion-page
  reasoning depth, while v8 improves but retains inference gaps. Runtime16845b10
  adds generic visible-body review and an executable explanation contract,
  not per-slide patches.4a638740 then fixes selected-call waiting;58 Python and36
  Node checks pass, with prior106 contract checks retained. V12's three readers
  return real findings and the runtime revises its own report. No fixed bullet
  count or minimum text length is a
  semantic quality gate. Preserve v6 until a replacement is independently accepted.
- [ ] Broaden cross-topic/default reliability and native visual/PDF acceptance.
  Cover-subtitle grouping and short final CJK lines remain generic nonblocking
  polish. The text-reader pool is explicitly enabled only in the local candidate;
  production defaults, full library/persistence and report-led acquisition remain
  separate. Local results do not imply dev integration or release acceptance.

## CI approval policy — user-directed correction, 2026-11-18

Owner: repository agent contract. Branch docs/ci-approval-policy-20261118 targets dev.
AGENTS.md now permits focused CI expected to take a few minutes without separate
approval, including necessary reruns after fixes. Heavy CI expected to take tens of
minutes or longer still requires explicit approval for each run. Runner queue time
is separate from execution time. Scope and release constraints remain unchanged.
Local AGENTS links, CLAUDE symlink, whitespace and doctor checks pass. Next: integrate
through the lightweight macOS docs gate. This does not alter PR138's tested source.

### 2026-11-29 Goal execution

PRs #321 and #322 integrated evidence-based step review and follow-up artifact
binding into dev. A Goal can pause for input, accept separate Instructions and
review the new evidence on resume. The next business check uses one station
and one data slice from the [pumped-storage analysis case](../specs/2026-11-29-pumped-storage-utilization-analysis.md).

### 2026-11-30 Local workflow readback

Local API and three workers ran the same image after rebuilding dev
`cb2d07e6`. A live model step review moved from `wait` to `continue`
after receiving a follow-up slice. This check called the review function with
controlled inputs. The saved Zhanghewan Goal separately remained
`completed` after the rebuild. Its conclusion, calculation record, slot CSV
and operator decision were downloaded from their publishing attempts and
matched the original bytes. The final review attempt owns the Goal state.

Both saved Mission sessions remained `delivered`. Their reports were
downloaded again and matched the original bytes and SHA-256, including the
operator's exact wording. Local receipts are in
`runs/review-remediation-20261130/dev-cb2d07e6/`. The nationwide Goal delivered a verified 177-day coverage gap report after
checking November 24. All 33 provincial scopes remain undetermined. The
available snapshot lacks evidence for case-by-case attribution. The report
and its publication receipt are in
`runs/review-remediation-20261130/national-gateway-goal/`.

### 2026-11-30 Deferred resource verification

Owner capstone-agent and capstone-app. Branch
`feat/resource-upload-verification` targets `dev`. The acceptance boundary is
the upload and immutable publication path in
[enterprise resource lifecycle §9](../specs/2026-10-15-enterprise-design-final.md#9-企业文件资源与任务上下文2026-10-18-用户确认).
On `4e97b5af`, two concurrent completion requests for the same two-part upload
read four objects and produced one publication event. The local reproduction
receipt is `runs/review-remediation-20261130/dev-4e97b5af-upload-completion-concurrent.json`.

1. Add a durable verification operation keyed by Thread and upload. Admit it
   only after all parts are stored. A retry observes the same active operation.
   Bind the operation to the saved part manifest and replacement version.
2. Claim work under a bounded renewable lease in a worker. Read parts in order
   outside the Thread write transaction. Verify each part and the full SHA-256.
   An expired lease permits a new worker to retry using the saved parts. Fence
   publication with the lease, cancellation state and replacement version.
   Keep the existing resource publication event authoritative.
3. Add an opt-in deferred completion response and expose status through the
   existing upload identity. The App waits on that upload with bounded,
   cancellable polling. Accept the existing synchronous response from older
   servers. Preserve the original completion response for existing clients.
4. Verify duplicate completion, lease expiry, stale settlement, cancellation,
   corruption and replacement races with disposable PostgreSQL. Verify the
   upload resumes after client refresh without resending accepted parts.
   Run a real local-dev upload above 1 GB, verify the published hash, and
   record request latency, memory and recovery evidence. Use the scoped macOS
   gate before merging into dev.

Next implement the durable operation contract and its competing-claim tests.
The Native artifact streaming delivery is tracked separately in
[the review evidence](../../status/2026-11-30-capstone-review-remediation-handoff.md).

### Mission planning and recovery after local rebuild

Owner capstone-agent and capstone-control. Target branch `dev`. The open Mission
trial admitted three Agent tasks from the original business objective. After
local-dev rebuilt from `6a3db10b`, the first child retained its completed
attempt and stopped at the changed equipment registry. Acceptance requires the
organizer to receive the equipment change before another attempt is queued,
retain prior task products, and dispatch remaining work with valid equipment.
See [the run evidence](../../status/2026-11-30-capstone-review-remediation-handoff.md).

PR #553 merged into dev at `55a77d07`. The installed probe confirmed that a
changed equipment revision returns control to the organizer before enqueue.
In the real Mission, the original child reached its attempt limit after
rebuild. The organizer saved plan revision 6 and dispatched a replacement
child. Nine prior products remained available. The Mission reached
`delivered` with five criteria met and seven final files verified by digest.
The gateway had no applicable 2026 partition. The report records the data
gap and leaves the business event undetermined. PR #555 merged the final
acceptance record into dev at `3ea6c04d`.

### 2026-11-30 Legacy material references

Owner capstone-agent. Branch `feat/thread-material-references` targets `dev`.
The acceptance boundary is admission and Native access for already uploaded
Thread materials. On `970ccb60`, an 8 MiB material generated an 11,184,812-byte
Base64 field and read object storage under the Thread lock. Local evidence is
in `runs/review-remediation-20261130/dev-970ccb60-inline-material-baseline.json`.

1. Freeze the admitted Thread material identity, digest, size, and name.
   Use a versioned resource manifest and retain its typed source in the
   submission. Check explicit selection and ownership during admission.
2. Use the existing Native read-only resource transport to open the exact
   admitted object. Derive the object key from the frozen identity and verify
   the digest and size. Surface an unavailable source at read time. Keep the
   legacy reader for already admitted Base64 snapshots.
3. Verify memory and PostgreSQL admission with object reads disabled. Verify
   Native range and whole-file semantics as applicable, removal after
   admission, damaged bytes, foreign references, and legacy snapshot replay.
   Then verify a real Goal or Mission continuation against a saved material.

PR #518 integrated the descriptor and exact reader in dev `26c16e82`.

### 2026-11-30 Historical product resource references

Owner capstone-agent. Branch `feat/historical-product-resource-references`
targets dev. The acceptance boundary is explicit historical product selection
in Native instructions and Goal continuation. Professional context continues
to use its bounded historical-context contract.

- [x] Extend the product selection tests to require an immutable resource
  manifest for new Native admissions. Cover a selected file from another Work
  in the same Thread, a UTF-8 excerpt, and derived selection bytes. Preserve
  mixed selection notices, existing byte limits and legacy snapshot replay.
- [x] Reuse the selection resolver to freeze the version, selection parameters
  and expected byte identity. Store the admitted, bounded selection bytes in
  the Thread-owned object store. The existing retry contract requires the
  selection to survive loss of the original source after admission. At
  execution, verify the stored byte count and SHA-256 through the admitted
  resource reader. Keep provenance historical and preserve Thread ownership.
- [x] Run the product-reference and Goal continuation checks with disposable
  PostgreSQL. The local gate passed 349 Python checks, 69 App checks and App
  type checking.
- [x] Rebuild local-dev from the accepted revision and verify a real
  continuation that reads an explicitly selected saved product and publishes
  a file matching its admitted bytes. On dev `7507e47d`, a real Goal paused,
  accepted an independent instruction with a historical CSV, and finished after
  explicit resume. The saved CSV and resource manifest digests matched.

### 2026-11-30 Debug evidence export

Owner capstone-agent and capstone-app. Branch `fix/debug-evidence-read-only`
targets dev. Separate snapshot creation from reading for investigation exports.

- [x] Use POST to create an export snapshot. GET retrieves the named or latest
  retained snapshot without creating one. Return 404 if none exists.
- [x] Route App export to POST and retained downloads to GET. Preserve the
  export flag, authorization, response shape and retained digest checks.
- [x] Verify the focused debug-investigations gate, integrate into dev, then
  verify the deployment entry point against the merged revision. Local-dev
  at `346800ef` saved one snapshot and returned the same verified export
  for latest and exact GET requests.

### 2026-11-30 Debug observation type contracts

Owner capstone-agent. Branch `fix/debug-observation-types` targets dev.
Restore static checking at the stored observation, archive and executor
response boundaries. Preserve the current-run evidence scope and retained
export behavior.

- [x] Give the projected gateway evidence and optional tool callback explicit
  contracts. Preserve absence as a valid state at the reader boundary.
  The first candidate reduces Pyright errors from 29 to 24. Debug tests pass
  70 checks with one PostgreSQL-only skip.
- [x] Verify remaining executor response errors against the actual transport
  contracts. Reject invalid shapes at their owning boundary.
- [x] Compare the repository Pyright baseline and run the scoped diagnostic
  and export tests before integration. Pyright reports zero errors on macOS.
  The focused Python run passed 303 checks with one PostgreSQL-only skip.
- [x] Integrate after the macOS diagnostic gate and verify the deployed source.
  Merge `23042f1b` passed the Linux PID ownership probe and HTTP export replay.

### 2026-11-30 Workbench preparation requests

Owner capstone-agent and capstone-app. Branch `fix/workbench-read-only-access`
targets dev. Keep access discovery read-only and use an explicit startup request
to prepare the available workers.

- [x] Preserve database readiness, access mode and capacity on GET
  `/api/v1/thread-access`. Remove the worker wake from that read.
- [x] Move the existing worker preparation stream to POST. Preserve its bounded
  cold-start retry, cancellation and fallback to access discovery on an older host.
- [x] Pass the focused dev gate and verify the deployed methods and stream.
  Merge `b4cef947` passed the macOS gate and the local HTTP probe for all
  three configured worker roles.

### 2026-11-30 Debug source synchronization

Owner capstone-agent and capstone-app. Branch `fix/debug-source-explicit-sync`
targets dev. Keep source status accessible and move archive synchronization
into the Debug preparation request.

- [x] Gate archive synchronization and live contract refresh on POST. Preserve
  the exact bound gateway and source revision checks.
- [x] Use POST from the Debug App and handle a GET-only legacy host explicitly.
- [x] Verify the status path on a cold gateway cache so GET does not open a
  connection or update gateway state.
- [x] Verify the cached-only request through the private executor HTTP contract.
  The local backend run passed 460 checks with 32 conditional skips.
- [x] Run the focused gate and verify the merged local deployment.
  Merge `046c8472` passed the macOS diagnostic gate. The deployed GET and POST
  both identified the existing archive, and repeated GETs preserved the inventory.

### 2026-11-30 Global network policy authorization

Owner capstone-agent and capstone-app. Branch
`fix/hosted-network-policy-authorization` targets dev. An open hosted
workbench may read the active egress policy. Its global policy changes
require an operator credential. The existing local manual switch stays
available.

- [x] Report whether the caller may change the policy. Reject unauthorized
  writes before reading the body or contacting the executor.
- [x] Display the backend-confirmed state and disable mutation when the
  caller lacks permission.
- [x] Pass the public access gate and verify the installed local entry point.
  Merge `f63f1e49` passed the installed HTTP access matrix with a synthetic
  executor and the real local read of the enforced policy.

### 2026-11-30 Hosted gateway registry authorization

Owner capstone-agent. Branch `fix/hosted-gateway-default-authorization`
targets dev. Scope hosted anonymous selection to its current Thread. The
deployment's gateway registry and default require operator access. Retain
the local default selection workflow.

- [x] Check deployment permission before any global gateway management call.
- [x] Keep Thread selection available, and change the shared default only
  for callers who can manage the registry.
- [x] Verify the access gate and installed local admission paths. Merge
  `e170a7dc` passed the macOS gate. The local image passed all three stage
  configurations with a synthetic registry.

### 2026-11-30 Hosted grid source authorization

Owner capstone-agent. Branch `fix/hosted-grid-source-authorization` targets
dev. Require operator access to deployment-level grid data in hosted stages.
The workbench uses the current Thread's gateway binding. Local access keeps
its existing authorization behavior.

- [x] Verify the authorization matrix against a synthetic grid source.
- [x] Pass the scoped access gate and verify the installed local entry point.
  Merge `6c9e2bfb` passed the macOS gate. The rebuilt local image passed
  the three stage profiles with a synthetic source.

### 2026-11-30 Large resource execution acceptance

- [x] Upload and publish one 1 GiB resource on local-dev. Confirm the first
  128 parts after reconnect and verify the full digest in the background.
- [x] Open the same admitted resource in a real Native task. Read every byte,
  verify the published digest and read-only permissions, and download the
  verification report. Runtime source `6c9e2bfb`, client checkout `a378368b`.

### 2026-11-30 Simulator evidence write recovery

Owner grid-simulator. Branch `fix/atomic-evidence-cleanup` targets dev. Retain
existing evidence and remove the failed write's temporary file if possible.

- [x] Inject file sync and replacement failures. Verify the existing evidence
  stays intact and no temporary file remains.
- [x] Pass the focused simulator evidence gate and integrate into dev.
  Merge `21a34d86` passed macOS. All 39 local tests passed.

### 2026-12-01 Gateway response-loss diagnostics

Owner capstone-agent. Branch `fix/gateway-response-loss-projection` targeted
`dev`. The Native host asks the task gateway for a diagnostic that matches
the task, call and tool.

- [x] Verify the matching call and the other call through the Native host.
- [x] Pass the macOS conversation runtime gate and integrate into `dev`.
  Merge `bb051c7b` includes the App test correction for session creation.
- [x] Verify the installed Worker and record the local image `fe8c7068eda1`.
  The matching call received the diagnostic. The other call did not.

### 2026-12-01 Deleted Goal planning and review candidates

Owner capstone-agent. Branch `fix/goal-review-deleted-candidate` targets dev.
Continue the current scan if the selected Thread is deleted before reading
its snapshot or committing its planning or review result.

- [x] Verify both deletion boundaries for planning and review.
- [x] Pass the focused Goal gate and integrate into dev. Merge `614f5722`
  passed the macOS gate. The local PostgreSQL run passed 236 tests. The
  installed Worker processed the next candidate in both phases after a
  deletion at either boundary.

### 2026-12-01 Deleted Goal continuation candidates

Owner capstone-agent. Branch `fix/goal-deleted-candidate` targets dev. Skip a
Thread deleted during continuation lookup or admission and process the next
candidate in the same scan.

- [x] Verify both deletion boundaries with a later eligible Thread.
- [x] Pass the scoped Goal gate and verify the merged revision. Merge
  `880955bc` passed the macOS Goal gate. The focused local run passed 235 tests.

### 2026-11-30 Goal admission for archived Threads

Owner capstone-agent. Branch `fix/goal-archived-candidates` targets dev.
Match in-memory and PostgreSQL candidate selection for archived Threads.

- [x] Verify that archive hides a pending Goal and restore makes it eligible.
- [x] Pass the focused Goal gate and integrate into dev. Merge `8fd70e15`
  passed the macOS Goal gate. A command rejected during archive is eligible
  after restoring the Thread.

## 2026-12-22 主线收口

[开发基准及恢复点](../../reviews/2026-12-22-dev-alignment.md)已记录。按用户要求暂停场站验收和制品设计。恢复时一并定义逐轮主制品、辅助制品、会话选用版本与历史追溯。
