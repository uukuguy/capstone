# Next-Session Handoff

> Updated: 2026-12-18 01:36 CST end of session.

## TL;DR

- Capstone 与 `data-gateway` R4 的 4 项执行链优化已全部在 `dky3-dev` 联合生效：R3 总耗时较 R2 从 `183.46s` 降至 `142.10s`（`-41.36s`、LLM 从 `33` 轮降至 `24` 轮、顶层工具耗时 `20.62s` 为三轮最低）。
- GitHub `dev` 分支已按方案 2 移除阻塞式 `required_status_checks`（保留 PR、禁强推、禁删，`main` 发版双平台 CI 不变），并同步写入 `AGENTS.md`。
- 下一步优先项：收口 R3 暴露出的最后两处约 `70s` 损耗（`data-gateway` 侧透出 `invalid_query` 具体参数错误 + 明确阻止 `51032001` 宽表/跨表硬撞；Capstone 侧可选把 `same_table_alternatives` 加入 `PREVIEW_PRIORITY_KEYS`）。

## 当前状态与实测基线

- **仓库与分支**：`dev` 干净，HEAD 与 `origin/dev` 对齐于 `442508e4a`（已合入 PR #728–#734），无未提交改动。
- **四环境实时部署状态**：
  - `local-dev`（`http://127.0.0.1:5174` / `:8767`）：运行 `8f92fde33`（后端 `eb2c5ccc342f`，`general-pi` `ac4a7a4a8f09`，`dirty: false`）。
  - `dky3-dev`（`http://192.168.72.66:5176`）：运行 `8f92fde33`（后端 `84384d2e97f0`，Native `7f73baba56ce`，App `d4731e65f6d0`，增量构建 `88.58s`；回退备份 `/data/capstone-dky3-dev-5176/runtime.env.bak-before-8f92fde33`；回执 `runs/dky3-8f92fde33/`）。
  - `dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）：保持 `77becf9d2` 未动。
  - 联调网关 `192.168.72.66:18007`：运行 `data-gateway:1.1.0-20261217-sanqu-trial-r4-amd64`。
- **安徽电网新能源渗透率三轮对比（`dky3-dev`，`Qwen4-35B-A3B`）**：
  - R1 基线（`thr_8fc1d2814517a2e018e4`）：`132.24s` | `23` 轮 LLM（`105.90s`）| 顶层工具 `27.93s`（31 次 / 0 错）。
  - R2 调优前（`thr_ad9d103a3dc630bfec40`，`169ab34a9` + gw R2）：`183.46s` | `33` 轮 LLM（`153.64s`）| 顶层工具 `22.34s`（42 次 / 5 错）。
  - R3 联合实测（`thr_60698a3263a561285bb3`，`8f92fde33` + gw R4）：`142.10s` | `24` 轮 LLM（`115.73s`）| 顶层工具 `20.62s`（39 次 / 5 错）；新能源总出力对齐计算 `28924.24 @ 12:48`（`analyze_national_measurement_series` `0.34s`，零 5MB 原点拉取），`51032001` 如实报告受阻未擅自替代。

## 本会话交付

- **PR #728（`d25da703b`）**：断电后项目状态与控制总览对齐。
- **PR #729（`7ef614bda`）**：执行 `/project-state harvest`（`2026-12`），归档 7 份历史主题文档与 `2026-08..2026-10` 日志，精简 `INDEX.md`（1,202 → 52 行），提炼 1 条定位决策入 `DECISIONS.md`。
- **PR #730（`169ab34a9`）**：网关执行链中立调优（`tool-composition-worker.mjs`、`general-data-gateway.mjs` 遇 `state=succeeded` 止步；`tool-result-context.mjs` 摘要键优先；`general_pi_server.py` / `general-sdk.mjs` 显式叫停与禁 `wait=0` 空轮询）。
- **PR #731（`58e6b9317`）**：瘦身 `.github/workflows/verify.yml` 轻量门禁的冗余 `make setup` / `install-pi` / `doctor`。
- **PR #732（`3ca96881e`）**：记录 `169ab34a9` 部署回执与控制总览更新。
- **PR #733（`8f92fde33`）**：`tool-result-context.mjs` 起始深度提至 7 并折叠重数组保留 `by_data_source[*].aggregates`；`tool-composition.mjs` 精确报出 `agent_tools_execute` 非法顶层键；`tools/ci_scope.py` 将 `tool-result-context.mjs` 路由至 `thin-context`。
- **PR #734（`442508e4a`）**：记录 `8f92fde33` 本机与 `dky3-dev` 发布回执、更新 `AGENTS.md`（`dev` 快速本地验证合入规则）并入库跨仓交接单 `docs/handoffs/2026-12-17-data-gateway-round2-feedback.md`。

## 下一步行动（按优先级，需用户确认后执行）

1. **R3 剩余 2 处损耗收口（目标压至 ~65–75s）**：
   - `data-gateway` 侧反馈补充：（a）`invalid_query` 参数校验错误直接返回具体非法/缺失字段名（如 `members` vs `terms`），避免掩盖导致 4 轮试错；（b）`table_object_conflict` 明确禁止以电网对象 ID 调用 `GeneratorDevMeasure` 或探测 `H1_MEA` 宽表。
   - Capstone 侧可选微调：在 `packages/capstone-agent/src/capstone_agent/resources/tool-result-context.mjs` 的 `PREVIEW_PRIORITY_KEYS` 中追加 `same_table_alternatives`，使首次 `discover` 预览直出同表替代候选。
2. **按需推进 `8f92fde33` 至 `dky3-canary` / `dky3-stable`**：在确认 `dky3-dev` 效果满意后，用 `deploy/intranet/incremental_build.py` 基于 `77becf9d2` 增量构建并滚动发布。
3. **继续 `capstone-artifacts` 副驾读/改聚焦制品闭环与 M4 推进**：参考 `git show 5fe4ccccc:docs/status/RESUME-NEXT-SESSION.md` 与 `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`。

## 已排除路径（避免重踩）

- **不带代理直接 `git push` 或 `make capstone-local-rebuild`**：本机直连 GitHub HTTP/2 与 Docker Hub 易超时/拒连，必须使用 `HTTP_PROXY=http://127.0.0.1:7897 HTTPS_PROXY=http://127.0.0.1:7897` 及 `git -c http.version=HTTP/1.1`。
- **在 `dev` 日常迭代卡等 GitHub `macos-latest` 队列**：晚间高峰常排队 10+ 分钟；已按方案 2 移除 `dev` 阻塞检查，日常 PR 本机聚焦测试通过后即可合并（发版合 `main` 仍走双平台 CI）。
- **无头 Chrome 校验 `PROJECT-OVERVIEW.html` 时用 `svg.left + pt.x` 算边穿卡**：在 `1280` / `390` 缩放视口下会产生假阳性，必须用 `raw.matrixTransform(p.getScreenCTM())` 换算屏幕坐标。

## 常用命令速查

```bash
# 本地重建 local-dev
HTTP_PROXY=http://127.0.0.1:7897 HTTPS_PROXY=http://127.0.0.1:7897 make capstone-local-rebuild

# 推送 / 操作 GitHub（绕过直连超时与 HTTP/2 帧错误）
HTTPS_PROXY=http://127.0.0.1:7897 git -c http.version=HTTP/1.1 push -u origin <branch>

# 内网 dky3 增量构建（~90s，含隔离预检）
python3 deploy/intranet/incremental_build.py --host root@192.168.72.66 --base-rev <base> --target-rev <target> --lane dky3-dev

# 刷新实时项目控制总览（合入 dev 后执行）
python3 tools/render_project_overview.py --live --no-probe
```
