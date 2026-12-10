# Next-Session Handoff

> Updated: 2026-12-10 09:30 CST.

## TL;DR

- 领域中立外部平台能力已完成全套实现、CI 验收与 `dev` 合入（[PR #641](https://github.com/uukuguy/capstone/pull/641) `7b43beb0` + [PR #642](https://github.com/uukuguy/capstone/pull/642) `73252e84`，新增精简 `external-platform` 作用域 CI 门禁）。
- `local-dev` 已基于 `73252e84` 干净重建（8 容器全健康，`:8767/health/ready` 返回 `ready`，7 个 `capstone-api` 新路由与 `general-pi` 全部 4 项能力开关 `true` 实机核验通过）。
- 已向 `capstone-supervision` 交付统一集成总览 `../capstone-supervision/docs/handoffs/capstone-platform-capabilities-integration-guide.md`；早期调度监管文档与原型已归档至 `../调度监管智能体-资料归档`（并移除仓库内重复/临时目录），`capstone` 工作树已清理干净。

## Where things stand

- **Git 与分支**：`dev` 同步至 `origin/dev`（`73252e84` + 本轮状态文档 PR），工作树无未跟踪或未提交改动。规范工作清单见 [unified execution plan](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。
- **本地运行环境（`local-dev`）**：
  - `capstone-*` 8 个容器全部健康运行，API 在 `http://127.0.0.1:8767`、App 在 `http://192.168.100.161:5174/`（或 `make capstone-app-dev`）。
  - `general-pi` 控制面（`:8790`）实机就绪：`readonly_invoke_supported: true`、`tool_inspect_supported: true`、`retrieval_plan_supported: true`、`data_profile_supported: true`。
- **`capstone-supervision` 独立仓关系**：
  - `capstone` 保持 100% 领域中立；调度监管应用与 `supervision` Domain Pack 全部维护在独立兄弟目录 `capstone-supervision`。
  - 早期留在 `capstone/docs/调度监管智能体/` 的资料已归档至兄弟目录 `调度监管智能体-资料归档`。

## Next steps

1. 如需同步内网 `dky3-*` 或更新 `docs/status/VERSION-CONTROL.md` / `PROJECT-OVERVIEW.html` 控制快照，从干净 `dev` 开启独立轻量任务执行。
2. 在 `capstone-supervision` 仓库中按 `docs/handoffs/capstone-platform-capabilities-integration-guide.md` 升级 Capstone 底座至 `73252e84` 并推进 Phase A–D 接入验收。
