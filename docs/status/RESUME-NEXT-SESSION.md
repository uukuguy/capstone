# 下次会话交接

> Updated: 2026-12-17 16:30 CST。

## 当前状态

- **`dev` 基线（`a7c449a45`）**：[PR #727](https://github.com/uukuguy/capstone/pull/727)（`feat/fast-intranet-build-and-ci-slim`，受检 `c2aef6d46`，macOS `intranet-deploy` 门禁 `50004911215` 1m49s 通过）已合入 `dev`，完成前次计划的两项工程提速改造：
  1. **内网增量构建**：新增 `deploy/intranet/incremental_build.py` 与 `tools/tests/test_intranet_incremental_build.py`，支持 `192.168.72.66` 离线源码增量构建（端到端实测 `125.33s`），并在依赖变更时以退出码 `2` 拒绝增量模式。
  2. **轻量 CI 门禁瘦身**：在 `.github/workflows/verify.yml` 增加 npm 缓存、解耦治理契约检查与 `pandapower-application` 同步、瘦身 `failure-delivery` 门禁，并在 `tools/ci_scope.py` 新增 `intranet-deploy` 门禁。
  - PR #727 未修改运行时包或镜像代码，各运行环境保持 PR #725 / PR #722 版本。
- **意外关机重启后的实时运行状态（2026-12-17 16:22 实测）**：
  - `local-dev` 后端（`http://127.0.0.1:8767`）：Docker 容器运行且就绪（`5511bff40`，API/Workers 共用镜像 `sha256:7a4532016dfc`，`general-pi` `b6ed992e3d85`）；本机 Vite 前端（`:5174`）在重启后已停止，需本地页面联调时运行 `make capstone-app-dev`。
  - `dky3-dev`（`http://192.168.72.66:5176`）：在线运行 `5511bff40`（回退备份 `/data/capstone-dky3-dev-5176/runtime.env.bak-before-5511bff40`，冒烟回执 `runs/dky3-5511bff40/`）。
  - `dky3-canary`（`http://192.168.72.66:5175`）与 `dky3-stable`（`http://192.168.72.66:5173`）：在线保持 `77becf9d2`。

## 恢复入口（均需用户确认后执行）

1. **推进 `5511bff40` 至 `dky3-canary` / `dky3-stable`**：使用 `python3 deploy/intranet/incremental_build.py --host root@192.168.72.66 --target-rev <rev> --lane <lane>` 核对或发布。
2. **继续 `capstone-artifacts` 副驾读/改聚焦制品闭环与 M4 推进**：先读 `5fe4ccccc` 中的交接，再在 `local-dev`（需先启动 Vite `:5174`）复现副驾读取和编辑聚焦制品正文的路径，核对工具注入、授权和改稿回执。M4 验收覆盖历史 `ProductRef` 兼容、Cookie 隔离和旧「成果」页签替换。[统一工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)
3. **可选状态整理**：执行 `/project-state harvest` 清理长期累积的 `INDEX.md`（1,200+ 行）及 `2026-08`–`2026-10` 历史 `JOURNAL.md` 条目。

```bash
git show 5fe4ccccc:docs/status/RESUME-NEXT-SESSION.md
```
