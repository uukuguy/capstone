# Next-Session Handoff

> 更新于 2026-12-27 +08:00。[PR #867](https://github.com/uukuguy/capstone/pull/867) 已合入 `dev 1ea864bfa`。配套 Data Gateway `main 146c76e`，见[网关交接](https://github.com/uukuguy/data-gateway/blob/098def83bcd3d432ed7e7a5b67212c3e6f799ac7/docs/status/RESUME-NEXT-SESSION.md)。这组代码已通过云端合成回归，内网尚未部署本轮版本。

## TL;DR

- 先读[研究重试、正文交付与 Flash 对照](../reviews/2026-12-27-research-recovery.md)。[原始诊断](../reviews/2026-12-27-live-model-timing.md)中的并行目录失败、补跑后仍被旧失败阻塞、完整正式正文被误拒都已有回归。普通问答与同工作写诗各 1 次模型请求。单点从 7 次降到 4 次。原题两轮分别 24、18 次，改问 13 次。断流只补跑失败的负荷节点，14 次交付，成功兄弟没有重复派发。
- 下一步在内网验收电网运行数据分析。云端回归只用 `synthetic-example`，量测后端关闭。记录目标实例的实际提供方、目录修订、计量口径和首个业务调用。对照[默认轻量对话](../reviews/2026-12-27-conversation-entry.md)、取数后写诗、单点与复杂研究。只在隔离实例模拟断流。重开会话核对正文、来源、限制与 Work 缺口，确认已成功节点没有重派，修复正文没有重复取数。
- 先升级[Data Gateway](https://github.com/uukuguy/data-gateway/blob/146c76e5e296ba22321b883437dd66e8b73b33e8/docs/validation/2026-12-27-sample-window.md)，核对实例、授权工具、目录修订、`gateway-navigation/1`、回源协同和时序摘要适用范围。再同版重建 API、Worker、general-pi、前端和嵌入方 Copilot 包。保留实例配置、在途工作及回滚点。首次联调也需核对[此前 P0 验收项](../reviews/2026-12-27-p0-verification.md)。
- `CAPSTONE_THIN_INITIAL_CONTEXT` 默认 `auto`。对符合条件的渐进工具入口缩减初始上下文，保留按配置档覆盖和 `0` 回退。观察多次查找相同指标、子任务重复读数与长输出，原题业务调用分别为 6、8 次，改问为 12 次。比较模型耗时并集，分开统计成功、受限和失败。
- 启动前确认 API、Worker、general-pi 与前端同版，执行器发布 `capstone-conversation-entry/1`。常规直答在一次主请求中完成，不启动执行工作区或研究存储。工具目录按需打开，研究概览获准后才启动研究通道。旧客户端与旧草稿显式禁用工具时保留约束。
- 静默 Work 在需要时才加载限域先验。实例级并发保护在 `instance_access.py`，合并本地未推送工作时核对同类实现。状态判定、表格复用与分页验证见[形式化验证说明](../../tools/harness_verification/README.md)。跨进程共享额度仍需网关侧单独安排，未统一前不要多副本并发回源。
- 发布前检查后台、Worker 与通用 Pi 能通过已配置的内部服务地址直连，不依赖环境代理或跳转。检查主机内核能安装完整的 `nft` 规则，确认通用 Pi 的低权限任务只访问获准目标。核对双 Worker 领取、转交和中断后的终态与证据。旧租约不得再次完成。向 `main` 发布前另行复核已存在的模拟器保护清单差异。

- 振荡专题已在本地实现八省区市同屏和全国图选源。下一步先核查网关可提供的省网模型，选定浙江以外的第二个省网做端到端验证。演示尚未接入 Capstone 产品。

- 继续 [shared-agent](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) 时，先核对目标实例的网关版本和已发布工具，再在获授权的内网验证日特征与算例联动。不要预设月度工具可用。
- 预先核对专业求解环境的注册入口。`pandapower-application` 与 `pypsa-model-authority` 各自重装锁定依赖及入口元数据。不可把专业包混入通用 Pi，缺少提供方时应在取件前受限返回。
- [地理导航](../superpowers/specs/2026-12-25-grid-geography.md)与[振荡专题](../superpowers/specs/2026-12-24-grid-oscillation-report.md)共用底图，入口独立。P1 等待确认首个异地省网、模型授权和分发范围。

## 并行任务 (project-handoff)

### grid-oscillation · 待接手

- 进展 振荡专题已完成受限离线样本的本地归档、恢复校验和八省区市缓存盘点。未请求服务总线，未上传业务数据。P1 仍待异地模型接入验收。
- 已验证 独立 grid-twin 工程可用合成网架和分包恢复的地理资源生成离线页面。Capstone 的计算与地理工具仍在 tools/grid_oscillation/ 和 tools/grid_geography/。离线演示不代表产品已接入。
- 下一步 用浙江做回归，优先核对安徽模型的求解与分发授权，按缺项补坐标和线路参数。分别验证指定源、推荐源、不可达分量、网页与压缩包回读。跨省联合推演另验边界、运行断面和动态参数。
- 复验 在仓库根目录执行 uv run --offline --no-project --with pytest python -B -m pytest -q -p no:cacheprovider tools/tests/test_grid_oscillation_p0.py tools/tests/test_grid_geography.py。原始资料和核查清单只在本地受限环境查阅。

### review-fixes-deploy · 待接手

- 进展 23a2d7843 已推送 origin/dev，并通过受控发布推广至 dky3-dev（:5176）、dky3-canary（:5175）与 dky3-stable（:5173），三泳道 audit 与健康检查全过，capability-agent-kernel 零改动。
- 改动：ca8eb1c40（搜索后激活网关上下文、隐藏 agent_tool_load 时改写描述、门控后台量测并发槽位与退避重试、豁免历史产物预览）；cff971d67（对齐 trace_check.py）；23a2d7843（前端 limited 标签改为“已答复”）。
- 镜像与回滚点：backend/native 共用 23a2d7843；app 按泳道基线重建（stable 从 e812f6d2f 构建，canary 从 e32f4995d 构建）。保留 runtime.env 回滚文件（dev: before-23a2d7843；canary: before-e7079af058f048859bf4ec19075fc4f1；stable: before-977c9b871cf64d278ee41f469e03c0f5）。共享存储 capstone-dky3-store 健康未动。
- 验证：dev 探测 attempt_f4d6f061ee375043、canary 探测 attempt_ea9897b3c6cdccc7、stable 探测 attempt_a2ab2d08a1e3621f 均通过历史与执行记录校验；此前 23a2d7843 已过 Vitest 177/177、build、reader_check 与 canary_compatibility_guard，ca8eb1c40 已过 8/8 TLC 实测。
- 下一步：后续可继续收敛非推理模型参数噪声与歧义源选择。

## 接续原任务

对话性能可先按[计时说明](../../tools/reasoning_chain/README.md)在原环境只读处理获准的调试会话包。原包和统计留在内网。`attempt_ms`、模型运行区间并集、请求耗时之和、网关调用与真实回源分别核对。

1. **日特征**。复核开发和灰度环境的实际网关绑定。用已授权的日表样例检查并列时刻、缺日和有符号断面，以及旧网关隐藏月度工具的行为。完整日表不能证明分钟数据完整。权限或覆盖不足时保留缺口。
2. **Sample 02**。离线回放和历史候选回归已有记录。待内网可用后，用 `tools/offline_replay/evaluator.py` 核对双场真实模型盲测。不要将预期答案写入生产逻辑。S01 和历史样本位置见下方恢复记录。
3. **振荡 P1**。先在 `data/grid-twin/geography/national/index.json` 核对坐标顺序、覆盖和跨块线路，再按设计验指定源与自动选源。地图可浏览不代表已接入业务网架。

## 振荡专题交付与恢复

- P0 离线基准在 `tools/grid_oscillation/`。P0-G 地理工具在 `tools/grid_geography/`。#861（`4936239b0`）合入全国底图，#862（`b678587ba`）区分地理导航与振荡专题。
- 本地文件在 `data/grid-twin/geography/`。交互网页 `demo/低频振荡_全国选源推演.html`、离线包 `低频振荡_八省区市同屏_交付包.zip`、说明 `demo/交付说明.md`。目录由 Git 忽略，换机须在授权范围内单独保留。包内清单的 30 项 SHA-256 校验通过，网页与本地版本一致。
- 八地同屏中，浙江加载 500 kV 模型，含 98 站、238 条线路。北京、河北、辽宁、宁夏、四川、安徽、江西仅展示地理轮廓。振荡响应为合成推演，历史量测单独对照。尚未通过国调总线文件服务自动获取全国模型。
- 全国图默认绍兴换流站。98 个候选源均通过步长复核。离线浏览器已验证搜索与点选、切换双龙、恢复绍兴、全国与浙江三维场景平滑往返。换源前后窗口标题均为“全国电网低频振荡传播 · 三维交互沙盘”。
- P1 建议统一网关直接构造、文件服务和离线模型的转换接口，接入多省站线后验证跨省传播。将选网、选源、计算、渲染、校验及网页和压缩包交付纳入 Capstone 状态机。保留全国图选源、统一视图风格及按传播影响稳定显示的站名。交付时提供可点击的网页、压缩包、基础数据和说明。

## 复验入口

在仓库根目录运行。准备独立 PostgreSQL 测试库、Lean 和 TLC，不能把测试连接指向业务库。跨仓只使用已核对的相邻网关检出。

```sh
make check-package-boundaries
make check-harness TLA2TOOLS_JAR="$TLA2TOOLS_JAR"
make check-gateway-handoff DATA_GATEWAY_ROOT=../data-gateway
node --test packages/capstone-agent/tests/test_national_features_adapter.mjs
PYTHONPATH=. uv run --locked --project packages/capstone-agent python -m pytest -q tools/tests/test_grid_geography.py tools/tests/test_grid_oscillation_p0.py
```

上一轮振荡专题交接记录了适配器 6 项、地理与振荡基准 12 项及 `make doctor` 通过。三种客户端共用[研发指引](../../AGENTS.md)，交接方法见[索引](INDEX.md)。

## 部署与恢复

- [版本台账](VERSION-CONTROL.md)上次记录为 `local-dev` 在 `b56b4cd19`，`dky3-dev` 和 `dky3-canary` 在 `3f95aec16`，`dky3-stable` 在 `e812f6d2f`。本次未探测这些实例。升级前重取运行来源和候选版本，按实际版本运行 `deploy/canary_compatibility_guard.py`。稳定环境不随开发升级。
- 本地底图、盲测和回放材料留在原环境，保留 `.observations/`、`runs/`、`data/grid-twin/`、`.grid-agent/`。旧验证数字、回退点与目录可查[日志](JOURNAL.md)或 `git show b678587ba:docs/status/RESUME-NEXT-SESSION.md`，旧命令中的代理和版本只适用于当时环境。
