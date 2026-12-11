# Next-Session Handoff

> Updated: 2026-12-11 16:09 CST end of session.

## TL;DR

- 领域中立外部平台能力（外部无模型 Domain Pack、零拷贝通道、只读网关控制面与多步检索计划、数据画像、`gateway-calls`、`app_context`、`capstone-action-proposal/1`、外部知识召回与嵌入式 React Copilot SDK）已全量合入 `dev`（[PR #641](https://github.com/uukuguy/capstone/pull/641) `7b43beb0` + [PR #642](https://github.com/uukuguy/capstone/pull/642) `73252e84`），并向 `capstone-supervision` 交付统一集成总览 `../capstone-supervision/docs/handoffs/capstone-platform-capabilities-integration-guide.md`。
- 预置 LLM 已新增内网 `intranet-qwen4-35b-a3b-8016`（`Qwen4-35B-A3B`、`262144` 上下文，并透传 `chat_template_kwargs.reasoning_effort='off'` 关闭默认思考）、移除 `8011`/`18804`/`8013`，并将 `defaults.intranet` 统一切换为 `intranet-qwen4-35b-a3b-8016`（[PR #644](https://github.com/uukuguy/capstone/pull/644) `3ad95e65` + [PR #645](https://github.com/uukuguy/capstone/pull/645) `6938705c`）。
- 全部四个环境已同步升级并实机验收通过：`local-dev` 运行 `6938705c`，`192.168.72.66` 的 `dky3-dev`（`:5176`）、`dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）全部运行 `3ad95e65` + 统一 `Qwen4 (8016)` 默认配置；`capstone` 仓库已完成历史分支/worktree/stash 清理，工作树干净。

## Where things stand

- **Git 与分支（`capstone`）**：
  - `dev` == `origin/dev` == `6938705c`（加上本轮 `docs` 交接 PR；`nothing to commit, working tree clean`）。
  - 项目路线：`managed`，规范工作清单位于 [unified execution plan](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)，当前无进行中工作包。
  - 本地仅保留 3 条分支（`dev`、`main`、运行中容器挂载的 `experiment/progressive-ppt-guide`）、3 个 worktree（主仓 + 2 个容器挂载目录）与 0 条 stash；清理前快照备份在本地 scratch 目录。
- **运行中环境（实机核验均已通过）**：
  - **`local-dev`**（`http://127.0.0.1:8767` / `:5174`）：`6938705c`，8 容器全健康；`local` 缺省 `commercial-deepseek-flash`，`intranet` preset 缺省 `intranet-qwen4-35b-a3b-8016`；7 个新 `capstone-api` 路由及 `general-pi` 4 项能力标志均就绪。
  - **`dky3-dev`**（`http://192.168.72.66:5176` / `:8769`）：`3ad95e65` (`linux/amd64`)，健康就绪；默认 `intranet-qwen4-35b-a3b-8016`（`reasoning_effort='off'`），4 项 `general-pi` 能力标志均为 `true`。
  - **`dky3-canary`**（`http://192.168.72.66:5175` / `:8768`）：`3ad95e65` (`linux/amd64`)，健康就绪；配置与能力同上。
  - **`dky3-stable`**（`http://192.168.72.66:5173` / `:8767`）：`3ad95e65` (`linux/amd64`)，已由 `6e08faa4` 升级并保留 `.bak-6e08faa4` 回退备份与 `6e08faa4` 镜像；配置与能力同上。
- **`capstone-supervision` 跨仓边界**：
  - 调度监管业务应用完全独立在兄弟目录 `../capstone-supervision`（其自有容器未改动）；早期留在 `capstone/docs/调度监管智能体/` 的原稿已归档至 `../调度监管智能体-资料归档`。

## What this session delivered

- **PR #641 (`7b43beb0`) & PR #642 (`73252e84`)**：外部无模型 Domain Pack、`worker_wake` / `domain_tool_grant`、零拷贝工作区文件与附件通道、`general-pi` 只读网关控制面（`invoke-readonly` + 溢出落盘、`inspect-tools`、`run-retrieval-plan`、`profile-readonly`、`readonly-artifacts`）、宿主验真 `/gateway-calls`、`app_context`、`capstone-action-proposal/1`、外部 `/api/v1/gateway-knowledge/*`、嵌入式 React/TS Copilot SDK（`packages/capstone-app/src/copilot/`），以及 `deploy/general-pi.Dockerfile` 模块打包与无 FastAPI 导入隔离修复、`external-platform` 作用域 CI 门禁。
- **PR #643 (`2d4ceb9f`) & 深度清理**：同步 `AGENTS.md` 分支收尾规范与状态文档，归档外部监管文档，清理 298 个历史分支、19 个未挂载 worktree 与 78 条 stash（保留 2 个容器正在挂载的 worktree）。
- **PR #644 (`3ad95e65`) & PR #645 (`6938705c`)**：新增 `ProfileRegistry` `request_options` 校验与 `general_pi_server.py` `relay_provider` 透传、放行 `session_title_summary.py` `chat_template_kwargs.reasoning_effort='off'`；新增 `intranet-qwen4-35b-a3b-8016`，移除 `8011`/`18804`/`8013`，将内网缺省切换为 `8016` 并完成 `local-dev` 与 `dky3-dev/canary/stable` 全环境部署验收。

## Next steps (immediate, action-level)

1. 在独立仓库 `capstone-supervision` 中对照 `docs/handoffs/capstone-platform-capabilities-integration-guide.md`，将 Capstone 底座升级至 `6938705c`（或 `3ad95e65`+）并按 Phase A–D 接入快轨、副驾与提案闭环。
2. 如需同步项目控制全景图，在 `dev` 上更新 `docs/status/VERSION-CONTROL.md` 并重新生成 `docs/status/PROJECT-OVERVIEW.html`（记录 PR #641–#645 与 `local-dev` / `dky3-*` 新部署版本）。
3. 从 [unified execution plan](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) 选择下一项平台演进工作包（或检查内网 `dky3-stable` 上 `Qwen4 (8016)` 真实业务会话表现）。

## Don't go down these paths again (ruled out)

- **勿向 `general-pi` 图像漏拷新增模块或引入 FastAPI 顶层依赖**：`deploy/general-pi.Dockerfile` 使用显式 `COPY` 白名单且不含 `fastapi`/`starlette`；新增模块必须加入 `COPY` 并附带构建期 smoke import，供 `general-pi` 复用的校验函数需延迟导入 FastAPI。
- **勿用 `scp` 覆盖运行中容器的单文件 bind mount，也勿忽略 `git pull` 后的本地单文件 inode 替换**：`scp` 或 `git pull` 会替换文件 inode，导致已运行容器内的单文件挂载出现 `No such file or directory`；远程热更用 `cat > target` 原地覆写，本地拉取更新配置后需 `make capstone-local-rebuild`。
- **勿在 `192.168.72.66` 使用 `docker compose`（带空格）**：该主机仅安装独立二进制 `/usr/local/bin/docker-compose`（v5.2.0），且无默认 `python3`（远程脚本用 POSIX shell/sed，容器内用镜像内置 Python）。
- **勿在未升级镜像时让旧版本加载含 `title_request_options.chat_template_kwargs` 的配置**：`6e08faa4` 及更早版本的 `session_title_summary.py` 会拒绝该选项，且 `relay_provider` 不会透传 `request_options`。
- **勿删除正被运行中容器挂载的 worktree**：删除前务必 `docker inspect` 核对 bind mount（当前 `capstone-local-demo-code-mode-20261203` 与 `.worktrees/progressive-ppt-guide` 正被 `capstone-demo-local` / `capstone-ppt-trial` 挂载）。

## Ready-to-paste commands / configs

```bash
# 本地状态与 local-dev 核验
git status --short && git log --oneline -5
curl -fsS http://127.0.0.1:8767/health/ready
curl -fsS http://127.0.0.1:8767/api/v1/deployment-version

# 内网 192.168.72.66 三泳道就绪与版本快检
ssh root@192.168.72.66 'for p in 8769 8768 8767; do curl -fsS http://127.0.0.1:$p/health/ready; echo ""; curl -fsS http://127.0.0.1:$p/api/v1/deployment-version; echo ""; done'

# 如需回退 dky3-stable 至 6e08faa4（不删卷）
# ssh root@192.168.72.66 'cp -p /data/capstone-dky3-stable/runtime.env.bak-6e08faa4 /data/capstone-dky3-stable/runtime.env && docker-compose --env-file /data/capstone-dky3-stable/runtime.env -p capstone-dky3-stable -f /data/capstone-dky3-shared/compose/lane-compose.yaml -f /data/capstone-dky3-shared/compose/llm-profiles-override.yaml up -d --no-build --pull never --wait'
```
