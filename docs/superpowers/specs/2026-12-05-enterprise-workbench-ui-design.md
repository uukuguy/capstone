# Capstone 企业工作台全界面统一重构设计规范

## 1. 设计背景与全工作台统一愿景

随着「数据导图」（[GatewayMap.tsx](../../../packages/capstone-app/src/GatewayMap.tsx) + [gatewayMap.css](../../../packages/capstone-app/src/gatewayMap.css)）完成 TheBrain 聚焦重构与跨仓 `gateway-directory-facts/1` 对接，右栏展示区已率先树立了**暖纸编辑风 + 固定顶栏 + 全高画布 + 三档容器响应 + 检视抽屉**的体验标杆。相比之下，工作台其余区域（左栏、对话顶部横幅、输入区、右栏「成果」「上下文」「任务计划」「电网图」外壳）仍沿用早期的 `<details>` 垂直堆叠与多处补丁样式，跨区体验出现明显断层：

1. **右栏内部体验割裂**：「成果」顶部折叠目录与正文抢高度、依赖脆弱的 `:has(iframe)` 分支；「上下文」把面向普通用户的「任务上下文」与 Token 调试器混为一页；「任务计划」Goal/Mission 仅有 24 行 CSS 且计划框被限高 `12rem (192px)`；「电网图」把多段说明、JSON 缺口与大号提问框堆在画布上下。
2. **输入区与跨区联动噪音大**：存在 `/context` 弹出小窗与右栏「上下文」两套入口；`thread-task-strip` 与底部工具栏按钮过多，打开右栏时极易折成 2–3 行；`/goal` 与 `/mission` 缺少轻量模式切换引导。
3. **左栏长会话检索效率不足**：在会话数达到数百条时缺少即时检索与「运行中 / 置顶」筛选，也缺少工作空间级快捷跳转面板（`⌘K`）。

本规范基于 [企业任务界面基线](2026-10-15-enterprise-task-ui-design.md) 与 [数据导图重构设计](2026-12-04-gateway-mindmap-design.md)，统一 **深松绿导航 + 暖白对话区 + 暖纸展示区** 设计语言，确立 **四波次（Wave 1 → Wave 4）渐进交付路线**，在不破坏已验证对话主链与安全契约的前提下分步完成全工作台升级：

- **Wave 1（P0）**：沉淀共享暖纸工作台壳（`workbenchChrome.css`、`WorkbenchShell.tsx`、`WorkbenchInspectorDrawer.tsx`）与 **一键布局预设切换**（`WorkspaceLayoutPresets.tsx` 支持 `完整三栏 / 对半两栏 / 中宽右栏 / 右栏全屏`），收口右栏页签顺序（移除常驻「过程记录」、将「采用为任务交付」收入抽屉、「Debug」固定置末），交付 **「成果」工作台** 与有界 ZIP 打包接口（`POST /api/v1/threads/{thread_id}/products/bundle`）。
- **Wave 2（P1）**：交付 **「上下文」双视角观察台**（`任务上下文` 与 `模型请求` 智能入口联动、全量可横滚 SVG 趋势轴、内联压缩拐点、搜索/按 Token 降序/任意两次请求 Diff）及快照索引 `estimated_tokens` 增量字段。
- **Wave 3（P2）**：交付 **「任务计划」工作台**（重构 `GoalControls.tsx` 与 `MissionStatus.tsx`，消除 `12rem` 限高与原始文字列表）+ **输入区三层减噪收口**（统一 `/context` 与右栏任务上下文、增加普通/Goal/Mission 轻量模式切换）。
- **Wave 4（P3）**：交付 **左栏效率增强**（会话检索、`全部 / 运行中 / 置顶` 筛选、两层紧凑页脚与 `⌘K` 快捷面板）、**「电网图 / 电气拓扑」外壳套壳**（保持 `LargeNetworkView.tsx` WebGL 渲染引擎 100% 不变，释放全高画布并将缺口与提问收进检视抽屉）与 **会话区顶部状态横幅统一**。
- **全工作台可交互原型**：[enterprise-workbench-redesign-prototype.html](../../design/enterprise-workbench-redesign-prototype.html)。

---

## 2. 全局空间布局与共享设计系统（Shared Shell & Tokens）

### 2.1 三栏空间骨架与页签治理

桌面全屏下采用经典三区协作布局，窄屏与手机端按断点优雅退让：

```text
+-------------------+-----------------------------------+--------------------------------------+
| 左栏 · 深松绿导航 | 中区 · 暖白对话与三层减噪输入区   | 右栏 · 暖纸展示工作台（按需展开）    |
| (180–360px 可调)  |                                   |                                      |
| - 品牌与工作空间  | - 统一顶部状态横幅 (按需折叠)     | 页签顺序（严格固定）：               |
| - 搜索 / ⌘K / 筛选| - 对话流与内联过程 (保持 13px)    | [任务计划?] | 数据导图 | 上下文 |    |
| - 置顶 / 最近会话 | - 三层输入区：                    | 成果 | [电网图/电气拓扑?] | [Debug]  |
| - 两层紧凑页脚    |   1. 条件化活跃上下文筹码条       |                                      |
|                   |   2. 简洁文本输入与主操作按钮     | 共享壳层 + 三档 @container 自适应    |
|                   |   3. 单行工具栏 + 右侧智能指示器  | + 右侧/底部滑出检视抽屉              |
+-------------------+-----------------------------------+--------------------------------------+
```

右栏页签边界治理（[ThreadWorkAdapter.tsx](../../../packages/capstone-app/src/ThreadWorkAdapter.tsx)）：

| 页签 | 状态 | 说明 |
| --- | --- | --- |
| `task-plan`（任务计划） | **Wave 3 重构** | 存在 Goal 或 Mission 引用时置于首位。 |
| `gateway-map`（数据导图） | 保持不变 | 维持现有 `GatewayMap` TheBrain 双维脑图实现。 |
| `instruction-context`（上下文） | **Wave 2 重构** | 双视角观察台，支持从页签/输入指示条/执行记录智能定位。 |
| `products`（成果） | **Wave 1 重构** | 多格式成果工作台；「采用为任务交付」内收至检视抽屉，不再动态新增页签。 |
| `process-products`（过程记录） | **Wave 1 移除常驻** | `client.supportsProductIndex === true` 时不再挂载顶层页签，仅保留为接口不可用时的兼容降级折叠块。 |
| `source-topology` / `model` | **Wave 4 外壳套壳** | 保留 `LargeNetworkView` / `NetworkView` 渲染内核，仅套用 `WorkbenchShell` 外壳。 |
| `debug`（Debug） | **Wave 1 置末保留** | 从 `taskViews` 拆出，仅在 `debugThread === currentId` 激活时追加到页签**最末位**，样式令牌对齐暖纸。 |

### 2.2 统一视觉令牌与无障碍基线（`workbenchChrome.css`）

| 区域 | 令牌 | 值 / 约定 | 用途 |
| --- | --- | --- | --- |
| 左栏导航 | `--nav-bg` / `--nav-surface` / `--nav-ink` | `#1e2d26` / `#273a31` / `#e5ece6` | 深松绿工作空间与会话导轨 |
| 展示主墨 | `--wb-ink` / `--wb-ink-strong` / `--wb-muted` | `#1f332b` / `#15251e` / `#55645c` | 正文、标题与次级辅助信息 |
| 展示纸面 | `--wb-paper` / `--wb-canvas` / `--wb-surface` | `#f4f3ed` / `#f6f5ef` / `#fffef9` | 衬底、暖纸背景与象牙卡片面 |
| 语义强调 | `--wb-emerald` / `--wb-slate` / `--wb-brass` / `--wb-danger` | `#245b47` / `#345678` / `#8a6220` / `#9e3628` | 主选中、技术/指标、警告/压缩、失败/移除 |
| 边框焦点 | `--wb-line` / `--wb-line-soft` / `--wb-focus` | `#d6dcd0` / `#e4e8de` / `#9a712e` | 结构边界与 `:focus-visible` 2px 外框 |

所有区域强制遵守：正文对比度 `>= 4.5:1`（WCAG AA）、**全界面矢量 SVG 图标禁用 emoji**、尊重 `prefers-reduced-motion: reduce`、严禁任何页面级水平滚动。

### 2.3 全高容器与三档 `@container` 响应式（`WorkbenchShell.tsx`、`WorkbenchInspectorDrawer.tsx`）

共享工作台容器使用 `height: 100%; min-height: 0; display: flex; flex-direction: column; overflow: hidden; container-type: inline-size; container-name: workbench-pane;`，彻底废除 `:has(iframe)` 与 `:has(.pptx-preview)` 的 CSS 结构分叉。

| `@container workbench-pane` | 典型场景 | 左侧导轨 / 选择器 | 主舞台 | `WorkbenchInspectorDrawer` |
| --- | --- | --- | --- | --- |
| **窄栏 `< 640px`** | 桌面默认 1/3 右栏（~440px）、手机 `390px` | 顶栏折叠下拉框（**选中即自动收起**） | 全宽 `100%`；设 `scroll-padding-bottom` 避让底部浮层 | 底部毛玻璃浮动抽屉（`max-height: 58%`），`Escape` 关闭并把焦点归还触发按钮 |
| **中栏 `640px – 959px`** | 拖宽右栏（~720px） | 可折叠左侧导轨（`228px`） | `minmax(0, 1fr)` | 右侧滑出覆盖抽屉（`320px`） |
| **宽栏 / 全屏 `>= 960px`** | 右栏全屏（`1280px–1920px`） | 可折叠左侧导轨（`248px`） | `minmax(0, 1fr)`（正文约束 `72ch`） | 右侧停靠固定分栏（`320px`），形成三栏阅读工作台 |

### 2.4 一键布局预设切换（`WorkspaceLayoutPresets.tsx`）

在保留原有分隔条手工拖动调整比例与 `X` 关闭右栏（专注对话）的基础上，将右栏工具区单一的 `RotateCcw` 重置按钮升级为 **一键缺省布局切换组**，用户可按当前阅读或对照需求一键切换 4 种标准桌面布局：

| 预设标识 | 按钮文案 | 左栏状态 | 右栏状态 | 对话区比例（`share`） | 1440px 下典型分配与触发的 `@container` 断点 |
| --- | --- | --- | --- | --- | --- |
| `three-column` | **三栏**（完整三栏） | 展开（`open = true`） | 展开（`expanded = false`） | `62%` | 左栏 `224px` + 对话 `~750px` + 右栏 `~460px`（触发窄栏 `<640px`） |
| `split-half` | **对半**（对半两栏） | 收起（`open = false`） | 展开（`expanded = false`） | `50%` | 对话 `~716px` + 右栏 `~716px`（触发中栏 `640–959px` 左侧导轨） |
| `wide-right` | **宽右**（中宽右栏） | 收起（`open = false`） | 展开（`expanded = false`） | `40%` | 对话 `~572px` + 右栏 `~860px`（适合宽表/图谱对照同时保留对话） |
| `fullscreen` | **全屏**（右栏全屏） | 隐藏 | 全屏（`expanded = true`） | — | 右栏 `100%`（触发宽栏 `>=960px` 三栏阅读工作台） |

- **原子状态联动**：[workspaceNavigationContext.ts](../../../packages/capstone-app/src/workspaceNavigationContext.ts) 在 `WorkspaceNavigationState` 增补 `setOpen: (open: boolean) => void`（由 [WorkspaceNavigationFrame.tsx](../../../packages/capstone-app/src/WorkspaceNavigationFrame.tsx) 的 `changeOpen` 提供），确保点击预设时同步更新左栏展开态、右栏 `expanded` 态与 `share` 比例，并持久化至既有 `localStorage` 键（`${layoutStorage}.navigation-open` 与 `shareStorage`）。
- **手工拖动兼容**：拖动分隔条偏离预设几何（`Math.abs(share - presetShare) > 2`）后，自动清除预设按钮高亮态，点击任意预设按钮仍可一键吸附恢复；窄屏移动端（`<= 760px`）隐藏桌面分栏预设，仅保留全屏/收起按钮。

---

## 3. Wave 1（P0）：「成果」工作台与有界 ZIP 打包

### 3.1 目录导轨与窄栏选择器（`ProductDirectoryRail.tsx`）

- **范围条与即时筛选**：存在 `instructionScope` 时显示 `本条指令` 范围条与一键切回 `全部产物`；提供即时文件名搜索与类型筛选胶囊（`全部` / `交付` / `报告` / `表格` / `图表` / `代码` / `记录`）。
- **语义分组与高密度条目**：保留 `任务交付`、`主要产物`、`支撑图表与数据`、`过程产物与记录`、`历史版本` 分组（后三组默认折叠，搜索命中时展开）；条目展示格式 SVG 图标、格式徽章（`HTML`/`MD`/`CSV`/`XLSX`/`DOCX`/`PPTX`/`PDF`/`SVG`/`结果`）、标题、**人类可读文件大小**（消费 `entry.byte_size`）、紧凑时间、状态点与 `vN` / `已采用` 标记。
- **多选打包**：开启 `多选打包` 后可勾选 `native_file` 与 `task_delivery`，底栏展示选中数量、总大小与 **`打包下载 (N)`** 按钮。

### 3.2 统一文档头部与全格式阅读画布（`ThreadProductsWorkspace.tsx` + `ProductPreviewStage.tsx`）

- 所有格式（含 HTML `iframe`、PDF、全屏 PPTX）共享统一顶部文档栏，**全屏 PPTX 也不再隐藏标题与操作按钮**：导轨开关 + 格式图标 + 标题 + 元信息胶囊（格式 · 大小 · 版本 · 状态）+ 显性动作（**引用到下一轮 / 摘录**、**下载**、**定位指令**、**版本与来源抽屉开关**）。
- **大文件直连下载**：下载按钮优先走服务端 `entry.download_url` 流式下载，避免等待全量 base64 解码；保留 `parseProductResolution` 的 SHA-256 校验与 `historical_only` 边界。
- **阅读增强**：Markdown / DOCX 正文约束 `max-width: 72ch` 居中于暖纸面，标题 `>= 3` 时提供可收起文档大纲（TOC）；图片/SVG 提供 `- / 100% / + / 适应` 缩放控制；HTML 保持 `sandbox=""` + CSP `srcDoc` + 宽表横滚。

### 3.3 产物检视抽屉（`ProductInspectorDrawer.tsx`）

1. **版本与采用**：可视化版本演化时间线、`当前采用` 徽章、一键「采用为任务交付 / 改用此版 / 清除采用」、行级高亮差异对照（重构 [ProductComparison.tsx](../../../packages/capstone-app/src/ProductComparison.tsx)）；内部 `series_id` 与哈希折叠在「技术标识」中。
2. **来源与依据**：上游引用成果快跳、`dependencies` 依赖跳转与 `ResourceReadSources`（可视化字节覆盖率进度条 + 文件名，64 位 SHA-256 与字节偏移收入折叠区）。
3. **局部引用**：收敛 Markdown 段落选择器（[ProductParagraphPicker.tsx](../../../packages/capstone-app/src/ProductParagraphPicker.tsx)）、结果表格行引用与大文件开头摘录。

### 3.4 Wave 1 后端增量契约（`thread_products.py`）

- 新增 `POST /api/v1/threads/{thread_id}/products/bundle`（请求 schema `capstone-product-bundle-request/1`：`{ refs, bundle_name? }`）。
- **安全与有界约束**：共用 `authorize(request)`；校验 `1 <= len(refs) <= 50` 且每项 `ref.thread_id == thread_id`；仅允许 `origin in {'native_file', 'task_delivery'}`（拒绝 `process_record` / `domain_result`）；累加未压缩字节上限 `100 MiB`（`104_857_600` bytes）；逐项核对 `SHA-256 == ref.digest`；通过 `PurePosixPath(name).name` 清洗成员名并去重，严防路径穿越；流式返回 `application/zip`（附 `Content-Disposition` 与 `X-Content-Type-Options: nosniff`），不改动 PostgreSQL 表结构。

---

## 4. Wave 2（P1）：「上下文」双视角观察台与单条 Token 估算

### 4.1 智能入口与双视角切换

- 顶栏分段切换 **`任务上下文`** ｜ **`模型请求`** + 同步指令筛选器 + **`定位指令`**。
- **智能定位**：点击右栏「上下文」页签或输入区 `管理资料与上下文` → 进入 **`任务上下文`**；点击输入区右下角 Token 指示条或对话执行记录内图标 → 直达 **`模型请求`** 并聚焦对应 `request_id` / `dispatch_id`。

### 4.2 视角一：「任务上下文」（`TaskContextWorkbench.tsx`）

1. **生效输入区**：
   - **上传资料**：直接接管并统一原 `/context` 弹窗能力（勾选纳入/排除、大小/版本显示、移除资料），同时在有模型目录对象时保留 `自动 / 包含 / 排除` 控制。
   - **已引用历史成果**：展示 `contextProductRefs` 与草稿引用，点击一键跳转「成果」定位该产物。
   - **运行环境与能力范围**：只读显示当前绑定网关实例、模型预设与启用能力组。
2. **结构化任务状态与变化**（重构 [TaskContextPanel.tsx](../../../packages/capstone-app/src/TaskContextPanel.tsx)）：卡片化展示 `已完成`、`待完成`、`缺陷与阻塞`、`验收状态`、`任务交接`；相对前序修订的变化用 `新增` / `变更` / `移除` 徽标与可读摘要呈现；原始 `task_state` JSON 折叠收在底部「技术原始修订 JSON」。

### 4.3 视角二：「模型请求」（`ModelRequestWorkbench.tsx` + `RequestEntriesExplorer.tsx`）

- **双口径置顶 KPI + 全量可横滚 SVG 趋势时间轴**：严格分离「当前选中请求（输入/窗口占比、缓存命中、裁剪节省/超限、Provider 回执 vs 估算）」与「当前范围累计消耗」；取消 `.slice(-12)` 截断，支持横向滚动与 `ArrowLeft` / `ArrowRight` 键盘切换；形状 + 填充 + 颜色多重编码（实测/估算/失败），并在轴上**内联标注「压缩」裁剪拐点**，点击联动查看 `压缩前 → 摘要 → 压缩后` 请求链。
- **交互式 4 类输入构成条** + **可检索可排序条目列表**：支持关键词搜索、`SDK 输入顺序 ↔ Token 占用降序` 切换、`仅看较上次变化`、`仅看截断/遮蔽`、`任意两次请求对比`（带行级高亮 Diff）以及**多条目同时展开**（消费 `estimated_tokens`，历史快照缺失时按 `projected_bytes` 确定性换算并标明「按字节估算」）。

### 4.4 Wave 2 后端增量契约（`model_context_diagnostics.py`）

- 在 [checked_snapshot](../../../packages/capstone-agent/src/capstone_agent/model_context_diagnostics.py#L70-L115) 为每条脱敏后的 `row` 增补整数字段 `estimated_tokens`（在脱敏文本上按 CJK/ASCII 轻量确定性口径计算，零外部 tokenizer 依赖），并在 [read_snapshot](../../../packages/capstone-agent/src/capstone_agent/model_context_diagnostics.py#L132-L155) 索引输出中透传。完全向后兼容历史快照。

---

## 5. Wave 3（P2）：「任务计划」工作台与输入区减噪收口

### 5.1 「任务计划」工作台（`TaskPlanWorkbench.tsx` 重构 `GoalControls.tsx` + `MissionStatus.tsx`）

彻底替换当前合计仅 24 行 CSS 的 `<details>` 纯文字列表与 `12rem (192px)` 限高框，纳入 `WorkbenchShell`：

- **置顶控制头部**：目标标题、目标修订徽标（如 `v2`）、统一状态胶囊（`规划中` / `执行中` / `复盘中` / `已暂停` / `部分完成` / `已完成` / `未完成`）、执行进度条（`第 3/5 步 · 次数 4/8`）、截止时间提示，以及显性操作按钮（`暂停目标` / `恢复执行` / `修改目标` / `取消目标` 或 `继续 Mission`）。
- **步骤与子任务流卡片**：
  - Goal 展示每一步序号、指令摘要、预期成果、当前活动步高亮（`aria-current="step"`）与未完成标记。
  - Mission 展示各子任务卡片：执行模式徽标（`主会话直办` / `子会话 Instruction` / `子会话 Goal` / `主会话 Goal`）、状态徽标、可点击依赖关系芯片（`依赖第 1 项`）、修订号、受阻/缺口说明条，以及 **`打开子会话`**、**`查看关联成果`**（直跳「成果」并选中对应产物）快捷按钮。
- **完成条件核对清单**：每条验收标准显示矢量图标 + 判定胶囊（`已满足` / `未满足` / `待核实`）、说明文字及可点击绑定证据/制品引用。
- **整体交付与设置抽屉**：`Goal/Mission 整体交付` 摘要与报告下载卡片、`已核验成果` 一键下载与 `复制续作引用`；目标修改、最大次数（`max_attempts`）与 UTC 截止时间调整收进可折叠设置抽屉或面板，不再打断计划阅读流。

### 5.2 输入区三层减噪收口（`ThreadWorkAdapter.tsx`、`ThreadCommandMenu.tsx`、`CapstoneAssistantThread.tsx`）

**视觉保持与波次边界**：Wave 1 完全不修改输入区；本节改动在 **Wave 3** 落地，并**严格保留现有 `.capstone-composer-root` 一体化白色圆角卡片（`border: 1px solid #dde1d9; border-radius: 10px; background: #fff`）、卡片内部 `.capstone-composer-footer` 的无边框透明小图标按钮（`.thread-settings-trigger`，`13–14px` SVG 图标）、细边胶囊 `.capstone-composer-context` Token 指示与圆形发送键 `.capstone-chat-send`**，**禁止**替换为卡片外部的带边框文字大按钮条。

仅在不破坏现有小图标视觉的前提下，将当前混杂的 `thread-task-strip` 与多按钮工具条收口为清晰稳定的 **三层结构**，避免在 `1280px` 打开右栏时折成 2–3 行：

1. **第一层 · 条件化活跃上下文筹码条**（位于白卡片上方，无引用/无资料时不渲染，零占位）：
   - 紧凑呈现当前挂载的上传资料、历史成果引用筹码与任务接管/续作引用。
   - 右端提供轻量无边框 **`管理上下文`** 入口：桌面打开右栏 **「上下文 → 任务上下文」**（窄屏手机端打开轻量面板兜底），彻底消除原 `/context` 弹窗与右栏「上下文」的认知分裂；同时保留 `/context` 斜杠命令兼容，引导至同一上下文管理入口。
2. **第二层 · 卡片内主文本域**：复用现有自适应 `<textarea>`（无内部边框）。
3. **第三层 · 卡片内单行小图标底栏（`.capstone-composer-footer`）**：
   - 左侧无边框小图标组：上传图标（`ThreadMaterialUpload`）、**轻量模式切换**（无框小图标 + `普通 / Goal / Mission`，让用户无需记忆 `/goal`、`/mission` 即可发起持续任务，同时保留斜杠命令 100% 兼容）、模型预设图标+短名（`LlmProfileMenu`）、技能目录图标、设置图标（`ThreadSettingsMenu` 收纳受管技能/MCP 与会话缓存开关）。
   - 右侧状态与主动作组：轻量状态入口 **`3/5步`**（直达「任务计划」）与细边胶囊 **`42.3k/128k · 33%`**（智能入口直达「上下文 → 模型请求」），紧邻现有圆形 **`发送 / 停止`** 主按钮。

---

## 6. Wave 4（P3）：左栏效率增强、电网图外壳套壳与会话区状态统一

### 6.1 左栏效率增强与 `⌘K` 快捷面板（`WorkspaceNavigationFrame.tsx`、`SessionNavigation.tsx`、`WorkspaceQuickPalette.tsx`）

保留现有跨路由零重绘、`SessionNavigation` 滚动恢复、PostgreSQL 持久化置顶与多工作空间切换能力，做 4 项轻量增强：

1. **顶部即时搜索 + `⌘K` 入口**：按会话标题即时过滤当前列表；点击搜索旁 `⌘K`（或键盘 `⌘K` / `Ctrl+K`）呼出 **工作空间快捷面板（`WorkspaceQuickPalette`）**，支持跨会话跳转、工作空间切换、受管技能/MCP 直达与右栏工作台快跳（按需弹层，不占常驻面积，`Escape` 关闭并归还焦点）。
2. **状态筛选胶囊**：`全部` ｜ `运行中 (N)` ｜ `置顶`（与 `已归档会话` 切换互斥清晰），帮助用户在多任务并发时一眼定位正在运行或暂停待确认的会话。
3. **会话行微状态指示**：正在运行显示松绿脉冲点，暂停待核对/异常显示暖铜提示点，Goal/Mission 会话带极简标签。
4. **两层紧凑页脚**：将原本 4 层堆叠的页脚压缩为两行：第一行合并网关在线状态与归档/清理图标按钮；第二行显示泳道切换与构建版本号（`WorkspaceBuildStatus`），为 `768–900px` 笔记本屏幕多留出约 2–3 条会话展示高度。

### 6.2 「电网图 / 电气拓扑」外壳套壳（`GridSourceWorkspace.tsx`、`ElectricalModelWorkspace.tsx`）

- **渲染引擎零改动**：严格保持 [LargeNetworkView.tsx](../../../packages/capstone-app/src/LargeNetworkView.tsx)（WebGL + Worker 索引 + 相机持久化）与 [NetworkView.tsx](../../../packages/capstone-app/src/NetworkView.tsx) 核心绘制代码不动。
- **套用 `WorkbenchShell` 释放全高画布**：
  - 将原先堆在画布上方的多段说明文字与范围切换收口为**单行紧凑顶栏**：`全网元件 / 站点总览` 切换、可点击钻取面包屑、口径胶囊（如 `交流 >= 220 kV`）、`重新加载`、`检视与提问` 抽屉开关。
  - 将原本堆在画布下方的节点详情、`来源与质量缺口`（结构化缺口摘要 + 折叠快照/规则 JSON）与 `基于此源视图提问`（支持 **`带入对话输入框`** 与 **`在独立源拓扑会话中提问`**）统一移入 `WorkbenchInspectorDrawer`（3 分栏：`选中元件` / `来源与缺口` / `视图提问`），直接回收约 `220px` 垂直画布空间。

### 6.3 会话区顶部状态横幅统一（`WorkspaceStatusBanner.tsx`）

保持 [CapstoneAssistantThread.tsx](../../../packages/capstone-app/src/CapstoneAssistantThread.tsx) 的核心对话流、13px 排版、内联 `ProcessCallTrace` 与 `WelcomeConnections` 稳定不动；仅将顶部 `.thread-work-status` 中零散的原生 `<p role="status">` 提示收口为统一的暖纸折叠横幅组件，规范图标、状态文案与「在新会话继续 / 重试 / 查看原执行」按钮对齐。

---

## 7. 全工作台模块归属矩阵与四波次验收标准

### 7.1 模块归属总表

| 波次 | 新增文件 | 重构文件 | 明确保持不变的核心引擎/契约 |
| --- | --- | --- | --- |
| **Wave 1** | `workbenchChrome.css`、`WorkbenchShell.tsx`、`WorkbenchInspectorDrawer.tsx`、`WorkspaceLayoutPresets.tsx`、`ProductDirectoryRail.tsx`、`ProductPreviewStage.tsx`、`ProductInspectorDrawer.tsx` | `ThreadWorkAdapter.tsx`（页签收口）、`ThreadWorkspace.tsx`、`WorkspaceNavigationFrame.tsx`、`workspaceNavigationContext.ts`、`ThreadProductsWorkspace.tsx`、`ProductComparison.tsx`、`ResourceReadSources.tsx`、`ProductParagraphPicker.tsx`、`threadHttpTransport.ts`、`thread_products.py`（`/products/bundle`） | `threadProducts.ts` SHA-256 校验与解析、`NativeFileContent` 沙箱预览、`GatewayMap.tsx`、`canary_compatibility_guard.py` |
| **Wave 2** | `TaskContextWorkbench.tsx`、`ModelRequestWorkbench.tsx`、`RequestEntriesExplorer.tsx` | `InstructionContextPanel.tsx`、`TaskContextPanel.tsx`、`RequestContextEntries.tsx`、`ThreadWorkAdapter.tsx`（智能入口）、`model_context_diagnostics.py`（`estimated_tokens`） | `instructionContext.ts` 观测投影、`RequestContextBody.tsx`、历史快照兼容边界 |
| **Wave 3** | `TaskPlanWorkbench.tsx`、`TaskPlanCriteriaList.tsx` | `GoalControls.tsx`、`MissionStatus.tsx`、`ThreadWorkAdapter.tsx`（三层输入区）、`ThreadCommandMenu.tsx`、`ThreadContextPanel.tsx`、`CapstoneAssistantThread.tsx` | `goalMode.ts` / `missions.ts` 协议状态机、斜杠命令 `/goal` `/mission` `/context` `/debug` 解析 |
| **Wave 4** | `WorkspaceQuickPalette.tsx`、`WorkspaceStatusBanner.tsx`、`GridInspectorDrawer.tsx` | `WorkspaceNavigationFrame.tsx`、`SessionNavigation.tsx`、`GridSourceWorkspace.tsx`、`ElectricalModelWorkspace.tsx`、`ThreadWorkAdapter.tsx` | `LargeNetworkView.tsx` WebGL 渲染、Worker 索引、`sessionNavigationState.ts` 置顶与滚动恢复、对话正文排版与 `ProcessCallTrace` |

### 7.2 分波次验收门槛

每一波次单独建立分支与 TDD 实施计划，独立执行定向检查并合入 `dev`：

1. **Wave 1 验收**：前端 Vitest（目录搜索筛选、ZIP 多选边界、全格式统一头部含 HTML/PDF/PPTX 全屏、抽屉 `Escape` 焦点归还、系列采用与 Diff）；后端 Pytest（`/products/bundle` 越权/数量/体量/SHA-256/路径穿越/合法 ZIP 流校验）；Playwright `1440px`/`1280px`/`390px` 零溢出与真实 `local-dev` ZIP 下载核验。
2. **Wave 2 验收**：前端 Vitest（页签/Token条/执行图标智能定位、>12 次调用全量时间轴与键盘切换、压缩拐点联动、按 `estimated_tokens` 及旧快照 `projected_bytes` 降序排序、任意两次请求 Diff）；后端 Pytest（脱敏后 `estimated_tokens` 准确性与旧快照兼容）。
3. **Wave 3 验收**：前端 Vitest（Goal/Mission 步骤与依赖卡片渲染、验收清单证据跳转、取消 12rem 限高、输入区三层模式切换与 `管理资料与上下文` 联动、窄屏兜底弹层）；`1280px` 与 `390px` 下输入区不折行挤占对话区。
4. **Wave 4 验收**：前端 Vitest（左栏搜索与 `运行中/置顶` 筛选、`⌘K` 面板键盘可达与焦点归还、电网图套壳后面包屑与抽屉提问带入输入框、不重绘现有 `LargeNetworkView`）；`1440px`/`1280px`/`390px` 全应用联合布局与焦点遮挡检查。
