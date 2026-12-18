# 协作对齐工作模式设计

2026-12-19 起，确认流程按[重大选择与接续](2026-12-18-alignment-dialogue.md)实施。下文的预选、超时执行和默认保存仅记载旧行为。默认工作模式仍待业务验收。

2026-12-18 [协作对齐 2.0](2026-12-18-alignment-dialogue.md)补充默认模式方向、即时业务进展和手动决策。以下为现有模式基线，隔离原型尚未切换产品默认值。

状态：设计已于 2026-12-08 获用户接受；实现进行中。
归属：capstone-agent（后端与 Harness）、capstone-app（前端）。
目标分支：dev，经范围明确的 PR 合入。

## 1. 目的

当前每条指令都被当作一次性完成的重型任务。用户意图与 capstone-harness 加
data-gateway 的正确执行之间，对齐过程长期处于探索模式，常见 20–70 轮 LLM 调用。
本设计增加一种显式工作模式 `协作对齐`。开启后，系统先用工作空间已有认知定位，
遇到关键分歧时停下请用户确认一次，再从原现场继续执行。

## 2. 模式开关与隔离

- 请求字段 `work_mode` 取值 `standard` 或 `aligned`。缺省等于 `standard`。
- `standard` 路径不改动：不注入新提示，不注册新工具，不做先验召回，不渲染新卡片。
- 新会话默认关闭。开启状态保存在输入草稿中，只对当前会话有效。
- 运行配置 `CAPSTONE_ALIGNMENT_MODE=0` 可整体关闭入口。入口开关通过输入目录 `alignment_mode.enabled` 公布。

## 3. 架构

```mermaid
flowchart TD
    U[用户指令] --> M{work_mode}
    M -- standard --> OLD[既有执行链路]
    M -- aligned --> L0[L0 先验召回: 数据导图 + 口径卡]
    L0 --> RUN[Harness 轻量探查与执行]
    RUN --> G{关键分歧?}
    G -- 否 --> DONE[直接取数并交付]
    G -- 是, 本指令未确认过 --> CP[agent_align_checkpoint]
    CP --> CARD[对话内联确认卡]
    CARD --> RESP[用户点选或回复]
    RESP --> SAVE[可选: 保存口径卡]
    RESP --> RESUME[source_attempt_id 续跑, 沿用已查观察]
    DONE --> STEER[运行中经 queue_instruction 纠偏]
    RESUME --> STEER
```

### 3.1 L0 先验召回

- 数据来源：`GatewayMapStore` 已确认的对象、类型、指标、关系，以及工作空间口径卡。
- 召回为确定性词面匹配（ASCII 词加 CJK 双字）。已确认节点加权。
- 先验文本不超过 2400 字节。内存快照不超过 32 KB。
- 先验只是线索，标记 `advisory_prior_knowledge`。它不是 Authority 证据。
  本轮数值与结论必须经网关实测并保留回执。
- 本地只读工具 `agent_workspace_memory` 查询内存快照，不访问上游。

### 3.2 L1 确认点

- 工具 `agent_align_checkpoint` 只在三类情况使用：真实业务歧义、高代价扇出前、目录缺口。
- 同一任务最多一次。由确认续跑的任务只允许因新缺口再次确认。
- 必须带已探明事实和推荐默认项。工具返回 `terminate`，任务以 `needs_alignment` 交付结束。
- 宿主只做确定性校验：模式、次数、结构、长度。是否提问由模型根据事实判断。
- 宿主不写业务关键词路由，也不规定固定首个动作。

### 3.3 L2 纠偏与沉淀

- 运行中纠偏复用既有 `queue_instruction` 通道。
- 口径卡只在用户勾选“记住此口径”或手动保存时写入。用户可在上下文面板查看与删除。
- 口径卡不修改 data-gateway 冻结元数据，不引起 `gateway_publication_changed`。

## 4. 数据契约

确认点 `capstone-alignment-checkpoint/1`：

| 字段 | 约束 |
| --- | --- |
| `checkpoint_id` | `acp_` 加 20 位十六进制 |
| `source_attempt_id` | 产生确认点的任务 |
| `reason` | `ambiguity`、`cost_scope`、`gap_fallback` |
| `summary` | 10–180 字 |
| `confirmed_anchors` | 最多 6 项 `{label, value, source_ref?}` |
| `estimated_scope` | 最多 80 字 |
| `decisions` | 1–3 组，每组 2–5 个选项，必须有推荐项 |
| `remember_default` | 布尔 |

确认响应 `alignment_response`：`checkpoint_id`、`decisions`（0–3 组 `{decision_id, title, option_ids, option_labels}`）、
可选 `note`（最多 300 字）、可选 `remember_card`。只允许与 `work_mode=aligned` 同时出现。

口径卡 `capstone-alignment-card/1`：`intent_summary`（最多 200 字）、`decisions`、`anchors`、`note`、`source`。
每个 `(workspace, connection, instance)` 分区最多 200 张，超出时淘汰最旧的。

## 5. 界面设计

沿用企业工作台暖纸视觉：纸色 `#f4f3ed`、面色 `#fffef9`、线色 `#d8dcd1`、强调色 `#284d3d`。
只用 lucide 矢量图标，不用 emoji。对比度不低于 AA。可点击区域不小于 44px。不使用弹窗，不引起布局跳动。
尊重 `prefers-reduced-motion`。

- 模式开关：输入框底栏的紧凑胶囊，图标 `Compass`，文字 `协作对齐`，`aria-pressed` 表示状态。
- 确认卡：内联在回答中，左侧 3px 强调条。含标题、预计范围、已锚定芯片、1–3 组选项、记住口径复选框、补充说明、主按钮。
- 推荐项默认已选。认可时一次点击 `按此继续`，或按 `Cmd/Ctrl+Enter`。
- 用户也可以直接在输入框打字回复。输入框上方显示可关闭的 `回复确认点` 标签。
- 提交后卡片收拢为一行 `确认点 · 标题 · 已由后续指令接续`，可展开只读查看。
- 窄屏选项纵向排列，按钮占满宽度。

## 6. 边界

- 不修改 `/Users/sujiangwen/sandbox/SGAI/data-gateway`。
- 先验、口径卡、确认响应都不进入 Authority 结果或证据。
- 先验召回失败不得阻塞任务。失败时使用空先验，只记录异常类型。
- 口径卡与导图按工作空间、连接、实例分区隔离。

## 7. 验收

- `standard` 提交的 `sdk_config` 没有 `alignment` 字段，没有新增工具。
- 协议校验：非法 `work_mode`、无模式的响应、格式错误的响应均被拒绝。
- Harness：确认点格式、单次限制、续跑只允许缺口确认、`terminate` 以 `needs_alignment` 交付。
- 前端：推荐项预选、一次点击提交、键盘操作、收拢态、无效内容回退为普通 Markdown。
- 视觉：桌面与窄屏截图核对对齐、换行、对比度、焦点环。
- 待办：实机内网验收与控制台账更新在内网恢复后进行。
