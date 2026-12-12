# Next-Session Handoff

> Updated: 2026-12-12 21:24 CST. End of session.

## 本次结论

- SGAI 家族 UI 统一规范（Waves A–D + 主规范 v2 + 三段分层品牌头与中文主标题体系）及统一副驾“召唤即出、挥之即去、清空重置”交互改造已完成实现、合入（PR #669、PR #671、PR #673）与 `local-dev` 规范重建及浏览器实页验收。
- 当前无在研实施包。下一会话从统一工作清单恢复。

## 当前版本

| 项目 | 状态 |
|---|---|
| 开发主线 | `dev` · `77f810dc`（及随后的控制回执 PR） |
| local-dev | `77f810dc` |
| API 和三个 Worker | `998d99a9ab48` |
| App | http://127.0.0.1:5174/ |
| 项目管理模式 | managed |
| 云端、内网、demo | 本次未更新 |

开发分支与远端同步。临时实施分支已关闭。

`docs/design/sgai-family-ui-design-guide.md` 已随 PR #671 纳入版本控制。

## 本次交付

| PR | 提交 | 内容 |
|---|---|---|
| #664 | `2e40a882` | 统一副驾设计 |
| #665 | `ec54c921` | 任务执行与电网模型场景集成 |
| #666 | `271a135a` | 手动选线与操作恢复 |
| #673 | `77f810dc` | SGAI 三段分层品牌头（加粗「智能体工作台」）与 `<页面> · 智能体工作台` 标题体系 |
| #671 | `21ccf6d3` | SGAI 家族设计规范 v2 对齐（宝石青绿徽标/48px 顶栏/跨仓令牌与指南入库） |
| #669 | `c69d3b20` | SGAI 家族 UI 四波次统一与副驾生命周期（召唤/保留/清空/56px紧凑栏/数据导图SVG） |
| #667 | `bea9a429` | 验收记录及项目控制同步 |

主要实现入口位于 `packages/capstone-app/src/`。

- `WorkspaceCopilot.tsx` — 副驾侧栏和独立会话。
- `copilot/scenes.tsx` — 通用场景注册与授权。
- `copilot/actionOffers.ts` — 操作提议及有效性校验。
- `workspaceScenes.ts` — 任务和模型上下文。
- `useCopilotGrid.tsx` — 线路定位、高亮及恢复。

## 已确认的设计原则

1. 副驾随时召唤，支持 `Alt + J` 和 `Esc`。
2. 任务执行和电网模型共享副驾，分别注册能力。
3. 支持上下文跟随、固定、移除和提交快照。
4. 用户确认后才能执行模型提议的界面操作。
5. 正式业务指令由主会话提交。
6. Capstone 自身通过公开组件接口集成副驾。
7. 简报审读仅作为开发测试示例保留。

## 验证结果

- Wave A+B 全量 App 1,949 项单测与构建通过；Wave C+D 及主规范 v2 对齐后 `tsc --noEmit`、`vite build` 及 5 组聚焦单测（63/63）通过。
- PR #669（`2m06s`）、PR #671（`5m29s`）与 PR #673（全量 196 文件 / 1,953 用例，`5m30s`，Run `48978390074`）macOS App 门禁均通过。
- `local-dev` 规范重建（同镜像 `998d99a9ab48`）后，`:5174/__capstone-build` 与 `:8767/api/v1/deployment-version` 校验对齐 clean `77f810dc`。
- Playwright 实页复核 11 项场景（AuthGate、三段分层品牌头与加粗「智能体工作台」、26×26 双控钮、48px 顶栏、56px 紧凑居中、⌘K 快捷面板、顶栏与划词召唤副驾、草稿保留、`清空`重置、1280px 遮罩、390px 窄屏、`data-theme="dark"` 副驾主题、数据导图 SVG）全部通过，零横向溢出与零页面异常。
- 之前 C4 真实模型验证（IEEE39 线路定位、任务进度、草稿转交、文件下载）继续保持。

证据保存在 `runs/sgai-ui-copilot-acceptance/` 与 `runs/copilot-scenes/`。

## 已发现并处理的问题

- 模型曾混淆副驾自身执行状态和主任务状态。现由宿主直接展示主任务登记状态。
- 模型偶发回复格式异常。现支持直接选择线路并定位，无需重新调用模型。
- 切换操作对象后，旧提议失效，防止误操作。
- IEEE39 验证案例没有过载线路，使用有实际计算依据的 `line:21` 验证定位。

## 下一会话

1. 使用 `$project-state resume` 恢复项目状态。
2. 核对统一工作清单及实际工作区变化。
3. 根据用户的新需求确定后续实施包。

可继续评估的方向包括副驾独立分发、实际账户模式验收，以及数据资源和交付成果场景扩展。上述方向尚未排入实施。

## 恢复命令

```bash
git status -sb
git log --oneline -5
curl -s http://127.0.0.1:5174/__capstone-build
curl -s http://127.0.0.1:8767/health/ready
```

统一工作清单：

`docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`

项目控制总览：

`docs/status/PROJECT-OVERVIEW.html`
