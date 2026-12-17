# 下次会话交接

> Updated: 2026-12-17 17:33 CST。

## 当前状态

- **`dev` 基线（`58e6b9317`）**：
  - [PR #729](https://github.com/uukuguy/capstone/pull/729)（`7ef614bda`）：完成 `2026-12` 状态收割与 `2026-08..2026-10` 日志归档。
  - [PR #730](https://github.com/uukuguy/capstone/pull/730)（`169ab34a9`）：合入网关执行链中立调优（`awaitJob`/历史续行遇 `state=succeeded` 即停、大观测裁剪优先保留 `hourly_summary`/`aggregates`/`next_actions` 等键、引导显式叫停与禁 `wait=0` 空轮询）。
  - [PR #731](https://github.com/uukuguy/capstone/pull/731)（`58e6b9317`）：精简 `.github/workflows/verify.yml` 中 `thin-context`、`capstone-artifacts`、`governance`、`intranet-deploy`、`gateway-session`、`gateway-map`、`docs` 的冗余 `make setup`/`install-pi`/`doctor`（macOS `governance` 门禁 34 秒通过）。
- **四环境实时部署状态（2026-12-17 17:31 实测通过）**：
  - `local-dev`（`http://127.0.0.1:5174` / `:8767`）：运行 `169ab34a9`（共享后端镜像 `604fbff4480a`，`general-pi` `e57de1f56794`，Vite 已启动且 `dirty: false`）。
  - `dky3-dev`（`http://192.168.72.66:5176`）：经 `deploy/intranet/incremental_build.py`（`89.76s`）增量构建并上线至 `169ab34a9`（后端 `15a438cbc9d7`、`native` `84909fdb6886`、`app` `4c4429d4b97b`），`Qwen4-35B-A3B` 真实冒烟（`thr_7a15dc1840d21cb3d8fb`，制品 sha256 `bd3cba68...`）及 PG 保留（80 会话 / 124 次执行）通过；回退备份 `/data/capstone-dky3-dev-5176/runtime.env.bak-before-169ab34a9`，回执 `runs/dky3-169ab34a9/`。
  - `dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）：保持 `77becf9d2` 未动。
- **跨仓国调联调待办**：`../data-gateway/providers/epri-national-dispatch-bus/src/epri_national_dispatch_bus/implementation.py` 中 `prepare_national_measurement_query` 与 `sample_national_measurement_windows` 当前位于 `MUTATIONS`（`readOnlyHint=False`），会导致 Capstone 中继独占锁串行排队；待 `data-gateway` 侧发布第二轮批量契约至 `18007` 并放开只读注解后，在 `dky3-dev` 复跑基线对照。

## 恢复入口（均需用户确认后执行）

1. **国调执行链联调对照**：待 `data-gateway` 第二轮契约上线 `18007` 并确认 `readOnlyHint` 后，在 `dky3-dev` 对比基线 `work_e86b1c8dca45f66291ab` 复测端到端轮次与耗时。
2. **推进 `169ab34a9` 至 `dky3-canary` / `dky3-stable`**：使用 `python3 deploy/intranet/incremental_build.py --host root@192.168.72.66 --base-rev 77becf9d2 --target-rev 169ab34a9 --lane <lane>` 增量构建与发布。
3. **继续 `capstone-artifacts` 副驾读/改聚焦制品闭环与 M4 推进**：先读 `5fe4ccccc` 中的交接，再在 `local-dev`（`:5174` 已就绪）复现副驾读取和编辑聚焦制品正文的路径，核对工具注入、授权和改稿回执。[统一工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)

```bash
git show 5fe4ccccc:docs/status/RESUME-NEXT-SESSION.md
```
