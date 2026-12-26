# Next-Session Handoff

> Updated: 2026-12-27 +08:00 · `shared-agent` [PR #866](https://github.com/uukuguy/capstone/pull/866)，基于 `dev 624e1759f`（#865），实现 `290c69452`。用 `git log -1 -- docs/status/RESUME-NEXT-SESSION.md` 定位交接。未切换部署。

## TL;DR

- 先读[默认轻量对话与内网复验](../reviews/2026-12-27-conversation-entry.md)。工作会话和 Copilot 直接发送普通文本。先用新会话和取数后的会话各测一次写诗、改写、解释，再核对目录、授权读取、复杂任务和取消。实际模型选择与端到端提速须在内网确认。
- 本次只改 Capstone。若尚未部署上一轮，核对[P0 联调结果和内网复验清单](../reviews/2026-12-27-p0-verification.md)和[Data Gateway `4f71669` 的发布记录](https://github.com/uukuguy/data-gateway/blob/4f71669671090ad2ba98118c17b1f0dea221e653/docs/validation/2026-12-27-p0-release.md)。网关先升级，核对实例、授权工具、目录修订、`gateway-navigation/1` 与回源协同资源，再完整重建应用、Worker、general-pi 及前端。嵌入方同步 Copilot 包。保留两个实例的原配置、在途作业、结果和回滚点。
- 启动前确认 API、Worker、general-pi 与前端同版，执行器发布 `capstone-conversation-entry/1`。常规直答在一次主请求中完成，不启动执行工作区或研究存储。工具目录按需打开，研究概览获准后才启动研究通道。旧客户端与旧草稿显式禁用工具时保留约束。
- 静默 Work 在需要时才加载限域先验。实例级并发保护在 `instance_access.py`，合并本地未推送工作时核对同类实现。状态判定、表格复用与分页验证见[形式化验证说明](../../tools/harness_verification/README.md)。跨进程共享额度仍需网关侧单独安排，未统一前不要多副本并发回源。
- 发布前检查后台、Worker 与通用 Pi 能通过已配置的内部服务地址直连，不依赖环境代理或跳转。检查主机内核能安装完整的 `nft` 规则，确认通用 Pi 的低权限任务只访问获准目标。核对双 Worker 领取、转交和中断后的终态与证据。旧租约不得再次完成。向 `main` 发布前另行复核已存在的模拟器保护清单差异。

- 振荡专题已在本地实现八省区市同屏和全国图选源。下一步先核查网关可提供的省网模型，选定浙江以外的第二个省网做端到端验证。演示尚未接入 Capstone 产品。

- 继续 [shared-agent](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) 时，先核对目标实例的网关版本和已发布工具，再在获授权的内网验证日特征与算例联动。不要预设月度工具可用。
- 预先核对专业求解环境的注册入口。`pandapower-application` 与 `pypsa-model-authority` 各自重装锁定依赖及入口元数据。不可把专业包混入通用 Pi，缺少提供方时应在取件前受限返回。
- [地理导航](../superpowers/specs/2026-12-25-grid-geography.md)与[振荡专题](../superpowers/specs/2026-12-24-grid-oscillation-report.md)共用底图，入口独立。P1 等待确认首个异地省网、模型授权和分发范围。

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
