# Live Session Checkpoint

> Updated: 2026-12-20 13:32 CST. **Session remains active — not a final handoff.**

[形式化验证详论](../superpowers/specs/2026-12-20-verified-agent-execution-discussion.md)按原顺序保存十三个问题。第六节列出安徽案例的十四项证明义务，第十二节列出两项原型的验收方法。

已保存[形式化验证研究思路](../superpowers/specs/2026-12-20-verified-agent-execution.md)，并从[核心能力演进笔记](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)链接。尚无选型或实现。下一步仍是确认内网连通后验证 `dky3-dev`。以下为 `c2e43ace2` 保存的 12:47 交接内容，提交数和 HEAD 指当时的功能版本。

## TL;DR

- 分支 `fix/work-wake-activation-limits-20261219` 已推进至 `f6581d0f2`（领先 `dev` 41 个提交，本地已提交、未推送、未合入 `dev`）。
- 状态视图驱动新架构已设为新会话默认执行链路，同时完成：ASD-STE100 进展时间线与确定性回答排版、JSON 结构自动检测修复、双格式报告制品、渐进式单源数据网关认知与 S1 左栏、制品常用格式转换 + 轻量就地编辑（含无损 PPTX 与 Undo/Redo）+ 智能体修订、以及主会话展开/折叠回答防大跳。
- `local-dev` 已按 `f6581d0f2` 完成 `make capstone-local-rebuild`（8/8 容器 Healthy）；内网 `dky3-dev` 因当前断网停留在 `abdac51c0`。下次内网连通后，优先将本分支同步至 `dky3-dev` 做真实业务实测，再整理 PR 合入 `dev` 并刷新控制图。

## Where things stand

- 项目模式：`managed`；活动工作包：`shared-agent`；基线清单：[2026-10-16-enterprise-unified-execution.md](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。
- 分支与工作区：当前分支 `fix/work-wake-activation-limits-20261219`，HEAD=`f6581d0f2`（未推送，未动 `dev`/`main`）；工作区仅剩未跟踪目录 `.observations/`（不提交）。
- 协同进展：`data-gateway` 侧已按交接文档 [2026-12-20-data-gateway-progressive-knowledge-handoff.md](../handoffs/2026-12-20-data-gateway-progressive-knowledge-handoff.md) 完成 r32（`gateway://instance-profile/v1`、国调业内缺省单位、单源隔离），Capstone 侧已完成对接并通过本机 `127.0.0.1:18001/mcp` 实机联调。

| 环境 | 当前提交 | 状态 | 备注 |
| --- | --- | --- | --- |
| `local-dev` (`:8767` / `:5174`) | `f6581d0f2` | 8/8 容器 Healthy | 镜像 `sha256:85f86d87f321...`，容器内 PPTX 母版/转换/编辑冒烟通过 |
| `dky3-dev` (`192.168.72.66:5176`) | `abdac51c0` | 当前断网，未更新 | 仅含前半段状态视图与同会话复用提交；待内网连通后更新 |
| `local-demo` / `cloud-*` / `canary` / `stable` | 未变更 | 保持原状 | 严格未触碰 |

## What this session delivered

1. **状态视图驱动核心链路与默认启用** (`b9c812a3f`..`abdac51c0`, `73ebb33af`)
   - 能力激活唤醒与基于证据的限制解除、只记录不阻断的容错恢复（移除 `no_progress` 强行中断）、因果状态视图投影、单一 `<capstone-answer>` 交付、同会话已验证工作复用（`same_session_verified_work` 带新鲜度与判断指引）。
   - `dky3-dev` 真实三区网关实测通过：首轮 70.9s / 0 拒绝 / `REPLAY_EQUAL=True`；同会话续问 22.1s / 1 轮 0 工具直接复用精确回执。
   - 新会话默认启用状态视图对齐链路，`经典模式（回退）` 收纳至设置菜单，移除输入框显眼「协作对齐」按钮。

2. **ASD-STE100 进展时间线、确定性回答排版与 JSON 自动修复** (`9409b4e0d`..`dc70d5a7d`, `d5401b4f1`, `47ecec8ee`, `2f9b85a38`)
   - 进展显示采用 ASD-STE100 受控词表、累计计时、可折叠时间线；保留领域工具摘要与模型关键决策，潮流不收敛按中性领域事实呈现（修复 `gridctl` stdout 隔离）。
   - 确定性脚本排版 `capstone-answer-view/1`，主会话默认折叠历史回答且摘要非简单截断，展开/折叠按钮加文字标签；C2 冷灰右对齐用户指令分隔框与操作栏中线对齐；移除手动「查看之前的对话」按钮。
   - 新增确定性 JSON 结构检测与修复器 [json_repair.py](../../packages/capstone-agent/src/capstone_agent/json_repair.py)（修复漏闭合花括号、错位嵌套块、全角标点与转义引号）并接入后端与 [AnswerResultView.tsx](../../packages/capstone-app/src/AnswerResultView.tsx)，输出 `answer_json_repaired` 诊断。
   - 智能双格式报告制品合成（摘要 Markdown + 独立 HTML 单页，`3beb13980`）。

3. **渐进式单源数据网关认知中心与 S1 左栏重组** (`24b6508b2`..`0ce3acac6`, `66fd0f831`)
   - 建立单源隔离的实例数据认知（`gateway_instance_dossier.py` + `GatewayInstanceDossier.tsx`），对接 `data-gateway` r32 的 `gateway://instance-profile/v1` 实现 L0 冷启动预热与领域规模展示，去除跨源混杂与 `unit_unknown`。
   - 去重 `recall_prior` 并在主会话时间线展示可展开的知识命中卡片；S1 左栏精简（去除归档抽屉、收纳清理入口、紧凑实例数据认知卡片）；右栏重组为「制品」居首、去除重复「数据导图」、默认隐藏 `Debug`。

4. **制品常用格式转换、轻量就地编辑（含无损 PPTX / Undo-Redo）与智能体修订** (`b8d3c25ec`, `f6581d0f2`)
   - 后端 [product_converter.py](../../packages/capstone-agent/src/capstone_agent/product_converter.py)、[thread_deliveries.py](../../packages/capstone-agent/src/capstone_agent/thread_deliveries.py)、[thread_products.py](../../packages/capstone-agent/src/capstone_agent/thread_products.py)：支持 `.md/.html/.pptx/.docx/.csv/.tsv/.xlsx/.json` 确定性互转（复用国网母版 `tools/presentation-templates/state-grid.pptx`）、无损 PPTX 大纲提取与按节点原位补丁、衍生新版本 `task_delivery`（不覆写原产物，不授予 Authority 证据）及 3 个 `/products/{convert,pptx-outline,edit}` 接口；同步更新全部 4 个包的 `uv.lock`。
   - 前端 [useUndoHistory.ts](../../packages/capstone-app/src/useUndoHistory.ts)、[ProductInlineEditor.tsx](../../packages/capstone-app/src/ProductInlineEditor.tsx)、[PptxInlineEditor.tsx](../../packages/capstone-app/src/PptxInlineEditor.tsx)、[ProductPrintExport.ts](../../packages/capstone-app/src/ProductPrintExport.ts)：右栏「制品」内直接编辑 `.md/.html/.csv/.tsv/.json/.txt/.pptx` 并提供统一 100 步 Undo/Redo（按钮 + `⌘Z/⌘⇧Z/Ctrl+Y`）；支持浏览器矢量 PDF 导出（含 PPTX 16:9 逐页 SVG）；默认隐藏半成品「制品工坊」页签；新增「智能体修订」一键绑定 `ProductRef` 到主会话输入框。

5. **主会话展开/折叠回答防大跳** (`f6581d0f2`)
   - [CapstoneAssistantThread.tsx](../../packages/capstone-app/src/CapstoneAssistantThread.tsx) 与 [styles-light.css](../../packages/capstone-app/src/styles-light.css)：将 `ThreadPrimitive.Viewport` 的 `autoScroll` 严格限定为 `isRunning`；单条回答切换改为按按钮原位锚定（`mode: 'control'`，不再强行拉回顶部用户指令气泡）；关闭 `.capstone-chat-viewport` 浏览器原生 `overflow-anchor`；改用单次平滑增减 `readingTailSpace` + `ResizeObserver` 保护。

## Next steps (immediate, action-level)

1. **内网连通后同步 `dky3-dev` 并开展真实业务实测**：
   - 确认内网 SSH（`192.168.72.66`）连通后，将 `f6581d0f2` 增量构建部署至 `dky3-dev`（不动 `canary`/`stable` 和数据库），验证：
     - 默认状态视图对齐链路在三区真实网关上的跨业务多轮任务（安徽新能源渗透率 + 其他结构题目）与渐进式数据认知命中；
     - 新会话直接生成报告/PPTX 制品后，在浏览器实测格式转换、轻量编辑 + Undo/Redo、智能体修订及展开/折叠回答视口稳定性。
2. **评审收口与合入 `dev`**：
   - 将 `fix/work-wake-activation-limits-20261219` 按主题或整体提 PR 合入 `dev`（聚焦本地校验通过即可，不跑发布级全量套件）。
   - 合入 `dev` 后在 `dev` 工作区同步更新 `docs/status/VERSION-CONTROL.md` 并重新生成校验 `docs/status/PROJECT-OVERVIEW.html`。
3. **推进状态视图新架构剩余阶段（Phase G/H）**：
   - 内网环境下继续验证长任务中断/纠偏/恢复、多步子目标协同以及模型唤醒稳定性。

## Don't go down these paths again (ruled out)

- 不要把验证/守卫机制做成阻断用户指令的“判官”——一律只记录诊断与限制，不自行中止可继续执行的任务。
- 不要为特定题目或业务指标硬编码工具组合、调用顺序或关键词路由。
- 不要把跨源数据混入同一网关实例认知，也不要在国调生产源缺失显式单位时标为 `unit_unknown`（单会话单源，国调按电网业内缺省生效，SQLite 仅作本地离线辅助）。
- 不要继续扩展半成品「制品工坊」（`open-artifacts`）；制品轻量编辑统一收敛在右栏「制品」页签，复杂结构化修改交由「智能体修订」。
- 修改 `packages/capstone-agent/pyproject.toml` 依赖时，必须同步执行 `uv lock` 更新依赖它的工作区包（`packages/pandapower-application/uv.lock`、`packages/pypsa-agent/uv.lock`），否则 Docker `uv sync --locked` 会失败。
- 回答单条展开/折叠切勿在非运行态启用 `autoScroll`，也切勿套用「用户指令可见夹紧」或预先 `setReadingTailSpace(0)`。

## Ready-to-paste commands / configs

```bash
# 检查分支与当前提交
git status -sb
git log -10 --oneline

# 后端聚焦测试（制品转换/编辑/交付）
uv run --project packages/capstone-agent pytest \
  packages/capstone-agent/tests/test_product_converter.py \
  packages/capstone-agent/tests/test_thread_products.py \
  packages/capstone-agent/tests/test_thread_deliveries.py -q

# 前端类型检查与聚焦测试（编辑器/Undo-Redo/回答防大跳/右栏）
cd packages/capstone-app && npx tsc --noEmit && npx vitest run \
  src/ProductInlineEditor.test.tsx \
  src/CapstoneAssistantThread.test.tsx \
  src/ThreadProductsWorkspace.test.tsx \
  src/ThreadWorkAdapter.tabs.test.tsx

# 重建本地开发栈（API :8767 + App :5174）
make capstone-local-rebuild
```

关键参考文档：
- 自主推理架构：[docs/superpowers/specs/2026-12-18-autonomous-reasoning.md](../superpowers/specs/2026-12-18-autonomous-reasoning.md)
- 网关渐进式认知交接：[docs/handoffs/2026-12-20-data-gateway-progressive-knowledge-handoff.md](../handoffs/2026-12-20-data-gateway-progressive-knowledge-handoff.md)
- 近期内网验证记录：[docs/reviews/2026-12-19-dky3-work.md](../reviews/2026-12-19-dky3-work.md)
