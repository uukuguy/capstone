# Next-Session Handoff

> Updated: 2026-12-25 14:31 CST.

## TL;DR

- #861 已合入 dev（`4936239b0`）。浙江低频振荡专题样页与通用地图独立，复用地理资产，入口见下方设计。无服务部署变更。

- 2026-12-25 补充 · [全国总览和首批八个区域](../superpowers/specs/2026-12-25-grid-geography.md)已完成离线构建。打开 `data/grid-twin/geography/atlas/index.html`。P1 从 `national/index.json` 核对坐标和线路穿越，另验授权模型接入，不改变以下部署状态。

- 离线阶段全部五项交付已合入 `dev`（`6a0d9f908`，PR #849–#859，Kernel 零改动）：国调预计算特征形式化接入、Sample 02 多区域需求交付与 `object_id` 源编号拦截、历史案例 `d55705` 23,880 次轮询风暴根治与 6 组历史候选回归、全 10 项 Lean 门禁 / Node 699/699 基线清零与通用 5,328 点离线量测回放评测、以及电网振荡传播推演 P0 离线基准。
- `local-dev`（`:5174` / `:8767`）已全角色重建并核验至 `b56b4cd19`（8/8 健康）；内网 `dky3-dev` / `dky3-canary` 运行 `3f95aec16`、`dky3-stable` 维持 `e812f6d2f` 未动。
- 下一会话优先（待内网连通后）：在 `dky3-dev` / `dky3-canary` 实测国调预计算特征值，按需将最新 `dev`（`6a0d9f908`）滚动更新至 `dky3-dev` / `dky3-canary`，并启动 Sample 02 双场真实模型盲测与振荡推演 P1 多电网接入。

## Where things stand

- **Git 与托管工作包**：`dev` 与 `origin/dev` 均位于 `6a0d9f908`（PR #859）；工作树仅保留未跟踪 `.observations/`（无未提交代码改动）。项目路线为 `managed`（总清单 `docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md`，活跃包 `shared-agent`；未强制关包）。
- **验证基准**：`make check-harness-lean` 10/10 门禁全绿（215 条 Lean 4 定理、214 组故障变异拒绝）；`tools/harness_verification/check.py` 8/8 TLA+ 模型 + `WorkTrace` 零错通过；Node fixture 699/699 全绿；离线回放与原生执行回归 19/19 通过；电网振荡 P0 单测 + `test_image_layer_order.py` 13/13 通过且 Chrome 1380×850 实测独立 HTML 201 帧站名布局改变 0 次。
- **部署基准**：

| 环境 | 源码版本 | 状态与回退点 |
|---|---|---|
| `local-dev` (`:5174` / `:8767`) | `b56b4cd19` | 8/8 健康；后端共享镜像 `d8155007e68d`，`general-pi` `5862238f3f36`，App 锁定 `.capstone-agent/local-dev-app`，`SGAI-AH4` 与 PR #851/#853 运行时门禁已验 |
| `dky3-dev` (`192.168.72.66:5176`) | `3f95aec16` | 后端 `9cd5be336cfd`、执行器 `6ebcb2fdb924`、App `63dec54507f6`；Atlas 探针 `attempt_81532a59fdb711b4` 通过；回退 `runtime.env.before-4a04addb48084cd7bc8c62295bb034c3` |
| `dky3-canary` (`192.168.72.66:5175`) | `3f95aec16` | 共用后端/执行器、App `d4936f060190`；Atlas 探针 `attempt_02320a079f232c20` 通过；回退 `runtime.env.before-d95abb3ec408411ab82ed04a28cd7247` |
| `dky3-stable` (`192.168.72.66:5173`) | `e812f6d2f` | 保持原状未动 |

- **实战样本库状态**：
  - S01（`runs/dky3-1223/`）：Round 9 双轨 8/8 完成且 8/8 TLC `rc=0`。
  - S02（`runs/dky3-offline/02/`）：形式化门禁、`object_id` 拦截、3,791 事件审计（`FORMAL-AUDIT.md`）与 5,328 点离线回放评测已完成；待内网连通后执行双场真实模型盲测。
  - 11 组历史候选库（`runs/dky3-offline-history/`）：摸底矩阵（`TRIAGE-MATRIX.md`）识别出的全部 6 项离线缺口已收口合入 `dev`。

## What this session delivered

- **PR #849 / #850（`3f95aec16` / `dedfa293a`）**：国调总线预计算特征服务阶段 1–3（`NationalFeaturesPolicy.lean` + `NationalFeatures.tla`、`national-features-adapter.mjs`、SGAI 算例 `injection_verified`/`thermal_rating_verified` 与精确时刻联动），并滚动部署验收 `dky3-dev` 与 `dky3-canary`。
- **PR #851 / #852（`48d819b53` / `558ea9876`）**：Sample 02 多区域需求交付形式化闭环（`RequirementDelivery.lean` + `RequirementDelivery.tla`）与 `data_gateway_mcp.py` / `data_gateway_relay.py` / `general-data-gateway.mjs` 的 `object_id_is_not_measurement_source` 硬拦截。
- **PR #853 / #854（`7920d760a` / `a22baa366`）**：根治 `d55705` 23,880 次恢复检查风暴（`native_owner_recovery.py` 永久过期置 `ineligible`、`thread_service.py` `MAX_NATIVE_DELIVERY_RECOVERY_CHECKS = 30` + Lean `admit_recovery_poll`），并新增 `packages/capstone-agent/tests/test_historical_candidate_regressions.py` 覆盖 6 组历史候选缺口。
- **PR #855 / #856（`407126bbc` / `b56b4cd19`）**：将全部新 Lean 门禁接入 `Makefile`、清零 3 项遗留测试基线回归（Node 699/699 全绿），并新增通用离线量测回放与盲测评测框架 `tools/offline_replay/`（`measurement_adapter.py` / `evaluator.py` / `tools/tests/test_offline_measurement_replay.py`）。
- **PR #857（`585b772c7`）**：`local-dev` 离线全角色重建至 `b56b4cd19` 并完成容器内门禁与 Chrome 实页验证，同步控制台账与总览。
- **PR #858 / #859（`63a8f01c1` / `6a0d9f908`）**：电网振荡传播推演 P0 离线基准（`OscillationPolicy.lean` 14 定理/14 变异/569 决策、`OscillationDelivery.tla` `OD1`–`OD6`、`tools/grid_oscillation/{model_bundle,swing_solver,static_layout,delivery_packager}.py` 与 `tools/tests/test_grid_oscillation_p0.py`）。

## Next steps (immediate, action-level)

1. **内网连通后立即实测国调预计算特征值**（`dky3-dev :5176` / `dky3-canary :5175`）：验证安徽 `2026-12-18` 日特征 `59559.062 MW @ 12:38` 场景与旧网关 `query_national_month_features` 自动隐藏。
2. **按需将最新 `dev`（`6a0d9f908`，含 PR #851/#853/#855/#858）滚动升级至 `dky3-dev` / `dky3-canary`**（先跑 `deploy/canary_compatibility_guard.py --base 3f95aec16 --head 6a0d9f908`，绝不动 `dky3-stable`）。
3. **开展 Sample 02 双场真实模型盲测**：严格遵守盲测纪律，使用 `tools/offline_replay/evaluator.py` 核对交付与数值。
4. **按用户确认启动电网振荡传播 P1（多电网网关拓扑接入）**，并在进入实现前结合 [2026-12-24-grid-oscillation-report.md](../superpowers/specs/2026-12-24-grid-oscillation-report.md) 第 7 节确认首个异地省网与数据分发策略。

## Don't go down these paths again (ruled out)

- **新增 `capstone_agent` 运行时文件漏登镜像/指纹清单**：任何 `capstone_agent` 启动期导入的新 `.py` / `.mjs` 必须同步登记到 `deploy/general-pi.Dockerfile` 与 `packages/capstone-agent/src/capstone_agent/general_pi_server.py` 指纹清单，否则 `make capstone-local-rebuild` 与 `test_image_layer_order.py` 失败。
- **离线刷新 `PROJECT-OVERVIEW.html` 不带 `--no-probe`**：断网状态下运行 `tools/render_project_overview.py` 须加 `--no-probe`，且部署卡片绑定的精确提交必须先登记为 `VERSION-CONTROL.md` 关键提交节点。
- **在 Lean 源码或代码生成器中留下未用变量或盲替 JSON 布尔串**：`lean_check.verify_proofs` 会拒绝任何 Lean warning（未用参数必须 `_` 前缀）；生成 Python 策略表须用 `pprint.pformat(..., sort_dicts=True)`，禁止对 `json.dumps` 做 `.replace('true', 'True')`。
- **Playwright 路径与浏览器二进制**：须从 `packages/trajectory-workbench` 解析 `playwright` 并传 `{ channel: 'chrome', headless: true }`（勿假设 `chromium_headless_shell` 已下载）。
- **绝不硬编码样本名称/坐标/答案或绕过门禁**：生产代码禁止出现浙江/样本 02/样本 01 特化常量；发现控制流失误优先补 Lean 4 / TLA+ 形式化证明。

## Ready-to-paste commands / configs

```bash
# 1. 基线与本地部署状态速查
git status -sb && git log -5 --oneline
curl -fsS http://127.0.0.1:8767/health/ready && echo ""
curl -fsS http://127.0.0.1:5174/api/v1/deployment-version && echo ""

# 2. 代理与形式化/离线核心快速回归
export HTTPS_PROXY=http://127.0.0.1:7897 HTTP_PROXY=http://127.0.0.1:7897
uv run --project packages/capstone-agent python tools/harness_verification/oscillation_policy_check.py
PYTHONPATH=. uv run --project packages/capstone-agent pytest tools/tests/test_offline_measurement_replay.py tools/tests/test_grid_oscillation_p0.py tools/tests/test_image_layer_order.py -q
uv run --project packages/capstone-agent python tools/harness_verification/check.py runs/verification/tla2tools.jar

# 3. 离线总览刷新（断网时加 --no-probe）
uv run --project packages/capstone-agent python tools/render_project_overview.py --no-probe
```

保留本地离线资料目录：`.observations/`、`runs/dky3-1223/`、`runs/dky3-offline/`、`runs/dky3-offline-history/`、`runs/dky3-stable-repairs/grid-twin/`、`.grid-agent/acceptance/station-ranking-v1/`。
