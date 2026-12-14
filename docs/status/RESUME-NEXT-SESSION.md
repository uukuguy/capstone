# Next-Session Handoff

> Updated: 2026-12-14 23:35 CST end of session.

## TL;DR

- **`capstone-artifacts` M1–M3 及 `local-dev` 可用性/导入/PPTX 保真/副驾收起全部合入 `dev`**（PR #695–#713，当前 `dev` / `origin/dev` HEAD：`59f5d2b0b`，工作树干净）。
- **`local-dev`（`:5174` / `:8767` / `:4900-4901`）已运行并通过端到端复核**：后端/Native/Artifacts 容器运行 `fc498e3ad`（PR #712），Vite `:5174` 实时服务 `59f5d2b0b`（PR #713）。
- **内网 `192.168.72.66`（`dky3-*`）及旧「成果」页签替换均保持暂停**：内网连通后再按 `dky3-dev -> dky3-canary -> dky3-stable` 渐进推进；同时下轮需优先核查副驾读取/编辑聚焦制品正文的实际能力链路。

## Where things stand

| Item | State |
|---|---|
| `dev` / `origin/dev` HEAD | `59f5d2b0b`（PR #713，`git status` 干净） |
| `local-dev` Backend / Native / Artifacts | 健康运行于 `fc498e3ad`：`capstone-api-1` (`c4d7ca9e8752`)、`capstone-general-pi-1` (`f326b0820b9b`)、`capstone-artifacts-1` (`4b75caeb892f`，`:4900-4901`) |
| `local-dev` App (`http://127.0.0.1:5174/`) | Vite 进程实时服务 `59f5d2b0b`（页面左下角启动缓存标签仍显示 `fc498e3a`，重启 Vite 可同步显示 `59f5d2b0`）；`CAPSTONE_AUTH_MODE=account` |
| `192.168.72.66` (`dky3-dev :5176` / `canary :5175` / `stable :5173`) | 未变更（内网未连通）：后端/Native `b318786b`，App `305d870d`，保留回退备份 |
| Cloud & demo stages | 未变更 |
| 验收凭据与控制同步 | 本地凭据见 `runs/capstone-artifacts-local-dev/verification.txt`（已记至 PR #712）；`docs/status/VERSION-CONTROL.md` 与 `docs/status/PROJECT-OVERVIEW.html` 尚未同步 PR #702–#713 |

## What this session delivered

- **架构规范与 M1–M3 基础能力（PR #695–#701，`fc0a96c4`–`ae65ffb4`）**：
  - 冻结 `capstone-artifacts` 设计方案与 M1–M3 实现：纯 IP `:4901` 零 Cookie CSP 隔离、RBAC 票据插件、9 类交互制品、`artifact-editor` 副驾场景、目录/防同名碰撞、HTML 单文件与 `.md` 内网图片渲染、权威来源只读注入与过期重绑、`ArtifactSourcesDrawer` 及专属 CI 门禁。
- **`local-dev` 端到端联调与纯 IP 嵌套沙箱修复（PR #702–#710，`22102fead`–`b4998741f`）**：
  - 补齐 `capstone-host` iframe 网关（`:4900 -> :4902`）、`/__capstone/artifacts/ensure`、同源 Vite 代理、PG `timestamptz` 序列化与 DDL 锁、`auth.recheck: false`、`AccessCache` 切稿代际失效、`:4901` 多原点 `frame-ancestors`/WS `Origin` 规范化、嵌套 `page` 帧父源推导，以及基于 `WorkbenchShell` 重构的 `ArtifactStudioWorkspace` / `ArtifactDirectoryView`。
- **产物转工坊多格式导入与 PPTX 高保真修复（PR #711–#712，`5377867fa`–`fc498e3ad`）**：
  - `services/capstone-artifacts/capstone-host/src/importer.ts`：服务端 `product_ref` 二进制解析、`pptx/csv/tsv/xlsx/md/docx/pdf/html` 导入与 `product_id+digest` 去重回填；PPTX v2 升级保留 `theme1.xml`/`clrMap` 主题色、`defRPr`/`lstStyle` 字号字色、`slideLayout` 装饰层、`ellipse`/`roundRect`/`bodyPr` 几何对齐与合规表格样式，并保护人工编辑记录。
  - 验证：`scripts/verify_capstone_artifacts_m3.sh`（`M3_GATE_OK`）、CI scope pytest `151 passed`、真实 15 页国网模板 PPTX（`art_286841ed4b4549729779`）全量 `compileSlide` `held=false` + 5 页无头 Chrome 截图复核通过。
- **副驾抽屉上半部默认收起与防裁切修复（PR #713，`59f5d2b0b`）**：
  - `packages/capstone-app/src/WorkspaceCopilot.tsx`、`packages/capstone-app/src/briefReview.css`、`packages/capstone-app/src/BriefReview.test.tsx`：默认收起上下文卡片与场景快捷提问（单行摘要栏高 `39px`，对话区占比从 `38.8%` 提升至 `80.1%`），保留转交草稿框/回执/划词快捷操作，并修复展开态 `固定`/`移除` 按钮横向溢出裁切。
  - 验证：`packages/capstone-app` Vitest `201` 文件 / `1986` 用例全通、macOS CI `6m13s` 通过、Chrome CDP 收起/展开双态截图 `0` 报错。

## Next steps (immediate, action-level)

1. **核查并打通副驾读取/编辑聚焦制品正文的闭环**：上轮用户截图中副驾面对 `demo-dialog.md`（`art_f4f91cd55a9d4bc0b933`）回复“读不到正文，无法代为概括”，原因是当前副驾 `general-chat` 仅收到 `app_context.data.references` 元数据，尚未在运行时自动挂载可读取/编辑聚焦制品内容的工具链路。下轮先定位 `capstone_artifact` 工具在副驾 `general-chat` 会话中的注入与授权路径，验证真实副驾读稿与改稿回执。
2. **在 `local-dev` 完成真实用户交互验收**：重启 Vite 刷新页头版本号至 `59f5d2b0`（如需），并在已登录的 `local-dev` 浏览器中复核 PPTX 实页编辑、副驾收起/展开与改稿体验；如发现剩余缺陷再定向修复。
3. **补齐控制文档同步 PR**：更新 `docs/status/VERSION-CONTROL.md` 并重新生成 `docs/status/PROJECT-OVERVIEW.html`，以 docs PR 合入 `dev`。
4. **内网连通后执行 M4 渐进部署**：先在 `192.168.72.66` 按 `dky3-dev :5176 -> dky3-canary :5175 -> dky3-stable :5173` 滚动发布并验证历史 `ProductRef` 兼容与跨端口 Cookie 隔离，全部验收通过后再评审替换旧「成果」分页。

## Don't go down these paths again (ruled out)

- **不要在浏览器直连 `:4900` 或绕过同源代理访问 Open Artifacts**：上游会按站点 host 拒绝 `127.0.0.1:4900`；必须走 Vite / 反代同源 `/_open-artifacts` -> `capstone-host` 网关，且保持 `:4901` 零 Cookie 隔离。
- **不要在 PPTX 导入器输出 `slides-core` 拦截的 CSS（如 `<span>` `font-size`、`border-collapse`）或直接读取 `<a:outerShdw>` 颜色**：会导致 `compileSlide` 丢弃声明或黑字/黑底失真。
- **不要修改 `CapstoneCopilotPanel` 对外公开契约来控制工作台收起**：收起态归宿主 `WorkspaceCopilot.tsx` 管理，避免影响 `BriefReview` 与 `capstone-supervision` 契约测试。
- **不要在 `WorkspaceCopilot` 中把 `.dock-handoff` / `.dock-receipt` 藏进折叠体**：否则收起态下点击回答里的「编辑后转交主会话」或确认动作回执将不可见。
- **不要在内网未连通前修改 `dky3-*` 或移除旧「成果」页签**；`3th-party/open-artifacts` 为本地未跟踪参考目录，勿纳入 Git 提交。

## Ready-to-paste commands / configs

```bash
# 查看当前分支与最近提交
git status --short && git log --oneline -15

# 运行 capstone-artifacts 完整本地门禁
./scripts/verify_capstone_artifacts_m3.sh

# 运行副驾定向前端测试与类型检查
npm --prefix packages/capstone-app run test -- src/BriefReview.test.tsx src/ArtifactCopilotScene.test.tsx src/copilot/CapstoneCopilotPanel.test.tsx src/copilot/publicContract.test.tsx
npm --prefix packages/capstone-app run check

# 重建 local-dev（含 artifacts 镜像）
make capstone-local-rebuild
```
