# 在应用后端复用已核查的取数步骤

适用范围为受信任的应用后端。应用负责登录态、工作空间、业务口径、签认和历史回执。模型及浏览器只能提交待审选择，不能提供授权结果、历史回执、已核实数值或执行回调。下面的接口不新增公开 HTTP 路由，也不改变专业答案的保证级别。

与 capstone-supervision 的协作范围见[应用契约交接单](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)。本指南说明提供方接口，具体页面、业务权限和方法发布由采用方负责。

## 从会话形成方法

1. 在已授权的 Thread 里选择一次已结束的 Attempt。通过 `GET /api/v1/threads/{thread_id}/gateway-calls?attempt_id=...` 展示候选。按返回的游标续读。保存选中的调用 ID、可变顶层参数、必需列和前置步骤。只选择可重复读取的业务操作。
2. 用 [ReviewedRetrieval](../../packages/capstone-agent/src/capstone_agent/reviewed_retrieval.py) 在服务端重新读取首屏至末屏。它检查来源身份、调用参数摘要、完整性和步骤拓扑。缺失来源的历史轨迹需重新取证。目录后来选择的实例不能证明过去的调用来源。
3. 应用将业务问题、适用范围、对象集合、单位、允许误差、结论定义、Domain Pack 版本及负责人绑定到不可变的 `purpose_revision`。同一版本不得改义。将候选摘要与应用记录一起保存。回放仍需读取原始获授权轨迹。轨迹被压缩后，保留已保存的结果资源，重新探索并签认新方法。
4. 用 `rehearsal=True` 执行原参数。应用将结果同原始快照对照，包括结构、对象、单位和容差。确认覆盖后再由复核人签认并记录方法摘要、签认号和允许的参数范围。演练不能产生已核实结论。签认失败保留上一有效版本。

## 接入已有服务

```python
from capstone_agent.reviewed_retrieval import ReviewedRetrieval, Selection
from capstone_agent.reviewed_claims import review_claims, compare_claims

runner = ReviewedRetrieval(
    service=thread_service, uploads=resource_uploads,
    authorize=can_read_attempt, resolve_grant=resolve_current_grant,
    review=lookup_approved_revision, execute=run_registered_plan,
    open_artifact=open_verified_artifact,
)
selection = (Selection("series", selected_call_id, parameters=("window",),
                       required_columns=("object", "window", "unit", "value")),)
source = (thread_id, attempt_id, selection, purpose_revision)
candidate = runner.candidate(*source)
trial = runner.replay(*source, rehearsal=True)
# 先完成应用签认，再在新的授权请求中执行以下操作。
run = runner.replay(*source, parameters={"series": {"window": new_window}},
                    prior=private_ledger_previous_run)
report = review_claims(resource_uploads, run,
                       approved_claims=reauthorize_and_load_definitions,
                       max_bytes=processing_budget,
                       prior=private_ledger_previous_report)
changes = compare_claims(previous_authorized_report, report)
```

参数名仅作示例。字段与变换由应用选定的 Domain Pack 解释。每个请求都要绑定当前用户和工作空间。

| 服务 | 必须实现的行为 |
|---|---|
| `authorize(thread, attempt)` | 只对已授权读取并可保存资源的请求返回 True。 |
| `resolve_grant(trace, args)` | 校验当前连接、实例、修订、只读工具和具体参数。返回 `Grant(scope_revision, snapshot_revision)`。授权范围或主体变化时更新范围版本。没有源端稳定快照时传 None，禁止从契约版本推测数据版本。拒绝时抛出 PermissionError。 |
| `review(method_sha256, parameters)` | 从应用签认台账核对当前人、方法版本、有效期和参数范围。返回不可变签认号。未签认、撤销或越权时拒绝。 |
| `execute(document)` | 调用[只读取数计划](../../packages/capstone-agent/src/capstone_agent/gateway_retrieval_plan.py)或者已注册的私有控制服务。禁止使用客户端指定的地址。 |
| `open_artifact(id)` | 使用同一授权存储的 open_verified 上下文或等价的校验流，提供流、摘要、媒体类型和长度。跨服务实现需按块读取。 |
| `uploads` | 使用 [ResourceUploads](../../packages/capstone-agent/src/capstone_agent/thread_resources.py)。分块转存后校验 SHA-256，返回 Thread 内的资源 ID 和精确版本。 |
| `approved_claims(run)` | 在每次调用时核对当前来源授权与签认。按方法版本和本轮输入读取已批准的 [Claim](../../packages/capstone-agent/src/capstone_agent/reviewed_claims.py) 列表。只能使用服务端回执。复核期间可能多次调用。 |

同一次回放可能多次调用 `authorize`、`review` 和 `resolve_grant`。宿主实现应在每次调用时读取当前授权、签认和来源修订，并能重复查询。适配器在步骤执行、旧资源复用和结果发布的边界重新核对，并在返回前按依赖顺序复查成功步骤的来源。Thread 权限或签认失效时，本次回放不会返回已签认回执。单个来源的授权或快照变化只阻止受影响步骤及其依赖，其他获准步骤可以继续。

这些检查点不能与外部系统中的撤销操作形成原子事务。撤销发生在资源上传期间时，已发布资源可能留在 Thread 存储中。宿主必须继续对资源读取执行当前授权检查，并在需要时使用其自己的事务或租约保障更严格的撤销时效。

## 更新与失效

- 每一步的参数和前置步骤版本进入输入摘要。依赖是失效关系，不把上一步原始响应注入下一步。当前只支持应用声明的独立读取和有序依赖。动态参数推导须重新探索或交给独立的领域操作。
- 只有方法、签认、授权范围、稳定快照、依赖、参数和已发布资源均匹配才复用。未知快照重新读取。依赖不明时应用应省略 prior 并全量执行。禁止直接使用浏览器传回的 prior 或 report。
- 部分失败时，保存成功步骤及其引用，依赖项显示受阻。恢复时传入服务器保存的同一范围回执。未知覆盖只允许 observation_only 留作观察。它不能签发数值、阈值或排名。
- 结论按对象、时间窗、单位和字段定位。阈值使用严格大于，降序名次为比当前值大的对象数加一。同值并列。结果卡片直接显示 result、source_value、row_index、resource 和方法摘要。自由文本不能提升保证级别。缺行、单位冲突、重复对象、失效摘要或预算不足均保留草稿。
- `prior` 只能取自宿主重新授权的私有报告台账。结论复核总是读取并验证当前资源和完整窗口。目标值和阈值结论依赖目标行及窗口的完整性检查，排名依赖整个窗口。方法、签认、授权范围、参数、前置依赖、结论定义或相关数据变化时重新计算。缺少依赖身份时不复用。返回的 `evaluation` 区分复用和重新计算的结论；全部结论绑定当前资源，即使结果值不变，证据版本变化也会显示在比较中。
- 本适配器不修改历史报告。宿主在新报告失败或仍为草稿时保留上次有效版本和诊断，并按自身授权规则提供历史回查。方法的批准、撤销、有效期和版本台账由宿主负责。
- 草稿不代表已核实结果。比较时，未解决的草稿保持待复核，即使两次草稿的文字相同。方法版本变化单独显示，步骤输入摘要不匹配时不得引用该步骤的资源作为已核实证据。
- 变更比较区分新增、删除、方法变更、值变化、证据变化和待复核。展示版本独立保存。更新前比较受影响的卡片和完整重算结果。完整性前提仍取决于来源对所选范围的声明与应用对适用范围的批准。

## 验证边界

[回归测试](../../packages/capstone-agent/tests/test_reviewed_retrieval.py)覆盖内存和隔离 PostgreSQL。现有适配器逐块保存响应，结构化 MCP 响应仍受单次处理预算限制。结论读取器每次解析一个预算内的 JSON 分片，超额返回 partition_required。超大表需源端分区和领域级合并。该实现没有为历史业务案卷自动签认，也未替独立应用部署界面或台账。
