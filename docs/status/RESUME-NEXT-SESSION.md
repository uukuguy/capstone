# Next-Session Handoff

> Updated: 2026-12-26 19:55 +08:00 · 核对基线 `dev` / `f9e4fd32d`（#863）。项目按 managed 路线推进，活跃包为 shared-agent。本次未部署。

## TL;DR

- 振荡专题已在本地实现八省区市同屏和全国图选源。下一步先核查网关可提供的省网模型，选定浙江以外的第二个省网做端到端验证。演示尚未接入 Capstone 产品。

- 继续 [shared-agent](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) 时，先核对目标实例的网关版本和已发布工具，再在获授权的内网验证日特征与算例联动。不要预设月度工具可用。
- 离线可先复跑下方测试。Data Gateway `bcd7c95` 与本仓的日特征回放已通过，尚未证明线上兼容、真实模型交付或完整省网潮流。
- [地理导航](../superpowers/specs/2026-12-25-grid-geography.md)与[振荡专题](../superpowers/specs/2026-12-24-grid-oscillation-report.md)共用底图，入口独立。P1 等待确认首个异地省网、模型授权和分发范围。

## 接续原任务

1. **日特征**。复核开发和灰度环境的实际网关绑定。用已授权的日表样例检查并列时刻、缺日和有符号断面，以及旧网关隐藏月度工具的行为。完整日表不能证明分钟数据完整。权限或覆盖不足时保留缺口。
2. **Sample 02**。离线回放和历史候选回归已有记录。待内网可用后，用 `tools/offline_replay/evaluator.py` 核对双场真实模型盲测。不要将预期答案写入生产逻辑。S01 和历史样本位置见下方恢复记录。
3. **振荡 P1**。先在 `data/grid-twin/geography/national/index.json` 核对坐标顺序、覆盖和跨块线路，再按设计验指定源与自动选源。地图可浏览不代表已接入业务网架。

## 振荡专题交付与恢复

- P0 离线基准在 `tools/grid_oscillation/`。P0-G 地理工具在 `tools/grid_geography/`。#861（`4936239b0`）合入全国底图，#862（`b678587ba`）区分地理导航与振荡专题。
- 本机可打开[交互网页](../../data/grid-twin/geography/demo/低频振荡_全国选源推演.html)、[离线包](../../data/grid-twin/geography/低频振荡_八省区市同屏_交付包.zip)和[交付说明](../../data/grid-twin/geography/demo/交付说明.md)。目录由 Git 忽略，换机须在授权范围内单独保留。包内清单的 30 项 SHA-256 校验通过，网页与本地版本一致。
- 八地同屏中，浙江加载 500 kV 模型，含 98 站、238 条线路。北京、河北、辽宁、宁夏、四川、安徽、江西仅展示地理轮廓。振荡响应为合成推演，历史量测单独对照。尚未通过国调总线文件服务自动获取全国模型。
- 全国图默认绍兴换流站。98 个候选源均通过步长复核。离线浏览器已验证搜索与点选、切换双龙、恢复绍兴、全国与浙江三维场景平滑往返。换源前后窗口标题均为“全国电网低频振荡传播 · 三维交互沙盘”。
- P1 建议统一网关直接构造、文件服务和离线模型的转换接口，接入多省站线后验证跨省传播。将选网、选源、计算、渲染、校验及网页和压缩包交付纳入 Capstone 状态机。保留全国图选源、统一视图风格及按传播影响稳定显示的站名。交付时提供可点击的网页、压缩包、基础数据和说明。

## 复验入口

在仓库根目录运行。前两项覆盖本仓离线行为，跨仓回放从 Data Gateway 的交接页进入。

```sh
node --test packages/capstone-agent/tests/test_national_features_adapter.mjs
PYTHONPATH=. uv run --locked --project packages/capstone-agent python -m pytest -q tools/tests/test_grid_geography.py tools/tests/test_grid_oscillation_p0.py
```

17:45 交接记录了适配器 6 项、地理与振荡基准 12 项及 `make doctor` 通过。三种客户端共用[研发指引](../../AGENTS.md)，交接方法见[索引](INDEX.md)。

## 部署与恢复

- [版本台账](VERSION-CONTROL.md)上次记录为 `local-dev` 在 `b56b4cd19`，`dky3-dev` 和 `dky3-canary` 在 `3f95aec16`，`dky3-stable` 在 `e812f6d2f`。本次未探测这些实例。升级前重取运行来源和候选版本，按实际版本运行 `deploy/canary_compatibility_guard.py`。稳定环境不随开发升级。
- 本地底图、盲测和回放材料留在原环境，保留 `.observations/`、`runs/`、`data/grid-twin/`、`.grid-agent/`。旧验证数字、回退点与目录可查[日志](JOURNAL.md)或 `git show b678587ba:docs/status/RESUME-NEXT-SESSION.md`，旧命令中的代理和版本只适用于当时环境。
