# 下次会话交接

> Updated: 2026-12-17 15:35 CST。

## 当前状态

- **`dev` 与部署基线**：[PR #725](https://github.com/uukuguy/capstone/pull/725)（提供方 HTTP 200 SSE 流中断自动重试与脱敏失败诊断）已合入 `dev` `5511bff40b6dccc1d9ca24a553a678e26aa7a77f`。
  - `local-dev`（`http://127.0.0.1:5174`）：已按 `5511bff40` 重建，API/Workers 共用镜像 `sha256:7a4532016dfc`，`general-pi` `b6ed992e3d85`，`dirty: false`。
  - `dky3-dev`（`http://192.168.72.66:5176`）：已通过 `linux/amd64` 隔离预检并滚动更新至 `5511bff40`（`backend` `1cbbe0366b33`、`native` `a9c74164303c`、`app` `6d1276e6e5e1`）；`Qwen4-35B-A3B` 真实模型冒烟（`thr_2c1a38aa8d12e14ee01c`）与下载回读通过，PG 保留 78 会话 / 122 次执行，回退备份在 `/data/capstone-dky3-dev-5176/runtime.env.bak-before-5511bff40`，本地回执在 `runs/dky3-5511bff40/`。
  - `dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）：按约定继续留守 `77becf9d2`，待后续确认后再推进灰度。
- **用户已确认的下一步工程提速改造（优先）**：
  1. **内网增量传层 / 宿主机增量构建**：改造 `192.168.72.66` 发布流程，直接在 `linux/amd64` 宿主机复用本地已有基础层增量构建（只传输 ~27 MB 源码或仅导出增量层），取消 3.4 GB 整包反复搬运。
  2. **CI 门禁瘦身**：优化 `.github/workflows/verify.yml` 的 `failure-delivery` 等高频门禁，过滤掉需全量安装 Pi SDK 的重型用例，避免无谓的 `make install-pi` 与全文件扫描，将轻量修复 PR CI 耗时压回 1–2 分钟内。

## 恢复入口

- 若继续上述提速改造：直接从 `dev` 切分支修改 `deploy/intranet/` 构建脚本与 `.github/workflows/verify.yml` / `tools/ci_scope.py`。
- 若继续制品工坊 / M4 推进：先读 `5fe4ccccc` 中的交接，再在 `local-dev` 复现副驾读取和编辑聚焦制品正文的路径，核对工具注入、授权和改稿回执。M4 待用户确认启动，验收覆盖历史 `ProductRef` 兼容、Cookie 隔离和旧「成果」页签替换。[统一工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)

```bash
git show 5fe4ccccc:docs/status/RESUME-NEXT-SESSION.md
```
