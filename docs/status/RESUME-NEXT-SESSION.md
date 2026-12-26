# Next-Session Handoff

> Updated: 2026-12-26 17:45 +08:00 · 核对基线 `dev` / `b678587ba`（#862）。本次仅更新研发指引、交接和 CI 文件分类，未部署。

## TL;DR

- 继续 [shared-agent](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) 时，先核对目标实例的网关版本和已发布工具，再在获授权的内网验证日特征与算例联动。不要预设月度工具可用。
- 离线可先复跑下方测试。Data Gateway `bcd7c95` 与本仓的日特征回放已通过，尚未证明线上兼容、真实模型交付或完整省网潮流。
- [地理导航](../superpowers/specs/2026-12-25-grid-geography.md)与[振荡专题](../superpowers/specs/2026-12-24-grid-oscillation-report.md)共用底图，入口独立。P1 等待确认首个异地省网、模型授权和分发范围。

## 接续原任务

1. **日特征**。复核开发和灰度环境的实际网关绑定。用已授权的日表样例检查并列时刻、缺日和有符号断面，以及旧网关隐藏月度工具的行为。完整日表不能证明分钟数据完整。权限或覆盖不足时保留缺口。
2. **Sample 02**。离线回放和历史候选回归已有记录。待内网可用后，用 `tools/offline_replay/evaluator.py` 核对双场真实模型盲测。不要将预期答案写入生产逻辑。S01 和历史样本位置见下方恢复记录。
3. **振荡 P1**。先在 `data/grid-twin/geography/national/index.json` 核对坐标顺序、覆盖和跨块线路，再按设计验指定源与自动选源。地图可浏览不代表已接入业务网架。

## 复验入口

在仓库根目录运行。前两项覆盖本仓离线行为，跨仓回放从 Data Gateway 的交接页进入。

```sh
node --test packages/capstone-agent/tests/test_national_features_adapter.mjs
PYTHONPATH=. uv run --locked --project packages/capstone-agent python -m pytest -q tools/tests/test_grid_geography.py tools/tests/test_grid_oscillation_p0.py
```

本次通过适配器 6 项、地理与振荡基准 12 项及 `make doctor`。三种客户端共用[研发指引](../../AGENTS.md)，交接方法见[索引](INDEX.md)。

## 部署与恢复

- [版本台账](VERSION-CONTROL.md)上次记录为 `local-dev` 在 `b56b4cd19`，`dky3-dev` 和 `dky3-canary` 在 `3f95aec16`，`dky3-stable` 在 `e812f6d2f`。本次未探测这些实例。升级前重取运行来源和候选版本，按实际版本运行 `deploy/canary_compatibility_guard.py`。稳定环境不随开发升级。
- 本地底图、盲测和回放材料留在原环境，保留 `.observations/`、`runs/`、`data/grid-twin/`、`.grid-agent/`。旧验证数字、回退点与目录可查[日志](JOURNAL.md)或 `git show b678587ba:docs/status/RESUME-NEXT-SESSION.md`，旧命令中的代理和版本只适用于当时环境。
