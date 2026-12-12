# Capstone → capstone-supervision 应用接入交接单

2026-12-12 · 提供方 Capstone · 接收方 capstone-supervision · 状态为提供方已整理，接收方自行评估、排期和验收

**接收方可以独立决定是否接入副驾、使用哪种界面、先支持哪项业务。** 本单只描述 Capstone 已提供的能力、使用条件和待协商项。本次交接没有访问接收方仓库或服务。接收方当前版本、实际部署和联调状态由接收方确认。

对照源码使用 [Capstone c096cd8e](https://github.com/uukuguy/capstone/tree/c096cd8e3710293985cccec3acc1a9d29aef4ebe)。这是本轮验证的开发提交。接收方按目标环境核实实际版本、访问权限和功能可用性。以下文件路径均相对于这份 Capstone 源码，独立转交本文件时也可按路径查阅。

## 1. 交由接收方决定的工作

| 工作 | capstone-supervision 自主负责 | Capstone 维护的通用能力 |
|---|---|---|
| 业务副驾 | 是否使用，入口、页面布局、提示语、快捷操作、当前案卷和选中字段的映射，场景切换与用户提示 | Thread 会话、事件恢复、上下文格式、可选 React 组件和 TypeScript 客户端 |
| 数据探索与配方 | 专题、所需字段和单位、对象与时间范围、来源选择、列映射、缺数处理、人工上传与例外补查 | 已授权只读调用、契约检查、分页轨迹、结果画像、版本化资源 |
| 业务操作 | 允许哪些操作、谁可以确认、业务校验、并发控制、幂等执行、审计及撤销规则 | 记录提案、预留处理状态和最终裁决，返回持久回执 |
| 方法发布 | 选择有效步骤，定义参数、依赖和适用范围，复核原始样本与新窗口，批准、撤销、回退和调度 | 按当前授权重读轨迹，核查来源修订，演练、复用、失效和部分失败恢复 |
| 核查与报告 | 规则条文、专业判断、阈值意义、报告结构、人工复核与正式发布 | 按已批准定义核对数值、阈值与排名，保留证据定位、草稿原因和版本差异 |
| 上线与效果 | 自有依赖、身份及工作空间映射、部署、回滚、用户验收、是否统计人工用时 | 提供方契约测试、版本变化说明、通用故障修复和脱敏复现材料 |

接收方的业务规则可由其应用与自有 Domain Pack 分担。登记的 Authority 负责来源事实与计算。案卷状态、监管规则、业务动作名和专题判断都不进入 Capstone Kernel。选用任何一行的能力，都不要求采用表中其余功能。

## 2. 先确定接入方式

- **已有界面**可直接按 Thread v2 契约对接。双方不依赖对方工作树、运行目录、数据库表或私有状态。
- **希望复用组件**可参考 [通用导出](https://github.com/uukuguy/capstone/blob/c096cd8e3710293985cccec3acc1a9d29aef4ebe/packages/capstone-app/src/copilot/index.ts) 中的 `CapstoneCopilotPanel`、`useCapstoneCopilot`、`CapstoneCopilotClient`。这是源码中的可选实现。独立制品、版本分发和升级方式需另行约定。本单没有发布 npm 包，也没有提供 Capstone 主工作台的独立副驾入口。
- **需要确定性执行**可评估受信应用后端适配器。下面的私有控制能力仅供获授权的服务端使用。若目标环境只开放公开 HTTP 契约，先保留探索和草稿，再向提供方提出缺失的接口需求。禁止绕过宿主授权或把控制凭据交给浏览器。

## 3. 接入时需要保持的契约

下表中的 `T` 代表 `/api/v1/threads/{thread_id}`。使用当前授权和工作空间。Thread v2 请求携带 `Capstone-Thread-Version: 2`，代理应双向保留协议与工作空间头，包括提案、轨迹和流式请求。账户模式按宿主会话及 CSRF 约定访问。密钥仅由相应受信后端管理。

| 入口 | 行为与失败处理 |
|---|---|
| `POST /api/v1/threads`、`GET T` | 创建或恢复获授权会话，依据当前快照选择 run、work 和修订。切换案卷时终止旧订阅，清除旧选择，拒绝迟到的旧响应。 |
| `POST T/commands` | 使用 `send_message` 和当前修订。请求头 `Idempotency-Key` 与命令内幂等键相同。202 只表示接收。响应丢失时保留同一命令 ID、幂等键和完整请求体。 |
| `GET T/events?after=…`、`GET T/events/stream?after=…&follow=1` | 按已处理的事件序号续读，去重并按 Attempt 区分执行。遇到要求重新同步的事件时重读快照。失败、取消和中断要向用户显示，已保存结果仍可查看。 |
| `GET T/proposals`、`POST T/proposals/{proposal_id}/resolve` | 提案采用 `capstone-action-proposal/1`。列表按 `after` 和返回的 `next_cursor` 续读。裁决提交 `status` 和可选 `note`。冲突后读取已保存状态。 |
| `GET T/gateway-calls?attempt_id=…&readonly_only=true&status=ok` | `capstone-thread-gateway-calls/1`。冻结一次执行，使用 `cursor` 续读，核对同一 `through_event_seq`。只有末页 `has_more=false`、`complete=true` 且 `limitations` 为空才可进入选步复核。 |
| `GET T/resources`、`GET T/resources/{resource_id}/content?version=…` | 保存 Thread、资源 ID、精确版本、字节数与摘要。读取必须再授权。大文件使用分块上传、受限读取和来源分片，临时下载链接不可作为长期证据。 |

### 发现已开放的能力

先按目标环境与会话的授权检查 `GET T/catalog`。如果应用需要查询已积累的数据口径，可评估 `GET /api/v1/gateway-knowledge/map`、`GET /api/v1/gateway-knowledge/alignment-cards` 和 `GET /api/v1/gateway-knowledge/recall`。按当前来源和访问范围使用，召回结果只是线索。引用当前事实仍须重新取证。

独立领域执行可参考 `packages/capstone-agent/tests/test_external_domain_pack.py` 和 `test_domain_tool_grant.py`。应用选择绑定及准入的工具族，独立包负责语义校验。免模型执行只适用于已授权的确定性步骤。文件交接使用已授权的资源引用，不共享宿主目录。

### 副驾只传必要上下文

组件的 `threadId` 由应用提供。可选 `appContext` 对应命令的 `payload.app_context`。下面是格式示例，标识均为占位值。

```json
{
  "schema": "capstone-app-context/1",
  "source": "case-workspace",
  "summary": "核对当前选中字段的来源与单位",
  "data": {"case_ref": "example-case", "field_ref": "example-field"}
}
```

上下文仅供解释用户意图，不授予资源权限，也不证明数据真实。接收方负责裁剪、脱敏和重新鉴权。组件支持 `standard` 和 `aligned`。使用 `onDistill(traces)` 时，回调仅交出候选调用。接收方决定如何保存、验证和发布方法。

### 业务操作只生效一次

1. 从 `pending` 开始。用户驳回则记为 `dismissed`。同意时先请求 `applying`，收到对应预留后才执行。
2. 接收方在业务后端重新检查操作者、对象、修订及允许的动作。组件传给 `onApplyProposal(proposal, operationId)` 的操作 ID 为 `thread_id:proposal_id`。业务写入和该 ID 的执行回执应在同一事务中保存。
3. 业务成功后提交 `applied`。若业务响应丢失，先按操作 ID 查业务回执。若宿主确认响应丢失，先回读提案状态。无法确认时展示待核对及已有进度，不盲目再次执行业务动作。宿主记录本身不能证明跨系统写入只发生一次。

### 从探索到可复核方法

- 只保存已选调用的身份和方法定义。用 Attempt、事件序号、事件内位置、调用 ID、来源实例、工具修订和参数摘要关联原始轨迹。应用后端从第一页重读并核对，拒绝跨轮、丢页、压缩缺口和被截断参数。禁止用当前连接回填历史实例。
- [后端接入指南](https://github.com/uukuguy/capstone/blob/c096cd8e3710293985cccec3acc1a9d29aef4ebe/docs/guides/reviewed-retrieval.md)说明 `ReviewedRetrieval`、`Grant`、`review_claims` 与 `compare_claims`。后端注入当前授权、已批准方法查询和受信历史记录。原参数演练不产生业务签认。无稳定数据快照时重取。无可靠依赖时全量重算。单步失败时保留独立成功步骤。
- `/gateway-connections/inspect-tools`、`invoke-readonly`、`run-retrieval-plan`、`profile-readonly` 属于私有控制服务。运行计划时核对 `expected_instance_id` 和 `expected_contract_revision`。需要全集时指定 `require_complete=true`。完整轨迹仅证明调用记录齐全。未知数据覆盖只能保留为观察，缺口不得按零处理，不能据此断言排名、阈值或不存在。
- 专业计算继续走已登记的 Authority。若接收方需要新增专业工具，应交付自有 Domain Pack、注册来源和明确的应用授权。检索记录、自由文本与人工判断分别标明来源。

## 4. 建议接收方验收顺序

提供方的可执行样例位于上述固定提交。可按需查阅以下测试中的请求、回执与失败场景。

| 契约 | Capstone 测试文件 |
|---|---|
| 会话、组件回调与断流 | `packages/capstone-app/src/copilot/CapstoneCopilotPanel.test.tsx` |
| 提案与并发裁决 | `packages/capstone-agent/tests/test_action_proposal_postgres.py` |
| 选择与分页 | `packages/capstone-agent/tests/test_gateway_trace_pages.py` |
| 修订、覆盖与重算 | `packages/capstone-agent/tests/test_review_gateway_validation.py`、`packages/capstone-agent/tests/test_reviewed_retrieval.py` |

| 选用的能力 | 最小可复现实验 | 可接受的结果 |
|---|---|---|
| 会话与副驾 | 提问，丢弃首次提交响应，中断事件流，刷新后切换案卷 | 原命令只启动一次，回答可恢复，旧案卷内容不串入新案卷 |
| 提案 | 双击、并发相反裁决、业务成功后断网、撤销权限 | 业务只写一次，冲突可回查，拒绝访问时无副作用 |
| 取数与选步 | 跨页多调用、来源变更、缺列、末页中断 | 有效步骤可以选择，身份或完整性不足的步骤停在草稿 |
| 方法与报告 | 用原始数据演练，再更换对象或时间窗，撤权后重试 | 签认前不能正式运行，权限变化阻断受影响步骤，局部更新和全量重算一致 |

以上是供接收方选择的验收用例。Capstone 的[实施记录](https://github.com/uukuguy/capstone/blob/3f62f8203064ecadbf01f74f1284f5b69ac3a1eb/docs/reviews/2026-12-12-capstone-review-implementation.md)仅覆盖提供方验证。历史样本、组件测试和本地重建均不能代替接收方业务验收。

## 5. 后续只按契约协同

接收方决定采用的能力并在自己的项目记录实现、测试和上线状态。发现缺口时可按下列格式交回最小脱敏样例。无需共享仓库访问权、真实案卷、凭据或整段会话。

```text
接口或 schema 及版本
提供方源码修订或镜像标识，接收方适配版本
预期行为和实际行为
最小脱敏请求、响应状态、必要事件序号和请求标识
是否可稳定复现，受影响的操作，可继续执行的操作
对兼容性、迁移或回退的要求
```

Capstone 侧只在本仓库复现和修复通用契约问题，提供兼容说明、测试样例和可验证修订。业务语义、页面交互及适配问题留在接收方。涉及破坏性变更时，双方先约定新版本、迁移窗口和回退方案，再各自在自己的项目中实现和验收。
