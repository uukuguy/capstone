# 下次会话交接

> Updated: 2026-12-17 18:28 CST。

## 当前状态

- **`dev` 基线（`8f92fde33`）**：
  - [PR #732](https://github.com/uukuguy/capstone/pull/732)（`3ca96881e`）：完成 `169ab34a9` 部署回执与总览更新（macOS `docs` 39 秒）。
  - [PR #733](https://github.com/uukuguy/capstone/pull/733)（`8f92fde33`）：合入大预览重数组折叠（`tool-result-context.mjs` 起始深度 7 + 折叠 `points`/`windows`/`rows` 等保留 `by_data_source[*].aggregates`）、`agent_tools_execute` 顶层未知键精确报错及 `tool-result-context.mjs` 至 `thin-context` 的 CI 路由（Node `91/91`、`test_general_pi_server.py` `179 passed / 32 skipped`、`test_ci_scope.py` `152 passed`）。
  - **GitHub `dev` 门禁策略（方案 2）**：已移除阻塞性 `required_status_checks`（保留 PR、禁强推、禁删分支，`main` 双平台发版 CI 不变），日常 `dev` 改动以本机聚焦检查通过后直接合入。
- **四环境实时部署状态（2026-12-17 18:25 实测通过）**：
  - `local-dev`（`http://127.0.0.1:5174` / `:8767`）：运行 `8f92fde33`（共享后端镜像 `eb2c5ccc342f`，`general-pi` `ac4a7a4a8f09`，Vite 已启动且 `dirty: false`）。
  - `dky3-dev`（`http://192.168.72.66:5176`）：经 `deploy/intranet/incremental_build.py`（`88.58s`）增量构建并上线至 `8f92fde33`（后端 `84384d2e97f0`、`native` `7f73baba56ce`、`app` `d4731e65f6d0`），`Qwen4-35B-A3B` 真实冒烟（`thr_3c9fbd5f91051e1beb76`，制品 sha256 `bd3cba68...`）及 PG 保留（83 会话 / 127 次执行）通过；回退备份 `/data/capstone-dky3-dev-5176/runtime.env.bak-before-8f92fde33`，回执 `runs/dky3-8f92fde33/`。
  - `dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）：保持 `77becf9d2` 未动。
- **跨仓 `data-gateway` 交接说明**：见 [2026-12-17-data-gateway-round2-feedback.md](../handoffs/2026-12-17-data-gateway-round2-feedback.md)（重点：将非写源查询/试查工具 `readOnlyHint` 放开解除中继写锁、默认裁剪 `sample_national_measurement_windows` 原始 `points`、收敛 `51032001` 宽表无效引导）。

## 恢复入口（均需用户确认后执行）

1. **国调执行链联调**：待 `data-gateway` 侧按 [交接单](../handoffs/2026-12-17-data-gateway-round2-feedback.md) 更新 `18007` 后，在 `dky3-dev`（`:5176`）验证单次安徽渗透率指令端到端轮次与耗时。
2. **推进 `8f92fde33` 至 `dky3-canary` / `dky3-stable`**：使用 `python3 deploy/intranet/incremental_build.py --host root@192.168.72.66 --base-rev 77becf9d2 --target-rev 8f92fde33 --lane <lane>` 增量构建与发布。
3. **继续 `capstone-artifacts` 副驾读/改聚焦制品闭环与 M4 推进**：先读 `5fe4ccccc` 中的交接，再在 `local-dev`（`:5174` 已就绪）复现副驾读取和编辑聚焦制品正文的路径，核对工具注入、授权和改稿回执。[统一工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)

```bash
git show 5fe4ccccc:docs/status/RESUME-NEXT-SESSION.md
```
