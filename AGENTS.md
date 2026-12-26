# Capstone 开发指引

以本次请求为准。独立任务直接查相关实现和测试。接续旧工作时，从[下一次交接](docs/status/RESUME-NEXT-SESSION.md)开始，用 `git status -sb`、`git log -5 --oneline` 和实际差异核对现场。只要求恢复上下文时，先说明进度和下一步。

## 容易误判的边界

- [应用](docs/architecture/capstone-framework.md)选择绑定和对外契约，Domain Pack 解释业务，Kernel 保持领域无关。计算、模型修订和证据归注册的 Authority。专业工具只暴露获准的语义操作，通用 Pi 执行器保持隔离。
- 模型负责判断和组合工具。权限、版本、来源、续页和本次运行的证据绑定由代码校验。不要用题目关键词、样本答案或工具调用顺序代替判断。失败时保留已核实的结果和可恢复位置。
- Data Gateway 负责数据契约，Capstone 负责应用侧适配与交付。跨仓改动分别验证生产方和消费方。[独立下游应用](docs/handoffs/2026-12-12-capstone-supervision-contract-handoff.md)自行验收。
- 真实业务内容留在内网。云端用合成数据或公开样例。凭据、原始回执和私有模型不得写进仓库、日志、前端或交接。保留用户改动、运行数据和证据。

## 验证与交接

- 选择能暴露本次错误的最小检查，按影响扩到直接调用方。命令见 [Makefile](Makefile) 和 [运行手册](docs/RUNBOOK.md)。涉及真实对话时，分别说明工具调用、交付物和恢复是否实测。
- `dev` 集成开发，`main` 保存发布基线。按[开发发布流程](docs/architecture/capstone-development-lifecycle.md)区分本地验证、合并和各环境部署。部署以目标实例回执为准。历史授权、旧代理和示例命令都要结合当前环境判断。
- 跨会话有实质进展或中断风险时，按[状态索引](docs/status/INDEX.md)更新交接，保留并行工作和未解问题。工作包进度归[研发清单](docs/superpowers/plans/2026-10-16-enterprise-unified-execution.md)。

维护此文件即可。`CLAUDE.md` 和 `GEMINI.md` 是指向 `AGENTS.md` 的相对符号链接。
