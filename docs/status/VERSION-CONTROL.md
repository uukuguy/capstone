2026-12-27 [PR #867](https://github.com/uukuguy/capstone/pull/867) 已合入 `dev 1ea864bfa`。[研究恢复与交付](../reviews/2026-12-27-research-recovery.md) 实现 `981b5828d`，联调 Data Gateway `067c9d6`。与合入后的 `dev` 及网关 [`main 146c76e`](https://github.com/uukuguy/data-gateway/commit/146c76e5e296ba22321b883437dd66e8b73b33e8) 分别比较，差异均仅限文档。云端验证使用公开合成样例和 DeepSeek Flash。未切换部署，未改 Capstone 发布基线。

2026-12-27 [PR #866](https://github.com/uukuguy/capstone/pull/866) 从 `dev 624e1759f` 开发[默认轻量对话](../reviews/2026-12-27-conversation-entry.md)，实现 `290c69452`。本次无网关改动。部署前同步重建服务与前端，内网效果待验。

2026-12-27 [PR #865](https://github.com/uukuguy/capstone/pull/865) [shared-agent P0](../reviews/2026-12-27-p0-verification.md) 从 `dev 5126a8e74` 联调。配套版本见[Data Gateway `4f71669` 的发布记录](https://github.com/uukuguy/data-gateway/blob/4f71669671090ad2ba98118c17b1f0dea221e653/docs/validation/2026-12-27-p0-release.md)。涉及前端、嵌入包、后台、执行器及专业包入口元数据。完整构建，先网关后应用，回读运行版本后再更新部署记录。本次没有部署。

2026-12-19 [状态驱动调度](../reviews/2026-12-18-work-runtime.md)和[原生执行器](../reviews/2026-12-18-work-harness.md)已合入 dev，代码至 #790 `a306731b0`。本机验证已覆盖独立后继、发送许可、改令、迟到回执、授权交接和无进展恢复。现有默认值不变。[真实业务及授权对照](../reviews/2026-12-18-work-validation.md)保留未通过的条件。下列记录按各自日期反映当时状态。

2026-12-18 [原生执行接入 F](../reviews/2026-12-18-work-harness.md)已通过真实 SDK 回环。PR #757 远端复跑通过。真实模型与网关对照待验。

2026-12-18 [自主工作内核](../reviews/2026-12-18-work-runtime.md)验证图修订、慢分支提前决策及跨进程恢复。#756 已合入。正式入口待接入。

2026-12-18 [自主推理架构](../superpowers/specs/2026-12-18-autonomous-reasoning.md)已归档。[首批认知状态与决策视图](../reviews/2026-12-18-cognition.md)为隔离验证。正式入口未变。#755 已合入，远端验证任务取消。

2026-12-18 [状态驱动调度](../reviews/2026-12-18-state-wake.md)通过 61 项测试和 12 条求解回放。先验证执行主链。持续协作接入延后。#754 已合入，远端类型检查仍报 143 项。

2026-12-18 [协作对齐 2.0](../superpowers/specs/2026-12-18-alignment-dialogue.md)完成主会话隔离回放与十次模型试验。正式默认值未变。#753 已合入，远端类型检查仍报 143 项。

2026-12-18 [自然语言委托](../reviews/2026-12-18-intent-loop.md)验证 14 次决策、23 次表述对照和四次跨进程接回。未接入正式入口。#752 已合入，远端类型检查仍报 143 项。

2026-12-18 [注册电网实验](../reviews/2026-12-18-grid-loop.md)完成，含 12 次真实模型与求解器对照。仅隔离研究，产品入口及环境未变。

2026-12-18 [跨修订自主任务实验](../reviews/2026-12-18-long-work.md)完成，含合成反例与八条轨迹的离线核对。无产品或部署变更。

2026-12-18 [独立工作状态实验](../reviews/2026-12-18-state-loop.md)完成。研究目录包含事件恢复与四组对照，未接入默认运行时。local-dev 仍为 254278dc6。

2026-12-18 shared-agent 完成[依赖执行回放](../reviews/2026-12-18-decision-replay.md)。受控测试与正式产品分开记录。local-dev 继续运行 254278dc6。

2026-12-18 PR #747 已将 `dev` 和 `local-dev` 恢复到上下文试验前的行为。非文档树与 6c9ad31e2 一致。[研究复盘](../reviews/2026-12-18-agent-execution-research.md)与[设计提案](../superpowers/specs/2026-12-18-decision-execution.md)仅供评估。

2026-12-18 网关业务声明、行动建议和同源分区缺口处理经 PR #736–#738 合入 `dev`。`local-dev` 已重建为 `4baef85a9`。本机 Node 127 项、Python 100 项通过。#737 远端类型检查失败，未做远端发布。见[自主会话验收与限制](../reviews/2026-12-18-gateway-observations.md)。

2026-12-17 预览重数组折叠、`agent_tools_execute` 顶层未知键显式报错与 `thin-context` 路由补齐经 [PR #733](https://github.com/uukuguy/capstone/pull/733) 合入 `dev` `8f92fde334eae53878a60d4c2ce02d764eb4a202`（本机 Node 91/91、Python `test_general_pi_server.py` 179/32 跳过、`test_ci_scope.py` 152 全通；先前 [PR #732](https://github.com/uukuguy/capstone/pull/732) `3ca96881e` 完成 `169ab34a9` 台账与总览收尾）。按用户选择方案 2 移除 GitHub `dev` 阻塞式 `required_status_checks`（保留 PR、禁强推与禁删保护，`main` 发版双平台 CI 不变）。`local-dev`（`:5174`）已重建并验证就绪（共享后端 `eb2c5ccc342f`，`general-pi` `ac4a7a4a8f09`，`dirty: false`）；`dky3-dev`（`:5176`）通过 `deploy/intranet/incremental_build.py`（`88.58s`，隔离预检通过）滚动上线至 `8f92fde33`（后端 `84384d2e97f0`、`native` `7f73baba56ce`、`app` `d4731e65f6d0`），`Qwen4-35B-A3B` 真实冒烟（`thr_3c9fbd5f91051e1beb76`，制品 sha256 `bd3cba68...`）与 PG（83 会话 / 127 次执行）及四端巡检通过，`dky3-canary`/`dky3-stable` 维持 `77becf9d2`，回退备份保留于 `runtime.env.bak-before-8f92fde33`；同步沉淀 `data-gateway` 第 2 轮联调[交接单](../handoffs/2026-12-17-data-gateway-round2-feedback.md)。[交接](RESUME-NEXT-SESSION.md)。

2026-12-17 网关执行链中立调优（[PR #730](https://github.com/uukuguy/capstone/pull/730)，`169ab34a95a9adaa8cdd80e8a4e7e34ed45329e4`，macOS `thin-context` 门禁 6m24s 通过；Node 89/89、Pytest 263/32 跳过）与轻量 CI 门禁 `make setup`/`install-pi`/`doctor` 进一步瘦身（[PR #731](https://github.com/uukuguy/capstone/pull/731)，`58e6b9317`，macOS `governance` 门禁 34s 通过）已合入 `dev`。`local-dev`（`:5174`）已从 `169ab34a9` 规范重建并验证就绪（共享后端镜像 `604fbff4480a`，`general-pi` `e57de1f56794`，`dirty: false`）；`dky3-dev`（`:5176`）使用 `deploy/intranet/incremental_build.py` 完成 `89.76s` 离线增量构建与隔离预检并滚动上线至 `169ab34a9`（后端 `15a438cbc9d7`、`native` `84909fdb6886`、`app` `4c4429d4b97b`），`Qwen4-35B-A3B` 真实冒烟（`thr_7a15dc1840d21cb3d8fb`，制品 sha256 `bd3cba68...`）与 PG 保留（80 会话 / 124 次执行）通过；`dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）维持 `77becf9d2` 未动，回退备份保留于 `runtime.env.bak-before-169ab34a9`。[交接](RESUME-NEXT-SESSION.md)。

2026-12-17 内网增量构建器与轻量 CI 门禁瘦身经 [PR #727](https://github.com/uukuguy/capstone/pull/727) 合入 `dev` `a7c449a4528e3ffacbf196797e91b0066b0c7591`。受检 `c2aef6d46`（macOS `intranet-deploy` 门禁 `50004911215` 1m49s 通过）。新增 `deploy/intranet/incremental_build.py`（`192.168.72.66` 离线 `linux/amd64` 增量源码构建，端到端实测 `125.33s`），在 `verify.yml` 增加 npm 缓存、解耦治理契约门禁与 `pandapower-application` 同步、瘦身 `failure-delivery` 门禁并新增轻量 `intranet-deploy` 门禁。本次无运行时包代码变更，`local-dev` 后端（`:8767`）与 `dky3-dev`（`:5176`）保持运行 `5511bff40`，`dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）保持运行 `77becf9d2`。[交接](RESUME-NEXT-SESSION.md)。

2026-12-17 模型流中断自动重试与失败诊断经 [PR #725](https://github.com/uukuguy/capstone/pull/725) 合入 `dev` `5511bff40b6dccc1d9ca24a553a678e26aa7a77f`。受检 `2f0546254`（macOS `failure-delivery` 门禁 4m39s 通过，本机 Python 459/Node 20/Vitest 57/CI 路由 150 全通）。`local-dev`（`:5174`）已规范重建，`dky3-dev`（`:5176`）通过 `linux/amd64` 隔离预检并滚动更新至 `5511bff40`，`Qwen4-35B-A3B` 真实模型冒烟（`thr_2c1a38aa8d12e14ee01c`）及制品哈希回读通过，PG 保留 78 会话/122 次执行。`dky3-canary`（`:5175`）与 `dky3-stable`（`:5173`）维持 `77becf9d2` 未动，回退备份保留于 `runtime.env.bak-before-5511bff40`。[交接](RESUME-NEXT-SESSION.md)。

2026-12-15 E1 按需历史部署验收完成。`local-dev` 与内网 `dky3-dev`、`dky3-canary`、`dky3-stable` 均运行 `77becf9d2`。研发真实任务及制品回读通过。共享泳道静置各读取一页，向上滚动恢复相同的 12 条消息。四个入口版本与就绪复核通过。共享存储保留 12 个工作空间和 89 个会话。[内网部署复核](../reviews/2026-12-15-full-history-opening.md#内网部署复核)。

2026-12-15 E1 翻页与明细修复经 [PR #722](https://github.com/uukuguy/capstone/pull/722) 合入 `dev` `77becf9d2`。受检 `29b5f49d0` 与合入文件树一致。[macOS 门禁](https://github.com/uukuguy/capstone/actions/runs/49485985251)用时 3 分 40 秒。实页滚过仅含附件的页，执行明细保持独立，完整消息正文与顺序和基线一致。[实测](../reviews/2026-12-15-full-history-opening.md)。

2026-12-15 E1 按需历史经 [PR #721](https://github.com/uukuguy/capstone/pull/721) 合入 `dev` `98767aa88`。受检 `287f262b6` 与合入文件树一致。[macOS 门禁](https://github.com/uukuguy/capstone/actions/runs/49484567628)用时 3 分 44 秒，定向步骤 64 秒。稳定旧接口只读实测中，静置只读取一页，向上滚动可恢复全部 12 条。[实测](../reviews/2026-12-15-full-history-opening.md)。

2026-12-15 E1 渐进历史与主动定位经 [PR #719](https://github.com/uukuguy/capstone/pull/719) 合入 `dev` `5b4938603`。受检 `10a81cf57` 与合入文件树一致。[macOS 定向门禁](https://github.com/uukuguy/capstone/actions/runs/49482597440)用时 1 分 51 秒。稳定长样本第二页挂起时，所选历史指令在 2.35 秒内定位。见[实测](../reviews/2026-12-15-full-history-opening.md)。

2026-12-15 E1 完整历史打开经 [PR #717](https://github.com/uukuguy/capstone/pull/717) 合入 `dev` `05c356765`。受检 `b5ffa28eb` 与合入文件树一致，macOS 门禁 3 分 56 秒通过。`dky3-stable` 只读长样本完整打开从 17.07–18.28 秒降至 9.36–10.26 秒，原消息顺序和正文摘要一致。见[完整历史实测](../reviews/2026-12-15-full-history-opening.md)。

2026-12-15 E1 多轮会话打开第二轮经 [PR #715](https://github.com/uukuguy/capstone/pull/715) 合入 `dev` `48bf52344`。受检 `4a584d7f4` 与合入版本的文件树一致。macOS 会话导航门禁 4 分 29 秒通过。交替采样的正文中位数由 295 毫秒降至 268 毫秒，8 条历史消息顺序一致。见[分段验证](../reviews/2026-12-15-thread-open-round2.md)。

2026-12-14 `capstone-artifacts` M3（权威数据只读注入、Sources 溯源过期提醒与 GB 级有界切片）经 [PR #700](https://github.com/uukuguy/capstone/pull/700) 合入 `dev` `78dc96af`。macOS 聚焦 `capstone-artifacts` CI（`Run 49248593366`）4m21s 通过，`verify_capstone_artifacts_m3.sh` 通过 13 项 Node、12 项 Pytest、`canary_compatibility_guard`、83 项前端 Vitest（覆盖 8 个直接消费文件）、`tsc` 零错误及 174 项 CI 路由治理测试。至此 M1–M3 均已合入 `dev`，`local-dev`（`:5174`，App `305d870d`、后端 `b318786b`）与 `192.168.72.66` 三泳道（`dky3-dev`/`dky3-canary`/`dky3-stable`）均保持原部署不变，待用户确认后启动 M4 联调部署与「成果」分页替换验收。

2026-12-14 `capstone-artifacts` M2（全 9 类能力、`artifact-editor` 副驾一体与格式治理）经 [PR #698](https://github.com/uukuguy/capstone/pull/698) 合入 `dev` `82c9bd94`。macOS 聚焦 `capstone-artifacts` CI（`Run 49245895028`）3m15s 通过，`verify_capstone_artifacts_m2.sh` 通过 13 项 Node、9 项 Pytest、`canary_compatibility_guard`、81 项前端 Vitest（覆盖 7 个直接消费文件）、`tsc` 零错误及 174 项 CI 路由治理测试。本次交付仅合入 `dev`，`local-dev`（`:5174`，App `305d870d`、后端 `b318786b`）与 `192.168.72.66` 三泳道（`dky3-dev`/`dky3-canary`/`dky3-stable`）均未部署变更，后续推进 M3（数据探索与电网权威只读注入、Sources 溯源过期提醒、GB 级有界切片）。

2026-12-14 `capstone-artifacts` M1 底座与安全闭环经 [PR #696](https://github.com/uukuguy/capstone/pull/696) 合入 `dev` `f80d471c`（先前 [PR #695](https://github.com/uukuguy/capstone/pull/695) 已将设计规范与 M1 实施计划合入 `dev` `fc0a96c4`，macOS `docs` 门禁 56s 通过）。macOS 聚焦 `capstone-artifacts` CI（`Run 49242250854`）3m21s 通过，`verify_capstone_artifacts_m1.sh`（Node/Pytest/Vitest 43 项/TypeScript/`canary_compatibility_guard`）及 `capstone-artifacts:m1-smoke` 离线 Docker 镜像 `4900` 健康检查、`4901` 零 Cookie + 严格零外联 CSP 实测通过。本次交付仅合入 `dev`，`local-dev`（`:5174`，App `305d870d`、后端 `b318786b`）与 `192.168.72.66` 三泳道（`dky3-dev`/`dky3-canary`/`dky3-stable`）均未部署变更，后续推进 M2（全 9 类能力、`artifact-editor` 副驾一体、HTML 单文件与 `.md` 本地图片渲染）。

2026-12-13 [PR #693](https://github.com/uukuguy/capstone/pull/693) 合入 `dev` `305d870d`（macOS `app` 门禁 6m14s 通过），完成 SGAI 家族左栏品牌头对齐与浏览器页签标题 `<部署标签>` 更新。`local-dev`（`:5174`）及 `192.168.72.66` 三泳道（`dky3-dev :5176`、`dky3-canary :5175`、`dky3-stable :5173`）App 容器已渐进滚动更新至 `305d870d`（`linux/amd64` 镜像 `09aca5d1fbdc`/`d6a3b38e5027`/`938cb70d709b`），后端与 Native 保持未变的 `b318786b`；全端实测返回 `<title>智能体工作台 · <部署标签></title>`、`/health/ready` 200 与未登录 `/api/v1/workspaces` 401，回退备份 `runtime.env.bak-before-app-305d870d` 已保留。详见 `runs/dky3-305d870d/verification.txt`。

2026-12-13 `local-dev` 与内网 `192.168.72.66` 三通道（`dky3-dev :5176`、`dky3-canary :5175`、`dky3-stable :5173`）已统一部署 `dev` 精确提交 `b318786b`（包含 PR #689 多轮会话渐进打开与 #690/#691 交接基线；`canary_compatibility_guard` 通过）。`local-dev`（API 与三 Worker 同镜像 `15612297b376`、`general-pi` `fa2c970cadaf`）及 `dky3-*` 三泳道（`linux/amd64` 后端同镜像 `b2468a13a2ea`、Native `307d234e5104`、App `b0f4b37e51dd`/`ae733dc06410`/`98d6a0356ecd`）均通过 `/health/ready`、`/api/v1/deployment-version`、未登录 `/api/v1/workspaces` 401 鉴权隔离、`dky3-profiles-3ad95e65.json`（`Qwen4-35B-A3B` 262144）及 `dky3-dev` 真实短任务产物回读（`thr_e51a26a57bcffb0aeb11`），保留 `capstone-dky3-store`（12 工作空间 / 89 会话）及 `runtime.env.bak-before-b318786b` 回退备份。详见 `runs/dky3-b318786b/verification.txt`。

2026-12-06 跨端口会话 Cookie 隔离、无权限页面「切换账号」及工作空间跨登出持久化经 [PR #620](https://github.com/uukuguy/capstone/pull/620) 合入 dev `dc372e6a`（受检提交 `b883ac5a`，macOS `shared-workspace-lanes` 门禁 4m10s 通过；[PR #619](https://github.com/uukuguy/capstone/pull/619) 已先同步 `5bbeb4cc` 控制基线）。新增可配置 `CAPSTONE_AUTH_SESSION_COOKIE_NAME`（经 `compose.yaml` 与 `deploy/intranet/lane-compose.yaml` 透传），在同 IP 多端口部署中分别使用 `capstone_session_dky3_dev`（`dky3-dev :5176`）与 `capstone_session_dky3_store`（`dky3-canary :5175` / `dky3-stable :5173`）彻底消除登录态互相覆盖；在 403 无权访问页增加 `当前登录：<display_name>（<username>）` 与一键「切换账号」按钮；在 `WorkspaceSwitcher` 切换或创建未归档空间时同步调用 `PATCH /api/v1/auth/preferences` 写入 `default_workspace` 并在根路径 `/` 恢复，使登出重登录后自动回到原工作空间。全部四个环境已更新运行 `dc372e6a`：`local-dev`（镜像 `d2c4fec7eae6`）及同浏览器上下文 `dky3-dev :5176` + `dky3-canary :5175` + `dky3-stable :5173`（后端 `056d907b57f1`、App `0d90e6b01709`/`c729682a3b42`/`9cc5d9f2f2fe`，General Pi 沿用 `27c92fca`）全部通过跨端口 Cookie 隔离、无感接入、`403` 切号与登出重登工作空间保持端到端验证。

2026-12-06 工作空间清理与 `account` 认证模式全量上线经 [PR #618](https://github.com/uukuguy/capstone/pull/618) 合入 dev `5bbeb4cc`（受检提交 `9a0d9d1e`，macOS `shared-workspace-lanes` 门禁 4m22s 通过；[PR #617](https://github.com/uukuguy/capstone/pull/617) 已先同步 `83194d2b` 控制基线）。新增受控环境变量 `CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON` 与 CSRF 保护的 `POST /api/v1/auth/seamless`（仅对存在、未停用且在目标工作空间具有明确 RBAC 角色的预建账号签发 `HttpOnly; SameSite=Lax` 会话 Cookie），前端 `threadAccess.ts` 在 `account` 模式下对带 `?workspace=` 的书签链接自动尝试无感接入，并打通 `compose.yaml` 与 `deploy/intranet/lane-compose.yaml` 认证变量透传。全部四个环境已同步更新至 `5bbeb4cc` 并启用 `CAPSTONE_AUTH_MODE=account`：`local-dev`（API 与三 Worker 同镜像 `30f7965253f6`，`:8767` / `:5174`）清理 12 个空空间、归档 9 个历史评估空间，保留 `enterprise` 并预建 `admin`；`192.168.72.66` 三通道（`dky3-dev :5176`、`dky3-canary :5175`、`dky3-stable :5173`，后端镜像 `809fe1c97f1a`，App 镜像 `261f7dc3b837`/`3a0a1ab08487`/`18698e1b2c53`，General Pi 沿用未变动的 `27c92fca`）在清理 2 个空空间与归档 5 个试用空间后保留 `enterprise` 与国调中心自动化处真实工作空间 `空间-f5643e66`（`dky3-store` 4 会话、`dky3-dev` 3 会话），预建 `admin` 与 `ndcc-auto`（显示名 `国调自动化处`）并将 `空间-f5643e66` 无感绑定至 `ndcc-auto` 同时隔离 `enterprise`；Playwright 实测验证三通道首页 `/` 拦截未登录（401）、`/?workspace=空间-f5643e66` 无感直入 `ndcc-auto` 且 `enterprise` 返回 403、`admin` 登录后可见全部活跃空间。`data-gateway` 由其独立仓库自管，根目录监管智能体 WIP 保留未动。

2026-12-06 工作空间归属与用户登录架构经 [PR #616](https://github.com/uukuguy/capstone/pull/616) 合入 dev `83194d2b`（受检提交 `fb5909de`，macOS `shared-workspace-lanes` 门禁 2m14s 通过；[PR #615](https://github.com/uukuguy/capstone/pull/615) 已先同步 Waves 1–4 控制基线 `4c138644`）。引入特性开关 `CAPSTONE_AUTH_MODE=open|operator|account`、`IdentityProvider` 抽象（`LocalPasswordProvider` + 预留 `ProxyHeaderIdentityProvider`）、增量 PostgreSQL 表（`capstone_accounts`/`capstone_account_sessions`/`capstone_workspace_members` 与 `capstone_workspaces` 可见性列，金丝雀兼容守卫 OK）、RBAC 权限前置校验及前端 `AuthGate`/`AccountMenu`/`AdminUsersModal`/分组 `WorkspaceSwitcher`。隔离真实 PostgreSQL + Vite + 无头 Chrome `account` 模式全链路端到端验收通过（`E2E_ACCOUNT_MODE_ACCEPTANCE_OK`，0 错误）；`local-dev` 已规范重建至 `83194d2b`（API 与三 Worker 同镜像 `3a924c8dc65f`，保持默认 `open` 模式无回归）。`dky3-*` 与 `local-demo` 维持原基线未动；`data-gateway` 由其独立仓库自管。

2026-12-06 企业工作台全界面四波次重构（Waves 1–4）与工作空间协议对齐经 [PR #610](https://github.com/uukuguy/capstone/pull/610)–[PR #614](https://github.com/uukuguy/capstone/pull/614) 合入 dev `0e6bda4f`。`local-dev` 已从 `0e6bda4f` 规范重建，API 与三个 Worker 共用镜像 `bb441e20b968`，`:8767` 就绪，`:5174` 实页通过 1440/1280/390 零溢出、一键布局预设、有界 ZIP 打包下载（4,512,252 字节）、双视角上下文、TaskPlan、三层减噪输入区、`⌘K` 快捷面板与工作空间切换验收。`dky3-dev` / `dky3-canary` / `dky3-stable` 仍运行 `27c92fca`。`data-gateway` 由其自身仓库独立维护。

2026-12-05 [PR #602](https://github.com/uukuguy/capstone/pull/602) 将页头版本绑定到部署提交。local-dev 从 `ff52a8bb` 重建，API 与三个 Worker 共用镜像 `4a17d842045d`，5174 实页和部署回执均返回该提交。本次验收范围为 local-dev。

2026-12-04 数据导图切片视图 `source_refs` 结构化入图与唯一精确命中升级经 [PR #591](https://github.com/uukuguy/capstone/pull/591) 合入 dev `b3f351a6`（受检 `df4fc2ca`，[macOS verify](https://github.com/uukuguy/capstone/actions/runs/47356981511) 3分08秒通过，20 项单测与 Pyright 零错误）。`gateway_discovery_map` 基于目录已注册 `object_type` 与 `type_relation` 契约解析 `data.source_refs`（不硬编码业务表名或字段名），自动跳过字典表、确认单条精确 `find_business_objects` 命中并将切片视图实体及关联边合并为确认态；`local-dev` 已从 `b3f351a6` 规范重建（API 与三 Worker 同镜像 `5e7c6c202f3f`），对 22 个近期活跃真实会话回放真实历史观测（保留 24 条确认会话实例、18 类、33 条声明关系、5 类量测、126 项指标与 19 条实例边），5174 Playwright 实页确认 `青山500kV变电站` 及其 `蒙东电网` 关系与 `run_slice_view` 回执可定位显示，截图见 `runs/gateway-map-slice-ingest-20261204/`。

2026-12-04 数据导图演进（跨会话保持面板、指标单位分组与协同钻探、`←/→` 历史轨迹与分析篮、四视角聚合、`<=4` 跳最短路径寻路及窄屏浮层堆叠修正）经 [PR #588](https://github.com/uukuguy/capstone/pull/588)（合入 dev `13a382f9`，受检 `15fc779f`，[macOS verify](https://github.com/uukuguy/capstone/actions/runs/47318581240) 6分28秒）与 [PR #589](https://github.com/uukuguy/capstone/pull/589)（合入 dev `e1d51cd3`，受检 `64404b9b`，[macOS verify](https://github.com/uukuguy/capstone/actions/runs/47349052698) 1分41秒）合入 dev。`ThreadWorkAdapter`/`CapstoneAssistantThread` 在“打开来源会话”后保持右栏停留在“数据导图”并支持“对象+指标 / 路径 / 分析篮”草稿回填输入框而不自动发送；非会话回执显式标注 `非会话观测 / 公共目录（无所属会话）`；超过 10 项的多单位量测集合自动聚合为 `metric_unit_group`；画布新增叠加展开+`只留当前路径`、`←/→` 历史与钉选/最近轨迹、分析篮、`目录`/`拓扑`/`会话`/`透视` 四视角及最短路径寻路，且顶左浮层与底栏互不遮挡。`local-dev` 后端从干净 `13a382f9` 重建（API 与三 Worker 同镜像 `139f00b43614`，后端包在 `e1d51cd3` 无变化），5174 Vite App 运行 `e1d51cd3`，`gateway-map.sqlite3` 清理 13 条合成 `live_refresh_*` 样本（保留 12 条真实会话实例、18 类对象、33 条声明关系、5 类量测映射、126 项真实指标），Playwright 实页通过全部四场景验收与截图复查，截图见 `runs/gateway-map-evolve-20261204/`。

2026-12-04 数据导图节点点击保缩放锚定、多条来源回执与来源会话跳转经 [PR #586](https://github.com/uukuguy/capstone/pull/586) 合入 dev `d758b25e`，受检源码 `f89511c8` 的 [macOS verify 门禁](https://github.com/uukuguy/capstone/actions/runs/47302446438)通过（3分14秒）。前端将初始化镜头与交互聚焦解耦：点击节点保持当前缩放并按屏幕坐标原位锚定（`computeAnchoredPan`），搜索/跳链定位保持当前缩放并维持焦点可见（`computePreservedZoomPan`），仅初次加载或显式点击“居中聚焦当前节点”时重算适配缩放；后端 `GatewayMapStore.observe` 新增 `source_receipts`（保留最新 20 条去重排序、兼容 `source_receipt`）并由 `general_pi_server` 透传 `thread_id`/`attempt_id`，详情面板支持列出全部来源回执并点击“打开来源会话 / 定位本会话指令”跳转对应会话与原指令。`local-dev` 已从干净 `d758b25e` 规范重建，API 与三 Worker 同镜像 `8fe4c7be591a`，补全既有 25 条历史节点的真实会话/指令归属并通过 5174 实页 `139%` 缩放零重置、零漂移与跨会话跳转 Playwright 验收，截图见 `runs/gateway-map-focus-20261204/`。

2026-12-04 数据导图多会话体验与指标目录治理经 [PR #584](https://github.com/uukuguy/capstone/pull/584) 合入 dev `f5b50b65`，受检源码 `5e96b3d8` 的 [macOS gateway-map 门禁](https://github.com/uukuguy/capstone/actions/runs/47290199149)通过（3分03秒）。修复单子项水平 Bézier 曲线 `objectBoundingBox` 渐变消失导致的悬空节点；以 `useId()` 隔离 React `<Activity mode="hidden">` 下的 SVG `<defs>` 标识彻底消除切会话后画布变虚；建立按 `(workspace, gatewayInstance)` 共享的全局导图状态与 `sessionStorage` 持久化，切换会话不重置展开路径与镜头；按确认实例与 `type_relation` 拓扑度排序对象目录，并扩展后端独立 `data.metrics`、`database_series`（`metric_type`）与量测字典行提取及按源表自动联接。`local-dev` 已从干净 `f5b50b65` 规范重建，API 与三 Worker 同镜像 `7c98e3201d93`，5174 刷新真实网关回执（18 类含源表、33 条声明关系、5 类量测映射、126 项真实指标）并通过双会话 `<Activity>` 切换零变虚、零重置 Playwright 验收，截图见 `runs/gateway-map-fix-20261204/`。

2026-12-04 数据导图按原型标准重做经 [PR #582](https://github.com/uukuguy/capstone/pull/582) 合入 dev `0c9ceaba`，受检源码 `268773bf` 的 [macOS gateway-map 门禁](https://github.com/uukuguy/capstone/actions/runs/47270069425)通过（3分06秒）。重构还原了原型暖纸视觉体系、左对齐胶囊排版、无重叠底部 Jump 侧翼、邻域自适应缩放相机、搜索下拉层级与四段式属性抽屉；后端补齐 `exploration.table` 与 `direct_relations` 目录提取、清洗 `detail_tool` 等路由属性、为 `data.objects` 建立批量/分页候选边界，前端统一 `object_type` 与实例归组（18 类一致，无重复分裂）。`local-dev` 已从干净 `0c9ceaba` 规范重建，API 与三 Worker 同镜像 `b0005ade26d6`，5174/5173 实页零重叠、零碰撞、零内部键泄露验收截图保存在 `runs/gateway-map-rebuild-20261204/`。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) · [原型](../design/gateway-mindmap-prototype.html)。

2026-12-04 早期数据导图初版与画布修复经 [PR #579](https://github.com/uukuguy/capstone/pull/579)、[PR #580](https://github.com/uukuguy/capstone/pull/580) 合入 dev `8b09fb59`；跨会话摘要保存在 `runs/gateway-mindmap-live-20261204/summary.json`。

跨会话观察：Session B 分 11 页读到与 Session A 回执关联的 1008 个节点；轮询期间显示新增 153 项提示。Session A 在 22 次不同搜索调用后取消，未重试。此观察验证数据传播，不代表空白画布已修复或完整界面验收通过。

2026-12-02 [PR #569](https://github.com/uukuguy/capstone/pull/569) 合入 dev `fbc54640`。受检 `43bdf8ad` 的 [macOS 定向门禁](https://github.com/uukuguy/capstone/actions/runs/46903484967)通过。local-dev 已从合并提交重建，API 与三类 Worker 同镜像 `a36bb4f564d4`。执行器源码逐文件一致，原 5174 会话刷新与执行记录通过。隔离候选单次组合、四次同参查询，严格 JSON 验收通过。[执行策略](../superpowers/plans/2026-12-02-gateway-code-mode.md#数据网关执行策略)。

2026-12-02 数据探索 [PR #567](https://github.com/uukuguy/capstone/pull/567) 合入 dev `e99ff669`。受检 `c85657b2`，[macOS 定向门禁](https://github.com/uukuguy/capstone/actions/runs/46889099004/attempts/2)通过。本地 dev 已同步，三个模板入口回归通过。真实模板结果和分页恢复在隔离候选验收。常规本地服务与远端各环境的部署来源需独立核对。[执行策略](../superpowers/plans/2026-12-02-gateway-code-mode.md#数据网关执行策略)。

2026-11-27 仓库根目录恢复为日常 dev 工作树。local-dev 5174 从 `4c93e454` 重建，API、worker、Pi 和 App 均由根目录提供。保留运行数据和双仓调试源码。

2026-11-27 薄上下文专项收口。验收 [PR312](https://github.com/uukuguy/capstone/pull/312) 合入 dev `aa40bfdc`。18 条专项分支均已核对 Git 祖先关系，本地保留归档引用、工作树及验收回执。按模型启用并保留回退。[专项验收](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md)。

2026-11-27 [PR310](https://github.com/uukuguy/capstone/pull/310) 合入 dev `f027529b`。5174 已验证新版网关时间窗校验和原引用续页。[PR309](https://github.com/uukuguy/capstone/pull/309) 合入 `2592b445`，5174 已验证 Word 正文和表格预览。

2026-11-27 [PR303](https://github.com/uukuguy/capstone/pull/303) 合入 dev `c84dea97`。[macOS 薄上下文 CI](https://github.com/uukuguy/capstone/actions/runs/45897421420) 通过。5174 两次丢响应续轮均用 3 次模型调用，原样本为 11 次，续轮无网关派发。

2026-11-27 [PR301](https://github.com/uukuguy/capstone/pull/301) 合入 dev `0cd3efd7`。[macOS 聚焦 CI](https://github.com/uukuguy/capstone/actions/runs/45895766542) 通过。丢响应时保留网关回执的执行状态，同时明确业务数据不可用。

2026-11-27 [PR299](https://github.com/uukuguy/capstone/pull/299) 合入 dev `007cccdf`，[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45892205230) 通过。5174 的 16 条结果由 10,597 裁剪至 7,781 个估算 token，真实派发完成。离线包核验与 [PR298](https://github.com/uukuguy/capstone/pull/298) 的回归配套。

2026-11-27 [PR296](https://github.com/uukuguy/capstone/pull/296) 合入 dev `c5c9ccaa`。[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45888481333) 通过。5174 验证跨绑定旧续页零派发，同会话独立新请求正常派发。

2026-11-27 [PR294](https://github.com/uukuguy/capstone/pull/294) 合入 dev `66ce89ed`。受检 `fff316b1`，[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45886497599) 通过。5174 验证自动压缩后沿原动作续页，保留显式空值，单次派发。

2026-11-27 [PR292](https://github.com/uukuguy/capstone/pull/292) 合入 dev `52473e30`。受检 `4f471b47`，[macOS 薄上下文专项 CI](https://github.com/uukuguy/capstone/actions/runs/45882687001) 通过。按指令组装上下文，保留按需取证、预算与压缩、跨轮业务引用，以及模型级启停。全局默认关闭。[验收记录](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md)

2026-11-26 会话调试包完成 local-dev 阶段验收，进入 dev PR。5174 浏览器通过单入口下载、原位查看补查和主会话进度检查。18011 合成网关同一故障的现场回执、调试包和 Pi 补查均定位到提供方执行阶段。研发离线复现已保存结论被隐藏的问题，旧版失败，修复版通过。生产受控主机复验尚未执行。[设计与修复循环](../superpowers/specs/2026-11-26-debug-session-handoff-design.md)

2026-11-26 [PR289](https://github.com/uukuguy/capstone/pull/289) 合入 dev `81dc2d4d`。调试快照现场展示经核验的 Capstone 事件、网关回执编号和源码引用。历史版本 e4e00eda 的第 21 行从快照 18252154 的引用打开。[App CI](https://github.com/uukuguy/capstone/actions/runs/45740594602) 通过。

2026-11-26 [PR287](https://github.com/uukuguy/capstone/pull/287) 合入 dev `09b465c8`。恢复和停止保留终态快照，摘要回执区分适用性和保留状态，Debug 只发布一个 Capstone 记录读取入口。[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45739112597) 通过。右栏标题与会话卡一致。

2026-11-26 [PR285](https://github.com/uukuguy/capstone/pull/285) 合入 dev `08d419e2`。调试卡和 Debug 右栏使用蓝紫色。命令在登记前显示，刷新恢复。每次工具调用显示一行，保留耗时和可确认的失败原因。[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45731943475) 通过。

2026-11-26 [PR282](https://github.com/uukuguy/capstone/pull/282) 和 [PR283](https://github.com/uukuguy/capstone/pull/283) 合入 dev。长 Debug 结论随会话滚动，输入框留在底部。浏览器展示独立 Pi 操作步骤，离线导入保留操作名。[App CI](https://github.com/uukuguy/capstone/actions/runs/45729251823) 和 [Debug 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45729846979) 通过。

2026-11-26 [PR280](https://github.com/uukuguy/capstone/pull/280) 合入 dev `92a6d80f`。Debug 快照冻结网关回执范围和字段，下载时按原调用身份重核授权。旧快照报告回执缺口。[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45727429606) 通过。local-dev `9c7d9482` 已规范重建就绪。

2026-11-26 [PR277](https://github.com/uukuguy/capstone/pull/277) 和 [PR278](https://github.com/uukuguy/capstone/pull/278) 合入 dev。研发端可直接读取独立 Pi 诊断时间线。native worker 与 API 以相同路径只读挂载历史源码库。local-dev 重建就绪。[按需取证 CI](https://github.com/uukuguy/capstone/actions/runs/45724269600) 和 [挂载专项 CI](https://github.com/uukuguy/capstone/actions/runs/45725170549) 通过。

2026-11-26 [PR275](https://github.com/uukuguy/capstone/pull/275) 合入 dev `4ddecb99`。真实 Pi 提交阶段结论，右栏可查执行中和已完成快照。 [macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45722784316) 通过。local-dev 验证了按执行版本导入历史源码、受控下载和本机导入。网关现场策略未授权外带。

2026-11-26 [PR273](https://github.com/uukuguy/capstone/pull/273) 将独立 Debug 调查合入 dev `fb566e2e`。capstone-agent、capstone-app 和本地部署共同交付。受检 `a6438e17`，[macOS 专项 CI](https://github.com/uukuguy/capstone/actions/runs/45719583373) 通过。local-dev `a6438e17` 规范重建就绪并复验真实 Pi 按需分页。两侧取证、历史源码匹配及快照导入已在该交付路径验证。其余部署沿用原来源。[设计](../superpowers/specs/2026-11-26-independent-debug-diagnosis-design.md)。

2026-11-24 [PR257](https://github.com/uukuguy/capstone/pull/257) 已合入 dev `7c4c9189`。受检版本 `1a8d32d8`，定向 macOS CI 45355169488 通过。交付 Harness 可编辑规则库、局部诊断、表格校正和前端显示兼容。薄上下文仍在 `experiment/progressive-ppt-guide`，常用 local-dev 当前部署未切换。

2026-11-23 local-dev 5174 的产品源码为 `6aff8519`，合入 PR241，后端镜像 `3e7d48e811d0`。真实 Mission 主会话三轮、两份文件校验、整体报告下载和完成后续聊通过。原 Mission 在跨重建复盘后保留部分结果和独立诊断，浏览器可下载。

2026-11-23 PR237 已合入 dev `e5383e3e`，受检 `bf5ab258`，定向 macOS CI 45063171471 通过。已从 local-dev 5174 下载 Goal 与 Mission 的整体 Markdown。规范重建完成，后端镜像 `d110216c9dfc`。

2026-11-23 PR235 已合入 dev `e285d240`，受检 `faa11010`，定向 macOS CI 45060740110 通过。PR234 的端口改动先合入 `d2cd6b75`。local-dev 5174 按合并源码重建并通过真实 Goal 和混合 Mission 验收。

2026-11-23 local-dev 默认启动端口与代理来源统一为 5174，后端镜像 `fbfbadb4931c`，Pi 镜像 `518c172839cf`。用默认端口重建后，经 App 代理和 API 直接访问均通过就绪检查。端口冲突时 Vite 报错。

2026-11-23 上一候选 `59e324f14f5b` 验收迟到回执优先检查新执行及旧执行轮转。163 项定向测试通过。

2026-11-23 上一候选 `ffbafa6da548` 验收迟到回执自动接纳普通会话后继指令，真实执行器产物与输入字节一致。

2026-11-23 上一候选 `9f117101579c` 验收了前一轮确认失败后的附件队列。118 项后端测试和 51 项前端测试通过。

2026-11-23 上一候选 `718714d3ed9d` 通过 PostgreSQL 与 Pi HTTP 迟到失败回执验收。Goal 接纳独立步骤，真实模型返回经核对的结果，原指令没有重跑。

2026-11-23 上一候选 `125fb2eb35ab` 通过迟到完成回执验收，恢复原答复和制品，核对字节和去重，并接纳 Goal 后续步骤。

2026-11-23 local-dev 5174 更新为 `faef3de541d2`，Pi 镜像 `6db3f2806f8d`。隔离注入线程启动失败后，执行器保存未执行终态并在重启后读取。Goal 在原预算中重试一次，继续独立步骤并部分交付。真实普通会话 `thr_7e9f7d02058047eb71eb` 执行完成。

2026-11-23 local-dev 5174 已更新跨版本 Pi 回执核对。API 与三类 worker 镜像 `9abb9d5aab4b`，Pi 镜像 `1faf30007e03`。定向后端 245 项和 App 51 项通过。两个原 Attempt 分别显示已接纳与接纳未知，均缺少终态。

2026-11-23 local-dev 5174 更新 Mission 部分交付恢复。API 与三类 worker 同镜像 `92f5f8b1e0c9`，Pi 镜像 `b2298388aa24`。真实 Mission `goal_6328535a8c01e8ac7199c2cadadd7e9d` 先部分交付，补传资料后在同一 Mission 复盘和交付，两份制品通过字节核对。后端定向 214 项通过，前端构建及恢复竞态测试通过。

2026-11-23 local-dev 5174 执行连续性后端候选更新为 `fa33cc7779ed`。API 与三类 worker 镜像一致，Pi 镜像 `b2298388aa24`。修订覆盖终态凭据结算、Goal 步骤依赖及结果恢复。交叉回归 362 项通过。隔离注入步骤失败后，独立步骤调用真实模型，目标保存部分答复与验收结果。[修复计划](../superpowers/plans/2026-11-23-execution-continuity-remediation.md)

2026-11-23 执行连续性候选已重建到 local-dev 5174。API 与三类 worker 镜像 `799485646229`，Pi 镜像 `0e8d7cb0759f`。附件追加按精确版本自动跨轮执行，真实会话 `thr_4abb9ec5cc47c403d7b5` 的下载字节核验通过。后端定向 296 项、App 55 项和构建通过。仍有未知执行结果的恢复与异构故障验收余项。候选来源为 `6898d487` 加工作区修改。[修复计划](../superpowers/plans/2026-11-23-execution-continuity-remediation.md)

2026-11-22 capstone-app 与 capstone-agent 交付请求上下文和任务上下文。[PR232](https://github.com/uukuguy/capstone/pull/232) 合入 dev `b867fd18`，受检 `02f9a021`，定向 macOS CI 45017710776 通过。请求按实际消息边界组织，任务按指令查看保存修订及其前序。本机连续两条采购验收指令完成，八次实际模型调用，检查点、前序修订、消息分组和成果发布通过。

2026-11-22 capstone-app 取消实际请求的条目分页。[PR230](https://github.com/uukuguy/capstone/pull/230) 合入 dev `200cdda5`，受检 `864aa478`。52 项定向测试通过。真实请求按原顺序显示全部 60 个已采集条目，最后一项可直接展开正文。

2026-11-22 capstone-app 更新实际请求正文。[PR227](https://github.com/uukuguy/capstone/pull/227) 合入 dev `e3e7609d`，JSON 按两空格缩进并高亮，保留原始数字与转义。[PR228](https://github.com/uukuguy/capstone/pull/228) 合入 dev `cdf0f18a`，对比条目按原请求位置读取新增、移除或改写正文。51 项定向测试与 macOS App 门禁通过，local-dev 真实请求验证工具定义高亮与对比正文下钻。

2026-11-22 capstone-app 调整实际请求的显示。[PR225](https://github.com/uukuguy/capstone/pull/225) 合入 dev `0a3b8b81`，受检 `7859bb8a`。49 项定向测试通过。真实会话验证键盘展开正文、对比保留展开状态和窄屏布局。运行环境和任务交接直接显示在对应请求条目上。

2026-11-22 本机诊断直读由 capstone-app 负责。[PR223](https://github.com/uukuguy/capstone/pull/223) 合入 dev `6f367ae2`，受检 `cd90a534`，Mac App 门禁通过。选中请求时自动显示按 SDK 顺序的条目。展开时读取所选正文。鉴权由本机同源开发代理完成，普通入口仍可看公开摘要。

2026-11-22 受控请求快照由 capstone-agent 与 capstone-app 负责。[PR221](https://github.com/uukuguy/capstone/pull/221) 合入 dev `d6e70c58`，受检 `70f831c4`，定向 macOS CI 45001236074 通过。隔离复测保留五次正文快照，续问七次请求确认会话历史、文件与运行环境。使用实际调度关联右栏，按条读取并比较相邻快照。常用 local-dev 跨会话交接任务的五次请求可读取原任务版本和交接正文。自动清理与来源的逐项版本链仍须验收。[实施计划](../superpowers/plans/2026-11-22-instruction-context-inspector.md)

2026-11-22 上下文首屏与双向定位由 capstone-app 负责。[PR219](https://github.com/uukuguy/capstone/pull/219) 合入 dev `c6cdb445`，受检 `eac5b8b7`，定向 macOS CI 44995278673 通过。右栏先显示所选请求的占用、缓存和分类条目，历史默认折叠。行内图标和右栏返回动作共用实际请求标识，桌面与窄屏浏览器复测通过。

2026-11-22 模型请求与上下文详情由 capstone-agent 与 capstone-app 负责。[PR217](https://github.com/uukuguy/capstone/pull/217) 合入 dev `07fc442d`，受检 `aada96ea`，定向 macOS CI 44957668772 通过。隔离本地回执评审验证五次真实调用和五个可读工具返回来源，支持从执行记录打开所选请求并在右栏定位原指令。系统提示、工具定义和会话消息正文仍待接入。[实施计划](../superpowers/plans/2026-11-22-instruction-context-inspector.md)

2026-11-22 上下文分类下钻与指令关联由 capstone-agent 与 capstone-app 负责。[PR215](https://github.com/uukuguy/capstone/pull/215) 合入 dev `2bb39017`，受检 `776ff5d2`。分类色块与列表支持预览并选择，提供按指令筛选与调用高亮，定位保留右栏。两条真实指令的关联与保留视图通过浏览器复测。[实施计划](../superpowers/plans/2026-11-22-instruction-context-inspector.md)

2026-11-22 Instruction 上下文观察由 capstone-agent 与 capstone-app 负责。[PR213](https://github.com/uukuguy/capstone/pull/213) 合入 dev `ea130a51`，受检 `cf98f65d`。按 Instruction、执行尝试和请求标识记录用量。输入区和回复共用右栏。隔离实测记录了同一 Instruction 的三次 Provider 调用，历史压缩可定位，桌面和窄屏浏览器检查通过。[实施计划](../superpowers/plans/2026-11-22-instruction-context-inspector.md)

2026-11-22 企业工作台控件由 capstone-app 负责。[PR211](https://github.com/uukuguy/capstone/pull/211) 合入 dev `bf677373`，受检 `2a6e4c49`。构建、228 项定向 App 测试和 macOS App 检查通过。输入区保留任务状态和即时操作。右栏有计划、成果、过程记录。正式本地交付审查中 Instruction 和 Mission 交付两个可下载文件；Goal 首步未收到原证据，部分完成。[实施计划](../superpowers/plans/2026-11-22-enterprise-workspace-controls.md)

2026-11-17 兼容恢复修正已合入dev6714d223：PR133受检567d2638/macOS CI44034580886通过；137App/类型、191治理（1既有跳过），真实完成/取消任务与连续对话自动恢复正文。实际5173规范重建与验收见[记录](../reviews/2026-11-17-compatible-session-restoration.md)。新建已走v2连续对话；重要旧记录后续显式转换、核对后再退役废弃入口。本轮不迁移数据，任务式Work仍为现行能力；云端/demo不变。

2026-11-17 阶段二Control已完成：PR126代码合入87e780df，PR127控制收口合入7531bc1f；两项macOS CI及实际dev验收通过，精确最终回执见忽略目录runs/control-delegation-20261117/closeout-receipt.json。该工作包不再活动；云端/demo不变。[验收记录](../reviews/2026-11-17-control-delegation-local.md)。

2026-11-17 阶段一已完成：PR125合入dev4f511d46，受检edd782b6，macOS CI43909552457通过。实际dev规范重建，API/三worker同镜像3bac22777b30、ready及5173刷新恢复原文件完成目标2/4通过；原10个置顶保留。来源分支已关闭。云端/demo不变。最终自身回执见root忽略目录runs/agent-goal-acceptance-20261116/closeout-receipt.json；下文旧段落保留过程记录。

2026-11-16 持久置顶本地接受：所有者capstone-agent/capstone-app，分支fix/durable-session-pins-20261116，目标dev，产品981ddc3d。原10个置顶已自动入PG；两个浏览器入口/API重启/最终规范重建后完全保留。86后端、83App、272治理检查及独立复核通过；API/三worker同镜像47cc7638，源文件摘要一致。无CI批准、未合dev，云端/demo不变。见[验证](../reviews/2026-11-16-durable-session-pins-local.md)。

2026-11-16最终回执：PR121产品合入00999b8a，获批macOS CI43839482466通过240秒；PR122验收/控制文档合入2cc689af，单独获批docs CI43845523515通过62秒。实际dev HEAD2cc689af；已验证本地运行来源仍00999b8a。两条交付分支已关闭；重建、真实原文件续作/下载/刷新及独立审阅通过，云端/demo未变。

2026-11-16 候选f577d6f0的真实故障恢复通过：native约29.08秒自动停止、空闲账本自动interrupted、旧租约三项写保护、143字节原稿续作与2340字节报告哈希通过；原任务UID无残留，无人工取消。未合并、无新CI批准；完整能力的重启/不确定结果等验收仍开放。

2026-11-16 可恢复长任务能力实施：用户已确认设计；本地分支feat/recoverable-long-tasks-20261116提交6abb3aa9，288项定向检查通过/32项既有条件跳过。HTTP执行权已接通，阻塞输出时强制进程清理和真实故障续作尚未验收；未推送、无新CI批准，local-dev仍44abf3c5。

# 多线版本控制

2026-11-21 Goal、Mission 和跨会话续作由 capstone-agent、capstone-control 和 capstone-app 共同交付。[PR186](https://github.com/uukuguy/capstone/pull/186) 合入 dev `f9edde5e`，受检 `acb8bb7f`。定向 [macOS CI](https://github.com/uukuguy/capstone/actions/runs/44801937892)、404 项 Python 检查和 68 项 App 检查通过。真实 Goal、Mission、跨会话读取与制品交付通过。来源引用按工作区和版本冻结，历史证据保留原归属。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#goal-mission-and-cross-session-continuation)。

2026-11-21 原生 Office 转换由 capstone-agent 负责。分支 `fix/native-office-task-profile-20261121`，候选 `198de9fa`，[PR184](https://github.com/uukuguy/capstone/pull/184) 目标 dev。边界为每任务私有配置目录及实际 PPTX/XLSX 转换；230 项本地聚焦检查通过。候选镜像真实直调转换通过。此前四条超时文件任务重放均正常完成；PPTX 保真通过，XLSX 缓存 100、97、0.97；两条安装组均自主加载。[定向 macOS CI](https://github.com/uukuguy/capstone/actions/runs/44771236802) 通过；受检 48dbcf00，合入 dev f15f3bb5。功能分支已关闭。已运行的本地候选 198de9fa 与合并后的运行输入逐路径核对一致。

2026-11-20 托管技能接入由 capstone-agent 负责。受检版本 `b6f02ea4`，macOS CI 44753942044 通过，耗时 2 分 49 秒。[PR182](https://github.com/uukuguy/capstone/pull/182) 合入 dev `f5096933`。范围包括隔离安装权限、PPTX 校验、XLSX 重算和任务内按需发现。实际 dev 规范重建和 5174 工作台 API 路径已验证。真实模型从上下文读出技能身份和加载入口，第二条指令交付三个缓存值正确的工作簿；该次用 Calc 直接完成。功能分支已关闭，精确候选提交保留。默认预装和云端发布不在此批范围内。

2026-11-18 企业主会话回复与执行过程修正经 PR148 合入 dev `6d4bc023`。受检来源 `b526d771`，macOS 定向 CI `44239399878` 通过。原有真实 Mission 的两条回答、过程摘要和右栏记录已核对。47 项定向 App 检查通过。

2026-11-18 企业工作台入口首包经 PR146 合入 dev `68857937`。受检来源 `fa68bf31`，macOS App CI `44236252574` 通过。新增 `/enterprise`，复用现有会话、输入、执行详情和成果。104 项 App 定向检查、真实提交与停止、只读刷新、1440px 和 390px 布局验收通过。[实施计划](../superpowers/plans/2026-11-18-enterprise-workspace-entry.md)。

2026-11-18 Mission 注册技能配备通过 PR144 合入 dev `f22ea11c`。受检来源 `42e55f15`，macOS 定向 CI `44229048684` 通过。真实组织者选择验证技能 1.0.0，子任务加载并保存 2,007 字节记录。暂停后第二代委派使用同一版本，1,537 字节记录复验通过。无效版本在计划变更前被拒绝。见[实施计划](../superpowers/plans/2026-11-18-mission-registered-skills.md)。

2026-11-18 Mission 版本化业务资源通过 PR142 合入 dev `8d402bed`。受检来源 `d251f400`，macOS 定向 CI `44223654353` 通过，交付分支已关闭。
capstone-agent 负责资源发布、来源校验和子任务读授权。capstone-control 持久化任务版本并按代接纳观察。capstone-app 按版本下载。实际 dev 规范重建后，两项已验证任务及其 40/31 字节成果均通过版本和摘要复验。见[实施计划](../superpowers/plans/2026-11-18-mission-versioned-resources.md)和本机回执 `runs/mission-versioned-resources-20261118/dev-runtime-receipt.json`。

2026-11-18 主会话持续掌控已接受：PR140受检c2526df3，合入实际dev38a9e77f；macOS instruction-admission CI44156164744通过266秒。
持久指令队列、安全边界接纳、独立停止/发送、右栏执行详情与跨轮次约束均经真实模型、制品、刷新及停止后继续验证。
416后端、123范围、198App、8Node检查通过；实际dev规范重建镜像8d935da7通过。来源分支已关闭，云端/demo不变。
最终有限回执在本机runs/durable-instruction-admission-20261118/closeout.json；不为嵌入自身HEAD反复提交。
当前实施为feat/mission-foundation-20261118，所有者capstone-control/agent/App，目标dev38a9e77f。
粗略意图创建、主会话入口、同一记录兼容投影、注册工具配备已接通；事件驱动组织者接续与真实子任务制品授权正在联测。
默认5173前端仍是接受基线38a9e77f；本机后端为Mission候选941afaee，候选前端5174。API/三worker同镜像ca3c0409，规范重建/缓存维护通过。
同一指令真实验收已通过：一次提交、先一任务、两次自动复盘及两次委派，第二任务实际读取同一源版本并保存实测报告。
原文36字节/hash19b133e4，报告3644字节/hash2ffc9338；三项typed条件全met，Mission delivered但acceptance仍null。
91Control/485后端/200范围/94App与Node/类型通过；尚待轻量CI/dev PR集成。旧失败试验保留，不算通过。[验证](../reviews/2026-11-18-mission-conversation-local.md)。
最终自身合并、实际dev重建与5173复验写入本机runs/mission-conversation-20261118/closeout.json及实时旁文件，不为快照自身HEAD重复提交。
PR138执行详情与PR139轻量CI规则均已合入dev c8de9924，旧候选段落保留历史。

当前工作：feat/execution-details-20261117，capstone-app，目标dev4e81c5f6。
候选f1c4dc57复用过程/回答至右栏，主会话保留制品入口；189App/类型、143范围检查通过。
真实历史记录、分页、刷新和窄屏已检查；最终规范重建及5174复验通过。
独立审阅工具因模型配置不可用，未取得独立结论。未CI、未合dev，云端/demo不变。
下方运行观察候选段落属于已通过PR137收口的历史记录。

2026-11-17 活动工作：feat/control-runtime-views-20261117，所有者capstone-app，
目标dev dc6ada7b；候选71f6ef6e。三视角切换、控制事件泳道、诊断原绑定与阅读位置保留。
86项App/类型、123项范围检查通过；真实单阶段保存124字节文件，6事件及原会话定位通过。
候选5174验收，实际5173尚未包含新界面；未CI、合并或部署候选，云端/demo不变。
下一步单次macOS control-task-board定向门禁与dev PR；完整工作空间与Agent轨迹接入后续实施。
计划：../superpowers/plans/2026-11-17-control-runtime-views.md。
Control事件PR136已合dc6ada7b，受检41db18f5/CI44080297410通过；实际dev规范重建、
六旧目标只读接口及隔离/分页通过。分支关闭。任务看板PR135已合a7fb27d4并本机接受。

2026-11-16 Agent目标模式实施已开始：所有者capstone-agent/capstone-harness，消费者capstone-app；feat/agent-goal-mode-20261116目标dev，工作区为historical-input-receipts。验收边界是显式目标、有界自动接续、暂停/修改/取消、持久恢复和真实模型成果交付。当前仅状态契约与Work快照兼容通过87项本地检查，14项数据库条件检查跳过；控制命令和自动接续尚未接通。下一步实现版本化控制命令与事务验证。未合dev、无CI批准、未部署；控制图对齐随本实施检查点更新，不把此记录当作能力验收。

2026-11-15 worker中断文件恢复候选f0976baf本地复验通过：规范重建8952043d同镜像，旧租约三项写入保护、running→incomplete→interrupted顺序、28字节原稿读取/恢复报告及Vivaldi刷新通过。native任务在父worker丢失后仍运行，实验做了显式人工取消；此生命周期缺口未解决，整链worker丢失接受仍为partial。116定向/123分类检查通过；PR120已合入dev 44abf3c5；明确批准的macOS CI43806396571通过116秒。[验证](../reviews/2026-11-15-worker-loss-product-recovery.md)。下段保留实施过程。

2026-11-15 当前修正：worker中断后已保存文件封存与历史准入，所有者capstone-agent，分支fix/worker-interruption-products-20261115目标dev，候选f0976baf。真实SIGKILL的旧租约续租/事件/完成提交均被拒绝，但初稿未封存，真实续作无法读到。修正复用现有incomplete封存事务和同Work历史契约；116项定向检查、123项分类检查及真实PG回滚/原字节读取通过。PR120已合并；CI43806396571通过；合入后规范重建通过。[范围与证据](../reviews/2026-11-15-worker-loss-product-recovery.md)。独立native任务父worker丢失后继续执行的缺口单独记KNOWN-ISSUES，不宣称已解决。

2026-11-15 Harness取消/恢复证据已由PR119合入实际dev fffc881e；受检0e1fb9f2，获批macOS docs CI43723280469通过111秒。dev/origin一致，来源分支本地及远端关闭，恢复bcde2615保留。24项含PostgreSQL、真实取消/独立新指令/API重启/Vivaldi刷新证据已归档；无运行代码变化，运行来源保持5798dad6，worker异常退出和租约回收仍未接受。下文为过程记录。

2026-11-15 Harness取消/恢复现有契约复验通过：真实工具运行中取消后0.548秒观测终态，初稿取消标记保留；同Work新指令、API重启及Vivaldi刷新后两终态和两个文件摘要保持，无旧final.md。24项定向检查含PostgreSQL通过，无运行代码变化。证据分支docs/harness-cancellation-acceptance-20261115归shared-agent，目标dev；本轮未启动CI。[验证](../reviews/2026-11-15-harness-cancellation-restoration.md)。worker异常退出和租约回收仍为独立待验收项。

2026-11-15 最终收口：PR118已合实际dev d718050c；受检1250ac71，独立批准的macOS docs CI43708007107通过125秒。dev/origin一致，两个来源分支均关闭；完整恢复69739de9与52561c4c保留。运行来源仍为已验证5798dad6/镜像1cd6589b，文档合并不等于新增部署。当前无活动实施包；下文保留过程记录。

2026-11-15 实际dev5798dad6规范重建与合并后恢复通过：API/三worker同镜像1cd6589b0c8b，默认App5798dad6，Vivaldi刷新后两条交付回执和7条文件下载摘要保持。项目缓存apply通过；来源功能分支已关闭，恢复52561c4c保留。当前仅文档收口待另行批准一次docs CI；未启动第二次CI。下文保留候选与重建过程。

2026-11-15 PR117已合实际dev5798dad6，唯一获批macOS historical-inputs CI43704515136通过149秒；受检6625c0bb。来源分支已正常关闭，根目录原状态草稿完整备份52561c4c并恢复；实际dev规范重建进行中。文档/控制收口分支docs/historical-input-closeout-20261115归shared-agent，目标dev，需独立批准一次docs CI；未启动第二次CI。下文候选记录为历史过程。

2026-11-15 历史输入交付候选492b78e2本地接受：规范重建、API/三worker同镜像13a0eec29d86、两轮真实模型及Vivaldi执行详情/刷新通过；两条回执、7条下载摘要与31/62合计核对通过。定向门禁104后端/73App及类型、123分类检查通过。根源码为e0fc951e临时候选补丁，非已合入；CI尚未批准，云端/demo未变。[验证](../reviews/2026-11-15-historical-input-delivery-local.md)。下段保留重建前记录。

2026-11-15 当前实施：历史输入交付回执，所有者capstone-agent/capstone-app，分支feat/historical-input-receipts-20261115，目标dev，源码492b78e2。103项定向后端（含真实PostgreSQL）及73项App/类型通过；精确完成确认后记录，重复交付幂等，执行详情不冒充分析或派生来源。根工作区仅临时应用该提交的8个运行/测试文件用于规范重建；原7个收口文件及3份研究/设计草稿保留。重建仍在基础镜像元数据阶段，尚未确认切换；未合dev、无CI、云端/demo未变。[设计](../superpowers/specs/2026-11-15-historical-input-receipts-design.md)。下一步为真实续作及Vivaldi刷新回执验证。

2026-11-15 大资源范围读取及文档收口已完成：PR115产品合并f185c080，PR116收口合并e0fc951e；受检9d50ac5d的获批macOS docs CI43689071826通过77秒。实际dev/origin同步e0fc951e；产品与已重建f185c080内容相同，运行来源仍f185c080/镜像5517fe25971f。默认5173及报告/三条回执已验证；三个来源分支均关闭，恢复工作树与stash保留。云端/demo未变。

2026-11-15 大资源范围读取PR115已合入dev f185c080，受检6f5605d4；获批macOS resource-ranges CI43686809091通过229秒。实际dev规范重建ready，API/三worker同镜像5517fe25971f；默认5173报告/三条回执恢复通过，缓存apply。设计/实现分支关闭，恢复工作树和stash保留，云端/demo未变。

2026-11-15 PR115合入前产品21b8f7c8在候选5178完成真实1GB取样与恢复；该记录保留为验收来源，当前实际dev入口为f185c080/5173。

2026-11-15 最终收口PR112已合入dev 41ebc822；文档CI43617777424通过148秒。实际dev同步；产品与受检7e57641f/已重建c6167e5e一致，运行来源c6167e5e保留。研究/实施工作树仅为回执恢复源。

2026-11-15 成果对照与采用PR111已正常合入dev c6167e5e，实际dev同步。精确来源7e57641f，macOS定向CI43613326116通过139秒，独立复审无阻塞。真实模型与浏览器闭环通过；规范dev重建ready通过，API/三worker同镜像da743e04de15；默认App5173，云端/demo未变。

2026-11-14 当前工作：成果对照与显式采用，活动分支feat/product-comparison-adoption-20261114，capstone-agent/capstone-app所有，目标dev。后端真实挂载、前端接入已有预览，审查修复825634e6已完成；规范重建及真实模型/浏览器闭环通过，独立复审无阻塞，待dev PR；无CI批准。先前局部引用已由PR109/110集成。

2026-11-14 PR109已正常合入dev ae0761d1，实际dev同步；来源46baa17e已获独立审查及macOS CI43601082796验收。local-dev运行来源仍a65b35b6，云端/demo未变。研究实施已合并，控制收口草稿待治理集成。

2026-11-14 [PR109](https://github.com/uukuguy/capstone/pull/109) 已创建，精确来源46baa17e，目标dev；唯一获批macOS定向CI [43601082796](https://github.com/uukuguy/capstone/actions/runs/43601082796) 通过（macOS 140秒）。未合并，运行候选仍a65b35b6。

2026-11-14 当前应用局部引用运行候选为 `a65b35b6`；研究分支 `7ef73be1`另含定向门禁与恢复测试，尚未合入dev。local-dev后端与候选App5175已规范重建；真实三轮、两段独立材料、幂等重试、原文件摘要保持及Vivaldi刷新通过。原文件删除后的段落重试补充检查通过；本地定向门禁通过。控制草稿待PR集成；无新CI或云端/demo部署。以下发布记录为历史基线。

2026-11-14 PR107验收文档正常合入dev `0d682556`，macOS文档CI43571511523通过；实际dev已同步。其余6份历史说明/计划修改及9个设计源文件已由PR108合入dev9c855eb2，macOS治理CI43573233405通过118秒；实际dev同步且原件摘要一致，临时分支已关闭；没有新产品实现或部署，参考文档不改变现行企业设计基线。

2026-11-14 发布回流已接受：PR106正常合入dev `20b6cbc0`，macOS治理CI43570026586通过（118秒）；实际dev已快进。默认App5173为1.1.0、仓库20b6cbc0、产品fcc55dbc、clean；规范重建ready，API/三worker同镜像d4c15650，8条新成果与47条历史PPT摘要通过。原用户文件及恢复stash保留，无云端/demo更新。以下旧段落为过程记录。

2026-11-14 v1.1.0源代码发布已接受：第二次双平台CI43564049919通过，Linux33分49秒/macOS44分38秒。
PR105正常合入main b6b144c7，annotated v1.1.0已推送且远端对象/目标核对一致；版本/补修回流dev待准备。
没有部署cloud/demo/local-demo，当前local-dev仍为已验证修复来源fcc55dbc。

2026-11-14 第二次双平台发布CI已明确批准：3429e6a0已推送至PR105，CI43564049919的Linux33分49秒通过，macOS运行中。
首轮两项失败均已受控复现与本地补修；main/tag待通过，不授权第三次CI。

2026-11-14 用户明确批准本次v1.1.0双平台发布CI。PR105已创建，冻结21c2ae91，
CI43559147625的Linux在28并发背压用例连接重置而失败；macOS47分07秒后SDK回归654通过/1固定轮询失败；main/tag阻塞，不授权重跑。

2026-11-14 用户要求重要版本tag并合入main，明确选择v1.1.0。发布候选
release/v1.1.0 已保留main22cd1728祖先，未改dev8d97596c基线；3690e8ff统一
产品/backend/App版本；04f127e4修正类型、依赖锁、Kernel协议归属、测试与直接验证入口，并补齐发布说明。本地完整门禁26分56秒退出0，正式App构建与真实续接/6条新工件及47条历史下载hash通过；CI定义86599cf1补入App构建，
PR105及本次获批双平台CI43559147625已开始，v1.1.0 tag待验收。

2026-11-14 本轮已收口：PR104将PPT模板库、默认国网、冻结源包/PDF和执行统计合入dev `8d97596c`。
第二次定向macOS CI43496930369通过4分08秒，受检b089faa6与合并树一致；首次失败与本地补修保留。
本地/远端dev同源。旧PPT81dd3652原SHA归档、8个未提交文档保留，旧远端43acac28及临时集成分支已关闭。
引用研究2bd086af已归档、3个未提交文档保留；剩余问题归设计待办。当前没有活动功能/研究分支。
实际dev规范重建与默认App恢复通过，47条历史下载摘要一致；没有新增CI、cloud或demo部署。

PR104 补修已推送 `b089faa6`；用户批准的第二次同范围 macOS CI43496930369
已开始，未扩大检查范围；当前 dev 仍为b4992b94。

PR104 已创建，受检HEAD `5cb6b6e1`；第一次 macOS presentation-library CI43494883528
运行2分00秒失败：584通过/66跳过/1个既有父任务清理预算测试失败。补修`b089faa6`
仅改测试预算与既有定向路径登记；延迟注入、86项Pi及113项治理本地通过；相同CI调用方组585通过/66跳过，未推送或重跑。
尚未合入 dev，等待第二次同范围CI的明确批准。

2026-11-14：用户批准 PPT 实现回流与旧引用研究关闭。集成候选29c0ce72基于dev b4992b94，
模板目录、默认国网入口、冻结源包/PDF和服务总线统计已提取；本地定向检查通过，规范重建
API/三worker同镜像0fcc37a0，真实四轮与47条下载摘要通过。尚未合dev、没有新增CI批准。
引用研究2bd086af原SHA归档，50项当前组合测试通过；剩余投影/真实网关问题归设计待办，
不再作为活动研发分支。见[PPT与研究收口](../reports/2026-11-14-presentation-integration.md)。


2026-11-14分支归属审计：30条非归档本地工作分支收敛为2条研发/研究入口。22条已在dev祖先中的头与6条明确归属的历史头均保留原SHA归档；17条旧远端别名和PR50已关闭。PPT是唯一待集成功能候选，引用执行为暂停的独立研究；R1设计和R0实验归研究待办/历史，不算活动实现。14个工作树与53个未提交文件校验无丢失。详见[归属审计](../reports/2026-11-14-branch-ownership-audit.md)及[恢复映射](../reports/receipts/2026-11-14-branch-ownership.json)。引用整理未触发CI；随后独立获批的文档CI43480426385通过2分38秒，PR103已合入b4992b94且临时审计分支关闭。未改运行代码或部署。所有图中Git来源已用发布的引用/恢复标签覆盖。

本段及当前快照为合并后回执：只同步实际dev工作区的当前状态，不为嵌入快照自身提交号循环提交或重复CI。

2026-11-13：旧 grid-agent 发行包、源码和 CLI 已删除，测试及开发检查迁入
pandapower-application。独立集成源码79d2dc23已规范重建到local-dev，API/三worker健康且
同镜像f8270cec；App补修0c5be667通过80项会话测试。完整制品检查通过；集成定向
861 Python、84 Node、附件13项通过，PostgreSQL另行29项通过。
真实模型两轮完成附件计算、成果保存和续接，两个成果下载哈希、HTTP与浏览器刷新恢复通过。
PR101面向dev，远端20469225与本地a89afbf6源码树462cf806一致。
CI43443261387定向macOS通过，耗时1分58秒：988 Python、84 Node、93 App，
公共治理254项通过（与前述有重叠）。先前取消、缺SDK和治理旧测试失败记录保留。
2026-11-14显式使用Clash7897后，PR101已合并为0616023f，实际与远端dev已同源；
合并树与受检20469225完全一致。实际dev规范重建通过，API/worker同镜像8cf3d25f，
Pi安装层命中缓存，范围清理完成。旧任务HTTP恢复、成果下载摘要和浏览器恢复通过；
默认App5173已切到实际dev，旧候选工作树和数据保留。代理规则979bf0c4与最终控制39d14dc5
已随PR102合入4b857ac9；文档macOS CI43473293838通过2分08秒。实际及远端dev均4b857ac9，
后端运行源码保持0616023f，文档合并不重建运行镜像。两个受检分支已关闭，本地旧实现引用转恢复分支。
无远端部署。本段及生成快照记录合并后状态，不为嵌入自身提交号循环提交或重复启动CI。
资源GB传输、两万事件回放、真实模型两轮及工具按需加载证据见已有回执。
本轮代码、本地入口与最终控制已收口；[集成真实回执](../reports/receipts/2026-11-13-integrated-runtime.json)。
[迁移回执](../reports/2026-11-13-pandapower-application-owner.md)。

2026-11-11：local-dev App版本号改为8位，源码6248a434；12项页头检查、类型检查、规范重建及实页显示通过。API/三worker同镜像3918c8d38e34，ready；本项目缓存维护完成。

2026-11-10：普通PPT默认国网修复c051a832已更新local-dev/dky3-dev，真实普通入口14.64/34.85秒及实际国网封面通过；远端在原任务结束后更新。[验证](../reports/2026-11-10-default-state-grid-template.md)。

2026-11-10：前次PPT报告修复部署源码139c9700，当前默认模板补修见上。真实生成/预期失败、文件摘要、PDF页数与源码身份通过；按用户本轮范围不启动CI或PR。[回执](../reports/2026-11-10-presentation-report-repair.md)。

2026-11-10：本轮PPT模板库与服务总线记录候选eb481485已部署local-dev/dky3-dev。标题栏与明细按单次调用统计，累计任务值忽略；真实取源/刷新及国网PPT/PDF下载摘要通过。dky3-dev组合任务89.41秒，原数据/配置保留，验收标签dky3-dev-20261110-1729-eb481485；未合入dev，无新CI。[执行回执](../reports/2026-11-10-service-bus-execution-records.md)、[模板库回执](../reports/2026-11-10-presentation-template-library.md)。

2026-11-08：eb97c116修复自动方法选用的语义入口与应用上下文；首版隐式试跑失败明确保留，最终本机联调两轮分别自动加载/报告规划+可比性、核验+可比性，首轮3次元数据/续接0次，产品哈希和原版保留通过，简单问题0工具。17Python/10SDK及doctor通过；local-dev同镜像8cdef9ae37c8、关键源码匹配、缓存维护完成。HEAD8ef35c8a为回执；缺省三区研发断网，测试会话本机联调，原PPT不补记录、完整业务未重跑，无CI/合并/远端部署。[回执](../reports/2026-11-08-automatic-skill-selection-repair.md)。

2026-11-08：076f0d14修复执行中底部记录窗口被80px限高的问题，底部允许既定最大高度，上滚仍按可见空间限制。先失败的80/360回归通过，142项组件/类型/doctor通过；local-dev规范重建ready，后端/App同来源，镜像7a739cc4165e，三区研发保留，缓存维护完成。HEADa334d2b6为回执；实时长过程实页待体验确认，无CI/合并/远端部署。[回执](../reports/2026-11-08-process-tail-height.md)。

2026-11-08最终交互：取消手动技能选择，改只读“技能目录”，位于“电网模型”前；英文名主标题、A–Z排序、状态小图标悬浮说明。后端8f1269f9/Appa9acbbb3在local-dev就绪，镜像271fe401c3e8；三区研发保留。候选HEAD8c0c7b5d为回执。154项及追加20/7项检查、类型/doctor通过，缓存维护完成；原IG1错误映射待验收，无CI/合并/远端部署。

2026-11-08：用户确认默认无需配置技能，7051701c将可选会话技能移入输入区“设置”，移除顶部入口。12组件/类型/doctor及已有标签界面通过，规范重建ready，同镜像70eaeab4c00a；三区研发保留。候选HEAD17f7e154为回执，实际后端/App来源7051701c。原IG1剩余验收保持开放，无CI/合并/远端部署。

2026-11-08：复审确认旧客户端无身份重存缺口，2980845d已修并通过48项检查/1跳过；local-dev最终重建ready、镜像7a739cc4165e、会话成果恢复通过。分支HEADecbb0b6e为验证文档，App内容来源2980845d。设置弹层已核对，执行期错误文案/冲突实页仍待验收。[复审复核](../reviews/2026-11-08-session-skill-scope-followup-review.md)。

2026-11-08：会话技能R1–R5修正5d4c8f5b及镜像修复8a2ebec5已在local-dev就绪；227Python/7跳过、264App及7镜像检查通过。三区研发两轮真实会话、产品续接及下载哈希通过；独立复审进行中、设置界面验收未完成，IG1不关闭，无CI/合并/远端部署。[修正回执](../reports/2026-11-08-session-skill-scope-repair.md)。

2026-11-08：设计与IG1实现已完成独立模型审查及逐项源码复核，结论REQUEST CHANGES。排除传递、内容身份和恢复路径需修；原报告中无充分依据的指控已标明不采纳。评审文档HEAD c8149a9c，运行源码406c7d7b/三区研发选择不变，无CI/部署/合并。[评审](../reviews/2026-11-08-session-skill-scope-independent-review.md)。

2026-11-08：会话技能作用域候选406c7d7b已实现，122Python/9环境跳过、101App、类型与doctor通过。local-dev连接“三区研发”，两轮加载/报告、指令排除、在途冻结、服务端恢复与产品哈希通过。最终规范重建ready，六份backend字节匹配；界面截图与独立审查未完成，IG1不关闭；无CI/合并/远端部署。[回执](../reports/2026-11-08-session-skill-scope.md)。

2026-11-08：六项调查技能及执行记录候选2badb1ee，基于未合入7ea164de。本地重建就绪；六方法跨两轮真实试跑并保存校验产品，分析质量仍有限制。并行实测两工具各约2.021秒、启动器整批2.087秒；185App、32Node、204Python（32跳过）及82执行进程检查通过。无CI、push、PR或dev集成，其他部署保持。[设计](../superpowers/specs/2026-11-08-investigation-skills-design.md)。

2026-11-08：通用工具队列与真实执行记录候选已在local-dev验证；最终源码b473fe0d，控制/门禁ed253613。应用、relay与源端默认8路；真实模型16项同批、20工具零错误、实际源进程峰值8，29.176秒，产物哈希及刷新通过；部分结果禁止重放补修146项检查通过。旧16项保留实际并发未知。未合入dev、未运行CI，其他部署不变。[回执](../reports/2026-11-08-tool-execution-lifecycle.md)。

2026-11-07：用户指定的浏览器新会话“迎峰度夏”方案已完成，Thread thr_08c639e61db6a04355b8；104.822秒、13次模型响应，23766字节产物下载哈希通过。只读能力/契约，当前本机联调和运行来源248865b1保持；仍有模型主动旧发现/完整单工具契约读取，不称最优流程。[案例记录](../reports/2026-11-07-capstone-progressive-gateway-v1.md)。

2026-11-07：渐进发现 v1 候选248865b1已规范重建local-dev，API与三worker同镜像99852876；App仍df4ddf61。728项Python/35跳过、83项Node、41项App及类型/边界通过；真实HTTP首次执行零tools/list，源连接失败后契约仍可读且阻止原样重放。两轮模型、产物及失败过程恢复通过；启动1.268/0.942秒，整轮110.45/133.55秒，未证明规划提速。独立审查连接失败，未合入dev、未启动CI；63/66及远端不变。[实施回执](../reports/2026-11-07-capstone-progressive-gateway-v1.md)。

2026-11-07：PR98正常合入实际dev9689c434；获批macOS CI42370539679用时2分43秒通过。43工具的新分段契约两轮复验完整读取31→0、契约字节减少63.6%，总耗时238.89→259.99秒，未证明提速；两项指定判断在本例纠正。本机后端仍9773fca6、Appdf4ddf61，远端Capstone与main不变。[分段复验](../reports/2026-11-07-gateway-sectioned-contract-recheck.md)。

2026-11-07：动态能力候选9773fca6已规范重建本机后端；191Python/32跳过、25Node通过。真实两轮方案121.21/117.68秒、产物下载哈希及API恢复通过；29→2份契约读取，分析准确性与成本仍有缺口。App保持df4ddf61，dev未合入、无CI，远端不变。[回执及网关建议](../reports/2026-11-07-gateway-capability-discovery.md)。

2026-11-06：PR94已合入dev a4efea0e，macOS CI42147526730通过；PR95按用户明确研发快照例外合入main22cd1728，重复发布CI已取消。注释tag dev-snapshot-20261106-22cd1728。三套dev均部署22cd1728，页面/就绪/API-worker同镜像通过，真实短任务本机3.10秒、63为8.86秒、66为9.61秒完成。数据与网关保留，非双平台发布验收。[部署回执](../reports/2026-11-06-three-dev-deployment.md)。


## 工作区兼容补丁（历史，已由PR98集成）

以下表格保留修复前记录；现行源码已由PR98集成，旧“未提交”状态不再生效。根工作区恢复引用为refs/capstone/recovery/pre-pr98-root-20261107。

| 路径 | 状态与恢复 |
| --- | --- |
| `packages/capstone-agent/src/capstone_agent/data_gateway_mcp.py` | MCP 工具名接受 `[A-Za-z0-9_.-]{1,128}`；同文件原有 publication extra-fields 兼容改动须保留并分开审查。源码已验证，未提交、未部署。 |
| `packages/capstone-agent/tests/test_data_gateway_mcp.py` | 覆盖 provider 命名空间、大小写、点号、128 字符和非法名称；72 项源码测试通过。未提交、未部署。 |

恢复时先核对上述两个文件的工作区 diff，保留同文件已有兼容改动；不要把源码测试通过当作运行环境已更新。三套 dev 的 `22cd1728` 部署记录不变。

2026-11-05：984131e3已部署local-dev，补齐独立分页链tools.map、稳定tool身份和helper同源契约；55Node/20Python通过、1环境跳过，1313运行输入一致。真实6链各2页，共12次查询最大并发4、查询区间1.5998秒、整轮40.9591秒、0工具错误，203字节CSV下载哈希及刷新通过。原任务42错误分为29网关/7组合/6bash；网关运行包缺grid_database已按用户授权通知，未收到回复，不声称原任务所有错误已修复。实际dev HEAD6c55e6ee未移动，无CI/合并，内网未联系。[补修回执](../reports/2026-11-05-batch-regression.md)。

2026-11-05：结构化工具批次候选4ba17891已部署local-dev，全角色healthy且来源一致，私有配置未变。新增calls输入复用整批预检与结果引用，同一组合会话共享最多4路；未知/写入独占，取消与单项失败保留结果。141项通过/33环境跳过、11项新测试及固定Pi SDK参数验证通过。真实commercial模型采用calls，两次限量只读均成功且并发2，查询区间1.7953秒；整轮28.995秒，刷新恢复通过。会话归档后追加导出被拒，不重开或重查，不声明121次查询整体提速。dev HEAD6c55e6ee未移动，无CI/合并，两个内网未联系。[回执](../reports/2026-11-05-structured-tool-batches.md)。

2026-11-05：用户授权先在local-dev部署7387ef7f，已全角色healthy；两个内网仍为最后确认367374aa加overlay255c8855，未触碰。私有阶段计时304项/35跳过/27.46秒、绑定复用93项/22跳过/5.00秒及复审沿用，代码未再修改。真实普通会话使用commercial-deepseek-flash，3.1359秒完成“你好”，HTTP确认0.1637秒，1轮LLM、无前置理解与工具，刷新恢复通过；模型未输出Thinking（0条preview/0条durable），不计DSV4首Thinking验证或与其6.2秒比较。私有计时记录资源59.403毫秒、Popen70.391毫秒、request556.693毫秒、headers965.836毫秒、firstbytes976.483毫秒、firsttext1843.916毫秒；只读binding仅1次GET23.89毫秒、总39.566毫秒。本地候选部分验证通过，DSV4与内网真实验证未通过，不声明其性能改善；实际dev HEAD6c55e6ee保持，未合入dev，无CI。[候选回执](../reports/2026-11-05-first-thinking-latency.md)。

2026-11-05：直接native入口来源367374aa已部署三套联调，314项定向通过、33项跳过、17.01秒，复审无阻断项。本地普通会话9.5574秒完成，首preview6.1139秒，无前置理解，刷新恢复通过。63网关任务96.3927秒完成，discover_gateway334毫秒，26条preview、7条durable，入口级目录回答与370字符恢复通过，不代表全部底层业务服务覆盖。独立overlay255c8855通过22项/1.62秒，63与三区仅general-pi排除未启动专业端点，运行源码及镜像仍367374aa。63配置后普通会话8.0752秒、首preview6.1726秒、8条preview/2条durable、1轮LLM、无工具及前置理解，显示与恢复通过；准备1.7879秒，之前网关准备18.2904秒。专业工具可达并保存ieee39_overview.json，但超180秒试验预算后由操作者取消，不计完整任务通过或性能接受。实际dev HEAD6c55e6ee未移动，候选未合入dev，无CI。[回执](../reports/2026-11-05-direct-native-entry.md)。

2026-11-05：Thinking模型能力修正来源3a8eaf76完成470项定向检查、38项跳过，耗时42.59秒并通过复审。三套全角色同源；内网默认18804、本地默认及明确选择保持。63真实任务完成，运行页面可见76次更新，76条preview对应12条durable，首preview比durable早1.3011秒，刷新展开恢复976字符。本地Python工具调用完成，267.421秒，7条durable（4条native），刷新恢复225与364字符两段。仅Thinking显示验收通过；本地耗时明显慢，63原问题返回模型目录而非网关工具，性能和回答语义未通过。数据、网关、凭据保持独立，无CI/合并。

2026-11-05 16:55：按用户要求，63/三区新会话缺省统一dsv4（18804），本地原默认保持。三套全角色同步bfb16344，公开App/目录、运行身份通过；两个不指定模型的真实请求均完成，提交profile为18804且理解引擎为dsv4。137项定向/9跳过通过，明确Qwen选择仍保留。后续优先在63联调，各环境数据/网关/凭据继续独立，无CI/合并。[默认模型回执](../reports/2026-11-05-default-dsv4.md)。

2026-11-05 16:35：按用户要求，三区研发、63内网联调、本地联调的API/worker/native/App统一源码f34bb4d3，运行身份与公开App包均核对。63已真实生成并下载version-check.txt，9字节及哈希通过，网关保持connected/契约可用；旧数据表与备份哈希一致。本地以同源固定构建联调，保留后续恢复工作树Vite路径。后续优先在63联调，三套凭据/数据保持独立。无CI/合并/其他部署更新。[同版本回执](../reports/2026-11-05-development-version-alignment.md)。

2026-11-05 16:06：用户明确选择取消当前任务后立即更新，正常取消确认后部署后台f34bb4d3/nativec446063c，App保持073860ca；API/worker同镜像c8414ced健康。显示75毫秒/256字符，数据库仍5秒/16KiB，并补齐host任务ID关联。344项定向/32跳过、复审与本地真实57批推送通过；三区真实74批推送对应3条正式Thinking，执行57批中位接收间隔46.4毫秒，刷新与原产物哈希保持。未宣称原病态任务整体提速。[修正记录](../reports/2026-11-05-smooth-thinking.md)。

2026-11-05 15:32：三区后台/App更新073860ca，直接Thinking推送和5秒有界异步入库试验已开启；API/worker同镜像5acaa8e8、App9556e9cd健康，native与数据保持。Qwen真实5批推送全部对应2条正式事件，首批3.446秒早于正式6.966秒；真实帧组件重放无重复。dsv4正常完成但无思考文本。原三份产物哈希保持；127后台/106前端定向、类型、构建及本机规范重建通过，一项已复现基线失败单列。完整病态算例性能和视觉由用户复测，无CI/合并。[回执](../reports/2026-11-05-direct-thinking-preview.md)。

2026-11-05 14:43：三区后台更新68bd1e07，API/worker同镜像f875656f健康；去掉业务任务重复理解，保留完整冻结上下文。用户103.7/13.0秒已对齐到两轮RPC；早先16.3/5.7只是直接探测，不能代表会话。新完整规划验证Qwen38.140/dsv423.165秒、一轮各一次，非UI时间及固定提速承诺。等用户任务结束、活动数为0后切换；App22be9e5c、nativecc50f8d8及数据保持。[回执](../reports/2026-11-05-single-pass-understanding.md)。

2026-11-05 13:54：三区App更新22be9e5c/image992ea422，缺少思考文本时保留活动Thinking状态，66项定向/类型/构建通过；只重建App，后台cc50f8d8及进程不变。用户主动重试的算例已完成，三份产物下载哈希通过；数值结论未独立复核。[显示补修](../reports/2026-11-05-thinking-visibility.md)。

2026-11-05 13:38：三区修复cc50f8d8已部署，API/worker同镜像a6ee8475、native2d13aca8健康。思考/正文合并写入，两模型理解随冻结选择；原失败指令的有界真实理解Qwen16.346秒、dsv45.734秒通过，思考写入10/0，最大队列延迟0.028/0.001秒。两模型简短真实任务和恢复通过；完整病态算例未重跑。源引用未合入dev，无CI；.63/main/cloud不变。[回执](../reports/2026-11-05-intent-backpressure.md)。

2026-11-05 13:06：dky3-dev缺省网关“三区研发”已连接，契约available；新会话确认默认来源可用。凭据仅在受保护配置，未调用模型；真实产物验收仍待完成。[回执](../reports/2026-11-05-dky3-dev-deployment.md)。

2026-11-05 12:58：三区研发已部署，入口 http://192.168.72.66:5173/ ，标签dky3-dev。后台2b6dd8a3、App c4466005；四角色健康，API/worker同镜像f1e74483。独立数据卷和新凭据；用户选择稍后在页面配置网关，任务提交因网关未配置被拒绝，未调用模型、不打验收标签。[三区回执](../reports/2026-11-05-dky3-dev-deployment.md)。

2026-11-05：内网运行未合入dev的源码快照2b6dd8a3，四角色healthy，API/worker同镜像776c30a5。真实CSV验证因120秒理解超时失败，下载/继续/恢复尚未验收，不打验收标签。旧镜像与数据库备份保留；dev仍6c55e6ee，main/cloud不变，无CI。[部署回执](../reports/2026-11-05-intranet-deployment.md)。以下11月4日条目为历史来源。

2026-11-04 16:44：内网 App 换为 c0cacc597a79，脚本 index-D6zsKizj.js。页面仍显示 intranet-dev · v0.1.0 · 6c55e6e，宽 HTML 表格在右栏内横向滚动。API/worker 与 native 未重建。上一张 App 保留为 6c55e6ee-before-table（ff9eb4569105）。11:41 起内网与本机页面统一显示仓库提交 6c55e6ee。本机页为 local-dev · v0.1.0 · 6c55e6e。API/worker d501f0602126同镜像，native单层e4eb33b6a105，四角色healthy。管理开关0，原生槽位1。线程thr_e62c227c65f77ecebe76，CSV 28字节，SHA 2768941343fc416a853150b53375eac4a42c7dc67705a728bde8e0d89446a300，继续读取与快照恢复通过。postgres/objects仍为20261101。空白页镜像与user-local页镜像分别保留为6c55e6ee-blank-version、6c55e6ee-user-local。验收标签仍指向首张App，不移动。main 0b68c607与cloud/demo不变。这不是完整发布验收。[回执](../reports/2026-11-04-intranet-deployment.md)。

2026-11-03 21:11：PR93字号修正已合入实际dev6c55e6ee，受检3e8625f5文件树与合并树一致。
获批macOS CI41641127761通过5分06秒：1502项App测试、构建及232项治理/2跳过通过；原151项定向、类型和用户截图同一会话复验通过。
来源2148db14：正文/表格/行内代码统一13px，标题约16/15/14px；实际dev规范重建ready，同镜像bc0ded4b，App仓库6c55e6ee/产品2148db14，doctor通过。main及远端部署不变。[证据](../reports/2026-11-03-conversation-typography.md)。

2026-11-03 19:45：PR92锁释放后继续执行补修已合入实际dev7ad2529a，真实PG单/双槽位回归通过。
补修来源8dd51d0b，受检eca9913d；独立批准的macOS CI41629449461通过3分05秒：355Python/92环境跳过、216App、类型/文档通过。
本机100项真实PG/线程、类型与独立审查通过；页面复验通过，实际dev规范重建ready，同镜像cad0d7ea，10项入口检查/doctor通过。无剩余CI授权。
[补修证据](../reports/2026-11-03-capacity-wake-followup.md)。main、内网和cloud/demo不变。

2026-11-03 19:15：[PR91](https://github.com/uukuguy/capstone/pull/91)已合dev c3a0c472，本地与origin/dev一致，功能分支和隔离工作区已关闭。
获批[CI41624694112](https://github.com/uukuguy/capstone/actions/runs/41624694112)通过4分02秒：定向Python353通过/90环境跳过、App216通过、类型与文档通过。
本机411Python（含独立真实PG）/216App通过；最终真实排队文案、刷新、等待及运行取消通过。睡眠失败保留为历史，不算提速依据。
actual dev规范重建ready；API/worker3bc47d1a同镜像，native dc430bff，App产品b7dd440c/仓库c3a0c472；原四份产物重建后哈希不变，容量2。
main0b68c607、内网25c71f85及cloud/demo不变；全部本次CI授权已使用。[验收回执](../reports/2026-11-03-execution-capacity.md)。

2026-11-03 18:57：执行可靠性与跨会话容量候选b7dd440c已在隔离分支feat/execution-capacity-20261103实现。
本机411项Python通过/32平台跳过、216项App及类型通过；真实双会话并行、继续读取CSV哈希和未领取任务立即取消通过。
最终排队文案浏览器复验因Mac睡眠及辅助功能阻塞未完成；保留失败记录，不称整体验收通过或业务提速。
local-dev临时候选b7dd440c（API/worker421ce00d，native dc430bff，容量2）；dev仍f7d40163，main和内网来源不变。
未推送、无PR、无CI；[实施与验收边界](../reports/2026-11-03-execution-capacity.md)。

2026-11-03 12:45：[PR90](https://github.com/uukuguy/capstone/pull/90)已合入dev f7d40163，实际checkout与origin/dev一致；已关闭合并分支。
获批macOS定向[CI41579803266](https://github.com/uukuguy/capstone/actions/runs/41579803266)通过212项/3跳过（测试13.06s，任务33s）。
修复来源01732906及d599331f，文档收口6d44b123均已包含；main0b68c607及全部部署保持原来源，研发服务器保持断开。
最终HEAD控制快照在实际dev生成并检查；不为嵌入快照自身哈希重复提交或启动CI。

2026-11-03 12:38：本地候选`milestone/offline-selection-mode-20261103`（01732906）修复4项离线安装器测试误报。
d599331f按真实文件状态校验普通文件、0600及所有者，避免macOS的ls权限后缀@；生产安装逻辑不变。
51项离线测试通过8.52s；01732906补充既有定向门禁覆盖，隔离环境212通过/3跳过9.67s，工作流契约21通过。
尚未推送、未创建PR、未启动CI；dev仍ef6effcb、main0b68c607，部署不变，研发服务器保持断开。

用户随后明确确认研发服务器当前断开；停止远端探测。保留25c71f85已部署及验收通过的历史状态，当前离线不视为产品回归。

2026-11-03 12:27：PR89已合dev ef6effcb，获批macOS定向CI41578091873通过27s；实际dev与origin/dev一致，main与origin/main均0b68c607。
内网25c71f85此前两轮任务/产物/刷新验收通过并已标记；12:26最终复查SSH与HTTP均超时，当前主机及服务健康无法重新确认，不将旧验收当作实时可达证明。
本次CI授权均已使用，无新CI运行；云端/demo未变。最终HEAD控制快照在实际dev工作区更新，不制造自引用提交循环。

内网验收标签`intranet-20261103-1206-25c71f85`已推送到精确运行源25c71f85；原里程碑标签771259a7保持。

2026-11-03 12:03：[内网部署验收](../reports/2026-11-03-intranet-release.md)。PR88已合main0b68c607；用户明确批准本次双平台定向门禁例外，CI41574376803的macOS24s/Linux33s通过。PR87因源码已包含而关闭为merged。
内网实际运行源25c71f85已合main，运行目录与受检头一致；API/worker ba233b82、native单层5abc0e56、Appa0b7d4f9均healthy，管理开关均0。
真实两轮24.3s/43.2s、6次模型响应，CSV下载28B与SHA及浏览器刷新通过；保留一次file命令缺失的恢复记录。旧数据/镜像/备份保留；full release未通过，4项旧离线安装器测试仍未解决。
dev回流与控制记录集成进行中，使用已获批的macOS定向CI。云端与demo保持原来源。

2026-11-03 11:41：第四轮完整CI41570458423的macOS通过App1502等检查后，在旧dsv4默认模型断言失败；剩余Linux已请求取消。
a8685cbf改为读取已注册内网默认模型，并为既有milestone定向门禁增加主机运行契约；隔离环境161通过/3跳过，未启动新CI。
完整重建目标另有4项离线安装器测试失败，与现有main相同源码，根因未确认，记录在KNOWN-ISSUES；此前“分段发布完成”不得当作完整发布通过。
用户已获告知并收到定向main门禁例外选择，尚待明确答复；已批准的后续dev回流定向CI保留。
部署包已传入内网暂存并通过SHA256校验；native单层封装与原OCI运行配置一致，22能力离线检查通过。尚未替换运行服务，内网仍70c42dab。

2026-11-03：发布准备见[回执](../reports/2026-11-03-main-intranet-release.md)。
263bad9f后第三轮CI41566986778已取消（本机确认旧测试冻结时钟停滞）。ee625f38迁移旧测试，3c923666同步现有main的simulator保护摘要。
本机分段发布检查完成：agent3016通过/191跳过、App1502通过、Kernel663通过、E2E39通过；类型/安装包/源码安装通过，范围不累加。
规范重建ready且API/worker同镜像b0402ca2，native cd364dbf；本机运行已更新，内网仍70c42dab。
第四轮CI尚未批准；PR87仍未合并。用户已授权main合并后更新内网，管理功能保持禁用。

2026-11-03：第二次获批的发布CI41564504216在双平台类型检查失败，治理检查通过。
修正6c7722e8已在本机达到零类型错误；354项定向检查/2跳过及39项消费者检查通过（范围重叠）。
本机完整发布门禁仍运行，grid-agent997通过/3跳过，453.35秒；不能称完整发布通过。
用户已授权main合并后更新内网；SSH及sudo Docker连通，内网仍70c42dab，未变更数据或服务。
第三轮CI尚待单独批准，PR87未合并；原标签771259a7保持不变。

2026-11-03：标签 `milestone-managed-resources-20261103-771259a7` 已推送，固定源码771259a7。
[main PR87](https://github.com/uukuguy/capstone/pull/87)待合并。
用户批准的双平台完整发布CI [41563425683](https://github.com/uukuguy/capstone/actions/runs/41563425683)
在治理检查失败：旧测试误取里程碑job的脚本和矩阵，PR分支过滤断言不匹配。
修正9a3f75db已通过129项本地定向检查，尚未推送或再次启动CI。main和全部部署保持原来源。
控制图已重新生成；现有Vivaldi控制标签切换遭AX错误，未完成本轮视觉验收。

2026-11-03 `216ce916`：内网部署暂时禁用 Skills/MCP 管理。配置开关同时约束设置入口及执行器；已有资源使用权限保持。本机管理保持开放。26项后端检查通过/5跳过，50项App及类型检查通过；仅源码，未重建/部署，未启动CI。

2026-11-03 Skills/MCP安装链路6b28807a已进入本机：[验证报告](../reports/2026-11-03-managed-resource-installation.md)。
460项后端消费者检查、51项App及类型检查通过；最后契约补充后170项资源及6项SDK检查通过（不叠加）。
实际Python/npm依赖、凭据轮换/撤销、离线预装包恢复及管理员导出通过；最终模型入口7.2秒完成。现有Vivaldi管理页可见。无CI/远端部署。

2026-11-02 执行链完整性修复已在本机验证：[排查与验收](../reports/2026-11-02-multiturn-execution-integrity.md)。
容量契约4d57c083、多轮资源身份与诊断3cc6a263起的修复、共用异常清理c438fca6及镜像修正8293a4d4已进入本机。
462项定向检查通过、33项环境跳过；镜像/helper检查10项通过。真实模型四轮完成文件生成、历史引用读取、失败工具处理和继续读取。
API快照恢复通过，浏览器刷新未做视觉验收。无CI、远端推送或内网部署；内网来源仍70c42dab，研发服务器离线。
定向Docker缓存清理释放约11.6GB，持久卷及运行环境保留。


2026-11-02 [内网迎峰度夏链路审计](../reports/2026-11-02-intranet-summer-chain-audit.md)：两次均63次LLM，Qwen输出80109token、dsv4输出31457token；未发生上下文压缩。
70c42dab修复前导空行导致目的说明丢失，并修复报告CLI执行权限；44项App、44项Python检查及类型通过。
本机规范重建与内网更新通过，非特权UID生成HTML/PPT、新Qwen任务目的说明持久保存通过。
网关气象错误与长窗超时已有协查参数；通用取数预检、观察复用、产物构建前置检查尚待实施。无CI。

2026-11-02 前端939a4d74恢复制品到达后再展开右栏，23项执行回归与类型通过。
内网App已更新且ready；后端/执行器保持601b5909。无CI，未做浏览器视觉验收。

2026-11-02 内网默认模型配置更新为 `Qwen3.8-Flash-Next`（192.168.72.69:8013/v1）。
服务 models 接口确认262144上下文；28项定向检查通过、1项跳过，local/intranet Compose默认值核对通过。
API/worker/executor统一使用intranet preset；601b5909已部署内网，四个应用服务healthy，真实CSV任务24.8秒/一次工具/零错误及下载哈希通过。
API/worker同镜像1a04d3fb；本机规范重建同镜像9d1aac23通过，已完成定向缓存清理。浏览器不可连接，未做视觉验收。

## 2026-11-02 development milestone closeout

The user selected current dev as the milestone, including the resource-management
foundation. Intranet deployment remains `7ea289f2`; this milestone does not claim
that newer dev is deployed. Resource permissions, version store, MCP transport and
installation lifecycle pass 81 focused tests. Runtime/API/UI installation integration
remains pending. User approved lightweight merge CI on 2026-11-02. The explicit milestone/ PR route uses focused checks bounded to six minutes
per platform. Ordinary verification routing remains intact. Push events no longer
start duplicate checks after an approved PR merge.
Dev PR [84](https://github.com/uukuguy/capstone/pull/84) merged as `a0ab3d10`.
Main PR [85](https://github.com/uukuguy/capstone/pull/85) merged as `d4b59a0f`.
Focused CI [41396861782](https://github.com/uukuguy/capstone/actions/runs/41396861782)
passed: macOS16s, Linux20s,81 tests each. The first main attempt failed only historical
CSV/EOF formatting; the CSV export bytes are preserved by a scoped attributes rule.
Annotated tag `milestone-intranet-20261102-d4b59a0f` points to exact main merge source.
Local dev includes the accepted main tree; final formatting/control return is local,
not a remote dev merge claim. No further CI was started.

2026-11-02 已确认[Skills/MCP 持久安装设计](../superpowers/specs/2026-11-02-managed-resource-installation-design.md)：
安装默认持久保存，本机资源管理权限显式放开，内网部署默认收紧。预安装清单已获确认。
[实施计划](../superpowers/plans/2026-11-02-managed-resource-installation.md)从统一权限接口开始；尚未接通安装功能，部署不变。

`43c31e3a`：切换指令制品或全部制品时，默认展示范围内最新的主要制品。
按保存时间选择，不取目录首项；手动选中的版本不因刷新被替换。53项定向检查及类型检查通过。
`6470c554`：正式回答工具栏恢复复制优先，133项组件检查通过。无CI及远程部署。

指令制品导航 `2ca06418`：用户指令与正式回答工具栏提供同一编号入口，右栏按指令筛选并可切回全部。
执行开始自动打开该指令制品一次，后续保留用户手动选择。编号来自完整持久化指令顺序。
定向组件、会话恢复与执行联动检查、类型检查通过；浏览器验证双入口、筛选及全部切换。
本机规范重建ready，API/worker同镜像9cf4677d；无CI、历史业务重放或远程部署。

2026-11-01 产物版本展示 `aa1cd3e8`：回答下同一任务、同一路径的文件只展示最新版，旧版折叠保留。
不按文件名猜测，不合并不同任务或路径。150项定向检查与类型检查通过；浏览器验证一张主要输出、四个历史版本。
追加 `5830be18`：每个版本显示真实保存时间，精确到秒；回答卡片与右栏一致。
162项App、13项API检查通过（1项跳过），类型及浏览器展示通过。研发服务器断开，本轮仅本机更新，无CI。

2026-11-01 PDF预览修正 `2800da79`：浏览器PDF阅读器不再被iframe沙箱阻断，通用二进制PDF按后缀识别。
仅接受已校验Blob；HTML继续隔离。17项定向检查、类型检查与13页PDF实际组件预览通过。
研发服务器断开，本轮仅本机更新，不做远程部署，不启动CI。

2026-11-01 共享呈现修正 `7ea289f2` 已用于本机和内网：PPT主题、服务端时钟计时、
进度登记诊断、LLM目的补充显示和明确的正文边界。167项App、45项agent、25项PPT检查通过。
内网短任务5.9秒、1次LLM、0工具，中文正文及浏览器展示通过。无CI，无历史业务重放。
旧协议无正文标记时仍保留原文；此次短任务未证明模型始终遵循正文标记。
图表业务完整性仍需可比数据，不以配色或短任务验收替代。[部署记录](../reports/2026-11-01-intranet-deployment.md)。

2026-11-01 统一轻量链修正2b347fc6：直调与组合共享任务内成功观察，批量预检、
结构化结果读取、带来源清单的类型校验CSV和模型网络故障诊断形成公共链路。
73项Node与94项Python/worker定向检查通过；规范重建ready及同镜像通过。
真实短任务26.0秒、7次LLM、8次工具、零错误；直调与组合复用及刷新通过，CSV与来源清单哈希通过。
前次授权“迎峰度夏”重跑589.5秒因网络故障终止，162次序列调用中37次为相同请求的额外调用；
该业务任务未验收，本轮不自动再重跑。无CI、推送、PR或其他环境变更。
[统一实现与验证](../reports/2026-11-01-unified-observation-pipeline.md)。以下为历史记录。

2026-11-01 本机构建0db2803a：工具搜索暴露激活状态并减少无效搜索；
统一普通调用和组合调用的观察引用解析及结构化根路径，保留任务归属和文件完整性检查。
空会话21.9秒完成，首次LLM等待1.017秒，4次LLM、4次工具、0工具错误；
发现及轻量检查各一次，无搜索/加载/重复取数，JSON产物下载哈希核验通过。
ready及API/worker同镜像f56538f8b2f355038bdaeb1f8e7714fd6e3b82a178aa9daf4ba6fd0da0028713，清理164236-92101完成。
网关发布时间已更新为16:34:18.989104；概念选择器说明及错误恢复信息协查已整理。
下一步是完整“迎峰度夏”业务验收，尚未重跑。无CI、推送或其他部署变更。以下为历史记录。

2026-11-01 本机构建3e9c8c8e：批量冻结契约预检、完整恢复引用清单和有界结构读取已部署；
修正网关发布信息改变执行器身份、模型窗口改写任务通道容量两处启动阻塞，补充SDK安全错误定位。
真实元数据任务40.7秒完成，首次LLM等待0.999秒，7次LLM、11次工具、0工具错误；
第二次组合调用仅复用引用，网关调用0次，JSON产物下载哈希核验通过。
ready200及API/worker镜像6695620c1d567f43379dc2f09db7263a162175b85877cb6c9a4a4be15f039c48一致，清理155253-99654完成。
仍有3次工具搜索及批量前发现步骤可减少；不据此声称业务任务次数已优化。无CI、推送或历史业务重放。以下为历史记录。

2026-11-01 本地构建67650a8e：观察结果读取与保存共用字段定位诊断，保留原引用恢复；
模型上下文窗口按应用配置选择，修正启动入口的包身份兼容。38项Node、78项配置/执行器、
1项启动入口定向检查通过。ready200，API/worker同镜像871526f12cfec5fda325e069dc72e0151d4b2f85d37200a4c47f0e4eb89dc290。
定向清理143442-66711完成。无CI、推送或历史业务重放；批量预检与完整恢复清单待完善。

2026-11-01 当前本地构建df138a2d：轻量链执行记录已展示上下文压缩，按时间插入，
显示实时/最终耗时和结束状态，不增加LLM次数。49项App定向检查、类型检查通过；
已有浏览器标签页的合成记录展示通过，无模型或业务调用。规范重建ready200，
API/worker同镜像acc0df49b5b60b9e81702ace1c9358ee2ab06600f27a7cffea3cde3ae0750438，
定向清理133042-43157完成。无CI、历史重放或推送。以下为历史记录。

2026-11-01 当前本地来源356b0e64：Pi压缩生命周期已传到应用公开执行记录，
不计为业务LLM调用；保存的发现结果可按引用有界读取和分页，减少重复查询。
35项Node及4项Python定向检查通过；规范重建ready200，API/worker同镜像
eb6819fbcb9b57b35be2577a788e345bfa94cf655765503205bbd0b955a9edc6。
运行容器引用分页及压缩事件投影验证通过，未调用业务网关。无CI、历史重放或推送。
完整新业务任务的调用次数改善尚未验证；历史16.1秒空档仍不能确认为压缩。
网关最近核验发布时间2026-11-01T10:43:16.267212+08:00。以下为历史记录。

2026-11-01 收尾核对：后端来源 2e40b605，App 来源 1425e245；子错误摘要及产物版本时间已生效。API/worker 镜像 41ebca43e1cc81335e01651df11d62047eaed2f405855c3c964fe5610ef2cdb4，ready 通过。网关发布时间已核验为 2026-10-31T21:46:14.480376+08:00。43 项诊断专项及类型通过，原标签页产物时间可见。无 CI、业务重放或推送。以下为此前验证边界。

当前本地边界bec075c3：历史产物只传不可变引用，选中后按需读取；首次LLM等待从约25秒降至1.273秒。自然展开及结束折叠恢复，底部生命周期入口移除，纠正诊断补齐。本地专项、ready及同镜像通过，无CI/推送/云端或demo变更。[实施与证据](../reports/2026-10-31-latest-session-tool-errors.md)。

前次本地App修正ad9078ef：发送不再滚到留白底部；恢复布局时限制留白并纠正空白位置；保留原生路由归组，显示已有目的，bash标题不展示脚本，移除重复“未关联”。214项定向测试及类型通过；现有标签页发送/结束及右栏全屏恢复可见验证通过。后端镜像不变，无CI/推送。短任务attempt_be53b13782000bbd总25.7秒、LLM1.4秒，启动等待另记待查。

本地 App 后续修正2e44b89a：发送与执行中滚动不变；结束折叠，仅在指令不完整可见时定位；token统计同行。151项定向测试、类型检查通过；未做浏览器验收、CI或推送。ThinkingProcess旧集成断言13项仍待按窗内展示契约更新。

前次有效边界（2026-10-31）：后端6de15939、App4c7e56bf补齐动态工具容量、返回动作保真、结构化诊断、
公开LLM目的、操作标题、耗时标红、首轮Thinking归位及结束折叠/定位指令。专项及类型通过；本地ready与同镜像通过，真实2.3秒无工具短任务收尾通过。
未推送、未创建PR、未启动CI；三个其他部署不变。[逐条诊断与实施记录](../reports/2026-10-31-latest-session-tool-errors.md)。

前次已验证边界（2026-10-31）：本地产品d3c69284实现会话实例绑定、首指令原子锁定、左栏与执行取源一致；
联调A与研发B真实浏览器隔离验证、CSV5行下载哈希通过。实际记录HEAD由控制图动态解析，origin/dev仍为196e865a；
本地提交未推送、未创建PR、未启动CI，三个其他部署不变。新实例及工具名均来自当次发布，不固化为执行规则。
[本次验证及已修复失败](../reports/2026-10-31-session-gateway-binding.md)。以下旧“当前”记录保留为历史边界。

当前启动修正（2026-10-31）：用户在可见52.7秒CSV任务后指出首轮偏离：4次search后到第5次模型响应才discover。
已完成候选 `fix/gateway-entry-startup` / `565802f9`，从实际dev `c282dc8f` 分出；
首轮直接激活任务已准入的网关入口，业务工具仍按需加载，不扩大任务授权。
159项Python通过/32跳过、14项JS、真实SDK及类型检查通过，独立复核清楚。
尚未push、创建PR、合入或部署；当前活跃工作是此启动修正，通用执行回合优化另列非阻塞缺口。
运行仍为local-dev产品d9e24798/仓库61ec56c6/镜像989226e8，其余三环境不变。
可见任务thr_92098ce0f8f797425bca的beijing_substations_5.csv预览与下载5行通过；
该结果不代表启动效率接受。后续真实试验仍从已打开可见Capstone标签页提交。
以下PR82与PR81记录保留为既有合入及验证边界。

最终文档合入（2026-10-31）：[PR82](https://github.com/uukuguy/capstone/pull/82)已合入
`c282dc8f`，实际根dev及origin/dev一致；文档CI41147685192通过2分42秒。
PR81产品集成61ec56c6、本地产品d9e24798及镜像989226e8不变；其他三个环境来源不变。
旧九份根文档快照保存在stash adeb326b26ecf26cba82dd665ac1d81e2b5590b7；已接受材料已集成。
本次VERSION/INDEX/HTML仅为实际HEAD最终快照，保留未提交收据，避免自哈希提交循环。
产品来源分支已关闭；docs/gateway-dynamic-closeout本地及远端分支已关闭，工作树已detach至origin/dev c282dc8f。
可见Vivaldi任务thr_92098ce0f8f797425bca已在用户标签页执行完成52.7秒，27工具调用、24次模型响应累计48.2秒；
beijing_substations_5.csv预览及下载可见，主协调者保留下载和截图收据。性能缺口仍保留，本次不重跑业务。
以下PR81记录为产品与限定验证边界，不作为当前HEAD声明。

当前合入边界（2026-10-31）：[PR81](https://github.com/uukuguy/capstone/pull/81)
已合入 `61ec56c6`；当前HEAD已随PR82推进c282dc8f。最终受检来源 `40c4c2e4`，
精简专项CI `41145432600` 通过3分33秒；前轮 `d9e24798` 来源CI `41144188892` 通过4分2秒。
最终精简CI中Python627通过/35跳过（86.63秒）、App41及JS35通过；治理229通过/2跳过（4.84秒）。
早期候选54.29秒的
Python778通过/41跳过、App41及JS35记录保留为较宽检查，不混同最终精简门禁。
实现020760be、消费者ec778a2b及后续回执修正均已合入；独立复核无Important。
根dev规范 `make capstone-local-rebuild` 已完成exit0，ready200；API、worker、PyPSA及native角色健康，
同镜像989226e8c78d9c38111a722c22275f94feef6a8e9a754bba6537f10527f30e11；generalPi独立镜像健康。
local-dev仓库来源61ec56c6，App有效产品来源d9e24798244ca919dfb50cf09f2e926d5d4edf1e，dirty=false。
定向清理exit0，收据.capstone-agent/cache-maintenance-20261031-074504-52484.log，
重建日志/tmp/capstone-gateway-dynamic-rebuild.log。真实目录任务thr_e7821b65e9b793665f98 /
attempt_fbabd51e4c871ebb已完成62.29秒，CSV5行、全部下载工件SHA匹配及刷新恢复通过。
视图任务thr_807ed824f046e4e03a5e / attempt_580c4d414aa92e8d完成81.51秒；下载工件SHA及刷新快照恢复通过。
已捕获1个宿主回执验证的来源描述符，受保护App /electrical/open固定revision恢复同一ready视图，
/electrical/read返回189/189。以上为本地协议及真实任务接受，不等于人工浏览器渲染接受。
证据runs/gateway-dynamic-product-20261031/view-summary.json、app-view-restored.json、app-view-read.json。
性能未接受：目录62.29秒中20次模型响应53.27秒、网关总计1.19秒、搜索4/加载3/bash8；
通用执行回合削减作为独立非阻塞缺口，不再重跑本轮业务。后续轻量业务试验须在已打开可见Capstone标签页提交。
[合入及本地接受报告](../reports/2026-10-31-gateway-dynamic-bindings.md)。其他三个环境来源未变。
功能分支 `refactor/gateway-dynamic-bindings` 已验证合入，本地及远端分支已关闭；工作树转docs/gateway-dynamic-closeout保留。以下记录为历史。

里程碑标签：`milestone-conversation-controls-20261031-06117a6e`已创建并推送，
指向06117a6e；注释记录专项CI与本地真实验收，仅标记已提交源码，不包含未提交控制快照，非云端/demo发布标签。

最终收口（2026-10-31）：PR80文档专项41132036282通过2分3秒，合并06117a6e。
实际根dev与origin/dev一致06117a6e；本轮代码与文档分支已合入，待清理合并分支引用。
产品修复和真实验收保持PR79记录；无云端、demo或main发布。

2026-10-31 会话小项修复：`fix/conversation-small-items-20261031` 的 `8b2bd3b9`
补齐提交期指令与Thinking归属、页面ESC停止、版本冲突反馈与同步、JSON错误摘要。
172项专项、App1419项及构建通过；删除浮窗由用户确认手工验收通过。
补修d89248e0停止后的终态提示，22项适配器复测及类型通过。
规范本地重建及定向清理通过（镜像701ab042）；真实ESC取消、同会话续发和刷新恢复通过。
最终提示修复规范重建、ready、API/worker同镜像160e55be及定向清理通过。
PR79使用App专项macOS门禁41130366065，通过4分1秒；合并25da0ae7。
实际根dev已快进25da0ae7，云端/demo/main未变。
[专项报告](../reports/2026-10-31-conversation-small-items.md)。

当前集成边界（2026-10-31）：PR77功能已合入f8ba44bd；PR78的AGENTS规则与gateway-controls专项路由已合入c01a81f2，实际根工作树已切回dev并与远端一致。PR78治理专项CI41122209605通过2分17秒；此前PR77宽门禁41113507626通过14分44秒，不再作为网关管理改动的默认范围。未进行云端或demo发布。
全局网关支持详情先查看、显式切换、受保护持久化及启动恢复；健康检测3秒、完整准入5秒。置顶跨标签页恢复、清理保护和动态反馈、归档悬浮删除与贴近触发点的确认浮窗已实现。
本地App1409项及构建、后端227项（32跳过）、doctor与类型检查通过；最后删除保护修复46项通过并经独立复核。原置顶和清理查找动态提示已在现有Vivaldi标签页核对，删除浮窗视觉验收保留。
当前local-dev已从候选f6b4e120规范重建，API/worker同镜像39911ad3faa809c645dceecd4d295d096ef1b1a06c986ba7d1f706e3e260a625；App产品字节同3a6c638e、由Vite提供。ready与项目定向清理通过，本地联调18001选择保持。不是云发布，也不是完整研究任务质量接受。
下述边界为历史记录；后续结构表与当前Git来源共同提供控制事实。

最新边界（2026-10-30）：实际dev bb2cd895。PR71合并3d65914d、PR72合并809046ce，PR73完成执行链修复并按必需门禁合入。
默认轻量直连，池只留显式实验。e164951b新增网络静默预算、主链SDK重试状态传递、单会话过期回收与异步入口隔离。
完整后端2634通过；最新定向复测64.39秒明确not_run，未猜测原SQL。内网模型和真实PG锁竞争验收尚未完成，研究报告质量未接受。
“企业数据研究分析”模式讨论已记录，尚未实现；当前先验证重构网关与通用执行链。
本地镜像c6913a6e已验证，其他部署未变。详见[链路报告](../reports/2026-10-30-execution-chain-repair.md)。
下述早期边界保留历史用途，后续表格为当前控制事实。

当前边界（2026-10-30）：用户批准轻量链简化与整体合入dev。功能分支HEADdc5ecd9e，实际dev仍f1e6e9fd，PR71新macOS门禁40942245365待完成。
ad03a4b2默认直接模型调用，LLM请求池与独立分析池仅在服务端显式实验开启；工具并行、计时和制品即时发布保留。
Vivaldi新会话thr_93d00e7f6c66c6cbeb45首轮32.427秒/12LLM/20工具/0池事件，CSV自动展示与下载通过；不宣称提速。
续轮发现running到completed被误判为文件身份变化，00049515修复，59通过28跳过；真实续轮8.642秒/3LLM/2本地工具/0网关/0池事件，CSV三列投影与刷新恢复通过。
cf52cb4f记录“企业数据研究分析”设计：问题导航、多轮引导、过程产物保留、用户明确接受具体结果版本；模式尚未实现。
最终b0c4602c使用完整冻结回执精确定位历史文件；真实续轮7.319秒/3LLM/2工具/0池，两列八行内容匹配。030c1bf4修复离线模型配置隔离及阅读位置恢复；后端2627、App1382、客户端15项通过。
local-dev已验证后端b0c4602c、镜像066f2a5ea76a3f7eb3b414bd24dca877b23abe01db773d31aee307d276df8065；规范重建、API/worker同镜像与定向清理通过。
完整迎峰度夏512秒对比480秒，性能接受仍失败；不得把并行机制通过当作性能收益。
以下为历史边界。其他部署未变；合并、实际dev入口与最终控制图验证仍待完成。

当前研发边界（2026-10-28）：PR71 汇总统一企业会话、省级电气图交互和共享工具组合，
来源分支 feat/provincial-electrical-view，实际HEAD 6b488fb4，尚未合入dev。
实际dev仍为f1e6e9fd；本地可用功能不等于已合入或云发布。当前重点是PR71必需
macOS CI40577837096、实际dev入口切换和控制图同步。首轮CI40572210058在2分37秒
发现harness类型收窄问题，e2abb75b修正，文件Pyright零错误、43相关测试通过。

共享工具组合已通过60项Node和133项受影响Python检查；独立复审的重要问题已修正。
Vivaldi两次北京一周取数/HTML、DR资料准备→报告及后续语义包复用均已完成；DR报告
节点和后续普通指令均无重复网关调用。整题明显提速尚未验证，模型决策及脚本修正
仍占主要时间，不能用组合能力通过替代性能接受。
[实测报告](../reports/2026-10-28-tool-composition-validation.md)。

local-dev后端运行来源184a519e、镜像921826ad1faa7cf7e1dac1866111bea86b04c0ea7a94ee91b69d7107fc305863；
API/worker一致且ready，定向缓存清理已完成。App当前由保留功能工作树Vite提供，
有效内容e2abb75b、仓库6b488fb4，待PR合入后切回ROOT dev并规范重建。
local-demo、cloud-dev、cloud-demo、main均保持原来源，未执行发布门禁。
旧ROOT未提交控制快照已完整保存在runs/control-recovery-20261028-before-pr71，
包含五文件、SHA256清单和原始补丁；本次只推进新的控制事实，不删除业务数据。

## 2026-10-27 已完成边界（历史）

当前最终快照（2026-10-27）：[PR70](https://github.com/uukuguy/capstone/pull/70)已合入
f1e6e9fda332d324c4f6778a5325ee56c513f0cf，文档CI40416427472通过1分35秒。
实际ROOT dev及保留功能工作树均已快进f1；远端功能/文档分支已关闭，工作树恢复引用保留。
产品集成基线仍是[PR69](https://github.com/uukuguy/capstone/pull/69)的
bcd1a5ad1d51b8ade53a305a5498ca6d557a2c7b，不再将其称为当前HEAD。
本次VERSION/INDEX/HTML仅作最终合并身份实时快照，保留未提交并由checkpoint记录，
避免快照自哈希提交循环；规范内容已由PR70集成，不再另开提交或PR。
受检来源519bf75f的必需CI40409319046通过，耗时27分16秒。功能分支
feat/gateway-electrical-views按已合入来源关闭开发，工作树与恢复引用保留。
当前后端运行来源ed0c5ff2、固定业务验收来源214c2e23分别保留；不把合并当作新业务或云发布验收。
实际dev App入口已核对：功能工作树Vite PID54072已停止，根工作树make capstone-app-dev
启动PID92924、端口5173，lsof确认cwd为ROOT/packages/capstone-app；入口核对时checkout为bcd1a5ad，当前已快进f1。
APIready200；现有Vivaldi线程刷新后CSV下载与全部成果恢复。local-dev有效内容来源仍ed0c5ff2，
localBuildIdentity排除文档/测试改动，因此不将仓库HEAD当作运行内容来源。
此前 CI40396162810 类型检查失败（3分28秒），4c70736e 修复后 Pyright 0 错误、
broker 47 测试通过（0.20秒）。CI40398582352 缺 model.artifact.import 指南，ed0c5ff2
修复指南与过时契约假设（39通过）；CI40402480242 旧 simulator 发现集合失败，
e913c450 更新 simulator/Pack 预期（59+2通过）。CI40405274111 在24分15秒后因
backpressure 测试不稳定失败；519bf75f 用 Event 和受控 deadline 替代 sleep(0.2)，
该文件46项及10轮×6例重复检查通过。完整本地 agent 2331通过/147跳过（144.92秒），
Pack 145通过（1.17秒），model-capability/local-rebuild/generic-tools 检查通过。
根dev已快进bcd1a5ad，并恢复本轮控制/验收文档；旧脏文档的范围stash恢复引用记录于
outputs/control-recovery-20261027/stash-ref.txt，继续保留。
首次 Git 直连超时后，前次 push 使用
系统已配置的 127.0.0.1:7897 代理成功，未修改全局配置。
7507ce58 动态效果准入、869c482c relay、11e91972 初始化指导及 1d953595 菜单已在 local-dev 部署。
生产不再按业务工具名称白名单准入，初始化指导独立保留；任务授权与单工具完整契约校验仍有效。
当前 ed0c5ff2 规范重建成功，API/三个 worker 同镜像
sha256:cad1795d62599748f79190968b7877f96d2e43070fe36e61ac77261056651aa6；
所有角色含 native 均健康、restart 0，定向缓存清理已完成。Vivaldi 原线程
thr_260fbf7ddde61dd0dd89 在重建后刷新，全部成果保留，未重复业务调用。
此前214c2e23镜像c470a1240dd5用于下述限定业务验收，不当作当前运行来源。
Vivaldi 新会话非图业务验证：范围目录 10 项，21 秒、3 工具/4 模型请求；北京五点
查询 54.7 秒且数值正确；同会话统计 CSV 61 秒，均值 6021.43852。
轻量成果提示及 manifest 错放 out 的问题由 60468ba0/214c2e23 修复；最后真实复测
76 秒、4 工具，CSV 显示为主要成果，统计说明作支撑，刷新后均恢复且未重新查询网关。
独立 review 无 Important/Critical，13 Python 与 7 JS 定向检查通过；耗时仍波动，不称全面性能优化。
用户当前优先完成非电网图部分；图形 v2、省级下钻与定位暂停。北京网关能力由用户报告已完成，
Capstone 对接待做；潮流导入终端集成继续延后。cloud/demo/main 不变。
此前HTML的214c来源节点与local-dev连线已在Vivaldi核对，无截断或卡片重叠。
本次在实际ROOT dev生成HTML，保留214c业务验收节点、ed0c精确运行节点，并展示bcd实际dev节点。
新图布局和来源连线的Vivaldi检查由协调者完成，待回执，不将旧图检查当作新图验收。
详见[自描述与真实工作台验证](../reviews/2026-10-27-mcp-self-discovery.md)。

此前边界（保留历史）：实际 dev 为 9d691624，PR68 已合入；受检 f9010be5 的
必需 macOS CI 40339429930 通过，耗时 12 分 31 秒。根工作树已快进，原脏文档经
stash 159959f08cec3753d6e5f2f47f75419073a1906c 保留并恢复，恢复引用未删除。
活跃分支 feat/gateway-electrical-views 修复 HEAD 3c7ace95，broker 修复 e0cc9552。
用户要求的新 MCP 自描述真实验证已记录于 407184fe：54 工具详细 schemas 全部匹配，
耗时 2.398 秒；fresh enterprise 20 次调用成功并明确证据边界；fresh grid 19 次调用含
40 秒 inspect 超时，模型 view 仍 preparing，替代目录路径取得 8 busbars/2 trafos/14 lines。
此为独立 MCP 上下文验证，不是 Capstone Provider、已部署执行器或工作台完整接受。
小问题延后，仅建议协调长操作的有界响应与可诊断续接，不把超时直接认定为网关缺陷。
Capstone 静态列表仍挡 8 工具（含 discover_gateway、describe_gateway_contract），
initialize instructions 仍被丢弃；这是客户端接入缺口，不再写成等待网关发布自描述。
新源码 d3a8f1a6 菜单、8fd7e93f Authority、c45af505 broker、1d953595 host 菜单未部署。
Authority 评审 3 项 Important（dtype、switch reference、demo quality binding）修复已实现，
独立 reviewer 复验通过（5.49 秒）：原 3 个案例及省略 bool column 均拒绝且不创建 context，
grant flags 精确匹配，该范围无剩余 Important；这是源码复核，不代表已部署接受或 C 完成。
定向测试：Authority 83 通过（28.30 秒），broker 47 通过（1.05 秒）。实际 East 重导入
保留 demo=true/real=false；随后 AC 不收敛，结果已保存为 8ccd295c，不记为计算成功。
详见[真实自描述验证](../reviews/2026-10-27-mcp-self-discovery.md)。
此前源码检查（不代表上述新增变更已经通过）：
源码定向验证：root 最终 171 通过（2 项代理失败以 NO_PROXY 复查通过，1.94 秒）；
agent 221 通过（23 秒）、JS 8 通过（0.3 秒）；另 MCP/electrical provider 55 通过（3.97 秒）。
历史 release05 发布 52 工具、7 模型；当前菜单已发现 10 模型，非新自描述验收。前次受保护华北/华东 8 streams/pages/reopen 检查通过；
不将前次镜像的证据当作新镜像接受。仅来源目录元数据构建约 440 秒，性能问题已发现，未执行求解。
local-dev 新 API/三个 worker 来源 9e01f5dc，镜像
2a8f632b154f5068b013c3de7e3d67008d04c32ff5dd53f6d4b053603122d64c；native 镜像未变。
规范重建 exit 2：native inventory 出现 generic RPC rejection，自动重启一次后已健康。
已显式启动预先创建的新镜像 API/worker；2026-10-26 23:56:58 ready 200，API/三个
worker 同镜像且健康，native 健康、重启 1 次；不得记为规范 exit 0。
首个 838 来源、5be 前缀镜像构建此前通过。新真实 B 验证及最终 UI 回执待完成；
C 因 Authority 导入接口尚未贯通而未完成。第二次构建定向清理 exit 0，回执
outputs/electrical-integration-20261026/gateway-self-description/cleanup-receipt.json。
HTML 按 3c7ace95 边界生成一次；运行仍为 9e01f5dc，新修复未部署。cloud/demo/main/PR 状态不变。

此前边界：dev 为 32d72c28，PR67 于 13:18:09Z 正常合入。
受检来源 de648f58 的必需 macOS CI 40327531795 通过。此前 CI 40322509147
有 1 项 continuation fixture 失败（2183 通过、147 跳过），40325864702 有 no-progress
失败；间歇失败根因尚未确认，保留诊断，不声称已修复。ce185 到 32d72c28 产品差异为空。
已合入分支 feat/purpose-electrical-diagrams 最终受检 HEAD f9010be5，源自 9843692c；
0f5c4f6b 范围发现、9370ae9e 电气投影/布局、429d3a35 工作台接线及 e337c6d8 绕线修正。
0a5ab4d6 同步 dev，d988033b 对齐网关响应，6db7e673 修正视图范围标题，后续 f9010be5 修正逃逸通道。
Vivaldi 前次已显示真实 57 节点/56 连接站点；新网关连接后的真实接受另行验证。
此前未发布的网关工具现已发布；Capstone 接入与 C 完成状态仍分别记录。
候选链271d752c（账本回放）、2b67b2e3（统一入口与过程）、6f61185f（轻量循环与
按需Deep Research）、1321831d（类型守卫）的Git祖先关系已核对。

历史运行记录（已由新候选替换，不代表当前 readiness）：后端构建来源 429d3a35，
产品字节与 ce185a14 完全一致；API/三个 worker 镜像
03c1721293d1919ee43159cc159230373f815d091f16381b183e45e4cd11db5f，
native镜像1b8533cf1b060fdda697f18b88a848803cc5fec787dd5d2e7537bfcabf0a7774。
规范重建因 native 资源冷启动超过 120 秒健康窗口而 exit 1，约 3 分钟后 native 自行健康。
显式启动已创建的 API/worker 容器后，五角色健康、ready 200、API/worker 镜像一致性通过。
定向缓存清理成功，回执 .worktrees/electrical-diagrams/.capstone-agent/cache-maintenance-electrical-20261026.log。
此为超时后的恢复，不记为规范命令 exit 0。App 5173 当前服务电气图工作树；
根 dev 32d72c28/PID 22505 主入口核对保留为前次证据。cloud/demo 不变。
真实inventory attempt36e273a93479fde7耗时12.542486秒，对照91.583562秒，
1次网关调用覆盖7个scope，无任务图或子任务。真实Deep Research升级已完成限定验证。
cloud-dev、cloud-demo、local-demo及main不变。当前图重新生成，布局、来源连线与交叉的
浏览器检查单独记录；源码验证与运行接受不混同。

本轮后续验证：

用户已接受通用、按用途分层的电网模型：overview、electrical、powerflow、
optimization。该划分是能力与数据契约设计，不是华北特例，也不是当前已实现声明。
data-gateway拥有自身模型及能力实现；Capstone提供交接契约、应用选择与受控展示。
交接契约见[按用途分层模型交接](../superpowers/specs/2026-10-26-purpose-grid-model-gateway-handoff.md)。
该设计与PR67轻量循环的实现、CI和部署分开记录。

本轮后续证据：a73f9470记录交付契约，20ae9445在Deep Research准入后收窄工具菜单，
21项定向SDK检查通过；1321831d类型守卫的Pyright零错误。PR67 最终必需 CI 40327531795 已通过。
真实延迟升级Attempt4f3af7f303878605、Thread034c8790449839d745ee耗时98.652914秒：
一次网关调用后进入3项任务，复用已接纳来源，无重复查询；保存4538字节
b808554812adaebf-grid_model_scope_notes.md，Vivaldi已查看任务过程与报告。
下载文件4538字节，SHA256为9dfcfa8c2c79891084a8b78bdba96e104907d28a22644b4e639c3f4006f924fc。
交付状态为limited：一个节点的观察关联未准入，保留为未验证文本，没有整体重做。
98.652914秒只验证本次升级和来源复用，不代表完整分析接受。
这只覆盖本次升级实例，不代表所有任务或整体发布接受。20ae9445规范重建已完成。
ce185a14补充按角色限制工具交接：仅isolatedTaskExecution组织者收窄菜单，
任务执行器继续允许普通工具，22项SDK检查通过；ce185 最终重建 ready，PR67 必需 CI 已通过并合入 dev。
e320142d仅补worker发布测试，15项通过。停止/新指令实测通过：0e6afeba工具执行已取消，
后续cbef9eff只回答5，没有继续旧任务。CI 选择器已按实际改动范围执行门禁；最终门禁通过，此前间歇失败仍保留诊断。
详见[自适应循环验证](../reviews/2026-10-26-adaptive-agent-loop.md)。
此前6f61185f/API98482c8e0ac449c132cc20acdaa5a85a115af37fc30b66814923cf76f3eaa660
保留为inventory验证来源。下列旧边界保留为历史记录。

此前已集成边界（保留原验证与恢复记录）：

华北补正：真实源元件视图52,625节点/48,319连接已在Vivaldi完整载入，按来源站点
分区并能定位母线、变压器及直接关联。一次华北潮流模型构建在质量检查失败，
记录状态、参数、工况及映射/边界构建缺口，无可求解模型或数值结果。
原生会话退出最后模型已验证；949fa4cc失败原因已修复，同Thread后续9435fc0c完成
华北业务核对并保存五份文件，7f352f9e打开57节点/56连接元件图，刷新恢复通过。

代码里程碑：PR64已合入78f81e66，受检HEAD44e8eca2、产品内容16aa9b82。
当前dev HEAD为2c957c1c：PR65控制记录已合入，文档macOS40234933418通过143秒。
最终实际HEAD快照保留为生成更新，避免为快照自身哈希循环提交；产品代码与部署不变。
macOS40232655933通过7分31秒，定向消费者步骤5分24秒；无完整发布或无关求解器套件。
12万节点/23.93万边硬件WebGL验证、华北三级源视图和真实源问题通过；同Thread无关
指令3.93秒直接回答且未续跑电网任务。Esc不再隐藏左栏，Vivaldi同一标签页已核对。
后续工作台可见检查只复用当前Vivaldi页面。详见[验证记录](../reviews/2026-10-26-grid-scale-source.md)。

实际根工作树已快进2c957c1c，主App5173内容16aa9b82，产品文件与受检44e8完全一致。
API/各worker同镜像e02570acd962，nativeaafdcaf484f0；源码哈希、ready、缓存清理及
主入口Vivaldi源图恢复通过。固定Thinking里程碑364aa6e9/0dcbd466保留为历史来源。
云端、demo和main不变。PR63的f46dc0e4及其文档检查属于前一控制边界。

2026-10-26：PR62已合入`364aa6e9662f99ddd69053de334d20f93f3c9165`，受检来源
80c11e10的macOS定向CI40220567507通过。Thinking流式、折叠位置、字号和计时，
实际任务组织视图，以及历史研究/本轮执行状态边界已集成。主工作树dev已快进，
主App5173现由实际主工作树提供：内容0dcbd466、仓库364aa6e9、dirty=false。
API及三个worker同镜像6c6c8b956ebf，native11c0da509403；77运行源码与2共享工具
镜像副本对0dc一致，复用已验证镜像。独立复核无重要阻断；Linux进程新任务在原
会话实际执行1步骤/10工具并返回5PID，无旧报告续跑。123秒只证明正确性，效率
及“进程”短语歧义另记，未声称所有意图理解或专业计算通过。会话不设全局业务
目标，目标只属于具体组织任务。cloud/main/demo/user-local均未更新。

接续工作已获用户授权：完整实现10W+元件电网图，连接数据网关，展示华北模型并
验证一个源数据支持的电网问题。受保护连接仅存忽略认证状态；MCP1.30.0只读连接、
华北目录与三级拓扑接口已验证，330kV区域视图总量为405站点组/1003源线路，
检查仅读取3节点/3边。展示分组不是电气等值，未通过真实潮流准备度验收。
[改造基线](../superpowers/specs/2026-10-25-grid-topology-view-requirements.md) ·
[本轮验证](../reviews/2026-10-26-streamed-thinking.md)。当前进行控制记录收口和
渲染器/API接入映射，尚未将大规模展示标为已实现。

2026-10-25 最终快照：实际ROOT dev HEAD为`77109781d7d981b9a7cc29b121fac66188e246d7`。
[PR #61](https://github.com/uukuguy/capstone/pull/61)于14:50:56 UTC合入，文档
CI40203874616通过（83秒），控制收尾完成。PR60的6f9ca536保留为固定代码集成
里程碑，不再标为当前HEAD。local-dev内容来源仍为afe173cf，App仓库位置动态为
77109781；没有新生产代码、后端重建或模型重跑。功能分支及控制分支仅作历史
已合入来源。此次只更新最终状态快照，VERSION-CONTROL.md、INDEX.md及
PROJECT-OVERVIEW.html保留未提交，适用快照自哈希循环例外，不再开提交或PR。

2026-10-25 合并后自动检查补记：dev push运行40202723488未通过旧测试
`test_pi_delegation::test_request_budget_cancels_and_deduplicates_events`：
timeout_seconds=0.08在首个事件前耗尽，断言预期1个事件。合并提交6f9ca536与已通过
PR60检查的9367fc2b树完全一致，git diff为空；PR60通过记录不变。此项作为非阻断
旧测试稳定性跟进保留，不改生产代码，不重跑宽范围套件，按用户要求复用既有
定向验证。[验证记录](../reviews/2026-10-25-unified-conversation-diagnostics.md)。

2026-10-25 已集成：[PR #60](https://github.com/uukuguy/capstone/pull/60)于14:32:29 UTC
合入`6f9ca536e35fc62632dca9a1b05093b0a947c217`，形成固定代码集成里程碑。
受检来源`9367fc2b`的macOS CI40201683198通过，总耗时8分11秒；定向检查步骤
14:21:13至14:27:27 UTC，耗时6分14秒，未运行完整专业应用套件。运行源码仍为
`afe173cf`；84项确切文件哈希再次与合并后的6f源码匹配，复用已验证镜像，不重复
重建后端或调用模型。主App5173已核对：revision为afe173cf、repositoryRevision为
验收时6f9ca536、当前77109781，内容保持不变；同Thread/Work的电网证据、当前回答、IEEE39选择及正常
Composer恢复通过。API ready200，已运行本项目缓存清理；只重启自有Vite进程。
控制元数据已由PR61收口；当前三份未提交文件仅补最终HEAD快照。
原根工作树7个脏路径已备份至忽略的
`.capstone-agent/recovery/unified-conversation-root-final-20261025`。

本次从原dev `5b142802`推进。设计 `7fc74198`、后端模型交接 `7877dfaf`、
共享过程视图 `be6b892f`、持久诊断 `9135dde5`及必要持久化屏障 `e2d8f354`
已实现；`2d5a9cce`和`40ab342e`仅补研发门禁测试。首轮镜像缺少新增诊断
模块，在替换服务前失败；`c66edd8c`修正显式COPY与导入检查。当前local-dev精确
来源为`afe173cf`，API及三个worker同镜像012d101db1fd，nativeaa1b86ffa8b7，
五角色84项源码哈希及ready通过；缓存清理回执211057-30406.log已保存。
真实直接回答暴露
宿主准备/执行/收尾阶段被误当业务计划；`81f518e6`按保留ID区分阶段，保留折叠
计时并排除虚假LLM轮次，199项相关检查及类型通过。`bcafa2e5`修正空模型私有
HTTP入口，816来源已返回200及空模型集合；`f86465fa`补齐实际工具重点，通用
内部图不再直接标为业务计划，958项App检查通过，业务图仍按准入工具和资料展示。
用户实测发现Stop后新指令仍执行未消费旧输入：`bad830c7`将新指令暂存为当前
输入，取消/失败/中断后的六项内存及PostgreSQL回归先失败后通过，74项相关
检查通过；显式重试保留旧输入。`00fb086d`新增默认无ID的单次诊断report，
不强制begin/finish；父子scope共享3次修正及2次忽略重复预算，原发布策略保持
确切回放，107项Python、26项Node及Pyright零错误。00fb真实复验仍把已停止
任务和新任务一起规划，不能计为修复通过；`bd386585`将旧Work目标明确标为
背景，`48fe84e1`在原生历史中保留终态。`afe173cf`修正无诊断grant时仍运行
验证观察器的问题，两项SDK回归先失败后通过，完整native SDK367项通过
（16.96秒），后端2,207项通过、2项跳过（148.34秒）。停止后新指令实测已通过：
新Thread thr_832dff3c85e0259ed969、Work work_dd109ea8c398b5776426中，旧Attempt
f8546237a207c6f7在建图后取消，新Attempt 8128eede43463220于89.073秒完成。
新图仅有inspect-processes节点，没有旧CSV任务；回答明确旧任务已取消且不续做。
PID/名称CSV和说明已保存，浏览器刷新后成果及正常Composer恢复。简单任务约89秒
仍是效率缺口，作为非阻断问题保留。诊断恢复Attempt c943fed923157cdd已通过：
总耗时178.175秒，约88秒排队、约90秒执行，复用已保存诊断及probe，不重算CSV。
宿主持久化1份report，零拒绝；状态为reported_only/advisory/retain_gap。
保存3,545字节的诊断恢复说明.md，SHA256为
023fc091a4c56d92a9b7aa66b61a7b17e0bd1fc9ffab3fcaf5a61581d6fad34d，宿主状态已核对。
`7e8783c2`仅对齐无模型工作区测试预期，不改变00fb运行源码。
本地检查通过：后端2,207项、2项跳过；Kernel658、Pack144、client15、
注册链3、App958，Pyright零错误。独立评审的两项重要问题、数值哈希类型及
SDK吞异常后的持久化失败均已修正，后者19项检查通过。受影响真实路径已分项验证，
PR60已通过定向门禁并合入dev；不是发布，不改cloud/demo。首轮c66规范重建、ready200及五角色42项确切源码哈希通过；
后续816的46项核对由当前afe的84项同源检查承接；计数范围不同，不累加。
规范重建日志为`/tmp/capstone-unified-acceptance-rebuild.log`。
主App5173已在合并后的实际dev核对来源与既有Thread/Work恢复，内容revision为
afe173cf、当前仓库位置77109781；候选App5174不再作为最终入口证明。实测Thread为
thr_d9576805d1efeab634b3。cloud-dev及两个demo、main保持不变。
[设计](../superpowers/specs/2026-10-25-unified-conversation-diagnostics-design.md) ·
[实施计划](../superpowers/plans/2026-10-25-unified-conversation-diagnostics.md) ·
[验证记录](../reviews/2026-10-25-unified-conversation-diagnostics.md)。

研发检查范围修正：40198028306的product门禁因范围过大，在17分11秒取消；
日志中未改动电网套件耗时11分46.84秒，simulator耗时2分54.51秒后才进入后端。
按用户要求，5c7c4bf2固化受影响部分检查，50cf1bd8补conversation-runtime分类及
顶层SDK消费者；分类96项/0.88秒、顶层SDK56项/0.847秒通过，沿用已验证367项
native fixtures。40200263790的后端2,069项通过、146项跳过（216.79秒），App957项
通过、1项因旧初始SSE时序测试失败（75.98秒），未冒称全过。9367fc2b仅修测试：
先等待初始live SSE，再检查切换取消，100ms回放延迟已复现旧失败，8项定向检查
3.51秒通过；最终40201683198通过。该链路不追加未改动专业套件或发布检查。

同一Thread `thr_d9576805d1efeab634b3`、同一Work `work_fea9ff10d260368869f8`
的前四条真实路径记录于`c66edd8c`；停止后新指令与诊断恢复使用`afe173cf`。
各项按确切来源分别验收，不将早期四轮完成视为后续修正已通过。

| 路径 | 实际结果 | 当前边界 |
| --- | --- | --- |
| 直接回答 | 16.203秒完成，零工具、零证据 | 宿主阶段展示由81f518e6修正，afe同源重建已包含该修正 |
| 通用工具 | 70.620秒完成；100项平方CSV、总和338350及README已核对 | f864实际工具视图通过958App检查；Stop续轮的产物与刷新另有真实回执 |
| 生产数据研究 | 207.959秒完成；42条网关事件、11个工具名，5个样本均值6745.8721及摘要已核对 | 事件数不是调用次数；仅记录本轮已核对内容 |
| 注册模型计算 | 同Work显式打开ieee39；26.4秒完成，authority_backed及lineage_verified；有功损耗43.64112576085046MW，电压范围0.982至1.0636，投影与证据已保存 | 专业结果使用注册Authority准入，不要求原生执行器产生通用文件；空模型HTTP200已在816来源通过，afe同源核验通过 |
| 系统诊断旧失败 | 首次guide观察白名单问题由816修正；该来源后续实测约226秒取消，19次无效元数据重试，保留3份过程制品 | 失败轨迹保留，不把旧失败改成通过；简化report后的恢复另列 |
| Stop后新指令 | afe真实复验通过：旧Attempt建图后取消，新Attempt89.073秒完成；新图只有inspect-processes节点，未续做旧CSV，保存PID/名称CSV及说明，刷新恢复正常 | Thread thr_832dff3c85e0259ed969、同Work work_dd109ea8c398b5776426；简单任务89秒效率缺口非阻断 |
| 诊断恢复 | afe来源Attempt c943fed923157cdd于178.175秒完成，约88秒排队、约90秒执行；复用旧诊断和probe、不重算CSV，1份宿主持久report、零拒绝，3,545字节说明文件已保存并核对SHA | reported_only/advisory/retain_gap明确保留观察范围，宿主状态已确认；不把诊断报告当作Authority证据或业务问题已消失 |

2026-10-25 数据网关已合入：PR #58以受检a3241fd4合入dev48da021b，合并树一致。必需macOS检查40172250793通过，耗时16分9秒；采用有界native-runtime研发门禁，保留共享执行、专业适配器、SDK/MCP和部署契约，未运行完整求解器或发布套件。实际dev工作树已快进，运行22e61786与合并后的源码一致，原研究产物恢复通过；后续控制文档单独收口。cloud/demo/main未更新。

2026-10-25 已合入：PR #56通过dev必需门禁40119881315（35分37秒）并合入e72722fc，合并树与产品e8bfb5ae完全一致。主工作树已切回dev且干净，本地规范重建进行中；收口文档分支随后按docs门禁合入。主工作树109项原变更已分为bffe1b7c源码恢复和6c8f531e文档恢复，65项与候选一致，44项差异单独留档，109/109原文件字节核对通过；不把恢复快照当交付。Research Model日志275dc00f已提交。7份生成记录保留原位并备份至ignored outputs/git-recovery-20261025；仅其确切目录设本地忽略。不是发布，额外发布CI已取消。

2026-10-25 用户明确：本次是dev分支集成，不是发布。额外发布验证40119884971已取消；PR #56已就绪，仅等待dev必需门禁40119881315。已验证本地结果保留，不再以合并为由追加发布套件。Git边界纪律68841d4a、候选检查点fa918f66已独立提交并推送。

2026-10-25 收口候选e8bfb5ae：完整本地产品/发布检查已分段通过，包含938专业应用、1994共享后端、942App、658Kernel、独立wheel/sdist安装、E2E及真实SDK协议检查。PR #56仍为草稿未合入；最终PR验证40119881315与双平台完整验证40119884971正在运行。此前失败/取消的验证不作验收。保留dev恢复stash c306060c和未交付工作，不更新cloud/demo。[集成记录](../reviews/2026-10-25-workspace-integration.md)

2026-10-25 分支收口进行中：PR #56 将已验收的工作空间及完整运行依赖并入dev。运行b87ac5d2、界面c34b4780、文档db60bc8d；ae9dd0fe已同步dev。当前PR为草稿，双平台CI与完整回归待完成，尚未合入。dev原控制改动保存在c306060c恢复stash；不删除恢复引用或用户数据。URL命名工作空间和精致空态为后续工作。

2026-10-25 左栏修正：缓存视图恢复时补读置顶偏好，命名空间切换与跨页偏好变更保持同步；收起再展开回归通过。改名输入框13px/30px，Esc取消编辑并保留左栏。941App及最终8项框架测试、构建、doctor、浏览器检查通过。内存策略已改默认10，可选10/20/50，按切换次数与最后打开时间保留。URL命名工作空间及精致空态仍待实现；候选未合dev，cloud/demo不变。

2026-10-24 会话阅读状态与分层缓存：最近5个会话保留内存，可在设置选择1–20范围内的数量；超额按最近访问顺序释放旧视图，浏览器磁盘保留轻量阅读状态，宿主持久化会话和制品。自动释放不执行业务归档、不取消任务。932App/类型/doctor通过；实页主区180px、iframe220px保留，返回完整快照请求0；上限1时释放旧DOM，再开恢复165px及原报告选择。规范重建backendc64fbe52c992/nativeada86461950c，118源码/ready/App通过。未合dev，cloud/demo不变。[验证](../reviews/2026-10-24-session-view-cache.md)

2026-10-24 中断恢复收尾：补齐归档会话“读取更多”，防止关闭后重开时旧请求覆盖新目录；保留返回最近列表的滚动位置。全量 App 927/927（10.77秒）、类型/doctor/diff通过，真实归档接口2→4条不重复分页及1280/375px浏览器检查通过。local-dev规范重建backendc64fbe52c992/nativeada86461950c，118源码/ready/App通过。界面候选仍有跨包未提交依赖，未合dev；cloud/demo不变。[复验](../reviews/2026-10-24-workspace-navigation.md)

2026-10-24：共享工作空间导航/管理本地验收通过：三栏独立显隐、宽度拖动保持、页内切换无空目录/临时当前会话占位、置顶/双击改名/归档恢复/确认删除、电网工具条及紧凑步骤间距。169App/18最终定向/类型、55后端通过，2PG夹具跳过，真实浏览器/本地PG临时会话验收通过并清理。backendcba33ec86225/nativeada86461950c，118源码/ready/App/cleanup通过。未合dev，cloud/demo不变，338秒/59工具基线不变。[记录](../reviews/2026-10-24-workspace-navigation.md)

2026-10-24用户确认当前性能基线：三分支并行338秒/59工具，两分支并行412.4秒/56工具，顺序544.6秒/67工具。后续以当前三路338秒/59工具对照；146秒仅为旧版归档，不再作为当前验收门槛。

2026-10-24：通用独立成果优先并行，原样三路报告336.512660秒/59工具记录/59LLM（顺序544.609189秒，前轮两路412.363329秒）。启动与收尾特殊节点展示主链，空图不再强制续规划；真实直接回答4.182780秒/1LLM/0工具/0图。最终local-dev backendef748ad9dbeb/nativeada86461950c，116源码/ready/App、153SDK/293App/类型/doctor与清理通过。16.6秒主链请求前间隔仍待定位，146秒归档为旧版，未合dev或改cloud/demo。[记录](../reviews/2026-10-24-parallel-outcome-planning.md)

2026-10-23 07:12：返回接纳候选规范重建通过，backend71a06405/nativecfff03d9，112源码/ready/App HTTP和清理通过。真实原样登记71.037秒完成，子节点11.328秒、4LLM/3工具、无错误，宿主已接纳新返回工具。恢复HTML与CSV经显式上传再输出，下载SHA与归档原件一致；没有重写报告。此为接线/保存验收，不是146秒研究性能比较。178JS/148Python通过，99文件冻结；下一步原四文件/原指令顺序后并行对照。

2026-10-23 07:05：062221在结构化返回事件处失败501.792秒，原因是新工具遗漏宿主来源白名单。已补真实宿主子任务限定接纳，并把文件封存移到返回事件之前；178JS/148Python通过。汇总模式不撤销宿主授予的源权限，重复问题/预期输出可派生，调度能力明确提供给引擎。99文件规范重建中；备份恢复出2.3MB报告和CSV，尚未入库，下一步显式上传为新资源并原样登记，不重做报告。无活动模型任务；146秒完整顺序/并行仍待验收。

2026-10-23 06:18：054012顺序测试885.600秒失败，四节点已保存，汇总仍被“有限成果另行接纳”手续阻塞，随后触发无进展保护；不是有效完成基准。现修App可选有限成果消费并保留全链局限，补Python密封句柄校验；新增子任务结构化返回工具，宿主编码元数据，省去模型手写/解析协议JSON。178JS/64Python通过（9跨语言链+1实际固定SDK工具回合，非真实模型替代）。98文件冻结，规范重建中；无模型任务。7份表及6图保留，下一步仅据此汇编报告。146秒基线和顺序/并行对照仍开放。

2026-10-23 05:40：052253三主题历史成果报告已保存，595.066秒仍异常。规划新增了用户未要求的XLSX、图数、章节和自检包，现改结果与输入输出驱动、可省略检查、根来源宿主派生。173JS通过；规范重建7dc8e8d7/native3d178a07，112源码/ready/App HTTP/清理通过。原四文件/原指令顺序测试已启动（thr_a3ad71215eb1751fa8f8），并发1、源码冻结；并行对照及146秒性能仍未验收。

2026-10-23 05:27：增量来源候选规范重建通过，backend c6094093/native edc5e929，112源码/ready/App HTTP及清理通过。172JS通过。three-topic-recovery-052253已在原Work启动，汇编节点选择17份历史成果；尚有两次模型规划格式/来源错误，不宣称性能修复。146秒完整顺序/并行仍待验收。

2026-10-23 05:16：050155已保存4份文件但仅覆盖价格，不能算三主题报告。根因是首批图资料范围被误当永久授权目录，后续任务选其他已授权资料被拒；旧汇总契约又拒历史产物单独输入。现按显式任务选择扩展已用目录，保留宿主授权/每任务版本绑定，允许轻量历史产物汇总；172JS通过，97文件规范重建中。无模型任务，146秒基线及完整顺序/并行验收仍开放。[诊断](../reviews/2026-10-23-lightweight-task-nodes.md)

2026-10-23 04:54：034025最终失败原因是DEBUG原生事件队列满被误判容量超限（257/256），859.119629秒中断，15份入库CSV/Markdown已下载；迟到归档为空，不能算保留通道私有数据。已改有界背压、先保存安全文件后验语义、保守角色归类和增量目标覆盖，140JS/74Python/6Linux通过；当前运行8d791b98/native16d1e8ce，112源码核对通过。043222恢复在约603秒诊断停止，仅保存3份通道成果，报告越入新分析未完成。现显式传任务mode，汇总仅消费保留成果，143JS/29Python通过；97文件新候选规范重建中。没有活动模型任务，146秒基线和完整顺序/并行验收仍开放。[诊断](../reviews/2026-10-23-lightweight-task-nodes.md)


2026-10-23 03:40：真实第三轮仅改标题52.119秒交付，4090正文逐字节不变；此前两轮118.529/158.104秒暴露自行字数配额及未选择已有原稿，均已修指导和来源清单。032707顺序诊断因子任务来源遗漏后查目录而停止（165.848秒、23LLM/27工具）。现保留节点source_refs必填，135JS/9跨语言检查通过；规范重建b0bde166/native23a548f5，111源码/ready/App HTTP/cleanup通过。95文件冻结，新并发1原始请求sequential-autonomous-application-20261023-034025中。完整报告与顺序/并行性能仍待验收，145.914727秒基线不变。[记录](../reviews/2026-10-23-lightweight-task-nodes.md)


2026-10-23 03:10：按用户确认改为持续多轮研究：保留不完整返回，取消轻量任务自动重写，新增显式有限交付，区分内部检查与用户认可。新App1.18/Pack1.15/shared1.5保留历史版本；135JS/137宿主检查通过（1跳过）。规范重建exit0，API/all workers0e5788c1/native47c43dd5，111源码/ready/App HTTP/cleanup通过。95文件冻结，并发1真实README两轮验证中（thr_2f8cb2bd2f0f1398bb01）。021714已于289.147秒失败、无产物；完整原始请求顺序/并行和146秒性能验收仍开放。[诊断](../reviews/2026-10-23-lightweight-task-nodes.md)


2026-10-23 02:18：组织角色/计时投影候选规范重建exit0，API/all workersc8486412、natived1feeef2，103源码/ready/App HTTP/cleanup通过。新顺序对照021714运行中（thr_cd2a50635a1d43f2e872 / attempt_c12a8da4c07b3885）；首任务已改为只读结构观察，无主数据集/全业务计算前置，原生execution_ms已进入实际公开记录。91文件冻结，并发1；不在运行中改源码或开第二轮模型任务。完整交付和顺序/并行性能仍待验收。

2026-10-23 02:13：并发1顺序诊断015900因异常消耗停止，323.523秒取消、无报告；首探查174.317秒、23LLM/161.294秒、23工具/13.513秒，无任务重叠。节点实际承担完整画像/对齐及后续业务计算，说明调用膨胀在并行前已存在。已修轻量主链仍沿用编码助手基础角色、worker漏传execution_ms两处缺陷，125JS/145Python/9真实跨语言链通过；新91文件冻结、并发1规范重建中。待检查新首任务范围及真实计时，再完成顺序和并行对照，未宣称性能修复。[验证](../reviews/2026-10-23-lightweight-task-nodes.md)

2026-10-23 01:59：修正候选规范重建exit0，API/all workers51709301、native47641938；102源码核对、ready/App HTTP及scoped cleanup通过。并发1顺序对照已开始，thr_4af9ff4b803081d84817 / attempt_c02fb5be8242fb37，使用原始4资料及同业务指令，源码冻结期间不修改或启动并行对照。完整交付与性能仍待结果。

2026-10-23：012219原始请求在诊断上限停止，取消终态956.852秒；保存32份CSV/Markdown过程文件，无完整报告。三分析任务实际并行，但各24–37次LLM，未通过146秒基线。已修独立任务丢失可信运行环境说明、补原生工具执行计时并与记录区间分开、轻量空输入数组规范化（保留依赖/授权校验）；125JS/85Python/169App、类型/doctor/diff通过。当前只在model-decision未提交候选，顺序并发1规范重建中，89文件冻结；用户要求先修缺陷，再同代码/模型/资料/指令顺序与并行对照。无新模型试验、Git/cloud/demo变更。[验证](../reviews/2026-10-23-lightweight-task-nodes.md)

2026-10-22 01:54共享过程展示增量：通用ProcessStepRecord已服务执行图和原任务步骤；默认折叠保留真实结果摘要，放大默认展开，手动状态优先并分别保存。顶栏图标、结果/任务/执行同级区块及折叠诊断已实现；290项App与类型/doctor/diff通过，Vivaldi实际页面和放大阅读检查通过。规范本地重建5062a21f/nativeb9124711，55实际源码/ready/App HTTP及scoped cleanup通过。UI验证无新模型请求；005501零子任务的并行验收失败结论不变。未提交、合dev或改云端/demo。

2026-10-22 01:04最终本地复核：并行组标题已加入工具/LLM计量，176App/类型检查及doctor/diff通过；规范重建exit0，API/all workersa83ad0a4/nativeb9124711，55实际源码/ready/App HTTP检查和scoped cleanup完成。最终组标题视觉复核待做，用户正在浏览器输入，未继续切页或操作输入框。真实005501的142.859889秒、0子任务与并行验收失败结论不变。

2026-10-22 当前增量：并行任务按同依赖分组、统一缩进、每项独立细线；组标题显示实际总耗时、工具和LLM计量，176项App/类型通过。子契约增加精确来源文件映射和未完成产物模板，147JS及9项真实SDK跨语言链通过，保留全部准入检查。规范重建72c09568/b9124711及55项实际源码核对通过，最终UI重建复核中。原始请求005501用时142.859889秒、17父/0子响应、761666tokens，报告字节已下载；模型修订合并计划失败后把全部工作放入准备节点，三个并行分支未启动。并行验收失败，不算146秒基线的并行提速；质量未接受。后续先查计划修订恢复和动作范围，不盲目重跑。未提交、合dev或改云端/demo。

2026-10-22：共享规划策略1.0/App1.13/Pack1.11首次适配；旧13发布保留。原始请求235939实际三路并行64.165秒，但218.375秒按failure收口、无报告，19父/43子响应及2120572tokens，不通过146秒（145.914727秒）基线。步骤号、标题行计量和简短状态已修订，282项App检查/类型通过。Python65通过/1可选PG跳过，JS140通过，改动Python类型0错误；全库9处旧错误另列。独立复审不可用，未批准。最终规范重建exit0，55项源码/同源/ready/App HTTP/cleanup通过；API/all workers164f2f2d、native624128c2。未提交/合dev或改云端/demo。

2026-10-21当前实现边界：自主有界执行与确切limited输入已实现，App1.12/Pack1.10尚未部署。初冻206JS/189Python通过、1可选PG夹具跳过，实际跨语言链无跳过；独立审查发现R1异步创建跨截止仍可能发请求、R2仅在评估摘要中的限制未传播，现仅授权这两项窄修并重新冻结。初次阻断与快照保留，不宣称源码通过或整链完成。部署仍为5143/319f；正式实测入口只提交原始业务指令。

2026-10-21：完整应用142026因异常消耗于379.306秒取消，报告尚未执行、无交付。至少111次已完成响应（18父、93子），已知完成用量4,946,619tokens，非完整计费总量。三子任务自动启动跨度0.477秒，但每个承担完整分析与作图，256+8轮预算未收束；limited结果无法供下游消费。当前开展有界子任务与显式受限结果准入设计，源码保持冻结。两次application-path探针附加了并行技术提示，不能证明自主规划；下一次正式验收只用原始业务指令。已部署API/all workers `5143d7c4`、native `319f3de1`及35源码/ready/App HTTP/scoped cleanup通过；185JS/128Python零跳过。整链与性能未验收。

2026-10-21 13:49：上下文稳定位置与面向用户的任务步骤已独立复审并部署，API/all workers `72782e4b`、native `b092d2bc`，33部署源码/ready/App HTTP/scoped cleanup通过；183JS/52Python/277App及类型检查通过。前端隐藏内部图主视图，保留真实步骤、工具及终态。完整应用实测134506于178.509秒因native_receipt_persistence_failed失败，无交付；前置评估后编排器自动启动三分支，首末间隔0.616秒。当前优先修回执持久化阻断，不把失败耗时当提速。按用户新标准验收可用报告、实际并行、步骤工具和完整交付，不增加高质量报告或内部图示门槛。资料/研究主题相同，新增明确并行/可用稿指令，因此不冒称完全同prompt基准。

2026-10-21 13:09：父record完整预检独立spec/quality APPROVE后规范重建完成。API/all workers `52e5a3e3`、native `8a9702dd`，33部署源码检查、ready/App HTTP和scoped cleanup通过；181JS/52Python零跳过，真实模型验收仍待完成。原执行版本拒错后补齐结果的实际Python↔SDK链通过；不把该点解释为整链性能已修复。正在只读核查父输入映射重复注入、版本消费及模型上下文成本，不启动盲目完整重跑。

2026-10-21：原子任务提案反馈已独立复核并规范本地重建，API/all workers ab982c37、native c789e285，31项部署源码/ready/cleanup通过。真实小任务131.632秒交付，P/A/B提案引用登记及精确字节复用通过；显式评估和缓存摘要符合正常契约，严格指定调用路径仍未全发生。相同原始请求完整试验653.573秒取消、48父/0子响应、无交付；模型选择全父执行图，不能解释为三分支调度失效。过程指标84/84独立核对通过，9图报告已保存但未登记交付。发现父record先关闭执行再校验的缺陷，完整机械预检修复中，尚未冻结复审/部署。分析215.170秒和报告195.034秒的额外工作继续审计，不能将全部延迟归因于早期登记错误。263.896秒基线及旧失败均保留；未提交/合并，云端/demo不变，复用Vivaldi已有页。

2026-10-20 摘要修复已部署：backend c7f61994 / native 0cc15445，规范重建ready、源码哈希一致及scoped cleanup通过。27项摘要测试与大结果debug真实SDK用例通过，摘要限额仍65536。完整生成448.99秒失败记录保留，尚未重跑验收；下一焦点为分支范围与收敛。无运行中任务，无dev合入或云端/demo变更。控制图视觉复核因浏览器连接超时未完成。

2026-10-20 后续完整生成未通过：thr_3c61c8a1f8059b2f2535 / attempt_9df5420f36dd4e00 在448.990031秒失败，四分支完成但无完整报告，13次工具错误。自动摘要错误纳入runtime.dispatch内部检查点，触发debug research_summary_chars 96070/65536；已修正笔记投影，不调大限额，不删除原始记录，27项research-tools检查通过。此前118.7秒只证明两项核验，不是完整生成验收。取消请求因任务已经终止被拒，不能称取消成功。新修复正在规范重建，完整生成与分支收敛仍开放。

2026-10-20：确定性子任务调度已本地部署。已接受 subtasks 图自动执行，沿用原线程池、依赖阻断及取消收尾；实际启动不再需要父模型再调用 agent_delegate。同七资料/两问题实测 118.700806 s，两个 auto 分支启动相差 14 ms，13/8 工具，均完成；前次并行对照 140.313103 s，顺序失效候选 182.181694 s。两项结果与独立核对一致，仍有两次错误和父级重复检查，不代表首次完整报告性能验收。75 JS/SDK、58 Python（1 skipped）通过，另补保存回执恢复检查 35 runtime tests 通过。最新 backend c385aac0，同源 ready/scoped cleanup 通过；实测试验 backend 62277db9。dirty HEAD 15980389，无合入、云端或 demo 变更。记录在 ROOT/outputs/research-round-efficiency/parallel-review-deterministic。控制图浏览器复核尚未完成。

2026-10-19：统一 debug 容量候选已本地部署，canonical rebuild exit 0/readiness 通过。API/all workers image 627d9f23aa22713e38d40d508893c104792ac44827035f8578bd9afc07fafda1；native 8ffb64702ea206e9312e02ee45b7d98b2dce7f0a44e3370bc05b666a2001ef77。公开 runtime capacity 与 5 container env 均 mode debug，146 limits；native 实际 memory 2147483648 B / PIDs 512 / tmp 512m，cleanup exit 0。DEBUG 超限 typed fatal 立即中断，不得截断/回退/重试；normal hard/soft 区分保留。外部 OS 限制不保证可被 debug 拦截。仅 scoped source/offline 与本地部署核验，无新 live research/质量/并行/性能验收；350.524 s / 41 参考、旧 limited 报告与失败证据保留。dirty HEAD 15980389，无 commit/tag/cloud/demo。[协议决策](../superpowers/specs/2026-10-16-enterprise-protocol-decisions.md)。


2026-10-19：用户确认显式区分 hard limits / soft thresholds；软阈值不得使整轮失败，通信等待不等于任务截止。诊断/局部校核记错继续并允许 limited delivery；可恢复读取/幂等回执同请求恢复；核心阻断停止依赖但保留可用部分，权限/身份/CAS/必要持久化仍严格。显式审阅 attempt_7e5fab75f575b7bc 于 07:04:28 UTC 在模型前 native_transport_timeout，0 responses / 0 child，cancel_confirmed false，60 s native_exchange 与 1800 s task 的具体失败接缝仍在诊断。App 重建 exit 0：backend 785bb2224b1920262c03bbe94eb955b9a56df94169fc6fa19865e2cb6ff002e4 / native 1a2f56190e24518c86194172c2940d87ed78810b18a1f328e89245c02a8aa2b3，cleanup 已完成。前一生成 263.895887 s / 31 parent / 0 child 为 limited，82 项指标核验通过但非全面质量通过；LIVE CSV-first bug 已留证，重载 HTML 不等于 LIVE 修复验证。App 29 tests/types 通过，隔离 browser replay 因 navigation timeout 未通过。350.524 s / 41 参考不变，无 active trial/commit/cloud/tag。[协议决策](../superpowers/specs/2026-10-16-enterprise-protocol-decisions.md)。

2026-10-19 12:20：active性能切片为producer成功结果内主动返回同一host-inspected checkpoint，原机制只拒NEXTtool导致seq176/201额外LLMturn（检查未执行）。两JS源码冻结，保持实际receipt/cancel/concurrent身份，仍由模型record/assess、不自动过质量；next_action明确先commit再native/followup，旧profile不变。94 focused含17actualSDK、独立 5及adapter兼容通过，不累加。现300s模型270.115/tool11.925/其他17.936、0child仅观测；新提速未验收。重建/tmp/producer-proactive-rebuild.log进行，部署仍ab0ec0a0/7ec01dcf；计划用户现有browser全新四文件实测，未有新Attempt，现报告保留。图待image/results收敛，无App/Provider/Docker/build/commit/cloud动作。

2026-10-19 11:23：fresh 四资料原指令 attempt_e14e 已 completed limited，299.976341 s / 34 parent / 0 child。原运行交付UI曾FAIL（54files roleNone、无主卡/自动开报告），其后可信finalscope/currentSHA投影+App复用修复已规范重建exit0。backend ab0ec0a0136fec7d23a36d9154195dac7b64216022081b60a0df67791cb90615；native 7ec01dcf5d5f197835d4aae34b2f5912b9d9e85262fb8b9801481a78ad7a45de。实际只reload、无reportclick/新Provider，主报告iframe完整自动开、report/CSV主卡及15limitations可见；目录“本轮主要成果”两文件同为limited并保持report选中。reportSHA5ca667…不变，已知2024用户请求归因幻觉仍未修，不冒称clean质量。50 App/tsc、helper当前builder17tests及真实postbuildapply exit0，缓存standingrule本次完成。299.976s仅单次有限草稿观测，无parallelism/新质量基线结论，350.524 s / 41参考保留。dirty HEAD 15980389，无commit/tag/cloud/demo。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 10:50：producer-checkpoint候选规范重建exit0，API/all workers同image 3f752a66f41cebce6ace72ef6073f5fbfa57c87e7a100018087a86da91446841，native fb7183ccfc90ed4799aa5442fddd854e43586afd712c708ec83501e9921c337c；14 native+4 Pack+3 backend实际SHA匹配，5 profiles加载。92 focused+独立 5检查通过；optional product_paths观察实际候选文件后要求真实record/独立assess，并补await后动作race重检，无field legacy不变。fresh用户可见thr_f4fc四文件原prompt就绪，父准备提交，未有新Attempt/验收；必须看真实模型是否声明paths及checkpoint→record→assess，不能仅凭交付成功宣称机制起效。首次生成仍open，旧119s仅后续handoff，350.524 s / 41基线不变。cachehelper15tests/standingrule已核，本次cleanup0，validation/use后root --apply待做。dirty HEAD 15980389，无tag/commit/cloud/demo。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 10:47：Capstone积累构建清理回执已保存：221 exact-project/untagged/无任何container引用镜像以no-force/no-prune删除，30containers/10旧image IDs保留，无volume清理。初始cache2539显式IDs含后继归属推断，经独立指出不足后exit130中断；最终helper仅direct strong-command/reclaimable/nonshared，不推断ancestry。OrbStack448G→303G、hostfree594→739GiB为实际观测。Step5 offline92+独立 5通过，canonical producer-checkpoint重建运行中cleanup0，验证/使用后root再helper--apply；尚无新部署回执，保留1c103072/a3fc1620。fresh thr_f4fc1d7a912a0bdaf5c6四文件及普通prompt仍draft未提交，无新运行。图待部署验证统一更新，firstgen仍open，无新baseline/commit/cloud。

2026-10-19 最新验收边界：主线仍是 FIRST GENERATION 生成问题验证，未关闭。119.669537 s 仅旧字节同会话交付闭环；App 1.5 首次生成未验收，无新性能基线。父正在用户现有浏览器启动新四文件原始指令轨迹，检查首次路径转写、脚本、schema/summary错误与自制checker循环，未收到新Attempt/结果。

2026-10-19 10:19：原可见browser同会话人类反馈后 useful LIMITED handoff 本地验证通过。attempt_1d42df042e409a42 02:15:27.548505→02:17:27.218042 UTC，119.669537 s / 17 responses / 26 tools / 3 recovered failures，record513→assess520→limited523→attempt_completed632。五文件实际可下载，报告1,035,081B SHA0577f6d8…与旧seq368字节一致（新595），未重算/未reviewretry。最终回答明确排名括注错误、8图未目视核对、146/243覆盖空、复现材料未随附及无独立全审，report不是clean；独立saved-evidence audit仍进行。首次fresh attempt取消539.539s，后续119s交付不是新E2E基线，350.524 s / 41保留。部署 1c103072 / a3fc1620不变，dirty HEAD 15980389，无commit/tag/cloud/demo。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 10:15：App 1.5 / Pack 1.4 首稿交付候选已规范本地重建 exit 0。API/all workers 同 image 1c1030720f8ed43b666141e381191d9c571a650c60d4a0c7c08f7a3b1b218e93，native a3fc1620406e81e392fb961a896fd808d1188e84a7eb9227f6514e85f5304046，13 native + 4 Pack + 3 backend 实际文件 SHA 匹配，5 exact default profiles 加载。独立 21 checks 含 actual SDK failed-checker→usable limited 正常闭环通过；旧 policy、历史与 exact retry 保留。产品模型为持续交互会话，先呈现usable draft并显式knownerrors/not_checked供人审阅，不要求autonomous perfection/passall/mandatory cleanreview；完整性/授权/持久化仍严格。根正在原可见browser同Thread thr4b55提交人类反馈以交付已有草稿，Attempt/终态/验收待回执，不声称完整链已过。dirty HEAD 15980389，无新commit/cloud/tag，350.524 s / 41旧基线保留。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 09:49：可用有限交付主线候选已规范重建 exit 0。API/all workers 同 image 3ae9f5d9ab664d5124ac2c1f2170af3ca93e44a1d2febb171021e1a8f11ded7e，native 2d1775bf384f62e06e20784f62aa7ce0c5b4559790cc80904a4e6af179dfe4e9，13 项实际源码 SHA 匹配、4 frozen profiles 加载。现有 limited 并非被 clean-review gate 直接禁止；已修 repair-first feedback、终态具体限制遗漏及 omitted scope 当前版本检查。86 focused、父 5 closure、独立 6 relevant tests 通过，实际 pinned SDK failed-review→limited 正常 agent_end 与文件已验证，均离线。fresh 用户可见浏览器 thr_4b5531ba739f0c20cb4b 四资料已上传 draft，原普通prompt准备提交，完整实测待验。可用成果+显式错误/限制可limited，不冒称clean；350.524 s为调查checkpoint非硬超时，异常重复/底层阻断即停。dirty HEAD 15980389，无新accepted commit/cloud/tag，旧 350.524 s / 41基线保留。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 08:14：选择性 review source 候选规范重建 exit 0，API/App healthy。API/all three workers 同 image ec989494b5f27aef6ac7342e348377abc4aa83ceb3bef9b1a990155a27f6d89c，native 8393263c50a3e9f98c5780f4eb470d71268462aeabda0d804cbf017eb67eabc3，11 项 native 文件 SHA 匹配 source，4 default profiles 加载。backend 67 Node / 72 Python + 1 skip / types 0，独立 40 Node / 15 Python，父 34 Node / 50 Python 与同字节 packet 对比通过，范围不累加。仅本地部署与离线验证，不是质量/性能验收。用户已撤回重建后完整续跑：没有 build 后 Provider 调用，先 exact failed-node 离线 replay，再 ONE isolated real review，禁止 parent read/calc/rewrite；节点通过后才考虑 E2E，按底层bug/同包重复失败/无新证据循环及时停。此前20多分钟故障链是operator策略错误。dirty HEAD 15980389，无新 commit/tag/cloud/demo，旧 350.524 s / 41基线保留。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 08:10：选择性 review sources 修复已源码冻结并独立通过，backend 67 Node / 72 Python + 1 skip / types 0；独立 40 Node / 15 Python，父 34 Node / 50 Python 通过，范围不累加；父同最终字节 packet 对比准确匹配。按可信provenance选择 original/explicit prior、历史 refs 不全注入、SHA/size/type去重保alias、sourceExcerptChars默认16384且不降globalcap、真实覆盖/失败stopreason/usage/fingerprint已验证。model settings 审计不支持“继承父live high thinking”的归因，未调参。规范重建 /tmp/review-source-selection-rebuild.log 运行中，无新 image，部署仍 303176df / d71c9f54，Provider/质量/性能未验收；旧 350.524 s / 41保留，无App/字号/commit/cloud/demo变化。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 07:50：attempt_61fb96d9e2e9c37f 已真实 UI 停止，attempt_cancelled seq 1571 / 23:48:32 UTC，1318.629 s / 56 parent responses / 19 failed completed tools。首个 review 捕获三项重要错误；第二次 model_turn_incomplete（input 137885 / output 65536），第三次 retry 被取消，无活动 Provider。40 产品 SHA/bytes 全过，最终 HTML/metrics 与 r2 审计 SHA 完全一致；339 数值检查 329 通过、10 小舍入偏差，正式限发定义/覆盖及图4小时格与15分钟观测混淆两项实质质量 FAIL。完成边界计时 model 382.59 s / tool 534.36 s，第三review未匹配，余时与token不归因。已确认 prepareDeliveryReview 重注入全部 94 sources，首包 source/history 占约 82%；正设计选择性 bounded sources/dedup，未修复前不再长测；basename collision/continuation reuse 次要。部署仍 303176df / d71c9f54，dirty base 15980389，旧 350.524 s / 41 基线保留，无新 commit/cloud/demo。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 07:25：精确 policy 兼容候选规范重建 exit 0，API/App healthy；API 与全部三个 worker 同 image 303176df5d7a41c16dd01701b928fff83e8d6cee261c59eb8eb49ef232d0938d，native d71c9f54c2ed437c551e728741c4c863b1d4dfe1ea261d98343d162545fc8612。七项实际 native 文件 SHA 匹配 source；四个 default profile catalog，原 5e21 context 在新容器中保留 SHA 6da560c3 原文通过，仍选 App 1.3 / Pack 1.2 / review true。App 1.4 / Pack 1.3 显式 host 指纹协商与旧 variants 保留已验证。独立 90 tests / 1 skip + 3 mutations 拒绝，父 144 Node / 138 Python + 34 skips，范围不累加；容量修复另有 4 实际 PG TEMP 查询通过。新自然修订准备中，Provider/研究质量/性能仍 pending，不因 replay 通过宣称内容已修复。dirty base 15980389，无新 commit/cloud/demo，350.524 s / 41 基线保留。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 07:20：全部源码冻结。精确策略目录/回放独立复核 90 tests / 1 skip 及 3 项越权修改拒绝通过，原 5e21 context 不改字节恢复验证。父 144 Node tests、138 Python tests / 34 skips 范围不累加。App 1.3 / Pack 1.2 exact variants 保留，新 App 1.4 / Pack 1.3 明确 host 指纹协商。续接 SQL 容量修复另有 4 项实际 PostgreSQL TEMP 查询通过，非 full HTTP/deployment。规范重建 /tmp/research-policy-compatibility-rebuild.log 运行中，部署仍 5e21a413 / 60a118c7，尚无新 image/Provider 验收；旧质量失败和 350.524 s / 41 基线保留。dirty base 15980389，无 App/字号、新 commit、cloud/demo 变化。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 06:38：交付范围/审阅修复已规范本地重建 exit 0，API/all three workers 同 image 5e21a4132a86d87dbce7771161c084b4371e5bf3e3ae7789101b6083bc7c4945，native 60a118c7c5446eb6b8e728b8632467be7ed7f2bc432f137b04567d7a5764a7d9，六项实际容器源码 SHA 与 owning source 一致。JS 138 tests、独立 44 tests、Python fresh 80 tests / 1 skip、此前独立 13 tests 范围重叠不累加。原 Thread thr_15b1895b929e344c935f 已在真实浏览器引用 report.html 并提交无数值暗示的自然反馈，新 attempt_8d808d1027b70bf2 正在运行，要求按原资料核对缺失量、省数图和潮流标题/正文并保留已有工作。部署通过不代表质量/性能通过，待终态与独立产品审计。旧失败证据和 350.524 s / 41 基线保留，源码 dirty base 15980389，无 App/字号改动、无新 commit/cloud/demo。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 05:54：恢复候选已完成本地规范重建，API/worker/worker-native/worker-pypsa 同 image 26199f0aadc8c85906cfd07b63448c67f36f6e2296495c6d2c27af3437fe3e8f，native 8ac9b76b3e3f14a9bce64ab798aef97d2c3d69c3b4f8f6a53bf0cb77032f52c0，容器 research-tools SHA 同 owning source 5f29ee7e。恢复/容量联合 117 tests（含 13 actual SDK）及独立 4 targeted 通过，父 37 范围重叠不累加。新四资料真实 UI 试验 thr_15b1895b929e344c935f / attempt_71b524ee54c09fb0 正运行，尚未验收。旧取消试验 audit FAIL：2531 / 2533 数值 cell 通过、2 错及 4 类正文/图形矛盾；42 hashes / 10 PNG 完整，3 delegates 准入失败、0 child started，不代表审阅质量通过。源码仍 dirty base 15980389，无新 commit/merge/cloud，350.524 s / 41 基线不变。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 05:20：独立实际文件审阅已完成离线整合并在 local-dev 部署，真实质量试验待进行。规范重建 exit 0，API/all three workers 同 image 0403007002b917c94ee64e5f0d2c895ce7c0762f3bbf361518a582ee96d3eed3，native image a8c31c5bd5d82ecb13aa138f2047489a71ff128fccba2b868e499eef25d0fc04。health 发布 capstone-delivery-review/1，host/container helper SHA 同为 86cda17d。policy 隔离、HTML 可见文本容量、支持脚本 blocking finding 门禁三项修复已整合；94 Node tests、父 9 SDK/helper tests、35 controller tests 通过，范围不累加。packet 独立检查首稿 9955 / 9955、修订 16755 / 16755 可见字符，三个 CSV excerpt 均非零，prompt ≤262144；不代表内容或视觉检查通过。Task 1/2 离线 verified，Task 3 本地 deployed、真实质量/开销 pending。旧首稿和修订质量失败保留，350.524 s / 41 基线不变。无 App/字号改动、未合 dev、云端/demo 不变。[计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 04:51：报告渲染首稿已完成，304.280305 s / 37 parent / 0 child / 39 tools / 11 failures；869 项数值比对通过，但正文、图注和时区解释失败。自然反馈修订 attempt_e50328c5e341f630 用时 553.179527 s / 68 parent responses，36 文件完整性通过，345 项复算中 337 通过、8 失败，仍有分母、覆盖、图聚合、图注和相关性问题。保留有效数据与已修正内容，不接受新质量或性能基线，旧 350.524 s / 41 不变。Application 1.3 / Pack 1.2 独立实际文件审阅正在实施，host SHA/资料 manifest 绑定、无工具 child、纯文本不宣称图片视觉检查；70 Python tests 通过、1 skip，研究 read 诊断 22 JS tests 通过，backend SDK 尚在收尾，未部署。当前部署仍 backend 4553721e / native 8ccd4e9a；未改 App、未合 dev、云端/demo 不变。[设计](../superpowers/specs/2026-10-19-delivery-review-design.md) · [计划](../superpowers/plans/2026-10-19-delivery-review.md)。

2026-10-19 04:27：capstone-report 候选已规范重建 ready，/tmp/native-report-rebuild.log exit 0。API 与三个 worker 同 image 4553721e20ab922d89ba7f77e9c5db554a292a4ae1a1afe9d8cc600f1a103dd3，native image 8ccd4e9af7713610073123bea2520aa4e91cc478c7a3ea5aa04594f7594be9a0。实际非 root UID 65534 经 PATH capstone-report 1.0.0 生成 CSV/SVG HTML，79.37% / 001 原值及 TOC 锚点通过；host/root 专属环境 receipt 正常读入并提供 helper context，不放宽权限。context red→green 10 tests、renderer/env 33 tests、actual-SDK split-only 离线 1 test 通过，各范围不累加。四原文件/普通指令新 UI 任务 thr_19f3d38d9a4a6eacf1cc / attempt_703085d8273eb9e2 正在运行，已有一次计划前 bash 和一次 expected_outputs 类型拒绝，模型纠正后推进，不能称零错误。部署与功能验证已通过，真实研究质量/性能/最终 helper 采用仍待终态与独立审查。旧 thr425 的 status_note 额外字段纠正历史保留，350.524 s / 41 基线不变；未合 dev，云端/demo 不变。 [渲染器设计](../superpowers/specs/2026-10-19-native-report-renderer.md) · [验收计划](../superpowers/plans/2026-10-19-native-report-renderer.md)。

2026-10-19：thr_425aec0650141837cbf6 / attempt_c7b63063f74a71d6 已完成 417.312842 s，52 parent / 0 child responses，53 tools / 15 failures（14 脚本、1 record 额外字段），零 task_step_error。CSV 288 + daily 183 = 471 / 471 通过，但 HTML 百分比、环比、图注事实和因果结论失败，不接受新质量/性能基线。实际 base64 SHA 已核对；问题是图注写了未画的分位带/箱线/面板等，不能只称图放错。下一用户批准候选是通用 stdlib capstone-report，自由 sections/paragraph/bullets/CSV table/figure，复用 CSV 原值及统一编号/TOC/内嵌资产；不保证语义事实，不改冻结 research policy 或 App。正在实现，未验收 helper 源码/镜像/实模收益；现部署仍 03e64818 / native ef50fbc9，350.524 s / 41 基线不变。图待源码/镜像冻结后统一更新，未合 dev，云端/demo 不变。 [设计](../superpowers/specs/2026-10-19-native-report-renderer.md) · [计划](../superpowers/plans/2026-10-19-native-report-renderer.md)。

2026-10-19 03:44：过程阅读 UI / 步骤真实响应计时 / 连接默认值修复已规范重建 ready。API 与三个 worker 同 image 03e64818fe5b88d4df7e83541e55fd563c30d5e2d741c57c1218e83cb7339f90，general-pi image ef50fbc936b4218793423912e100347c428c2c8de0cc8eea5a1133c5e3d51730；readiness 和实际 v2 stream 均 HTTP 200。有效默认 1024 / 8，旧显式覆盖为空；preflight 空默认及两处旧 32 / 2 配置回归修复。App 123 tests / npm check；计时 104 tests；启动配置 90 tests / 3 不适用跳过，各范围不累加。实际 1440 / 390 阅读检查通过，字号仍 12 / 11 / 10 px；03:37 b165eb3c 启动失败保留历史，不再当当前故障。已通知父代理可开始新研究，本片未发 Provider 任务，无新研究质量/性能基线，350.524 s / 41-response 保留。未合 dev，云端/demo 不变。 [过程阅读计划](../superpowers/plans/2026-10-19-process-reading.md)。

2026-10-19 03:37：执行过程阅读 UI 已冻结，123 App tests、npm check 与实际桌面/窄屏检查通过，字号 12 / 11 / 10 px 不变。含真实 parent response timing / stream defaults 修复的最终规范 rebuild 在启动时失败：worker-native image b165eb3c3cf2c1c6caa1502f129100f4c345c5a7d5b9afdedda4fa5226b22885 未 ready，preflight 拒绝空 CAPSTONE_THREAD_MAX_STREAMS。后端正修复，不并行重建。上一 a01edf58 仅为最近成功 readiness 回执，不代表当前服务健康；没有新 Provider 研究任务或质量/性能验收。控制图待最终修复回执统一生成。[过程阅读计划](../superpowers/plans/2026-10-19-process-reading.md)。

2026-10-19：本轮完成基本环境补齐和真实非 root 功能验证。规范 rebuild exit 0，API/worker 同 image 65b4ef71fb3383904254e62933ed8e03165d081d3df963c28b7c16ec663f6591；general-pi image 45cc05d0d3634babcdb697bf97284733c01a3d38fc6573fefcd984752fb68a57。实际 user 10000:10000 / HOME=/tmp 检查通过 20 capabilities、24 Python packages、14 commands。operation、SciPy、产品/依赖诊断、pipefail 与独立 native_context 导入问题已修，94 Node tests、62 Python tests 分别通过，不与历史重叠结果累加。尚未在本候选运行新 Provider 研究任务，不声明质量或性能改善；旧 350.524 s / 41-response 基线不变。字体固定 12 / 11 / 10 px；另按用户要求折叠失败原因，真实 hover/click 已通过，无布局缺陷结论。未合 dev，云端/demo 不变。 [当前计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 02:33：当前本地 image 5ebe17eb31801d48c7054aca652a3ac3359963079ba7b3419496ac2a15611a3e 已部署 ready，API/worker 同镜像；仅含此前 adoption 增量。Thread thr_941f851498fdd8791023 首轮完成 458.674602 s，61 parent / 0 child responses，59 tools / 14 failed。450 CSV checks 中 448 通过，HTML 另有错误，质量未接受；旧产品版本拒绝正确，模型 product-rebind 自行修复 done，非 host 阻断。自然反馈第二轮 attempt_b481c31ea09d0505 已 completed，独立 491 数值全通过、旧正确值保留；HTML 摘要因果措辞、图 4 月时段、丙省负价均值等仍未修，质量/性能基线不接受。未部署 ready-batch source 有 86 Node tests 通过 / 7.06 s，含 9 actual SDK 离线场景。Application 1.2.0 / Pack 1.1.0 三个 plan/record/assess 入口共享 controller 正实施，new tasks split-only，Application 1.1 legacy 冻结请求精确恢复保留；最终整合测试待回执。字体回退 12 / 11 / 10 px 已实际浏览器核对，研究变更不得改 CSS。旧 350.524 s / 41-response 基线不变，未合 dev，云端/demo 不变。[当前计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 01:54：6347完成任务产物独立检查：56月度数值52按展示精度正确、4个CSV覆盖统计错；另566应为省×时段而非501去重时段、1461应为每省配对小时而非4383省小时总量、触底记录月度5/6放置口径需改。HTML10内嵌图片均加载、8anchors目标存在、1280无溢出，但质量未通过，不将覆盖错误扩大成全部计算错误。证据ROOT/outputs/research-round-efficiency/enterprise-question-cycle/thr_99bdb32734caa89ea50d/independent-content-check.{json,md}。最新未部署SOURCE新增assess.question_adoptions，将finding来源问题追加pending目标，严格状态/来源/容量及审计；focused planning_context和显式operation提示、research-method同步。只补发现→行动衔接，未实现兄弟目标并行，无实模/性能改善结论。组合Node80/80 5.3038秒含pinned SDK离线通过、diff通过，backend只读兼容review通过、9Python专项通过，实际adoption状态通过checkpoint/progress/child admission，伪造未提交derived_from拒绝。当前已部署仍6347，旧350.524秒41响应基线不变；未合dev，云端/demo不变。[增量设计](../superpowers/specs/2026-10-19-enterprise-owned-research-cycle.md)。

2026-10-19 01:47：第二次规范rebuild exit0，API/worker同镜像6347fcac9336a35fb7797af99b33f400322b06d4fbf2e36d734f93a0e6438bb5，App5173 ready。新UI线程thr_99bdb32734caa89ea50d / attempt_5ddba49a149157e1实际上传四原文件、一条普通任务指令，17:38:53.562890Z→17:46:22.383417Z完成，448.820527秒（约7分29秒）；终态响应计数59parent/0child/59total，59tools/10failed，不等同token/费用总量。ordering修复后执行恢复，但5个语义研究目标串行，无新followups/subagents；动态研究与性能未验收，产物质量待查。旧350.524秒/ 41响应基线不变，不把本次完成当研究验收成功；取消历史/未知usage保留。未合dev，云端/demo不变。[复测状态](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 01:31：本地576d580e4550c514dcbb4a8462f97f568cd371c87ddaacb74b413771420ab43f规范重建ready/API-worker身份核验通过；新thr_fa0f88ee3f5d2e37e96d / attempt_3af0d87e200af4b9因seq75步骤排序缺陷及时UI取消，78.897642秒/14observed parent/122events，终态17:28:12.265621Z、无active Attempt，无terminal usage，不能计完整成本或成功基线。seq74已commit旧目标settled，seq75新步因旧cycletool未结束被拒，seq76旧toolend后才close。ordering修复已SOURCE冻结：cycle控制tool不阻挡已确认settlement，真实执行tool仍阻挡；精确replay覆盖met/partial/failed，3重叠suite92通过/1.01秒、pyright0/diffclean。二次规范重建进行中（/tmp/enterprise-cycle-ordering-rebuild.log），尚未验新修复image/live。Node最终73/73 5.61秒含actualSDK7脚本离线，App118/tsc等保留独立scope不累加。旧350.524秒41响应质量基线不变，无新质量/性能/成本接受结论。未合dev，云端/demo不变。[中断与修复计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 01:21：本轮SOURCE已冻结待重建实测。Backend185通过/1deselected、6module及pyright0，parent_step_id已按真实tracker含alias投影；App不猜归属。actualSDK新增7场景/5.50秒通过，覆盖发现→reflection/derived followups→替换旧pending→双child实际重叠→综合→报告保存/deliver；模型回答脚本化离线，不能称真实推理接受，勿与既有Node72等重叠选择累加。App最新118通过/5.58秒、tsc通过；实测旧成功答案inner p12px/19.2→16px/26.4（zoom1/无transform），步骤/分支14px、辅助12px，1440/390无溢出，toolbar不变。规范rebuild进行中（/tmp/enterprise-question-cycle-rebuild.log），上次已核验部署仍10ae，新候选身份与实模结果待确认。取消历史/usage未知/350.524秒41响应原基线保留，未合dev，云端/demo不变。

2026-10-19 01:15：发现驱动研究增量已实现SOURCE：pure questions/reflection/derived followups与pending replacement、controller保留产品修复、受grant通用child及真实branch events接实际SDK。Node整合72通过/4.43秒含6actualSDK离线模型，Pack3通过；App118通过/5.67秒及tsc，1440/390离线组件无溢出，工具默认折叠而语义/失败常显，子完成不等于研究验收。stale outputMode/record-assess合并/manual progress冲突已源修复。Backend临近冻结，真实parent step/alias投影整合待确认；前端不猜归属。当前未部署，local仍10ae8afe476d，父待整合/规范重建/真实任务验证。两次取消和未知usage保留；无新质量/速度/成本基线，未合dev、云端/demo不变。[当前计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 00:51：首轮自有cycle真实任务thr_e6861bac615d28e000d2 / attempt_b0e423051217709b已UI取消，至取消7m41.59s，观察64parent/87tools/28failed，无最终usage，不能计完整成本或成功提速。52项数值spotcheck按展示精度通过，但图2裁切丙省与约54%写绝大部分，质量也未接受。resolves合同误解、narrative step阻断接管、product record覆盖导致deliver永久失败三缺陷修复中，修复未部署。用户否定固定read/calc/report为deep research；验收要求发现驱动问题演进、独立subagent分支、综合冲突/缺口后追加研究。复读上游确认漏迁移prefilter问题元数据及questioning驱动下一轮执行；当前adapter不调用上游engine，不得声称完整引入研究能力。先短回归修通再长测；已部署本地仍10ae8afe476d，云端/demo不变。[计划与失败证据](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 00:33：自有enterprise cycle已接实际SDK（SOURCE），不再import旧phase engine；generic child继承grant，native/MCP计划前阻断、inflight barrier、CAS确认后推进、source owner及真实产品active/history隔离已实现。49JS通过含6actualSDK离线模型；整合Python169通过/1跳过（/tmp/enterprise-owned-python-integration.log）；delegated public文件56通过，后续步骤/stages/delegated专项77/78通过，均为重叠范围不得相加。App109通过/tsc通过，partial/failed/limited/cancelled不伪completed。本地规范重建日志末尾ready候选10ae8afe476d，父已核验API/worker/native同镜像且general-pi controller aa4d910e... / state803727ab...与源码hash一致，本地候选部署ready已验证；新UI线程thr_e6861bac615d28e000d2四附件待发送、尚未启动。真实模型质量与整体性能尚未验收，无新速度结论；旧154parent/70tools取消事实及未知usage保留。未合dev、云端/demo不变。[实施与验收边界](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-19 00:07：用户接受选择性复用上游、自有企业研究loop与通用child。旧集成真实任务 thr_bcf52cb2fb396acfee13 / attempt_6d22e8b8bea6a169 已按用户要求取消，观察到154次parent响应/70次工具调用；无终态usage回执，token未知，不写0。旧本地候选镜像40703433d9c896b092a8f4091c78b18b41ef29c957cd9942b1b6a99a75dd3ee7保留失败证据，不重启该任务。当前仅SOURCE：NativeStepTracker保留task_step_error（14测试），Python无进展错误透传（100测试）；JS防空转35测试已过但usage失败保留仍回归中，自有pure cycle仍在实现。整体loop尚未部署/验收，无新速度或质量结论。继续既有CAS/Work/Attempt与真实receipt，禁止第二账本/调度；子工具实时事件尚未接通。详见[接受的loop设计](../superpowers/specs/2026-10-19-enterprise-owned-research-cycle.md)和[实施计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。未合dev，其他环境不变。

2026-10-18 23:21：研究增量已接入实际SDK：pinned阶段引擎、受控child runner与enterprise controller复用既有ResearchChannel CAS/回执及目标步骤，无第二账本。明确仅复用阶段引擎与受控执行子集，不是整套上游扩展。两个HIGH恢复缺陷已复现修复并复审：确定拒绝可纠正、未知回执精确重试、未确认终态不done；JS/Python共用可发布路径策略，prompt/frame/answer采用初始化容量。25项JS与50项Python（general server/executor，NO_PROXY）通过；子工具实时事件尚未接通。本地规范重建及真实同输入比较进行中，尚无新速度/质量结论，保留350.524秒/ 41响应基线。恢复标签不变、未推送；未合dev，云端/demo不变。详见[研究实施计划](../superpowers/plans/2026-10-18-managed-deep-research.md)。

2026-10-18 22:36：按用户要求，在新的研究集成前固定三份本地恢复快照（含当时未提交源码/文档），未移动分支或索引。主恢复标签 `pre-deep-research-20261018-223637` → `83e89e33dbce7b9a36a600b820bc0e4b5991efa5`，实现基底仍为 `15980389`；控制与root快照见下方本地恢复台账。三者均为 annotated 本地恢复引用，未推送，不是发布、验收或部署标签，也未执行回滚。当前优先企业研究质量与整体性能：保留已达标的分析、图表、独立报告、核验及版本能力，以pi-deep-research下层运行、enterprise-research上层策略和通用subagent做增量增强；不得双重调度或把现有实现整套替换。真实基线仍为350.524秒/ 41模型响应，后续同输入质量、人类反馈修订与耗时/轮次/token/失败共同验收；新集成尚未实施或验证，其他环境不变。

2026-10-18 21:57：容量链路已在真实上传首轮走通。local-dev规范重建a8e6c4ca4ded ready，API/worker同镜像、API/原生容量指纹一致。新会话33f695bb实际上传四资料，SHA逐一相符；首轮正常完成350.524秒/ 41模型响应，HTML单文件本地打开9图正常，无外部资源。48原始指标及44公开CSV对应值独立核对全通过；相对488.375秒/77轮基线，此次耗时少28.23%、轮数少46.75%，仅为单次实测。另发简短人类反馈澄清省小时/去重时长与缺数电量，修订不混入首轮提速。最终后端1658通过/138环境跳过；未合dev、云端/demo不变。[容量验收证据](../reviews/2026-10-18-application-capacity-audit.md)。

2026-10-18 21:30：容量修复为研究交付前置。e14a537c模型完成后被隐藏8MiB制品总量阻断（485.115秒/71轮），不能计成功或提速。已实现统一应用初始化配置及前端安全bootstrap、Kernel/工具中立容量参数、保存失败保留与actual/limit错误透传。冻结后端全套1651通过/138环境跳过，App691、Kernel649、Pi88及独立PG验证通过；规范local-dev重建正在执行，真实上传研究交付待验收。未合dev、云端/demo不变。[容量审计](../reviews/2026-10-18-application-capacity-audit.md)。

2026-10-18 研究长链路：真实模型受控请求稳定复现本地转发累计4MiB截断，39.708秒/4,193,456接收字节、无finish/DONE，明确ValueError响应上限；短请求27.19秒正常。已移除SSE累计文档上限，保留截止/取消/非流式保护，并补安全诊断日志。同Work续跑按文件路径选择跨轮最新版本，保留早期图表。103专项含真实PG通过，规范重建进行中；尚未完成新的实际研究交付/性能对照。流量核对：单轮输入1.396万→8.549万token，21正常响应累计106.6万输入token；三次构建明确依赖下载约1.4GB，不把Clash2GB全归于模型。未合dev、云端/demo不变。[完整证据](../reviews/2026-10-18-research-round-efficiency.md)。

2026-10-18 20:08：local-dev最终规范重建b1547560f635 ready，报告目录页内滚动/减少动态效果/下载原SHA实际验收通过，683 App测试通过。研究续跑311bffe1仍失败：437.593秒/27模型响应，明确model_transport，未完成报告；没有提速成功对照，8m08s/77轮基线保留。图片帧超限未复现，最新attempt来源遗漏更早图表及模型连接稳定性待修。剩余分段回归通过，独立测试PG已停止；无活动 Provider任务。未合dev、未改云端/demo。[诊断记录](../reviews/2026-10-18-research-round-efficiency.md)。

2026-10-18 19:50：报告目录跳空白页已在实际基线报告修复验证。srcDoc页内链接绑定预览自身about:srcdoc#，保持空sandbox与CSP，下载原字节不变；s4目标top=-0.203px、App地址不变，平滑滚动成功。8相关测试、683 App全量及类型通过。研究续跑失败的图片事件帧膨胀与同Work保留文件遗漏均已修复，167集成/6阶段资源检查通过；尚无成功优化对照，8m08s/77轮基线不变。658b1c40e187已规范重建ready，含App修复的最终重建仍进行中。make test原997/244 Python和61 issue通过，grid测试fixture补SDK事件接口后59通过，剩余目标继续。未合dev、云端/demo不变。[详细记录](../reviews/2026-10-18-research-round-efficiency.md)。

2026-10-18 19:15：首个优化对照430.943秒/39模型响应后失败，无完整报告，不能计提速成功。末三轮0用量且无工具执行，固定回执model_turn_incomplete，原始模型错误未保存，不能推断具体原因。已补共享失败响应状态与模型未完成/中断流/服务错误/内容拒绝安全分类，122相关测试通过；23Pack/桥接通过（1 PG跳过）、86工具测试通过，doctor/diff通过。含修正的规范重建进行中；既有基线8m08s/77轮及48值质量核对保留，下一步真实自然续跑及新的成功对照。未合dev、云端/demo不变。[完整记录](../reviews/2026-10-18-research-round-efficiency.md)。

2026-10-18 18:58：企业研究真实上传基线确定为8m08s/77轮LLM，下载报告48项核心值独立核对通过。共享Pi执行组织指导与研究Pack适当复核分别实现，隔离镜像补齐固定版本数据分析/中文绘图环境；86工具、36原生、23Pack/桥接通过（1 PG跳过）、doctor及wheel打包通过。local-dev最终规范重建a4939d24ea0b ready，新UI同四附件/同指令attempt_6e231d5068978875正在运行；性能和交付质量尚未验收。用户要求统一工具/环境/skills/MCP能力基线已记入资源设计，完整覆盖仍待实施。未合dev、云端/demo不变。[长任务验证](../reviews/2026-10-18-research-round-efficiency.md)。

2026-10-18 18:14：local-dev ae5797e27d5e完成流式记录/续租开销修复。原两条普通聊天指令经真实页面及文件上传复测为4.255/10.584秒（原7.398/23.740），文字事件23/44且无重复元数据，完整文字与终态回答一致；实际停止223ms及刷新恢复通过。277后端通过（1 PG跳过）、60 App通过，doctor/diff通过。首字等待未改善，单次结果不代表固定提速；未合dev、未部署云端/demo。[诊断与实际验收](../reviews/2026-10-18-general-chat-latency.md)。

2026-10-18 17:56：普通聊天原7.398/23.740秒记录已逐段核对；第二次工具仅0.246秒。真实worker/隔离PG schema无模型重放相同141/484片段，重复事件+逐片段续租/取消查询耗4.140/14.843秒，确认框架串行开销。下一优先修复流式事件与租约检查频率，并验证停止/回放/失败反馈；尚未部署性能优化，local-dev镜像不变。[诊断证据与边界](../reviews/2026-10-18-general-chat-latency.md)。

2026-10-18 17:47：研究提醒顺序修复已在local-dev 18f11b7062e0规范重建。全新UI上传现货CSV，单句业务请求148.4秒交付，自主发现并修正负价时段判断；一句自然反馈约97秒完成精简/口径修订。下载新版六组月度数值独立复算及展开/刷新恢复通过，文件outputs/shared-step-acceptance/spot-brief-revised.html，10157字节。5项提醒与18项桥接/步骤检查通过（1 PG跳过），真实SDK下一请求检查通过。无活动任务；中间标题泛化及重复输出耗时仍待改善。未合dev、未改云端/demo。[实际操作与限制](../reviews/2026-10-18-shared-native-work-steps.md)。

2026-10-18 17:40：修复同批goal回执误清资料观察提醒的顺序问题，5项提醒测试及真实SDK下一请求检查通过，18桥接/步骤通过、1 PG跳过。local-dev规范重建18f11b7062e0 ready，API/worker同镜像。新页面实际上传spot-prices.csv（1.4MB），单句普通业务请求6a46ee42正在thr_de0d0d76457de53c00d9运行；不要重建或重复发送。已显示结构检查、月度计算、图表与HTML生成的具体工作目的；首个进度参数拒绝后自主修正。交付与独立数值核对尚待完成。未合dev、云端/demo未改。

2026-10-18 17:25：第三轮普通反馈76c5811b用24.7秒补回模拟声明，公开目的与逐字核对观察可见；实际下载diff仅声明及样式，9条事项不变。唯一未标用途HTML/PDF直接显示“生成文档”，不提升为已验收交付；112 App及类型、刷新直接入口/无溢出通过。最终local-dev规范重建dbc5abf08dbd ready，API/worker同镜像，无活动测试任务。最终文件保存在root outputs/shared-step-acceptance/memo-short-notice.html。未合dev、云端/demo未改；部分轮次通用标题、公开记录稳定性和聊天延迟仍开放。[完整验收](../reviews/2026-10-18-shared-native-work-steps.md)。

2026-10-18 17:17：研究公开记录改为开始/首个工作结果/工具失败触发，移除8次调用门槛，规则由Domain Pack持有；进度参数拒绝给出安全的修正说明。local-dev规范重建643d6534905d ready。真实新会话上传会议记录77107fa5完成，公开目标/核对观察可见；自然精简3b9b9264用23.9秒交付新版HTML，5个原生调用全成功、首步骤具体标题、刷新恢复通过。3提醒+19工具+86后端+18桥接/步骤检查通过（1 PG用例跳过）。每轮观察完整性、泛化标题与聊天延迟仍待改善；此前遮挡判定经正常悬浮点击证伪，无需CSS修改。未合dev、云端/demo不变。[共享研究过程验收](../reviews/2026-10-18-shared-native-work-steps.md)。

2026-10-18 16:34：共享步骤与失败反馈local-dev规范重建ready，API/worker镜像75cdcaaf916d。真实聊天5247aeae完成，研究d94eae6e沿用上传会议记录、只一句自然续做即43.8秒交付HTML；6个原生轮次、5/5工具归属及刷新恢复通过。缺组件原因能明确回传，失败/取消不再生成虚构核验阶段。151后端+26worker+23RPC、110App/类型检查通过。研究本轮未发公开工作判断，标题仍泛化；底部按钮被输入区遮挡亦待修。未宣称完整过程可读性、延迟改善或整体稳定；未合dev、未改云端/demo。[验收与限制](../reviews/2026-10-18-shared-native-work-steps.md)。

2026-10-18 16:24：通用聊天/企业研究已补齐原生执行轮次与公共工作记录到共享Harness步骤的传输及App分组。首次真实上传复测暴露隔离镜像缺少Kernel包，失败记录保留；改为复制同一无依赖事件投影模块，实际隔离容器导入通过。新增可操作的缺组件错误提示，失败/取消不再虚构核验完成；151项后端、26项worker、23项RPC及110项App/类型检查通过。含错误反馈的最终规范重建与真实操作复测仍进行中，不能计验收。实现仍model-decision未合dev，云端与demo未改。[共享步骤修复](../reviews/2026-10-18-shared-native-work-steps.md)。

2026-10-18 15:18：成果阅读工具栏统一为单行，普通侧栏与展开阅读共用紧凑布局；外层展示区控制仍独立。目录为浮层，388px 侧栏及展开状态浏览器检查通过，19项测试与类型检查通过。local-dev规范重建ready，镜像ba849478，未合dev，其他环境不变。[阅读布局校验](../reviews/2026-10-18-product-reading-layout.md)。

2026-10-18 14:56：真实上传研究两轮验收通过。新会话thr_36dbeb15686568c7a3e6上传4份原始资料，普通请求5480ae54在5m17s交付报告；自然反馈4e460a12在3m50s完成图7及负价时长口径修订。新版101989字节、9内嵌图/11表，无外部依赖；采用同一任务交付v2、刷新恢复及重新下载SHA一致通过。最终事件3238，无活动任务。当前local-dev仍e8897449，外网关闭；195项通过/15项跳过，未合dev，未更新其他环境。运行环境分析库准备、进程丢失恢复及超600秒真实任务仍未验收。[完整记录](../reviews/2026-10-18-research-chain-repair.md)。

2026-10-18 14:37：研究应用预算、进度确认分页及失败原因回传已规范重建至local-dev，API与三个worker同镜像e8897449f5c3083d5e3f4597d019f3907456e33efc5e75b3fc99ad290834058e。195项通过、15项PostgreSQL变体未执行；实际HTTP覆盖300事件无丢失。企业研究预算由应用配置为1800秒，通用600秒。页面实际上传四份原始资料，以单条普通请求启动5480ae54，尚待报告交付验收；外网关闭。未合dev，其他环境不变。[研究链路记录](../reviews/2026-10-18-research-chain-repair.md)。

2026-10-18 本地存储收敛完成：`.worktrees`由24个减至4个（model-decision、dev-macos-ci、demo-baseline、research-model），其余20个经逐文件归档校验后移除，保留Git恢复引用与未提交改动。项目由最初185GiB降至约30GiB，系统可用约182GiB。历史构建包只留当前交付ZIP，另移除124个无容器使用的历史镜像；API ready、App HTTP200。归档位于主工作区私有`.capstone-agent/worktree-archives/20261018/`。研究预算/分页修复仍未部署。[清理与恢复记录](../reviews/2026-10-18-local-disk-recovery.md)。

2026-10-18 磁盘恢复：项目原占185GiB，已校验保留7份正式离线包并移除52.94GiB重复镜像tar；清理8个闲置干净worktree的虚拟环境目录31.57GiB（硬链接不等于实际释放量），保留全部源码、会话和上传/成果数据。项目占用已降至约100GiB，系统可用约77GiB。两份零字节技能快照已隔离保留并重建；API ready、三个worker及原生执行器均healthy。重建前新增可配置20GiB空间预检，低空间拒绝验证通过。研究应用预算/失败提示/事件确认分页已改源码，尚未重建部署。详见[磁盘恢复记录](../reviews/2026-10-18-local-disk-recovery.md)。

2026-10-18 13:31：新研究24d61c76因固定600秒预算失败；28个文件（含105618字节HTML）已保留但未完成交付。发现进度128条累计封顶造成后续工具不可见；任务寿命和持续记录协议仍待修复。可信服务连接mark网络修复再增14项通过，最终规范重建及5174复验通过；不能将局部传输修复标为研究链路验收通过。

2026-10-18 13:19：本地最终规范重建ready，镜像6ba8c13658797164299430a774e4b540fbd44d325ca7b3a31b6b656e323dba23；160项检查通过。四文件实际上传研究24d61c76正在执行，交付尚待验收。修复控制回复网络规则、同任务与同成果传输重试，保留取消后过程文件。外网关闭。磁盘满导致OrbStack退出后已恢复，仅清理可再生成缓存；其他环境源码未改。

2026-10-18 13:02：研究2f81194e原生完成但成果传输失败。已确认控制服务大响应被nft规则阻断，精确reply规则修复后实际115018字节报告可读取；外网仍关闭。新增成果传输重试与明确失败分类，135项检查通过。规范重建遇OrbStack服务退出，正在恢复，候选尚未完成本地部署及真实交付验收。其他环境未主动更新。见[研究链路修复](../reviews/2026-10-18-research-chain-repair.md)。

2026-10-18 12:45：短通信超时现进入原任务重连，不取消研究；137后端和19工具检查通过。上一轮7f6fa94f仍因连接超时失败，单纯调大秒数的方案已纠正。当前规范重建镜像0540d241bfcef9719ff40ee0d71806e9c475477a94e53fb00ef3ab89f838c604 ready。新会话thr_4a5f82035f79affd96c6实际重新上传4文件，attempt_2f81194ef82d5ec3正在执行，尚未验收交付。其他环境未改。见[研究链路修复](../reviews/2026-10-18-research-chain-repair.md)。

2026-10-18 12:02：最终规范重建ready，API/worker同镜像c9cf89e58442fc97d124d7506e92890a95d6a78293d3de1bd80f665678c9a4ad；包含成果切换下载绑定修复。报告预览与刷新恢复再次通过，无活动测试任务。外网仍关闭，其他环境未改。

2026-10-18 12:00：附件实测研究两轮完成：首轮52.8秒/11工具生成HTML，自然措辞修订37秒/7工具完成，无再次追问。下载核对四张表与原版完全相同，修订版SHA a139e19cf8613ace742058f264754bed0f39ad30e5debf8aee3dda18b0f501f5，刷新恢复通过。发现并修复切换成果时短暂保留旧下载链接；新增7项通过，App累计55项。先前异常取消根因仍待定位，不计整体稳定性完成。详见附件review；其他环境不变。

2026-10-18 11:54：附件草稿与技能选择本地修订已验证。真实选择文件和拖放、刷新恢复、逐个删除、发送时原子关联通过；发送前上下文为空，接受后仅选定CSV进入上下文。126项后端（含独立PostgreSQL）、48项App及类型检查通过。规范重建API/worker同镜像b453261e19d73984fd5da8a8082d6b38d9a5be8ce9d9141166b7c58afe2c9965。Anthropic explore-data固定版本已真实加载并生成报告；自然修订曾被链路取消，续跑才交付，稳定性未验收。已新增有界失败原因输出，78项相关检查通过。技能保留原名，选择数收入工具栏；用户安装入口未实现。当前真实上传研究验证仍在执行，未合dev、未更新其他环境。见[附件草稿](../reviews/2026-10-18-draft-attachments.md)及[技能实测](../reviews/2026-10-18-research-skill-live.md)。

2026-10-18 07:44：外网开关本地验收通过。最终规范重建API/worker同镜像02bd859bb90716902c4fd66c5520836fad6abce7304072c2c587fb80105fa2c0；页面小灯开启、刷新保留、关闭通过。真实UI自然指令抓取example.com，attempt_9a1f723460d8fb5f完成，持久化工具观察含HTTP 200与HTML标题。现已通过小灯关闭外网，无活动测试任务。35项后端、7项App及类型检查通过。外部研究技能安装/使用、其他宿主检索通道仍待验收；未合并，其他环境不变。 见[外网控制验证](../reviews/2026-10-18-external-network-control.md)。

2026-10-18 06:18：修复SDK中间结束事件过早截断恢复，以及研究查询nullable参数契约不一致；规范重建65b2ff8f ready。真实ZIP研究经普通续跑生成独立报告，再通过引用报告与自然反馈完成修订；下载、9内嵌SVG、原8图几何保留、任务交付v1及刷新恢复已验证。前两次失败保留。77项后端、17项研究工具、97项App及类型检查通过。进度提交仍不稳定，语义失败状态传播待完善。未合并、其他环境未更新。见[真实资源分析记录](../reviews/2026-10-18-resource-analysis-live.md)。

2026-10-18 05:11：文件拖放与多文件顺序上传共用原上传链路，真实浏览器拖放已写入API；25项定向检查通过，本地08ac005a106ad28e085f5265b26276f9033b88ef8aa27fc40b18a0f21462517c ready。GB分析仍被任务输入tmpfs与记录配额耦合阻断，下一步分离存储；见[拖放验证](../reviews/2026-10-18-resource-drop.md)。未更新其他环境。

2026-10-18 05:02：修正运行中预览的工具调用折叠标题继承大字号。改为独立共享选择器，运行/完成两分支浏览器计算值均10px/15px；95项App测试及类型检查通过。本地规范重建9501e9252c4c21dff2560a7cd6f79a9bb1b27736d51a0079342be2be0657bddc ready，未更新其他环境。

2026-10-18 04:39：原生工具操作/返回摘要真实调用及刷新恢复通过；后端73项、App95项通过。最终规范重建08ac005a106ad28e085f5265b26276f9033b88ef8aa27fc40b18a0f21462517c ready，容器内受保护配置隐藏检查通过。未合并、未更新云端；GB资源分析仍未验收。见[工具记录](../reviews/2026-10-18-native-tool-activity.md)。

2026-10-18 04:30：区分研究/聊天开场，引导与过程字号已调整；原生工具新增有界脱敏操作及返回摘要，绑定原调用。后端72项、App94项通过。规范重建发现资源暂存目录位于只读根路径，已移入受保护持久化目录；修复重建与真实调用验收进行中。尚未合并或更新云端。见[工具记录](../reviews/2026-10-18-native-tool-activity.md)及[阅读调整](../reviews/2026-10-18-session-guidance-process-reading.md)。

2026-10-18 03:32：真实浏览器在独立企业研究会话上传1,077,936,128字节文件，56%暂停、刷新后重选原文件续传完成；服务端SHA与本地一致，刷新后上下文目录可见资源v1。上传入口已接分片进度/暂停/续传/取消，25项相关测试和类型检查通过。规范重建91d65912478d ready。当前只完成存储与恢复；按资源引用接入隔离执行器及按需分析仍待实现，不计GB分析验收。未提交、未合dev，其他环境不变。

2026-10-18 03:10：顶部导航与会话标题合并，统一研究会话状态栏；输入工具合为一行，历史整理收入设置。1440/768浏览器检查无横向溢出，工具栏28px；类型检查及110+29项相关测试通过。资源协议已实现分片、恢复、取消与哈希校验，真实HTTP+PostgreSQL+临时磁盘完成1,077,936,128字节上传及重启恢复（19.19秒，峰值RSS441810944字节）；40项后端检查通过。尚未接通GB浏览器上传及智能体按需读取，不能计完整资源验收。增量未提交、未合dev，云端和用户环境不变。

2026-10-18 02:37：自然反馈修订4ea5fe09正常完成约2分45秒，报告125187字节，7张原图逐字节保留；界面采用任务交付v1并刷新恢复通过，会话标题随交付更新。容量与拒绝反馈修复已在local-dev 3f6b5431b57c验收。详情记录字号及折叠锚点实测通过；GB资源接入、跨类型组合和dev集成仍未完成。

2026-10-18 02:33：修复四份原始资料加成果引用被错误容量限制拒绝的问题，拒绝反馈保留草稿；local-dev规范重建3f6b5431b57c ready。自然业务反馈修订已入列，尚未验收结果。成果区内边距、展开锚点及详情记录阅读字号已修正；后端23项、前端拒绝回归通过。未合dev，GB资源链路仍待实施。

2026-10-18 02:01：真实界面上传后，原始请求中断；自然反馈“请继续完成，先给我一版能看的”续跑正常完成4分53秒，生成7图6表独立HTML报告，右侧预览及文件哈希核对通过。尚未验收后续修订、任务级采用及GB资源链路。指令悬浮预览新增真实状态/耗时，18项专项通过；仅主要输出自动展开。见[自主交付记录](../reviews/2026-10-18-research-autonomous-delivery.md)。

2026-10-18 01:47：当前重点为 enterprise-research 自主研究及自然反馈修订。local-dev镜像a9ed9d26b6ae ready，修复Pi制品模块打包遗漏和前端旧512KiB上传限制；已通过界面上传4份原始资料并发送一条普通业务请求，正在验收。初稿允许不完美，后续采用用户可提出的自然反馈，不用外部操作步骤代替自主推进。成果入口与分组已调整；文件存储容量与上下文预算分离待实施。见[自主交付记录](../reviews/2026-10-18-research-autonomous-delivery.md)。未合dev，云端/用户试用不变。

2026-10-18 00:00：修订报告及9图已保留，61天指标独立核对通过；采用为任务交付v1后，规范重建、刷新恢复和真实后续引用通过（26.7秒、9次工具调用）。长分析仍在600秒截止，未计正常完成。当前API/worker同镜像d39d3ac86bb2。见[验证记录](../reviews/2026-10-17-enterprise-research-demo1-live.md)。

2026-10-17 23:40：Demo1相近合成样例已实际生成报告、9张图和指标文件，62项月度数值核对通过；报告修订续跑仍有运行中断，尚不计完整验收。共同链路已修复RPC累计事件膨胀、HTML/SVG预览、跨镜像文件恢复和统一文本类型接入；本地正在更新故障分类并复验。见[真实验证记录](../reviews/2026-10-17-enterprise-research-demo1-live.md)。全部为15980389加未提交增量，未合dev，云端及用户环境不变。

2026-10-17 22:30：企业研究真实连续文件任务已走通：读取任务交付v1、生成修订报告、保存v2、刷新后引用v2生成新摘要；实际研究状态更新至3/4。三处容器启动接线阻断已修复。local-dev规范重建ready，API/worker同镜像bdae9325a9fb，来源15980389加未提交增量，未合dev。当前按真实链路走通优先推进；电网默认研究循环内Pi委托仍待接入，不宣称全部应用完成。见[真实验证记录](../reviews/2026-10-17-enterprise-research-live-continuation.md)。其他环境不变。

2026-10-17 19:46：过程制品纵向切片已接本地：账本目录保留完成/失败/取消/中断，支持历史结果恢复、原指令定位、下一轮显式引用；系统执行记录仍在侧滑窗。侧栏覆盖菜单无法收起已修复，关闭按钮/外部点击/Esc真实浏览器通过。48项后端、38项App及类型检查通过；真实IEEE39历史引用追问16.4秒完成，无重新潮流。规范本地重建完成，API/两worker同镜像6cb847e4cd71f875f6bf37b7e2d59fd631a3e78d3260c43ec7147d855a553c33；来源15980389加未提交改动，不是纯提交构建，未合dev、未变更其他环境。任务级交付请求、版本与跨任务支撑关系仍待完成。 见[持续会话计划](../superpowers/plans/2026-10-17-continuous-work-session.md)。

2026-10-17 17:48：工作台候选15980389已实现Pack发布的任务结果集合、核查侧滑窗与阅读控制修订；31项后端投影检查通过，App旧制品断言已按新契约修正并通过定向回归，构建通过。规范本地重建进行中，未合入dev。会话类型/工作对象及左栏顶部重设计已确认，入口持久化待实现。PR #54 macOS检查已通过，PR仍OPEN。

2026-10-17本轮已获local-dev真实Provider验证授权。00a8cd85普通问答、IEEE39计算及连续追问三轮通过，刷新可恢复；PyPSA附加试验发现静态负荷与时序需求混淆，未计通过。effc9ccd在所属Authority/Pack修正有效负荷摘要及调度语义，126项PyPSA回归、类型检查与独立评审通过，正在规范重建后复验。共同基座c9e57152已修复native父链，1394项后端及23项真实PG通过，未部署；以下较早“RPC尚未通过”是历史记录。

2026-10-17用户纠正交付标准：新建任务即会话，两个入口仅预配置ApplicationProfile；发送即统一执行，必须完整复用成熟对话功能。a8b4e578仅为内部基座候选，简化界面及保存/开始流程验收已撤回。PR #50转草稿、旧CI已取消；native改动保留待续，RPC父链尚未通过；当前先适配成熟电网对话并回归原样例。同一Harness自主选通用/专业/组合能力，不设应用模式硬切换。研发改为macOS门禁，main/Linux用户发布仍双平台，CI政策PR #51已合入dev a8caeff2，macOS治理CI1分46秒通过；合并树与a14169aa一致。

2026-10-17 PR #48已合入dev d86cc4ef，合并树与受检ed0e2e19一致。CI38930597623双平台shared-agent通过（Linux5分7秒/macOS8分4秒）。运行源码e58ef9a4：v2 Work账本与无模型任务保存；独立任务页已撤掉，改用既有对话组件及定稿布局。后端1427项、App537项与重建同源通过，已集成；两条应用准备分支已快进同源。持续执行及完整工作台仍未完成。

2026-10-17命名已接受：`enterprise-research`（企业研究与分析）与`grid-analysis`（电网分析与决策）。前者缺省内网资源、公网检索关闭，可选增强显式启用；后者复用pandapower/PyPSA专业资产。Profile装配待实现，应用分支仍准备中，分支引用保持不变。


2026-10-16共同基座PR #46已合入dev9eb84a34，合并树与受检cb08ef92一致。CI38916542829双平台foundation通过（Linux8分49秒/macOS10分22秒）；按需准备保留完整Profile与授权，native无需电网模型。local-dev源码20226bf0同源及实读Pi资源验证通过。生产Profile持久化、v2、无模型前端与持续执行仍待实施。[切片报告](../reviews/2026-10-16-application-pack-selection.md)。

2026-10-16共同基座PR #41已合入dev85b6706f，合并树与受检08556cc2一致。模型无关Work研究身份及开发CI分层已集成；Linux/macOS CI38898130414分别6分4秒/6分3秒通过。旧38894817486已被替代取消，不计验收。生产Profile/Thread v2/前端仍待接入，两应用线保持准备阶段。local-dev精确源码055a335f，其他部署不变。

2026-10-16共同基座Task 2首个切片已集成：055a335f增加模型无关Work身份、研究保存/恢复及Harness内部投影；44项身份/研究测试、1332项后端测试和独立评审通过。生产Claim、Profile、Thread v2与前端入口未接入；两应用线仍准备中。[切片报告](../reviews/2026-10-16-work-research-identity.md)。

2026-10-16控制同步：PR #37双平台CI38886499201通过并合入34cf695e，三条研发分支已快进同源。顶部三线卡片显示生成时实际分支HEAD；图中重要产品合并节点不冒充最新分支头。每次合并及应用分支同步完成后，重新生成并检查本地推进图，再报告对齐完成；生成快照的提交时间与分支HEAD分别记录，不为快照自身反复创建控制合并。

2026-10-16共同基座Task 1已通过PR #36合入dev d8fe6e27：精确711f06a8的Linux/macOS CI38881419651通过，合并树一致。执行接缝与既有基线验收完成；下一阶段为Task 2身份/Profile及前端最小入口，生产持续执行仍待Task 3。local-dev运行源码62f44366（构建711f06a8）已规范重建并核验；两条应用线仍准备中，main及用户/云环境不变。下方较早摘要保留历史，不覆盖当前表格。

2026-10-16已接受共同基座同时服务对话和企业自主执行：三个工作包分别控制共同修复增强、对话维护和企业执行研发；后者含企业研究与分析、电网分析与决策两类可组合形态。设计已接受，实施及各应用验收待推进；发布与部署不变。

2026-10-16图示修订：按祖先层级排列发布与合入来源，保留dev第一父节点主线；分开入边、出边与部署引用端口，检查连线交叉及穿卡。

2026-10-16主线收口已合并：对话应用进入main发布维护，企业自主执行沿dev推进。
原Pi分支正在验证并准备PR，尚未合并。见[收口设计](../superpowers/specs/2026-10-16-main-dev-convergence.md)。

2026-10-16协议细化：[迁移/命令/检查来源](../superpowers/specs/2026-10-16-enterprise-protocol-decisions.md)
已写明新旧wire、对象CAS、答复排队及暂停语义。Pi工作树doctor、43项既有协议/研究测试、SDK离线探针通过，
见[前置基线](../reviews/2026-10-16-enterprise-protocol-baseline.md)。未改运行代码；完整执行桥与业务验证仍开放。

2026-10-16执行约束修订（已保存Pi本地f4369eca，未推送）：[持续推进审查](../reviews/2026-10-16-enterprise-progress-constraints-review.md)
将缺资料、未知动作、上传和检查失败按依赖局部处理；启动不要求全部输入就绪，检查建议不自动升级为硬门槛。
状态矩阵与实施计划同步；运行代码、Git节点和部署身份不变，实际恢复与业务推进仍待实施验证。

2026-10-16边界复审（已保存Pi本地f4369eca，未推送）：[审查记录](../reviews/2026-10-16-enterprise-scenario-boundary-review.md)。
Demo1/Demo2仅作外部实例；改为可扩展视图、原生输入协议及按需交付检查，解除新增示例求解能力与框架门禁绑定。
架构基线确定，实施契约修订中；前后端协议迁移、命令状态映射和检查来源已细化，运行验证仍开放。
本轮仅文档，Git节点为f4369eca，运行源码、部署及既有验收身份不变。下方定稿记录保留为历史。

2026-10-16设计定稿v1：[统一组织与资产复用](../superpowers/specs/2026-10-15-enterprise-design-final.md)
及[实施计划](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)补齐R1–R7的设计交付。
固定SDK离线探针、严格语义schema/状态检查、11712条外部合成数据核对、七类交互状态检查通过。
复用现有Thread/worker/研究控制器/专业前后端，取消平行Work控制面；运行实现和真实业务验收仍未开始。
下方未提交记录为定稿前的演进记录，精确设计提交以Git节点为准。部署身份不变。

Demo2拓扑调整（未提交设计）：复用现有NetworkView导出的IEEE-39电气拓扑，39母线/46支路；支持缩放与平移。记录拓扑与合成分析示例分离，未叠加虚构结果。[来源说明](../design/ieee39-recorded-topology.md)。

Demo2设计补充（未提交）：场景/候选切换联动网络、负载率、电压与验证记录，约束修订后旧结果失效；桌面与手机交互、刷新恢复和合成SVG导出检查通过。仅设计原型，无专业计算、运行实现或部署变化。

设计工作区补充（未提交）：[执行与成果契约](../superpowers/specs/2026-10-15-enterprise-execution-contracts.md)明确通用任务协议、恢复边界及Demo1专业图表验收；原型加入本地会话保存、模拟进展和合成图表的数据查看/SVG导出。此项不改变Git节点、运行或部署身份。

当前设计提交：Pi本地f4369eca8cecc4d73aef7ef89676021e892c75cb（未推送）保存统一组织、局部失败推进与v2协议决定：Demo1报告、Demo2模型/决策、普通对话共用框架；运行源码仍等同98e7d0e。设计文档检查通过，不代表运行实现。[设计契约](../superpowers/specs/2026-10-15-pi-enterprise-execution-design.md)。

历史Pi方向（2026-10-15）：Pi分支已通过保留历史的合并98e7d0e5959a810b7ee3b16f862e4f2f3131f8ac接入dev f209fb1。旧38e19db保留为archive/pi-before-dev-baseline-20261015；本地代码与独立审查通过，尚未合入dev或部署。用户要求从最佳架构讨论独立通用的长程组织能力；已确认统一Pack治理、Pi生态与长程自主组织结合，Demo1作为通用能力验收案例，不开发专用业务接口。[适配验证](../reviews/2026-10-15-pi-dev-baseline-adaptation.md)；[核心讨论](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)。

历史控制核对（2026-10-15）：dev已通过PR #29正常合入f209fb18d7abb122b689e1b1a52c54fa13bf5371；Linux/macOS CI38728722421均SUCCESS。相对f300d1f，packages无差异，仅验收文档及控制工具变化。App5173实读f209fb1、dirty=false；后端仍为已验证f300源码及6c616058镜像。修复和验收文档分支已关闭。e2原包、19173、cloud-dev和两个demo不变。下方f300 App记录为重建时的历史验收身份。

当前工作：PyPSA派生结果投影和AC调度输入两项修复已实现、独立审查及针对性检查通过。精确候选c638e0992e49d300e760e89d07aff63ef6eca1c5在Apple ARM宿主的Linux AMD64模拟环境完成原区域三轮及补充AC-only第4轮；没有重新dispatch，5个operations投影completed且模型修订/证据正确。南部机组第3时段增量9.999984503 MW，最大AC残差约0.00004649 MW，小于0.01 MW。PR #28的Linux/macOS required CI run38723131332全部通过，已正常合入f300d1f375ef20af005840a60af47b5e33ea62e8；root dev已快进，packages与受检c638完全一致，local-dev规范重建exit0、ready通过；API与双worker同镜像6c616058e643，各1060个受管后端文件SHA256等同f300；镜像源码标签仍development，未将该标签冒称精确提交；App5173为f300、dirty=false；候选已停止，数据保留。回答文字仍有“+5应为+7.5”的算术问题；source-modeling投影仍未实现，不称所有回答或所有Pack通过。e2交付包不含这两项新runtime修复，原包和校验值不变。执行[后续计划](../superpowers/plans/2026-10-15-pypsa-runtime-followup.md)，见[限定实测报告](../reviews/2026-10-15-pypsa-runtime-followup-verification.md)。

2026-10-15更新离线包已交付：精确源码e2eaee2403cb6d780b3f7564da86e0d083890673，根runs/user-local-offline/capstone-delivery-e2eaee2含归档、同名.sha256及README.md三文件；归档1368607944字节，SHA256为9d7c3b215b9c45631bf3142aaad8f8066ba43831380b43b2ccf8146ee1eebfe7。新README默认pandapower IEEE39，PyPSA清单在末尾可选说明；旧7c已撤回、不可交付，证据目录及原校验值保留。新包12项内部SHA与源码检查通过，runtime packages相对28020aa无差异，可复用已记录的handoff/dispatch限定实测证据；29377单次新安装及ready检查通过，六角色均linux/amd64，API与双worker同e2源码镜像；检查后正常停止并保留数据。本轮按用户要求不重跑全量测试或Provider；公开投影与AC第3时段一致性两项仍开放，不声称完整业务验收。

2026-10-15旧7c包曾交付后撤回，现不可交付：精确来源7c1976659a46fdf3f19abd565a0198bb60a0b8cd，目录为根runs/user-local-offline/capstone-withdrawn-7c19766，原归档、README及SHA256保持不变。完整安装、重启、重复安装、数据保留和九请求/独立回放检查通过；这些链路检查不等于所有业务样例通过。7c的区域样例没有实际调用operations.dispatch，调度业务失败保留。README原文1–9已用OPENAI方式完成运行记录，10–12未运行；12的完整发电N1研究及排序仍待验证，不宣称全样例通过。

PR #27在来源7c的Linux/macOS CI run38700786813全部通过后，正常合入dev37529efa2f0b0e10f641a65706b330b1d94255af。root dev已快进f300d1f，local-dev规范重建及真实源码核验通过，运行来源f300；local-dev现为f300，其余三个部署及19173用户安装保持原来源。验证环境是Apple ARM宿主Docker中的Linux AMD64模拟运行；用户取消VM/cloud验证，原失败记录保留。独立fix/user-local-network-view分支文档收据6064103；交付冻结源码e2eaee2（runtime packages同28020aa）：61a418d图场景/相机修复已推送，未建PR或部署；28020aa公共Pi handoff schema修复16项合同/82项检查及审查通过；ce47532默认IEEE39/可选PyPSA文案54+5项及审查通过，分支e2eaee2已推送，未PR或部署，均不在已撤回7c包内。独立29375候选使用AMD64后端28020aa与App7c，原三轮OPENAI实测handoff/dispatch通过：基准与增长目标1300/1900，均optimal，两次AC校验均converged。第3轮4个operations公开投影不可用，AC第3时段与调度增量一致性待查，不宣称PyPSA整体通过。候选已停止，0运行容器，数据保留；四部署不变。见[限定验证报告](../reviews/2026-10-15-pypsa-handoff-verification.md)。见[验证记录](../reviews/2026-10-15-user-local-offline-verification.md)、[设计](../superpowers/specs/2026-10-15-user-local-offline-design.md)及[计划](../superpowers/plans/2026-10-15-user-local-offline.md)。

2026-10-15当前增量：PR #23经Linux/macOS检查正常合入dev b7e68dd，local-dev已规范重建同源。user-local标识、Git版本选择、capstone.sh共享数据管理及兼容发布门禁已交付；精确合并源码双架构镜像完成匿名拉取、旧数据升级/读取/报告证据回放、重启、浏览器和兼容回退验收，公开安装包下载/校验/启动/管理实测通过。新版本user-local-b7e68dd与受管旧版user-local-7832134已公开；原用户安装和数据保留，cloud-dev/demo未改变。

2026-10-15 原版交付记录（历史）：无源码试用实现经PR #22双平台检查正常合入dev7832134，local-dev已规范重建；四类精确摘要镜像及最终七文件包完成双架构验收并公开发布。注释标签dev-trial-20261015-7832134指向实际冻结来源，公开install.sh已实测下载、校验、安装及自动启动。默认目录~/capstone、端口19173，与开发5173/demo15173隔离；成功提示地址、配置及四条运维命令。实施分支已关闭、数据与恢复引用保留；用户LLM/业务试用待验证，cloud-dev及两个demo不变。

2026-10-14 当前：自主智能体独立登记为 `autonomous`，十二项功能与验收明细已对齐。
PR #18已正常合入dev，最新开发基线faa6af9；候选2b6ae7b双平台PR和完整发布门禁通过，合并提交的完整Git树与其一致，合并后dev双平台门禁也通过。
local-dev、local-demo和cloud-demo均已部署faa6af9；cloud-demo三注册用例九轮、报告证据回放与原Thread恢复通过。local-demo三角色运行身份与已验证local-dev一致，六个原Thread及事件序号保留；两个demo均完成三用例九轮和报告证据回放，正式标签demo-20261014-2028-faa6af9已推送并核对。
cloud-dev保持24d9a32。主图突出当前活跃节点、四部署来源、实际在研分支和重要云部署/大分支合并；普通中间提交保留在历史详情。
下方较早日期的摘要保留历史依据，不覆盖当前环境台账与本包功能明细。

2026-10-12：PR #14候选bc08169精确双平台CI通过，已合入dev6ff7094形成新开发基线。local-dev已同源重建6ff7094；Pi38e19db及Research Model2b0b0a5接入该基线并完成适配。真实复验出现一次普通请求误路由，失败保留；代码集成不等于整体业务验收，未新增本地验收标签。

原1013dd2及更早修复只保留历史证据，不再作为当前验收依据；预热、任务编译、覆盖判定、回答重写和增强复用均已撤回。PR #13已关闭；PR #14合入后关闭恢复分支，精确来源及旧候选归档保留。main、demo及云端未更新；Research R1尚无代码。

更新日期：2026-10-12。当前登记范围包含基线一本地验收、基础修订、全部现存分支进展及未提交存储工作；云端未更新运行版本。

main保持723b8e8发布快照；dev经PR #11/#12治理集成后，PR #14恢复基线合入6ff7094。B2标签仍是不可变历史记录，不能认证已撤回的回答闭环。local-dev使用6ff7094，local-demo及云端保持ed2524f。两实施分支已接入新开发基线；R0原始记录保留，R1尚未实现。

当前全局记录以dev为准，main副本是发布快照。功能、修复、文档与治理PR面向dev；发布PR面向main。实验保留原始证据，按范围整理后集成，不能批量合并。两条永久分支禁止强推/删除、要求PR与原两平台Actions检查、0人工审批；管理员应急绕过仍保留，本次未使用。dev文档/治理按范围检查，未知改动走产品回归，main发布集成走完整门禁。详见[已批准设计](../superpowers/specs/2026-10-11-dev-integration-design.md)和[实施计划](../superpowers/plans/2026-10-11-dev-integration.md)。

本文件是固定、持续更新的分支、公共修复、基线和发布台账。每次建立分支、合并、验证、发布或回滚，都更新对应条目；验证证据链接到原始报告。部署边界以[开发与发布生命周期](../architecture/capstone-development-lifecycle.md)为准。

main轻量保护已开启并回读核验：PR＋GitHub Actions两平台检查，审批数0，不强制追平main，禁止强推/删除；管理员保留应急处理，小石无常规绕过。现有PR等待CI，不增加本地迭代门禁。收据：`runs/task-answer-closure/main-protection-readback.json`。

推进控制双向对齐是默认交付流程。代码、分支、PR、验收和部署变化必须更新图；通过图确定的范围、归属、顺序和完成标准必须同步到所属设计、实施计划、总任务清单和实际工作分支。不能只改图后报告已对齐；不得以计划更新冒充代码已实现。Pi 的完整业务上下文与数据共享已归入其设计及 Tasks8–9；统一回答增强仍在独立分支。

视觉标识固定：本地部署用浅绿底色，云端部署用浅橙底色，main发布节点保留浅蓝底色；部署边框和环境名称略突出。精确部署提交号及dev/main工作线前缀保留，前缀不表示部署了分支最新HEAD。节点、环境名称、验证状态和图标均保留，不能只靠颜色区分。主线用较粗深青实线，分支用紫色曲线，部署来源引用用细虚线；统一使用小型开放箭头和边框外留白，端点按实际卡片边界计算。

以 dev 工作区中的本文件为当前台账；main副本为发布快照。功能分支内的副本可能较旧，操作前须读取 dev 的最新版本；合并时不能用旧台账覆盖当前记录。

## 项目推进控制图

布局以两侧视觉均衡为准：共同基座及应用研发节点优先放在dev右侧，结合节点高度、部署卡片和留白调整整组位置；不为固定左右分类造成一侧拥挤或大面积空白。布局调整不改变Git祖先关系或部署来源。

可见Git节点只保留必要和重要的主轴基线、分支交付点与实际部署来源。
部署来源节点与其他Git节点使用同一祖先图，不建立独立的来源卡片链。
当前自主智能体链为dev6ff7094 → 24d9a32 → 94349e6 → bfb2e83 → bd2a200 → 07d618a → 2b6ae7b；
Pi38e19db从dev6ff7094分出。所有可见Git节点从共同基线可达，不得孤立。
中间提交可在主图压缩，但真实祖先关系与历史详情必须保留；压缩连线不声称直接父提交。
四部署分别从其精确Git提交节点连出，不改变源码、合入或验收状态。
每个可见节点同时展示变更主题、简短功能说明、当前验证状态与提交号。
重要交付版本各自建立独立精确源码节点，直接显示交付状态、限定验证和包/README入口；撤回版本及中间文档收据放在历史详情，不为每次提交增加主图节点。
试用点说明统一研究/任务执行与证据范围；对话启动基线说明缓存、线程池与启动预热。
完整变更、测试和计时放入该节点详情，不以孤立提交号代替开发进展。
所有Git节点复用同一内容规范：变更主题、所属分支与提交号、两项功能增量、
验证状态、变更与验证详情、功能与验收入口。来源节点不使用另一套简化卡片。
卡片功能说明使用10px，部署辅助说明使用9.5px；标题、状态和提交号保留层级。

当前图层主线（2026-10-14）：aff8319已实现基础断开开关、母线联络开关、孤岛内部线路着色、关注区域相机及可追溯N−1最高线路负载率场景；128项模型/契约、44项App检查和类型通过。local-dev规范重建中；上次部署为9dca4ab/506a94bba5dd。真实调用仅使用原Thread thr_98b1c23a7ce472de5dc1。节点边际价格图层和模型生命周期仍待完成；最新孤岛回复物理失电推断有缺陷，整体科学验收未完成。固定端口5173/8767、cloud-dev/demo不变。

当前效能主线（2026-10-14）：73bef5b字段增强已规范重建并实测通过。原Thread新OPF26.052秒，两次结果查询均成功，无字段错误、重试或describe调用；计算回执实际附带母线8字段/线路16字段，完整35线路/39母线及证据保留。18项Authority测试、类型和doctor通过；整体科学验收仍未完成。回复受控试验35工具与零工具，输入减少39%，近等输出6.120/6.234秒，无明确延迟收益；独立回复切换保持移除。固定5173/8767，API/双worker镜像a778d62e6145，cloud-dev24d9a32和demo不变。

当前执行检查点（2026-10-13）：local-dev已规范重建f09a0c8，API/双worker同镜像a1eb9faf0552，固定5173/8767。模型首次打开绑定默认能力、打开时在所属worker准备、连续切换复用已实测；重建后第一次切回IEEE39用4.041秒，随后切回已准备的mv_oberrhein用0.038秒。新对话首条指令资源获取0.000017秒；概况实际25.462秒仍待优化。73b6c07的配置冲突修正和云部署迁移检查记录在Railway说明及测试中；回收后的快速恢复仍待实现，未宣称完整生命周期收口。

2026-10-13 当前补充：03b8d96已实现跨Thread能力上下文的内存压力回收，默认取消60秒空闲清除，固定4个名额改为内存调度与独立1024防护上限；92项检查通过，尚未部署。打开模型即准备、回收后快速恢复仍未完成，不计为生命周期收口。0494ef7 local-dev后端同镜像cc775c0f894c已重建；2a5a51e前端移除遗留追问绑定，62项及类型通过。原Thread新OPF实际33.799秒；连续复用准备4.825秒降至0.775秒，资源获取3.893秒降至0.000014秒，无新求解。云端仍24d9a32。

[PROJECT-OVERVIEW.html](PROJECT-OVERVIEW.html) 是双方对齐项目开发与发布的固定全景入口。本文件提供功能包、分支、PR 和部署台账；Git 与验收收据提供事实。持续更新同一 HTML，不另起一份进度图。

建立或调整功能分支、完成关键实现或验收、提交或接受 PR、部署、回滚以及优先级变更后，在汇报前更新台账并运行 `python3 tools/render_project_overview.py`。重要变化直接挂在图上的对应功能包与提交点；图中保持已实现、已验收、已合入和已部署的区别。待建分支、待合入关系不能画成已经发生的 Git 合并。

主图以当前活跃节点、四部署精确来源和实际在研分支为主体；dev推进主线补充重要云部署及大分支合并节点，普通修订、文档提交和中间候选放入历史详情。待启动与归档参考不冒充在研。已合入的自主智能体历史按真实祖先关系进入dev推进主线，未合入分支保留分支线。

dev主图登记最新接受的运行/大分支合并基线。纯控制文档提交不产生新的运行版本；实际分支HEAD在分支详情保留，不能因记录推进而把已验收部署误判为旧产品。

每次更新同时重新排版，不能只换内容。采用宽幅画布，保留居中的纵向dev/main中轴，历史基线在下、当前开发在上；Pi在左，自主智能体连续提交链与四部署在右。优先完整显示当前焦点和重要发布，按可用宽高缩放，避免桌面图内滚动。main发布点保留浅蓝底色，部署按精确来源引用连接。已合并分支按PR、源码等价和未提交工作核对后关闭，恢复来源留在详情。

每次更新控制图调用 `ui-ux-pro-max`，核对紧凑字号、间距与视觉层级、左右平衡和参考实现降级。状态不能只靠颜色。保留深青主线、紫色分支曲线、棕色虚线部署引用、小型开放箭头、dev/main居中纵轴、main发布点不同底色和四环境独立来源。生成后检查桌面一屏、间距两端、重叠、来源边、移动端与离线交互；有问题先修正。

连接到同侧主线的分支和部署按来源顺序排列，避免倒置造成交叉。检查独立边交叉和穿过卡片，共享端点分叉不算交叉。local-dev挂dev基线6ff7094，demo及cloud挂ed2524f；两实施分支挂真实新基线祖先，不画R0参考代码已经合入。

已确认推进顺序：收口基础修订 PR #6 并更新 local-dev → 核对数据兼容后恢复 local-demo 与 cloud-demo 的 `ed2524f` 基线对齐 → 从最新 main 建“任务理解与回答闭环”增强分支 → local-dev 分阶段验收 → 合并并冻结下一发布候选 → local-demo 产品验收 → cloud-dev 验证 → cloud-demo 计划发布。Pi/skills 和统一输入命令保留各自开发状态，不混入回答增强包；旧存储实验已归档。当前授权推进本地开发与验证，云发布仍需独立授权；尚未发生的合并、对齐和发布不得登记为完成。

## 自主智能体演进讨论

当前以[自主推理与执行架构](../superpowers/specs/2026-12-18-autonomous-reasoning.md)为基线。
工作状态、决策视图、执行图和模型唤醒已在显式开启的原生入口接通。
先核对决策与执行的边界。业务完整性和默认发布单独验收。
[早期统一设计](../superpowers/specs/2026-10-12-autonomous-agent-design.md)保留为讨论过程。

更新：2026-10-12。本章持续记录双方讨论结论，由同一HTML生成图示。
已确认的是演进方向；详细契约、验收尺度与迁移步骤仍待讨论。
概念图表示职责和工作关系，不表示固定执行顺序或实际Git合并。
当前运行基线及两条实验分支的实现状态，仍以本文件的提交和部署台账为准。
详细依据见[核心能力演进笔记](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)。
实现级讨论见[自主智能体设计讨论](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md)：身份、状态、证据关系、更新恢复和验收行为；均区分提案与已确认决定。

| ID | 类别 | 状态 | 标题 | 说明 |
| --- | --- | --- | --- | --- |
| C01 | 概念 | 基础抓手，名称提案 | 研究模型 · Research Model | 参照WorldMap：组织目标、对象、条件、假说、证据关系与缺口；与Authority物理模型区分。 |
| C02 | 概念 | 基础抓手，名称提案 | 研究笔记 · Research Notes | 参照NOTES：保留探索线索、失败经验和方法理由；未证实陈述保留其身份，不自动升级为事实。 |
| C03 | 概念 | 基础抓手，名称提案 | 实验工作台 · Experiment Workspace | 参照IPython：构造实验、组织执行和分析结果；具体执行形式与授权交接待定，不直接开放Authority内部对象。 |
| C04 | 概念 | 基础抓手，名称提案 | 行动策略 · Action Policy | 参照策略网络的职责：依据研究状态提出、选择下一步行动；不要求独立模型或每轮固定调用。 |
| C05 | 概念 | 基础抓手，名称提案 | 进展评估器 · Progress Evaluator | 参照估值网络的职责：判断目标覆盖、证据缺口与继续探索的价值；模型自评不能替代计算证据和结论核验。 |
| M01 | 核心 | 本轮设计提案 | 问题与适用范围 | 研究模型是随证据演进的工作认识。保存用户目标、对象引用、场景条件与完成依据；允许未知项，不要求入口先编译完整任务。普通查询保持轻量。 |
| M02 | 核心 | 本轮设计提案 | 判断及其证据关系 | 一个判断说明内容、适用条件、来源及支持或反对的证据。猜想、条件假设、实际观察、分析判断分开；先后发生不自动构成因果支持。 |
| M03 | 核心 | 本轮设计提案 | 有效性与研究缺口 | 判断可处于待检验、有条件支持、被反驳或待重验状态；结论只覆盖实际评估范围。缺口影响下一步，但不是每个缺口都要解决后才能回答。 |
| M04 | 核心 | 本轮设计提案 | 按需展开与连续性 | 一个研究可跨多轮与多次执行；一个对话可关联多个研究。追问读取适用结果，条件变化建立场景分支；只重验受影响的依赖，历史不覆盖。复用仍经当前运行接纳。 |
| M05 | 核心 | 本轮设计提案 | 从变化产生进展 | 新发现、反例、实验完成和方案修订形成用户可读事件；证据绑定通过后才能发布数值发现。已发布记录保留，后续明确修订，不静默改写。 |
| M06 | 核心 | 本轮设计提案 | line7示意：从问题到结论 | 解析对象与场景 → 复用适用基准或按需计算 → 执行停运实验 → 核验收敛与线路阈值覆盖 → 形成限于该场景的判断。此为设计示例，无实际计算结果，不预写固定业务路线。 |
| M07 | 核心 | 自主原则已确认，契约提案 | 工作节点与观察反馈 | Agent按当前认识提出局部目标和动作；运行时校验执行、接纳真实观察，再由Agent修订后继。策略与评估是同一循环职责，不强制独立模型或固定流程。详见设计讨论D04。 |
| M08 | 核心 | 接入设计提案 | 一个主循环，按需方法资源 | 复用dev的Pi会话、工具目录、上下文与证据机制，增加有界研究状态及领域方法供给；不叠加外层固定规划器。自动入口改造先对照验证，详见D07。 |
| U01 | 呈现 | 本轮已收窄 | 复用demo工具调用链 | 用户确认现有调用链可体现业务思路；本轮展示正确的解题逻辑即可，仅必要时补短说明，不新增复杂展示或逐工具LLM摘要。 |
| U02 | 呈现 | 架构建议，待定契约 | 研究事件与用户表达 | 执行层产生任务级事件，绑定研究节点、模型版本及可用证据；应用组织流式表达。工具日志保留为辅助详情，可核验工作说明与隐藏思维分开。 |
| U03 | 呈现 | 后续方向，非本轮前置 | 持久记录与修订 | 中间发现标明暂定或已验证，反例显式修订并保留来源；完整任务级流式契约后续细化，本轮复用既有运行记录与展示。 |
| D01 | 原则 | 已确认方向 | 自主组织工作 | 主智能体持续维持用户目标，根据已有信息、观察和证据选择下一步；意图识别可作辅助，不是强制总开关。 |
| D02 | 原则 | 已确认方向 | 按需要展开 | 请求理解、与当前工作的关系、所需上下文与资源，在工作中逐步明确；简单问答可直接完成，研究状态按需建立。 |
| D03 | 原则 | 已确认方向 | 方法可修订，历史可追溯 | 知识包与工作流提供可选方法；智能体可组合、委派和修订后续安排。已执行动作、版本及证据保留，不改写历史。 |
| D04 | 原则 | 已确认方向 | 自主选择与执行约束 | 模型选择工作方法；框架持续检查授权、对象版本、工具契约和证据。研究记录保存可核验决策，不要求暴露隐藏思维。 |
| L01 | 循环 | 概念关系 | 理解当前工作 | 用户目标、当前模型、已有成果及未解决问题。 |
| L02 | 循环 | 按需选择 | 选择并执行下一步 | 读取资料、查询结果、调用领域工具、更新研究状态或委派子任务。 |
| L03 | 循环 | 依据实际观察 | 检查观察与证据 | 检查所得信息是否支持目标；识别反例、失败、能力缺口与版本变化。 |
| L04 | 循环 | 可结束或继续 | 回答、修订或继续 | 已有充分依据就回答；需要更多信息则修订安排；必要时询问用户或保留明确缺口。 |
| R01 | 职责 | 已确认方向 | Capstone主智能体 | Pi作为底层推理执行引擎，Harness管理运行、上下文、授权与证据；主智能体保持目标并组织整个工作过程。 |
| R02 | 职责 | 按需建立 | Research Model | 保存对象、条件、假设、证据判断和缺口；支持跨轮延续、分支与失效处理。R1尚未实现。 |
| R03 | 职责 | 复用既有能力 | 受委派Pi与skills | 接收有界任务和上下文，执行后返回观察或成果；主智能体负责整体判断和回复。现有实验不等于自主组织已验收。 |
| R04 | 职责 | 保持所有权边界 | Domain Pack与Authority | 领域包组织知识、方法和语义能力；Authority提供模型事实、计算结果和证据。通用执行产物不自动成为数值证据。 |
| B01 | 组织 | Kernel与Pi链路通过 | 从dev建立统一演进分支 | feat/autonomous-agent从dev4f15cfc建立；7df7180接入Pi研究读写、回执及上下文恢复；Python3.12下609项Kernel、60项Pi工具及类型检查通过。App生命周期与引用准入待接入，未合入或部署。 |
| B02 | 组织 | 基线对齐，设计推进 | Pi与Research两分支 | Pi运行基线98e7d0e接入dev f209；本地设计提交f4369eca，未推送。ApplicationProfile组合与使能方向已确认，Research分支未移动。 |
| P15 | 方向已确认 | 具体契约待评审 | 业务能力组与统一推演 | ApplicationProfile使能并组合Pack，Capstone统一组织Pi生态与专业能力；前端覆盖任务、进展、成果和恢复。 |
| B03 | 组织 | 回归底线 | 保持已有轻量与专业能力 | 轻量专业查询、潮流、对象解析和前轮结果复用保持回归；首个新增交付按B04的一次复杂指令闭环推进。 |
| B04 | 组织 | 用户明确优先级 | 一次复杂指令的自主推演闭环 | 优先完成复合问题的自主组织、计算验证、阶段进展与结论；双线路停运孤岛评估作为设计场景，能力与数据须核验。完整跨轮研究管理后续展开，既有问答保留回归。 |
| S01 | 首版样例 | Authority实测，智能体待复验 | IEEE39 · OPF与完整结果 | 隔离OPF成功，35条线路和39节点结果完整可查；CLI计算调用1.308秒，非端到端。lam_p单位为空须追溯；不代表智能体展示已验收。 |
| S02 | 首版样例 | 用户指定，待实现验收 | IEEE39 · N-1与最优缓解 | 发现过载后组织出力调整或切负荷优化，再以AC计算回验0.95至1.05电压等约束；故障范围、目标及方案适用范围须明确。 |
| S03 | 首版样例 | 拓扑实测，领域缺口待补 | mv_oberrhein · 双停运综合研究 | 同修订停运149/59，连通分量2→4；未证明可持续带电孤岛。两外部源短路参数为空，稳定性方法待核验；不以稳态电压冒充稳定性。 |
| Q01 | 待讨论 | 尚未定稿 | 研究状态的建立与延续 | 何时建立Research Model，怎样识别延续、新建与方案分支，模型版本变化后如何重验。 |
| Q02 | 待讨论 | 尚未定稿 | 上下文、资源与方法选择 | 能力描述常备到什么程度，何时按需发现工具，如何选择技能与委派上下文，避免重复初始化。 |
| Q03 | 待讨论 | 行为原则已确认，待实现 | 结束判断与验收尺度 | 同一主智能体按目标覆盖、适用条件和真实检查收束；关键变化才更新研究记录。无需逐步评审模型；结合回答、证据、轨迹和耗时验收。 |
| Q04 | 待讨论 | 首期计划已保存，未实施 | 分支迁移与首版契约 | 从最新dev按基线盘点、研究状态、Pi接入、统一循环、领域缺口、四视图、本地验收推进；两参考分支保留，不整支恢复旧入口。 |
| Q05 | 待讨论 | 后续细化，非本轮前置 | 任务级流式呈现契约 | 本轮复用demo调用链展示；完整事件与呈现契约以后细化，不为进度叙述增加固定LLM调用。 |
| D05 | 原则 | 用户已明确 | 正确性与合理耗时 | S01保护已有实现；S02/S03聚焦真实研究与验证。按任务规模记录端到端及各阶段耗时，排查重复准备、重复计算和无效循环，不承诺未经实测的秒数。 |
| D06 | 原则 | 用户已明确 | dev起步，长期通用框架 | 当前dev为研发起点，demo仅作体验参考；三个问题是首批验证集，不限定能力范围。通用研究契约与领域方法分层，首期一次请求闭环，长期可扩展。 |
| D07 | 原则 | 用户明确约束 | 五概念统一设计，保持简洁 | 整体设计实现应能解决三个问题；样例用于验证，不反推专用实现。五概念不等于五个模块或模型，节点等支撑结构按必要性裁减。 |
| D08 | 原则 | 收敛提案 | 五概念，一个主循环 | 研究模型与笔记保存认识；工作台复用授权能力；策略和评估由同一主智能体承担。只保存有用变化，不增加固定规划/评审调用。详见设计讨论D08。 |
| D10 | 原则 | 工作台设计提案 | 自主组合，真实执行 | 工作台复用检视、场景构造、分析和比较核验；策略选择实验，Authority提供事实。不增加专用题目脚本或强制编程环境；按需复用结果。详见D10。 |
| D11 | 原则 | 策略与评估提案 | 按信息价值行动，按依据结束 | 同一主智能体选择动作、解释观察并检查目标；沿用硬契约与领域核验，不新增回答裁判或固定评分。区分完成、部分结果、受阻与预算停止。详见D11。 |
| D12 | 原则 | 用户建议纳入核心设计 | 结论可追溯，采纳有边界 | 复用既有轨迹与证据记录，关联调用参数、实际结果和重要结论；授权分析自动，建议自动生成并验证、采纳由人确认，当前不开放真实下发。详见D12，非新增架构层。 |
| D13 | 原则 | 首期整体设计提案 | 最小闭环，五概念一起验证 | 复用Pi/工具/证据，补研究视图和笔记的读写恢复；同一主循环选择与评估。协议、真实自主性、数值与耗时分别验证；技术接口尚待落定，未实现。详见D13。 |
| U04 | 呈现 | 前端操作提案 | 对话、停止、结果与恢复 | 复用dev对话和三动作短窗，明确运行/部分完成/等待输入/停止；草稿不热改当前研究，断线不重复提交，历史绑定原场景。无真实下发按钮，详见D14。 |
| U05 | 呈现 | 用户明确优先级 | 单条指令完整，追问自然延续 | 首期集中完整完成一个任务；必要补充接续原目标，结果追问复用适用证据，条件变化派生场景。无新增研究管理界面或并发任务体系，详见D15。 |
| U06 | 呈现 | 融合展示提案 | 保留工具链，补充任务含义 | 已认可的三动作短窗与完整过程为主体；同一过程补充必要目标、关键发现和结果关联，不新建重复进度流，不隐藏工具细节。完成后结论优先、原过程折叠，详见D16。 |
| U07 | 呈现 | 名称由用户确认 | 正式回答／执行过程／计算结果／推演证据 | 正式回答给结论，过程保留工具链，计算结果提供完整数据，推演证据按判断与检查组织；共用真实来源，不复述流水账，保留技术追溯。详见讨论记录“当前前后端展示契约”。 |
| U08 | 呈现 | 用户明确要求 | 结构化事实，客观简明 | 三类依据以字段、数值、单位、状态和来源为主，技术引用可见可追溯；说明借鉴ASD-STE100简明原则，不用AI润色替代数据，不宣称中文正式合规，详见D18。 |
| U09 | 呈现 | 记录读写边界通过，交互在研 | 全局覆盖、细节追问 | 概览覆盖成功/失败/未执行，展开简洁；解释读原记录，改条件另建执行。54f6f13记录接口真实PG通过；a77e180前端身份/游标校验13项通过。任务概览、追问交互和完整私有轨迹读取待接入。 |
| M09 | 核心 | 实际Pi离线链路通过 | 研究认识可保存、可读回 | 7df7180接入有界研究视图、读写工具及可靠回执；实际Pi压缩、会话恢复后取得最新状态，缺失状态时阻止续推。App与业务验收待完成，不逐工具写笔记。 |
| M10 | 核心 | 失败观察可续行，待完整验收 | 失败也是研究结果 | ec913ac统一准入失败反馈并关联请求轨迹；d9f1879保留工具失败原因，结果面板含失败项。后端173项通过；整链记录受控查看、取消及真实业务回归未完成，未部署。 |
| M11 | 核心 | 2026-12-19 已接入，默认关闭 | 状态驱动的决策与执行 | 宿主按就绪条件执行模型已选的计划。等待、局部冲突、独立后继和发送许可有单独记录。修订与授权变化必须重验。 |
| M12 | 核心 | 2026-12-19 本机验证 | 纠错、交接与依据范围 | 重复选择需要可核验的新进展。只接手历史不能引用旧证据。未决请求回原持有者核实。验收依据为工作和证据状态，单次耗时波动不决定切换。 |

本章后续按稳定ID更新：新增结论保留日期，改变已确认方向时记录原因；
实现与验收须另有提交和证据，不能仅修改讨论状态即登记完成。

## 已确认的规则

`dev` 是开发集成主线，`main` 是发布基线主线；local-dev/cloud-dev是开发环境，demo是经过发布验收的稳定范围。四个环境不对应四条永久代码主线。日常功能PR面向dev，发布PR面向main。

local-dev 对应 cloud-dev，是线下开发测试、集成及版本发布验证入口，允许明确记录的开发候选领先 cloud-dev。local-demo 对应 cloud-demo，是线上版本的线下复现测试、紧急修复及版本发布验证入口；日常保持 cloud-demo 的精确源码和启用范围，不随 local-dev 的开发改动部署。

紧急修复从 cloud-demo 已验收来源建立；计划发布从已验证并合入 main 的来源冻结候选，临时在 local-demo 验证。必须标明线上基线、候选来源、用途和差异；发布成功后对齐新的 cloud-demo，候选失败或延期时在确认数据兼容后恢复当前线上基线。两套本地版本相同只可能是有明确用途的候选验证结果，不是默认目标。公共修复保持同一份实现，分别记录开发验收与 demo 发布验收，不以同时更新两套本地代替传播和发布。

当前已对齐：local-demo 运行 cloud-demo 的 ed2524f，兼容读取和实际入口验收通过；原有对话及证据保留。旧版 App 缺少环境标识，随下一计划发布更新。增强分支中的部署检查兼容修订尚未合入 main。

控制图中四个环境使用独立部署框，分别挂接实际 Git 提交；相同提交不合并环境框。树上提交号用深青色，部署提交号用紫色；连线不重复标注。local-dev 挂完整增强候选2473e48，其余三个环境挂 ed2524f；无本地/云端配对线。local-demo 紧急修复直接挂接已验收 cloud-demo 来源的主线提交，当前为 ed2524f，不从部署框连线；没有修复任务时内容留空，虚线只表示预留流程，不表示已有分支。

主图采用 main 居中的紧凑布局，默认在当前屏幕内显示完整图，可切换原尺寸；开发明细在底部按需展开。布局位置可以为平衡调整，但来源连线和实际版本不可改变。主图保留关键功能、状态、PR 和部署，避免重复下一步长段落挤占总览。

| 分支类型 | 用途 | 进入 main 的条件 |
| --- | --- | --- |
| `feat/<topic>` | 新功能；纯 Pi、skills 和资源扩展目前属于开发中功能 | 明确范围和依赖；通过集成检查；实验功能可隔离，默认能力保持可用 |
| `fix/<topic>` | 框架或领域公共缺陷修复 | 复现、回归、依赖闭包和实际入口验证 |
| `improve/<topic>` | 框架加固、性能、资源生命周期和体验增强 | 记录前后行为、影响范围和验收指标；兼容性及回归检查通过 |
| `hotfix/demo-<topic>` | 当前 demo 的紧急修复 | 从当前已验收 demo 提交建立；修复回归 main，并同步受影响的开发分支 |
| `release/demo-<version>` | 固定候选提交、配置和功能清单 | 验证期间冻结；修改后重新验证；不承载长期独立功能开发 |
| `integration/<topic>` | 必要时整理跨分支依赖或历史差异 | 临时使用；通过检查后合并 main |
| `experiment/<topic>` | 用户授权的架构与计算研究实验 | 实验报告、证据与独立审查明确后，分别决定保留、演进或抽取通用能力；不自动发布 |

PR 的提交、审查和接受由当前 AI 负责：本地验收、独立审查和精确提交的远端检查通过后，按合并流程执行，不逐项等待维护者确认。此授权不自动包含云端发布。

main 可以包含实验功能，但必须标明状态并能隔离。合入 main 不等于 demo 已验收。无法隔离、破坏默认行为或尚未通过集成检查的实验变更继续留在分支。

demo 的稳定子集由固定提交、配置和功能清单定义。不能靠复制目录或遗漏依赖来拼接。发布必须记录 API、各 worker、App 的来源与身份，以及启用的功能范围。

## 三线研发组织

当前由 `dev` 管理执行连续性、授权与可复核结果、通用契约三条主线。交付与验收见[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。
原共同基座、企业研究与电网应用分支的创建来源 `6c0b0ae74b523763b8d47bb1cd2f686afdeb12f0` 见[历史三线阶段计划](../superpowers/plans/2026-10-16-three-line-delivery.md)。独立应用按交接契约自主决定接入和验收。

| 分支 | 职责 | 当前状态 | 下一步 |
| --- | --- | --- | --- |
| dev | 自主工作、执行控制与真实电网算例 | 已合入 #836（缺省网关配置项、会话延迟绑定与任务按需先验）与 #838（Lean 4 默认 `aligned` 准入、提交前展示门禁 `COMMIT_GATE` 与智能确定性核心摘要），`local-dev` 同版运行 `2c1678b69`（镜像 `d3d575e3dfb7`）。 | 待内网恢复后执行样本 01 原件 104 站终验；评估向 `dky3-dev` 推广升级 |

## 功能包前沿

全局视图从线上已部署 `ed2524f` 开始，先前沿革仅保留在详情中。下表是全景页的功能包来源；分支和提交是交付依据，不是主视图的组织单位。

| ID | 功能包 | 阶段 | 状态 | 交付内容 | 来源 | 下一步 | 对比起点 | 新增或更新 | 交付记录 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| national-grid-cases | 数据网关真实电网算例专业分析能力 | 1 | P0 与 r39 `station_equivalent` 已合入 dev（PR #819），`local-dev` 已重建验证 `18d074f45` | Lean 4 共享策略（9 定理 / 2,560 判定）、TLA+ `GridCase.tla`（GC1–GC6）、会话绑定算例发现与筛选、动态 `source_case` 条目、pandapower/PyPSA 制品桥与独立 AC 潮流、零唤醒执行与 r39 `SGAI-AH4` 适配 | 18d074f45 | 对接本机 r39 网关做真实算例联调验收，再进入 P1 拓扑着色联动 | dev 01ec735e8 | PR #819 合入，Lean/TLC/pytest/Vitest 全部通过，Kernel 零改动，`local-dev` 前后端同版核验通过 | [P0 设计](../superpowers/specs/2026-12-22-national-grid-cases-design.md) · [P0 计划](../superpowers/plans/2026-12-22-national-grid-cases-p0.md) |
| capstone-artifacts | Capstone Artifacts 内网交互制品底座 | 1 | M1–M3 已合入 dev（PR #696/#698/#700），待 M4 部署验收 | 全 9 类交互制品、纯 IP 零 Cookie 隔离、artifact-editor 副驾一体、同名防碰撞、HTML/MD 治理与权威只读注入/GB 级有界切片 | 78dc96af | 待确认启动 M4（local-dev 重建实测、dky3 三泳道灰度上线与替换旧「成果」分页） | dev 82c9bd94 | PR #700 合入并通过 macOS 聚焦门禁、12 项后端及 83 项前端回归 | [设计](../superpowers/specs/2026-12-14-capstone-artifacts-design.md) · [M3 计划](../superpowers/plans/2026-12-14-capstone-artifacts-m3.md) |
| workspace-user-auth | 工作空间归属与用户登录 | 1 | 已合入 dev，local-dev 与 dky3 三泳道运行 dc372e6a 全量验证通过 | `CAPSTONE_AUTH_MODE` 三模式、按通道可配置会话 Cookie（`CAPSTONE_AUTH_SESSION_COOKIE_NAME`）、RBAC 成员管理、`/?workspace=` 书签无感接入、`403` 身份展示与一键切换账号及工作空间跨登出持久化 | dc372e6a | 按需接入内网 SSO 代理与用户自助改密/邀请流程 | dev 5bbeb4cc | PR #616/#618/#620 合入并完成四环境全链路 Chrome E2E 验收 | [设计](../superpowers/specs/2026-12-06-workspace-user-auth-design.md) |
| enterprise-workbench-ui | 企业工作台全界面统一重构（Waves 1–4） | 1 | 已合入 dev，local-dev 重建与实页验收通过 | 暖纸共享工作台壳、一键布局预设、成果工作台与有界 ZIP 打包、双视角上下文与单条 Token 估算、TaskPlan 与三层减噪输入区、左栏检索/⌘K 与电网图套壳、协议头对齐 | 0e6bda4f | 已演进为 `83194d2b`；内网 dky3 升级待单独确认 | dev 27c92fca | PR #610–#614 合入并完成 local-dev 1440/1280/390 实页验收 | [设计](../superpowers/specs/2026-12-05-enterprise-workbench-ui-design.md) · [Wave 1 计划](../superpowers/plans/2026-12-05-enterprise-workbench-wave1-products.md) |
| shared-workspace-lanes | 共享工作空间与双泳道灰度隔离 | 1 | 已合入 dev，local-dev 与三区共享存储双泳道就绪 | `execution_lane` 隔离、PG 数据导图/网关注册表与首调锁定、受管工作空间切换、内网双泳道 Compose 与 SQL 兼容守卫 | 94ae0415 | 叠加用户账号与工作空间权限边界 | dev 4b47e2ef | PR #594–#601 合入并上线 `192.168.72.66` | [台账](#pr-交付关联) |
| gateway-mindmap | 数据导图（TheBrain Plex 与目录治理） | 1 | 已合入 dev，干净本机重建及切片视图入图/历史回填实页验收通过 | 跨会话保留面板、单位聚合、协同草稿、四视角、4 跳寻路，以及按目录契约解析切片视图 `source_refs` 与唯一精确命中入图 | b3f351a6 | 按实际使用反馈维护 | dev e1d51cd3 | PR #591 补齐切片视图入图与近期真实会话回填 | [设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) · [原型](../design/gateway-mindmap-prototype.html) |
| continuous-task-context | 持续任务上下文 | 1 | 已合入 dev。工作台控件通过 local-dev 验证 | 持久上下文、压缩恢复、Goal 自主归档、Mission 直办与混合委派、主会话呈现 | bf677373 | 修复复杂 Goal 步骤的原始证据缺失与复盘提前结算 | dev bf677373 | PR190–193、PR195–197、PR199、PR200、PR203、PR207、PR209、PR211 合入 | [工作台实施与验收缺口](../superpowers/plans/2026-11-22-enterprise-workspace-controls.md)。实际 local-dev 双行锁接管及续作已通过。 |
| shared-task-continuation | Goal、Mission 与跨会话续作 | 1 | 已合入 dev，本机真实任务验证通过 | 共享状态、原会话记录和版本化交接 | f9edde5e | 维护已交付路径 | dev af8f2859 | PR186 同工作区按指定版本续作 | macOS CI 44801937892 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#goal-mission-and-cross-session-continuation) |
| task-state-presentation | 回答内任务缺口 | 1 | 已合入 dev，真实浏览器续接通过 | 在原回答下显示缺口，日常会话无验收入口 | 8093ef56 | 延续 Goal、Mission 状态接入 | dev 90a65f81 | PR180 成果可用即可继续工作 | macOS CI 44711900479 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#ordinary-work-task-state-accepted) |
| task-state-continuation | 普通指令任务状态 | 1 | 已合入 dev，真实两轮与浏览器验收通过 | 保存任务状态，绑定确切版本，独立记录用户决定 | 36380406 | 接入 Goal、Mission 和授权交接 | dev ff920371 | PR178 保留未完成项与执行中断 | macOS CI 44702425603 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#ordinary-work-task-state-accepted) |
| mission-organizer-recovery | Mission 复盘恢复 | 1 | 已合入 dev，真实复盘故障注入通过 | 在原 Control 绑定下结算已保存答复，保留中断与用户停止 | 01f7a07c | 定义共享任务状态契约 | dev ad849272 | PR176 不重复接纳复盘 | macOS CI 44674377200 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#mission-organizer-recovery-accepted) |
| research-mode-retirement | 退役独立研究模式 | 1 | 已合入 dev。真实制品验证通过 | 移除入口与暂停计划，保留历史记录 | db141b0a | 恢复组织者复盘 | dev 7e006983 | PR174 旧请求沿普通链路执行 | macOS CI 44650512239 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#retire-the-separate-research-mode) |
| mission-child-delivery-recovery | Mission 子任务交付恢复 | 1 | 已合入 dev。真实子任务故障注入通过 | 原委派和原执行接回核验 | 0c6a68fc | 恢复组织者复盘 | dev 6a78ae9b | PR172 保留原委派代次 | macOS CI 44639210986 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#recover-mission-child-delivery-after-worker-exit) |
| native-independent-files | 独立文件交付 | 1 | 已合入 dev。真实文件读取故障注入通过 | 保留已验证文件并记录单份文件错误 | 6ca5d471 | 恢复 Mission 委派与复盘 | dev 61d0bdd3 | PR170 正式回复说明部分交付 | macOS CI 44528279753 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#keep-independent-files-available-after-delivery-fails) |
| presentation-layout-recovery | PPT 表格溢出恢复 | 1 | 已合入 dev。用原失败输入验证通过 | 同模板调整布局，保留全部数据和说明 | 49444e8d | 覆盖其他可独立继续的制品交付 | dev ee228745 | PR168 保存调整页与布局回执 | macOS CI 44516985397 通过。原失败输入导出 10 页 PPTX，PDF 生成成功。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| goal-followup-send | 目标停住后继续接收指令 | 1 | 已合入 dev，真实原会话通过提交与运行验证 | 原会话接受新指令，保留原目标复盘记录 | c1e86a6e | 检查其他执行入口的可继续性与错误提示 | dev 1463a385 | PR166 简化设置并显示具体复盘原因 | macOS CI 44505934884 通过。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| native-workflow-recovery | Goal 与 Mission 交付复盘 | 1 | 已合入 dev。Goal 真实验收；Mission PostgreSQL 验证 | 恢复 Goal 步骤交付；解锁已有 Mission 发起会话审查 | 6861df87 | 接通 Mission 子任务和专业结果恢复 | dev a2d1a0b7 | PR164 保留原中断和 Work 修订保护 | macOS CI 44500563439 通过。真实两步 Goal 完成，Mission 已排队审查只接纳一次。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| native-durable-receipt | 原生回执重启恢复 | 1 | 已合入 dev，本机重启验收通过 | 受保护的状态读取从磁盘取回原执行回执和制品 | 561df5ee | 接通 Goal、Mission 和专业任务各自的交付恢复 | dev 2dc7e83c | PR162 按原请求、任务和执行器身份核验 | macOS CI 44495574558 通过。真实原生执行器重启前后回执和制品哈希一致。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| native-delivery-recovery | 原生会话交付恢复 | 1 | 已合入 dev，本机真实验收通过 | 从已确认退出的执行恢复正式回答和制品 | cef82ba4 | 已完成持久回执读取 | dev e7c5c4fa | PR160 保留中断历史，行锁保护唯一恢复写入 | 定向 macOS CI 44462572461 通过。真实故障注入补回回答与报告，下载字节与回执一致。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| native-owner-recovery-observation | 原生执行终态核对 | 1 | 已合入 dev，本机真实验收通过 | 只读核对已绑定原生任务，记录验证通过的终态 | f612dcc6 | 已接入已确认退出的普通会话交付 | dev 325f2666 | PR158，核对期间原所有者恢复则丢弃观察 | CI 44442555748 通过。真实执行器回执与父 Attempt 匹配，包含一项制品。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) |
| attempt-ownership | 执行所有权与心跳解耦 | 1 | 已合入 dev，本机真实验收通过 | 行锁、所有者令牌和执行状态裁决写入；心跳延迟只记录状态 | afe26f91 | 按真实长任务反馈维护 | dev 77ef231c | PR156，避免心跳延迟中断，支持原提交安全重试 | 定向 macOS CI 44436940120 通过；真实任务错过心跳后仍保存原制品与唯一完成回复。[设计与记录](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md) |
| session-goal-planning | 会话内目标规划与复盘 | 1 | 已合入 dev，本机真实验收通过 | 同一会话主 Agent 先规划，Harness 逐条执行，落盘后复盘并逐项验收 | 8861d4ae | 按真实业务反馈维护 | dev 4df0217a | PR153，失败复盘可从已保存成果重试 | 定向 macOS CI 44426864528 通过。两条真实指令、原始制品交付、四项验收及刷新恢复通过。[实施与验收](../superpowers/plans/2026-11-19-session-goal-planning.md) |
| harness-reference-continuity | Harness 跨轮次引用续接 | 1 | 已合入 dev | 同一 Work、Goal 和 Mission 的版本化上下文、结果、证据、制品、网关操作与视图交接 | dev 4df0217a | 维持现有回归覆盖 | dev 028c8d76 | PR152 受检 b66b6e7b，右栏版本与来源默认折叠 | 定向 macOS CI 44412862176 通过。真实 Work 和 Mission 引用续接已验证。[审计](../reviews/2026-11-18-harness-reference-continuity.md) |
| enterprise-core-reply-20261118 | 企业指令核心回复与执行过程 | 1 | 已合入 dev，本地真实验收通过 | 主会话展示核心摘要和具体执行操作，右栏保留正式回答；已打开模型按冻结版本引用 | dev | 根据后续真实任务反馈维护 | dev ba6dba8e / PR150 | 按实际步骤和工具调用展示过程；关联模型拓扑和正式回答 | PR150 合入 958b6e27，macOS 定向 CI 通过。IEEE 39 真实潮流收敛，下载校验 Markdown 记录，刷新恢复摘要及全文入口。[设计](../superpowers/specs/2026-11-18-enterprise-core-reply-design.md) |
| enterprise-data | 生产数据研究接入 | 1 | 首期已合入；会话级取源本地验证通过 | enterprise-research动态发现生产数据工具，保存来源与报告，按会话冻结实例 | dev d3c69284 | 后续按具体业务反馈推进 | origin/dev196e865a | 主提供方动态契约与续接；会话级实例、契约版本、模型视图及回执一致 | 联调A与研发B会话隔离，真实CSV5行及下载哈希通过；未做云端发布。[验证报告](../reports/2026-10-31-session-gateway-binding.md) |
| dev-trial | user-local无源码试用与版本管理 | 8 | 离线包已交付，PR #27已合入；业务缺口单列 | 固定镜像安装、版本管理、数据兼容及内网离线安装 | dev37529ef；fix/user-local-network-view | root dev已快进f300，local-dev规范重建与真实源码核验通过；跟进独立候选的公开投影与AC一致性，不覆盖已撤回7c包 | 四部署及19173保留原来源 | 默认openai；双digest/层校验、元数据权限、共享指南；7c安装和数据保留通过 | 九请求/回放不等于业务全过；7c无dispatch；README1–9已运行，10–12未跑，完整N1排序仍待验证 |
| autonomous | 自主智能体 · 统一实施 | 4 | 已合入dev；两个demo已发布，整体业务未验收 | 单Pi研究循环、持久研究状态、Authority计算与来源、执行过程、结果证据、电网场景图层和模型资源管理 | origin/dev | 两个demo已验收faa6af9，从dev推进N−1与交互缺口 | dev4f15cfc及6ff7094业务基线；旧Research Model分支仅作参考 | 研究读写及Pi真实上下文；受控失败交付；任务与工具两级过程；完整结果字段；场景与孤岛图层；模型打开准备与内存回收；对话创建后台预热 | PR #18双平台PR门禁通过，合并dev faa6af9；2b6ae7b候选59项及本地完整PR门禁、云三角色身份、三用例九轮、报告证据回放与旧Thread恢复通过；完整发布及合并后双平台通过，两个demo已同源验收并推送正式标签，不冒充科学业务验收；详见本包明细及首期计划 |
| live | 线上共同基线 | 0 | 线上在用 | 电网静态分析、证据结果、智能体对话与工作台 | 线上部署 | 保持线上稳定；后续版本按发布计划推进 | 当前线上部署 | 本页起点；更早沿革仅在详情中保留 | 以 cloud-demo 部署台账为准；本次未重新探测云端 |
| main | dev研发 / main快照 | 1 | 研发快照已合入 | native、Thinking、有界工具编排及历史回执收口 | main | 后续按研发迭代；不追加发布门禁 | 既有业务与交付资产 | PR95合入22cd1728；三套dev部署该源码 | PR94 macOS通过；main采用用户明确轻量例外，非双平台发布接受 |
| foundation | 基础体验与开发治理 | 1 | 已集成，本地开发验收通过 | 连续浏览历史、环境与版本识别、反馈处理和修订流程 | main | 后续随正式用户发布验证；不单独定义功能增强基线 | 线上共同基线 | 历史对话连续浏览；明确环境与来源版本；规范反馈与修订流程 | PR #6 合并 c3b78bc；精确候选两平台检查与审查通过；local-dev 实际入口验收通过；云端未发布 |
| answers | 回退与选择性补回 | 2 | 已合入dev，业务缺陷保留 | c3业务链；独立LLM路由；三动作小窗；普通轻量无工具回答；正式消息与过程隔离 | dev | 路由可靠性与现存业务缺陷单列；研究按已适配计划推进 | main c3b78bc | 用户批准收口；不恢复任务编译；无凭据装配修正bc08169 | PR #14双平台通过并合入6ff7094；506项同源及两次完整集成通过；新真实复验一轮普通误分，保留失败，未称整体通过 |
| business-analysis | 企业研究与分析 | 1 | 规划归dev；无独立业务增量，旧空分支已归档 | 企业资源、分析成果、图表与报告视图 | dev | A1准备；等待相应基座闭环后实施 | dev6c0b0ae7创建来源 | 无独立业务代码；沿共同协议推进 | 未实施、未验收、未部署；阶段需可运行前端供人工观察 |
| model-decision | 电网分析与决策 | 2 | PR69产品/PR70控制均已合入，远端分支关闭 | 动态准入、初始化指导、task菜单与成果保存 | dev | 当前HEAD f1e6e9fd，产品基线bcd1a5ad，运行ed0c5ff2，业务验收214c2e23；图形后续暂停 | dev9d691624 / PR68 | 214c非图业务验收及成果恢复保留，工作树恢复引用保留 | 产品CI40409319046通过27分16秒，文档CI40416427472通过1分35秒；潮流终端集成延后 |
| shared-agent | 共同智能体基座 | 3 | 本轮架构改进、旧包退役及控制文档已收口 | 资源事务与增量投影、附件预算、共享状态、按需发现、独立pandapower应用 | dev | IG1整体接受及云端规模仍按原工作列表，不自动转IG2–IG4 | PR101代码与PR102文档 | 资源与领域归属边界保持；旧发行包和CLI已退役 | 两轮获批macOS CI及真实模型、默认App恢复、下载哈希通过。[回执](../reports/2026-11-13-pandapower-application-owner.md) |
| enterprise-analysis | 企业数据研究分析模式 | 0 | 讨论结论已记录，尚未实现 | 问题导航、AI主动引导、局部探索、报告修订与用户明确接受版本 | cf52cb4f | 按已接受路线先实现问题状态、导航及多轮引导；不新增默认调度池 | 现有统一工作台与直接轻量循环 | 过程产物与研究结论分开；目标属于研究任务；无证据不等于问题不成立 | [讨论](../superpowers/specs/2026-10-30-enterprise-data-research-analysis.md)及[路线图](../superpowers/plans/2026-10-30-enterprise-analysis-roadmap.md)；模式验收待实施 |
| conversation-maintenance | 智能体对话应用维护 | 1 | 阶段已发布，维护范围已明确 | 接收适用的共同修复和增强，保留现有对话体验 | main | 按实际修复形成小版本，不强制采用企业新工作台 | main cf72393b；原用户包未替换 | 与企业入口共同验证受影响共享行为；保留将来对话场景演进空间 | 发布基线已验收；新增共享增强尚未实现或发布 |
| pi | 企业自主执行 | 3 | 基础能力已合入dev | Capstone长程组织配合Pi原生生态，统一机制待实施 | dev | 先推进共同基座Task 1；分别验收企业研究与分析、电网分析与决策，再验证组合任务 | 已保留专业链路与原生资源 | PR #31合入db167184；统一循环、无模型v2协议和新工作台仍待实现 | CI38865540607双平台通过；local-dev规范重建与同源检查通过，不代表新设计完成 |
| commands | 统一输入命令与快捷操作 | 3 | 待设计，已有局部原型 | Capstone 前端统一操作入口：会话、模型、执行、结果及技能操作 | — | 盘点现有前端操作；设计共享命令目录、参数、可用状态和键盘交互，再建立增强分支 | 当前前端按钮与 Pi 分支命令原型 | 跨运行模式的快捷入口；中文检索与命令发现；上下文和权限检查；草稿保持与明确反馈 | 独立开发包；Pi 分支三个命令只是复用来源；新分支未建立，未部署 |
| case | 独立 Case 模块产品接入 | 3 | 待范围设计 | 独立案例执行、状态查看与恢复入口 | — | 核对已有 Case 服务与当前对话入口，确定独立模块范围 | 已有独立 Case 执行基础 | 将 Case 作为完整模块接入产品；明确与普通对话的关系 | 底层已有能力，当前对话入口尚未组装完整模块；不视为从零开发 |
| context | 长任务存储优化（历史归档） | 3 | 已归档，适用性未确认 | 9 月 5 日 OP-13 分段写入/恢复实验；保留未提交代码 | archive/context-segment-storage-20261011 | 当前不开发；真实场景证明需要后，基于最新 main 重新设计 | 历史性能实验 | 文件式 Kernel 日志仍有全量重写开销；当前 Thread 历史采用 PostgreSQL，不能直接套用旧问题 | 原计划 DEFERRED；已归档并移出活动与待推进区；未合入或部署 |
| wake | 启动与恢复体验 | 3 | 初步诊断，待复现信息 | 减少启动等待和对话中断，改善恢复体验 | improve/issue-4-active-recovery | 核对切后台或锁屏触发，再确定优化方案 | 当前线上体验（规划对比） | 减少启动等待；改善对话中途恢复 | Issue #4 已询问触发条件；4项生命周期检查与本地热态测量通过，不代表云端根因或修复 |
| research | 围绕研究模型的自主推演 | 3 | 设计待办；R1未实现，旧设计分支已归档 | 研究模型＋可组合工作流＋自主推演；领域知识与结论验证支撑 | dev | R1契约与生命周期；R4按真实能力缺口盘点；R2/R3随后推进 | dev恢复基线6ff7094 | 2b0b0a5更新设计/计划；使用既有Thread/Attempt/模型身份与Authority接纳，不依赖撤回链路 | 精确Git祖先6ff7094；文档审查及本工作区准备/doctor通过；R1无代码；R0bf678f2原始证据保留，未部署 |

全景文件：[PROJECT-OVERVIEW.html](PROJECT-OVERVIEW.html)。更新功能包、合并或部署台账后运行 `python3 tools/render_project_overview.py`，同步更新这一个 HTML；打开 HTML 不需要构建、联网或额外文件。生成器读取本表、环境台账、Git 来源和本地公开版本信息；不能把计划推断为已交付。

## 开发包明细

详情用于核对开发与验收，不重复树上摘要。各项区分已有代码、验收缺口和待设计工作；下列验收要求不是通过声明。实现依据见[功能核对](DEPLOYMENT-FUNCTION-SCOPE.md)、[资源验收](../reviews/2026-10-09-business-workspace-resources-verification.md)及[回答闭环草案](../superpowers/specs/2026-10-10-shared-intent-and-goal-answer-design.md)。新设计仍需收口。

| 功能包 | 开发项 | 当前状态 | 已有实现或依据 | 剩余工作与依赖 | 验收要求 |
| --- | --- | --- | --- | --- | --- |
| shared-agent | 轻量对话与网关研究 | #865–#867 已合入 dev，内网待验 | 按需发现工具、研究入口与失败恢复、正文校验和会话回读 | 先核对网关实际提供方及授权目录，再同版重建应用和执行器 | 分开核对模型次数、业务调用、耗时与交付质量。断流后仅补跑已确认失败的节点。[验收步骤](../reviews/2026-12-27-research-recovery.md) |
| shared-agent | 通用工具8路排队与执行控制记录 | 已实现并在local-dev验证，未合入dev | 应用混合叶调用、relay、正式/托管源调用共享各自预算；进程起止与持久回执；旧记录未知 | 批准一次定向macOS CI后经PR集成；不追加全量发布门禁 | 真实16项同批/峰值8、零错误、下载哈希和刷新恢复；断连不伪造源停止。[回执](../reports/2026-11-08-tool-execution-lifecycle.md) |
| dev-trial | 无源码Compose与镜像交付 | PR #22合入7832134，公开包安装验收通过 | 受限Provider；同源静态App；四类镜像；每实例0600私有状态；精确Git和资产；实际平台/同镜像/App源码/就绪检查；安装结束运维提示 | 用户自己的LLM Key、业务样例及Windows/WSL2仍待实际验证；停止保留数据 | 一条命令安装并启动至~/capstone；App默认19173，可改.env；API/App无Provider Key；三backend同镜像；停止保留数据；全部镜像来源一致 |
| dev-trial | AMD64离线安装与OpenAI兼容内网配置 | e2更新包已交付；旧7c已撤回、不可交付 | e2归档检查、单次新安装及ready通过；runtime同28020复用限定handoff/dispatch实测，不重跑全量测试或Provider | 公开投影及AC第3时段一致性两项开放；PR #28已正常合入f300且双CI通过；local-dev规范重建与真实身份核验通过 | Apple ARM宿主AMD64模拟；原7c只保留撤回证据，唯一当前交付为e2；四部署及19173未变 |
| autonomous | PyPSA派生结果投影及saved-dispatch AC输入 | c638候选限定实测通过，PR #28 ready、CI待完成 | 可选中性revision resolver保留应用lineage与Pack exact equality；PF用p_set恢复Generator调度，不支持的组件显式拒绝；5个operations投影完成并绑定正确修订/证据；三轮+AC-only第4轮验证通过 | PR #28已正常合入f300且双CI通过，local-dev规范重建/真实身份核验通过；回答+5应+7.5仍待跟进，source-modeling投影未实现 | 验证只覆盖所述operations及AC路径；不重建e2包，不称所有PyPSA/回答通过，不更新四部署或19173 |
| dev-trial | user-local版本管理与共享数据升级 | PR #23合入b7e68dd，最终双架构验收和公开安装通过 | Git选择、版本管理、单活跃项目、共享数据及停止前检查；原7832134项目/卷/私有配置/安装记录保留；旧新报告证据可读可回放，兼容回退独立验证 | 用户自有LLM与业务样例；格式变化须开发提供已验证迁移 | 不兼容或缺少声明不能停止旧服务；不创建空卷绕过；原用户数据保留；用户不用处理数据库迁移 |
| autonomous | 研究状态、笔记与持久回执 | 已实现，离线重放与接线已验证 | 8d636a4最小研究记录；7df7180实际受管Pi请求、压缩恢复与持久回执验证；a3895a5研究记录及388fa89参数追溯；版本冲突、重复更新及来源准入保留 | 完整多轮研究、反例依赖修订与共享存储恢复尚未整体验收 | 后续实际请求读到最新有界研究视图；研究判断不冒充Authority事实；迟到或冲突更新被拒绝；恢复不丢历史 |
| autonomous | 单Pi主循环与复杂指令执行 | 已实现，真实三链执行完成；业务解释未通过 | 复用公开工具、指南、Thread/Attempt与结果准入；OPF、N−1、双停运原句均已有真实调用和正式回复；8bf9ada撤除附加回答生成 | N−1电压判定、方案约束与引用错误；孤岛短路/电源/稳定性解释缺口仍开放 | 单条原始指令可独立完成；失败、能力不足和部分成功按真实回执表达；不得使用样例专用路由或固定答案 |
| autonomous | 失败后的部分成果与来源边界 | 基础交付已实现；完整恢复未验收 | 3f2f111保留受限回答；失败观察与已准入结果、证据保留；c9387ee短路参数及失败诊断；6c9f9c1区分计算来源与物理状态 | Provider不可用时的完整应用保障、跨存储恢复及全部失败组合仍待验收 | 后续失败不清空已有有效成果；null不等同失电；没有执行或准入的计算不成为事实 |
| autonomous | 正式回答、计算结果与推演证据 | 已实现，实际入口可读 | dab1dbe证据展示与分组结果；参数、失败项、模型/场景版本及原始诊断可读；fe67bdc结果面板互斥并复用Markdown；29daa7d单条原因与诊断入口 | 结论到结果、证据和调用的全覆盖关联及失败结果完整恢复仍待验收 | 当前运行来源准确；结果和失败记录可追溯；历史浏览不切换当前模型；展示完整不等于科学结论正确 |
| autonomous | 执行过程、动作目的与真实计时 | 已实现，局部实际链路已验证 | 980b854原生轮次计时与GRID归属；43f1e73动作目的进入工具记录；ef6ae84目标/步骤分离与紧凑耗时；完成与用户展开状态保留 | 准备、准入及收尾阶段计时未全部覆盖；旧历史不回填虚构目的或时长 | 任务步骤与工具调用分开；实际开始/结束及归属可核对；用户展开选择在刷新与新增事件后保留 |
| autonomous | 模型能力准备、复用与内存调度 | 已实现并部署；完整生命周期未收口 | 03b8d96按内存压力回收；73b6c07打开模型时准备；f09a0c8首次默认绑定与切换；6d229e0复用能力目录并合并概况读取 | 回收后快速恢复、容器文件系统丢失后的共享恢复及整体生命周期仍待验证 | 执行中资源受保护；当前修订/授权一致；关闭资源不删除历史、结果和证据；复用不引入其他Thread的模型状态 |
| autonomous | 工作上下文重置与模型控制 | 已实现，有隔离续接验证 | 780fd70重置恢复打开基准、保留旧回答并绑定新研究；真实重连、历史读取和后续AC通过；f907023完整模型控制回归 | 部署后全部模型开关、重置失败恢复及原研究连续性仍待验收 | 运行中拒绝重置；对象/研究身份分开；旧记录保留；失败后恢复原上下文，不删除用户数据 |
| autonomous | 历史任务追问 | 实验接线有验证，当前Composer入口已撤除 | 889b076及e5369e2验证历史任务绑定；只读历史压缩后读取不重算；2a5a51e移除遗留追问绑定入口 | 必要追问按当前统一主线另验；不将旧选择器算作当前可用功能 | 指令解释引用正确原任务与版本；历史文字不冒充新计算证据；条件改变后重新执行并准入 |
| autonomous | Authority数据查询与完整结果字段 | 已实现并实测，OPF数据输出有验证 | 73bef5b及a4c0ca5计算回执公开精确可查询字段；本地原Thread OPF26.052秒，35线路/39母线保留，查询无字段失败或重复describe | N−1对象引用、输入膨胀与科学因果解释未解决 | 所有数值来自当前准入结果；明确表、列、单位及覆盖；不把不同场景或模型修订混用 |
| autonomous | 有来源的电网场景与图层 | 已实现并部署，局部真实派生检查通过 | bf7a309场景/连通分量；aff8319断开开关、母线联络、孤岛线路着色与关注区域；9dca4ab强调样式；94349e6跟随已完成任务并保留短路不可用状态 | 节点边际价格图层与三复杂样本全图例验收未完成；孤岛物理解释仍有缺陷 | 场景切换绑定实际结果与模型修订；颜色/标记只表达已记录状态；不凭无数值推断设备失电 |
| autonomous | 对话恢复与新建性能 | 修复已部署，发布身份核对待完成 | 20f8a0e/bfb2e83兼容空断开列表及JSON字段顺序；原Thread在线恢复；bd2a200基础图缓存；07d618a先发送201再预热；云端POST0.447–0.698秒，点击新建2.085–2.718秒 | 云端模型准备细分日志未取得；后台准备与首任务复用的部署身份核对尚未闭合 | 新建不等待模型准备；首次任务等待并只准备一次；诊断失败不损坏已保存操作；历史、端口和数据保留 |
| autonomous | 部署、回放与整体科学验收 | 候选及PR门禁通过，已合入dev；科学未验收 | 2b6ae7b四角色成功，三后端身份与本地529文件验收一致；三用例九轮、报告证据回放和旧Thread恢复通过；PR18合并faa6af9；cloud-dev保留24d9a32 | 两个demo正式发布同一dev合并提交、独立demo标签；后续三复杂原句与连续变体内容回归 | 实现/验证/合入/部署分开；通过所需发布检查后才建标签；终态完成不能替代科学核验 |
| foundation | 历史连续阅读 | 已合入并在local-dev验收 | 跨事件页合并完整问答；旧消息锚点、返回最新与翻页失败状态 | PR #6已合入；demo按用户发布计划另行验收 | 少量问答但大量工具事件时不丢早期回答；翻页保持阅读位置；原有消息及事件不变 |
| foundation | 执行租约 | 已合入并在local-dev验收 | 模型目录准备先于领取租约；数据库按实际时钟起租 | 基础包已集成；不归因为用户所有卡顿的根因 | 准备时间超过短租约仍能执行；续租与取消正常；冷启动失败须独立诊断 |
| foundation | 四环境与源码身份 | 双本地生效 | local-dev/local-demo 名称及源码身份已显示 | 云端仍为 ed2524f；按发布流程带入 cloud-dev/cloud-demo | 可见环境、产品版本及来源提交；API/worker 来源一致；名称不能掩盖不同部署提交 |
| foundation | 小石反馈与修复流程 | 已实现并合入 | 命令触发、独立App身份、中文回复、隔离修复与PR管理 | PR #6已合入；保持命令触发，不启用无人值守 | 用户短句及截图可登记；回复说明实际处理结果或必要缺失信息；不能冒充维护者回复 |
| foundation | CI 与合并收口 | 已合入，开发入口验收通过 | cfd6ad6 两平台检查与独立审查通过；合并 c3b78bc；local-dev 注册用例/报告/证据回放通过 | demo 发布随回答增强计划另行验收，不跟随日常开发 | 后续改动通过对应检查；按范围选择门禁，不重复无关全套验证；合并与部署状态分别记录 |
| answers | 任务语义理解 | 已实现，本地技术验收通过 | 2473e48包含typed v2、无工具识别、领域解析和目标准入；336项实际PG及完整本地门禁通过 | PR #9已集成并登记B2技术基线；人工问答验收单列 | 区分介绍、单场景分析、全量比较及排序；歧义时询问必要信息；专业任务不靠关键词分流 |
| answers | 执行范围与覆盖核对 | 已实现，本地技术验收通过 | 2473e48的Pack证明绑定目标、对象、指标、场景及当前结果；缺口不伪装完成；未认证兼容结果显式保留边界 | PR #9已集成；发电设备全量N-1计算能力仍需独立补齐 | 完成单场景不冒充完成全量N−1；基态结果不替代故障或负荷变化结果；能准确报告未计算范围 |
| answers | 运行过程窗口 | 完整候选2473e48已生效 | 9px描述、8px元数据、4.5px行距；执行中1条动作短窗32px与完整窗160px切换；完成折叠；380项App检查与实际浏览器通过 | local-dev实际工作台已显示2473e48；人工体验验收继续保留 | 不持续展开；完整历史可滚动；完成后为次要信息 |
| answers | 结果引用与诊断 | 旧候选有防护，待复用 | 结果/证据保留、类型检查、引用缺失和非收敛等诊断已有旧实现 | 按最新契约重整，分清计算、引用查询、证据及答案阶段；不原样合入归档代码 | 后续查询失败不抹掉已完成计算；只给有证据的原因；未知原因明确未知；必需持久化失败仍按合同处理 |
| answers | 正式回答与尺度 | 真实业务样本失败 | 2473e48真实澄清和普通概况失败已留痕；修复通过48项focused、674项App后端、28项Pack和28项回答E2E；概况读取并冻结注册模型元数据，未部署 | 整体样本含四类IEEE39问题和连续对话；更新专项覆盖字段校验、混合目标、证据和运行窗；脚本筛查不能替代真实Provider与语义复核 | line7分析直接指出已证实的重载线路；负荷变化只用该场景结果；概览先给简明全貌；不能用基态表或状态文案代替回答 |
| answers | 公共链路验收 | 新增强未验收 | 用户电网问题暴露共同缺口；旧本地人工试用未通过 | 覆盖能力不足、工具失败、部分场景成功、结果查询失败与完整成功；检查受影响 Domain Pack | 同一机制在多个指令和受影响领域生效；local-dev 阶段验收，合入后按计划在 local-demo 产品验收；旧候选不视为通过 |
| pi | 普通/专业路由与共享上下文 | 实验代码保留 | 语义路由、有限历史、选中对象与版本快照已有实现 | 核对与新任务理解契约的关系，避免两套冲突的语义判定 | 普通任务无业务 Authority 权限；混合任务只授予相关目标上下文；对象切换和重试保持正确版本 |
| pi | 三种执行角色 | 离线组合已验证，未发布 | Harness、委派 Pi 与直接 Pi 有独立路径；原生工具在私有任务空间运行 | 明确默认入口、依赖与开关；验证真实模型行为和部署运行路径 | 角色切换保持草稿及工作区；原生 Pi 不接触主机凭据或 Authority 对象；通用输出不冒充业务证据 |
| pi | 原生 skills/MCP | 真实工具调用已验证 | 已加载真实技能正文及 MCP；示例网络调用不等于当前业务模型分析 | 核对技能安装来源、资源版本、可用状态和当前模型输入 | 能区分示例与当前模型；记录使用的技能与版本；未安装或不兼容时有明确反馈；取消释放资源 |
| pi | 专业结构检查 | 选中模型 Authority 路径已验证 | Harness 专业适配经注册 Authority 执行结构诊断并保存证据 | 明确复用范围；泛化专业适配需单独设计，不能绕过注册能力 | 专业结果绑定当前模型与运行证据；禁止使用通用观察替代数值或拓扑事实 |
| pi | 输入命令原型 | 已接入实验输入框 | /skills 选择技能；/skill:<name> 指定技能任务；/context 选择上下文材料 | 将可复用部分交给统一前端命令包设计；保留跨角色兼容规则 | 未知命令能选择按原文发送；不兼容技能不被静默丢弃；打开面板不创建虚假消息；草稿保留 |
| pi | 配置间效果比较 | 产品效果未验收 | 现有受控模型响应检查证明组成和工具执行，不证明真实回答质量 | 固定共同业务任务、输入及评价方式，比较 Pi、技能 Pi 与 Harness 配置 | 分别记录答案质量、证据有效性、耗时和失败情况；不把受控夹具通过算作真实模型效果通过 |
| commands | 全前端操作清单 | 待设计 | 有会话、模型、运行、结果等按钮；Pi 已有局部命令原型 | 逐项盘点入口及服务合同，确定首版必要操作和命名，不一次加入所有设想 | 用户能发现常用操作；不同模式下入口和结果一致；已有按钮仍可使用 |
| commands | 共享命令目录 | 建议方向，未实现 | 10-09 资源设计有可用状态及操作目录思路 | 为操作定义标识、参数、适用模式、可用条件及反馈；按钮/斜杠/快捷键复用 | 相同操作不因入口不同而行为不同；不可用时说明具体原因；服务端再次校验权限及输入 |
| commands | 输入交互 | 待设计 | /skills、/skill:<name>、/context 可作为交互原型 | 设计中文检索、参数提示、键盘选择、退出与移动端；确定斜杠与普通文本歧义处理 | 不误执行普通文字；取消后草稿完整；参数错误可修正；键盘和触摸均能完成必要操作 |
| commands | 执行与业务边界 | 待设计 | 界面动作和注册业务操作已有各自服务入口 | 分清纯界面动作、真实任务与需确认的状态改变；接入现有运行/取消合同 | 界面操作不调用模型或伪造对话；业务执行不新增任意 shell/Authority 访问；失败反馈能定位到操作 |
| pi | 完整业务上下文与当前模型数据 | 后续研发待实现实现 | 现有公开上下文只有身份、版本及有限历史；没有完整网络数据投影 | 在 Pi 分支确定任务所需表、字段及大小限制，由 Domain Pack/Authority 提供显式投影；补齐真实业务输入 | 数据属于当前选中对象和确定版本；示例数据不得替代当前模型；不传原始 DataFrame 或网络对象；记录实际使用的数据 |
| pi | 数据共享、资料与授权交接 | 后续研发待实现 | 有受控材料契约验证；不表示所有业务资料已可读取 | 在 Pi 分支明确可用资料、应用授权、跨领域类型交接和资源有效期 | 无授权不可读；对象版本变化可识别；资料不足能准确说明缺口；通用 Pi 观察不冒充 Authority 证据 |
| case | 独立模块范围 | 已有执行基础，产品接入待设计 | 独立 Case 执行能力已有；当前默认对话入口未组装完整模块 | 确定创建、执行、状态、结果和恢复入口，与普通 Thread 明确分工 | 模块可独立操作；不靠重复发送对话模拟 Case；旧 Case 与普通对话保持兼容 |
| case | 执行与恢复接入 | 待范围确认 | 现有 Case/Harness 设计包含顺序执行及恢复合同 | 核对现用服务状态、取消/重试、结果及证据展示，列出实际缺口后实施 | 单项失败有准确状态；重试不重复提交；恢复保持步骤、来源与证据，不把未执行项标为完成 |
| wake | 启动与中途恢复诊断 | 初步诊断，ai:needs-info | 隐藏页面恢复路径符合已接受设计；截图来源版本未知，本地热态准备检查约8–24ms不能说明云端冷启动 | 等待切后台/锁屏触发信息，关联实际尝试与组件时序；不修改线上睡眠配置 | 有可复现的分阶段时序；明确等待在哪里；不凭总耗时断言网络、休眠或模型错误 |
| wake | 睡眠策略与恢复体验 | 待诊断后设计 | 已有恢复提示和历史保留路径；体验仍被用户反馈 | 比较休眠成本和等待；确定活跃对话/执行的保活条件及就绪提示 | 执行中不被空闲策略打断；输入与历史不丢；恢复状态准确；前后等待数据可比较，不编造优化指标 |
| research | 研究模型与自主推演 | R0通过；R1–R5计划 | bf678f2已验证执行与证据基础；研究模型尚未实现 | R1契约/生命周期 → R2多轮研究 → R3自主选择与修订 → R5应用验收；R4领域方法与计算缺口并行推进 | IEEE39四指令及多轮变体；版本失效、方案分支、反例修订、证据重放；发电N1仍有计算与约束缺口 |

上述答案闭环实现与旧运行窗口规格为历史盘点；现行范围以回退/选择性补回行及dev6ff7094节点为准。

## 主图里程碑
2026-12-20 [三区用户通道上线核验](../reviews/2026-12-20-dky3-user.md)。canary 和 stable 分批更新到 `f03f6990b`。开发线改动 `2e9ac8a82` 经 #800 合入。5176 已跟进。三区三端均开启自主执行。仅本机保留 `333316b6c`。 修复执行器配置变化后 Worker 仍使用旧身份的问题。切换后检查服务启动顺序和任务接收。 `0ae3dc20c` 增加发布检查。stable 实际完成 11 次工具调用，展示事件含 10 条步骤。 随后按顺序完成灰度与稳定版真实会话验证，两个读取接口均返回步骤和回答。

2026-12-20 [三区开发环境实测](../reviews/2026-12-20-dky3-dev.md)已切换至 `333316b6c`，工作分支尚未合入 dev。两端自动初始化画像与目录摘要相同，47 个类型、102 条类型关系。多轮结果分歧已复现，`4a788ff7a` 未部署。制品修订、直接生成 PPTX 和中断接回仍待解决。


主图保留当前 dev、main、实际部署来源、重要发布和下列关键合入。每个功能阶段选一个代表节点，中间候选、补修和已关闭的研究来源仍可在历史详情查看。连线表示已核验的 Git 祖先关系。

| ID | 保留原因 |
| --- | --- |
| offline-gates-local-b56b4cd19-1224 | 合并 PR #851（Sample 02 需求交付 Lean/TLA+ 与 `object_id` 源编号拦截）、PR #853（根治 `d55705` 轮询风暴与 6 组历史候选回归）与 PR #855（全 9 项 Lean 门禁、3 项测试修复与离线量测回放评测）；`local-dev` 精确重建来源 `b56b4cd19` |
| national-features-3f95aec16-1224 | PR #849 合入国调预计算特征服务形式化门禁与 SGAI 算例联动；`dky3-dev` 与 `dky3-canary` 双泳道已同源部署验证 `3f95aec16`（`dky3-stable` 维持 `e812f6d2f`） |
| national-features-local-47e3c7ede-1224 | PR #849 受检提交 `47e3c7ede`（与合并提交 `3f95aec16` 文件树完全一致）；历史 `local-dev` 重建来源 |
| dky3-dev-canary-767101fea-1224 | PR #847 恢复 `host-runtime-v1.json` 专业求解器可选启动契约；历史 `dky3-dev` 与 `dky3-canary` 部署来源 `767101fea` |
| s01-full-chain-closure-1224 | PR #845 合入 S01 盲测收口的形式化 `RepairRoute`/`allowOpenToolLoader` 门控、整数指纹规范化与首尾预览修复；`local-dev` 同版部署来源 `ae5b8ee91` |
| s01-formal-work-fixes-1224 | PR #841 合入 S01 实战暴露的形式化材料绑定、修复/变更 Schema 门控、非表格时序门控与 TLC 修正，及 PR #840 多节点 SGAI 算例清理；历史 `local-dev` 部署来源 `b789f3a4a` |
| local-dev-gateway-align-1222 | PR #821（local-dev 锁定 App 工作树与旧 Vite 替换）与 PR #822/#824（已连接网关周期版本/契约自动对齐与 progressive 零误触发）合入；`local-dev` 部署来源 `14e419aed` |
| national-grid-cases-1222 | PR #819 合入数据网关真实电网算例 P0 与 r39 `station_equivalent`（Lean 4 + TLA+ 可验证执行链）；历史本机来源 `18d074f45` |
| chain-1222 | 状态机和独立验证控制指令、会话、重放与答复。 |
| product-source-1219 | 历史构建摘要用于诊断。用户可见版本以部署 Git 提交为准。 |
| work-closure-1219 | 仅展示当前可用的执行和续行动作。加载后无依据交付保留限制。 |
| dky3-work-1219 | 三区试用网关真实数据验证。仅开发环境启用状态调度。 |
| work-access-view-1219 | 状态视图区分当前工作区未找到与无权读取。保留操作回执和诊断额度。授权交接不得把历史说明当成原件。 |
| work-repair-progress-1219 | #786–#788 核对未决请求，保护在途读取。没有新进展时进入修正、改选和受限交付。 |
| work-independent-progress-1219 | #783–#785 按就绪问题唤醒模型。发送前核验修订，模型判断期间可推进获准的独立后继。 |
| autonomous-harness-1218 | 原生 Pi 使用工作状态生成决策视图，宿主执行已授权的读取图，登记模型请求并处理更正。 |
| decision-baseline-1218 | 撤回主会话上下文试验，恢复原有执行路径。 |
| gateway-observations-1218 | PR #736–#738 业务声明、行动指针与分区缺口。local-dev 独立验收。 |
| preview-compact-compose-20261217 | PR #733 合入大预览重数组折叠、`agent_tools_execute` 顶层键报错提示与 `thin-context` 路由；`local-dev` 与 `dky3-dev` 部署验证通过 |
| gateway-execution-tuning-20261217 | PR #730 合入网关执行链中立调优（终态 `succeeded` 即停、大观测摘要优先键、显式冲突叫停与禁 `wait=0` 空轮询）；历史部署已演进至 `8f92fde33` |
| intranet-incremental-build-ci-slim | PR #727 合入内网离线增量构建器与轻量 CI 门禁瘦身；无运行代码变更，四环境部署不变 |
| provider-stream-abort-recovery | PR #725 合入提供方流中断诊断、SSE 重试与脱敏回执；local-dev 与 dky3-dev 部署验证通过 |
| lazy-conversation-history | PR #721/#722 合入 E1 按需历史；dky3-canary 与 dky3-stable 当前保留部署来源 |
| capstone-artifacts-m3-20261214 | PR #700 合入 capstone-artifacts M3 权威只读注入、Sources 过期提醒与 GB 级有界切片 |
| capstone-artifacts-m2-20261214 | PR #698 合入 capstone-artifacts M2 全 9 类能力、副驾一体、同名防碰撞与 HTML/MD 格式治理 |
| capstone-artifacts-m1-20261214 | PR #696 合入 capstone-artifacts M1 内网安全底座、增量表桥、共存「制品工坊」与专属 CI 门禁 |
| failure-diagnostics-merge-20261208 | PR #634 合入模型总时限诊断和历史工具记录恢复，local-dev 真实历史重放通过 |
| workspace-user-auth-merge-20261206 | PR #616 合入用户账号、Cookie 会话与工作空间 RBAC，隔离 account E2E 与 local-dev `3a924c8dc65f` 验收通过 |
| enterprise-workbench-merge-20261206 | PR #610–#614 合入企业工作台 Waves 1–4、协议对齐及 local-dev `bb441e20b968` 验收 |
| shared-workspace-lanes-20261205 | PR #594–#600 合入共享工作空间管理、PG 数据导图/网关注册表与双泳道灰度隔离 |
| slice-view-v2-merge-20261204 | PR #577 合入网关切片视图 V2、自动目录刷新与轻量 BM25F 发现 |
| gateway-mindmap-rebuild | PR #582 按原型标准重做数据导图 UI、布局、目录合并与候选边界 |
| independent-debug-merge-20261126 | PR273 合入独立 Debug 调查 |
| mission-autonomous-merge-20261121 | PR195 合入 Mission 直办、混合委派与部分交付 |
| continuous-task-context-merge-20261121 | PR193 合入 Goal 自主修订、旁支恢复和部分交付 |
| native-durable-merge-20261119 | PR162 合入、本机部署来源和重启验收 |
| session-goal-merge-20261119 | PR153 合入与两步 Goal 验收 |
| control-delegation-merge-20261117 | 阶段二重要dev合并；精确受检来源与本地验证入口 |
| resource-range-implementation-20261115 | 已接受范围读取dev合并；更广资源需求未整体接受 |
| result-rows-merge-20261115 | PR113合入dev的重要交付节点 |
| release-v1-1-0 | 用户指定的重要发布v1.1.0；main精确接受源与annotatedtag |
| presentation-merge-20261114 | PR104正式合入dev的PPT与直接调用方基线 |
| gateway-capability-merge-20261107 | PR98能力发现与执行链主要合并 |
| workspace-merge | 企业工作空间主要合并 |
| grid-scale-merge | 电网能力主要合并 |

## 全景关键提交

主视图按功能交付区间合并关键提交；精确节点用作来源与部署绑定。完整功能盘点见 [线上到本地的功能范围核对](DEPLOYMENT-FUNCTION-SCOPE.md)。归档只放底部详情。

| ID | 提交 | 通道 | 名称 | 状态 | 功能增量 | 功能包 |
| --- | --- | --- | --- | --- | --- | --- |
| offline-gates-local-b56b4cd19-1224 | b56b4cd19 | main | 离线形式化闭环、d55705 轮询风暴修复与本地重建基线 | #851/#853/#855/#856 已合入，local-dev 全角色重建 `b56b4cd19` 通过 | 汇总 PR #851（`RequirementDelivery.lean`/`RequirementDelivery.tla` 与 `object_id_is_not_measurement_source` 拦截）、PR #853（根治 `d55705` 23,880 次恢复检查风暴及 6 组历史候选回归）与 PR #855（9/9 Lean 门禁合流、Node 699/699 全绿与 `tools/offline_replay/` 5,328 点离线回放评测），Kernel 零改动；`local-dev`（`:5174` / `:8767`）经 `make capstone-local-rebuild` 全角色重建就绪（后端共享镜像 `d8155007e68d`，`general-pi` `5862238f3f36`，8/8 健康，`SGAI-AH4` 就绪，API 与执行器内 PR #851/#853 运行时门禁及 Chrome `local-dev · b56b4cd19` 登录隔离核验通过） | shared-agent |
| national-features-3f95aec16-1224 | 3f95aec16 | main | 国调总线预计算特征服务形式化接入与 SGAI 算例联动 | #849 已合入，dky3-dev / dky3-canary 双泳道部署与探针验证通过 | 新增 Lean 4 `NationalFeaturesPolicy.lean`（12 定理/12 变异/218 决策）与 TLA+ `NationalFeatures.tla`（NF1–NF6，182 状态与 6 故障回放，接入 `check.py`），Kernel 零改动；在数据网关适配器落地日特征覆盖/极值/毫秒→北京时间/`source_reported_only`/线路双端独立/母线禁电量门禁、`feature_window_empty` 空窗保护与远端/限流/超时同批次熔断（`WeakMap(gateway)` 会话隔离）、月特征 `query_national_month_features` 按目录动态显隐与未核实提示，以及 SGAI 算例 `injection_verified`/`thermal_rating_verified` 透传展示与峰谷精确时刻匹配/`real_power_flow_ready` 阻断；`192.168.72.66` 构建并隔离预检 4 个 `linux/amd64` 镜像（后端 `9cd5be336cfd`、执行器 `6ebcb2fdb924`、dev-app `63dec54507f6`、canary-app `d4936f060190`），通过 `canary_compatibility_guard`，依次完成 `dky3-dev`（`:5176`，探针 `attempt_81532a59fdb711b4` 13 tools / 6 gateway successes / 6 steps）与 `dky3-canary`（`:5175`，探针 `attempt_02320a079f232c20` 10 tools / 6 gateway successes / 4 steps）升级、重启、浏览器实页版本与历史/执行记录回读验收；`dky3-stable` 维持 `e812f6d2f` 未动 | shared-agent |
| national-features-local-47e3c7ede-1224 | 47e3c7ede | main | 国调预计算特征服务本地重建基线 | #849 受检祖先提交，local-dev 已升级至 `b56b4cd19` | 历史 `local-dev` 同树重建来源（镜像 `4b1c02fc31b7`，已升级至 `b56b4cd19`） | shared-agent |
| dky3-dev-canary-767101fea-1224 | 767101fea | main | 恢复内网可选专业求解器启动契约并升级 dky3-dev / dky3-canary | #847 已合入，已演进至 3f95aec16 | 恢复 `configs/runtime/host-runtime-v1.json` 中 `required_families: ["native"]`、`optional_families: ["pandapower", "pypsa"]`（保留 `CAPSTONE_GRID_MODEL_LIBRARY_DIR=/opt/capstone-sgai-models`），通过 `test_host_runtime_contract.py` 77 项与 `canary_compatibility_guard`；`192.168.72.66` 构建并隔离预检 4 个 `linux/amd64` 镜像（后端 `2a132a3b2d90`、执行器 `7bc3b434e4cd`、dev-app `faf32902308c`、canary-app `9cee03dbf5e3`），依次完成 `dky3-dev`（`:5176`，探针 `attempt_fc42a635524ea871` 10 tools / 5 gateway successes / 8 steps）与 `dky3-canary`（`:5175`，探针 `attempt_dac66b2a0c03f67e` 9 tools / 6 gateway successes / 4 steps）升级、重启、浏览器实页版本与历史/执行记录回读验收；`dky3-stable` 维持 `e812f6d2f` 未动 | shared-agent |
| s01-full-chain-closure-1224 | ae5b8ee91 | main | S01 全链形式化修复路由、静默发现工具加载门控与指纹规范化 | #845 已合入，local-dev 同版重建 `ae5b8ee91` 通过 | `Reader.lean` 新增 `RepairRoute`（3 定理）与 `allowOpenToolLoader`（3 定理），合计 72 发布定理/75 守卫变异拦截，Kernel 零改动；静默发现下 `workMenu.published` 绑定至 `gatewayActive` 且收紧 `agent_tool_load`（消除 20 次空转）；`NativeMaterials.available()` 16 项窗口按 `attached -> 原始上传 -> 历史产物` 排序并引导解压入 `./tmp/`（消除 CSV 产物污染）；`_presentation_admitted` 拦截伪造 `TOOL(...)` 文本并在提交门禁追加防重算诊断；`native-work.mjs` 规范化 `agent_resource_read`/`bash` 字符串整数指纹防止 AJV 强转引发 `InvalidPlan` 崩溃；`tool-result-context.mjs` 零增量预算支持长输出首尾预览；`trace_check.py` TLC 超时升至 600s。S01 Round 9 双轨盲测 8/8 轮次全部 `attempt_completed` 且 8/8 通过 TLC（`rc=0`，含 513 事件大迹），Track A 线路有功 119/122（97.5%）`<0.1 MW`，Track B 第 5 轮自主生成 104 站/123 对 `grid_topology_final.json` 主交付卡 | shared-agent |
| s01-formal-work-fixes-1224 | b789f3a4a | main | S01 形式化材料绑定、精简工作 Schema 门控与多主交付修复 | #841 已合入，曾用于 local-dev 重建 | `Reader.lean` 新增 10 条形式化定理（`MaterialBindMode`/`allowWorkDeliver`/`allowWorkChanges`，合计 66 定理/69 变异拦截，Kernel 零改动）；支持动态 `CAPSTONE_INPUT_` 遍历与精确 `resource_id`/目录绑定；统一修复提示与 `agent_work.deliver` 门控并隐藏纯本地模式图变更字段 `changes`；`compactWork` 注入 `.capstone-products.json` 多 `slot` 主交付卡契约与只读目录/未打开文件提示；非表格文件隐藏 `agent_series_analyze`；`trace_check.py` 锚定最终状态汇总行并将 TLC 堆升至 `-Xmx2g`。S01 Track A 自主产出并校验双 `primary` JSON 交付卡（96/104 站电压 `<0.01 kV`、TLC 61/288 事件通过），Track B 第 1 轮精准去重 104 站、前 5 轮通过 TLC；同步收口 PR #840 多节点 SGAI 预置清理并验包 S02 与 11 组历史候选库 | shared-agent |
| sgai-multibus-cleanup-1224 | af06add11 | main | 多节点 SGAI 预置清理与 IEEE 级真实算例交接 | #840 已合入，曾用于 local-dev 重建 | `deploy/stage_sgai_presets.py` 增加 `--min-buses 4` 与 `station_equivalent` 自动分页发现，移除 6 个 2 节点局部单线实验（仅保留 `SGAI-AH4`），并发布数据网关 IEEE-14/39/57/118 级真实算例需求交接单 | national-grid-cases |
| formal-entry-delivery-gate-1224 | 2c1678b69 | main | 状态机默认准入、提交前展示门禁与智能确定性摘要 | #838 已合入，曾用于 local-dev 重建 | `Reader.lean` 新增 `resolveEntryMode`（12 项决策/5 定理）与 `commitGate`（32 项决策/3 定理），合计 56 定理/59 变异拦截；`thread_input.py` 默认省略 `work_mode` 进入 `aligned` 状态机主链；`native_work.py` 与 `native-work.mjs` 在提交前强制执行与 `delegated_runtime` 同源的展示门禁（隔离容器零 `capability_agent.application` 依赖），关闭 G-1 事后 `answer_presentation_invalid` 清空漏洞；新增零二次 LLM 的确定性智能核心摘要（`extract_core_summary`）及前端智能折叠阈值，长报告生成≤480字核心直答，简明回答直接展开不误折叠；第 2 轮实测 G-1（省 `work_mode`）、G-2 与 `SGAI-L02`–`L06` 全通过 | shared-agent |
| on-demand-gateway-1224 | fe7e1fbea | main | 缺省网关配置项、会话延迟绑定、按需先验与统一色标 | #836 已合入，曾用于 local-dev 重建 | 缺省数据网关收归配置项（支持设为「无」及删除并修复重启复活与新增表单空名称问题）；普通/本地算例会话保持无数据网关，仅实际访问网关时动态绑定并锁定（G1）；任务级按需静默发现数据网关与延迟发射 `prior_loaded`（G2）；左栏默认展示全部会话并改用绿/橙/紫高区分度 7px 网关色标；`local-dev` 精简保留本机联调/三区试用/内网联调并按真实网关调用历史校准会话绑定 | shared-agent |
| field-calibration-1224 | 203272deb | main | 实战验证校准（S1–S7、SGAI 静默发现与多槽位双主交付） | #834 已合入，曾用于 local-dev 重建 | 修复 `RuntimeHost` 漏传 `CAPSTONE_GRID_MODEL_LIBRARY_DIR`（解除 SGAI 7 算例阻断）、实现无模型会话 `silent_discovery` 静默按需电网发现、`ProductDelivery.lean` 扩至 10 定理/10 变异/106 判定与 TLC 9/9 回放（PD7–PD8）、落地多槽位并列 `primary` 默认卡片展示；`local-dev` S1-Micro/S2/S3/S4-A/S4-B/S5/S6/S7 全矩阵 0 违规通过。[实战报告](../reviews/2026-12-24-stage1-to-stage3-field-calibration.md) | shared-agent |
| product-delivery-closure-1224 | 4d9ee8d2c | main | 制品交付形式化闭环（PD1–PD7）与新开发基准 | #832 已合入，曾用于 local-dev 重建 | Lean 4 `ProductDelivery.lean`（7 定理/7 变异/84 判定）、`ProductDelivery.tla`（358 状态/7 真实入口反例回放）、白名单草稿隔离、唯一 `primary` 收敛、4 元组幂等终态密封、跨轮不可变版本链与 PD6 答案-主表终态门禁；16 站 `station-ranking-v1` 7 轮 0 违规且 16/16 与 `reference.csv` 精确对齐。[设计](../superpowers/specs/2026-12-23-product-delivery-formal-closure-design.md) | shared-agent |
| sgai-presets-unified-1223 | fb56cd953 | main | SGAI 7 预置算例与状态机双引擎统一执行 | #829 已合入，曾用于 local-dev 重建 | 全部 7 个 pandapower 可算 SGAI 预置算例（`SGAI-AH4`、`SGAI-L01`–`L06`）统一进入注册算例与输入区「电网算例」，普通/企业会话接入状态机执行链并实现两态上下文隔离与 `PypsaDomainToolService` | national-grid-cases |
| local-dev-gateway-align-1222 | 14e419aed | main | local-dev 锁定 App 与网关自动对齐 | #821/#822/#824 已合入，曾用于 local-dev 重建 | `deploy/rebuild_local.sh` 分离锁定工作树 `.capstone-agent/local-dev-app` 并替换旧 Vite；`GatewayConnectionRegistry` 周期检测漂移自动重载契约（progressive 零误触发）与前端事件广播 | shared-agent |
| national-grid-cases-1222 | 18d074f45 | main | 真实电网算例 P0 与 r39 多站等值 | #819 已合入，曾用于 local-dev 重建 | Lean 4 共享策略、GridCase.tla 回放、pandapower/PyPSA 制品闭环、r39 station_equivalent 与旧网关降级。[P0 设计](../superpowers/specs/2026-12-22-national-grid-cases-design.md) | national-grid-cases |
| dky3-work-1220 | 333316b6c | feature | 网关自动初始化 | 两端就绪，业务部分通过 | 画像与目录摘要一致。工作区经验独立。[实测记录](../reviews/2026-12-20-dky3-dev.md) | shared-agent |
| dky3-users-1220 | f03f6990b | feature | 三区直接发送与执行进展 | 三端真实任务与接口读回通过 | 直接发送、独立停止和网关初始化。[上线核验](../reviews/2026-12-20-dky3-user.md) | shared-agent |
| delivery-1221 | 6fd9564c1 | feature | 附件计算与答复交付 | 三区合成验证通过，原任务追问未通过 | 附件路径与授权工具、答复排版和恢复。[验证记录](../reviews/2026-12-21-attachment-delivery.md) | shared-agent |
| chain-1222 | aab19b7de | main | 新版推理执行链 | #811 已合入，#812 修正测试类型 | 状态机按需唤醒模型，保留证据与可继续的结果。[验证记录](../reviews/2026-12-22-harness-verification.md) | shared-agent |
| stable-delivery-1223 | e812f6d2f | feature | 三区稳定版文件交付 | 重启、版本、网关与历史回读通过 | 支持 GBK XML 预览，异常正文保留已保存文件入口。[记录](JOURNAL.md) | shared-agent |
| admin-space-1222 | 5ec09ed5a | feature | 管理员访问个人空间 | 三区稳定版单项更新通过 | 保留管理员身份，按空间执行任务。[实测](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| deployed-version-1222 | c29c0417e | feature | 开发环境统一版本 | 本机和三区开发已核对 | 新版推理执行链及九位 Git 版本。[实际记录](../reviews/2026-12-22-harness-verification.md) | shared-agent |
| inline-bold-1221 | 8553dee82 | feature | 结构化答复加粗 | 八项测试、类型和实测回放通过 | 卡片和列表中识别成对加粗符号。[验证记录](../reviews/2026-12-21-attachment-delivery.md) | shared-agent |
| product-source-1219 | de180f7e9 | main | 开发环境源码比对 | 25 项前端和 187 项 Python 检查通过，类型检查与远端聚焦检查通过 | PR #794。[记录](../reviews/2026-12-19-dky3-work.md) | shared-agent |
| work-closure-1219 | c2c0a6f76 | main | 状态约束可选动作与交付 | 本机 80 项聚焦检查通过，补测 7 项通过 | PR #793。[验证记录](../reviews/2026-12-19-dky3-work.md) | shared-agent |
| dky3-work-1219 | 8d1d02042 | main | 三区开发环境启用状态调度 | 四端健康，五份源码摘要一致 | [验证记录](../reviews/2026-12-19-dky3-work.md) | shared-agent |
| work-access-view-1219 | a306731b0 | main | 工作区访问限制与诊断分离 | 本机就绪，macOS 聚焦检查通过 | PR #790。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-reused-decisions-1219 | 580a5570e | main | 复用回执和异常优先级 | 本机就绪与调度回归通过 | PR #789。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-repair-progress-1219 | 90a616fd7 | main | 未决操作与无进展恢复 | 本机与 macOS 聚焦检查通过 | PR #786–#788。[恢复验证](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-decision-readiness-1219 | 9e27aeeff | main | 暂停路径与在途读取 | 本机就绪与调度回归通过 | PR #787。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-recovery-guard-1219 | 417ad606b | main | 改令与交接保留未决状态 | 本机就绪与调度回归通过 | PR #786。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-independent-progress-1219 | 0d73b43c3 | main | 按状态唤醒与独立执行 | 发送许可、相关等待与独立执行回环通过 | PR #783–#785。[调用控制](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-dispatch-fence-1219 | 3c70ff66a | main | 主模型发送前确认 | 本机就绪与调度回归通过 | PR #784。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-wake-control-1219 | cee5e3204 | main | 局部决策与条件等待 | 本机就绪与调度回归通过 | PR #783。[调度记录](../reviews/2026-12-18-work-runtime.md) | shared-agent |
| work-source-support-1219 | ea0cb3605 | main | 判断依据适用范围 | SDK 回环与本机就绪通过 | PR #782。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-mode-choice-1219 | 491cd9eff | main | 会话对齐选择与能力边界 | SDK 回环与本机就绪通过 | PR #781。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-findings-1219 | 471446f84 | main | 正式判断编号与草稿隔离 | SDK 回环与本机就绪通过 | PR #780。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-verified-sets-1219 | e5f97bdf4 | main | 同批原件的集合与重数核对 | SDK 回环与本机就绪通过 | PR #779。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-review-delivery-1219 | ee51df913 | main | 保留已选原件与未展示的定位信息 | SDK 回环与本机就绪通过 | PR #778。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-issued-jobs-1219 | 3ebcf5354 | main | 按选择接续已签发的状态查询 | SDK 回环与本机就绪通过 | PR #777。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-capability-view-1219 | 5b9b65897 | main | 按职责展示获准能力与适用条件 | SDK 回环与本机就绪通过 | PR #776。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-handoff-runtime-1219 | db5853eb7 | main | 隔离执行器接续修复 | SDK 回环与本机就绪通过 | PR #775。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-resume-grants-1219 | 5f95e1068 | main | 交接准入与新回执进展 | 本机就绪，跨会话实测失败 | PR #774。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-delivery-1219 | b36fcc1c3 | main | 同一决策交付依据和正文 | SDK 回环与本机就绪通过 | PR #773。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-coverage-1219 | f9c3b88c9 | main | 交付问题与依据 | SDK 回环与本机就绪通过 | PR #772。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-objectives-1219 | 51a09f602 | main | 按目标收齐关联检查 | SDK 回环与本机就绪通过 | PR #771。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| alignment-choice-1219 | cf46750cf | main | 重大分歧由用户明确选择 | SDK 回环与本机就绪通过 | PR #770。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-affordances-1218 | 7ba217d37 | main | 核实原件与执行接续 | SDK 回环与本机就绪通过 | PR #769。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| reader-progress-1218 | f61fc4d6e | main | 主会话关键进展 | SDK 回环与本机就绪通过 | PR #768。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-updates-1218 | ee99e2b95 | main | 核准后发布主会话进展 | SDK 回环与本机就绪通过 | PR #767。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-convergence-1218 | ad3ee9fd7 | main | 改令后隔离原件，识别重复检查 | SDK 回环与本机就绪通过 | PR #766。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-bindings-1218 | a0087372b | main | 核验后交接原始请求 | SDK 回环与本机就绪通过 | PR #765。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-decisions-1218 | 12b445054 | main | 业务判断同行动一起保存 | SDK 回环与本机就绪通过 | PR #764。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-correction-1218 | b36c55889 | main | 改令后保留独立成果 | SDK 回环与本机就绪通过 | PR #763。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-review-1218 | 24b766e7a | main | 从新材料判断何时继续 | SDK 回环与本机就绪通过 | PR #762。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-actions-1218 | 4a9c3a3db | main | 决定与依据驱动连续执行 | SDK 回环与本机就绪通过 | PR #761。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-continuity-1218 | a6355070f | main | 按工作节点检查原件 | SDK 回环与本机就绪通过 | PR #760。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| work-catalog-1218 | 6c23f130a | main | 业务判断与读取目录 | SDK 回环和定向 CI 通过 | PR #759。恢复跨轮读取引用。[对照记录](../reviews/2026-12-18-work-validation.md) | shared-agent |
| autonomous-harness-1218 | ba8519921 | main | 接入自主工作状态与执行图 | 原生回环及范围 CI 通过，业务对照发现重复读取。 | PR #756–#758。[接入记录](../reviews/2026-12-18-work-harness.md) | shared-agent |
| decision-baseline-1218 | 254278dc6 | main | 恢复主会话执行基线 | 非文档树一致，Node 123/124 | 撤回 #741–#745 的运行时与测试改动。[复盘](../reviews/2026-12-18-agent-execution-research.md) | shared-agent |
| agent-turns-1218 | 5a9daef59 | main | 按回执精简上下文 | Node 129 项通过 | 支持多值筛选、无网关权限的本地助手与单轮精简。[设计](../superpowers/specs/2026-12-18-agent-turns.md) | shared-agent |
| gateway-observations-1218 | 4baef85a9 | main | 网关声明与同源缺口 | 本机 Node 127 项、Python 100 项通过 | 压缩后保留目标与指标对应关系，按回执指针核对行动，并传递组合调用的分区缺口。[联调](../reviews/2026-12-18-gateway-observations.md) | shared-agent |
| preview-compact-compose-20261217 | 8f92fde33 | main | 预览重数组折叠与组合参数纠错 | 本地 Node 91/Pytest 179/ci_scope 152 全通；local-dev 与 dky3-dev 增量上线（88.58s）验证通过 | `boundToolResult` 起始深度提至 7 并折叠 `points`/`windows`/`rows` 等重数组，保留 `by_data_source[*].aggregates`；`agent_tools_execute` 明确报出多余顶层键与合法写法，并沉淀 `data-gateway` 第 2 轮交接单。[PR #733](https://github.com/uukuguy/capstone/pull/733) | shared-agent |
| gateway-execution-tuning-20261217 | 169ab34a9 | main | 网关执行链中立调优 | macOS thin-context 门禁 6m24s 通过；曾上线 local-dev 与 dky3-dev，已演进至 8f92fde33 | `awaitJob`/历史续行遇 `state=succeeded` 即停；大观测裁剪优先保留 `hourly_summary`/`aggregates`/`next_actions` 等摘要键；引导区分 `next_actions: []` 叫停与禁 `wait=0` 空轮询。[PR #730](https://github.com/uukuguy/capstone/pull/730) | shared-agent |
| intranet-incremental-build-ci-slim | a7c449a45 | main | 内网增量构建器与轻量 CI 门禁瘦身 | macOS intranet-deploy 门禁 1m49s 通过；仅部署脚本与 CI，运行部署不变 | 新增 deploy/intranet/incremental_build.py 离线源码增量构建（125.33s 实测），优化 verify.yml npm 缓存、治理门禁解耦、failure-delivery 瘦身并新增 intranet-deploy 门禁。[PR #727](https://github.com/uukuguy/capstone/pull/727) | shared-agent |
| provider-stream-abort-recovery | 5511bff40 | main | 提供方流中断自动重试与失败诊断 | macOS failure-delivery 门禁及 local-dev、dky3-dev 部署验证通过 | 中继检测非标准 finish_reason（如 abort）、SSE error 帧与零输出流，SDK 自动重试并持久化脱敏诊断到失败回执与前端。[PR #725](https://github.com/uukuguy/capstone/pull/725) | shared-agent |
| lazy-conversation-history | 77becf9d2 | main | 多轮会话按需加载 | macOS 门禁通过；dky3-canary 与 dky3-stable 保留部署源 | 首屏只读最近页，向上滚动续页，所选执行明细独立读取。[实测](../reviews/2026-12-15-full-history-opening.md#内网部署复核) | shared-agent |
| progressive-history-reading | 5b4938603 | main | 多轮会话渐进阅读与主动定位 | macOS 门禁通过，历史部署 | 分批显示历史，所选原指令直接读取。[实测](../reviews/2026-12-15-full-history-opening.md) | shared-agent |
| full-history-opening | 05c356765 | main | 多轮会话完整历史打开与滚动 | macOS 门禁通过，历史部署 | 集中发布历史，按需展开执行明细。[实测](../reviews/2026-12-15-full-history-opening.md) | shared-agent |
| thread-open-round2 | 48bf52344 | main | 多轮会话打开第二轮 | macOS 门禁通过，local-dev 已重建 | 复用工作区访问模式，首屏前恢复会话选择。[分段实测](../reviews/2026-12-15-thread-open-round2.md) | shared-agent |
| capstone-artifacts-m3-20261214 | 78dc96af | main | capstone-artifacts M3 权威数据注入与 GB 级切片 | macOS capstone-artifacts 门禁 4m21s 通过；未部署 | pandapower/pypsa 与 reviewed-retrieval 权威只读注入、SHA-256 指纹不可变、Sources 过期提醒与原子重绑及 GB 级有界切片。[PR #700](https://github.com/uukuguy/capstone/pull/700) | capstone-artifacts |
| capstone-artifacts-m2-20261214 | 82c9bd94 | main | capstone-artifacts M2 全 9 类与副驾一体 | macOS capstone-artifacts 门禁 3m15s 通过；未部署 | 全 9 类能力、artifact-editor 副驾场景、State B 收折、同名防碰撞、HTML 单文件与 .md 本地图片内网渲染及成果转工坊。[PR #698](https://github.com/uukuguy/capstone/pull/698) | capstone-artifacts |
| capstone-artifacts-m1-20261214 | f80d471c | main | capstone-artifacts M1 底座与安全闭环 | macOS capstone-artifacts 门禁 3m21s 通过；Docker 4900/4901 实测通过；未部署 | 上游固化、纯 IP 零 Cookie 隔离与零外联 CSP、RBAC 票据插件、增量 PG/S3 桥及共存期「制品工坊」分页。[PR #696](https://github.com/uukuguy/capstone/pull/696) | capstone-artifacts |
| sgai-rail-brand-title-20261213 | 305d870d | main | SGAI 品牌头对齐与部署页签标题 | macOS App 门禁通过；local-dev 与 dky3 三泳道 App 已更新 | 统一左栏品牌头尺寸与按钮样式，浏览器页签显示「智能体工作台 · <部署标签>」。[PR #693](https://github.com/uukuguy/capstone/pull/693) | shared-agent |
| dky3-rollout-20261213 | b318786b | main | local-dev 与 dky3 三泳道对齐部署 | local-dev、dky3-dev/canary/stable 均就绪，dev 实测产物通过 | 对齐部署多轮会话渐进打开、演进交付基线与交接记录，保留共享库及回退备份。[交接](RESUME-NEXT-SESSION.md) | shared-agent |
| thread-open | b32738c2 | main | 多轮会话优先显示最近消息 | macOS 通过，第二页挂起时可见首屏 | 复用快照，按游标补齐历史。目录、模型和调试状态独立加载。[实测](../reviews/2026-12-13-thread-open.md) | shared-agent |
| evolution-scale | da2d86e1 | main | 账户故障隔离和双宿主回退 | macOS 通过，账户实页复核通过 | 会话网关缺少执行器时保留鉴权边界，旧版客户端恢复真实回执。[验证](../reviews/2026-12-12-evolution-scale.md) | shared-agent |
| evolution-second | bda6b002 | main | 长任务、结论依赖和独立客户端 | 三个开发门禁通过，规模实测另记 | 失联检查隔离、局部重算、公开副驾制品。[验证](../reviews/2026-12-12-evolution-scale.md) | shared-agent |
| evolution-foundation | 772e0c65 | main | 三条演进主线的基础验证 | 真实回执一次执行，网关覆盖及公开接口复核通过 | 执行身份和恢复、逐步授权与来源复核、公开宿主兼容。[验收](../reviews/2026-12-12-evolution-foundation.md) | shared-agent |
| copilot-visibility | 2b8bf1f3 | main | 切换会话保留副驾开关 | macOS App 6m27s 通过，local-dev 实页通过 | 工作空间保存开关，主会话隔离草稿与引用。[PR #678](https://github.com/uukuguy/capstone/pull/678) | shared-agent |
| sgai-tab-title | ad124f7c | main | 页签标题统一为「智能体工作台」 | macOS App 门禁 2m27s 通过，local-dev 5174 实页 `document.title` 验收通过 | 主工作空间与 `index.html` 浏览器 `<title>` 统一为「智能体工作台」，消除「工作台」重复；历史兼容入口保留「电网分析 · 智能体工作台」。[PR #675](https://github.com/uukuguy/capstone/pull/675) | shared-agent |
| sgai-three-tier-brand | 77f810dc | main | SGAI 三段分层品牌头与中文主标题体系 | macOS App 全量 196 项门禁 5m30s 通过，local-dev 5174 实页三段式品牌头与加粗主标题全通 | 启用 `RailBrandHead` 三段分层品牌头（`SGAI` + 26×26 双控钮、28×28 徽标 + 加粗「智能体工作台」、英文副标 `CAPSTONE · AGENT WORKBENCH`），56px 紧凑居中与 `<页面> · 智能体工作台` 标题统一。[PR #673](https://github.com/uukuguy/capstone/pull/673) | shared-agent |
| sgai-family-spec-v2 | 21ccf6d3 | main | SGAI 家族设计规范 v2 对齐与指南入库 | macOS App 门禁 5m29s 通过，local-dev 5174 实页 48px 顶栏/宝石青绿徽标验收通过 | 升级同源宝石青绿 Keystone 徽标、收敛 48px 暖纸顶栏、统一 28×28 双控钮、补齐跨仓令牌与 `.badge.is-*` 别名并纳管接入指南。[PR #671](https://github.com/uukuguy/capstone/pull/671) | shared-agent |
| sgai-ui-copilot | c69d3b20 | main | SGAI 家族 UI 统一与副驾生命周期 | macOS App 门禁 2m06s 通过，local-dev 5174 实页 11 项通过 | 四波次对齐令牌与品牌、顶栏/划词召唤与清空副驾、56px 紧凑侧栏、⌘K 面板与数据导图 SVG 色彩。[PR #669](https://github.com/uukuguy/capstone/pull/669) | shared-agent |
| tool-failure-reason-20261211 | 51f1d4b4 | main | 工具失败原因与历史回放 | macOS 定向检查通过，浏览器回放本机旧记录并显示源端原因和请求号 | 在截取工具结果前提取诊断，旧目录搜索回执可恢复原有原因。[PR #647](https://github.com/uukuguy/capstone/pull/647) | shared-agent |
| review-trust-20261212 | 795aef02 | main | 副驾、提案与取数复核 | macOS 4m06s 通过，真实副驾成果与恢复通过。轨迹实例待修复 | 共享 Thread 协议和提案事务，核对来源修订与结果结构。[PR #651](https://github.com/uukuguy/capstone/pull/651) | shared-agent |
| review-replay-20261212 | af01c550 | main | 授权回放与逐项核对 | macOS 2m31s 通过，真实网关轨迹和版本化资源回读通过 | 按来源和参数复核，保留未知覆盖和缺失签认。[PR #653](https://github.com/uukuguy/capstone/pull/653) | shared-agent |
| copilot-recovery | 271a135a | main | 副驾直接选择线路 | macOS App 1943 项及构建 6m15s 通过 | 缺少模型提议时可手动定位和恢复。[PR #666](https://github.com/uukuguy/capstone/pull/666) | shared-agent |
| workspace-copilot-c4 | ec54c921 | main | 统一副驾联动任务和电网 | macOS App 1942 项及构建 4m26s 通过 | 任务与电网模块共享副驾，确认后定位线路或追加草稿。[PR #665](https://github.com/uukuguy/capstone/pull/665) | shared-agent |
| workspace-copilot-c3 | 62aaf996 | main | 随时唤起工作台副驾 | macOS 5m04s 通过，真实模型验证 | 侧栏支持选区提问和收起保留，附简报示例。[PR #662](https://github.com/uukuguy/capstone/pull/662) | shared-agent |
| copilot-host-c2 | 5d791208 | main | 副驾定制与宿主通知 | macOS 3m03s 通过，真实模型验证 | 支持快捷草稿和执行状态通知。[PR #660](https://github.com/uukuguy/capstone/pull/660) | shared-agent |
| recovery-c1 | 4c7b2c52 | main | 副驾会话恢复隔离 | macOS 2m53s 通过，local-dev 已重建 | 校验指定任务与运行身份，断流后仅展示公开事件。[PR #658](https://github.com/uukuguy/capstone/pull/658) | shared-agent |
| review-pilot-20261212 | c096cd8e | main | 副驾恢复与确认回查 | macOS 3m32s 通过，实际组件恢复并选择带来源的调用 | 轨迹与提案携带会话版本，丢失确认后回读裁决。[PR #654](https://github.com/uukuguy/capstone/pull/654) | shared-agent |
| failure-diagnostics-merge-20261208 | b011110a | main | 模型失败诊断与历史记录修复合入 dev | PR #634 定向 macOS 4m34s 通过，local-dev 历史会话重放通过 | 请求超时原因入终态，历史缓存先保留工具执行记录。[PR #634](https://github.com/uukuguy/capstone/pull/634) | shared-agent |
| failure-diagnostics-deployment-20261208 | 7975e9ac | feature | 模型超时诊断与历史工具记录 | PR #634 定向 macOS 检查通过；local-dev 与 dky3 三泳道源码核对通过 | 保留请求超时原因，历史恢复优先保留工具记录。[环境台账](#环境台账) | shared-agent |
| workspace-auth-cookie-isolation-20261206 | dc372e6a | main | 跨端口 Cookie 隔离、403 切号与空间持久化 | PR #620 macOS CI（4m10s）、local-dev 及 dky3 三泳道同上下文 Playwright 全通 | 可配置 `CAPSTONE_AUTH_SESSION_COOKIE_NAME`、403 显示当前登录账号与一键切号、切换空间持久化 `default_workspace`。 | workspace-user-auth |
| workspace-seamless-rollout-20261206 | 5bbeb4cc | main | 无感工作空间接入与四环境 account 上线 | PR #618 macOS CI（4m22s）、local-dev 及 dky3-dev/canary/stable Playwright 全通 | 新增 `CAPSTONE_AUTH_SEAMLESS_WORKSPACE_USERS_JSON` 与 `/api/v1/auth/seamless`，清理工作空间并启用 `account` 模式与 `ndcc-auto` 无感直入。 | workspace-user-auth |
| workspace-user-auth-merge-20261206 | 83194d2b | main | 工作空间归属与用户登录（RBAC + Cookie 会话） | PR #616 macOS CI（2m14s）、真实 PG account E2E 与 local-dev `3a924c8dc65f` 重建通过 | `CAPSTONE_AUTH_MODE` 三模式、个人/共享工作空间隔离、`owner`/`editor`/`viewer` 成员管理、`AuthGate`/`AccountMenu`/`AdminUsersModal` 及只读守卫。[设计规范](../superpowers/specs/2026-12-06-workspace-user-auth-design.md) | workspace-user-auth |
| enterprise-workbench-merge-20261206 | 0e6bda4f | main | 企业工作台 Waves 1–4 与协议头对齐 | local-dev 同镜像 `bb441e20b968` 重建、1440/1280/390 实页与 ZIP 打包通过 | 暖纸工作台壳、布局预设、有界 ZIP 打包、双视角上下文、TaskPlan、三层输入区、⌘K 快捷面板与协议头对齐。[设计规范](../superpowers/specs/2026-12-05-enterprise-workbench-ui-design.md) | enterprise-workbench-ui |
| gateway-directory-facts-20261205 | 27c92fca | main | `gateway-directory-facts/1` 与原 dky3 三泳道基线 | PR #604–#609 合入 dev，`27c92fca` 作为 `general-pi` 执行器基线继续沿用 | 中立数据导图契约与按需引导、本地 Vite 实时版本号及内网 8012 模型调优。 | gateway-mindmap |
| shared-workspace-lanes-20261205 | 94ae0415 | main | 共享工作空间与双泳道隔离 | macOS `shared-workspace-lanes` 门禁通过，`dky3` 共享存储双泳道切流就绪 | `execution_lane` 隔离、PG 数据导图/网关注册表、受管工作空间切换与双泳道兼容守卫。 | shared-workspace-lanes |
| hosted-network-policy | f63f1e49 | main | 托管外网策略授权 | macOS 门禁及独立 PostgreSQL 检查通过 | 托管修改全局外网策略要求操作员凭证，本机保留开关。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| hosted-gateway-default | e170a7dc | main | 托管网关选择与共享默认值授权 | macOS 门禁、独立 PostgreSQL 及安装镜像检查通过 | 托管匿名选择只绑定当前 Thread，共享网关管理要求操作员凭证。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |  |
| hosted-grid-source | 6c9e2bfb | main | 托管部署级电网数据授权 | macOS 访问门禁与安装镜像权限检查通过 | 托管部署级读取需要操作员权限，工作台通过当前 Thread 读取。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |  |
| simulator-evidence-write | 21a34d86 | main | 模拟器证据写入失败清理 | macOS 专项及安装镜像验证通过 | 保留旧证据并清理失败写入的临时文件。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |  |
| goal-archive-resume | 8fd70e15 | main | Goal 归档与恢复 | macOS Goal 门禁与安装镜像验证通过 | 归档期间排除候选，恢复后接纳待处理命令。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |  |
| control-receipt-read | f7277497 | main | Control 旧回执读投影 | macOS 专项与安装镜像探针通过 | PostgreSQL 读取剔除旧回执，事务保留迁移和精确重放。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| backend-resource-cache | f16e3ca0 | main | 后端资源构建缓存 | macOS 打包与本地镜像验收通过 | 缓存不进入运行镜像，四角色共用镜像。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| gateway-event-provenance | 26810f79 | main | 网关事件来源校验 | macOS 专项与安装镜像探针通过 | 已登记工具的电气视图经宿主标记后通过 Native HTTP 解析。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| mission-equipment-resume | 55a77d07 | main | Mission 设备变更恢复 | macOS 委派门禁与安装镜像探针通过 | 版本变化交回组织者，恢复准入使用同一目录。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| gateway-worker-verification | 6a3db10b | main | 网关事件与恢复回归 | macOS 门禁与安装镜像验证通过 | 先前本地验收镜像的源码。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| gateway-event-admission | 8cdf9153 | main | 网关事件准入 | macOS 拓扑门禁与安装镜像验证通过 | 按当前任务的已登记工具生成来源视图。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| gateway-response-loss | bb051c7b | main | 网关响应丢失诊断 | macOS 会话运行时门禁通过 | 中继按任务和调用定位诊断。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| gateway-composition-catalog | 5ca3bd59 | main | Native 组合工具网关准入 | macOS 门禁与安装镜像探针通过 | 依据发布目录和工具授权开放组合工具。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| goal-planning-deleted-candidate | 614f5722 | main | Goal 规划和复核候选删除竞态 | macOS 门禁与安装镜像验证通过 | 跳过已删除候选并继续同批次。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | |
| goal-deleted-candidate | 880955bc | main | Goal 续行候选删除竞态 | macOS Goal 门禁与安装镜像验证通过 | 跳过已删除候选并继续同一批次。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| debug-source-sync-post | 046c8472 | main | 调试源码显式同步 | macOS 调试门禁通过 | GET 读取网关缓存；POST 刷新契约并同步缺失归档。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| workbench-preparation-post | b4cef947 | main | 工作台显式准备 | macOS 本地开发入口门禁通过 | GET 只读访问状态；POST 准备已配置 worker 并返回就绪流。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| debug-observation-types | 23042f1b | main | Debug 与 Native 类型检查 | macOS 调试门禁通过，Pyright 零错误 | 校验调试响应格式；保留 Linux 进程身份核对。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| debug-evidence-read-only | 346800ef | main | 调试证据只读下载 | macOS 调试门禁及独立 PostgreSQL 验证通过 | POST 创建快照；GET 读取指定或最新已保存快照。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| historical-product-reference | 7507e47d | main | 历史产物引用 | macOS 产物引用门禁通过 | 已接纳的历史选取保存为固定资源版本；来源失效后可按摘要回读。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| thread-material-reference | 26c16e82 | main | Thread 材料不可变引用 | macOS 门禁和真实续行文件回读通过 | 新提交保存固定材料版本引用；续行按引用读取材料。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| deferred-resource-verification | 970ccb60 | main | 大文件后台校验 | macOS 门禁通过，local-dev 超过 1 GiB 上传回读通过 | 客户端持原上传身份等待持久校验，worker 续租后发布资源版本。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| native-stream-publication | 4e97b5af | main | Native 产物分块发布 | macOS 定向门禁通过，候选 MinIO 回读成功 | 增量、终态与退出恢复沿同一分块写入和回读路径发布产物。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| harness-storage-contracts | 6d0483c8 | main | Harness 与对象存储契约 | macOS 定向门禁通过 | 恢复 Harness 执行类型分析，明确对象存储分块读取及产物重试契约。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| control-active-runtime | 14f5c278 | main | Control 活跃列表 local-dev | API 和三类 worker 就绪，PostgreSQL 可见新索引 | 宿主与 API 镜像中的 Control 存储实现摘要一致。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| control-active-list | d93abeea | main | Control 活跃列表索引 | macOS 专项通过，local-dev App 版本端点已观察 | PostgreSQL 使用部分索引直接读取活跃记录，保留现有筛选和排序。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| worker-claim-preflight | a28878cf | main | Worker 空队列预检与并发执行 | macOS 专项通过，local-dev 双指令并发完成 | 空扫只读一次待处理状态，保留并发领取与锁释放后重试。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | local-dev |
| resource-publication-recovery | 2ed0f20e | main | 资源恢复与历史交付回读 | 61 项资源测试通过，local-dev 回读四份交付物 | 就绪发布中断后可再次拼装，执行副本支持原始文件名。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| historical-product-context | 34e53280 | main | 历史产物上下文边界 | 27 项 PostgreSQL 产品测试通过，local-dev 运行镜像复核通过 | 每次渲染以新的配对标记包围元数据、正文和不可用提示。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| native-resource-staging | 306e820b | main | 大文件续传与并发暂存 | dev 29 项测试通过，local-dev API 与 App 就绪 | 支持配置变化后的续传、独立任务并发和中断清理。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| mission-reviewed-products | 93312d99 | main | Mission 暂停产物读回 | 真实 Mission 恢复后交付，七项验收通过 | 保留已核实文件引用并授权组织者读取。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| mission-child-recovery | df6cbfaf | main | Mission 子 Goal 人工核对与恢复 | PostgreSQL 与内存四种补充指令场景通过 | 原会话在独立执行失败后再次暂停。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) | — |
| goal-resume-reassessment | 7ec09c66 | main | 独立输入后的 Goal 续行 | 36 项复核测试通过 | 真实模型回放选择读取已保存切片。[环境台账](#环境台账) | — |
| review-local-readback | a90606b9 | main | local-dev · 会话与交付物回读 | 重建后 6 份产物字节核对通过 | 一个 Goal、两个 Mission 的终态和修订记录均可回读。[环境台账](#环境台账) | — |
| goal-material-readback | 4c0f7485 | main | Goal 后续指令读取历史产物 | local-dev 实测通过 | 同名源文件按所选版本读取，独立核对摘要与数据字段。[验收记录](../status/2026-11-30-capstone-review-remediation-handoff.md) | shared-agent |
| local-dev-review-20261130 | 631f8d59 | main | Goal 复核与 Mission 委派 | local-dev 重建通过 | Goal 有界恢复，Mission 从同一次读取组装委派。[验收记录](../status/2026-11-30-capstone-review-remediation-handoff.md) | shared-agent |
| mission-user-decision | be001635 | main | Mission 将待决事项交还用户 | PR330 合入，macOS CI 通过 | 保留子任务回执，恢复先复盘。[验收设计](../superpowers/specs/2026-11-29-pumped-storage-utilization-analysis.md) | shared-agent |
| goal-gap-decision | 17ab2217 | main | 缺口报告交付后核对待决事项 | PR326 合入，macOS CI 通过 | 保留报告，待用户决定后收口。[验收设计](../superpowers/specs/2026-11-29-pumped-storage-utilization-analysis.md) | shared-agent |
| goal-final-step-merge | 625dd007 | main | Goal 末步恢复 | PR323 合入，macOS CI 通过 | 本机补数后恢复到完成并核验文件。 | shared-agent |
| goal-binding-merge-20261129 | 354180d7 | main | Goal 恢复时绑定补查文件 | PR322 合入，macOS CI 通过 | 保存选中文件的产出 Attempt。[PR 交付关联](#pr-交付关联) | shared-agent |
| goal-review-merge-20261129 | cc47b645 | main | Goal 按证据暂停与恢复 | PR321 合入，macOS 专项通过 | 缺少输入暂停，恢复后重评。[验收设计](../superpowers/specs/2026-11-29-pumped-storage-utilization-analysis.md) | shared-agent |
| goal-review-source-20261129 | 20a888d7 | feature | Goal 人工核对与最终交付 | 定向后端及 App 检查通过 | 保存原 Work 的暂停问题与补充结果。[PR 交付关联](#pr-交付关联) | local-dev |
| paged-export-merge-20261129 | ecf33b5c | main | 网关分页导出 | PR319 已合入 dev，macOS 定向 CI 通过 | 有界预览、回执读取和 CSV 分卷。[PR 交付关联](#pr-交付关联) | shared-agent |
| paged-export-local-20261129 | d9a0234b | feature | 分页导出本机候选 | 5174 App 来源已核对，保存回执验证通过 | 380,666 行导出为 3 份 CSV。[环境台账](#环境台账) | local-dev |
| independent-debug-local-dev-20261126 | a6438e17 | feature | 独立 Debug 本地验收 | local-dev 就绪，真实 Pi 分页通过 | 双仓源码匹配和按授权证据交付。[环境台账](#环境台账) | local-dev |
| debug-stage-findings-local-20261126 | 6c895788 | feature | Debug 阶段结论联验 | local-dev 就绪，真实浏览器端到端通过 | 执行中和已完成快照保留阶段结论。[环境台账](#环境台账) | local-dev |
| debug-history-worker-local-20261126 | 3d29a45e | feature | Debug 源码与诊断时间线联验 | local-dev 就绪，挂载及导入已核对 | native worker 只读挂载历史源码并按需取证。[环境台账](#环境台账) | local-dev |
| debug-gateway-freeze-local-20261126 | 9c7d9482 | feature | Debug 网关快照交付 | local-dev 就绪，双仓归档已打包 | 按原回执身份重新检查当前外带权限。[环境台账](#环境台账) | local-dev |
| debug-readable-local-20261126 | dfeda7ce | feature | Debug 会话与步骤联验 | local-dev 就绪，浏览器滚轮和下载导入通过 | 长结论及展开步骤随消息区滚动。[环境台账](#环境台账) | local-dev |
| debug-card-visual-local-20261126 | 24245085 | feature | 调试卡和 Debug 右栏交互联验 | local-dev 就绪，真实浏览器通过 | 可见命令、调用用时与取证缺口。[环境台账](#环境台账) | local-dev |
| debug-evidence-recovery-local-20261126 | 22e9bf5f | feature | Debug 终态与摘要联验 | local-dev 就绪，浏览器与离线包验证通过 | 可核对摘要适用性、停止快照和单一记录读取入口。[环境台账](#环境台账) | local-dev |
| debug-session-package-local-20261126 | c30aac1e | feature | 会话调试包与离线修复 | local-dev 及 18011 合成联验通过 | 单入口下载、现场补查、离线复现及修复复验。 | local-dev |
| independent-debug-merge-20261126 | fb566e2e | main | 独立 Debug 调查 | PR273 合入 dev，macOS 专项 CI 通过 | 独立 Pi、双仓取证、受审阅快照和离线复验。 | shared-agent |
| debug-stage-findings-merge-20261126 | 4ddecb99 | main | Debug 阶段结论与快照 | PR275 合入 dev，macOS 专项通过 | 证据引用经服务端核验，右栏回看阶段结论并按授权下载。 | shared-agent |
| debug-history-worker-merge-20261126 | 7650fd78 | main | Debug 历史源码库接线 | PR278 合入 dev，macOS 专项通过 | API 与 native worker 使用相同的只读历史源码库。 | shared-agent |
| debug-gateway-freeze-merge-20261126 | 92a6d80f | main | Debug 网关回执冻结 | PR280 合入 dev，macOS 专项通过 | PostgreSQL 保留冻结回执；下载复核当前授权。 | shared-agent |
| debug-readable-merge-20261126 | 571a7081 | main | Debug 会话滚动及运行步骤 | PR283 合入 dev，macOS 专项通过 | 可读操作步骤在结论旁持续显示并随快照导出。 | shared-agent |
| debug-card-visual-merge-20261126 | 08d419e2 | main | 调试卡交互与视觉 | PR285 合入 dev，macOS 专项通过 | 诊断运行阶段、操作用时和失败原因可见。 | shared-agent |
| debug-evidence-recovery-merge-20261126 | 09b465c8 | main | Debug 恢复与摘要适用性 | PR287 合入 dev，macOS 专项通过 | 恢复和停止保存证据，旧记录缺口可复核。 | shared-agent |
| context-task-inspection-20261122 | b867fd18 | main | 请求与任务上下文 | PR232 合入 dev，定向 macOS CI 通过 | 保留请求消息层级，查看指令级任务修订 | continuous-task-context |
| context-request-all-20261122 | 200cdda5 | main | 完整请求条目列表 | PR230 合入 dev，定向 App CI 通过 | 按请求顺序列出所有已采集条目 | continuous-task-context |
| context-request-diff-20261122 | cdf0f18a | main | 请求 JSON 与差异正文 | PR227、PR228 合入 dev，定向 App CI 通过 | JSON 高亮，差异逐项展开正文 | continuous-task-context |
| context-request-trace-20261122 | 0a3b8b81 | main | 请求正文沿用执行记录样式 | PR225 合入 dev，定向 App CI 通过 | 运行环境与任务交接按请求顺序展开；请求标题可对比上一请求 | continuous-task-context |
| local-context-auto-read-20261122 | 6f367ae2 | main | 本机上下文诊断直读 | PR223 合入 dev，定向 App CI 通过 | 请求条目自动加载，展开读取正文 | continuous-task-context |
| request-context-diagnostics-20261122 | d6e70c58 | main | 请求正文和来源诊断 | PR221 合入 dev，定向 macOS CI 通过 | 私有请求快照逐项读取，来源与相邻请求对照 | continuous-task-context |
| request-context-density-20261122 | c6cdb445 | main | 紧凑上下文与双向定位 | PR219 合入 dev，定向 macOS CI 通过 | 请求内容优先与 LLM 行内双向定位 | continuous-task-context |
| request-context-link-20261122 | 07fc442d | main | 实际模型请求与上下文 | PR217 合入 dev，定向检查通过 | 执行请求定位上下文并读取公开工具返回片段 | continuous-task-context |
| context-drilldown-20261122 | 2bb39017 | main | 上下文分类与指令联动 | PR215 合入 dev，定向检查通过 | 分类预览、点击条目明细与指令定位保留右栏 | continuous-task-context |
| instruction-context-inspector-20261122 | ea130a51 | main | Instruction 上下文观察 | PR213 合入 dev，定向检查通过 | 输入区与回复入口关联单次模型请求及压缩 | continuous-task-context |
| enterprise-workspace-controls-20261122 | bf677373 | main | 企业工作台操作布局 | PR211 合入 dev，App 定向检查通过 | 输入区任务状态、回复附件、右栏计划和过程记录 | continuous-task-context |
| handoff-compaction-local-dev-20261122 | 0da14433 | main | 有界交接答复 | PR209 合入；候选 9eb72e38 通过定向 CI、低上下文续作 | 绑定公开完成事件与有限长摘录 | continuous-task-context |
| instruction-takeover-local-dev-20261122 | 6dde7eae | main | Instruction 跨会话接管 | PR207 已合入，0c01a89d 通过定向 CI 和真实受控行锁、常规接管 | 保留接管权、接纳指导及唤醒续作 | continuous-task-context |
| continuous-task-local-dev-20261121 | 7404a5cf | main | 持续任务 local-dev | 规范重建就绪，真实三入口产物摘要一致 | Instruction、Goal、Mission 正式本机入口 | continuous-task-context |
| goal-criteria-merge-20261121 | e959a65c | main | Goal 验收条件修复 | PR203 合入 dev；65a8d56d 通过 macOS CI 和同题三入口文件复验 | 保留用户明确条件，执行时核验所需计算 | continuous-task-context |
| mission-entry-merge-20261121 | f4233672 | main | 显式 Mission 自主结算 | PR200 合入 dev；c5e97e91 通过 macOS CI 和真实 Provider 交付验证 | 显式入口登记任务并触发应用复盘；校验已保存文件 | continuous-task-context |
| goal-history-merge-20261121 | c5b9d0ac | main | Goal 历史产物续接 | PR199 合入 dev；eea759ba 通过 macOS 和真实三步 Goal 下载校验 | 复用已登记的旧产物，按已接纳步骤推进至结束 | continuous-task-context |
| mission-autonomous-merge-20261121 | 3ac3ff4b | main | Mission 自主交付 | PR195 合入 dev，c91304d1 通过 macOS 与真实隔离验收 | 主会话直办与混合子会话，保存独立成果和局部缺口 | continuous-task-context |
| continuous-task-context-merge-20261121 | 004f8dd7 | main | 持续任务上下文与 Goal 自主交付 | PR190–193 合入 dev，真实 Goal 三条路径通过 | 持久上下文、压缩、跨会话接管；自主修订、恢复、部分归档 | continuous-task-context |
| continuous-task-context-source-20261121 | 62eab867 | feature | Goal 本机验收来源 | macOS CI 44902108149 和真实交付通过 | 主会话控制命令；执行回执和产物校验 | continuous-task-context |
| shared-task-continuation-merge-20261121 | f9edde5e | main | Goal 与 Mission 任务续作 | PR186 合入，真实任务与 macOS CI 通过 | 按已记录版本继续 Goal、Mission；历史证据保留原归属 | shared-task-continuation |
| shared-task-continuation-source-20261121 | acb8bb7f | feature | 跨会话版本化交接 | local-dev 运行及浏览器验证通过 | 只读历史与来源版本绑定；精确恢复已保存答复 | shared-task-continuation |
| native-office-profile-merge-20261121 | f15f3bb5 | main | 原生 Office 转换恢复 | PR184 定向 macOS CI 通过 | 按任务初始化私有配置；保留 Office 渲染和重算的正常入口 | shared-agent |
| native-office-profile-20261121 | 198de9fa | feature | 原生任务私有 Office 配置 | 候选本机转换通过 | 在隔离任务 UID 下建立私有配置目录，普通命令可渲染和重算 | shared-agent |
| managed-skill-merge-20261120 | f5096933 | main | 托管技能按需发现 | PR182 定向 CI 通过，已合入 dev | 安装写权限修复；区分托管与内置加载；镜像验证公式缓存 | shared-agent |
| task-state-presentation-merge-20261120 | 8093ef56 | main | 回答内任务缺口 | PR180 合入 dev，真实续接通过 | 说明缺口，用户可直接发下一条指令。[验收](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#ordinary-work-task-state-accepted) | task-state-presentation |
| task-state-continuation-merge-20261120 | 36380406 | main | 普通指令任务状态 | PR178 合入 dev，真实两轮与用户决定验证通过 | 绑定准确状态版本，保留未完成事项。[验收](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#ordinary-work-task-state-accepted) | task-state-continuation |
| mission-organizer-recovery-merge-20261120 | 01f7a07c | main | Mission 复盘恢复 | PR176 合入 dev，真实复盘故障注入通过 | 原绑定结算已保存回答，保留中断历史。[验收](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#mission-organizer-recovery-accepted) | mission-organizer-recovery |
| research-mode-retirement-merge-20261120 | db141b0a | main | 退役独立研究模式 | PR174 已合入 dev，真实文件验证通过 | 去掉旧入口与模式提示；历史记录可读。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#retire-the-separate-research-mode) | research-mode-retirement |
| mission-child-delivery-merge-20261120 | 0c6a68fc | main | Mission 子任务交付恢复 | PR172 合入 dev，真实子任务验证通过 | 原委派接回已保存回答和文件；保留暂停、取消和来源核验。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#recover-mission-child-delivery-after-worker-exit) | mission-child-delivery-recovery |
| native-independent-files-merge-20261119 | 6ca5d471 | main | 独立文件交付 | PR170 合入 dev，真实文件故障注入通过 | 单份文件失败时继续保存其余文件；正式回复列出保存数量。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md#keep-independent-files-available-after-delivery-fails) | native-independent-files |
| presentation-layout-merge-20261119 | 49444e8d | main | PPT 表格溢出恢复 | PR168 合入 dev，原始输入重放通过 | 保留模板和内容，按尺寸自动选择布局。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | presentation-layout-recovery |
| goal-followup-merge-20261119 | c1e86a6e | main | 目标停住后继续接收指令 | PR166 合入 dev，原会话提交与运行通过 | 局部复盘错误保留原成果，新指令继续执行。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | goal-followup-send |
| native-workflow-merge-20261119 | 6861df87 | main | Goal 与 Mission 交付复盘 | PR164 合入 dev，真实 Goal 验收通过 | 原步骤交付进入独立复盘，已排队 Mission 审查按原契约接纳。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | native-workflow-recovery |
| native-durable-merge-20261119 | 561df5ee | main | 原生回执重启恢复 | PR162 合入 dev，真实模型回执重启验收通过 | 同配置重启后读取原回执和文件。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | native-durable-receipt |
| native-delivery-merge-20261119 | cef82ba4 | main | 原生会话交付恢复 | PR160 合入 dev，真实模型故障注入通过 | 原指令恢复回答和未发布制品，原中断保留。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | native-delivery-recovery |
| native-observation-merge-20261119 | f612dcc6 | main | 原生执行终态核对 | PR158 合入 dev，实际本机重建恢复通过 | 只读绑定核验通过。原所有者恢复时丢弃观察。[交付记录](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | native-owner-recovery-observation |
| attempt-ownership-merge-20261119 | afe26f91 | main | Attempt 写入锁与心跳解耦 | PR156 合入 dev，实际本机重建恢复通过 | 原所有者在心跳延迟后完成真实任务；并发结算与旧所有者隔离经 PostgreSQL 验证。[设计](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md) | attempt-ownership |
| session-goal-merge-20261119 | 8861d4ae | main | 会话内 Goal 规划与复盘 | PR153 合入 dev，实际本机重建恢复通过 | 先保存目标计划，按条执行并复盘。原始成果交付和逐项验收通过。[验收](../superpowers/plans/2026-11-19-session-goal-planning.md) | session-goal-planning |
| harness-reference-local-20261118 | fab62528 | feature | Harness 引用续接 | 本机真实 Work 与 Mission 验收通过 | 原模型上下文与网关视图续接、依赖回执核验、指令电网图对焦。[验证](../reviews/2026-11-18-harness-reference-continuity.md) | harness-reference-continuity |
| enterprise-inline-reply-20261118 | 6d4bc023 | dev | 企业主会话回复与进展 | PR148、macOS CI 和真实会话复验通过 | 主会话显示真实答复摘录和已记录进展，右栏保留完整记录。[验收](../superpowers/plans/2026-11-18-enterprise-workspace-entry.md#main-conversation-correction) | shared-agent |
| enterprise-workspace-entry-20261118 | 68857937 | dev | 独立企业工作台入口 | PR146，macOS App CI 和本机真实验收通过 | 独立路由和布局偏好、复用会话与制品。[实施计划](../superpowers/plans/2026-11-18-enterprise-workspace-entry.md) | shared-agent |
| mission-registered-skills-20261118 | f22ea11c | dev | Mission 注册技能配备 | PR144，macOS 定向 CI 和两次真实技能委派通过 | 精确版本与原生加载；目录为技能保留空间。[实施计划](../superpowers/plans/2026-11-18-mission-registered-skills.md) | shared-agent |
| mission-versioned-resources-20261118 | 8d402bed | dev | Mission 版本化资源 | PR142 的 macOS 定向 CI 与本机真实子任务验收通过 | 资源版本发布、精确子任务读授权、按委派隔离观察序号。[实施计划](../superpowers/plans/2026-11-18-mission-versioned-resources.md) | shared-agent |
| mission-conversation-20261118 | 941afaee | feature | Mission意图与结果驱动组织 | 同一指令真实闭环、91Control/485后端/200范围/94App通过；待定向CI/dev集成 | 主会话意图创建与注册任务配备；持久结果复盘与逐项验收门禁。[验证](../reviews/2026-11-18-mission-conversation-local.md) | shared-agent |
| instruction-admission-20261118 | c2526df3 | feature | 主会话持续指令接纳 | PR140合38a9e77f；CI44156164744与实际5173验收通过 | 持久队列、安全边界接纳、状态条与窄屏来源定位。[计划](../superpowers/plans/2026-11-18-durable-instruction-admission.md) | shared-agent |
| execution-details-20261117 | f1c4dc57 | feature | 会话右栏执行详情 | PR138定向CI与实际5173通过 | 复用执行记录与正式回答，保留历史阅读；指令队列未实现。[计划](../superpowers/plans/2026-11-17-conversation-intervention.md) | shared-agent |
| control-runtime-views-20261117 | 71f6ef6e | feature | Control运行观察与事件诊断 | PR137/CI44100341776通过，已合4e81c5f6 | 三视角、固定读取边界、原执行关联与位置恢复。[计划](../superpowers/plans/2026-11-17-control-runtime-views.md) | shared-agent |
| control-events-20261117 | 4db1fb1a | feature | Control持久事件 | PR136/CI通过，已合dc6ada7b | 原子事件、有界读取、旧历史缺口；实际本机只读接口通过。[计划](../superpowers/plans/2026-11-17-control-events.md) | shared-agent |
| control-task-board-20261117 | 3ff3f515 | feature | Control真实任务看板 | PR135/CI通过，已合a7fb27d4 | 四列看板与原会话入口；实际5173重建验收通过，零执行命令。[计划](../superpowers/plans/2026-11-17-control-task-board.md) | shared-agent |
| session-sidebar-stability-20261117 | 399f90f3 | feature | 较旧置顶元数据跨挂载保留 | PR128元数据回归通过；用户纠正整栏仍重建，完整契约由PR131接管 | 访问范围内复用完整置顶元数据，移除/恢复使旧历史响应失效；旧行数验收不证明导航常驻。[旧验证](../reviews/2026-11-17-session-sidebar-stability-local.md) | shared-agent |
| persistent-navigation-merge-20261117 | 8d5fa71d | main | dev · 工作空间常驻导航合入 | PR131/macOS CI44026102168、132App/类型与实际5173严格DOM/几何/滚动证明通过 | 工作空间持有导航与后台目录，切换只变更高亮；排队滚动不再受路由锁定，既有会话/产品保留。[验收](../reviews/2026-11-17-persistent-workspace-navigation.md) | shared-agent |
| compatible-session-merge-20261117 | 6714d223 | main | dev · 历史任务正文恢复合入 | PR133/macOS CI44034580886、137App/类型、191治理与真实历史阅读验证通过 | 自动恢复保存的阅读位置，缺省显示连续对话或最新任务；保留草稿、新建意图、未决命令与原始记录。[验收](../reviews/2026-11-17-compatible-session-restoration.md) | shared-agent |
| session-sidebar-merge-20261117 | f818d2e9 | main | dev · 会话列表稳定修正合入 | PR128/macOS CI43941305783与实际5173规范重建通过 | 完整置顶记录跨会话复用，移除前历史请求失效；原始10个置顶ID与顺序保留。此节点是本机实际重建来源。[验收](../reviews/2026-11-17-session-sidebar-stability-local.md) | shared-agent |
| control-delegation-20261117 | 8d292962 | feature | Control后台委托与长期目标工作台 | 真实接续/接受/重启/控制/预算/期限通过；PR126已合入dev | 持久Goal/Task、公开Agent绑定与原文件授权；183后端/71App及类型、规范重建通过；受检0529e059，macOS CI43929754196通过。[验收](../reviews/2026-11-17-control-delegation-local.md) | shared-agent |
| control-delegation-merge-20261117 | 87e780df | main | dev · Control委托闭环合并 | PR126/macOS定向CI与实际dev规范重建、5173恢复通过 | 独立Control包、跨Thread原文件授权、后台阶段接续与用户接受；同镜像2c105d56、四原成果下载、10置顶恢复通过。不启动任务板或持续事件阶段。[验收](../reviews/2026-11-17-control-delegation-local.md) | shared-agent |
| agent-goal-mode-20261116 | 9dd95faf | feature | Agent会话目标与原文件自动接续 | PR125已合入4f511d46；CI43909552457及实际dev验收通过 | 有界目标与控制、持久自动接续、只读历史资源；真实模型/重启/预算/下载通过。[验收](../reviews/2026-11-17-agent-goal-mode-local.md) | shared-agent |
| durable-session-pins-20261116 | 981ddc3d | feature | 工作空间置顶持久化 | PR124已合入4834ebe3，来源分支关闭 | PostgreSQL持久化与并发更新、旧记录补导入/取消标记、失败状态保留和精确重试、清理保护。[设计](../superpowers/specs/2026-11-16-durable-session-pins-design.md) | shared-agent |
| worker-interruption-merge-20261116 | 44abf3c5 | main | 中断文件恢复合入dev | PR120已合并，macOS CI43806396571通过116秒 | 中断捕获原子封存与历史准入；独立native停止另见未合并候选。[验证](../reviews/2026-11-15-worker-loss-product-recovery.md) | shared-agent |
| recoverable-long-task-merge-20261116 | 00999b8a | main | 可恢复长任务执行链合入dev | PR121已合并，macOS CI43839482466通过240秒 | 有界执行权、自动进程清理与后台回收；回执恢复不重放，原文件续作和取消通过。[验证](../reviews/2026-11-16-recoverable-long-task-local.md) | shared-agent |
| receipt-recovery-20261116 | 40ddb637 | feature | 长任务恢复、隔离清理与续作 | 本地故障及取消验证；PR121已合入00999b8a，macOS CI通过 | 执行权、有界停止和后台回收；精确回执恢复不重放，重启/断连及原文件续作通过。[验证](../reviews/2026-11-16-recoverable-long-task-local.md) | shared-agent |
| recoverable-long-task-20261116 | f577d6f0 | feature | 可恢复长任务执行候选 | 真实worker故障恢复通过；完整能力仍在验证 | 执行权续租、独立停止、空闲回收；143字节续作/2340字节报告通过，未推送/未合并。[验证](../reviews/2026-11-16-recoverable-long-task-local.md) | shared-agent |
| worker-interruption-products-20261115 | f0976baf | feature | 中断初稿封存与历史恢复 | 文件恢复接受；PR120已合并44abf3c5，macOS CI通过 | 原子封存/历史准入；116定向/123分类及真实原字节读取/刷新通过；native自动停止仍开放。[验证](../reviews/2026-11-15-worker-loss-product-recovery.md) | shared-agent |
| historical-input-merge-20261115 | 5798dad6 | dev | 历史输入交付合入dev与本地运行来源 | PR117与合并后默认入口接受 | 来源6625c0bb；定向CI通过149秒；两回执/7下载/刷新与同镜像重建通过。[验证](../reviews/2026-11-15-historical-input-delivery-local.md) | shared-agent |
| historical-input-delivery-20261115 | 492b78e2 | feature | 历史输入交付回执产品来源 | PR117已合入5798dad6；macOS CI通过149秒 | 确认交付与持久幂等；104后端/73App及真实两回执/7下载/刷新通过。[验证](../reviews/2026-11-15-historical-input-delivery-local.md) | shared-agent |
| resource-range-implementation-20261115 | f185c080 | dev | 大资源范围读取与持久回执合入dev | PR115已合入；定向CI通过229秒 | 受检6f5605d4；精确读取、原生传输和来源恢复；真实1GB上传、模型12288字节取样通过。[验收](../reviews/2026-11-15-resource-range-local.md) | shared-agent |
| resource-range-design-20261115 | d4814039 | feature | 大资源范围读取设计来源 | 书面设计已确认 | 复用现有上传和授权，提议有界范围读取及持久回执；整文件处理检查点与索引分片保留后续。[设计](../superpowers/specs/2026-11-15-resource-range-read-design.md) | shared-agent |
| result-rows-20261115 | 419b07b8 | feature | 结构化行引用与局部分析 | PR113已接受产品来源 | 精确行列/版本/摘要，专业Work准入，报告解释与Authority事实分离；185后端/255前端通过，模型及浏览器恢复通过。[本地验证](../reviews/2026-11-15-result-row-local.md) | shared-agent |
| result-rows-merge-20261115 | dc2aa71a | main | 结构化行引用合入dev | PR113与实际dev接受 | 原表版本固定引用、专业局部分析及报告追溯已接受；受检acc3bd30，CI通过212秒，实际dev重建/来源恢复通过。[本地验证](../reviews/2026-11-15-result-row-local.md) | shared-agent |
| product-adoption-runtime-20261114 | 825634e6 | feature | 本地采用服务运行来源 | 规范重建通过；App另含928c7aee修复 | API及三worker同镜像8bcee8cd3516；ready/缓存维护通过；采用稿模型续作及审计恢复通过。[本地验证](../reviews/2026-11-14-product-adoption-local.md) | shared-agent |
| product-adoption-merge-20261115 | c6167e5e | main | 成果对照与采用合入 | PR111与实际dev重建接受 | 122后端/58App及定向CI通过；API/三worker同镜像da743e04de15，默认App恢复采用稿。[本地验证](../reviews/2026-11-14-product-adoption-local.md) | shared-agent |
| product-adoption-20261114 | 928c7aee | feature | 成果对照与显式采用 | PR111已合入dev；本地接受通过 | 系列独立采用、精确来源与流式校验；122项后端/58项App通过，真实模型采用稿续作及浏览器恢复通过，独立复审无阻塞。[实施计划](../superpowers/plans/2026-11-14-product-comparison-adoption.md) | shared-agent |
| workspace-research-20261114 | a65b35b6 | feature | 应用局部引用候选 | 容量修正已重建复核；未合入dev | 23项定向测试、类型与doctor通过；旧索引恢复与Vivaldi段落入口复查通过。[研究记录](../capstone-app/2026-11-14-code-mapping.md) | shared-agent |
| release-v1-1-0 | b6b144c7 | main | main · Capstone v1.1.0 | PR105正常合入；双平台CI43564049919通过；annotatedtag已推送 | 统一框架/退役/资源发现/国网PPT及边界补修；受检3429e6a0与main树一致。[接受回执](../reports/receipts/2026-11-14-v1.1.0-release-acceptance.json) | shared-agent |
| release-v1-1-0-listener-fix | fcc55dbc | feature | v1.1.0连接接收队列补修 | 3308后端与类型通过；实际Linux60轮/真实续接通过；双平台CI43564049919通过并进入main/tag/dev | TCP backlog按既有连接预算；保留handler/网关并发与授权。规范重建ready，同镜像9ff62887。[发布记录](../reports/2026-11-14-v1.1.0-release.md) | shared-agent |
| release-v1-1-0-candidate | 04f127e4 | feature | v1.1.0发布元数据 | 本地完整门禁与真实运行通过；PR105首轮CI43559147625双平台失败，Linux及macOS测试同步均已本地补修，第二次CI43564049919运行中 | 产品/backend/App1.1.0及本地锁一致；发布说明和main祖先合流。[说明](../releases/v1.1.0.md) | shared-agent |
| presentation-renderer-identity-20261114 | ddc3df02 | feature | PPT产物绑定渲染器身份 | 86项渲染检查通过；最终规范重建ready，真实补验通过；无CI | 回执保存渲染器版本/源码摘要；安装软链接入口回归修复。[回执](../reports/2026-11-14-presentation-integration.md) | shared-agent |
| presentation-merge-20261114 | 8d97596c | main | dev · PPT及分支收口 | PR104已合入；第二次macOS CI43496930369通过4分08秒，受检树一致 | 默认国网、模板目录/选择、冻结源包/PDF、渲染器身份和可信执行统计；旧PPT与独立研究归档。[回执](../reports/2026-11-14-presentation-integration.md) | shared-agent |
| presentation-integration-20261114 | 29c0ce72 | feature | PPT功能回流当前dev | 定向检查与规范重建通过，真实四轮与47条下载摘要通过；未合入、无CI | 默认国网、模板目录与会话选择、冻结源包/PDF、可信执行统计；保留dev发现/资源/Hook修复。[回执](../reports/2026-11-14-presentation-integration.md) | shared-agent |
| presentation-owner-candidate | 81dd3652 | feature | PPT原实现恢复来源 | 增量已提取至29c0ce72；旧头保留至dev集成接受 | 退役变化由PR101承接；不整体合并旧历史 | shared-agent |
| reference-owner-research | 2bd086af | feature | 引用执行历史研究 | 已原SHA归档，非活动研发；可行性测试已提取 | 剩余模型投影和真实网关试验归核心演进待办 | research |
| architecture-retirement-merge | 0616023f | main | dev · 架构改进与旧包退役集成 | PR101已合入；macOS CI43443261387通过1分58秒，合并树与受检源码一致 | 资源事务与增量投影、附件预算、共享状态和按需发现；独立pandapower应用与旧发行包退役 | shared-agent |
| retirement-local-source-20261113 | 79d2dc23 | feature | local-dev退役集成运行来源 | 规范重建和真实模型续接通过 | API/三worker同镜像f8270cec；App补修0c5be667，成果哈希和刷新恢复通过 | shared-agent |
| resource-projection-20261113 | 20469225 | feature | 架构改进与应用执行归属 | PR101受检来源；已合入0616023f，macOS CI通过1分58秒 | 资源事务、选择性回放、附件总预算、工具按需加载；旧发行包已删除；集成真实任务、成果哈希和刷新恢复通过。[CI回执](../reports/receipts/2026-11-13-retirement-ci.json) | shared-agent |
| app-revision-20261111 | 6248a434 | feature | App版本号显示8位 | local-dev已验证；12项检查和类型通过 | 页头使用8位提交号；规范重建、同镜像和浏览器显示通过 | shared-agent |
| investigation-merge-20261110 | d7358eac | main | PR100调查执行主线集成 | macOS CI42759192341通过4分29秒；远端dev已合入，远端环境未部署 | 网关/调度/技能/编报联合基线；保留IG1和业务效率未接受项。[收口清单](../reports/2026-11-10-investigation-branch-closeout.md) | shared-agent |
| default-template-20261110 | c051a832 | feature | 普通PPT入口默认国网模板 | 两dev环境实测14.64/34.85秒、实际封面通过 | 渲染器缺省国网、无静默回退；说明和镜像冒烟覆盖普通入口。[验证](../reports/2026-11-10-default-state-grid-template.md) | shared-agent |
| report-repair-20261110 | 139c9700 | feature | PPT报告契约与交付状态修复 | 两dev环境真实生成及预期失败验证通过；无CI或新PR | 可发现内容契约、字段/章节诊断；产物摘要核对和未交付失败状态。[修复验证](../reports/2026-11-10-presentation-report-repair.md) | shared-agent |
| template-library-20261110 | eb481485 | feature | PPT模板库与服务总线执行记录 | local-dev/dky3-dev真实任务、下载及刷新通过；未合dev，无新CI | 持久模板目录、国网默认、选择/发布与源包重生成；当前调用可信统计、标题栏与明细。[模板库](../reports/2026-11-10-presentation-template-library.md)、[部署验证](../reports/2026-11-10-service-bus-execution-records.md) | shared-agent |
| actual-dev-pr100-local | 3010d29c | main | 实际dev审计合流与本机重建 | 规范重建ready，API/三worker同镜像3a7abd4910ef；两轮9.33/8.29秒及CSV哈希通过 | 保留本地报告与原混合修改；本机入口验证，不代表远端部署。[收口清单](../reports/2026-11-10-investigation-branch-closeout.md) | shared-agent |
| investigation-closeout-20261110 | a1978ffb | feature | PR100精确受检源码 | macOS CI42759192341通过4分29秒；已合入d7358eac，分支关闭，恢复工作区保留 | 测试授权在服务就绪后计时；具名联合门禁通过，保留未接受项。[收口清单](../reports/2026-11-10-investigation-branch-closeout.md) | shared-agent |
| investigation-ci-20261110 | d4091076 | feature | PR100首次CI来源 | macOS CI42744202996失败，5分10秒；868通过/35跳过/1失败，无重跑 | 空提交与f9ff0de0源码相同；PR100目标dev，未合并或部署。[收口清单](../reports/2026-11-10-investigation-branch-closeout.md) | shared-agent |
| dky3-candidate-20261109 | 75cb9790 | feature | 三区研发候选更新 | 四角色健康及源码身份通过；dsv4空流超时，真实任务未通过，无CI | provider指导、usage与异步观察补修；效率仍未通过。[回执](../reports/2026-11-09-intranet-development-update.md) | shared-agent |
| measurement-query-efficiency | 8ce35865 | feature | 异步观察静默失败补修 | 178Python/97Node通过；实际provider上下文完整；100秒/20模型/21工具请求，2错误，效率未通过，无CI | 完整选择规则与provider指导；未await句柄拒绝空对象序列化，排空并保留引用。[回执](../reports/2026-11-09-measurement-query-efficiency.md) | shared-agent |
| measurement-provider-source | 19e4da2e | feature | provider声明与usage接线来源 | 178Python/91Node及真实SDK上下文通过；114秒/26模型/15网关尝试，效率未通过 | 冻结provider声明；按授权投影并保留精确usage。[回执](../reports/2026-11-09-measurement-query-efficiency.md) | shared-agent |
| measurement-selection-source | 1aea14e3 | feature | 选择投影联合试跑来源 | ready与运行哈希通过；99.847秒/21模型/13网关尝试，2本地helper错误，效率未通过 | 精确标识词搜索；选择条件按完整值投影，减少重复指导。[回执](../reports/2026-11-09-measurement-query-efficiency.md) | shared-agent |
| measurement-joint-source | d2d47a4e | feature | 联合量测试跑精确来源 | 本地ready及源文件哈希通过；10源值正确但效率未通过 | 保留受限回环Host；固定联合试跑源身份。[回执](../reports/2026-11-09-measurement-query-efficiency.md) | shared-agent |
| session-skill-scope-v1 | 8f1269f9 | feature | 只读技能目录与状态图标 | local-dev规范重建ready；聚焦检查通过；IG1剩余错误映射开放，无CI | 取消手动选择；工具栏技能目录、英文名与紧凑状态。[回执](../reports/2026-11-08-session-skill-scope-repair.md) | shared-agent |
| session-skill-repair-app | a9acbbb3 | feature | 技能目录英文名排序 | 当前local-dev App内容来源；类型及7项检查通过 | 英文名主标题，A–Z排序，只读查看。[回执](../reports/2026-11-08-session-skill-scope-repair.md) | shared-agent |
| process-tail-height | 076f0d14 | feature | 执行记录窗口底部高度修复 | 142项组件与类型通过；本地ready；实时长过程实页待确认 | 执行中对话底部允许最大高度；上滚保持空间限制。[回执](../reports/2026-11-08-process-tail-height.md) | shared-agent |
| template-report-runtime | 4a638740 | feature | 模板报告自主编制与独立复核 | V12：16页、13正文论证、3实际审阅返回及逐页检查；58Python/36Node通过，供用户对照，无CI | 结构化页论证、真实模板目录与隔离文本复核；现有成果编报验证、37层、无模板基线保持，完整库/PDF未验收。[回执](../reports/2026-11-08-presentation-template-generator.md) | shared-agent |
| bounded-investigation-repair | 0147f0af | feature | 有界调查执行链补修 | 56Node/SDK及283Python直接消费者通过/32环境跳过；两轨最终回答十个源值核对、13调用投递回执与产物恢复通过 | 软提醒、组合leaf计数、重试保留与有界回执投影；不保证预算，不改UI目标状态。独立审查未启动、未合dev、无CI。[回执](../reports/2026-11-09-bounded-investigation-repair.md) | shared-agent |
| automatic-skill-selection | eb97c116 | feature | 按上下文自动选用方法 | 本机两轮/简单反例、17Python/10SDK通过；原业务未重跑 | 统一语义加载与应用目录；阶段变化重新选用，报告与实际产品分开核对。[回执](../reports/2026-11-08-automatic-skill-selection-repair.md) | shared-agent |
| investigation-skills-v1 | 2badb1ee | feature | 调查技能与执行记录 | 本地试跑与并行计时通过；分析质量有限制，未合dev，无CI | 六项按需方法；技能与LLM显示统一；异步8槽，启动器计时与单项执行分开。[设计](../superpowers/specs/2026-11-08-investigation-skills-design.md) | shared-agent |
| tool-execution-lifecycle-v1 | b473fe0d | feature | 通用8路队列与真实执行记录 | 本机真实16项同批/峰值8、零错误和产物/刷新通过；待批准CI及dev集成 | 中立租约、真实进程节点、持久控制回执；同批连线与准确计时。[回执](../reports/2026-11-08-tool-execution-lifecycle.md) | shared-agent |
| progressive-gateway-v1 | 248865b1 | feature | 渐进契约发现与源端故障处理 | 本机机制与模型/页面通过；性能及独立审查未接受，未合入dev | 摘要目录、选中契约、版本派发、续接保真；源故障不阻断元数据。[回执](../reports/2026-11-07-capstone-progressive-gateway-v1.md) | shared-agent |
| gateway-capability-merge-20261107 | 9689c434 | main | 网关能力与专业工具分解集成 | PR98正常合并；获批macOS2分43秒通过，实际dev定向检查通过 | 动态能力、专业动作分解、显式续进与有界兜底。[复验](../reports/2026-11-07-gateway-sectioned-contract-recheck.md) | shared-agent |
| dynamic-capabilities-20261107 | 9773fca6 | feature | 动态能力视图与能力驱动分解 | PR98已集成；本机机制与方案通过，完整业务接受保留 | 授权快照元数据检索；专业能力分解与有界兜底。[验证](../reports/2026-11-07-gateway-capability-discovery.md) | shared-agent |
| gateway-auto-20261106 | df4ddf61 | dev | 网关选择与自动工具同步 | 后端/MCP/客户端定向及三套真实两轮会话通过 | 已有会话可切换；运行任务保留快照，新增发布字段自动接受。[验证](../reports/2026-11-06-gateway-auto-negotiation.md) | shared-agent |
| native-closeout-20261106 | 22cd1728 | main | native执行与Thinking·研发快照 | PR94 macOS通过；PR95研发轻量例外合入，tag及三套部署完成 | Thinking/native/工具批次与类型修正；main与dev同内容。[收口](../reports/2026-11-06-native-execution-closeout.md) | shared-agent |
| batch-regression-20261105 | 984131e3 | dev | 独立分页链与helper契约·本地补修 | 55Node/20Python、1跳过；真实12查询并发4、0错误及CSV/刷新通过 | 有界独立分页链；稳定工具身份与helper契约，网关缺包另行协查。[回执](../reports/2026-11-05-batch-regression.md) | shared-agent |
| structured-batches-20261105 | 4ba17891 | dev | 结构化工具批次·前次本地候选 | 两查询验证通过；真实复杂任务仍串行及多错，由984131e3补修 | 独立调用结构化提交；共享会话限流、逐项失败和结果引用保持。[回执](../reports/2026-11-05-structured-tool-batches.md) | shared-agent |
| first-thinking-latency-20261105 | 7387ef7f | dev | 首Thinking诊断·前次本地候选 | 两组定向及复审沿用；本地普通会话3.1359秒与计时部分通过，DSV4首Thinking未验证 | 私有首Thinking阶段计时；单次绑定publication快照复用，普通实测1次GET，未声明DSV4性能改善。[候选回执](../reports/2026-11-05-first-thinking-latency.md) | shared-agent |
| intranet-tool-origins-20261105 | 255c8855 | dev | 内网配置·未启用专业端点隔离 | 22项/1.62秒通过；两内网生效，63普通8.0752秒、准备1.7879秒 | 保留显式专业域源；缺省不继承未启动专业worker映射。[回执](../reports/2026-11-05-direct-native-entry.md) | shared-agent |
| direct-native-entry-20261105 | 367374aa | dev | 直接native入口·内网运行来源 | 314项/33跳过、17.01秒及复审通过；普通与入口目录通过，专业超预算取消 | 移除前置理解轮次，由执行模型直接响应；专业工具与保存可达，完整任务和性能未接受。[回执](../reports/2026-11-05-direct-native-entry.md) | shared-agent |
| thinking-capability-20261105 | 3a8eaf76 | dev | Thinking模型能力·三套联调历史来源 | 470项定向/38跳过、42.59秒及复审通过；真实Thinking显示通过，性能与回答语义未通过 | dsv4显式声明reasoning并传入理解与native；内网默认18804不变。[回执](../reports/2026-11-05-thinking-model-capability.md) | shared-agent |
| default-dsv4-20261105 | bfb16344 | dev | 三套联调同版本·内网默认dsv4 | 三套已部署；137项定向/9跳过及两套真实默认请求通过 | 内网缺省18804；保留明确选择和本地默认。[回执](../reports/2026-11-05-default-dsv4.md) | shared-agent |
| smooth-thinking-20261105 | f34bb4d3 | dev | 三套联调共同版本·Thinking修正 | 三套同源；344项定向/32跳过、真实工具/产物/组件通过 | 显示75毫秒小批次，保持数据库批量；补齐host任务ID。[同版本](../reports/2026-11-05-development-version-alignment.md) | shared-agent |
| direct-thinking-20261105 | 073860ca | dev | 三区Thinking直接推送试验 | 已部署；真实推送/恢复/去重通过，完整任务待用户复测 | 临时推送、异步批量持久化、终态屏障；理解结构化生成。[回执](../reports/2026-11-05-direct-thinking-preview.md) | shared-agent |
| single-pass-intent-20261105 | 68bd1e07 | dev | 三区完整上下文单轮理解 | 已部署；完整规划验证通过，会话性能待同口径复核 | 去掉重复调用，保留用户上下文与深度控制；纠正诊断与UI耗时混用。[回执](../reports/2026-11-05-single-pass-understanding.md) | shared-agent |
| thinking-visibility-20261105 | 22be9e5c | dev | 三区Thinking等待状态补修 | App已部署；66项/类型/构建通过，视觉待复验 | 等待模型仍显示状态，真实片段保留；无虚构思考正文。[回执](../reports/2026-11-05-thinking-visibility.md) | shared-agent |
| intent-backpressure-20261105 | cc50f8d8 | dev | 三区理解流与模型绑定修复 | 已部署；定向与真实理解/简短任务验证通过 | 有界成片写入，保留持久化失败；理解器绑定本条冻结模型。[回执](../reports/2026-11-05-intent-backpressure.md) | shared-agent |
| intranet-source-20261105 | 2b6dd8a3 | dev | 内网后台源码快照 · 未合入dev | .63与三区已部署；任务验收未通过 | 受管理解流程、执行收口和已有研发改动；内网模型配置适配。[回执](../reports/2026-11-05-intranet-deployment.md) | shared-agent |
| dky3-app-20261105 | c4466005 | dev | 三区App源码快照 · 未合入dev | 标签定向检查和生产构建通过；已部署 | 显式dky3-dev环境与同源API；独立三区安装。[回执](../reports/2026-11-05-dky3-dev-deployment.md) | shared-agent |
| main-managed-resources | 0b68c607 | release | main · 资源管理定向合入 | 用户例外授权，双平台定向通过 | 持久安装与执行恢复纳入main；全量发布缺口单列。[部署验收](../reports/2026-11-03-intranet-release.md) | shared-agent |
| offline-selection-fixture | 01732906 | feature | 离线安装器 · 权限测试修复 | PR90已合dev | 以文件状态校验0600及所有者；macOS定向CI212通过/3跳过。[问题记录](KNOWN-ISSUES.md) | shared-agent |
| execution-capacity | b7dd440c | feature | 执行可靠性 · 会话容量 | PR91已合dev并本机验收 | 大观察按引用恢复；两槽位与等待取消、真实并行/产物/页面通过，定向CI4分02秒。[回执](../reports/2026-11-03-execution-capacity.md) | shared-agent |
| capacity-wake-fix | 8dd51d0b | feature | 会话容量 · 锁释放后继续执行 | PR92已合入；定向CI通过 | 已接纳状态确认；锁释放后无新通知也能继续执行，100项定向/类型/审查通过。[证据](../reports/2026-11-03-capacity-wake-followup.md) | shared-agent |
| conversation-type | 2148db14 | feature | 会话阅读 · 统一字号 | PR93已合dev；App CI通过 | 修正工作空间覆盖；指令/正文/行内代码/表格同为13px，标题约16/15/14px。[证据](../reports/2026-11-03-conversation-typography.md) | shared-agent |
| intranet-managed-runtime | 6c55e6ee | main | dev · 前次内网集成基线 | 历史来源；当前dev由自动HEAD节点显示 | 历史真实CSV、继续与快照通过；分支HEAD与运行源码分开。[部署验收](../reports/2026-11-04-intranet-deployment.md) | shared-agent |
| intranet-runtime-25c71f85 | 25c71f85 | main | main · 前次内网运行源 | 2026-11-03验收通过，已由6c55e6ee承接 | 管理禁用与两轮真实任务；回滚镜像保留。[部署验收](../reports/2026-11-03-intranet-release.md) | shared-agent |
| release-local-validation | ee625f38 | main | dev · 发布门禁修复 | 本机分段发布检查通过 | 类型契约与旧测试迁移；规范重建及同镜像检查。[发布准备](../reports/2026-11-03-main-intranet-release.md) | shared-agent |
| managed-resource-milestone | 771259a7 | main | dev · 资源管理里程碑标签 | 标签已推送，main待合 | 固定用户选定源码；内网管理禁用开关已实现，部署尚待更新。[发布准备](../reports/2026-11-03-main-intranet-release.md) | shared-agent |
| managed-installation-runtime | 6b28807a | main | dev · Skills/MCP持久安装 | 本机支持范围通过 | 统一契约、隔离安装、依赖、凭据与离线包。[验证](../reports/2026-11-03-managed-resource-installation.md) | shared-agent |
| intranet-summer-runtime | 70c42dab | main | dev · 内网运行来源 | 内网历史验证通过 | 目的留存与报告运行权限。[审计](../reports/2026-11-02-intranet-summer-chain-audit.md) | shared-agent |
| execution-integrity-runtime | 8293a4d4 | main | dev · 执行链完整性修复 | 本机四轮验证通过 | 原始错误保留、冻结资源恢复、容量契约及镜像修正。[验收](../reports/2026-11-02-multiturn-execution-integrity.md) | shared-agent |
| artifact-time-runtime | 5830be18 | main | dev · 产物保存时间 | 本机运行通过 | 文件版本收拢；真实保存时间；旧目录兼容 | shared-agent |
| instruction-products-runtime | 2ca06418 | main | dev · 指令制品导航 | 本机运行通过 | 指令双入口；编号筛选；执行开始自动切换 | shared-agent |
| product-default-runtime | 6470c554 | main | dev · 制品默认预览 | 本机前端通过 | 最新主要制品；复制操作优先 | shared-agent |
| presentation-runtime | 7ea289f2 | main | dev · 共享呈现部署来源 | 本机和内网运行通过 | PPT主题、计时校准、调用目的与进度诊断。[部署记录](../reports/2026-11-01-intranet-deployment.md) | shared-agent |
| intranet-runtime | 815d17f1 | main | dev · 内网执行来源 | 内网真实任务通过 | 离线部署；缺省内网模型和网关。[部署记录](../reports/2026-11-01-intranet-deployment.md) | shared-agent |
| intranet-app | bf1cd421 | main | dev · 内网界面来源 | 专项及本机可见验证通过 | 深度研究禁用并置灰；独立存储镜像 | shared-agent |
| nested-diagnostics | 2e40b605 | main | dev · 子查询诊断来源 | 专项与本地运行验证通过 | 通用子错误提取，保留请求编号；原始结果不改写 | shared-agent |
| tool-invocation-runtime | 6de15939 | main | dev · 确定调用与过程记录来源 | 本地同镜像与专项通过；App增量4c7e56bf可见验证通过，无CI | 动态容量、观察动作保真、来源校验和可读诊断；公开目的；App首轮Thinking与终态折叠定位。[验证记录](../reports/2026-10-31-latest-session-tool-errors.md) | shared-agent |
| reference-first-runtime | bec075c3 | main | dev · 引用优先与启动性能来源 | 本地专项、ready/同镜像与现有标签页通过；无CI | 不可变引用与按需只读，首轮1.273秒；自然过程展示与可纠正诊断。[验证](../reports/2026-10-31-latest-session-tool-errors.md) | shared-agent |
| process-presentation-runtime | 4c7e56bf | main | dev · 执行过程与收尾展示来源 | 127组件检查与现有标签页真实短任务通过，无CI | 首轮Thinking归入LLM；回答隐藏目的注释，受控终态折叠并定位指令。[验证记录](../reports/2026-10-31-latest-session-tool-errors.md) | shared-agent |
| session-gateway-runtime | d3c69284 | main | dev · 会话网关实例绑定来源 | 本地真实双实例、锁定及CSV5行通过，未推送 | 首指令原子锁定实例，左栏与实际取源一致；动态契约及运行配置按任务快照校验。[验证报告](../reports/2026-10-31-session-gateway-binding.md) | shared-agent |
| conversation-controls | d89248e0 | feature | 会话控制补齐 · 产品来源 | App1419项与实际续发恢复通过，PR79已合入 | Thinking归属、ESC停止、版本冲突和JSON摘要；终态提示22项复测通过。[专项报告](../reports/2026-10-31-conversation-small-items.md) | shared-agent |
| conversation-runtime | d8b13d02 | feature | 会话控制 · 本地重建来源 | 规范ready、同镜像160e55be与清理通过 | 检出d8b13d02启动重建；后端源码未变；App最终提示产品来源d89248e0由根Vite提供 | shared-agent |
| gateway-picker-merge | f8ba44bd | main | dev · 网关实例与会话管理集成 | PR77已合入，必需macOS通过 | 网关选择和启动恢复、跨标签页置顶、清理保护与删除交互；非发布专项CI策略后续收口 | shared-agent |
| gateway-picker-head | 3a6c638e | feature | 网关选择与会话管理 · 已合入产品来源 | 已随PR77合入 | 全局详情和显式切换、凭据保护与启动恢复；跨标签页置顶与批量删除保护；会话清理动态提示和紧凑删除浮窗 | shared-agent |
| gateway-selection-base | 085b948f | main | dev · 工具组合与事件流修复 | PR76已合入 | 优先业务工具组合、保留灵活工具；事件流与状态同步隔离；不宣称完整研究性能接受 | shared-agent |
| gateway-picker-runtime | f6b4e120 | feature | 网关实例 · 本地重建来源 | 本地ready、同镜像和清理通过 | 后端网关注册与恢复、3秒健康和5秒准入；App由Vite提供同一候选的产品内容，不冒充研究质量接受 | shared-agent |
| enterprise-composition-head | bb2cd895 | main | dev · 企业工作台执行链集成 | PR73已合入，原门禁通过 | 网关任务关联与宿主版本历史；网络静默预算、显式重试和会话读隔离。研究模式仍为设计 | shared-agent |
| enterprise-composition-runtime | e164951b | feature | 执行链修复 · 本地验证来源 | ready、同镜像与清理通过；定向复测未猜测历史SQL | 原任务截止和取消保留；无业务任务特例，模型自检不等于研究验收 | shared-agent |
| gateway-dynamic-runtime | d9e24798 | feature | 通用网关绑定 · 历史本地产品来源 | local-dev规范重建通过，目录及视图协议、真实任务通过，渲染和性能未接受 | 结果及续接动作动态绑定，保留任务授权和宿主回执；仓库61ec56c6重建、App产品d9e24798，来源不混同。[实施计划](../superpowers/plans/2026-10-31-gateway-dynamic-binding.md) | shared-agent |
| local-dev-xlsx-preview | bd07d4a0 | main | local-dev 工作簿预览 | PR271 合入 dev，5174 真实工作簿验收通过 | 右栏只读工作表、工作表切换和原件下载。[环境台账](#环境台账) | local-dev |
| local-dev-flash-closeout | 9a0826a0 | main | local-dev 薄上下文与校验器交付 | 5174 规范重建就绪，置顶和存储卷核对通过 | 从 dev 0f3726ca 构建，包含可选薄上下文、正式答复回归和 Harness 规则审核。[环境台账](#环境台账) | local-dev |
| progressive-context-dev | 52473e30 | main | dev · 薄上下文生命周期 | PR292 已合入，macOS 专项通过 | 逐次装配、预算与压缩、引用续接及模型级回退。[验收记录](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md) | shared-agent |
| exact-gateway-follow-dev | fff316b1 | main | 薄上下文 · 网关动作精确续接 | macOS 专项和 5174 压缩后续页通过 | 宿主按原回执和当前授权执行，保留全部参数。[验收记录](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md) | shared-agent |
| unavailable-gateway-action-dev | 2797343a | main | 薄上下文 · 跨绑定续接缺口 | macOS 专项和 5174 合成网关实测通过 | 旧动作不可用时明确停止续页，独立任务继续。[验收记录](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md) | shared-agent |
| thin-pressure-projection-dev | 191bf573 | main | 薄上下文 · 批量结果预算裁剪 | macOS 专项和 5174 实测通过 | 旧工具预览保留原件引用，保留最新预览直至预算需要。[验收记录](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md) | shared-agent |
| thin-gateway-receipt-dev | 4edc2dc4 | main | 薄上下文 · 丢响应后的网关状态 | PR301 聚焦 macOS CI 通过 | 按原调用查回回执，区分网关执行状态和业务响应可用性。 | shared-agent |
| thin-recovery-context-dev | 7d832123 | main | 薄上下文 · 丢响应续接 | PR303 的受检源码和两次 5174 联验一致 | 将原回执状态带入续轮，保留业务重放限制。 | shared-agent |
| thin-view-window-dev | df31ddf7 | main | 薄上下文 · 视图时间窗契约 | 5174 合法查询与原引用续页通过 | 绑定当前视图的请求与续页 Schema。[验收计划](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md) | shared-agent |
| local-dev-root-closeout | 4c93e454 | main | local-dev · 根目录统一研发入口 | 5174 就绪，现有会话和制品读取通过 | 根目录统一构建前后端，保留数据库和调试源码。 | local-dev |
| gateway-rollup-glue-merge | fbc54640 | main | 跨年聚合短脚本 | PR #569 定向门禁和 local-dev 通过 | 固定模板同次提交支持短脚本，真实回执与 5174 刷新通过。[执行策略](../superpowers/plans/2026-12-02-gateway-code-mode.md) | local-dev |
| local-demo-defaults-20261203 | c6cff120 | main | 数据探索收口与演示重建修复 | PR #571 macOS 通过，local-demo 后端运行 | 重建保留会话置顶状态，按仓库提交核对 App；默认网关已连接。[运行手册](../RUNBOOK.md) | local-dev |
| gateway-map-backend | 20f134d3 | main | 数据导图 · local-dev 后端 | API 与三 Worker 就绪，真实目录回执已保存 | 按工作空间、连接及实例保存节点、关系与来源。[设计](../superpowers/specs/2026-12-03-gateway-exploration-map.md) | local-dev |
| gateway-map-app | df0e987d | main | 数据导图 · local-dev 工作台 | 跨会话和刷新读回通过 | 无限画布展示目录关系，点击节点查看来源。[PR #575](https://github.com/uukuguy/capstone/pull/575) | local-dev |
| slice-view-v2-source-20261204 | a7665ee5 | main | 切片视图 V2 · 产品源码修订 | local-dev 重建与五组全空白盲测通过 | 渐进目录透传已验证视图覆盖并按授权隔离，分字段 BM25F 与工具集地图消除冷启动误探。[设计](../superpowers/specs/2026-12-04-efficient-data-exploration-and-slice-views-design.md) | local-dev |
| slice-view-v2-merge-20261204 | 24c06fff | main | 网关切片视图 V2 与轻量工具发现 | PR #577 macOS 门禁与 local-dev 五组盲测通过 | 渐进目录自动重连并消费运行时视图覆盖，BM25F 无长度稀释且无关任务保持零网关调用。[盲测](../reports/2026-12-04-slice-view-exploitation-ab-validation.md) | shared-agent |
| gateway-mindmap-candidate | d1e0cc92 | feature | 数据导图层级与 Inspector 候选 | 历史候选，后续 PR #579 已合入 | 对象和指标目录分层展示并提供关联与来源详情。[计划](../superpowers/plans/2026-12-04-gateway-mindmap-implementation.md) | gateway-mindmap |
| gateway-mindmap-rebuild | 0c9ceaba | main | 数据导图按原型标准重做合入 | PR #582 macOS gateway-map 门禁 47270069425 通过（3分06秒），干净 local-dev 重建与实页几何/截图对照原型通过 | 还原暖纸视觉与四段式 Inspector，修复底部 Jump 侧翼、邻域相机、18 类目录统一合并、真实目录源表/关系提取与批量候选边界。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) | gateway-mindmap |
| deployment-version | ff52a8bb | main | 页头显示部署提交 | 定向 macOS 检查及 local-dev 实页通过 | 登记完整部署提交并显示组件来源。[PR #602](https://github.com/uukuguy/capstone/pull/602) | local-dev |
| gateway-mindmap-slice-ingest | b3f351a6 | main | 数据导图切片视图 `source_refs` 与精确命中入图合入 | PR #591 (`df4fc2ca`) macOS verify 门禁 47356981511 通过，干净 local-dev（镜像 `5e7c6c202f3f`）重建与 22 个真实会话回填实页通过 | `directory_facts` 基于目录 `source_table`/`type_relation` 契约解析 `data.source_refs` 并确认唯一精确命中，无硬编码表名；`青山500kV变电站` 及其 `蒙东电网` 关系实页验收通过。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) | gateway-mindmap |
| gateway-mindmap-slice-ingest-source | df4fc2ca | feature | 数据导图切片视图 `source_refs` 与精确命中入图产品来源 | PR #591 受检源码，20 项单测与 Pyright 零错误及 macOS verify 门禁 47356981511 通过 | `directory_facts` 解析 `source_refs`、`single_exact` 确认逻辑与 `GatewayMapStore._load_catalog_schema` 实页回填验证通过。[原型](../design/gateway-mindmap-prototype.html) | gateway-mindmap |
| gateway-mindmap-evolve | e1d51cd3 | main | 数据导图多视角聚合、协同钻探、最短路经寻路与浮层修正合入 | PR #588/#589 macOS verify 门禁 47318581240/47349052698 通过，干净 local-dev 后端（`13a382f9`）与 5174 App（`e1d51cd3`）在清理 13 条合成样本后实页验收通过 | 新增四视角（目录/拓扑/会话/透视）、`metric_unit_group` 单位聚合、`<-/->` 历史轨迹、分析篮与协同草稿注入、`<=4` 跳路径寻路及浮层防遮挡；跨会话跳转保留导图打开并显式标注非会话归属。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) | gateway-mindmap |
| gateway-mindmap-evolve-source | 64404b9b | feature | 数据导图导航聚合演进与浮层修正产品来源 | PR #588 (`15fc779f`) 与 PR #589 (`64404b9b`) 受检源码，82 项定向前端单测与构建通过，5174 实页四截图无遮挡 | `projectMindMapLens`、`computeEgoLayout`、`findRelationPaths`、`buildDrillPrompt`、`injectedDraft` 与 `mm-overlay-stack` / 停靠底栏。[原型](../design/gateway-mindmap-prototype.html) | gateway-mindmap |
| gateway-mindmap-focus | d758b25e | main | 数据导图保缩放锚定、多来源回执与会话跳转合入 | PR #586 macOS verify 门禁 47302446438 通过（3分14秒），干净 local-dev 重建与实页 139% 缩放锚定及来源跳转验收通过 | 点击节点按当前缩放原位锚定，搜索/跳链维持缩放不变；后端累计最多 20 条去重 `source_receipts` 并记录 `thread_id`/`attempt_id`，详情面板支持跳转来源会话与原指令。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) | gateway-mindmap |
| gateway-mindmap-focus-source | f89511c8 | feature | 数据导图保缩放与多来源回执产品来源 | PR #586 受检源码，macOS verify 门禁通过，local-dev 5174 实页缩放与会话跳转验收通过 | `computeAnchoredPan`/`computePreservedZoomPan` 保缩放镜头策略、`source_receipts` 历史归并与 `openGatewayMapSession` 跨会话指令定位。[原型](../design/gateway-mindmap-prototype.html) | gateway-mindmap |
| gateway-mindmap-polish | f5b50b65 | main | 数据导图切会话连续性与指标目录治理合入 | PR #584 macOS gateway-map 门禁 47290199149 通过（3分03秒），干净 local-dev 重建与双会话 Activity 切换实页验收通过 | 修复单子项水平边消失、Activity 隐藏 SVG defs 冲突与跨会话重置，新增 `database_series` 量测映射提取与对象目录拓扑度排序。[设计](../superpowers/specs/2026-12-04-gateway-mindmap-design.md) | gateway-mindmap |
| gateway-mindmap-polish-source | 5e96b3d8 | feature | 数据导图多会话与量测目录产品来源 | PR #584 受检源码，macOS gateway-map 门禁通过，local-dev 5174/5173 双会话实页验收通过 | 实色连线、useId SVG 隔离、全局分区状态存储与量测目录结构化提取。[原型](../design/gateway-mindmap-prototype.html) | gateway-mindmap |
| gateway-mindmap-merge | 9a98d7a6 | main | 数据导图层级与 Inspector 合入 | PR #579 macOS 定向门禁通过；画布问题由 PR #580 修复 | 对象与指标目录分层展示；关联和来源详情支持按需查看。[计划](../superpowers/plans/2026-12-04-gateway-mindmap-implementation.md) | gateway-mindmap |
| gateway-mindmap-repair | 8b09fb59 | main | 数据导图画布修复合入 | PR #580 macOS 门禁通过，浏览器专项通过 | 画布渲染与焦点修复；折叠、搜索、来源及关联检查通过。[计划](../superpowers/plans/2026-12-04-gateway-mindmap-implementation.md) | gateway-mindmap |
| local-dev-gateway-url-candidate | ec563fe3 | feature | 首页网关与统一入口候选 | 本地 API 与三 Worker 已核对；源码树与 7ea3f08b 一致 | 归一工作区 URL，首页卡片回读会话网关。[PR #573](https://github.com/uukuguy/capstone/pull/573) | local-dev |
| gateway-url-merge-20261203 | 7ea3f08b | main | 首页网关与工作区入口统一 | PR #573 macOS 通过；两个本地 App 已载入 | 旧企业路径保留参数并归一；首页使用会话目录中的已准入网关。[运行手册](../RUNBOOK.md) | local-dev |
| dev-head | origin/dev | main | dev · 当前研发位置 | 研发主线以远端已合并提交为准 | 动态绑定实际 dev 并连接已核对的祖先，保留本地工作分支和运行来源。[当前状态](CURRENT-STATE.md) | shared-agent |
| local-qwen-preset-deployed | 21518b4d | main | 本机 Qwen 模型预设 | PR246 定向 CI 及本机浏览器验证通过，27B 会话超时 | 35B 和 27B 使用独立地址，菜单显示短名和 Qwen 图标；27B 当前服务于 19090。[环境台账](#环境台账) | local-dev |
| compact-composition-context | f4076615 | main | 精简工具组合说明 | PR249 定向 macOS CI 通过 | 保留两种调用形式和原授权校验，重复说明由现有系统指南和按需帮助提供。[实测与后续方案](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md) | shared-agent |
| gateway-source-scope | c2d268c9 | main | 按发布范围选择资料来源 | PR251 定向 macOS CI 通过 | 发现前核对指令的对象、数据范围和来源要求。公开来源与业务证据可按实际需要选用。[环境台账](#环境台账) | shared-agent |
| local-llama-request | 896c2982 | main | 稳定本机推理请求 | PR255 定向 macOS CI 通过 | 将任务截止时间移出系统前缀。两款本机预设使用独立输出上限并清除历史思考。[环境台账](#环境台账) | shared-agent |
| gateway-exclusion-projection | dcbd8a05 | main | 展示来源拒绝项 | PR253 定向 macOS CI 通过 | 保留网关声明的适用边界，搜索仅以正向描述和元数据匹配。无拒绝项的旧目录保持兼容。[环境台账](#环境台账) | shared-agent |
| continuity-merged | e285d240 | main | Instruction、Goal 与 Mission 执行连续性 | PR235 定向 macOS CI 通过 | 保存故障和回执，继续执行可接纳的独立工作；主会话保留整体交付及逐轮记录。[修复计划](../superpowers/plans/2026-11-23-execution-continuity-remediation.md) | shared-agent |
| objective-delivery-merged | e5383e3e | main | Goal 与 Mission 整体交付下载 | PR237 定向 macOS CI 与本机浏览器下载通过 | 从保存的结论生成独立的整体 Markdown，包括已核验项、缺口和制品引用。 | shared-agent |
| mission-origin-goal-merged | 73b4b160 | main | Mission 主会话多轮 Goal | PR238 定向 macOS CI 通过，本机真实两轮及页面标签通过 | 主会话可承载 Goal，独立 Work 保留规划、逐轮状态、核验和交付。[修复计划](../superpowers/plans/2026-11-23-execution-continuity-remediation.md) | shared-agent |
| mission-terminal-recovery-merged | 001f1b29 | main | Mission 收尾恢复 | PR239 定向 macOS CI 通过 | 恢复唯一公开正文并保留诊断，将已保存的 Goal 部分结论送入 Mission 复盘。[修复计划](../superpowers/plans/2026-11-23-execution-continuity-remediation.md) | shared-agent |
| mission-review-runtime-merged | 6ce41c9c | main | Mission 跨重建复盘 | PR240 本机与 macOS 定向门禁通过 | 注册配置和授权一致时，后续复盘使用当前执行器。已接纳执行及原回执按原身份保留。 | shared-agent |
| mission-review-settlement-merged | 6aff8519 | main | Mission 复盘与交付状态 | PR241 本机与 macOS 定向门禁、5174 浏览器验收通过 | 复盘保留验收条件和已有结论，允许从失败的组织者执行继续复盘。 | shared-agent |
| unified-agent-active | ce185a14 | feature | Deep Research · 历史后端产品字节来源 | ready及清理通过，已随PR67合入 | 历史产品来源ce185a14，API/worker镜像180c53ffb617、native1b8533cf1b06；清理195305-28422，与dev32d72c28产品相同，当前运行另见ed0节点。[验证记录](../reviews/2026-10-26-adaptive-agent-loop.md) | shared-agent |
| gateway-failure-merge | f397fbef | main | dev · 网关目录与失败诊断 | PR66 已合入，固定里程碑 | 网关目录、范围约束与失败诊断修复。[当前状态](CURRENT-STATE.md) | shared-agent |
| unified-agent-head | de648f58 | feature | 统一轻量循环 · 已合入来源 | PR67 已合入，必需 CI 通过 | de648f58 受检；统一入口及按需 Deep Research；历史间歇失败诊断保留。[验证记录](../reviews/2026-10-26-adaptive-agent-loop.md) | shared-agent |
| unified-agent-merge | 32d72c28 | main | dev · 统一轻量循环集成 | PR67 正常合入，固定集成里程碑 | 必需 macOS 40327531795 通过；产品与 ce185 相同，完整分析接受仍未完成。[验证记录](../reviews/2026-10-26-adaptive-agent-loop.md) | shared-agent |
| purpose-electrical-head | f9010be5 | feature | 电气图 · 已合入来源 | PR68 已合入，必需 CI 通过 | 来源电气图、布局与逃逸通道修正。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| purpose-electrical-merge | 9d691624 | main | dev · 电气图集成 | PR68已合入，固定历史里程碑 | macOS40339429930通过，12分31秒；实际dev已推进bcd1a5ad。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| gateway-electrical-head | 214c2e23 | feature | 全网关MCP · 固定非图业务验收源 | 已随PR69合入，限定业务验收保留 | 动态效果准入与初始化指导、task菜单和轻量成果提示；范围10项、北京五点及CSV主成果/刷新恢复通过，独立review无Important/Critical；性能仍波动，图形后续暂停。[验证报告](../reviews/2026-10-27-mcp-self-discovery.md) | model-decision |
| gateway-current-runtime | ed0c5ff2 | feature | 网关接入 · 当前本地运行来源 | 规范重建成功，全部角色健康、restart0，已随PR69合入 | API/三个worker同镜像cad1795d6259；定向清理完成，原线程重建后刷新全部成果保留；业务验收仍214c，必需CI另由519来源通过。[验证报告](../reviews/2026-10-27-mcp-self-discovery.md) | model-decision |
| gateway-electrical-merge | bcd1a5ad | main | dev · 全网关动态接入集成 | PR69已合入，固定产品集成基线 | 受检519bf75f的CI40409319046通过27分16秒；限定非图业务及成果恢复已接受，当前HEAD已推进f1e6e9fd，图形后续暂停，cloud/demo/main不变。[验证报告](../reviews/2026-10-27-mcp-self-discovery.md) | model-decision |
| gateway-electrical-runtime | 9e01f5dc | feature | 网关电气视图 · 历史恢复来源 | 已被 214c2e23 替代，保留失败与恢复证据 | 历史 API/三个 worker 同镜像 2a8f632b154f；规范 exit 2 后 native 自动重启一次恢复，非规范成功。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| purpose-electrical-runtime | 429d3a35 | feature | 电气图 · 历史后端构建来源 | 冷启动超时后恢复健康，非规范 exit 0 | API/worker 镜像 03c1721293d1；后端字节同 ce185，native 未变；ready 200、镜像一致及定向清理通过。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| unified-agent-runtime | 6f61185f | feature | 轻量循环 · 早期本地验证来源 | 历史 inventory 通过，已随 PR67 合入 | 12.542486 秒，对照 91.583562 秒；1 调用 7 scope，无图/子任务；非完整分析接受。[验证记录](../reviews/2026-10-26-adaptive-agent-loop.md) | shared-agent |
| grid-scale-merge | 78f81e66 | main | dev · 华北源图与指令视图整合 | PR64已合入；定向macOS及主入口通过 | 受检44e8eca2，源业务五文件与57/56图刷新恢复通过；华北潮流构建缺口仍保留，无数值结果。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| thinking-merge | 364aa6e9 | main | dev · Thinking与任务状态集成 | PR62已合入；macOS定向检查与独立复核通过 | Thinking在回答前精致流式及折叠，任务视图按实际组织选择；历史研究只作背景，本轮状态独立，主入口来源已核对。[验证记录](../reviews/2026-10-26-streamed-thinking.md) | shared-agent |
| thinking-source | 0dcbd466 | feature | Thinking · 已核对的本地源码 | 本地运行源码与主App已验证，已随PR62合入dev | 真实Linux新任务1步骤10工具返回5PID；77源码及2共享镜像副本一致。源拓扑网关读取通过，大规模电网图接续实施，未宣称性能或专业计算验收。[改造基线](../superpowers/specs/2026-10-25-grid-topology-view-requirements.md) | shared-agent |
| grid-scale-source | 44e8eca2 | feature | 华北大规模源元件图 · 已验收源码 | PR64受检来源；本地重建与真实交付通过 | 10W+源元素、分区/符号/邻接、精确参数回放、逐指令视图及模型退出；不可用工具记录后继续，无授权扩张。[验证记录](../reviews/2026-10-26-grid-scale-source.md) | model-decision |
| unified-conversation-merge | 6f9ca536 | main | dev · 统一会话与诊断集成 | PR60固定代码里程碑；定向macOS门禁及主入口核验通过 | 9367fc2b受检，CI40201683198通过8分11秒；定向步骤6分14秒，不运行未改动完整专业套件。原afe镜像的84文件对6f匹配，主App5173内容及同Thread/Work恢复通过；后续控制PR61已合入771。[验证记录](../reviews/2026-10-25-unified-conversation-diagnostics.md) | shared-agent |
| unified-conversation-runtime | afe173cf | feature | 统一会话 · 过程与有界诊断 | 本地真实路径及恢复已验证，已随PR60合入dev；cloud/demo不变 | 同Work四条真实路径分项完成；958App、2,207后端/2跳过及367native SDK通过，84源码/ready和缓存清理通过。Stop新任务89.073秒、诊断恢复178.175秒通过；保存report、零拒绝，旧失败和效率缺口保留。[设计](../superpowers/specs/2026-10-25-unified-conversation-diagnostics-design.md) [验证记录](../reviews/2026-10-25-unified-conversation-diagnostics.md) | shared-agent |
| enterprise-data-design | 0d20a8f2 | feature | 企业研究 · 生产数据MCP接入设计 | 已提交，后续运行切片另列 | 后端受控工具、研究来源与产品契约；真实华北两格式拓扑交付复验通过，计算后置。[设计](../superpowers/specs/2026-10-25-enterprise-data-gateway-design.md) | enterprise-data |
| enterprise-data-runtime | 22e61786 | feature | 企业研究 · 受控生产数据工具 | 本地验收通过；已随PR58合入dev | 41研究工具、任务授权撤销、宿主原生0700私有挂载和来源回执；2f9c6b56真实双轮，22e61786类型修正后重建与产物恢复通过。[验收](../reviews/2026-10-25-enterprise-data-gateway.md) | enterprise-data |
| enterprise-data-merge | 48da021b | main | dev · 生产数据研究接入 | PR58已合入；研发门禁通过 | 真实生产数据研究与同工作追问、来源及产物恢复；MCP后端选择归网关；有界研发CI与测试时序修正。[验收](../reviews/2026-10-25-enterprise-data-gateway.md) | enterprise-data |
| workspace-integration | e8bfb5ae | feature | 工作空间 · 已集成源码 | PR #56合入dev e72722fc；必需门禁通过 | 已提交运行依赖、会话导航与阅读状态保持；普通分支合并不追加发布套件。[集成](https://github.com/uukuguy/capstone/pull/56) | model-decision |
| workspace-merge | e72722fc | main | dev · 工作空间集成 | PR #56已合入，dev门禁通过 | 已验收产品e8bfb5ae进入研发主线，合并树一致；本地入口重建与文档收口进行中。[验收](../reviews/2026-10-25-workspace-integration.md) | model-decision |
| workspace-app-source | c34b4780 | feature | 工作空间 · 已验证App来源 | 942App、构建和实页通过；已随PR #56集成 | 稳定会话导航、缓存及阅读状态恢复；App内容标识与仓库HEAD分开记录。[验证](../reviews/2026-10-25-left-navigation.md) | model-decision |
| workspace-outputs | 15980389 | feature | 工作空间 · 成果集合与阅读控制 | 历史已提交切片；后续导航与缓存由c34b4780/e8bfb5ae承接 | Pack发布任务结果集合，复用既有结果表与拓扑；紧凑阅读与问题定位。[实施](../superpowers/plans/2026-10-17-task-output-presentation.md) | model-decision |
| pypsa-demand-fix | 4120e57b | feature | 专业试用修复 · 结果解释与会话恢复 | local-dev同源ready；PR #54检查中；IEEE39发电机归属解释缺陷仍开放 | effc9ccd修正有效时序需求；e0c8d246修复旧会话准备；6415a57d补充平衡电源解释；4120e57b区分元件名称与表索引，无具体样例硬编码 | model-decision |
| native-conversation | c9e57152 | feature | 共同基座 · 无模型对话执行 | 离线验证通过；未合入或部署 | 同一账本、租约和Harness承接原生对话；长文本收尾修复及两轮RPC原文恢复通过，前端接入另行验收 | shared-agent |
| shared-workspace | 00a8cd85 | feature | 共同工作台 · 成熟对话与专业执行适配 | local-dev已验证；PR #53检查中 | 6f1c3412恢复定稿原型与成熟对话，00a8cd85兼容混合会话列表；570项App、88项真实PG及历史结果拓扑检查通过，无模型和通用成果仍待完成。[验证记录](../reviews/2026-10-17-shared-dialogue-adaptation.md) | model-decision |
| work-ledger-dev | d86cc4efb83780917daa536c66cf3a43fe0a0851 | main | dev · Work账本与共享对话入口集成 | PR #48双平台通过，已合入 | 无模型v2 Work保存、幂等恢复及共享对话前端；合并树同受检ed0e2e19；生产执行绑定与持续推演待实施。[切片报告](../reviews/2026-10-16-thread-work-ledger.md) | shared-agent |
| work-ledger | e58ef9a4 | feature | 共同基座 · Work账本与任务入口 | PR #48双平台通过，已合入dev | v2无模型会话；Work保存、对象CAS及幂等恢复；旧专业历史只读；未启动持续执行。[切片报告](../reviews/2026-10-16-thread-work-ledger.md) | shared-agent |
| pack-selection-dev | 9eb84a341a148572cfbfc49db483e8e184dad522 | main | dev · Pack按需装配集成 | PR #46双平台通过，已合入 | native/authority声明与按需准备合入；合并树与受检cb08ef92一致；生产存储、v2及持续执行待接入。[切片报告](../reviews/2026-10-16-application-pack-selection.md) | shared-agent |
| pack-selection | 20226bf0 | feature | 共同基座 · Pack按需准备 | PR #46已合入，local-dev同源通过 | native/authority统一声明；选择准备保留Profile授权；Pi资源回执与旧专业边界；cb08ef92将共同基座CI限定依赖范围及15分钟步骤。[切片报告](../reviews/2026-10-16-application-pack-selection.md) | shared-agent |
| thread-version-dev | 32f18d2444fee2d1ab0cb9bd8d3157c8854f7526 | main | dev · 协议协商与恢复集成 | PR #44双平台通过，已合入 | v1服务/客户端协商及恢复提示合入；合并树与受检1a695af4一致；继续Profile/v2及无模型入口。[切片报告](../reviews/2026-10-16-thread-version-negotiation.md) | shared-agent |
| thread-version | a2efb791ff80ce8306ab6cc36393e88af5c8bcc5 | feature | 共同基座 · 协议协商与恢复 | PR #44已合入，local-dev同源通过 | 2d3f86c6实现v1 JSON/SSE协商，a2efb791补正升级状态；旧服务兼容、历史与草稿保留；v2及无模型入口待实施。[切片报告](../reviews/2026-10-16-thread-version-negotiation.md) | shared-agent |
| work-identity-control | 977601f9f4c3d316174e9d632fcc72a638b0f8fa | main | dev · Work基座三线同步 | PR #42双平台文档检查通过，已合入 | Work研究身份里程碑与CI验收记录对齐；三条研发分支快进同源，生产Profile/v2前端继续实施。[切片报告](../reviews/2026-10-16-work-research-identity.md) | shared-agent |
| offline-e2-delivery | e2eaee2403cb6d780b3f7564da86e0d083890673 | feature | 已交付离线包 · e2eaee2 | 已交付；最小安装ready通过，原归档未升级为f300 | 已交付linux/amd64归档1368607944字节；单次新安装/ready及同源身份通过，API与双worker同e2镜像，六角色AMD64，正常停止保留数据；runtime packages同28020，复用限定handoff/dispatch实测；公开投影与AC第3时段一致性两项开放，本包未重跑全量测试或Provider。历史：7c曾交付后撤回、不可交付，证据位于capstone-withdrawn-7c19766且原SHA保留；6064103仅为分支文档收据，不是交付源码。[包README](../../runs/user-local-offline/capstone-delivery-e2eaee2/README.md) [下载归档](../../runs/user-local-offline/capstone-delivery-e2eaee2/capstone-user-local-offline-e2eaee2-linux-amd64.tar.gz) [SHA256](../../runs/user-local-offline/capstone-delivery-e2eaee2/capstone-user-local-offline-e2eaee2-linux-amd64.tar.gz.sha256) [限定验证报告](../reviews/2026-10-15-pypsa-handoff-verification.md) | dev-trial |
| dev-current | f209fb18d7abb122b689e1b1a52c54fa13bf5371 | main | dev · 修复验收记录合并 | PR #29合入，双平台文档检查通过 | 验收文档与控制工具合入，packages与f300无差异；App5173实读f209fb1、dirty=false；后端保持f300验证来源与6c616058镜像；e2原包和其他环境不变。[限定验证报告](../reviews/2026-10-15-pypsa-runtime-followup-verification.md) | autonomous |
| offline-merge | f300d1f375ef20af005840a60af47b5e33ea62e8 | main | dev · PyPSA运行修复合并基线 | PR #28合入，双平台与local-dev重建核验通过 | c638真实区域3轮+AC-only第4轮通过，5operations投影正确；CI38723131332全过，root dev已快进且packages一致；local-dev ready/API双worker同镜像，各1060文件SHA256同f300，App f300无dirty；源码label仍development；e2归档未升级，算术及source建模投影边界保留 | autonomous |
| user-local | b7e68dd | main | dev · user-local版本管理合并基线 | 已合入，双架构验收及公开安装通过 | Git选择与capstone.sh共享数据管理；停止前兼容/配置检查；最终源码匿名拉取、旧数据升级/回放/回退、重启和浏览器通过；user-local-b7e68dd已公开 | dev-trial |
| dev-trial | 7832134 | main | dev · 用户试用交付合并基线 | 已合入，公开试用包已验证 | 无源码Compose、受限Provider、同源App、私有实例及精确源码/镜像检查；最终双架构各三案例九轮/回放/重启/浏览器、匿名拉取与公开安装入口通过；标签dev-trial-20261015-7832134 | dev-trial |
| cloud | ed2524f | main | 线上运行能力 | 已发布 | 电网静态分析、智能体对话、工作台与结果证据；当前用户试用起点 | live |
| baseline | a076b04 | main | 运行基线重整与本地隔离 | 已验收 | ed2524f → a076b04：实验 Pi/skills 与未验收回答实现移出运行代码；修正模型拓扑/历史接口；建立隔离 local-demo | main |
| main | cf72393bd6377d1de11d02a93728cdaa746a75d4 | release | main · 对话应用阶段发布 | PR #30已合入，完整release通过 | 用户确认f209fb1范围，含已验证PyPSA小修复；合并树与f209完全一致；CI38861900687双平台成功。实际e2交付包与用户安装保持原版，未进行新部署。[收口验证](../reviews/2026-10-16-main-dev-convergence-verification.md) | main |
| dev-business-base | 6ff7094 | main | dev · 恢复后开发基线 | 已集成，双平台通过 | PR #14候选bc08169两平台通过；恢复c3业务执行并保留独立轻量路由；三动作9px短窗与160px滚动；普通轻量路径与最终消息隔离；local-dev506项三角色同源；两实施分支接入此基线；已知业务缺陷及一次普通误路由保留，未作整体验收 | main |
| dev | faa6af9 | main | dev · 自主智能体合并基线 | PR #18已合入faa6af9 | 双平台PR门禁通过；统一研究/执行/结果证据、模型资源、场景图层和对话性能合入；正式两个demo按同一合并提交收口；旧控制文档已保留恢复来源 | autonomous |
| work-identity-dev | 85b6706f75994ff509cf73cf3d0003c385ab1eb4 | main | dev · Work研究身份集成 | PR #41双平台通过，已合入 | Work研究身份组件与开发CI分层合入；合并树与受检08556cc2一致；继续生产Profile/v2及前端接入。[切片报告](../reviews/2026-10-16-work-research-identity.md) | shared-agent |
| work-identity | 055a335f | feature | 共同基座 · Work研究身份 | PR #41已合入，local-dev同源验证通过 | 无模型研究、跨Attempt/Run/模型变化恢复、目标隔离；旧模型历史不迁移不删除；生产Claim/Profile/v2/前端仍未接入。[切片报告](../reviews/2026-10-16-work-research-identity.md) | shared-agent |
| dev-control | d4600ddc2e593ea3e0020b1b4685913c189ecd6a | main | dev · 研发控制基线 | PR #39双平台通过，已合入 | 三线HEAD显式展示，历史控制与产品里程碑区分；研发控制规则已固化到AGENTS.md；无运行代码或部署变更。 | shared-agent |
| shared-foundation-dev | d8fe6e2738639161525a66bce7a8f0a9588e2872 | main | dev · 共同基座执行接缝集成 | PR #36双平台通过，已合入 | 合并树与受检711f06a8一致；共同执行接缝及已有基线验收完成；Task 2身份/Profile及前端最小入口待实施。[基线报告](../reviews/2026-10-16-shared-execution-baseline.md) | shared-agent |
| pi | abf2f797c98f953a402aa25597018d6d5dfea0af | feature | 企业执行 · 已合入来源 | PR #31双平台通过并合入dev | 原生资源和专业资产保留；资源摘要及超时分类已修复；local-dev同源核验通过。统一循环和新工作台仍待实现。[收口验证](../reviews/2026-10-16-main-dev-convergence-verification.md) | pi |
| enterprise-dev | db16718445fb33ea242310076dd068b90b1996a6 | main | dev · 企业自主执行研发主线 | PR #31已合入，双平台通过 | 合并树与受检abf2f797一致；长期Pi分支已关闭，工作树与数据保留；后续按统一执行计划推进。[收口验证](../reviews/2026-10-16-main-dev-convergence-verification.md) | pi |
| research | 275dc00f | feature | Research Model · 历史设计来源（无R1实现） | 起点与依赖已适配，R1未实现 | 开发起点6ff7094；2b0b0a5适配现有对话/模型身份与证据接纳；独立审查、源码等价与doctor通过；不依赖撤回的编译/覆盖/预热；R0bf678f2保留历史参考；R1尚无代码，未部署 | research |
| autonomous-trial | 24d9a32 | feature | 自主智能体 · 试用部署点 | local-dev与cloud-dev基本试用通过 | 固定部署来源24d9a32；三任务链路终态已保存；业务结论尚有缺陷；后续源码变化未部署 | autonomous |
| topology-display | df69cda | feature | 拓扑显示修复 | local-dev前端已验证 | 小跨度坐标全图适配；放大上限与符号尺寸修正；41项检查及类型通过；真实179母线浏览器验证；后端与cloud-dev仍24d9a32 | autonomous |
| research-reset | 780fd70 | feature | 工作上下文重置 | 隔离界面与续接验证通过 | 复用模型重开事务，恢复打开基准、隔离新研究并保留历史；运行中拒绝；41项后端、71项App、21项真实PG及类型通过；真实重置、重连、历史读取和19.941秒后续AC通过；用户部署未更新 | autonomous |
| task-followup | 889b076 | feature | 任务追问绑定 | 历史执行解释链通过 | 明确引用同一Thread已结束任务；原模型版本保留，历史文字不冒充计算证据；重试保留引用；22项真实PG、141项App、74项后端及类型通过；真实选择/刷新/取消/390px验证通过；普通解释上下文缺口已修；历史只读投影与存储筛选43项及真实PG通过；原任务2467条缩至30条公开执行记录，历史保留；双路径只读工具已接入，69项及绑定、64项JS及类型通过；真实追问29秒读取成功且无仿真，解释未全证实；c886真实追问20.477秒通过，1次历史读取、无新仿真；重置前原上下文保留，回复与中文过程手机展示通过；原任务科学解释未全验收；用户部署未更新 | autonomous |
| integration-check | 053fa4e | feature | 自主智能体 · 整合检查 | 端到端及离线验证通过 | 39项grid端到端与3项Worker通过；7项离线、10项核心、8项完整脚本通过；能力矩阵24/24；保护摘要对齐已提交Authority改动；真实业务解释缺陷仍在；未合入或更新部署 | autonomous |
| autonomous-demo-repair | bfb2e83 | feature | 自主智能体 · demo恢复修订 | 云端已验证 | 原Thread恢复；只更新前端，后端94349e6；标签demo-20261014-0607-bfb2e83；后续性能候选尚未部署 | autonomous |
| autonomous-demo-first | 94349e6 | feature | 自主智能体 · 首次demo发布 | 基本发布检查通过，科学解释未验收 | 统一研究循环、任务执行与结果证据试用上线；三注册用例九轮及报告证据回放通过；旧Thread恢复缺陷由后续bfb2e83修复；标签demo-20261014-0552-94349e6 | autonomous |
| dialog-async-candidate | 07d618a | feature | 自主智能体 · 新建等待修复 | 86项相关检查及类型通过；local-dev同源ready | 创建响应后预热；本地POST0.145/0.025秒；真实阶段计时，demo已运行但验收未完成 | autonomous |
| autonomous | 2b6ae7b | feature | 自主智能体 · 发布身份与合并门禁 | 候选检查通过；已随PR #18合入dev | 安全身份回执进入启动日志；泛化来源文案断言；流式报告采用确定时钟验证；该候选已验证，正式发布采用dev合并faa6af9 | autonomous |
| dialog-demo-baseline | bd2a200 | feature | 对话启动 · 已验收基线 | demo已验收 | 缓存基础图与线程池创建；新建7.4/8.1秒，仍等待模型预热；保留回退来源 | autonomous |

| interaction-update | 687afbf | feature | 对话展示 · 紧凑结果与指令定位 | local-dev局部界面验证通过 | 内嵌有界结果、顶部表格切换、失败记录、滚动/靠右指令标记、悬浮定位、隐藏未完整追问入口；77项及类型、实页不跳位/不溢出通过；固定5173/8767，同镜像5f4409aeb0d9；整体目标未验收 | autonomous |
| node-timing | a3345ea | feature | 执行链路 · 节点耗时记录 | 诊断实测完成 | 已定位逐片段同步保存阻塞；原应用处理36.206秒、队列积压31.226秒；不把全部工具外时间当作模型推理 | autonomous |
| stream-batch | de543f2 | feature | 执行链路 · 保留片段的批存 | 局部性能实测通过 | 复用OPF25.759秒；新求解32.592秒，analysis.run1.456秒；保留全部片段，积压低于0.07秒；概况32.725秒仍待优化 | autonomous |
| execution-display | 42828fe | feature | 执行过程 · 真实计数 | local-dev已重建 | 工具调用与任务步骤分开计数，定位保留内联结果；138项及类型通过；尚未补齐原子动作全过程 | autonomous |
| execution-verified | 980b854 | feature | 执行过程 · 原生计时实测 | local-dev局部链路通过 | 真实OPF31.620秒，7轮全部结束并记录耗时，9项GRID有归属；默认最后展开、点击状态保留；动作目的待接入，准备与收尾未覆盖 | autonomous |

| context-memory | 03b8d96 | feature | 模型能力上下文 · 内存调度 | 局部检查通过，未部署 | 新对话共用worker缓存；容器/主机内存不足时回收空闲资源，保护执行中与当前复用资源；取消默认60秒清除和4个名额；92项检查通过；打开时准备与快速恢复待完成 | autonomous |
| context-deployed | 73b6c07 | feature | 执行链路 · 打开时准备 | local-dev已重建；切换修正重建中 | 同镜像cffcc357bd57；新对话打开8.487秒，首指令上下文获取0.000017秒；概况仍25.462秒；首次打开默认绑定f09a0c8已提交，25项真实PG通过；回收后快速恢复待完成 | autonomous |

| context-defaults | f09a0c8 | feature | 模型能力 · 打开与切换 | local-dev同源重建及真实切换通过 | API/双worker同镜像a1eb9faf0552；首次打开默认绑定、切回保留选择，25项真实PG通过；已准备模型切回0.038秒；原Thread新OPF28.801秒，回复10.445秒；回收后快速恢复待完成 | autonomous |

## 用户自安装试用版本

仅登记精确来源、已验收并公开的安装包。最新可安装运行版本不随普通文档提交漂移。

| ID | 精确Git提交 | 版本 | 发布地址 | 安装命令 | 验收状态 |
| --- | --- | --- | --- | --- | --- |
| user-local | b7e68dd83a580a713b09fa6d0c4aac0186252a84 | user-local-b7e68dd | https://github.com/uukuguy/capstone/releases/tag/user-local-b7e68dd | sh ~/capstone/capstone.sh install b7e68dd | 已验证可安装 |
| dev-trial | 783213489abd383bbf79225b29d9d718451dc597 | user-local-7832134 | https://github.com/uukuguy/capstone/releases/tag/user-local-7832134 | sh ~/capstone/capstone.sh install 7832134 | 已验证可安装 |

## Git节点展示规范

2026-10-14用户最新基线原则：PR #18已合入dev faa6af9 → 两个demo已正式发布同一dev合并提交并验收 → 从dev推进后续任务。2b6ae7b只保留候选验证记录；双平台PR、完整发布及合并后dev检查通过，正式标签demo-20261014-2028-faa6af9已推送。

本表是主图节点内容的唯一展示来源。全览角色确定必要和重要节点；
当前焦点、历史重要发布及部署来源同时保留。功能摘要使用两项简短说明，
详细验证和关联发布/部署标签由关键提交记录及实际Git标签提供。
新增部署来源时同时登记其节点内容，不由模板猜测当前功能或验证状态。

| ID | 全览角色 | 所属分支 | 功能摘要 | 展示状态 |
| --- | --- | --- | --- | --- |
| offline-gates-local-b56b4cd19-1224 | 本地开发来源 | dev | Sample 02 需求交付 Lean/TLA+ 与 `object_id` 源编号拦截、根治 `d55705` 轮询风暴与 6 组历史回归；全 9 项 Lean 门禁、Node 699/699 全绿与离线 5,328 点量测回放评测 | `local-dev` 全角色运行 `b56b4cd19`（后端 `d8155007e68d`、执行器 `5862238f3f36`，8/8 健康，Chrome 实页与容器内运行时门禁通过）。 |
| national-features-3f95aec16-1224 | 三区开发与灰度来源 | dev | 国调总线日/月预计算特征 Lean 4 + TLA+ 形式化门禁与批次熔断；SGAI 算例 `injection_verified`/`thermal_rating_verified` 质量标签与峰谷精确时刻联动 | #849 已合入，`dky3-dev`（`:5176`）与 `dky3-canary`（`:5175`）同源运行 `3f95aec16` 且浏览器版本、重启与 Atlas 探针全部通过；`dky3-stable` 维持 `e812f6d2f`。 |
| national-features-local-47e3c7ede-1224 | 历史本地开发来源 | dev | PR #849 受检提交（与 `3f95aec16` 文件树完全一致）；`deploy/general-pi.Dockerfile` 与执行器指纹清单对齐 | 历史 `local-dev` 重建来源，已升级至 `b56b4cd19`。 |
| dky3-dev-canary-767101fea-1224 | 历史三区开发与灰度来源 | dev | 恢复 `host-runtime-v1.json` 专业求解器可选启动契约；含 PR #829–#847 全部能力 | #847 已合入，已演进至 `3f95aec16`。 |
| s01-full-chain-closure-1224 | 历史本地开发来源 | dev | Lean 4 新增 `RepairRoute` 与 `allowOpenToolLoader`（72 定理/75 变异）；整数指纹规范化、首尾预览、原始输入优先与伪工具拦截 | #845 已合入，已演进至 `3f95aec16`。 |
| s01-formal-work-fixes-1224 | 历史本地开发来源 | dev | Lean 4 新增 10 定理（材料绑定/修复交付门控/纯本地隐藏图变更）；多槽位双主交付卡契约、非表格时序门控与 TLC `-Xmx2g`/汇总行修正 | #841 已合入，local-dev 已升级至 `ae5b8ee91`。 |
| sgai-multibus-cleanup-1224 | 历史本地开发来源 | dev | 清理 6 个 2 节点单线实验算例仅保留多节点 `SGAI-AH4`；发布数据网关 IEEE-14/39/57/118 级真实算例需求交接单 | #840 已合入，local-dev 已升级至 `b789f3a4a`。 |
| formal-entry-delivery-gate-1224 | 历史本地开发来源 | dev | Lean 4 验证状态机默认 `aligned` 准入（`ENTRY_MODE`）与提交前展示门禁（`COMMIT_GATE`）；零二次 LLM 确定性智能核心摘要与简明回答免误折叠 | #838 已合入，local-dev 已升级至 `b789f3a4a`。 |
| on-demand-gateway-1224 | 历史本地开发来源 | dev | 缺省网关配置项（可清空/可删除/重启不复活）与会话延迟绑定（G1）；任务级按需静默发现与先验发射（G2）及绿/橙/紫统一网关色标 | #836 已合入，local-dev 已升级至 `2c1678b69`。 |
| field-calibration-1224 | 历史本地开发来源 | dev | SGAI 预置环境透传与无模型静默按需电网发现；S1 多槽位双主 JSON 默认卡片与 Lean 10 定理 / TLC 9 回放（PD7–PD8） | #834 已合入，local-dev 已升级至 `fe7e1fbea`。 |
| product-delivery-closure-1224 | 历史本地开发来源 | dev | 制品交付 Lean/TLA+ 形式化闭环（PD1–PD7）与跨轮不可变版本链；白名单草稿隔离、唯一主表与终态门禁 | #832 已合入，local-dev 已升级至 `203272deb`。 |
| sgai-presets-unified-1223 | 历史本地开发来源 | dev | 7 个 SGAI 预置算例与 IEEE-39 统一入口；状态机统一双引擎执行与两态上下文隔离 | #829 已合入，已纳入 `4d9ee8d2c` 基线。 |
| local-dev-gateway-align-1222 | 历史本地开发来源 | dev | local-dev 锁定重建提交的独立 Vite 工作树并自动替换旧进程；已连接网关周期检测版本/契约漂移并自动对齐 | #821/#822/#824 已合入，local-dev 已升级至 `4d9ee8d2c`。 |
| national-grid-cases-1222 | 历史本地开发来源 | dev | 真实电网算例发现与双引擎闭环；Lean/TLA+ 策略与 r39 多站等值适配 | #819 已合入，local-dev 已升级至 14e419aed；待本机 r39 实测。 |
| dky3-work-1220 | 开发候选 | fix/work-wake-activation-limits-20261219 | 自动预读网关画像和目录；分工作区合并 | 两端目录 47 项。多轮结果不一致，后续候选未切换。 |
| dky3-users-1220 | 三区三端 | fix/work-wake-activation-limits-20261219 | 执行中直接发送；独立停止与紧凑上下文 | 三端开启自主执行。灰度与稳定版验证会话各 2 条步骤，两个接口读回通过。 |
| delivery-1221 | 上一版来源 | fix/dky3-delivery-1221 | 读取附件原始数据；拦截未确认的答复协议 | 原附件本地首轮频谱复算一致，追问超时后仅交付计划。#807、#808 已合入 dev。 |
| chain-1222 | 推理执行链 | dev | 控制指令和会话迁移；验证引用、拒绝恢复与结果发布 | #811 已合入。执行链回放通过，#812 修正测试类型。 |
| stable-delivery-1223 | 三区稳定版文件交付 | hotfix/stable-xml-1223 | 支持 XML 预览；提供已保存文件回执 | 现场核对文件按钮和下载摘要。 |
| admin-space-1222 | 三区稳定版单项更新 | feat/admin-workspace-stable-1222 | 管理员进入个人空间；发起和继续任务 | 登录隔离、重启与服务核验通过。 |
| deployed-version-1222 | 三区开发环境来源 | integration/harness-dev-1222 | 按状态执行与复用引用；界面显示核实后的九位提交 | dky3-dev 浏览器显示 c29c0417e；local-dev 已更新至 18d074f45。 |
| inline-bold-1221 | 结构化列表与卡片 | fix/dky3-inline-bold-1221 | 列表与表格显示加粗；保留代码和字面量 | 实测六个标题已加粗。计算和判级问题另记。 |
| product-source-1219 | 开发环境源码比对 | dev | 共用源码指纹；保留部署提交和组件版本 | #794 已合入，内网打包和本机开发共用输入清单。 |
| work-closure-1219 | 开发环境修复 | dev | 随状态展示执行与续行动作；限制加载后无依据交付 | #793 已合入。保留显式引用和正常读取。 |
| dky3-work-1219 | 历史部署 | dev | 新架构接入三区试用网关；核验量测回执 | 仅开发环境。调度回放与业务完成分开验证。 |
| work-access-view-1219 | 历史部署 | dev | 工作区限制只作诊断；保留已准入原件与独立行动 | #790 已合入。本机与远端聚焦检查通过。 |
| work-reused-decisions-1219 | 历史部署 | dev | 接纳新目标与新后继；复用提示让位于新异常 | PR #789 已合入。本机调度回归通过。 |
| work-repair-progress-1219 | 纠错与恢复 | dev | 在途操作按原身份确认；无进展时保留成果并说明限制 | #788 本机与远端通过。默认未切换。 |
| work-decision-readiness-1219 | 历史部署 | dev | 按依赖和顺序评估补救路径；局部改计划不能丢弃在途或刚返回的读取 | PR #787 已合入。本机调度回归通过。 |
| work-recovery-guard-1219 | 历史部署 | dev | 宿主核对同一操作和原始回执；晚到的旧数据不会成为新范围的证据 | PR #786 已合入。本机调度回归通过。 |
| work-independent-progress-1219 | 状态调度 | dev | 只唤醒就绪的局部问题；授权独立后继可在模型判断时继续 | #785 已合入。本机并发回放通过。 |
| work-dispatch-fence-1219 | 历史部署 | dev | 确认主请求与原视图一致；过期或撤回的视图无法再次发送 | PR #784 已合入。本机调度回归通过。 |
| work-wake-control-1219 | 历史部署 | dev | 保留未到齐的相关证据；等待通知晚到时重读状态 | PR #783 已合入。本机调度回归通过。 |
| work-source-support-1219 | 历史部署 | dev | 判断前区分受限原件与完整字段；显式关闭本会话选择 | PR #782 已合入。业务对照见记录。 |
| work-mode-choice-1219 | 历史部署 | dev | 会话恢复与新草稿状态可分；桌面和手机回放验证，未开启默认对齐 | PR #781 已合入。业务对照见记录。 |
| work-findings-1219 | 历史部署 | dev | 保留所有必要依据并校验终态；重复声明幂等，改写或冒用退回修正 | PR #780 已合入。业务对照见记录。 |
| work-verified-sets-1219 | 历史部署 | dev | 核对返回行，不创建额外调用或独立证据；G15 单独验证集合、重数和差异 | PR #779 已合入。业务对照见记录。 |
| work-review-delivery-1219 | 历史部署 | dev | 明确已读与可见的区别，保留页边界和原始来源；内核 88、应用 938、Node 217 通过，应用 35 跳过。五组重放。 | PR #778 已合入。业务对照见记录。 |
| work-issued-jobs-1219 | 历史部署 | dev | 异步任务只在模型选择后按回执等待或读取；本地回环与真实模型合成来源复核。未切换默认。 | PR #777 已合入。业务对照见记录。 |
| work-capability-view-1219 | 历史部署 | dev | 校验当前发布版本与准入；不替用户选择业务路径 | PR #776 已合入。业务对照见记录。 |
| work-handoff-runtime-1219 | 历史部署 | dev | 在执行器内完成接续检查；保留应用数据库隔离 | PR #775 已合入。业务对照见记录。 |
| work-resume-grants-1219 | 历史部署 | dev | 未决问题与反证优先；首次成功读取到达时填补主会话空白 | PR #774 已合入。首次交接缺少运行模块。修复中。 |
| work-delivery-1219 | 历史部署 | dev | 75 项内核、871 项应用、217 项 Node 通过，35 项跳过。；合成登记簿四页两次请求。跨日接续与正式入口耗时另验。 | PR #773 已合入。业务对照见记录。 |
| work-coverage-1219 | 历史部署 | dev | 74 项内核、855 项应用、217 项 Node 通过，35 项跳过。；本机真实纠偏与跨会话已通过。确认后收尾和同版速度待复核。 | PR #772 已合入。业务对照见记录。 |
| work-objectives-1219 | 历史部署 | dev | 明确冲突与独立问题仍可单独决策；重开存储和回执乱序测试通过 | PR #771 已合入。业务对照见记录。 |
| alignment-choice-1219 | 历史部署 | dev | 正式回环核对非推荐选择；历史回放不默认确认 | PR #770 已合入。业务对照见记录。 |
| work-affordances-1218 | 历史部署 | dev | 绑定原始请求并复核授权；由模型选择后执行 | PR #769 已合入。本机就绪，六次真实业务对照已记录。两题仍慢，继续测收敛与覆盖。 |
| reader-progress-1218 | 历史部署 | dev | 页面复用正式组件；历史游标与浏览器回放通过 | PR #768 已合入。业务对照见记录。 |
| work-updates-1218 | 历史部署 | dev | 不增加推理次数；Worker 核对修订和原话 | PR #767 已合入。业务对照见记录。 |
| work-convergence-1218 | 历史部署 | dev | 核对原件、字段和实际结果；改令后验证直读和程序缓存 | PR #766 已合入。业务对照见记录。 |
| work-bindings-1218 | 历史部署 | dev | 验证预检、执行条件和请求等价性；保留拒绝执行与缺项 | PR #765 已合入。业务对照见记录。 |
| work-decisions-1218 | 历史部署 | dev | 绑定判断及其依据；按决策需要选择并按事件顺序组织观察 | PR #764 已合入。原题出现重复展开。保留标准默认值。 |
| work-correction-1218 | 历史部署 | dev | 核对请求完整性、权限和来源修订；绑定新指令并隔离旧答复 | PR #763 已合入。业务对照见记录。 |
| work-review-1218 | 历史部署 | dev | 识别新回执、当前决定与失败原因；允许直接批读和按需接续 | PR #762 已合入。原题请求减少，耗时与证据质量未通过。 |
| work-actions-1218 | 历史部署 | dev | 结论记录引用与适用范围；按原件取字段、翻页和轮询 | PR #761 已合入。第四组未通过，保留反例。 |
| work-continuity-1218 | 历史部署 | dev | 保留未审阅材料与原件索引；合并同批未指定目标的部分回执 | PR #760 已合入。第三组因成本超限中止。 |
| work-catalog-1218 | 历史部署 | dev | 保留原件和可检索索引；一次决策提交判断与执行图 | PR #759 已合入。业务对照见记录。 |
| autonomous-harness-1218 | 历史部署 | dev | 工作状态驱动模型决策；宿主执行读取图并处理更正 | PR #758 已合入。安徽原题的对齐首轮未通过。 |
| decision-baseline-1218 | 开发基线 | dev | 恢复原有工具组合与会话上下文；保留失败记录和新设计提案 | PR #747 已合入。本机就绪，基线断言和类型检查仍有失败。 |
| agent-turns-1218 | 已回退的历史试验 | dev | 按精确字段读取已保存结果；缺分区时精简下一轮工具菜单 | PR #741–#745 已合入。PR #747 已撤回。 |
| gateway-observations-1218 | 历史部署 | dev | 保留声明与准入动作指针；同版映射复用缺分区证据 | PR #736–#738 已合入。定向测试通过。自主会话详见联调记录。 |
| preview-compact-compose-20261217 | 历史部署 | dev | 预览重数组折叠保留多源聚合；组合工具显式报出多余顶层键 | PR #733 合入 8f92fde33；local-dev 与 dky3-dev 增量构建与冒烟通过；canary/stable 留守 77becf9d2。 |
| gateway-execution-tuning-20261217 | 历史部署 | dev | 终态 `succeeded` 即停与大观测优先保留摘要键；引导显式叫停、批量并行与禁 `wait=0` 空轮询 | PR #730 合入 169ab34a9；曾验证并上线 local-dev 与 dky3-dev（已演进至 8f92fde33）。 |
| intranet-incremental-build-ci-slim | 工程提速关键合入 | dev | 新增内网离线源码增量构建器（125.33s），取消多 GB 整包搬运；瘦身轻量 CI 门禁并增加 npm 缓存与治理测试解耦 | PR #727 合入 a7c449a45，macOS intranet-deploy 1m49s 通过；运行部署维持原版本。 |
| provider-stream-abort-recovery | 历史部署 | dev | 中继诊断非标准中断、错误帧与空输出；SDK 自动重试并持久化脱敏失败回执 | PR #725 合入 5511bff40；曾验证并上线 local-dev 与 dky3-dev（已演进至 169ab34a9）。 |
| lazy-conversation-history | dky3-canary 与 dky3-stable 保留部署来源 | dev | 首屏读一页，向上滚动续读；选择指令时独立读取执行明细 | PR #721、#722 合入。canary/stable 保留 77becf9d2 就绪。 |
| progressive-history-reading | 历史部署 | dev | 会话边读边显示；主动选择按 Attempt 优先定位 | PR #719 合入 5b4938603。macOS 定向门禁通过，5174 实页复验通过。 |
| full-history-opening | 历史部署 | dev | 集中发布已读取的历史；首次展开时建立详细过程 | PR #717 合入 05c356765。macOS 门禁 3 分 56 秒通过，5174 与 API 回读同一提交。 |
| thread-open-round2 | 历史部署 | dev | 复用工作区访问模式并保留失败重试；首屏挂载前选定历史会话 | PR #715 合入 48bf52344，macOS 门禁 4 分 29 秒通过。部署记录见实测报告。 |
| sgai-rail-brand-title-20261213 | 历史 App 部署 | dev | 对齐左栏品牌头排版、28×28 徽标与紧凑居中；浏览器页签标题显示部署标签 | PR #693 合入 305d870d；5174 与 dky3 三泳道 App 已更新并验证标题与 401 鉴权。 |
| dky3-rollout-20261213 | 历史部署及内网回退来源 | dev | local-dev（:5174）与 dky3 三泳道（:5176/:5175/:5173）统一部署 b318786b；保留共享库、account 鉴权与 Qwen4 8016 配置 | 就绪、版本回读、401 鉴权隔离与 dky3-dev 真实产物哈希通过。 |
| thread-open | 历史部署 | dev | 首屏只等最近一页历史；后台补齐历史和可选绑定 | PR #689 合入。 |
| evolution-scale | 历史部署 | dev | 账户切换和网关不可用诊断；双宿主升级、回退和历史恢复 | PR #686、#687 合入。 |
| evolution-second | 历史部署 | dev | 隔离失联检查失败，按依赖复核结论；副驾可从独立制品安装 | PR #682–#684 合入，开发门禁通过。 |
| evolution-foundation | 历史部署 | dev | 指令重试复用身份，失效来源阻止复核；公开副驾契约与断流恢复 | PR #680/#681 合入，5174 真实历史恢复通过。 |
| copilot-visibility | 历史部署 | dev | 切换主会话保持副驾打开或收起；草稿和选段按会话隔离 | PR #678 合入 2b8bf1f3。本机实页验证通过。 |
| sgai-tab-title | 历史部署 | dev | 主工作空间页签标题统一为「智能体工作台」；历史兼容入口保留「电网分析 · 智能体工作台」 | PR #675 合入 ad124f7c。macOS 2m27s 通过，local-dev 同镜像 05e2a8134709 实页通过。 |
| sgai-three-tier-brand | 历史部署 | dev | 三段分层品牌头与加粗「智能体工作台」；统一 `<页面> · 智能体工作台` 标签页标题 | PR #673 合入 77f810dc。macOS 196 项全通，local-dev 同镜像 998d99a9ab48 实页通过。 |
| sgai-family-spec-v2 | 历史部署 | dev | 宝石青绿同源徽标与 48px 暖纸顶栏；补齐跨仓 `--sg-*`/`.badge.is-*` 令牌与指南入库 | PR #671 合入 21ccf6d3。local-dev 同镜像 d8013637474c，5174 实页 48px 顶栏/双控钮全通。 |
| sgai-ui-copilot | 历史部署 | dev | SGAI 家族令牌、顶栏/划词副驾与清空；56px 紧凑侧栏与数据导图 SVG 对齐 | PR #669 合入 c69d3b20。local-dev 同镜像 b2e5fce141a3，5174 Playwright 11 项实页通过。 |
| tool-failure-reason-20261211 | 历史部署 | dev | 工具结果截取前提取失败原因；历史目录搜索显示源端原因和请求号 | PR #647 合入，定向 macOS 和本地浏览器回放通过。 |
| review-trust-20261212 | 历史部署 | dev | 副驾共享 Thread 协议与提案事务；取数验证与轨迹分页 | PR #651 合入。真实会话恢复通过，网关实例遗漏转 R3。 |
| review-replay-20261212 | 历史部署 | dev | 授权回放与版本化资源；按行核对结论与变化 | PR #653 合入。真实轨迹来源、资源下载及摘要通过。 |
| copilot-recovery | 历史部署 | dev | 侧栏可直接选择结果线路；模型操作须确认并核对当前视图 | PR #666 合入。手动和真实模型两条路径通过。 |
| workspace-copilot-c4 | 历史部署 | dev | 侧栏跟随主任务及固定引用；定位线路并转交草稿 | PR #665 合入。真实任务、IEEE39 和窄屏通过。 |
| workspace-copilot-c3 | 历史部署 | dev | 直接提问或引用选区；审读示例可摘录、导出与调试 | PR #662 合入。桌面和窄屏实页通过。 |
| copilot-host-c2 | 历史部署 | dev | 宿主定制面板与草稿；按会话接收执行通知 | PR #660 合入。真实工具、断流恢复和窄屏交互通过。 |
| recovery-c1 | 历史部署 | dev | 失效任务停止回读；续流核对运行身份 | PR #658 合入。实际断流、回读与文件摘要通过。 |
| review-pilot-20261212 | 历史部署 | dev | 轨迹与提案协商会话版本；回查丢失的业务裁决回执 | PR #654 合入。浏览器选步和真实会话断流恢复通过。 |
| failure-diagnostics-merge-20261208 | dev 关键合入 | dev | 模型请求总时限进入失败摘要；历史回放优先保留工具记录 | PR #634 合入，定向 macOS 通过，历史接口回读两页九组工具事件。 |
| failure-diagnostics-deployment-20261208 | dky3 三泳道后端部署来源 | fix/native-failure-diagnostics | 保留模型请求总时限诊断；历史恢复优先保存工具记录 | 部署提交 7975e9ac 与 dev 合入提交 b011110a 的源码树相同；三条内网泳道回读通过。 |
| workspace-auth-cookie-isolation-20261206 | 当前 dev、local-dev 与 dky3 三泳道来源 | dev | 隔离同主机多端口会话 Cookie；403 显示当前登录账号与切换账号按钮并保持切换工作空间 | PR #620 合入 `dc372e6a`；同上下文实测 `:5176`/`:5175`/`:5173` Cookie 零串号与登出重登空间恢复通过。 |
| workspace-seamless-rollout-20261206 | 已验收研发里程碑 | dev | 交付 `/api/v1/auth/seamless` 书签工作空间无感登录与 Compose 认证变量透传；全环境上线 `CAPSTONE_AUTH_MODE=account` | PR #618 合入 `5bbeb4cc`；`local-dev` 及 `dky3-dev`/`canary`/`stable` 实测 `AuthGate`、RBAC 隔离与 `ndcc-auto` 无感直入通过。 |
| workspace-user-auth-merge-20261206 | 已验收研发里程碑 | dev | 交付 `CAPSTONE_AUTH_MODE` 账号认证与个人/共享工作空间 RBAC；上线 `AuthGate`/`AccountMenu`/成员管理与只读守卫 | PR #616 合入 `83194d2b`；隔离真实 PG account E2E 与 `local-dev` 同镜像 `3a924c8dc65f`（`open`）通过。 |
| enterprise-workbench-merge-20261206 | 已验收研发里程碑 | dev | 交付企业工作台 Waves 1–4 与有界 ZIP 打包；对齐版本化协议头并消除误报工作空间冲突 | local-dev 同镜像 `bb441e20b968`、1440/1280/390 实页与 ZIP 打包验收通过。 |
| gateway-directory-facts-20261205 | 已验收历史内网基线 | dev | 数据导图消费中立 `gateway-directory-facts/1` 契约；Vite 开发头实时读取 `/__capstone-build` | PR #604–#609 已合入，`27c92fca` 保留为无源码变更的 `general-pi` 镜像基线。 |
| shared-workspace-lanes-20261205 | 已验收研发里程碑 | dev | PostgreSQL 共享受管工作空间、网关注册表与数据导图；按 `execution_lane` 隔离双泳道执行 | PR #594–#600 通过 macOS 门禁并上线内网共享存储双泳道。 |
| hosted-network-policy | 已验收研发里程碑 | dev | 托管修改使用操作员凭证；App 显示实际策略及权限 | macOS 门禁与安装镜像权限矩阵通过。 |
| hosted-gateway-default | 已验收研发里程碑 | dev | 托管匿名选择仅绑定当前 Thread；全局网关管理要求操作员凭证 | macOS 门禁与安装镜像权限矩阵通过。 |
| hosted-grid-source | 已验收研发里程碑 | dev | 部署级读取需要操作员权限；工作台通过当前 Thread 读取 | macOS 访问门禁与安装镜像权限检查通过。 |
| simulator-evidence-write | 已验收研发里程碑 | dev | 保留旧证据并返回原错误；清理临时文件后可重试 | macOS 专项、安装镜像故障注入和 Goal/Mission 产物回读通过。 |
| goal-archive-resume | 已验收研发里程碑 | dev | 归档期间排除 Goal 候选；恢复后接纳原规划命令 | macOS 门禁和安装镜像的独立 PostgreSQL 验证通过。 |
| gateway-response-loss | 当前本机构建来源 | dev | 按宿主调用身份读取诊断；会话测试区分准备和创建请求 | macOS 会话运行时门禁通过。 |
| gateway-composition-catalog | 研发主线 | dev | 按发布目录开放组合工具；RPC 测试覆盖按需读取 | macOS 门禁通过。 |
| goal-planning-deleted-candidate | 研发主线 | dev | 跳过已删除的初始规划候选；步骤复核继续处理有效候选 | macOS 门禁与安装镜像探针通过。 |
| goal-deleted-candidate | 研发主线 | dev | 跳过已删除的续行候选；同一批次继续处理下一条 | macOS 门禁与安装镜像的两种删除竞态验证通过。 |
| debug-source-sync-post | 已验收研发里程碑 | dev | 调试状态只读网关缓存；归档同步由 POST 显式发起 | macOS 门禁与已缓存版本的部署回读通过。 |
| workbench-preparation-post | 已验收研发里程碑 | dev | 访问模式通过 GET 查询；worker 通过 POST 准备 | macOS 门禁及三个 worker 的部署就绪流通过。 |
| debug-observation-types | 已验收研发里程碑 | dev | 调试响应格式检查；Native 保留 PID 归属校验 | macOS 门禁、Linux 进程清理与导出回读通过。 |
| debug-evidence-read-only | 已验收研发里程碑 | dev | 显式导出保存调试快照；GET 保留数据库行版本 | macOS 调试门禁、独立 PostgreSQL 与本地部署回读通过。 |
| historical-product-reference | 已验收研发里程碑 | dev | 固定选取内容和版本；Native 通过资源读取历史内容 | macOS 产物引用门禁和本地重建通过。 |
| thread-material-reference | 已验收研发里程碑 | dev | Thread 接纳固定材料版本；Native 续行按引用读取 | 真实 Native 续行读取并交付原始字节。 |
| deferred-resource-verification | 已验收研发里程碑 | dev | 完成请求登记持久校验；独立 worker 校验并发布资源版本 | 超过 1 GiB 上传回读通过；真实 Worker 验证 1 GiB 只读副本。 |
| native-stream-publication | 已验收研发里程碑 | dev | 产物按块下载并校验摘要；对象存储按块回读并计算文本前缀 | macOS 定向门禁通过。 |
| harness-storage-contracts | 当前研发与本机构建来源 | dev | Harness 执行及 pandapower 结果恢复定向类型检查；对象存储读取保持二进制边界 | PR #509 至 #511 的 macOS 门禁通过。 |
| control-active-runtime | 本机后端构建来源 | dev | Control 活跃列表使用部分索引；API 与三类 worker 使用同一镜像 | local-dev 就绪，现有 PostgreSQL 已创建索引。 |
| control-active-list | 本机 App 观测来源 | dev | 活跃列表使用固定的状态谓词；通用预备语句使用部分索引 | 定向 macOS 门禁通过。 |
| worker-claim-preflight | 本机后端来源 | dev | 空队列一次查询且零次领取；已有任务继续并发执行 | 两条真实模型指令执行重叠约 2.1 秒。 |
| resource-publication-recovery | 资源恢复 | dev | 就绪标记原子发布；临时文件与交付文件分目录 | 全国 Goal 报告和 Mission 三份文件通过摘要核对。 |
| historical-product-context | 产物上下文 | dev | 历史产物元数据与正文使用同一对边界；每次渲染生成新标记 | 两次容器内渲染配对成功且标记不同，API 和 App 就绪。 |
| native-resource-staging | 大文件暂存 | dev | 暂存续传保留分块边界；独立任务并发拼装 | 29 项测试通过，1 GiB HTTP 发布回读摘要一致。 |
| mission-reviewed-products | 已验收功能 | dev | 在暂停时保存产物引用；在结题时核对实际文件 | 真实会话恢复后七项验收通过。 |
| mission-child-recovery | 历史本机来源 | dev | 同步父子暂停；恢复评审接收失败指令中的用户原话 | 已验证同一绑定恢复。实际文件交付待核验。 |
| goal-resume-reassessment | 历史本机来源 | dev | 支持显式调整执行上限；按独立输入重新选择指令 | 真实会话恢复后采用第 2 版计划，首条指令直接使用独立切片。 |
| review-local-readback | 历史本机来源 | dev | 修复存储计数与会话入口；补全应用依赖 | 4 份 Goal 和 2 份 Mission 产物的摘要及长度一致。 |
| goal-material-readback | 历史本机来源 | dev | Goal 续行保留精确版本；后续指令读取所选材料 | 本机原会话仅选择两个历史产物，下载报告与原件一致。 |
| local-dev-review-20261130 | 本机后端来源 | dev | Goal 保留传输错误；Mission 按同一修订委派 | API 与三个 worker 同镜像，两个 Mission 重建后均可回读。 |
| mission-user-decision | 历史本机来源 | dev | 首轮委派说明证据需求；等待用户决定时暂停 Mission | PR330 内存与 PostgreSQL 路径通过。 |
| goal-gap-decision | 历史开发来源 | dev | 缺口报告可独立交付；待决事项阻止结题 | PR326 真实模型复核。 |
| goal-final-step-merge | 历史开发来源 | dev | 单步计划补数后继续执行；保留原目标验收条件 | PR323 真实会话通过。 |
| goal-binding-merge-20261129 | 开发集成与本机来源 | dev | 人工查数结果保留来源；恢复后可读取选中的文件 | PR322 定向验收。 |
| goal-review-merge-20261129 | 开发集成 | dev | 复盘决定暂停或继续；目标满足时直接结算 | PR321 已合入。 |
| goal-review-source-20261129 | 本机来源 | fix/goal-evidence-review | 普通查询可在暂停期间完成；恢复原目标时重新判断 | macOS 定向检查通过。 |
| paged-export-merge-20261129 | 开发集成 | dev | 保存有界预览；按容量分卷并保留网关回执 | PR319 定向 macOS CI 通过。 |
| paged-export-local-20261129 | 本机来源 | feat/gateway-page-batches | 从保存回执核对全量数据；三份 CSV 均获交付收集器接收 | 5174 App 来源已核对。 |
| context-task-inspection-20261122 | 开发集成与本机来源 | dev | 请求快照保存实际消息边界；任务页展示指令的保存修订 | 定向 CI 与历史会话浏览器验证通过。 |
| context-request-all-20261122 | 开发集成与本机来源 | dev | 直接显示全部已采集条目；展开时读取正文 | 定向 CI 与真实记录浏览器验证通过。 |
| context-request-diff-20261122 | 开发集成与本机来源 | dev | 请求 JSON 格式化与语法高亮；对比可读取原始前后正文 | 定向 CI 与真实记录浏览器验证通过。 |
| context-request-trace-20261122 | 开发集成与本机来源 | dev | 请求条目共用执行记录样式；上一请求对比保留正文展开 | 定向 CI 与真实记录浏览器验证通过。 |
| local-context-auto-read-20261122 | 开发集成与本机来源 | dev | 自动显示请求条目；本机同源授权单项正文读取 | 定向 CI 与真实记录浏览器验证通过。 |
| request-context-diagnostics-20261122 | 开发集成与本机来源 | dev | 受控读取请求条目；追踪来源和相邻请求变化 | 定向 CI 与真实任务正文复测通过。 |
| request-context-density-20261122 | 开发集成与本机来源 | dev | 上下文首屏显示占用、缓存与条目；模型请求与执行记录双向定位 | 定向 CI、桌面和窄屏验证通过。 |
| request-context-link-20261122 | 开发集成与本机来源 | dev | 从执行记录直达所选请求；展开已有工具返回片段 | 定向 CI、真实执行和隔离浏览器通过。 |
| context-drilldown-20261122 | 开发集成与本机来源 | dev | 分类色块和列表可下钻；所选调用与指令联动 | 定向 CI 与两条真实指令关联复测通过。 |
| instruction-context-inspector-20261122 | 开发集成与本机来源 | dev | 按指令追踪模型用量与压缩；右栏区分回执和估算 | 定向 CI 与真实调用核对通过。 |
| enterprise-workspace-controls-20261122 | 开发集成与本机来源 | dev | 输入区保留当前任务操作；右栏承载计划、成果与过程记录 | PR211 已合入。定向 CI、规范重建与正式浏览器核对通过。 |
| mission-autonomous-merge-20261121 | dev 集成里程碑 | dev | Mission 可直办或混合委派；局部失败后保留独立成果 | PR195 合入。受检 c91304d1 通过真实混合、部分交付及 macOS CI 44911834579 |
| continuous-task-context-merge-20261121 | dev 集成里程碑 | dev | 持久上下文支持压缩后恢复和运行中接管；Goal 可自主修订、暂停恢复与归档 | PR190–193 已合入，Goal 最新候选三项真实验收通过 |
| continuous-task-context-source-20261121 | 本机实际部署来源 | feat/goal-autonomous-progression-20261121 | 主会话可控制 Goal 执行；验收引用绑定到保存的产物和执行回执 | macOS CI 44902108149 与本机真实验收通过 |
| shared-task-continuation-merge-20261121 | 开发集成 | dev | Goal 和 Mission 共用任务状态；续作保留已记录交付 | PR186、真实任务与 macOS CI 通过 |
| shared-task-continuation-source-20261121 | 本机研发运行来源 | feat/shared-task-continuation-20261121 | 原记录只读；按来源版本交接 | 真实续作与同镜像检查通过 |
| native-office-profile-merge-20261121 | 开发集成 | dev | 任务 UID 私有配置；普通命令转换通过 | PR184 与四条真实文件重放通过 |
| native-office-profile-20261121 | 既有本地研发来源 | fix/native-office-task-profile-20261121 | 每个任务预建私有配置；PPTX 渲染和 XLSX 重算 | 两条真实转换和四条完整重放通过 |
| managed-skill-merge-20261120 | 开发集成 | dev | 修复托管安装；任务按需发现并独立验证文件 | PR182、实际 dev 重建和真实 XLSX 交付通过 |
| task-state-presentation-merge-20261120 | 开发集成与本机来源 | dev | 缺口随回答显示；直接追加指令 | PR180 定向检查与浏览器实测通过 |
| task-state-continuation-merge-20261120 | 开发集成与本机来源 | dev | 保留任务状态版本；记录显式用户验收 | PR178 定向检查与浏览器验证通过 |
| mission-organizer-recovery-merge-20261120 | 开发集成与本机来源 | dev | 在原绑定恢复复盘；保留暂停和取消 | PR176 定向检查和真实复盘恢复通过 |
| research-mode-retirement-merge-20261120 | 开发集成与本机来源 | dev | 移除研究模式入口；历史回执可读 | PR174 定向检查及真实文件下载通过 |
| mission-child-delivery-merge-20261120 | 开发集成与本机来源 | dev | 原 Mission 委派恢复交付；组织者复盘接收核验边界 | PR172 定向检查和真实文件恢复通过 |
| native-independent-files-merge-20261119 | 开发集成与本机来源 | dev | 独立文件继续交付；正式回复说明已保存文件 | PR170 定向检查和真实文件读取通过 |
| presentation-layout-merge-20261119 | 开发集成与本机来源 | dev | 表格溢出自动换布局；保留原数据和说明 | PR168 与原会话输入重放通过 |
| goal-followup-merge-20261119 | 开发集成与本机来源 | dev | 停住的 Goal 允许新指令；复盘原因与后续动作可见 | PR166 与实际会话提交验证通过 |
| native-workflow-merge-20261119 | 开发集成与本机来源 | dev | Goal 步骤恢复后继续复盘；Mission 发起会话恢复后接回已有审查 | PR164 与本机 Goal 故障注入通过 |
| native-durable-merge-20261119 | 开发集成与本机来源 | dev | 重启后读取原终态回执；核对原文件字节与身份 | PR162 与本机重启验收通过 |
| native-delivery-merge-20261119 | 开发集成与本机来源 | dev | 恢复原指令的正式回复；验证并发布原制品字节 | PR160 与真实模型故障注入通过 |
| native-observation-merge-20261119 | 开发集成与本机来源 | dev | 只读核对原生子任务；正式会话交付保留准入 | PR158 与实际 dev 重建通过 |
| attempt-ownership-merge-20261119 | 开发集成与本机来源 | dev | 当前所有者持锁提交；心跳延迟只提示，保留结果和制品 | PR156 与实际 dev 重建通过 |
| session-goal-merge-20261119 | 开发集成与本机来源 | dev | 同一会话主 Agent 规划并复盘；两步成果与逐项验收恢复 | PR153 与实际 dev 重建通过 |
| harness-reference-local-20261118 | 本机验证候选 | fix/harness-reference-continuity-20261118 | 续接原模型上下文和视图；Mission 依赖使用原网关回执 | 真实 Work 和 Mission 通过 |
| enterprise-inline-reply-20261118 | 已合入 dev | dev · PR148 | 主会话可读真实回复；主线显示执行进展并链接完整记录 | CI 与真实会话复验通过 |
| enterprise-workspace-entry-20261118 | 已合入 dev | dev · PR146 | 独立企业路由与布局偏好；复用真实会话、输入及成果 | macOS CI 和本机桌面、窄屏验收通过 |
| mission-registered-skills-20261118 | 已合入 dev | dev · PR144 | 精确技能版本与委派执行；暂停后保留原版本 | CI、技能加载及成果复验通过 |
| mission-versioned-resources-20261118 | 已合入 dev | dev · PR142 | 精确资源版本与子任务授权；暂停后按原版本恢复 | macOS CI、本地模型与原字节验收通过 |
| mission-conversation-20261118 | 已验证组织闭环 | feat/mission-foundation-20261118 | 粗略意图与渐进规划；真实制品授权及逐项验收 | 一次提交/两任务/两复盘/原字节实测通过；待定向CI/dev集成 |
| instruction-admission-20261118 | 已接受会话控制 | dev · PR140 | 主会话执行中提交与边界接纳；状态条与停止恢复 | CI与实际5173真实验收通过 |
| execution-details-20261117 | 已接受App | dev · PR138 | 右栏执行过程与正式回答；制品独立 | 定向CI与实际5173验收通过 |
| control-runtime-views-20261117 | 已接受App | dev · PR137 | 运行泳道与来源事件诊断；原绑定定位与阅读位置保留 | CI与实际5173验收通过 |
| control-events-20261117 | 已接受事件层 | dev · PR136 | 持久Control事件与有界读取；来源定位与旧历史缺口 | CI与实际本机接口通过 |
| control-task-board-20261117 | 已接受App | PR135已合dev | 持久任务状态与交付看板；原会话定位及请求恢复 | CI与实际5173验收通过 |
| session-sidebar-stability-20261117 | 旧元数据症状修正 | PR128来源，已关闭 | 冷切换复用完整置顶行；移除操作拒绝迟到历史响应 | 行数验证不等于导航常驻；完整契约由PR131重新验收 |
| persistent-navigation-merge-20261117 | 本机实际部署来源 | dev | 左栏与目录属于工作空间；选中高亮与会话内容独立切换 | PR131合入8d5fa71d，受检6eb7c637/macOS CI44026102168，规范重建f3bb77d2与实际5173严格证明通过 |
| compatible-session-merge-20261117 | 本机历史会话恢复 | dev | 已保存任务自动呈现正文；新旧混合、草稿与执行状态保持原归属 | PR133合入6714d223，受检567d2638/macOS CI44034580886，137App/类型与真实历史恢复通过 |
| session-sidebar-merge-20261117 | 本机实际部署来源 | dev | 完整置顶元数据跨重挂载保留；列表顺序和滚动位置稳定 | f818d2e9规范重建、同镜像faf6c85a、ready及5173通过，原始10个置顶ID一致 |
| control-delegation-20261117 | 已合入的阶段二产品来源 | dev（PR126来源分支已关闭） | 后台委托与现有工作台；原文件跨Thread授权和显式接受 | 真实双阶段/下载/接受/重启/控制/预算/期限通过；183后端/71App；受检0529e059/macOS CI43929754196通过 |
| control-delegation-merge-20261117 | 已合入阶段二 | dev | 独立Control目标委托与原文件接续；版本化成果验收与用户接受 | PR126合入87e780df；实际dev规范重建/5173恢复通过；云端/demo不变 |
| agent-goal-mode-20261116 | 已合入的阶段一来源 | dev（PR125来源分支已关闭） | 有界目标、控制与持久自动接续；原文件引用、保存成果和恢复 | 产品9dd95faf；CI43909552457通过，已合入4f511d46并在实际dev验收；云端/demo不变 |
| durable-session-pins-20261116 | 已合入的持久置顶来源 | dev（PR124来源分支已关闭） | PostgreSQL持久置顶与旧记录迁移；失败保留、精确重试和清理保护 | PR124已合入4834ebe3；原10个置顶在实际dev重建后保留 |
| worker-interruption-merge-20261116 | 当前dev接受基线 | dev | 中断时草稿原子封存；后续指令读取保留原稿 | PR120合入44abf3c5；批准的macOS CI43806396571通过116秒；新执行权候选尚未合并 |
| recoverable-long-task-merge-20261116 | 已接受的长任务产品基线 | dev | 执行权到期与自动停止；精确回执恢复、不确定结果和历史续作 | PR121合入00999b8a；批准的macOS CI43839482466通过240秒；实际dev续作与刷新通过 |
| receipt-recovery-20261116 | 已合入的长任务来源 | feat/recoverable-long-tasks-20261116 | 有界执行与自动停止；回执恢复、不确定结果和历史续作 | 产品40ddb637；本地多故障路径已验证，取消/上下文检查通过，PR121已合入00999b8a，macOS CI通过；独立review未获结果 |
| recoverable-long-task-20261116 | 已验证的worker故障恢复阶段 | feat/recoverable-long-tasks-20261116 | 执行权到期与进程独立停止；后台租约回收和历史续作 | f577d6f0；真实worker丢失与续作通过；重启/不确定结果待验收，无CI批准 |
| worker-interruption-products-20261115 | 已合入的文件恢复来源 | fix/worker-interruption-products-20261115 | 原子封存未完成捕获；同Work历史恢复 | 产品f0976baf；PR120合入44abf3c5，macOS CI通过；native生命周期由PR121合入00999b8a |
| historical-input-merge-20261115 | 已接受的dev运行来源 | dev | 历史输入交付与幂等账本；现有执行详情恢复 | PR117合5798dad6；macOS CI149秒；实际dev重建、同镜像及两回执/7下载/刷新通过 |
| historical-input-delivery-20261115 | 已集成执行链来源 | feat/historical-input-receipts-20261115（已关闭） | 确认交付后持久幂等；执行详情恢复 | 产品492b78e2，受检6625c0bb；PR117合5798dad6；macOS CI43704515136通过149秒 |
| resource-range-implementation-20261115 | 已接受的dev交付 | dev | 有界读取及持久回执；真实模型报告与来源恢复 | PR115合并f185c080，受检6f5605d4，macOS定向CI43686809091通过229秒 |
| resource-range-design-20261115 | 已确认设计依赖 | research/resource-range-design-20261115 | 有界读取及持久回执设计；复用上传与原生执行 | d4814039；用户书面确认，随实现交付dev，非独立活动实现 |
| result-rows-20261115 | 已接受专业结果局部分析来源 | feat/result-row-selection-20261115 | 版本固定行列引用与私有冻结；真实分析报告与来源恢复 | 产品419b07b8；PR113接受，185后端/255前端通过 |
| result-rows-merge-20261115 | 已接受dev集成与本地运行来源 | dev | 精确行引用及局部分析；报告解释与Authority事实分离 | PR113合dc2aa71a；CI通过212秒，实际dev重建与恢复通过 |
| product-adoption-runtime-20261114 | 当前后端运行来源 | feat/product-comparison-adoption-20261114 | 会话隔离与流式来源校验；持久采用及有界对照 | 后端825634e6镜像8bcee8cd3516；App928c7aee；本地闭环通过，非云端发布 |
| product-adoption-merge-20261115 | 已接受实现与本地部署来源 | dev | 成果对照与显式采用；来源追溯与恢复验证 | PR111合入c6167e5e；定向CI通过139秒，实际dev重建接受 |
| product-adoption-20261114 | 已合入的成果续作闭环 | feat/product-comparison-adoption-20261114 | 显式系列关联与采用审计；原文对照及历史版本保留 | 后端/前端已接入；真实采用稿模型续作通过；浏览器对照/采用/刷新及切换恢复通过；PR111与定向CI已接受 |
| workspace-research-20261114 | 当前应用实现候选 | research/capstone-app-workspace-20261114 | 版本固定段落与持久索引；多选身份及容量感知分页 | 分支HEAD 46baa17e；PR109已合入dev ae0761d1；运行来源a65b35b6；三轮与刷新通过；PR109已合入dev |
| release-v1-1-0 | 已接受发布基线 | main · v1.1.0 | 产品/backend/App1.1.0，独立组件版本保留；正式应用边界、Pi执行与国网PPT | b6b144c7；CI43564049919双平台通过，tag远端验证；dev回流/云部署另列 |
| release-v1-1-0-listener-fix | 当前本地运行来源 | main历史修复来源 | TCP接收队列对齐现有连接预算；不更改执行授权 | fcc55dbc；3308后端、Linux60轮、真实续接及hash通过；第二次CI双平台通过，已由PR105合入main/tag |
| release-v1-1-0-candidate | 首次本地完整受检历史 | 已关闭release/v1.1.0 | 产品/backend/App版本及锁一致；冻结统一框架、执行与国网PPT能力 | 04f127e4本地完整门禁26分56秒通过；首轮两项失败及补修保留，第二次CI已通过并由main b6b144c7/v1.1.0接受 |
| presentation-renderer-identity-20261114 | 历史受检运行来源 | dev | 产物回执绑定渲染器版本及源码；安装软链接入口保持可用 | ddc3df02增量已由PR104接受；原本地86项渲染回归通过 |
| presentation-merge-20261114 | 当前dev已接受基线 | dev | PPT模板、同源PDF与冻结重生成；可信执行统计及旧分支收口 | 8d97596c，PR104定向macOS CI通过4分08秒；实际dev重建/默认入口及47条下载摘要恢复通过 |
| presentation-integration-20261114 | 已接受的功能提取来源 | dev | 默认国网与模板目录/PDF；可信服务总线统计及当前dev修复 | 29c0ce72已由PR104合入8d97596c，非活动候选 |
| presentation-owner-candidate | 历史实现恢复来源 | archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | 原PPT实现历史；实际功能已由PR104回流dev | 81dd3652原SHA与8个未提交文档保留，非活动研发 |
| reference-owner-research | 已归档研究 | archive/branch-ownership-20261114/uukuguy/reference-execution-research | 原设计与试验恢复来源；不占主线交付范围 | 2bd086af；组合试验已移植，其他问题归设计待办 |
| resource-projection-20261113 | 架构改进受检来源 | feat/architecture-retirement-closeout | 资源分页、附件预算、共享状态、工具按需加载；独立pandapower应用与旧包退役 | PR101已合入0616023f；定向macOS CI通过 |
| architecture-retirement-merge | 架构改进主要合并及运行来源 | dev | 架构资源与执行入口改进合入；旧grid-agent发行包及CLI退役 | PR101代码基线；受检树一致，实际dev规范重建与恢复通过 |
| retirement-local-source-20261113 | local-dev精确运行来源 | feat/architecture-retirement-closeout | API与三worker统一退役集成源码；真实模型成果保存与续接 | 同镜像f8270cec；App0c5be667；成果哈希与浏览器刷新通过 |
| app-revision-20261111 | 历史App版本补修 | archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | App提交号显示8位；继承PPT模板与当前调用统计 | 12项检查、类型、规范重建及实页显示通过 |
| default-template-20261110 | 三区研发来源 | archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | 普通PPT入口缺省国网；显式模板保留且无静默回退 | 两dev环境已更新并实测，原运行任务未中断 |
| report-repair-20261110 | 已验证报告交付基线 | archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | 完整内容契约和可操作排版诊断；已请求报告按真实保存文件判定完成 | local-dev/dky3-dev已更新，生成/失败状态/文件摘要通过；本轮不做CI或PR |
| template-library-20261110 | 已验证模板库与总线基线 | archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | 持久模板目录与国网PPT/PDF源包；服务总线当前调用统计及执行过程标题栏 | 原两dev验证通过；增量现已由PR104合入dev，本轮未改远端环境 |
| investigation-merge-20261110 | 远端dev主要合并 | dev | 调查执行联合基线合入；已通过macOS定向CI | PR100 merged d7358eac，远端环境不变 |
| actual-dev-pr100-local | 实际dev本机运行来源 | dev | 本地审计合流；规范重建与真实短任务 | ready与两轮产品/恢复通过，非远端发布 |
| investigation-closeout-20261110 | 已合入的精确CI来源 | 已关闭的调查分支 | 测试授权在准备后计时；联合定向CI通过 | PR100已合入；detached恢复工作区保留 |
| investigation-ci-20261110 | PR100远端HEAD及失败CI来源 | uukuguy/investigation-skills-20261108 | 首次批准的macOS定向检查；源码与f9ff0de0相同 | CI失败5分10秒；保留原源码，无第二次运行 |
| dky3-candidate-20261109 | 三区精确部署来源 | uukuguy/investigation-skills-20261108 | 保留provider指导与usage；拒绝未await观察序列化 | 部署健康；dsv4空流超时，真实任务未通过；效率未通过 |
| measurement-query-efficiency | 执行链补修，未合入 | uukuguy/investigation-skills-20261108 | provider指导与精确契约保留；未await句柄拒绝序列化，已完成引用可恢复 | 178Python/97Node与本地ready；100秒/20模型/21工具请求、10源值正确，效率未通过，无CI |
| measurement-provider-source | provider接线试跑来源 | uukuguy/investigation-skills-20261108 | provider声明按授权投影；精确usage保留 | 178Python/91Node通过；114秒/26模型/15网关尝试，10源值正确，效率未通过 |
| measurement-selection-source | 选择投影试跑来源 | uukuguy/investigation-skills-20261108 | 标识词精确搜索；完整选择条件与紧凑回执 | 100秒/21模型/13网关尝试，10源值正确，效率未通过，无CI |
| measurement-joint-source | 联合试跑来源 | uukuguy/investigation-skills-20261108 | 容器回环保留原Host；正式网关联调源固定 | 本地ready与运行哈希通过；效率未通过，无CI |
| process-tail-height | 记录窗口高度修复，未合入 | uukuguy/investigation-skills-20261108 | 执行中底部允许最大高度；上滚保持空间限制 | 142项组件/类型及本地ready；实时长过程实页待确认，无CI |
| template-report-runtime | 模板生成候选，未合入 | uukuguy/investigation-skills-20261108 | 结构化正文解释、章节顺序与模板目录；按授权使用隔离文本读者 | V12现有成果自主编报16页/13论证/3审阅返回，逐页对照就绪；58Python/36Node，无CI |
| bounded-investigation-repair | 有界调查补修，未合入 | uukuguy/investigation-skills-20261108 | 指令范围提醒与证据边界；组合leaf计数、重试保留与检查点回执 | 两轨真实取数各10个源值核对通过，13调用回执已保存；283直接消费者通过/32跳过，无CI |
| automatic-skill-selection | 自动方法选用修正，未合入 | uukuguy/investigation-skills-20261108 | 当前上下文选用方法；加载、报告与产品分别记录 | 本机两轮/反例及聚焦通过；三区研发/原业务未重跑，无CI |
| session-skill-scope-v1 | 技能目录候选，未合入 | uukuguy/investigation-skills-20261108 | 已安装技能只读查看；状态图标与英文名 | 聚焦检查与local-dev就绪；原IG1剩余验收开放，无CI |
| investigation-skills-v1 | 调查技能候选，未合入 | uukuguy/investigation-skills-20261108 | 六项按需方法与统一任务状态；技能记录、并行启动器计时与紧凑错误 | 本地真实试跑和定向检查通过；分析质量有限制，无CI |
| tool-execution-lifecycle-v1 | 本机执行记录候选，未合入 | feat/gateway-contract-context-reuse-20261107 | 通用8路排队与真实进程节点；持久回执与同批工具连线 | 本机真实16项/峰值8及产物/恢复通过；未启动CI |
| progressive-gateway-v1 | 本机渐进发现候选，未合入 | feat/gateway-contract-context-reuse-20261107 | 摘要目录与按需精确契约；版本派发、失败显示与续接保真 | 定向与模型/页面通过；规划成本及独立审查未接受，无CI |
| gateway-capability-merge-20261107 | 主要合并 | dev | 动态能力与专业动作分解；分段契约和版本边界复验 | PR98正常合并；macOS定向通过，业务及性能边界保留 |
| dynamic-capabilities-20261107 | 已合入产品来源 | dev（原修复分支已关闭） | 动态能力与问题分解；契约复用与探索兜底 | 已经PR98集成并在本机运行；业务与性能接受未完成 |
| gateway-auto-20261106 | 三套dev当前部署来源 | fix/gateway-auto-negotiation-20261106 | 自动同步网关工具；按任务冻结来源快照 | 三套就绪及真实切换/刷新/后续指令通过 |
| native-closeout-20261106 | 三套dev精确部署源 | main · dev-snapshot-20261106-22cd1728 | native与Thinking修正；有界工具编排 | PR94通过；PR95研发例外；三套就绪及真实短会话通过 |
| batch-regression-20261105 | local-dev本地补修来源 | refs/capstone/fixes/batch-regression-20261105（未合入dev） | 独立分页链有界并发；稳定工具身份与helper契约 | 已部署；真实12查询并发4、0工具错误及CSV/刷新通过，网关缺包待协查 |
| structured-batches-20261105 | 前次本地批次来源 | refs/capstone/features/structured-batches-20261105（未合入dev） | 独立调用结构化提交；共享会话限流与逐项结果恢复 | 两查询通过；复杂任务仍有串行与调用错误，当前由984131e3补修 |
| first-thinking-latency-20261105 | 前次本地诊断来源 | refs/capstone/fixes/first-thinking-latency-20261105（未合入dev） | 私有首Thinking阶段计时；单次绑定publication快照复用 | 普通会话3.1359秒，DSV4首Thinking与性能未接受；本地由4ba17891承接 |
| intranet-tool-origins-20261105 | 内网独立配置修正来源 | refs/capstone/fixes/intranet-tool-origins-20261105（未合入dev） | 缺省排除未启动专业端点；保留显式域源配置 | 22项通过；63与三区生效，运行源码367374aa，63普通8.0752秒/准备1.7879秒 |
| direct-native-entry-20261105 | 两内网最后确认运行来源 | refs/capstone/fixes/direct-native-entry-20261105（未合入dev） | 移除前置理解轮次并直接执行；专业工具与网关发现保持授权边界 | 原普通与网关入口目录通过；专业超预算取消，完整任务/性能未接受；本地试验7387ef7f |
| thinking-capability-20261105 | 三套联调历史共同来源 | refs/capstone/fixes/thinking-capability-20261105（未合入dev） | dsv4显式声明Thinking能力；理解与native传递模型能力 | 470项与复审通过；Thinking显示通过，性能与回答语义未通过，当前由367374aa承接 |
| default-dsv4-20261105 | 三套联调前次共同来源 | refs/capstone/fixes/default-dsv4-20261105（未合入dev） | 内网默认dsv4（18804）；明确选择和本地默认保持 | 原默认请求验收保留；当前由3a8eaf76承接 |
| smooth-thinking-20261105 | 三套联调前次共同来源 | refs/capstone/fixes/smooth-thinking-20261105（未合入dev） | 单轮理解与冻结模型；Thinking短批次/后台批量及准确任务归属 | f34验收保留，当前由bfb16344承接；63真实产物与网关验证通过 |
| direct-thinking-20261105 | 三区后台与App试验来源 | refs/capstone/experiments/direct-thinking-20261105（未合入dev） | 真实Thinking先推送，后台批量入库；保持正式游标和失败边界 | 定向与两模型简短会话通过；Qwen推送早于入库，整体性能待用户复测 |
| single-pass-intent-20261105 | 三区后台单轮理解来源 | refs/capstone/fixes/single-pass-intent-20261105（未合入dev） | 完整冻结请求一次理解；计时分清诊断与会话 | 定向与真实完整规划通过；不作固定延迟/全面提速承诺 |
| thinking-visibility-20261105 | 三区App显示补修来源 | refs/capstone/fixes/thinking-visibility-20261105（未合入dev） | 无文本时保留活动指示；收到与完成后保留真实片段 | 66项/类型/构建通过；仅App更新，未重启用户任务后端 |
| intent-backpressure-20261105 | 三区后台修复精确来源 | refs/capstone/fixes/intent-backpressure-20261105（未合入dev） | 理解与执行文本共享缓冲；理解绑定冻结模型 | 106项与97消费者通过；两模型真实理解及简短任务恢复通过 |
| intranet-source-20261105 | 内网后台精确来源 | refs/capstone/intranet-candidates/20261105-fixed | 受管理解与执行收口；内网模型注册适配 | .63和三区已部署健康；任务验收未通过，未合入dev |
| dky3-app-20261105 | 三区App精确来源 | refs/capstone/dky3-dev-candidates/20261105 | 显式dky3-dev环境标签；独立实例与同源API | 定向检查和构建通过；缺省三区研发网关已连接 |
| main-managed-resources | main前次合并 | main（历史0b68c607） | 资源管理与执行恢复合入；用户授权双平台定向门禁例外 | PR88合入0b68c607；全量发布缺口保留 |
| offline-selection-fixture | 权限测试修复来源 | milestone/offline-selection-mode-20261103（已合并关闭） | macOS权限显示误报修复；定向门禁覆盖离线安装器 | PR90合入dev；macOS CI212通过/3跳过，33秒 |
| execution-capacity | 已合入功能来源 | feat/execution-capacity-20261103（已关闭） | 观察恢复与有界会话；排队取消与一致文案 | PR91合dev；定向CI及真实并行/产物/页面通过 |
| capacity-wake-fix | 已合入锁竞争唤醒补修来源 | fix/capacity-lock-wake-20261103（已合并关闭） | 确认匹配的待执行状态；无新通知时按原间隔重试 | 100项真实PG/线程与类型/审查通过；PR92及定向CI3分05秒通过 |
| conversation-type | 已合入会话字号来源 | fix/conversation-typography-20261103（已关闭） | 指令/回答与左栏正文同为13px；标题/表格保持比例层级 | 本机151项/类型/页面通过；PR93及macOS App CI1502项/构建通过 |
| intranet-managed-runtime | 前次dev及内网基线 | dev（历史6c55e6ee） | 历史集成来源；CSV恢复验收来源 | 当前dev与三套部署由新节点及部署卡显示 |
| intranet-runtime-25c71f85 | 前次内网运行来源 | main | 管理禁用与同镜像运行；两轮真实任务和刷新恢复 | 2026-11-03验收通过，现由6c55e6ee承接 |
| release-local-validation | 当前本机运行来源 | dev | 类型契约与逐次思考测试迁移；API/worker规范重建与同镜像 | 本机分段验证；完整发布缺口保留 |
| managed-resource-milestone | 固定标签里程碑 | dev | 持久安装与隔离依赖；内网管理入口与执行器禁用开关 | 标签固定；后续已按定向例外合main并部署内网 |
| managed-installation-runtime | 前次本机验收 | dev | Skills/MCP隔离安装及持久恢复；依赖、凭据与离线预装包 | 支持范围本机通过，内网未更新 |
| intranet-summer-runtime | 前次内网部署来源 | dev | 调用目的持久留存；非特权报告生成 | 历史验收保留，后续内网运行源已更新到6c55e6ee |
| execution-integrity-runtime | 当前本机验收 | dev | 原始异常与诊断保留；多轮资源恢复及失败后继续 | 本机验证通过，内网未更新 |
| conversation-controls | 已合入会话修复来源 | 原fix/conversation-small-items-20261031 | 提交期指令与Thinking关联、ESC停止和终态确认；版本冲突保留输入、JSON/MCP错误摘要 | App1419及构建通过，22适配器复测通过；真实取消、续发及刷新通过，PR79已合 |
| conversation-runtime | 当前本地重建来源 | fix/conversation-small-items-20261031 | d8b检出重建且后端源码未变；App提示修复由根Vite提供，产品来源d89248e0 | 规范ready、API/worker同镜像160e55be及清理通过 |
| gateway-picker-merge | 已合入研发主线 | dev | 全局网关实例管理和持久恢复；置顶迁移与会话清理、归档删除交互 | 合并f8ba44bd；受检f6b4e120的macOS41113507626通过14分44秒 |
| gateway-picker-head | 已合入产品来源 | 原feat/gateway-instance-picker | 全局网关详情、显式切换和启动恢复；置顶迁移、清理反馈、归档删除和紧凑确认浮窗 | PR77已合入；App1409及后端227通过，最后保护修复46项及独立复核通过 |
| gateway-selection-base | 已合入研发主线 | dev | 优先业务工具及合法组合；事件流与状态快照隔离，避免无输出等待 | PR76合并085b948f；完整研究质量和性能另行验收 |
| gateway-picker-runtime | 本地重建来源 | feat/gateway-instance-picker | 网关连接私有持久化与失败保留；3秒健康、5秒准入和启动恢复 | 候选f6b4e120规范ready、API/worker同镜像39911ad3，项目定向清理完成；18001选择保持 |
| enterprise-composition-head | 已合入研发主线 | dev | 有限网络静默预算与显式SDK重试记录；会话读取不扫描无关过期任务 | 合并bb2cd895；后端、前端、Kernel与真实网络检查通过，非云发布 |
| enterprise-composition-runtime | 本地验证来源 | dev | 同一Work跨轮关联和精确产物版本保留；网络异常不无界等待，已有结果继续保留 | 镜像c6913a6e，2634后端及定向检查通过；没有完整研究提速接受 |
| unified-agent-active | 历史后端产品字节来源 | dev · 原feat/unified-agent-loop | ce185a14组织者交接防护，执行器保留普通工具；历史ready与清理195305-28422通过 | 停止及新指令通过，已随PR67合入；429历史构建与ce185字节相同，当前运行见ed0 |
| gateway-failure-merge | dev 代码集成里程碑 | dev | PR66 网关目录与失败诊断已合入；固定 f397fbef 历史里程碑 | 当前 dev 已推进 32d72c28 |
| unified-agent-head | 已合入功能来源 | feat/unified-agent-loop | 统一入口与轻量循环，Deep Research 默认不启用；每轮按需自主启用，无手动选择器 | de648f58 必需 macOS CI 通过，PR67 已合入 |
| unified-agent-merge | dev 固定集成里程碑 | dev | PR67 合入 32d72c28，受检来源 de648f58；产品与 ce185 相同 | 必需 macOS 40327531795 通过，非云发布或完整分析接受 |
| purpose-electrical-head | 已合入功能来源 | feat/purpose-electrical-diagrams | 来源电气图与布局；f9010be5 修正逃逸通道 | PR68 已合入，必需 macOS CI 通过 |
| purpose-electrical-merge | dev固定历史里程碑 | dev | PR68合入9d691624；f9010be5必需macOS CI通过 | 40339429930，12分31秒；当前dev已推进bcd1a5ad |
| gateway-electrical-head | 固定业务验收源 | dev · 原feat/gateway-electrical-views | 动态准入、初始化指导与任务菜单已部署；非图查询、CSV主要成果及刷新恢复通过 | 固定214c业务验收，PR69已合入；运行来源ed0，性能仍波动，图形后续暂停 |
| gateway-current-runtime | 当前local-dev来源 | dev · 原feat/gateway-electrical-views | ed0c5ff2规范重建成功，五角色健康且restart0；原线程刷新全部成果保留，定向缓存清理完成 | API/三个worker同镜像cad1795d6259；PR69已合入，CI40409319046通过，工作树恢复引用保留 |
| gateway-electrical-merge | 固定产品集成里程碑 | dev | PR69合入bcd1a5ad，固定产品集成基线；全网关动态准入、指导和限定非图业务接受 | 受检519bf75f，产品CI40409319046通过27分16秒；当前HEAD见图中dev节点，运行ed0c、业务验收214c不变 |
| gateway-electrical-runtime | 历史后端恢复来源 | feat/gateway-electrical-views | 9e01f5dc 的 API/worker 同镜像；规范 exit 2 后恢复 ready 200 | 已由 214c2e23 替代，旧 native restart 1 与失败证据保留 |
| purpose-electrical-runtime | 历史后端构建来源 | feat/purpose-electrical-diagrams | 429d3a35 构建镜像，后端字节同 ce185；native 冷启动超时后五角色恢复健康 | 规范命令 exit 1，后续 ready 200、镜像一致及定向清理通过 |
| unified-agent-runtime | 早期本地验证来源 | feat/unified-agent-loop | 6f61185f 轻量 inventory 通过；12.542486 秒、1 调用 7 scope，无图/子任务 | 局部真实验证，已随 PR67 合入；后端运行 ce185 |
| unified-conversation-merge | 主要代码集成里程碑 | dev | 统一会话、Stop后新指令及有界诊断已集成；实际dev主App5173及既有Thread/Work恢复通过 | 固定代码来源6f9ca536；PR60已合入，CI40201683198通过8分11秒、定向步骤6分14秒；PR61控制收尾已完成 |
| unified-conversation-runtime | 已验证本地运行来源 | dev · 原feat/unified-conversation-diagnostics | Stop新指令、产物与刷新恢复通过；单次诊断report恢复旧probe并保留advisory缺口 | 运行afe173cf，已随PR60集成；84文件与6f一致，原镜像保留；Stop89.073秒/诊断恢复178.175秒通过 |
| enterprise-data-design | 已合入接入设计 | dev · 原feat/enterprise-data-gateway | 真实生产数据研究接入契约，网关管理后端；模型拓扑客户端复验 | 设计及运行实现已合入；模型计算仍后置 |
| enterprise-data-runtime | 前次本地运行来源 | dev · 原feat/enterprise-data-gateway | 受控生产数据工具、任务授权撤销和私有挂载；真实研究报告、同工作追问与刷新恢复 | 原运行22e61786已规范重建；八文件五角色哈希、UID拒读及原产物恢复通过 |
| enterprise-data-merge | 重要研发集成里程碑 | dev | 生产数据MCP接入、来源与报告；有界native-runtime研发检查 | PR58已合入48da021b；受检树一致，macOS16分9秒通过，无云端发布 |
| offline-e2-delivery | 当前交付重点 | fix/user-local-network-view | 已交付Linux AMD64更新包、单次安装ready通过；f300源码已修后续runtime问题，e2原归档未升级 | 已交付e2，保留原包及原校验值；包内仍是旧runtime，不冒充f300验证 |
| dev-current | 已验证发布范围 | dev历史来源 | 两项修复验收记录与控制工具合入；产品packages与f300一致 | f209fb1作为PR #30发布范围；local-dev已验证合入来源abf2f797 |
| offline-merge | 最新产品修复合并基线 | dev | 派生模型结果投影按验证修订展示；AC使用保存的Generator调度输入 | f300d1f已合入，双平台通过；local-dev ready、三后端文件SHA与重建时App身份核验通过 |
| user-local | 重要试用发布与开发基线 | dev | Git选择、管理命令与共享用户数据；双架构旧数据升级回放及回退、公开安装通过 | 已合入并发布，用户业务待验证 |
| dev-trial | 重要试用发布与开发基线 | dev | 无源码安装启动、同源App及受限Provider；双架构公开包已验证，用户正在试用 | 已发布试用包，用户业务待验证 |
| cloud | 历史重要发布 | main | 电网静态分析、智能体对话与工作台；计算结果与证据随运行保留 | 历史发布起点 |
| main | 已发布应用基线 | main | 阶段完整对话应用及已验证小修复；短期维护，保留未来对话场景发展 | PR #30合入cf72393b；双平台完整release通过 |
| dev-business-base | 开发分支起点 | dev | 恢复业务执行并保留独立轻量路由；Pi与自主智能体的共同业务基线 | 已合入，业务缺陷保留 |
| dev | 重要demo发布与大分支合并 | dev | 统一研究、执行、结果与证据合入主线；两个demo固定该基线，保留发布验收与回退来源 | 两个demo已验收 |
| thinking-merge | 主要代码集成里程碑 | dev | PR62已合入，Thinking及任务状态边界已在实际dev入口核对；历史目标与本轮任务分离 | 固定364aa6e9；受检80c，macOS40220567507通过，独立复核无重要阻断；不等同于云端发布 |
| thinking-source | 已验证本地运行来源 | dev · 原feat/streamed-thinking | 当前任务目标来自本轮图/进度，保留目标仅属研究记录；79源码核对通过 | 内容0dcbd466；镜像6c6c8b956ebf/native11c0da509403；真实新任务123秒为正确性而非性能验收 |
| grid-scale-merge | 主要代码集成里程碑 | dev | PR64整合10W+源图与精确指令视图；原生模型退出、拒绝诊断和原参数回放通过 | 固定78f81e66；受检44e8eca2，macOS7分31秒、主5173和真实华北交付通过 |
| grid-scale-source | 已合入并本地验收 | dev · 原feat/grid-scale-view | 华北10W+源元素与站点分区；精确逐指令视图、模型退出和有界拒绝诊断 | 华北连续任务、五文件、57/56图及主5173通过；模型构建缺口保留，无云发布 |
| gateway-dynamic-runtime | 历史通用网关本地来源 | dev · 原refactor/gateway-dynamic-bindings | 通用网关结果和续接动作绑定，任务授权与回执保留；有界视图读取支持返回页大小 | 根dev61ec56c6规范重建exit0、ready200、同镜像989226e8与清理通过；App产品d9e24798、dirty=false，目录及视图协议、真实任务通过，渲染和性能未接受 |
| mission-entry-merge-20261121 | dev 集成里程碑 | dev | 显式 Mission 首轮登记与执行；应用自动复盘和结算交付 | PR200 合入。候选 c5e97e91 通过 macOS CI 44917196539 和真实文件下载校验 |
| goal-history-merge-20261121 | dev 集成里程碑 | dev | Goal 可重用已登记的旧产物；复盘后持续执行已接纳步骤 | PR199 合入。候选 eea759ba 通过 macOS CI 44916120177 和真实三步 Goal 下载校验 |
| goal-criteria-merge-20261121 | dev 集成里程碑 | dev | Goal 计划保留用户明确条件；同题三入口均完成真实交付 | PR203 合入。候选 65a8d56d 通过 macOS CI 44918704560 和三份文件摘要校验 |
| handoff-compaction-local-dev-20261122 | 本机研发部署来源 | dev | 有界摘录绑定已保存的完成事件；低上下文续作读回原任务和补充指导 | 候选 9eb72e38 通过定向 CI 44928261529 和真实同源续作 |
| instruction-takeover-local-dev-20261122 | dev 集成里程碑 | dev | 接管保留和指导等待短暂行锁；续作命令唤醒原生 worker | 候选 0c01a89d 通过定向 CI 44925279516 和两条真实接管链路 |
| continuous-task-local-dev-20261121 | 本机三入口验收来源 | dev | 真实三入口均完成交付；API 和 worker 共同使用已验证镜像 | 本机规范重建，三份下载文件摘要一致 |
| progressive-context-dev | 薄上下文生命周期 | dev | 逐次装配和预算控制；模型级回退与业务引用续接 | macOS 专项与 5174 实测通过 |
| exact-gateway-follow-dev | 本机研发部署来源 | fix/thin-exact-gateway-follow | 宿主续接原业务动作；压缩后保留显式空值和单次派发 | macOS 专项与 5174 实测通过 |
| unavailable-gateway-action-dev | 本机研发部署来源 | fix/thin-unavailable-gateway-action | 明确呈现跨绑定续接缺口；保留独立调用能力 | macOS 专项与 5174 实测通过 |
| local-dev-root-closeout | 本机研发部署来源 | dev | 根目录重新构建 API、worker、Pi 和 App；保留数据库和对象存储卷 | 5174 就绪，原会话 Word 预览通过 |
| thin-view-window-dev | 本机研发部署来源 | fix/thin-view-window-contract | 派发前校验视图时间窗；续页使用原引用 | 5174 会话及 HTTP 联验通过 |
| thin-recovery-context-dev | 本机研发部署来源 | fix/thin-recovery-context | 保留经宿主验证的状态；续轮无网关派发 | 两次 5174 联验通过，续轮各 3 次模型调用 |
| thin-gateway-receipt-dev | 本机研发部署来源 | fix/thin-gateway-receipt-state | 保留原回执的执行状态；区分业务响应缺口 | macOS 专项通过，5174 已就绪 |
| thin-pressure-projection-dev | 本机研发部署来源 | fix/thin-pressure-projection | 两级压缩工具预览；调试包记录实际派发和估算变化 | macOS 专项与 5174 实测通过 |
| gateway-worker-verification | 本地验收来源 | dev | 网关事件按任务目录准入；回归覆盖意图持久化与成果取消 | PR #550、#551 macOS 定向检查通过。安装镜像探针通过。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |
| control-receipt-read | 本地验收来源 | dev | PostgreSQL 读取剔除旧回执；保留迁移和精确重放 | PR #559 macOS 专项与安装镜像探针通过。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |
| backend-resource-cache | 本地验收来源 | dev | 复用构建下载缓存；API 与三类 Worker 采用同一镜像 | PR #562 macOS 打包及安装镜像验收通过。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |
| gateway-event-provenance | 本地验收来源 | dev | 宿主核验网关事件来源；保留原事件读取 | PR #556 macOS 专项与安装镜像探针通过。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |
| mission-equipment-resume | 本地验收来源 | dev | 设备变化时交回 Mission 组织者；入队沿用已校验目录 | PR #553 macOS 门禁通过，安装镜像探针通过。[评审交接](2026-11-30-capstone-review-remediation-handoff.md) |
| gateway-rollup-glue-merge | 本机开发部署来源 | dev | 固定聚合同次提交短脚本；独立进程只处理精简 JSON | PR #569 macOS 门禁、隔离候选和 5174 刷新通过。 |
| local-demo-defaults-20261203 | 本机演示后端来源 | dev | 保留持久置顶状态；修正重建身份校验 | 定向 macOS 通过，后端及网关就绪。 |
| gateway-map-backend | 本机研发后端来源 | dev | 真实目录回执形成导图；隔离保存工作空间和实例数据 | local-dev API 与三 Worker 镜像一致。 |
| gateway-map-app | 本机研发前端来源 | dev | 右栏展示网关全景；点击对象和指标核对来源 | 两个会话刷新后均显示 10 节点、5 条关系。 |
| slice-view-v2-source-20261204 | 本机研发部署来源 | dev | 渐进目录透传已验证视图覆盖并自动刷新；分字段 BM25F 与工具集地图消除误探 | local-dev 镜像 335eeb4d0835 与五组盲测通过。 |
| slice-view-v2-merge-20261204 | 开发主线合并及本机部署来源 | dev | 渐进目录透传切片视图覆盖并自动刷新；分字段 BM25F 与工具集地图消除误探 | PR #577 macOS 门禁（47236831142）与五组盲测通过。 |
| gateway-mindmap-candidate | 数据导图历史候选 | feat/gateway-mindmap-20261204 | 对象与指标目录采用层级布局；Inspector 展示属性与来源 | 历史候选，后续 PR #579 已合入。 |
| gateway-mindmap-rebuild | 数据导图原型级重构 | dev | 还原暖纸双维脑图、底部 Jump 侧翼与邻域相机；修复目录统一合并、真实源表关系与批量候选边界 | PR #582 macOS 门禁 47270069425、干净 local-dev 重建与实页零重叠/零泄露通过。 |
| deployment-version | 页头版本与部署回执 | dev | 部署时固定 Git 提交；详情展示各组件来源 | PR #602 和 5174 实页验证通过。 |
| gateway-mindmap-slice-ingest | 切片视图 `source_refs` 与精确命中入图 | dev | 按目录契约从切片视图提取实体与关联边；确认唯一精确命中并升级候选节点 | PR #591 合入 dev `b3f351a6`；`local-dev`（镜像 `5e7c6c202f3f`）与 5174 `青山500kV变电站` 验收通过。 |
| gateway-mindmap-slice-ingest-source | 切片视图入图产品来源 | dev | `directory_facts` 契约解析 `source_refs`；唯一精确命中升级与历史回填验收 | PR #591 受检 `df4fc2ca`；20 项单测、Pyright 零错误与 5174 实页验收通过。 |
| gateway-mindmap-evolve | 数据导图导航聚合演进与浮层修正 | dev | 新增四视角聚合、单位分组与协同草稿及最短路径寻路；清理合成样本并保留跨会话面板与无遮挡验收 | PR #588/#589 合入 dev `e1d51cd3`；`local-dev`（镜像 `139f00b43614`）与 5174 实页 Playwright 通过。 |
| gateway-mindmap-evolve-source | 本机开发演进产品来源 | dev | `projectMindMapLens`/`computeEgoLayout`/`findRelationPaths` 与草稿注入实现；浮层顶左堆叠与停靠分析篮修复窄屏遮挡 | PR #588/589 受检 `15fc779f`/`64404b9b`；82 项定向单测与 5174 实页四截图通过。 |
| gateway-mindmap-focus | 数据导图保缩放锚定与来源溯源跳转 | dev | 点击节点保持当前缩放并原位锚定；支持多条来源回执（`source_receipts`）与跳转到所属会话/指令 | PR #586 macOS 门禁 47302446438、干净 local-dev 重建与实页 139% 缩放锚定及来源跳转验收通过。 |
| gateway-mindmap-focus-source | 本机开发产品来源 | dev | `computeAnchoredPan` 保持缩放原位锚定；`source_receipts` 多来源回执与 `openGatewayMapSession` 会话跳转 | PR #586 受检 f89511c8；local-dev 镜像 8fe4c7be591a 与 5174 实页验收通过。 |
| gateway-mindmap-polish | 数据导图切会话与指标治理 | dev | 修复单子项悬空边、Activity SVG 变虚与切会话重置；扩展量测映射提取与对象拓扑度排序 | PR #584 macOS 门禁 47290199149、干净 local-dev 重建与双会话实页验收通过。 |
| gateway-mindmap-polish-source | 本机开发产品来源 | dev | 实色连线与 useId SVG 隔离消除悬空和变虚；全局分区状态保持跨会话展开与镜头一致 | PR #584 受检 5e96b3d8；local-dev 镜像 7c98e3201d93 与 5174 双会话验收通过。 |
| gateway-mindmap-merge | 数据导图开发合入 | dev | 对象与指标目录采用层级布局；Inspector 展示属性与来源 | PR #579 macOS 门禁 47255092822 通过；画布问题由 PR #580 修复。 |
| gateway-mindmap-repair | 数据导图画布修复 | dev | 修复画布显示并保留焦点；验证折叠、搜索、来源和关联 | PR #580 macOS 门禁 47258009858 与浏览器专项通过。 |
| local-dev-gateway-url-candidate | 本机研发后端来源 | local-dev 候选 | 统一工作区链接；首页回读会话网关 | 本机已部署，完整源码树等同 7ea3f08b。 |
| gateway-url-merge-20261203 | 当前研发位置及本机 App 来源 | dev | 旧企业链接归一；首页与侧栏共用会话网关信息 | PR #573 macOS 通过，两套 App 身份回读通过。 |
| dev-head | 当前研发位置 | dev | 当前 dev 的 Git 提交；部署来源由独立节点记录 | 生成时解析 origin/dev。验证和部署状态见各自记录。 |
| local-qwen-preset-deployed | 本机开发部署来源 | dev | 27B 和 35B 独立配置；模型菜单展示短名及 Qwen 图标 | 27B 可选，首次工作台请求超时 |
| compact-composition-context | 本机开发部署来源 | dev | 精简工具组合模型可见说明；保留按需帮助与调用约束 | 103 项直接运行时检查及 macOS CI 通过 |
| gateway-source-scope | 本机开发部署来源 | dev | 匹配请求与已发布来源范围；保留业务目录按需发现 | 123 项本地定向检查及 macOS CI 通过 |
| independent-debug-merge-20261126 | 开发主线合并 | dev | 独立 Pi 调查与双仓取证；授权快照及离线复验 | PR273 已合并，macOS 专项通过 |
| debug-stage-findings-merge-20261126 | 开发主线合并 | dev | 核验 Capstone、网关和源码引用；现场快照及受控下载 | PR275 已合并，macOS 专项通过 |
| debug-history-worker-merge-20261126 | 开发主线合并 | dev | native worker 共享历史源码库；专项 CI 验证边界 | PR278 已合并，macOS 专项通过 |
| debug-gateway-freeze-merge-20261126 | 开发主线合并 | dev | 快照冻结原回执；按原调用复核当前授权 | PR280 已合并，macOS 专项通过 |
| debug-readable-merge-20261126 | 开发主线合并 | dev | Debug 步骤与阶段结论同屏；真实浏览器可滚动 | PR283 已合并，macOS 专项通过 |
| debug-card-visual-merge-20261126 | 开发主线合并 | dev | 完整调试命令与计时；精简操作行和同色右栏 | PR285 已合并，macOS 专项通过 |
| debug-evidence-recovery-merge-20261126 | 开发主线合并 | dev | 恢复记录与停止快照；摘要状态与单一读取入口 | PR287 已合并，macOS 专项通过 |
| independent-debug-local-dev-20261126 | 本机开发部署来源 | feat/browser-debug-investigations | 双仓精确版本读取；按事件分页及快照导出 | 5174 真实 Pi 复验通过 |
| debug-stage-findings-local-20261126 | 本机开发部署来源 | feat/debug-evidence-references | 阶段结论即时保存；现场查看和受控下载 | 5174 真实 Pi 及快照导入通过 |
| debug-history-worker-local-20261126 | 本机开发部署来源 | fix/debug-worker-source-library | 历史源码只读挂载；Pi 诊断时间线离线导入 | local-dev 同镜像就绪 |
| debug-gateway-freeze-local-20261126 | 本机开发部署来源 | fix/debug-frozen-gateway-evidence | 网关回执冻结；下载重核权限 | local-dev 同镜像就绪 |
| debug-readable-local-20261126 | 本机开发部署来源 | feat/debug-readable-progress | 长结论随会话滚动；运行步骤保留操作名 | local-dev 同镜像就绪 |
| debug-card-visual-local-20261126 | 本机开发部署来源 | fix/debug-visible-progress | 蓝紫色调试卡；执行时间和回执缺口 | local-dev 同镜像就绪，浏览器通过 |
| debug-evidence-recovery-local-20261126 | 本机开发部署来源 | fix/debug-terminal-snapshots | 自动保存终态快照；核对摘要是否适用 | local-dev 同镜像就绪 |
| debug-session-package-local-20261126 | 本机开发部署来源 | docs/debug-session-handoff | 单入口导出；离线修复复验 | local-dev 与 18011 合成网关通过 |
| local-dev-xlsx-preview | 本机开发部署来源 | dev | 右栏工作簿预览；可切换工作表与下载原件 | 5174 实测两个工作表，38 行和 11 行 |
| local-dev-flash-closeout | 本机开发部署来源 | dev | 5174 从 dev 规范重建；包含可选薄上下文及校验器操作流程 | API、worker 和 Pi 就绪，10 个原置顶及存储卷核对通过 |
| local-llama-request | 本机推理请求适配 | dev | 固定容量提示；为两款本机 Qwen 预设统一请求字段 | 本机 187 项相关检查通过，macOS CI 45099572315 通过 |
| gateway-exclusion-projection | 本机开发部署来源 | dev | 展示业务工具拒绝项；拒绝项不计为正向匹配 | 124 项定向检查、macOS CI 及两仓契约核对通过 |
| continuity-merged | 执行连续性集成 | dev | 指令回执和队列可续接；Goal 与 Mission 按依赖推进并保存结果 | PR235 的 macOS 定向验证已通过 |
| objective-delivery-merged | Goal 与 Mission 整体交付 | dev | 保存整体答复和核验结论；提供整体 Markdown 下载 | PR237 的 macOS 定向验证与 5174 浏览器下载通过 |
| mission-origin-goal-merged | Mission 主会话多轮 Goal | dev | Mission 可将 Goal 放在主会话；在原会话保留逐轮执行、核验和交付 | PR238 的 macOS 定向验证通过 |
| mission-terminal-recovery-merged | Mission 收尾恢复 | dev | 恢复唯一公开正文并记录格式问题；Mission 可复盘已有的 Goal 部分交付 | PR239 的 macOS 定向验证通过 |
| mission-review-runtime-merged | Mission 跨重建复盘 | dev | 检查注册配置和授权一致性；复盘使用兼容的新执行器并保留已保存回执 | PR240 的本机和 macOS 定向验证通过 |
| mission-review-settlement-merged | Mission 复盘与交付状态 | dev | 省略验收条件时保留原条件；保存的交付与复盘错误分别入账 | PR241 的本机和 macOS 定向验证通过 |
| artifact-time-runtime | 产物版本与时间 | dev | 同路径多版本收拢；事件与目录提供真实保存时间 | 定向检查、浏览器与历史文件接口通过；无CI |
| instruction-products-runtime | 指令制品导航 | dev | 指令双入口与编号筛选；执行开始切换并保留手动选择 | 定向检查、类型与浏览器通过；本机ready，无CI |
| product-default-runtime | 制品默认预览 | dev | 切换后展示最新主要制品；回答工具栏复制优先 | 53项制品联动、133项回答组件及浏览器通过；无CI |
| presentation-runtime | 共享呈现修正 | dev | PPT主题与计时校准；执行目的与进度诊断 | 定向检查及内网5.9秒短任务通过；非业务完整性验收 |
| intranet-runtime | 内网执行部署 | dev | 离线部署；内网模型和网关缺省配置 | ready及同镜像通过；32.9秒CSV实测零错误 |
| intranet-app | 深度研究禁用 | dev | 共享输入控件置灰；旧草稿不能开启 | 155项专项及类型通过；本机可见验证通过 |
| tool-invocation-runtime | 确定调用与执行记录来源 | dev | 256默认工具容量与返回动作保真；公开首行目的与结束折叠定位 | 专项检查通过；运行及浏览器状态见验证记录；不冒充新业务验收 |
| process-presentation-runtime | 本地App展示来源 | dev | 首轮Thinking与目的归入对应LLM；受控终态折叠并定位指令 | 127组件及类型通过；真实短任务2.3秒、零工具调用收尾通过 |
| nested-diagnostics | 当前本地后端来源 | dev | 失败子查询原因可读；保留原始结果与请求编号 | 43项诊断专项及类型通过；本地ready与执行器验证通过，无CI |
| reference-first-runtime | 引用优先验证来源 | dev | 历史产物引用与按需读取；自然展开与简明诊断 | 317后端、144UI及Node专项；首轮LLM1.273秒，预览增量专项通过，无CI |
| session-gateway-runtime | 会话网关本地实现来源 | dev | 首指令原子锁定实例；左栏、资源与执行按会话取源 | 本地双实例与CSV5行通过，模型参数错误已恢复；未推送或云端部署 |
| workspace-integration | 已集成源码 | dev | 运行支持与会话阅读状态已合入；产品源固定e8bfb5ae | PR #56及dev必需门禁通过；额外发布检查已取消 |
| workspace-merge | 主要分支合入 | dev | PR #56合入已验收工作空间；合并树等于产品e8bfb5ae | dev必需门禁通过，非发布，不更新cloud/demo |
| workspace-app-source | 已验证App来源 | fix/workspace-reading-type → dev | 会话导航、缓存与阅读状态；置顶恢复和Esc取消编辑修正 | 942App/构建/实页通过，已随PR #56合入dev |
| workspace-outputs | 历史切片 | fix/workspace-reading-type（已并入dev） | 15980389发布成果集合与阅读控制；后续导航及缓存由已验证提交承接 | PR #56整合工作空间增量，不把后续未提交候选功能归给旧提交 |
| pypsa-demand-fix | 历史专业修复来源 | fix/pypsa-inspection-semantics | 区分实际需求与静态默认值，恢复已保存会话；平衡电源解释按通用指南修正 | 历史验证记录保留；后续由工作空间集成承接 |
| native-conversation | 历史无模型基座来源 | feat/work-attempt-binding | 复用账本与Harness完成无模型逐轮执行；完整原文保留，研究笔记按协议摘录 | 原c9e57152及旧PR50保留恢复，不计当前活动交付 |
| shared-workspace | 历史工作台实现来源 | feat/model-decision | 按定稿复用成熟对话、专业Work与拓扑；后续增量由工作空间集成承接 | 原00a8cd85验证范围保留，当前开发见统一会话候选 |
| pack-selection-dev | 已集成按需装配基座 | dev | 按需Pack装配已集成；继续生产存储及无模型前端入口 | PR #46双平台通过，合并树与受检来源一致 |
| work-ledger-dev | 已集成基座里程碑 | dev | Work保存与共享对话入口已集成；后续持续执行由工作空间与统一会话承接 | PR #48双平台通过，合并树与受检来源一致 |
| work-ledger | 已合入基座实现来源 | 共同基座（分支已关闭） | 同一账本承接无模型Work；复用成熟对话组件和定稿布局 | local-dev同源、537项App及真实保存恢复通过；持续执行待接入 |
| pack-selection | 已合入基座实现来源 | 共同基座（分支已关闭） | native/authority按需准备；保留完整Profile授权 | local-dev同源及Pi资源实读通过；持续执行待接入 |
| thread-version-dev | 已集成协议协商基座 | dev | 协议协商与恢复保护已集成；v2及无模型入口待实施 | PR #44双平台通过，合并树与受检来源一致 |
| thread-version | 已合入基座实现来源 | 共同基座（分支已关闭） | 服务与客户端协商v1；升级提示保留会话及草稿 | local-dev同源及浏览器通过；v2、Profile及无模型入口待实施 |
| work-identity-control | 研发控制与三线同步节点 | dev | Work基座验收与后续接入计划对齐；三条研发分支快进同源 | PR #42双平台文档检查通过，运行来源保持055a335f |
| work-identity-dev | 已集成研究归属里程碑 | dev | Work研究身份及开发CI分层已集成；继续Profile/v2与前端最小入口 | PR #41双平台约6分钟通过，合并树与受检来源一致 |
| work-identity | 已合入基座实现来源 | 共同基座（分支已关闭） | 模型无关Work研究保存与恢复；旧历史保留，生产协议及前端待接入 | local-dev同源验证通过；44项身份/研究与1332项后端测试通过 |
| dev-control | 研发控制基线节点 | dev | 三线推进位置与历史里程碑区分；控制规则固化 | PR #39双平台通过；不表示运行或部署更新 |
| shared-foundation-dev | 共同基座执行接缝里程碑 | dev | 共同执行接缝及既有专业基线合入；生产持续执行仍待后续接入 | PR #36双平台通过，合并树与受检来源一致 |
| pi | 已合入研发来源 | 原Pi分支（已关闭） | 原生执行与专业资产已合入dev；统一循环和新工作台仍待实施 | 双平台通过，保留原生执行基础来源 |
| enterprise-dev | 重要研发来源合并 | dev | 原Pi执行基础与专业资产合入；长期Pi分支已关闭 | PR #31双平台通过，合并树与受检来源一致 |
| autonomous-trial | 重要cloud-dev部署 | feat/autonomous-agent | 统一研究、任务执行与结果证据首批试用；cloud-dev运行该版，业务解释仍有缺陷 | 试用已验证，业务未验收 |
| autonomous-demo-first | 历史重要demo发布 | feat/autonomous-agent | 统一研究循环与执行、结果、证据链路上线；注册用例及报告、证据回放通过 | 基本发布检查通过 |
| dialog-demo-baseline | 历史重要demo发布 | feat/autonomous-agent | 基础图缓存、线程池创建与启动预热；新建对话提速，保留上一已验收回退基线 | 历史demo已验收 |

2026-12-12　`docs/application-contract-handoff-20261212` → `dev` 负责[应用契约交接单](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)、职责与恢复入口。基线 `3f62f820`。仅核验提供方文档、契约样例、控制视图与定向 CI。合入后关闭临时分支。未变更实现或部署，接收方自行安排接入。

2026-12-12　C3 `feat/copilot-review` → `dev` 经 PR #662 合入并关闭。`docs/copilot-dock-receipt` → `dev` 以 `62aaf996` 为基线，记录侧栏验证、local-dev 版本及控制图，核对文档门禁。

2026-12-12　C4 设计记录 `docs/copilot-scenes` → `dev`。PR #663 已合入 `6347d5a3`。本次只核对[统一副驾与场景模块](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md#统一副驾与场景模块)和清单，下一步核对任务结果与模型对象映射。部署不变。

2026-12-12　C4 设计经 PR #664 合入 `2e40a882`。feat/copilot-scenes → dev 经 PR #665 合入 `ec54c921` 并关闭。fix/copilot-action-recovery → dev 经 PR #666 合入 `271a135a` 并关闭。docs/copilot-scenes-receipt → dev 核对部署、文档与控制图。

2026-12-12　PR #675 将 `fix/sgai-tab-title` 合入 `ad124f7c` 并关闭（受检 `b6723087`，macOS App 门禁 2m27s 通过），将主工作空间与 `index.html` 页签标题统一为「智能体工作台」（历史兼容入口保留「电网分析 · 智能体工作台」）。PR #674 已将 PR #673 控制同步合入 `2cb35b60`。`docs/sgai-session-handoff-20261212` → `dev` 记录本会话 `/project-state handoff`、`local-dev` 重建（镜像 `05e2a8134709`）、5174 实页验收与控制图。

2026-12-12　PR #673 将 `feat/sgai-three-tier-brand` 合入 `77f810dc` 并关闭（受检 `c1a988dd`，macOS App 全量 196/196 文件门禁 5m30s 通过），同步纳入三段分层品牌头（加粗「智能体工作台」）及 `<页面> · 智能体工作台` 浏览器标题约定。`docs/sgai-three-tier-brand-receipt` → `dev` 记录 `local-dev` 重建（镜像 `998d99a9ab48`）、5174 实页验收与控制图。

2026-12-12　PR #671 将 `feat/sgai-family-spec-v2` 合入 `21ccf6d3` 并关闭（受检 `65ad3131`，macOS App 门禁 5m29s 通过），PR #672 合入 `8f452c3e` 记录重建与控制图。

2026-12-12　PR #669 将 `feat/sgai-ui-copilot-wave-ab` 合入 `c69d3b20` 并关闭（受检 `3bf23d2c`，macOS App 门禁 2m06s 通过），PR #670 合入 `9e89309e` 记录首轮重建与验收。

2026-12-12　PR #667 已合入 `bea9a429`，PR #668 已合入 `454b7ea4`。docs/copilot-handoff → dev 负责 C4 最终交接。核对恢复入口、版本和控制图，合入后关闭临时分支。

2026-12-12　C2 `feat/copilot-host` → `dev` 经 PR #660 合入并关闭。`docs/copilot-host-receipt` → `dev` 基于 `5d791208` 记录组件验收、重建和控制图，核对文档门禁。

2026-12-12　C1 `fix/thread-run-continuity` → `dev` 已通过 PR #658 合入并关闭。`docs/continuity-receipt` → `dev` 以 `4c7b2c52` 为基线，负责核对 local-dev 部署来源、组件使用边界和控制图。下一步核对文档门禁。

2026-12-12　`docs/session-handoff-20261212` → `dev` 负责[已确认的会话交接](RESUME-NEXT-SESSION.md)。基线 `de1c542c`。核对文档、恢复入口与控制图，定向 CI 通过并合入后关闭分支。产品及部署版本不变。

## PR 交付关联

2026-10-13 界面更新：83f2897为最新App候选，结果采用内嵌有界面板，默认一张紧凑表格并保留失败记录；位置标记滚动/靠右显示、悬浮摘要、点击定位、离开一秒淡出。82项相关App及类型通过，实际浏览器确认非模态、工具条不跳位、标记悬浮定位。local-dev后端812a755规范重建，同镜像a26d04e043f2，端口5173/8767不变；App后续两项样式修正已热更新。指定Thread thr_98b1c23a7ce472de5dc1 OPF64.108秒终态，复用旧结果、无求解器调用；研究步骤只发开始未发完成，前端显示“未记录完成”，未伪造时长。cloud-dev仍24d9a32。下一优先级为节点耗时分析优化，三任务整体科学结论尚未验收。

| 编号 | 工作包 | 来源 | 目标 | 状态 | 交付范围 |
| --- | --- | --- | --- | --- | --- |
| 867 | 按需研究、重试和正文交付 | feat/research-recovery-and-discovery | dev | MERGED | `1ea864bfa` 与网关实现 `272dfa7` 完成[合成回归](../reviews/2026-12-27-research-recovery.md)。复杂研究耗时与重复取数仍待内网复验。 |
| 866 | 默认轻量对话 | feat/lightweight-conversation | dev | MERGED | `00c33956a` 移除手动“仅回答”选项，按需启用工具与研究，见[入口验证](../reviews/2026-12-27-conversation-entry.md)。 |
| 865 | 智能体与网关 P0 | feat/p0-work-intent-guards | dev | MERGED | `624e1759f` 核对网关来源、状态与交付证据，见[两仓验证](../reviews/2026-12-27-p0-verification.md)。 |
| 864 | 振荡离线演示交接 | docs/oscillation-handoff-1226 | dev | MERGED | `5126a8e74` 记录演示进度与异地省网验证计划。 |
| 863 | 多客户端会话交接 | docs/agent-handoff-20261226 | dev | MERGED | `f9e4fd32d` 统一仓库指引和[交接入口](INDEX.md)。 |
| 862 | 地理导航与振荡演示 | docs/geography-control-861 | dev | MERGED | `b678587ba` 分开演示入口并登记地理底图交付。 |
| 861 | 电网地理底图 P0-G | feat/grid-geography-p0g | dev | MERGED | `4936239b0` [全国分块与八区域导航](../superpowers/specs/2026-12-25-grid-geography.md)离线工具通过 12 项测试及双层裁剪校验。跨区域业务模型与产品入口待 P1。 |
| 858 | 电网振荡传播推演 P0 离线基准（Lean 4 + TLA+ + 线性化摇摆求解 + 静态站名布局 + UTF-8 HTML/ZIP 打包回读） | feat/grid-oscillation-p0-offline-1224 | dev | MERGED | `63a8f01c1` 按 [设计](../superpowers/specs/2026-12-24-grid-oscillation-report.md) 落地 P0 离线基准（Kernel 零改动，零省份/样本硬编码）：新增 Lean 4 `OscillationPolicy.lean` + `oscillation_policy_check.py`（14 定理/0 公理/14 故障变异拒绝/569 决策，接入 `Makefile` `check-harness-lean` 达 10 项 Lean 门禁）与 TLA+ `OscillationDelivery.tla`（`OD1`–`OD6` 6/6 反例与 Python 策略回放接入 `check.py`，全部 8 个 TLA+ 模型 + `WorkTrace` 零错通过）；新增 `tools/grid_oscillation/`（`model_bundle.py` / `swing_solver.py` / `static_layout.py` / `delivery_packager.py`）实现并列双回与独立邻站区分、显式源消歧、RK4 线性化摇摆方程与半步收敛/衰减核查、非连通站禁补零（`unknown_uncomputed`）、固定视角时间无关站名布局与零外联独立 HTML + UTF-8 ZIP 打包回读；脱敏合成单测与 `test_image_layer_order.py` 13/13 通过，Chrome 1380×850 离线独立 HTML 实测 201 帧布局改变 0 次、0 报错；部署版本未变。 |
| 857 | local-dev 离线全角色重建 b56b4cd19 控制台账 | docs/local-dev-b56b4cd19-control-1224 | dev | MERGED | `585b772c7` 记录 `local-dev` 全角色重建至 `b56b4cd19`（共享后端 `d8155007e68d`、`general-pi` `5862238f3f36`，8/8 健康）并同步总览图。 |
| 856 | dev 基准 407126bbc 与全 9 项 Lean 门禁及离线回放控制台账 | docs/offline-gates-replay-control-1224 | dev | MERGED | `b56b4cd19` 同步 PR #855 控制台账与总览，并作为 `local-dev` 离线全角色重建精确来源（后端 `d8155007e68d`、执行器 `5862238f3f36`，8/8 健康）。 |
| 855 | 接入全 9 项 Lean 门禁、修复 3 项测试回归并落地通用离线量测回放评测框架 | feat/offline-gates-and-replay-harness-1224 | dev | MERGED | `407126bbc` 将 `national_features_check.py` 与 `requirement_delivery_check.py` 接入 `Makefile` `check-harness-lean`（9/9 Lean 门禁通过，累计 201 定理 / 200 变异拒绝）；修复 3 项遗留测试基线回归（`investigation-skills.test.mjs` 纳入 `capstone-artifacts`、`general-sdk-graph-errors.test.mjs` 对齐多槽位产物清单文案、`test_native_owned_execution.py` 断言 `authority_inactive` 终态契约，Node 699/699 全绿）；新增通用只读离线量测回放适配器与盲测评测器 `tools/offline_replay/`（`measurement_adapter.py` / `evaluator.py`，严格复用 `measurement_source_error` 与 `RequirementDelivery` 策略、绝不补零且零样本硬编码），合成单测与可选 Sample 02 快照冒烟（5,328 点 / 62 已核实序列 / 65 任务，含 `not_available_yet` 任务 `1414494fbebb44759185f34a4358170e` 恢复 96 点）19/19 全绿、`test_image_layer_order.py` 8/8 通过；Kernel 零改动，部署版本未变。 |
| 854 | dev 基准 7920d760a 与 6 组历史候选回归控制台账 | docs/historical-regressions-control-1224 | dev | MERGED | `a22baa366` 同步 PR #853 与 11 组历史候选 6 项离线回归台账与总览。 |
| 853 | 根治 `d55705` 恢复检查风暴并补齐 6 组历史候选形式化回归 | feat/historical-candidate-regressions-1224 | dev | MERGED | `7920d760a` 根治 `d55705`（23,880 次 `attempt_native_delivery_checked` 轮询风暴）：`native_owner_recovery.py` 将永久性 `native_result_retention_expired` 立即置为 `ineligible`，`thread_service.py` 增设 `MAX_NATIVE_DELIVERY_RECOVERY_CHECKS = 30` 上限门禁并经 Lean 策略 `admit_recovery_poll` 收口；扩展 `RequirementDelivery.lean` 至 17 定理 / 16 变异拒绝 / 154 判定，新增 `test_historical_candidate_regressions.py` 全覆盖 `d55705` / `245ae0` / `d22671` / `e7b549` / `dbebe5` / `c84109` 全部 6 项离线缺口；pytest 49 passed（0 failed）、Lean 17/17、TLA+ 6/6 回放全绿；Kernel 零改动，部署版本未变。 |
| 852 | dev 基准 48d819b53 与 Sample 02 离线形式化控制台账 | docs/sample02-formal-control-1224 | dev | MERGED | `558ea9876` 同步 PR #851 与 Sample 02 轨迹审计、11 组历史候选摸底矩阵台账与总览。 |
| 851 | Sample 02 多区域需求交付 Lean/TLA+ 形式化门禁与 `object_id` 源编号拦截 | feat/sample02-requirement-delivery-formal-1224 | dev | MERGED | `48d819b53` 新增 Lean 4 `RequirementDelivery.lean`（12 定理/11 变异/126 判定）与 TLA+ `RequirementDelivery.tla`（RD1–RD6，30 状态与 6/6 反例回放，接入 `check.py`），在 `data_gateway_mcp.py` / `data_gateway_relay.py` / `general-data-gateway.mjs` 落地 `object_id_is_not_measurement_source` 拦截，并生成 `requirement_delivery_policy.py` 注册入镜像与指纹；全套 7 个 TLA+ 模型 + `WorkTrace` 零错通过，pytest 160/160、Node 21/21 全绿；Kernel 零改动；离线完成 Sample 02 轨迹审计（`runs/dky3-offline/02/FORMAL-AUDIT.md`）与 11 组历史候选库摸底矩阵（`runs/dky3-offline-history/TRIAGE-MATRIX.md`）。内网未连通，部署版本未变。 |
| 850 | dev 基准 3f95aec16 与 dky3-dev/canary 控制台账 | docs/dky3-rollout-3f95aec16-1224 | dev | MERGED | `dedfa293a` 同步 PR #849 与 `dky3-dev`/`dky3-canary` `3f95aec16` 升级控制台账与总览。 |
| 849 | 国调总线预计算特征服务形式化接入与 SGAI 算例联动 | feat/national-precomputed-features-1224 | dev | MERGED | `3f95aec16` 新增 Lean 4 `NationalFeaturesPolicy.lean`（12 定理/12 变异/218 决策）与 TLA+ `NationalFeatures.tla`（NF1–NF6，182 状态与 6 故障回放，接入 `check.py`），落地阶段 1–3 数据网关日/月预计算特征机械门禁、空窗保护、批次熔断、动态按月显隐、会话隔离及 SGAI 算例 `injection_verified`/`thermal_rating_verified` 质量标签与精确时刻匹配；Kernel 零改动；pytest 257+85、Node 103+42、Vitest 57/57 全绿；`local-dev`（`47e3c7ede`）及 `dky3-dev`/`dky3-canary`（`3f95aec16`）部署验收通过。[设计](../superpowers/specs/2026-12-24-national-precomputed-features-design.md) |
| 848 | dev 基准 767101fea 与 dky3-dev/canary 控制台账 | docs/dky3-rollout-control-1224 | dev | MERGED | `a20143e22` 同步 PR #847 与 `dky3-dev`/`dky3-canary` `767101fea` 升级控制台账与总览。 |
| 847 | 恢复 host-runtime-v1.json 专业求解器可选启动契约 | fix/host-runtime-optional-professional-families | dev | MERGED | `767101fea` 恢复 `required_families: ["native"]`、`optional_families: ["pandapower", "pypsa"]`（保留 `CAPSTONE_GRID_MODEL_LIBRARY_DIR=/opt/capstone-sgai-models`），修复 `test_workbench_native_conversation_does_not_wait_for_professional_authorities`（77 passed）并解除内网纯 native 泳道阻断；`dky3-dev` 与 `dky3-canary` 已同源部署验证通过。 |
| 846 | dev 基准 ae5b8ee91 与 S01 R9 控制台账 | docs/s01-r9-control-1224 | dev | MERGED | `f43addd9b` 同步 PR #845 与 S01 Round 9 8/8 TLC 验证控制台账与总览。 |
| 845 | S01 全链形式化修复路由、静默发现工具加载门控与指纹规范化 | fix/s01-full-chain-closure | dev | MERGED | `ae5b8ee91` 在 `Reader.lean` 新增 `RepairRoute`（3 定理）与 `allowOpenToolLoader`（3 定理），总计 72 发布定理/75 守卫变异拦截；静默发现 `published` 门控与收紧 `agent_tool_load`、原始输入优先排序与 `./tmp/` 解压引导、`_presentation_admitted` 拦截伪造 `TOOL(...)`、规范化 `agent_resource_read`/`bash` 整数指纹、`tool-result-context.mjs` 首尾预览及 `trace_check.py` 600s TLC 超时；pytest 509/509、Node 173/173 及 S01 Round 9 双轨 8/8 轮次完成与 8/8 TLC `rc=0` 通过；Kernel 零改动。 |
| 844 | 同步 #843 振荡汇报设计合入记录和总览 | docs/grid-oscillation-report-control | dev | MERGED | `d3f3aa1d9` 同步 `VERSION-CONTROL.md`、`PROJECT-OVERVIEW.html`、`RESUME-NEXT-SESSION.md` 与 `JOURNAL.md`。 |
| 843 | 电网振荡传播推演设计 | docs/grid-oscillation-report | dev | MERGED | `3988f5013` [设计与离线验收条件](../superpowers/specs/2026-12-24-grid-oscillation-report.md)已登记，文档 CI 通过。产品待排期，部署不变。 |
| 842 | dev 基准 b789f3a4a 与 S01 控制台账 | docs/s01-control-sync-1224 | dev | MERGED | `0b02b8155` 同步 PR #840–#841 台账、总览与 S02/11 组历史库离线验包记录。 |
| 841 | S01 形式化材料绑定、修复/变更 Schema 门控与多主交付修复 | fix/s01-formal-work-fixes | dev | MERGED | `b789f3a4a` 在 `Reader.lean` 新增 10 条定理（`MaterialBindMode`/`allowWorkDeliver`/`allowWorkChanges`，合计 66 定理/69 变异拦截）、多槽位 `.capstone-products.json` 主卡契约、非表格 `agent_series_analyze` 门控与 TLC `-Xmx2g`/汇总行修复；S01 Track A 双主 JSON 交付卡与 TLC 通过；Kernel 零改动。 |
| 840 | 多节点 SGAI 预置清理与 IEEE 级真实算例交接 | fix/sgai-multibus-presets-1224 | dev | MERGED | `af06add11` 清理 6 个 2 节点实验算例仅保留多节点 `SGAI-AH4`，发布数据网关 IEEE 级真实算例需求交接单。 |
| 838 | 状态机默认准入、提交前展示门禁与智能确定性摘要 | fix/formal-entry-and-delivery-gate | dev | MERGED | `2c1678b69` 在 `Reader.lean` 新增 `resolveEntryMode`（12 项/5 定理）与 `commitGate`（32 项/3 定理），`thread_input.py` 默认省略 `work_mode` 进入 `aligned` 状态机主链，`native_work.py`/`native-work.mjs` 在提交前强制校验同源展示门禁（零 `capability_agent.application` 依赖）并保留 G-1 脱敏反例回归，新增 `extract_core_summary` 零二次 LLM 智能确定性核心摘要与前端智能折叠阈值；Lean 7/7（56 定理/59 变异）、pytest 714/714、Node 97/97、Vitest 227/227 及 `local-dev` G-1/G-2/`SGAI-L02`–`L06` 实机通过；Kernel 零改动。 |
| 837 | dev 基准 fe7e1fbea 与按需网关控制台账 | docs/on-demand-gateway-control-1224 | dev | MERGED | `654458117` 同步 `VERSION-CONTROL.md`、`PROJECT-OVERVIEW.html`、`RESUME-NEXT-SESSION.md` 与 `JOURNAL.md`。 |
| 836 | 缺省网关配置项、会话延迟绑定、按需先验与统一色标 | feat/on-demand-gateway-binding | dev | MERGED | `fe7e1fbea` 将缺省网关改为可清空/可删除配置项（修复已删种子重启复活与空名称表单校验）、实现会话延迟绑定（G1）与任务级按需静默发现/`prior_loaded` 门控（G2）、落地选项 A 左栏全部会话默认视图与绿/橙/紫 7px 统一网关色标；后端 pytest 56+253+485、Node 71/71、前端 Vitest 102/102、Lean 7/7 及 `local-dev` 实机通过；Kernel 零改动。 |
| 835 | dev 基准 203272deb 与实战校准控制台账 | docs/field-calibration-control-1224 | dev | MERGED | `8b2bac26e` 同步 `VERSION-CONTROL.md`、`PROJECT-OVERVIEW.html`、`RESUME-NEXT-SESSION.md` 与 `JOURNAL.md`。 |
| 834 | 实战验证校准（SGAI 静默发现与 S1 多槽位双主交付 PD7–PD8） | feat/stage2-state-machine-calibration-1224 | dev | MERGED | `203272deb` 修复 `RuntimeHost` 漏传 `CAPSTONE_GRID_MODEL_LIBRARY_DIR`、实现无模型 `silent_discovery` 静默按需发现电网算例、扩展 `ProductDelivery.lean`（10 定理/10 变异/106 判定）与 TLC 9/9 回放（PD7–PD8）、支持显式 `deliverable_slot` 多主产物默认展示；pytest 135/135、Vitest 68/68、S1–S7 全矩阵 0 违规；Kernel 零改动。[报告](../reviews/2026-12-24-stage1-to-stage3-field-calibration.md) |
| 833 | dev 新基准 4d9ee8d2c 与 PR #825–#832 控制台账 | docs/product-delivery-formal-closure-control-1224 | dev | MERGED | `9739303b0` 同步 `VERSION-CONTROL.md`、`PROJECT-OVERVIEW.html`、`RESUME-NEXT-SESSION.md` 与 `JOURNAL.md`。 |
| 832 | 制品交付状态机形式化验证闭环（PD1–PD7） | feat/product-delivery-formal-closure-1223 | dev | MERGED | `4d9ee8d2c` 新增 `ProductDelivery.lean`（7 定理/7 变异/84 判定）、`ProductDelivery.tla`（358 状态/7 真实运行入口反例回放）、白名单草稿隔离、唯一 `primary` 收敛、4 元组幂等密封、跨轮版本链与 PD6 答案-主表门禁；Lean 7/7、TLC 6/6、Vitest 129/129、16 站 `station-ranking-v1` 7 轮 0 违规且 16/16 精确对齐真值；Kernel 零改动。[设计](../superpowers/specs/2026-12-23-product-delivery-formal-closure-design.md) |
| 831 | 三区稳定版文件交付台账同步 | docs/stable-delivery-1223 | dev | MERGED | `b2459ae4d` 同步 `dky3-stable` `e812f6d2f` 部署与 PR #830 回流记录。 |
| 830 | XML 编码预览与异常正文保留主产物回执 | fix/xml-resource-preview-1223 | dev | MERGED | `802f1cc7c` 支持中文 XML 声明编码预览，并在答复封装异常时保留本轮已持久化主文件回执。 |
| 829 | SGAI 7 预置算例与状态机双引擎统一执行 | feat/sgai-presets-unified-execution | dev | MERGED | `fb56cd953` 集成 7 个 pandapower 可算 SGAI 预置算例、新增 `PypsaDomainToolService`、统一状态机两态上下文隔离执行与输入区「电网算例」选择器。 |
| 828 | 新建会话左栏保留与 v2 请求头修复 | fix/new-session-sidebar-and-v2-header-1223 | dev | MERGED | `6fccc94d7` 保持新建无模型会话显示于左栏并为 `grid-sources` 附带协议 v2 请求头。 |
| 827 | r39 网关目录兼容适配 | fix/r39-catalog-compat-1223 | dev | MERGED | `a5134c3b6` 兼容 r39 整数型 `series_version`/`model_scope` 与模型库拓扑结构。 |
| 826 | 新会话网关已连时开放电网图分页 | fix/new-session-grid-tab-1223 | dev | MERGED | `4a358f3d1` 网关已连接时在新会话展示电网图分页（后续在 #829 收敛为统一预置算例入口）。 |
| 825 | local-dev 14e419aed 与 #824 控制台账 | docs/local-dev-14e419aed-control-1223 | dev | MERGED | `ae01e2d24` 同步 `local-dev` `14e419aed` 与 PR #824 控制台账。 |
| 824 | progressive 网关零误触发对齐与保留 server_info | fix/progressive-gateway-align-noop-1222 | dev | MERGED | `14e419aed` 修复 progressive 目录不含 `server_info` 导致的周期重复重载并保留 `server_version`（151 pytest 与 Linux 门禁通过）。 |
| 823 | local-dev 与网关自动对齐台账收口 | docs/local-dev-gateway-align-control-1222 | dev | MERGED | `4f8f3e8da` 同步 PR #821–#822 台账并实证主仓库 HEAD 前移后 `local-dev` 零版本漂移。 |
| 822 | 已连接网关版本与契约自动对齐 | fix/gateway-auto-align-1222 | dev | MERGED | `cab18ca81` 周期健康检查检测 `source_sha256`/`server_info`/`progressive` 漂移自动重载契约并广播 `capstone-gateway-changed`（245 pytest、40 Vitest、`tsc` 与 Linux 门禁通过）。 |
| 821 | local-dev 锁定 App 工作树与旧 Vite 替换 | fix/local-dev-pinned-app-1222 | dev | MERGED | `cd90d972c` 重建时使用分离工作树 `.capstone-agent/local-dev-app` 并自动替换旧 Vite，消除后续文档提交导致 `版本不一致`（`test_local_rebuild.sh` 与 Linux 门禁通过）。 |
| 820 | 真实电网算例控制台账与全景图对齐 | docs/national-grid-cases-control-1222 | dev | MERGED | `2d1f0f334` 同步 PR #819 台账、总览图、日志与统一工作清单。 |
| 819 | 数据网关真实电网算例 P0 与 r39 适配 | feat/national-grid-cases-p0-1222 | dev | MERGED | `18d074f45` Lean 9 定理 / 2,560 判定、GridCase.tla GC1–GC6、299+34+27 pytest、115 Vitest 与 Linux 门禁通过；Kernel 零改动。[P0 设计](../superpowers/specs/2026-12-22-national-grid-cases-design.md) |
| 818 | 会话交接记录 | docs/handoff-1222 | dev | MERGED | `01ec735e8` 审阅后交接与本地验证记录。 |
| 817 | 开发收口与控制图对齐 | docs/dev-alignment-1222 | dev | MERGED | `f3cddd2ac` 分支收口与部署来源图更新。 |
| 816 | 开发环境源码回流 | chore/align-dev-1222 | dev | MERGED | `332b52559` [定向验证](../reviews/2026-12-22-dev-alignment.md) |
| 815 | 精简开发检查 | chore/lean-dev-ci-1222 | dev | MERGED | `e43effb1e` Linux 轻量检查通过。 |
| 814 | 管理员进入个人空间 | feat/admin-personal-workspace-1222 | dev | MERGED | `aa74c1c6a` 权限及界面测试通过。 |
| 813 | 显示源码版本 | fix/deployed-revision-1222 | dev | MERGED | `c142d0770` 开发版使用九位提交号。 |
| 812 | 生命周期测试 | fix/work-lifecycle-typing-1222 | dev | MERGED | `03c175c88`。静态检查与 477 项内核测试通过。 |
| 811 | 推理执行链 | research/reasoning-execution-1221 | dev | MERGED | `aab19b7de`。状态、会话与验收。测试类型问题经 #812 修正。 |
| 794 | 开发环境源码比对 | fix/product-source-badge | dev | MERGED | `de180f7e9`。源码指纹和部署提交分离。打包、前端及远端聚焦检查通过。 |
| 793 | 状态约束动作与交付 | fix/work-decision-closure | dev | MERGED | `c2c0a6f76`。无依据交付保留限制。首轮远端检查超时，重试通过。 |
| 790 | 工作区访问限制与诊断分离 | fix/work-native-observations | dev | MERGED | `a306731b0`，原生执行器保留原始回执和诊断额度。九项视图检查、37 项诊断检查与执行器聚焦检查通过。远端重试通过。 |
| 789 | 复用回执和异常优先级 | fix/work-reused-decisions | dev | MERGED | `580a5570e`，已验证重复命名、真实后继、新失败及不同授权接手。远端通过。 |
| 788 | 按工作进展控制纠错与受限交付 | fix/work-repair-progress | dev | MERGED | `90a616fd7`，拒绝、改选、独立回执、交付前改令和可用原件均有回环验证。远端通过。 |
| 787 | 补救路径可执行性与在途保护 | fix/work-decision-readiness | dev | MERGED | `9e27aeeff`，通过 17 种顺序和暂停对照。内核、运行器、原生执行器及远端聚焦验证通过。 |
| 786 | 更正与交接中的未决操作核对 | feat/work-recovery-guard | dev | MERGED | `417ad606b`，核对发送资格、未决工具和迟到回执，通过内核、正式执行器与重放检查。 |
| 785 | 局部推理期间的独立执行 | feat/work-independent-progress | dev | MERGED | `0d73b43c3`，真实 SDK 和同步屏障验证已选依赖链与条件补救。改令、凭据变化、预算和权限均受控。 |
| 784 | 主模型发送前确认 | feat/work-dispatch-fence | dev | MERGED | `3c70ff66a`，发送前由宿主核对工作修订、租约、视图摘要和排队身份。两种写入失败时本机模型端零访问。 |
| 783 | 局部决策与条件等待 | feat/work-wake-control | dev | MERGED | `cee5e3204`，四回执 24 种顺序、冷恢复、重复发送及正式 SDK 等待交错通过。未切默认。 |
| 782 | 判断依据适用范围 | feat/work-source-support | dev | MERGED | `ea0cb3605`，已通过局部回读、受限原件和混合判断回归。单题时延不作调度验收依据。 |
| 781 | 按会话保留显式关闭协作对齐的选择 | feat/work-alignment-preference | dev | MERGED | `491cd9eff`，区分关闭和未设置，能力撤去时保留选择，现有默认不变。 |
| 780 | 正式交付前核验带编号的判断 | fix/work-typed-findings | dev | MERGED | `471446f84`，同一失败声明重放保留全部引用，修正提示与活动记录隔离被拒草稿。 |
| 779 | 同一决策内核对返回集合 | feat/work-verified-sets | dev | MERGED | `e5f97bdf4`，按签发范围核对集合、重数与顺序。保留原件和快照限制。合成对照完成，默认未变。 |
| 778 | 区分已读取和本轮可见的材料 | fix/work-review-delivery | dev | MERGED | `ee51df913`，保留点选原件与未展示清单，五条轨迹重放。安徽分母候选进入最终判断，实模复测另记。 |
| 777 | 按选择接续同源异名状态查询 | feat/work-issued-jobs | dev | MERGED | `3ebcf5354`，宿主核验已签发状态、终态和最新请求，严格解析一次交付。真实模型和合成来源验证等待与预览，G12 业务对照未通过。 |
| 776 | 把授权能力用途与适用条件纳入决策视图 | feat/work-capability-view | dev | MERGED | `5b9b65897`，模型根据发布目录自行选路。权限、原件和证据资格保持独立。 |
| 775 | 隔离执行器独立核验交接 | fix/work-handoff-runtime | dev | MERGED | `db5853eb7`，原冻结记录在独立运行环境可核验。增加无数据库模块的测试。 |
| 774 | 跨会话交接核验与首份读取进展 | feat/work-resume-grants | dev | MERGED | `5f95e1068`，G10 原题失准、单日超限。前版实测接续跨日。本版隔离执行器导入失败。 |
| 773 | 把正式交付和判断放在一次决策中 | feat/work-decisions | dev | MERGED | `b36fcc1c3`，选择和依据按成功回执绑定，改令优先。真实模型在合成来源上一次决策读取四页。 |
| 772 | 交付问题、关联原件与同轮判断 | feat/work-coverage | dev | MERGED | `f9c3b88c9`，问题按新材料重新打开，最终回答可同轮补记依据。前版真实改令与跨会话通过，日期确认后仍超预算。 |
| 771 | 关联读取合并唤醒与确认接续 | feat/work-objectives | dev | MERGED | `51a09f602`，同目标和同一原件的读取等待收齐，独立冲突可先处理。重开存储只取回获准的旧判断。 |
| 770 | 核对重大分歧的用户选择 | feat/alignment-choice | dev | MERGED | `cf46750cf`，旧版只读，不设倒计时。SDK、HTTP、数据库与主会话回放通过。默认仍待业务验收。 |
| 769 | 从原件生成读取位置和可选执行请求 | feat/work-affordances | dev | MERGED | `7ba217d37`，内核、执行器和已签发原件回环通过。需要实模核对执行选择和原题收敛。 |
| 768 | 主会话保留关键进展 | feat/reader-progress | dev | MERGED | `f61fc4d6e`，主会话、断线重放、逐页历史与回放截图通过。真实任务仍有无效查看。 |
| 767 | 核准后发布关键进展 | feat/work-updates | dev | MERGED | `ee99e2b95`，同次决策与会话回环通过。安徽原题尚未收敛。 |
| 766 | 按原件判断重复检查 | feat/work-convergence | dev | MERGED | `ad3ee9fd7`，改令后回读、复核与换字段通过。 |
| 765 | 核验后交接原请求 | feat/work-bindings | dev | MERGED | `a0087372b`，预览、已选读取和需审批三种模拟场景均按条件停止。 |
| 764 | 同轮交接判断与依据 | feat/work-decisions | dev | MERGED | `12b445054`，缺少模型说明时也能恢复选择，正式网关试验单独记录。 |
| 763 | 改令后重核独立成果 | feat/work-correction | dev | MERGED | `b36c55889`，撤权、原件变化和迟到结果测试通过。 |
| 762 | 以新材料和执行限制生成决策视图 | feat/work-review | dev | MERGED | `24b766e7a`，实模回环通过，正式网关对照另行记录。 |
| 761 | 业务判断依据与按回执接续 | feat/work-actions | dev | MERGED | `4a9c3a3db`，实模与模拟源验证了分页和纠错。 |
| 760 | 嵌套观察和工作材料接续 | feat/work-continuity | dev | MERGED | `a6355070f`，实测在回读时超限。 |
| 759 | 决策读取目录与观察索引 | feat/work-validation | dev | MERGED | `6c23f130a`，回环验证通过，复测业务链路。 |
| 758 | 原生自主执行接入 | feat/work-harness | dev | MERGED | `ba8519921`，回环通过，进入端到端对照。 |
| 757 | 工作状态内核 | feat/autonomous-work | dev | MERGED | `4738cabcd`，远端复跑通过。 |
| 756 | 认知对象与决策视图 | experiment/cognitive-state | dev | MERGED | `8dd4609ae`，隔离验证。 |
| 755 | 状态驱动唤醒 | experiment/state-wake | dev | MERGED | `909293234`，隔离验证。 |
| 754 | 协作对齐回放 | experiment/alignment-dialogue | dev | MERGED | `6e7d395af`，离线原型。 |
| 753 | 自然语言委托 | experiment/intent-loop | dev | MERGED | `19c3133ac`，隔离验证。 |
| 752 | 注册电网实验 | experiment/grid-loop | dev | MERGED | `1fcc2ac04`，隔离验证。 |
| 751 | 跨修订自主循环 | experiment/long-work | dev | MERGED | `f8aa03008`，26 项本地测试通过，已有远端类型错误。 |
| 750 | 独立工作状态与四组对照 | experiment/state-loop | dev | MERGED | `bdeb2db8e`，原型通过本地测试。远端已有类型错误仍失败。 |
| 749 | 只读链回放 | test/decision-replay | dev | MERGED | `6dfaf6cf9`，仅测试和研究，远端验证失败。 |
| 748 | 自主执行调研与提案 | docs/decision-execution | dev | MERGED | `296e75d8a`，未改运行时。 |
| 747 | 撤回上下文试验 | revert/agent-turns | dev | MERGED | `254278dc6`，非文档树一致，远端类型检查仍失败。 |
| 746 | 记录主会话复测 | docs/turns-validation | dev | MERGED | `6c7dbe7d3`，未达到目标。 |
| 745 | 保留探索期上下文 | fix/preserve-discovery | dev | MERGED | `5a9daef59`，Node 129 项通过。 |
| 744 | 保留原件路径与未决声明 | fix/receipt-paths | dev | MERGED | `a84dc3cfd`，Node 129 项通过。 |
| 743 | 自适应主会话启用投影 | fix/adaptive-projection | dev | MERGED | `ee4b5af88`，Node 128 项通过。 |
| 742 | 历史摘录与指标索引 | fix/turn-history | dev | MERGED | `a0d558023`，Node 128 项通过。远端 143 个类型错误。 |
| 741 | 缩减主链工具回执 | perf/agent-turns | dev | MERGED | `08c9caf49`，定向 Python 103 项通过。远端 143 个类型错误。 |
| 740 | 网关交接 | docs/session-handoff-1218 | dev | MERGED | `6c9ad31e2`。 |
| 739 | 自主回归 | docs/atlas-regression | dev | MERGED | `fffc9742e`。 |
| 738 | 引用预检与预览 | fix/gateway-reference-preflight | dev | MERGED | `4baef85a9`，Node 127 项通过。 |
| 737 | 组合回执缺口与口径 | fix/gateway-decision-context | dev | MERGED | `066590645`，Node 126 项通过。远端类型检查在未改动的 Python 文件中失败。 |
| 736 | 业务声明与分区复用 | fix/atlas-observations | dev | MERGED | `fecc81939`，Node 110 项、Python 100 项通过。 |
| 733 | 预览重数组折叠与组合参数纠错 | perf/preview-compact-and-compose-validation | dev | MERGED | 合入 `8f92fde33`，Node 91/91、Pytest 179/32 跳过、`test_ci_scope.py` 152 全通；按方案 2 解除 GitHub `dev` 阻塞检查后合入。 |
| 732 | 169ab34a9 部署回执与控制收尾 | docs/record-169ab34a9-rollout-20261217 | dev | MERGED | 合入 `3ca96881e`，macOS `docs` 39 秒通过。 |
| 731 | 轻量 CI 门禁跳过冗余 setup/install-pi/doctor | perf/slim-verify-setup-exclusions-20261217 | dev | MERGED | 合入 `58e6b9317`，本地治理测试 222 通过 / 1 跳过，macOS `governance` 34 秒通过。 |
| 730 | 网关执行链中立调优 | perf/gateway-execution-tuning-20261217 | dev | MERGED | 合入 `169ab34a95a9adaa8cdd80e8a4e7e34ed45329e4`，Node 89/89、Pytest 263/32 跳过、macOS `thin-context` 6m24s 通过。 |
| 729 | 状态收割与旧日志归档（2026-12） | docs/harvest-20261217 | dev | MERGED | 合入 `7ef614bda`，归档 7 份历史文件与 `2026-08..2026-10` 日志，macOS `docs` 52 秒通过。 |
| 728 | PR #727 后状态与控制图对齐 | docs/align-status-post-pr727-20261217 | dev | MERGED | 合入 `d25da703b`，macOS `docs` 51 秒通过。 |
| 727 | 内网增量构建器与轻量 CI 瘦身 | feat/fast-intranet-build-and-ci-slim | dev | MERGED | 受检 c2aef6d46，合入 a7c449a45，macOS intranet-deploy 1 分 49 秒通过；192.168.72.66 端到端增量构建 125.33 秒实测通过。 |
| 726 | 提供方流中断部署回执 | docs/model-stream-abort-rollout-20261217 | dev | MERGED | 合入 ef6b17d4f，记录 PR #725 本机与 dky3-dev 部署冒烟回执。 |
| 725 | 提供方流中断自动重试与失败诊断 | fix/model-stream-abort-recovery-20261217 | dev | MERGED | 受检 2f0546254，合入 5511bff40b6dccc1d9ca24a553a678e26aa7a77f，macOS failure-delivery 4 分 39 秒通过。 |
| 724 | E1 按需历史内网部署记录 | docs/lazy-history-intranet-rollout | dev | MERGED | 合入 c90a898cb，记录 77becf9d2 本机与 dky3 三泳道上线回执。 |
| 723 | E1 按需历史验证记录 | docs/lazy-history-delivery | dev | MERGED | 合入 981f28d3，记录按需历史与本机实页验证。 |
| 722 | E1 翻页与明细 | fix/read-past-attachment-pages | dev | MERGED | 受检 29b5f49d0，合入 77becf9d2，macOS 3 分 40 秒通过。 |
| 721 | E1 按需历史 | fix/lazy-conversation-history | dev | MERGED | 受检 287f262b6，合入 98767aa88，macOS 3 分 44 秒通过。 |
| 720 | E1 渐进历史交付记录 | docs/progressive-history-delivery | dev | MERGED | 合入 92c51d458，文档门禁通过。 |
| 719 | E1 渐进历史与主动定位 | fix/progressive-history-reading | dev | MERGED | 受检 10a81cf57，合入 5b4938603，macOS 1 分 51 秒通过。 |
| 718 | E1 完整历史交付记录 | docs/full-history-delivery | dev | MERGED | 合入 027d0bd67，macOS 文档门禁通过。 |
| 717 | E1 完整历史打开 | fix/full-conversation-history | dev | MERGED | 受检 b5ffa28eb，合入 05c356765，macOS 3 分 56 秒通过。 |
| 715 | E1 会话打开第二轮 | fix/thread-open-round2 | dev | MERGED | 受检 4a584d7f4，合入 48bf52344，macOS 4 分 29 秒通过。 |
| 689 | E1 会话打开 | fix/thread-open | dev | MERGED | 受检 59f9b4c7，合入 b32738c2，macOS 2m50s 通过。 |
| 687 | E3 | test/evolution-e3 | dev | MERGED | 受检 b5e70545，合入 da2d86e1，macOS 1m21s 通过。 |
| 686 | K3 | test/evolution-k3 | dev | MERGED | 受检 06985ee8，合入 c3caa99f，macOS 3m10s 通过。 |
| 684 | V2 | feat/evolution-v2 | dev | MERGED | 受检 2d787387，合入 bda6b002，macOS 2m38s 通过。 |
| 683 | E2 | fix/evolution-e2 | dev | MERGED | 受检 1790b42d，合入 3bb3b0dd，macOS 4m13s 通过。 |
| 682 | K2 | feat/evolution-k2 | dev | MERGED | 受检 857194dd，合入 5fa52d3f，macOS 6m50s 通过。 |
| 685 | 基础验收 | docs/evolution-foundation | dev | MERGED | 合入 ab437f88，macOS 46s 通过。 |
| 681 | E1、K1 | fix/evolution-e1 | dev | MERGED | 受检 79f05909，含 feat/evolution-k1，合入 772e0c65，macOS 4m41s 通过。 |
| 680 | V1 | fix/evolution-v1 | dev | MERGED | 受检 4093e516，合入 edc256f0，macOS 5m48s 通过。 |
| 679 | 副驾验收 | docs/copilot-visibility-receipt | dev | MERGED | 991be1d5 记录 PR #678。 |
| 678 | 工作台副驾 | fix/copilot-visibility | dev | MERGED | 受检 30ef6e8f，合入 2b8bf1f3。36 项定向测试、类型检查、macOS App 和本机切换检查通过。 |
| 677 | 结构快照 | docs/refresh-state-1212 | dev | MERGED | 1a801401，工作台与副驾职责。 |
| 676 | 会话交接 | docs/sgai-session-handoff-20261212 | dev | MERGED | 489ccca9，记录 PR #675 本机验收。 |
| 675 | 主工作空间浏览器页签标题统一为「智能体工作台」 | fix/sgai-tab-title | dev | MERGED | 受检 b6723087，合入 ad124f7c。统一主工作空间与 `index.html` `<title>` 为「智能体工作台」，macOS 门禁 2m27s 与 5174 实页验收通过。 |
| 674 | PR #673 三段分层品牌头控制与验收同步 | docs/sgai-three-tier-brand-receipt | dev | MERGED | 合入 2cb35b60，轻量文档门禁 44s 通过。 |
| 673 | SGAI 三段分层品牌头与中文主标题体系 | feat/sgai-three-tier-brand | dev | MERGED | 受检 c1a988dd，合入 77f810dc。三段分层品牌头、加粗「智能体工作台」、macOS 全量 196 项门禁 5m30s 与 5174 实页通过。 |
| 671 | SGAI 家族设计规范 v2 对齐与指南入库 | feat/sgai-family-spec-v2 | dev | MERGED | 受检 65ad3131，合入 21ccf6d3。宝石青绿徽标、48px 顶栏、跨仓令牌、macOS 门禁 5m29s 与 5174 实页验收通过。 |
| 669 | SGAI UI 统一规范与副驾生命周期 | feat/sgai-ui-copilot-wave-ab | dev | MERGED | 受检 3bf23d2c，合入 c69d3b20。Waves A–D、macOS 门禁 2m06s 与 5174 实页验收通过。 |
| 666 | 副驾直接选择线路 | fix/copilot-action-recovery | dev | MERGED | 受检 a9ab4167，合入 271a135a。macOS App 1943 项及构建 6m15s 通过。 |
| 665 | 统一副驾联动任务和电网 | feat/copilot-scenes | dev | MERGED | 受检 2af4ef46，合入 ec54c921。macOS App 1942 项及构建 4m26s 通过。 |
| 664 | 统一副驾场景设计 | docs/copilot-scenes | dev | MERGED | 合入 2e40a882。 |
| 663 | 工作台侧栏回执 | docs/copilot-dock-receipt | dev | MERGED | 合入 6347d5a3。 |
| 662 | 随时唤起的工作台副驾 | feat/copilot-review | dev | MERGED | 受检 57d8efe3，合入 62aaf996。macOS App 1930 项及构建 5m04s 通过。 |
| 661 | 组件宿主验证回执 | docs/copilot-host-receipt | dev | MERGED | 合入 d0fa5816。产品版本未变。 |
| 660 | 嵌入组件定制与通知 | feat/copilot-host | dev | MERGED | 受检 dc01796c，合入 5d791208。macOS 3m03s 通过。 |
| 659 | 会话恢复与部署回执 | docs/continuity-receipt | dev | MERGED | 合入 850e5011。产品版本未变。 |
| 658 | 会话恢复隔离 | fix/thread-run-continuity | dev | MERGED | 受检 78894ea1，合入 4c7b2c52。macOS 2m53s 通过。 |
| 657 | 会话交接 | docs/session-handoff-20261212 | dev | MERGED | 合入 89713d62。产品版本未变。 |
| 656 | 独立应用契约交接 | docs/application-contract-handoff-20261212 | dev | MERGED | 合入 de1c542c，macOS 文档检查 41 秒通过。接收方独立评估接入。 |
| 655 | 评审实施回执 | docs/review-receipt-20261212 | dev | MERGED | 合入 3f62f820，产品来源仍为 c096cd8e。 |
| 654 | 副驾恢复和历史样本 | fix/review-pilot-20261212 | dev | MERGED | 受检 e84b430c，合入 c096cd8e。macOS 3m32s 通过，local-dev 已按规范重建。 |
| 653 | 授权回放与关键结论 | fix/review-replay-20261212 | dev | MERGED | 受检 a84a64a6，合入 af01c550。macOS 2m31s 通过，local-dev 已重建。 |
| 652 | 专业指南准入 | fix/review-admission-20261212 | dev | MERGED | 受检 8512d649，合入 d2f81c8f。macOS 3m10s 通过，本地 183 项通过。 |
| 651 | 副驾、提案与取数复核 | fix/review-trust-20261212 | dev | MERGED | 受检 524d346b，合入 795aef02。macOS 通过，本地已重建。 |
| 650 | 设计与代码评审 | docs/capstone-review-20261212 | dev | MERGED | 合入 59fb1c3f。 |
| 647 | 工具失败原因与历史回放 | fix/actionable-tool-failures | dev | MERGED | 合入 `51f1d4b4`（受检 `e1e91d4e`，macOS 定向步骤 1m19s）。真实旧目录搜索收据在浏览器中显示原始原因和请求号。 |
| 620 | 跨端口 Cookie 隔离、403 一键切号与工作空间持久化 | feat/auth-cookie-and-workspace-persistence-20261206 | dev | MERGED | 合入 `dc372e6a`（受检 `b883ac5a`，macOS `shared-workspace-lanes` 4m10s 通过；24 项后端单测、Pyright 0 错误、金丝雀守卫 OK、前端 29 项单测与生产构建全通）。 |
| 619 | 控制状态与全景对齐工作空间清理及 account 全量上线 | docs/account-rollout-20261206 | dev | MERGED | 合入 `e936bdbf`；同步 `5bbeb4cc` 与四环境验收状态。 |
| 618 | 预建账号书签工作空间无感接入与 Compose 认证变量透传 | feat/seamless-account-rollout-20261206 | dev | MERGED | 合入 `5bbeb4cc`（受检 `9a0d9d1e`，macOS `shared-workspace-lanes` 4m22s 通过；22 项后端鉴权与托管配置单测、Pyright 0 错误、金丝雀守卫 OK、前端 23 项单测与生产构建全通）。 |
| 617 | 控制状态与全景对齐工作空间归属及登录基线 | docs/align-workspace-auth-20261206 | dev | MERGED | 合入 `7f7e2a3a`；同步 `83194d2b` 与 `3a924c8dc65f` 控制状态。 |
| 616 | 工作空间归属与用户登录（账号认证与 RBAC） | feat/workspace-user-auth-20261206 | dev | MERGED | 合入 `83194d2b`（受检 `fb5909de`，macOS `shared-workspace-lanes` 2m14s 通过；150 项后端/范围单测、Pyright 0 错误、88 项前端单测、金丝雀守卫 OK 及真实 PG account E2E 全通）。 |
| 615 | 控制状态与全景对齐企业工作台 Waves 1–4 | docs/align-workbench-20261206 | dev | MERGED | 合入 `4c138644`；同步 `0e6bda4f` 与 `bb441e20b968` 验收状态。 |
| 614 | 版本化 CORS 响应头与工作空间协议对齐 | fix/workspace-protocol-version | dev | MERGED | 合入 `0e6bda4f`；对齐 `Access-Control-Expose-Headers` 并消除切空间时的协议版本误报。 |
| 613 | 企业工作台 Wave 4：左栏筛选、`⌘K` 面板、电网图外壳与状态横幅 | feat/enterprise-workbench-wave4 | dev | MERGED | 合入 `320df508`；新增 `WorkspaceQuickPalette`、`GridInspectorDrawer`、`WorkspaceStatusBanner`，保持 `LargeNetworkView` 引擎不变。 |
| 612 | 企业工作台 Wave 3：`任务计划`工作台与三层输入区减噪 | feat/enterprise-workbench-wave3 | dev | MERGED | 合入 `466493a1`；交付 `TaskPlanWorkbench`、`TaskPlanCriteriaList` 与卡片内普通/Goal/Mission 轻量模式切换。 |
| 611 | 企业工作台 Wave 2：`上下文`双视角观察台与单条 Token 估算 | feat/enterprise-workbench-wave2 | dev | MERGED | 合入 `7a7c4885`；交付 `ContextWorkbench` 与 `model_context_diagnostics.py` 脱敏条目 `estimated_tokens`。 |
| 610 | 企业工作台 Wave 1：`成果`工作台、共享暖纸壳、布局预设与 ZIP 打包 | feat/enterprise-workbench-wave1 | dev | MERGED | 合入 `7497f68e`；交付 `WorkbenchShell`、`WorkspaceLayoutPresets`、重构 `ThreadProductsWorkspace` 及 `/products/bundle` 接口。 |
| 609 | Vite 开发头实时读取 `/__capstone-build` | fix/local-dev-live-build-version | dev | MERGED | 合入 `27c92fca`；长驻 `:5174` 开发服务器切换提交后页头即时同步。 |
| 608 | 数据导图打开时从 `gateway://directory-facts/v1` 引导基础目录 | feat/gateway-map-directory-bootstrap | dev | MERGED | 合入 `118f76c5`；无需业务查询即可预填声明对象类与关系。 |
| 607 | 数据导图消费中立 `gateway-directory-facts/1` 契约 | fix/gateway-map-directory-facts-contract | dev | MERGED | 合入 `c2dab0b5`；移除 `capstone-agent` 中特定提供方协议解析代码。 |
| 606 | 未注册部署回执时显示本地脏提交回退版本 | fix/local-dev-version-fallback | dev | MERGED | 合入 `93984328`；保留 `local-dev` 脏工作树可见提示。 |
| 605 | 数据导图投影国网总线目录类型、对象模型与记录 | feat/gateway-map-national-bus-objects | dev | MERGED | 合入 `04446777`（随后由 PR #607 替换为中立契约）。 |
| 604 | 内网大模型韧性调优、8012 预设与移除冗余目标侧边栏 | feat/intranet-llm-timeout-8012-ui | dev | MERGED | 合入 `69aa366a`。 |
| 603 | local-dev 部署与受检提交控制收口 | docs/deployment-version-receipt | dev | MERGED | 合入 `b996ef2f`。 |
| 602 | 页头部署版本 | fix/deployment-version-identity | dev | MERGED | 受检 03917eb6，macOS 1分30秒通过，合入 ff52a8bb。 |
| 601 | 内网泳道 DNS 别名隔离 | fix/intranet-lane-dns-aliases | dev | MERGED | 合入 `d730a100`；防止跨泳道容器唤醒冲突。 |
| 600 | Native 托管 Worker `execution_lane` 绑定与门禁补充 | fix/native-worker-execution-lane | dev | MERGED | 合入 `94ae0415`；macOS CI 3分34秒通过。 |
| 599 | CentOS 7 `pidfd_open` ENOSYS 回退与校验顺序修复 | fix/centos7-pidfd-enosys-fallback | dev | MERGED | 合入 `2b55921e`。 |
| 598 | 共享存储内网双泳道 Compose 与金丝雀兼容守卫（Phase 3） | feat/shared-workspace-intranet-canary-compose | dev | MERGED | 合入 `16d14c14`。 |
| 597 | 受管工作空间 PostgreSQL 存储、API 与切换器（Phase 2C） | feat/shared-workspace-management | dev | MERGED | 合入 `4b47e2ef`。 |
| 596 | PostgreSQL 网关注册表与会话首调锁定（Phase 2B） | feat/shared-workspace-gateway-registry-lock | dev | MERGED | 合入 `d1f8a208`。 |
| 595 | PostgreSQL 数据导图持久化迁移（Phase 2A） | feat/shared-workspace-gateway-map-pg | dev | MERGED | 合入 `b57515eb`。 |
| 594 | 多泳道执行隔离基础设施（Phase 0–1） | feat/shared-workspace-execution-lanes | dev | MERGED | 合入 `dev` 泳道基础设施基线。 |
| 591 | 数据导图切片视图 `source_refs` 与精确命中入图 | feat/gateway-map-slice-view-ingest | dev | MERGED | 合入 b3f351a6；受检 df4fc2ca，macOS verify 门禁 47356981511 通过（3分08秒），20 项单测与 Pyright 零错误及 `local-dev` `青山500kV变电站` 实页验收通过。 |
| 590 | 数据导图演进控制文档与全景图收口 | docs/control-gateway-map-evolve | dev | MERGED | 合入 ee92fe19；macOS docs 门禁通过（59秒）。 |
| 589 | 数据导图顶左浮层堆叠与分析篮底栏停靠 | fix/gateway-map-overlay-layout | dev | MERGED | 合入 e1d51cd3；受检 64404b9b，macOS verify 门禁 47349052698 通过（1分41秒），5174 窄屏实页透视与路径浮层无遮挡通过。 |
| 588 | 数据导图导航、四视角聚合、单位分组、路径寻路与协同钻探 | feat/gateway-mindmap-navigation-aggregation | dev | MERGED | 合入 13a382f9；受检 15fc779f，macOS verify 门禁 47318581240 通过（6分28秒），82 项前端定向单测与干净 local-dev 重建实页验收通过。 |
| 586 | 数据导图保缩放锚定、多条来源回执与所属会话跳转 | fix/gateway-mindmap-focus-provenance | dev | MERGED | 合入 d758b25e；受检 f89511c8，macOS verify 门禁 47302446438 通过（3分14秒），干净 local-dev 重建与实页 139% 缩放锚定及来源跳转验收通过。 |
| 585 | 数据导图优化控制台账与全景图收口 | docs/gateway-mindmap-polish-closeout-20261204 | dev | MERGED | 合入 61a137af；macOS docs 门禁通过。 |
| 582 | 数据导图按原型标准重做与目录治理 | fix/gateway-mindmap-rebuild-20261204 | dev | MERGED | 合入 0c9ceaba；受检 268773bf，macOS gateway-map 门禁 47270069425 通过（3分06秒），干净 local-dev 重建及实页对照原型验收通过。 |
| 583 | 数据导图重构控制台账与全景图收口 | docs/gateway-mindmap-rebuild-closeout-20261204 | dev | MERGED | 合入 e43cfab4；macOS docs 门禁 44 秒通过。 |
| 584 | 数据导图单子项悬空边、切会话变虚重置与量测目录治理 | fix/gateway-mindmap-polish-20261204 | dev | MERGED | 合入 f5b50b65；受检 5e96b3d8，macOS gateway-map 门禁 47290199149 通过（3分03秒），干净 local-dev 重建及双会话实页验收通过。 |
| 581 | 数据导图交付控制收口 | docs/gateway-mindmap-closeout-20261204 | dev | MERGED | 合入 80951b4a；登记 PR #579–#580 合并与前期部署记录。 |
| 580 | 数据导图画布修复 | fix/gateway-map-visibility-20261204 | dev | MERGED | 合入 8b09fb59；受检 112a921d，macOS gateway-map 门禁 47258009858 通过（2分51秒），浏览器专项检查通过。 |
| 579 | 数据导图层级与 Inspector | feat/gateway-mindmap-20261204 | dev | MERGED | 合入 9a98d7a6；受检 407ee4cf，macOS gateway-map 门禁 47255092822 通过（2分38秒）。画布问题由 PR #580 修复。 |
| 578 | 切片视图 V2 控制与全景同步 | docs/slice-view-v2-control-20261204 | dev | MERGED | 合入 298acc0b；同步 PR #575–#577 台账、local-dev 镜像 335eeb4d0835、CURRENT-STATE 与 INDEX。 |
| 577 | 网关切片视图 V2 与轻量工具发现 | feat/slice-view-v2-discovery-20261204 | dev | MERGED | 合入 24c06fff（受检 ef6d454f，产品源码 a7665ee5）。macOS gateway-bindings 门禁 47236831142 通过，local-dev 五组盲测通过。 |
| 576 | 数据导图部署来源与控制记录 | docs/gateway-map-control | dev | MERGED | 合入 f4c69fb7。登记数据导图部署来源与双会话实测。 |
| 575 | 数据导图第一阶段「网关全景」 | feat/gateway-exploration-map | dev | MERGED | 合入 a092df4b。右栏无限画布展示跨会话网关对象、指标与关系。 |
| 564 | 文档门禁初始化 | fix/docs-ci-bootstrap | dev | MERGED | 合入 95806f10。文档门禁跳过产品环境初始化。 |
| 563 | 运行时验收文档 | docs/runtime-image-cache-evidence | dev | MERGED | 合入 b06c6b2a。记录 Goal 与 Mission 交付及运行时复核。 |
| 562 | 后端资源构建缓存 | fix/backend-resource-build-cache | dev | MERGED | 合入 f16e3ca0。macOS 打包和本地镜像验收通过。 |
| 561 | 工单入口 Actions 固定版本 | fix/pin-issue-intake-actions | dev | MERGED | 合入 312b6c01。 |
| 559 | Control 旧回执读投影 | fix/control-legacy-read-projection | dev | MERGED | 合入 f7277497。macOS 专项和安装镜像通过。 |
| 558 | 旧研究桥 SDK 回归 | fix/research-bridge-compatibility | dev | MERGED | 合入 7622ba86。固定 Pi 与临时 PostgreSQL 专项通过。 |
| 556 | 网关事件来源校验 | fix/gateway-event-consumer-provenance | dev | MERGED | 合入 26810f79。macOS 专项和安装镜像验收通过。 |
| 554 | 总览固定部署来源 | docs/retain-verified-local-source | dev | MERGED | 合入 b786ea60。macOS 文档门禁通过。 |
| 553 | Mission 设备变更恢复 | fix/mission-resume-equipment | dev | MERGED | 合入 55a77d07。macOS 委派门禁与安装镜像探针通过。 |
| 551 | 意图持久化与增量成果取消回归 | fix/intent-decision-test-contract | dev | MERGED | 合入 6a3db10b。macOS 执行恢复门禁通过。 |
| 550 | 网关事件准入 | fix/gateway-event-admission | dev | MERGED | 合入 8cdf9153。macOS 拓扑门禁与安装镜像验证通过。 |
| 548 | 网关响应丢失诊断 | fix/gateway-response-loss-projection | dev | MERGED | 合入 bb051c7b。macOS 会话运行时门禁通过。 |
| 547 | Goal 规划与 Native 网关验收记录 | docs/goal-planning-gateway-acceptance | dev | MERGED | 合入 0cc36318。macOS 文档门禁通过。 |
| 546 | Native 组合工具网关准入 | fix/gateway-composition-catalog | dev | MERGED | 合入 5ca3bd59。macOS 门禁通过。 |
| 545 | Goal 规划和复核候选删除竞态 | fix/goal-review-deleted-candidate | dev | MERGED | 合入 614f5722。macOS 门禁与安装镜像探针通过。 |
| 544 | Goal 续行候选删除验收 | docs/goal-candidate-acceptance | dev | MERGED | 合入 366afc38。macOS 文档门禁通过。 |
| 543 | Goal 续行删除竞态 | fix/goal-deleted-candidate | dev | MERGED | 合入 880955bc。macOS Goal 门禁通过。 |
| 542 | Goal 归档与恢复验收 | docs/goal-archive-acceptance | dev | MERGED | 合入 eabaf8b9。macOS 文档门禁通过。 |
| 541 | Goal 归档与恢复竞态 | fix/goal-archived-candidates | dev | MERGED | 合入 8fd70e15。macOS Goal 门禁通过。 |
| 540 | 记录安装镜像证据验收 | docs/simulator-evidence-runtime | dev | MERGED | 合入 708d021d。macOS 文档门禁通过。 |
| 539 | 记录模拟器证据恢复 | docs/simulator-evidence-acceptance | dev | MERGED | 合入 801bde1f。macOS 文档门禁通过。 |
| 538 | 模拟器证据失败清理 | fix/atomic-evidence-cleanup | dev | MERGED | 合入 21a34d86。macOS 证据专项通过。 |
| 537 | Goal 与 Mission 续行复核 | docs/goal-mission-readback | dev | MERGED | 合入 015b8704。macOS 文档门禁通过。 |
| 536 | 记录 1 GiB Worker 验收 | docs/gib-worker-acceptance | dev | MERGED | 合入 08108ace。macOS 文档门禁通过。 |
| 535 | 记录托管电网数据验收 | docs/hosted-grid-source-acceptance | dev | MERGED | 合入 a378368b。macOS 文档门禁通过。 |
| 534 | 托管部署级电网数据授权 | fix/hosted-grid-source-authorization | dev | MERGED | 合入 6c9e2bfb。macOS 访问门禁通过。 |
| 533 | 记录托管网关验收 | docs/hosted-gateway-authorization-acceptance | dev | MERGED | 合入 c94f9676。macOS 文档门禁通过。 |
| 532 | 托管网关默认值授权 | fix/hosted-gateway-default-authorization | dev | MERGED | 合入 e170a7dc。macOS 访问边界门禁通过。 |
| 530 | 托管外网策略授权 | fix/hosted-network-policy-authorization | dev | MERGED | 合入 f63f1e49。macOS 访问边界门禁通过。 |
| 528 | 调试源码显式同步 | fix/debug-source-explicit-sync | dev | MERGED | 合入 046c8472。macOS 调试门禁通过。 |
| 526 | 工作台显式准备 | fix/workbench-read-only-access | dev | MERGED | 合入 b4cef947。macOS 本地开发入口门禁通过。 |
| 524 | Debug 与 Native 类型检查 | fix/debug-observation-types | dev | MERGED | 合入 23042f1b。Pyright 零错误，macOS 调试门禁通过。 |
| 522 | 调试证据只读下载 | fix/debug-evidence-read-only | dev | MERGED | 合入 346800ef。macOS 调试门禁通过。 |
| 520 | 历史产物引用 | feat/historical-product-resource-references | dev | MERGED | 合入 7507e47d。产物引用 macOS 门禁通过。 |
| 518 | Thread 材料不可变引用 | feat/thread-material-references | dev | MERGED | 合入 26c16e82。macOS 门禁通过；真实续行回读摘要一致。 |
| 516 | 上传完成后台校验 | feat/resource-upload-verification | dev | MERGED | 合入 970ccb60。延期回执、取消和旧接口通过定向门禁。 |
| 514 | Native 产物分块发布 | perf/native-artifact-stream-publication | dev | MERGED | 合入 4e97b5af。分块发布与退出恢复通过 macOS 门禁，候选 MinIO 验证通过。 |
| 511 | 对象存储分块读取契约 | fix/object-store-iterator-contract | dev | MERGED | 合入 6d0483c8。二进制迭代器类型及产物传输重试通过定向门禁。 |
| 510 | pandapower 结果契约 | fix/pandapower-result-types | dev | MERGED | 合入 34df697b。修复四项类型错误，领域包及 macOS 定向检查通过。 |
| 509 | Harness 执行类型分析 | fix/harness-execution-types | dev | MERGED | 合入 40022925。修复三项类型错误，macOS 门禁与 Goal/Mission 交叉回归通过。 |
| 507 | Control 活跃列表索引 | perf/control-active-goal-list | dev | MERGED | 合入 14f5c278。PostgreSQL 通用预备语句使用部分索引，分页及 Mission 筛选通过回归。 |
| 506 | M11 Thread 验证契约 | fix/thread-validation-contract | dev | MERGED | 合入 5fcee94c。类型检查无错误，pandapower 与 PyPSA 的 Authority 场景通过。 |
| 452 | 会话事件流交付末条事件 | fix/session-terminal-stream | dev | MERGED | 合入 00dfd793。 |
| 449 | 保留暂停子任务文件授权 | fix/mission-retired-review-products | dev | MERGED | 合入 93312d99。 |
| 451 | 减少稳定快照读锁 | fix/thread-snapshot-read-lock | dev | MERGED | 合入 7426be71。 |
| 450 | 记录重排结题判据 | docs/mission-replan-verdicts | dev | MERGED | 合入 62f9d0ab。 |
| 448 | 复用已确认会话标题 | fix/thread-list-current-titles | dev | MERGED | 合入 df7a29c1。 |
| 447 | 减少模型工作区读锁 | fix/read-models-settled-workspace | dev | MERGED | 合入 d0a7baee。 |
| 445 | 受限恢复转入组织者复核 | fix/mission-review-rejected-resume | dev | MERGED | 合入 23abff86。 |
| 443 | 回报子任务恢复限制 | fix/mission-resume-boundary | dev | MERGED | 合入 fd8154de。 |
| 446 | 记录首次交还时序 | docs/mission-first-generation-evidence | dev | MERGED | 合入 948e2c03。 |
| 444 | 核对剩余评审修复项 | docs/reconcile-review-next-actions | dev | MERGED | 合入 15426439。 |
| 442 | 优先派发已就绪任务 | fix/mission-wait-released-dispatch | dev | MERGED | 合入 24b449b8。 |
| 441 | 记录组织者产物复核 | docs/mission-organizer-readback | dev | MERGED | 合入 f00c0b10。 |
| 440 | 核对重排记录 | docs/reconcile-mission-replanning | dev | MERGED | 合入 190303a6。 |
| 439 | 固定 CI 检出动作版本 | fix/verification-checkout-credentials | dev | MERGED | 合入 098e5177。 |
| 438 | 暂停后重排已确认的子任务 | fix/replan-child-confirmed-pause | dev | MERGED | 合入 87ab4fec。 |
| 437 | 诊断委派工具版本变化 | fix/mission-registry-drift-diagnostic | dev | MERGED | 合入 a4cda0b1。 |
| 436 | 对齐恢复状态台账 | docs/mission-recovery-control-register | dev | MERGED | 合入 050b310b。 |
| 435 | 核对共享资源归属 | docs/verify-reviewed-asset-ownership | dev | MERGED | 合入 45df2ce7。 |
| 434 | 记录子 Goal 回交边界 | docs/mission-child-recovery-evidence | dev | MERGED | 合入 4bb4de5d。 |
| 433 | 保留失败指令的用户输入 | fix/preserve-failed-goal-followup | dev | MERGED | 合入 b35eac16。 |
| 432 | 规划文件写入工具 | fix/mission-product-equipment-guidance | dev | MERGED | 合入 df6cbfaf。 |
| 431 | 校验追加指令历史 | fix/admitted-instruction-projection | dev | MERGED | 合入 42b272ba。 |
| 430 | 核对评审文案 | docs/reconcile-answer-and-mission-review | dev | MERGED | 合入 ddf49b78。 |
| 429 | 来源会话恢复 Mission | fix/resume-mission-origin-handoff | dev | MERGED | 合入 6557b814。 |
| 428 | 校验正文结果与证据引用 | fix/pandapower-answer-inline-lineage | dev | MERGED | 合入 89a10b3f。 |
| 427 | 优先展示暂停任务 | fix/focus-paused-mission-task | dev | MERGED | 合入 aff1f8a0。 |
| 426 | 修正产物索引类型检查 | fix/typed-postgres-review-stores | dev | MERGED | 合入 cb47304f。 |
| 425 | 父子任务同步暂停和恢复 | fix/mission-child-pause-state | dev | MERGED | 合入 4e2098e8。 |
| 424 | 子 Goal 提问可见 | fix/mission-child-input-question | dev | MERGED | 合入 f735d09e。 |
| 423 | 同步 Goal 与评审台账 | docs/align-review-control | dev | MERGED | 合入 3401ec89。 |
| 422 | 核对 Goal 人工交接、PostgreSQL 与 Linux Pi 执行 | docs/goal-review-evidence-refresh | dev | MERGED | 合入 7eea98af。 |
| 421 | 收到独立输入后重新选择指令 | fix/goal-reassess-after-input | dev | MERGED | 合入 7ec09c66。 |
| 420 | 恢复 Goal 时显式调整额度和期限 | feat/explicit-goal-resume-limits | dev | MERGED | 合入 429fa121。 |
| 419 | 达到执行上限后交还用户 | fix/revise-goal-limit-handoff | dev | MERGED | 合入 57f7fab0。 |
| 418 | 复用 Pi 研究资源 | fix/shared-pi-research-resources | dev | MERGED | 合入 dae2a655。 |
| 417 | 核对 App 与镜像评审 | docs/review-app-and-image-receipts | dev | MERGED | 合入 016ab35f。 |
| 415 | 同步 App 依赖锁 | chore/app-lockfile | dev | MERGED | 合入 070d10d2。 |
| 416 | 精简后端扩展安装 | perf/backend-extension-install | dev | MERGED | 合入 63fa75d8。 |
| 413 | 按需加载旧应用路由 | perf/lazy-legacy-app-route | dev | MERGED | 合入 0e9ed195。 |
| 412 | 修正窗口事件类型 | fix/app-workspace-event-types | dev | MERGED | 合入 db6d7dd9。 |
| 414 | 核对 Mission 原文派发 | docs/mission-authority-retest | dev | MERGED | 合入 018f7252。 |
| 411 | 明确 Authority 模型修订归属 | fix/authority-model-revision | dev | MERGED | 合入 17134a66。 |
| 410 | 核对 Goal 合成切片交付 | docs/goal-slice-review-receipts | dev | MERGED | 合入 61260580。 |
| 409 | 更新评审集成台账 | docs/reconcile-review-integrations | dev | MERGED | 合入 72ca1aa7。 |
| 408 | 统一应用 API 与 worker 配置目录 | fix/hosted-runtime-root | dev | MERGED | 合入 8886b177。 |
| 407 | 核对存储与会话评审结论 | docs/reconcile-storage-and-navigation | dev | MERGED | 合入 a90606b9。 |
| 406 | 声明直接 Authority 依赖 | fix/app-authority-dependencies | dev | MERGED | 合入 c121b95c。 |
| 405 | 声明操作按钮类型 | fix/app-button-intent | dev | MERGED | 合入 286ec33a。 |
| 404 | 复用首次访问查询 | fix/reuse-prepared-thread-access | dev | MERGED | 合入 43836100。 |
| 403 | 移除过期切换遮罩 | fix/session-transition-layout | dev | MERGED | 合入 487600fa。 |
| 401 | 复用不可变目录计数 | perf/pi-storage-quota-scan | dev | MERGED | 合入 7d892ee7。 |
| 402 | 复核策略并发与 Mission 原文 | docs/reconcile-policy-mission-evidence | dev | MERGED | 合入 e1d0d3c5。 |
| 400 | 修正复制期间配额计数 | fix/pi-reserved-storage-accounting | dev | MERGED | 合入 331ce048。 |
| 399 | Goal 与 Mission 控制图 | docs/goal-mission-control-refresh | dev | MERGED | 合入 aafb0127。 |
| 398 | 历史产物独立读取验收 | docs/selected-source-retest | dev | MERGED | 合入 1a8f8fc7。 |
| 397 | 核实 Worker 异常恢复与存储扫描开销 | docs/worker-capacity-review | dev | MERGED | 合入 6703d573。 |
| 396 | 核实全国抽蓄更正产物与两项历史评审结论 | docs/national-goal-source-verification | dev | MERGED | 合入 8eb91f0b。 |
| 395 | Expose selected material descriptors in thin native sessions | fix/thin-selected-material-context | dev | MERGED | 合入 4c0f7485。 |
| 394 | 同步 Goal/Mission 联调与评审核销日志 | docs/goal-mission-verification-journal | dev | MERGED | 合入 f003cad0。 |
| 393 | 记录 Goal 同名文件端到端验收与原报告核验 | docs/goal-version-binding-acceptance | dev | MERGED | 合入 785a9904。 |
| 392 | 同步评审剩余清单与已验证修复 | docs/reconcile-review-open-findings | dev | MERGED | 合入 15fb623c。 |
| 391 | Goal 同名多版本产物要求精确引用 | fix/goal-unambiguous-product-refs | dev | MERGED | 合入 554608a6。 |
| 390 | 校正第 4 批评审修复范围 | docs/review-queue-scope | dev | MERGED | 合入 4b54ceb5。 |
| 389 | 核销 Goal 续行回归并记录 Mission D-08 交付 | docs/reconcile-goal-review-coverage | dev | MERGED | 合入 07207a8d。 |
| 388 | Identify Control delegation reconciliation failure stages | fix/control-reconcile-diagnostics | dev | MERGED | 合入 7fa670bb。 |
| 387 | Reconcile review findings and adaptive Goal evidence | docs/review-dynamic-goal-evidence | dev | MERGED | 合入 0a5a6965。 |
| 386 | Record Goal and Mission local workflow readback | docs/goal-mission-local-readback | dev | MERGED | 合入 37a855cf。 |
| 385 | Type the recovered formal answer envelope | fix/formal-answer-recovery-type | dev | MERGED | 合入 061a6d8f。 |
| 384 | 明确交付物源校验的返回类型 | fix/product-source-collection-contract | dev | MERGED | 合入 cb2d07e6。 |
| 383 | 段落索引跳过缺少源行号的 Markdown 段落 | fix/product-block-source-map | dev | MERGED | 合入 4071f2c4。 |
| 382 | 明确正式查询交付的答复结构 | fix/query-delivery-bundle-type | dev | MERGED | 合入 e0d58938。 |
| 381 | 原生恢复将缺少状态的终态回执记为未知 | fix/native-recovery-terminal-status | dev | MERGED | 合入 32d211fb。 |
| 380 | 校验原生 Instruction 轮询回调返回值 | fix/native-instruction-poll-contract | dev | MERGED | 合入 363fffe6。 |
| 379 | Mission 复核使用已验证的任务绑定 | fix/mission-context-validated-binding | dev | MERGED | 合入 acef1dcf。 |
| 378 | 记录原生进程清理失败的定位信息 | fix/native-cleanup-origin | dev | MERGED | 合入 dc842315。 |
| 377 | 明确 Control 派发候选任务的初始化 | fix/control-dispatch-candidates | dev | MERGED | 合入 34e89dd3。 |
| 376 | 修正续接资源读取器的回调类型检查 | fix/continuation-resource-callback-types | dev | MERGED | 合入 701044b2。 |
| 375 | 对齐 Goal/Mission 合入记录和 local-dev 的实际来源 | docs/goal-mission-integration-register | dev | MERGED | 合入 13b9f797。 |
| 374 | 明确 Control 与 Agent 委派账本的 PostgreSQL 行类型 | fix/control-delegation-pg-rows | dev | MERGED | 合入 9d807325。 |
| 373 | 控制面按目标身份核对 Mission 创建和维护回执 | fix/control-host-receipt-contract | dev | MERGED | 合入 4792939b。 |
| 372 | 明确 Goal 复核重试与产品上下文校验的返回路径 | fix/goal-review-contract-types | dev | MERGED | 合入 631f8d59。 |
| 371 | Mission 从同一控制快照构建 Agent 委派请求 | fix/mission-single-delegation-snapshot | dev | MERGED | 合入 9099a1eb。 |
| 370 | 在抽蓄执行方案中记录两次试运行的数据边界 | docs/pumped-storage-pilot-scope | dev | MERGED | 合入 28dcb7e7。 |
| 368 | 核销评审清单中已合入的中继和 App 修复 | docs/reconcile-relay-app-review | dev | MERGED | 合入 c48fa2a6。 |
| 366 | Report worker error types and bound slot recovery delay | fix/worker-slot-diagnostics | dev | MERGED | 合入 eede38db。 |
| 364 | Clarify native server admission and callback contracts | fix/native-server-type-boundaries | dev | MERGED | 合入 815d6345。 |
| 367 | 记录 Mission 显式恢复的两次真实交付 | docs/mission-explicit-resume-evidence | dev | MERGED | 合入 751ee6c6。 |
| 365 | Recover an unstarted Mission organizer without repeating agent work | fix/mission-unstarted-review-retry | dev | MERGED | 合入 e096ec5b。 |
| 362 | Validate delegated runtime receipts and transfer diagnostics | fix/delegated-runtime-contracts | dev | MERGED | 合入 816f5f02。 |
| 361 | Resume Mission planning before the first task exists | fix/mission-empty-plan-resume | dev | MERGED | 合入 381a91c7。 |
| 363 | Validate pandapower projection and authority-input contracts | fix/pandapower-projection-contract | dev | MERGED | 合入 567fc6ec。 |
| 360 | Correct native executor mapping and range-reader contracts | fix/native-range-reader-contract | dev | MERGED | 合入 b73fb13b。 |
| 358 | Wake relay leases on grant changes and deadlines | fix/relay-grant-notification | dev | MERGED | 合入 edd8aaff。 |
| 359 | Record live Mission decision evidence and the pause regression | docs/mission-live-review-evidence | dev | MERGED | 合入 149a965c。 |
| 357 | Keep a paused Mission suspended during independent instructions | fix/mission-explicit-resume | dev | MERGED | 合入 6c050b75。 |
| 356 | Honor the native request timeout for Provider uploads | fix/relay-upload-timeout | dev | MERGED | 合入 9169ea9f。 |
| 352 | Bind selected Mission user decisions to delegated tasks | feat/mission-decision-source | dev | MERGED | 合入 df07815d。 |
| 354 | Correct the pandapower storage isolation review | docs/domain-workspace-review | dev | MERGED | 合入 0675712f。 |
| 353 | Record network fact digest compatibility in remediation review | docs/review-evidence-byte-contract | dev | MERGED | 合入 4cecbd24。 |
| 351 | Align the development overview with the verified local-dev runtime | docs/review-integrated-runtime | dev | MERGED | 合入 b967bee5。 |
| 350 | Mission 终态验收 | docs/mission-settlement-result | dev | MERGED | 合入 78bb6a1a。 |
| 349 | Goal 终态产物引用修复 | fix/goal-review-product-check | dev | MERGED | 合入 2d1ede56。 |
| 348 | 双次人工恢复记录 | docs/mission-two-handoff-verification | dev | MERGED | 合入 32e18367。 |
| 347 | Goal 识别失败恢复 | fix/review-intent-failure-answer | dev | MERGED | 合入 e550ae7b。 |
| 346 | 原始评审核销 | docs/review-status-reconcile | dev | MERGED | 合入 7e6ce6ed。 |
| 345 | 并发策略快照 | fix/review-native-policy-snapshot | dev | MERGED | 合入 e563cfe1。 |
| 344 | 后台会话保留 | fix/review-thread-visibility | dev | MERGED | 合入 36efd49d。 |
| 343 | 流式事件帧解析 | fix/review-sse-framing | dev | MERGED | 合入 3bcad17b。 |
| 342 | Native 就绪详情鉴权 | fix/review-native-readiness | dev | MERGED | 合入 313ad864。 |
| 341 | Goal 末步补派 | fix/goal-final-step-repair | dev | MERGED | 合入 586a9d35。 |
| 340 | Goal 验收记录 | docs/review-goal-acceptance | dev | MERGED | 合入 7f52fb96。 |
| 339 | 历史回放校验 | fix/review-historical-integrity | dev | MERGED | 合入 7dbd9b38。 |
| 338 | Mission 结算锁序 | fix/review-mission-settlement-lock | dev | MERGED | 合入 18175e45。 |
| 337 | 演示凭证范围 | fix/review-demo-route-scope | dev | MERGED | 合入 8d20752e。 |
| 336 | 开发门禁与响应头 | fix/review-dev-gates | dev | MERGED | 合入 9d3cabe9。 |
| 335 | 评审交接 | docs/review-handoff-reconciliation | dev | MERGED | 合入 b660c847。 |
| 334 | Native 执行修复 | fix/review-native-execution | dev | MERGED | 合入 e98af99b。 |
| 332 | 数据库连接与锁序 | fix/review-database-lifecycle | dev | MERGED | 合入 652c6cf9。 |
| 333 | 控制图更新 | docs/review-mission-integration | dev | MERGED | 合入 2ecf974a。 |
| 331 | Grid 证据准入 | fix/review-grid-artifact-admission | dev | MERGED | b2c2fa51，macOS 46309262576 通过。 |
| 330 | Mission 人工接管 | fix/mission-evidence-directed-dispatch | dev | MERGED | be001635，macOS 46308728948 通过。 |
| 329 | PyPSA handoff | fix/review-pypsa-handoff | dev | MERGED | 77597ad0，macOS 46308870053 通过。 |
| 328 | Goal 续跑目录 | test/goal-catalog-continuation | dev | MERGED | 71d84583，macOS 46308573329 通过。 |
| 326 | Goal 缺口报告结算 | fix/goal-open-decision | dev | MERGED | 合并 17ab2217，macOS CI 46274355351 通过。 |
| 323 | Goal 末步补数恢复 | fix/goal-final-step-resume | dev | MERGED | 合并 625dd007，macOS CI 46212681713 通过。本机实测交付 323。 |
| 322 | Goal 人工补查文件来源 | fix/goal-followup-artifact-binding | dev | MERGED | 合并 354180d7，受检 fee2b809，macOS CI 46212129496 通过。 |
| 321 | Goal 复盘与暂停恢复 | fix/goal-evidence-review | dev | MERGED | 合并 cc47b645，受检 20a888d7，macOS CI 46211621578 通过。 |
| 319 | 网关分页导出与自动分卷 | feat/gateway-page-batches | dev | MERGED | 合并 ecf33b5c，受检 e1234d32，macOS CI 46204830395 通过。真实网关到浏览器下载待验收。 |
| 310 | 视图时间窗派发前校验 | fix/thin-view-window-contract | dev | MERGED | 合并 f027529b，受检 77300657，5174 同运行源码验证通过。 |
| 309 | Word 与 OpenDocument 右栏内容预览 | fix/document-previews | dev | MERGED | 合并 2592b445，受检 1c05ae54，5174 Word 预览通过。 |
| 303 | 丢响应续接上下文 | fix/thin-recovery-context | dev | MERGED | 合并 c84dea97，受检 6f53e4cc。两次续轮各 3 次模型调用。 |
| 301 | 丢响应后的网关执行状态 | fix/thin-gateway-receipt-state | dev | MERGED | 合并 0cd3efd7，受检 4edc2dc4。只读原回执并保留业务重放限制。 |
| 299 | 薄上下文预算裁剪 | fix/thin-pressure-projection | dev | MERGED | 合并 007cccdf，受检 191bf573。5174 批量裁剪真实派发及离线包通过。 |
| 298 | 离线裁剪诊断回归 | test/thin-context-projection-handoff | dev | MERGED | 合并 764ec084，调试包两侧计数和私有字段过滤回归通过。 |
| 296 | 不可用历史网关动作 | fix/thin-unavailable-gateway-action | dev | MERGED | 合并 c5c9ccaa，受检 2797343a。跨绑定续页停止，独立请求正常。 |
| 294 | 历史网关动作精确续接 | fix/thin-exact-gateway-follow | dev | MERGED | 合并 66ce89ed，受检 fff316b1。5174 自动压缩后只派发一次原动作。 |
| 292 | 薄上下文生命周期 | feat/progressive-context-lifecycle | dev | MERGED | 合并 52473e30，受检 4f471b47，macOS CI 45882687001 通过。保留全局和模型级回退。 |
| 273 | 独立 Debug 调查 | feat/browser-debug-investigations | dev | MERGED | 合并 fb566e2e，受检 a6438e17，macOS CI 45719583373 通过。local-dev 已复验真实 Pi。 |
| 275 | Debug 阶段结论与现场快照 | feat/debug-evidence-references | dev | MERGED | 合并 4ddecb99，受检 d30ec37e，macOS CI 45722784316 通过。 |
| 277 | Debug Pi 诊断时间线与按需源码取证 | fix/debug-diagnosis-offline-timeline | dev | MERGED | 合并 167275f5，受检 86966b32，macOS CI 45724269600 通过。 |
| 278 | native worker 历史源码库挂载 | fix/debug-worker-source-library | dev | MERGED | 合并 7650fd78，受检 4249b118，macOS CI 45725170549 通过。 |
| 280 | Debug 网关回执冻结与授权复核 | fix/debug-frozen-gateway-evidence | dev | MERGED | 合并 92a6d80f，受检 9c7d9482，macOS CI 45727429606 通过。 |
| 282 | Debug 长结论滚动修复 | fix/debug-transcript-scroll | dev | MERGED | 合并 3596bee2，受检 1d49701a，macOS CI 45729251823 通过。 |
| 283 | Debug 可读运行步骤 | feat/debug-readable-progress | dev | MERGED | 合并 571a7081，受检 dfeda7ce，macOS CI 45729846979 通过。 |
| 285 | 调试卡视觉、实时命令和计时 | fix/debug-visible-progress | dev | MERGED | 合并 08d419e2，受检 24245085，macOS CI 45731943475 通过。 |
| 287 | Debug 终态证据与摘要适用性 | fix/debug-terminal-snapshots | dev | MERGED | 合并 09b465c8，受检 22e9bf5f，macOS CI 45739112597 通过。 |
| 289 | Debug 快照证据引用 | fix/debug-finding-evidence-links | dev | MERGED | 合并 81dc2d4d，受检 d1c7af4c，macOS CI 45740594602 通过。 |
| 271 | XLSX 工作簿预览 | fix/xlsx-artifact-preview | dev | MERGED | 合并 de229bd4，受检 bd07d4a0，macOS CI 45478832599 通过。5174 右栏用实际工作簿验证两个工作表及下载。 |
| 270 | 正式答复格式降级 | fix/native-answer-presentation-fallback | dev | MERGED | 合并 595094b4，受检 6535481a，macOS CI 45475272758 通过，已在 5174 安全重建和复现核对。答复格式解析异常不再使已完成的执行失败。 |
| 267 | DeepSeek Flash 薄上下文和正式答复验证 | feat/dev-thin-context | dev | MERGED | 合并 774a49f5，受检 9a0826a0，macOS CI 45447607844 通过。可选薄上下文保留正式表、证据和 HTML。case14 未缓存输入下降 56%，续问和报告样本耗时增加，默认关闭。增加原生执行到线程落盘的异常答复回归。 |
| 266 | Harness 跨版本校验器审查 | feat/harness-trusted-replay | dev | MERGED | 合并 989cab73，受检 cd75cb20，macOS CI 45445192198 通过。使用真实 DeepSeek Flash 私有归档核验旧处理器和候选，发布及回退输出字节匹配回执。候选策略仍须经 dev PR 发布。 |
| 264 | 正式答复与静态报告恢复 | fix/formal-answer-report-delivery | dev | MERGED | 合并 acf120c6，受检 fd2fc2d4，macOS CI 45433323429 通过。恢复已知异常答复外壳中的正文，以及无格式指定时的 HTML 分析报告交付。DeepSeek Flash 与本机 Qwen 35B 在隔离试验 1da0c119 完成真实任务，下载哈希通过。 |
| 263 | 模型执行优化收口台账 | docs/dev-qwen-integration-closeout | dev | MERGED | 合并 0c027021，受检 137b593d，macOS CI 45433154038 通过。 |
| 262 | Pandapower 正式查询交付 | feat/dev-admitted-query-delivery | dev | MERGED | 合并 f913fdd5，受检 aa25873e，macOS CI 45428367652 通过。保留 dev 工具发现，接纳正式投影、行序、单位和证据。 |
| 261 | 模型请求与 App 计时 | feat/dev-model-request-timing | dev | MERGED | 合并 cec073a6，受检 f40cd6c7，macOS CI 45427688514 通过。覆盖首内容、取消状态和开发页面渲染帧。 |
| 260 | Harness 私有规则回放 | feat/dev-harness-rule-replay | dev | MERGED | 合并 c45e247e，受检 7be61b9a，macOS CI 45427638906 通过。覆盖匹配处理器的回放与候选对照。 |
| 259 | 本机 Qwen 端点调度 | fix/local-qwen-endpoint-scheduling | dev | MERGED | 合并 6ac1d026，受检 8ec95d68，macOS CI 45427330530 通过。独立端点与每端点一槽。 |
| 255 | shared-agent | perf/stable-native-deadline-prefix | dev | MERGED | 896c2982，受检 c8ee765f。任务截止时间移入执行状态，本机请求移除历史思考并使用 max_tokens。macOS CI 45099572315 通过。 |
| 253 | shared-agent | fix/gateway-exclusion-projection | dev | MERGED | dcbd8a05，受检 4982ac5b。保留并展示网关发布的拒绝项，同时排除搜索词面匹配。macOS CI 45092170271 通过。 |
| 251 | shared-agent | fix/gateway-public-source-selection | dev | MERGED | c2d268c9，受检 1fab3866。按已发布的数据和来源范围选择工具。macOS CI 45090514522 通过。 |
| 249 | shared-agent | perf/compact-tool-composition-prompt | dev | MERGED | f4076615，受检 035d77d0。缩短工具组合说明和新增定向门禁。macOS CI 45088824502 通过。 |
| 246 | local-dev | feat/local-qwen-38-preset | dev | MERGED | 21518b4d，受检 92844e17。加入独立接线的 Qwen3.8-27B 本机预设，定向 macOS CI 45081038540 通过。 |
| 245 | local-dev | fix/local-qwen-display | dev | MERGED | 45716b32，受检 e66b9812。模型菜单和欢迎卡使用 Qwen 短名及图标。定向 macOS CI 45080378053 通过，本机 5174 浏览器核对短名、图标加载及可选状态。 |
| 243 | local-dev | feat/local-qwen-preset | dev | MERGED | ff57bcd0，受检 56d7ac18。加入可选 Qwen3.6-35B-A3B 本机预设，定向 macOS CI 45079280092 通过。 |
| 241 | execution-continuity | fix/mission-review-settlement | dev | MERGED | 6aff8519，受检 0fa961c3；本机与 macOS CI 45071573640 通过。 |
| 240 | execution-continuity | fix/mission-review-runtime | dev | MERGED | 6ce41c9c，受检 dd27bed5；本机 Mission 门禁和 macOS CI 45069787300 重跑通过。 |
| 239 | execution-continuity | fix/mission-terminal-recovery | dev | MERGED | 001f1b29，受检 ef64eff8；macOS Mission 门禁 45068343300 通过，主工作区已同步。 |
| 238 | execution-continuity | feat/mission-origin-goal | dev | MERGED | 73b4b160，受检 11a7f606；macOS Mission 门禁 45066364400 通过，主工作区已同步。 |
| 235 | execution-continuity | fix/execution-continuity-remediation | dev | MERGED | e285d240，受检 faa11010；定向 macOS CI 45060740110 通过，主工作区已同步。 |
| 234 | local-dev | fix/local-dev-port-5174 | dev | MERGED | d2cd6b75，受检 08d2fec9，默认启动端口、代理和来源统一为 5174。定向 macOS CI 45059907460 和本机浏览器验收通过。 |
| 197 | continuous-task-context | feat/continuous-task-ui-20261121 | dev | MERGED | 4fe6a488。主会话任务状态、指导修订、校验及下载。App 定向 CI 通过。 |
| 196 | continuous-task-context | fix/goal-saved-product-review-20261121 | dev | MERGED | d9813266。Goal 核验跨轮已保存产物。原任务真实复验和定向 CI 通过。 |
| 195 | continuous-task-context | feat/mission-autonomous-delivery-20261121 | dev | MERGED | 3ac3ff4b。受检 c91304d1。混合委派和受控部分交付通过。 |
| 193 | continuous-task-context | feat/goal-autonomous-progression-20261121 | dev | MERGED | 004f8dd7。受检 62eab867。真实修订、旁支恢复、部分交付通过。 |
| 192 | continuous-task-context | feat/instruction-takeover-20261121 | dev | MERGED | 69182455。真实运行中接管和浏览器验证通过。 |
| 191 | continuous-task-context | feat/instruction-compaction-20261121 | dev | MERGED | 6a1e1eaa。自动压缩及恢复记录。 |
| 190 | continuous-task-context | feat/continuous-task-context-20261121 | dev | MERGED | d9c83a55。真实多轮约束续作通过。 |
| 186 | shared-task-continuation | feat/shared-task-continuation-20261121 | dev | MERGED | 合入 f9edde5e；受检 acb8bb7f，macOS CI 44801937892 通过。按版本交接与只读回放通过。 |
| 184 | shared-agent | fix/native-office-task-profile-20261121 | dev | MERGED | 合入 f15f3bb5；受检 48dbcf00，macOS CI 44771236802 通过。首轮全仓类型检查 44769540944 有未改文件错误；改用直接消费者门禁。 |
| 182 | shared-agent | fix/capstone-managed-skill-discovery-20261120 | dev | MERGED | 合入 f5096933，受检 b6f02ea4。定向 macOS CI 44753942044 通过 2 分 49 秒。首轮 44752496516 的传输测试返回 403，已调整测试租约注册时机。 |
| 180 | task-state-presentation | fix/task-state-presentation-20261120 | dev | MERGED | 合入 8093ef56，受检 cf7438a3。macOS CI 44711900479 和真实浏览器续接通过。 |
| 178 | task-state-continuation | feat/task-state-continuation-20261120 | dev | MERGED | 合入 36380406，受检 9eea8ef7。macOS CI 44702425603 通过，验证普通指令续接和显式验收。 |
| 176 | mission-organizer-recovery | fix/mission-organizer-recovery-20261120 | dev | MERGED | 合入 01f7a07c，受检 1c67994c。macOS CI 44674377200 通过，真实复盘按原绑定结算。 |
| 174 | research-mode-retirement | fix/retire-research-mode-20261120 | dev | MERGED | 合入 db141b0a，受检 77ff408a。macOS CI 44650512239 和真实制品验证通过。 |
| 172 | mission-child-delivery-recovery | fix/mission-delegated-delivery-recovery-20261120 | dev | MERGED | 合入 0c6a68fc，受检 e3d79ab2。macOS CI 44639210986 通过。真实文件和原委派核验通过。 |
| 152 | harness-reference-continuity | fix/harness-reference-continuity-20261118 | dev | OPEN | 初次 macOS 作业 44335874304 已取消。追加指令答复修复提交后重新走定向 CI。 |
| 119 | shared-agent | docs/harness-cancellation-acceptance-20261115 | dev | MERGED | fffc881e；受检0e1fb9f2；获批macOS docs CI43723280469通过111秒；现有取消/新指令/API重启与刷新证据，无运行代码变化 |
| 118 | shared-agent | docs/historical-input-closeout-20261115 | dev | MERGED | d718050c；受检1250ac71；获批macOS docs CI43708007107通过125秒；实际dev同步，运行来源5798dad6保留，分支关闭 |
| 117 | shared-agent | feat/historical-input-receipts-20261115 | dev | MERGED | 5798dad6；受检6625c0bb；唯一获批macOS historical-inputs CI43704515136通过149秒；来源分支关闭，云端/demo未变 |
| 116 | shared-agent | docs/resource-range-closeout-20261115 | dev | MERGED | e0fc951e；受检9d50ac5d；获批macOS docs CI43689071826通过77秒，实际dev同步，产品与f185c080一致，分支关闭 |
| 115 | shared-agent | feat/resource-range-reads-20261115 | dev | MERGED | f185c080；受检6f5605d4；获批macOS resource-ranges CI43686809091通过229秒，360后端/82App/271治理通过；分支关闭，云端/demo不变 |
| 113 | shared-agent | feat/result-row-selection-20261115 | dev | MERGED | dc2aa71a；受检acc3bd30；获批macOS CI43650887728通过212秒，185后端/255前端/271治理通过，云端/demo不变 |
| 114 | shared-agent | docs/result-row-closeout-20261115 | dev | MERGED | 51fc1cc1；受检ffc35a20；文档CI43678586237通过130秒，实际dev同步，产品与dc2aa71a一致，分支关闭 |
| 108 | shared-agent | docs/preserved-design-records | dev | MERGED | 9c855eb2；受检9bde7474；macOS治理CI43573233405通过118秒；文档及9设计原件归档，精确README门禁修正 |
| 107 | shared-agent | docs/v1.1.0-acceptance-closeout | dev | MERGED | 0d682556；受检eb5c3697；macOS文档CI43571511523通过；本机验收和控制图归档 |
| 106 | shared-agent | chore/v1.1.0-dev-return | dev | MERGED | 20b6cbc0；受检7b4081e6；macOS治理CI43570026586通过118秒，产品/发布套件按范围跳过 |
| 105 | shared-agent | release/v1.1.0 | main | MERGED | b6b144c7；双平台CI43564049919通过；附注v1.1.0远端对象及目标一致 |
| 91 | shared-agent | feat/execution-capacity-20261103 | dev | MERGED | c3a0c472；受检f8e23ab3，macOS CI41624694112通过4分02秒；观察恢复、有界会话与真实排队取消；实际dev重建及产物恢复通过，来源分支已关闭 |
| 92 | shared-agent | fix/capacity-lock-wake-20261103 | dev | MERGED | 7ad2529a；受检eca9913d，macOS CI41629449461通过3分05秒；真实PG单/双槽位锁释放恢复、100项定向及页面复验通过 |
| 95 | shared-agent | dev | main | MERGED | 22cd1728；用户明确授权研发快照例外，管理员合并，重复发布CI42153874461取消；tag及三套dev已部署 |
| 94 | shared-agent | uukuguy/native-execution-release-20261106 | dev | MERGED | a4efea0e；受检c9be2193，macOS CI42147526730通过；首轮失败及握手修正回执保留 |
| 93 | shared-agent | fix/conversation-typography-20261103 | dev | MERGED | 6c55e6ee；受检3e8625f5，macOS CI41641127761通过5分06秒；1502项App/构建及治理通过，正文/表格/代码统一13px |
| 90 | shared-agent | milestone/offline-selection-mode-20261103 | dev | MERGED | f7d40163；macOS定向CI41579803266通过212项/3跳过，33秒；离线安装器权限测试修复及部署收口记录，来源分支已关闭 |
| 89 | shared-agent | milestone/dev-return-managed-resources-20261103 | dev | MERGED | ef6effcb；macOS定向CI41578091873通过27秒；main历史和内网部署验收记录回流，来源分支已关闭 |
| 88 | shared-agent | milestone/managed-resources-main-20261103 | main | MERGED | 0b68c607；用户明确批准双平台定向门禁例外，CI41574376803通过macOS24秒/Linux33秒；非完整发布验收 |
| 82 | shared-agent | docs/gateway-dynamic-closeout | dev | MERGED | 文档CI41147685192通过2分42秒，合并c282dc8f；PR81材料与本地接受记录集成，运行产品/镜像不变；本地及远端文档分支已关闭 |
| 81 | shared-agent | refactor/gateway-dynamic-bindings | dev | MERGED | 合并61ec56c6；最终40c4c2e4精简CI41145432600通过3分33秒，前轮d9e24798来源CI41144188892通过4分2秒；local-dev规范重建及清理通过，目录及视图协议、真实任务通过，渲染和性能未接受，功能分支已验证合入，本地及远端分支已关闭 |
| 78 | shared-agent | chore/gateway-control-ci-closeout | dev | MERGED | c01a81f2；受检0fea95fc的治理专项41122209605通过2分17秒，AGENTS非发布专项规则、网关定向范围与部署内容保护 |
| 77 | shared-agent | feat/gateway-instance-picker | dev | MERGED | f8ba44bd；受检f6b4e120的macOS41113507626通过14分44秒，全局网关选择、持久置顶、清理保护与会话删除交互 |
| 76 | shared-agent | fix/lightweight-tool-contract-handling | dev | MERGED | 085b948f；事件流隔离和工具组合指导；不等于完整迎峰度夏质量接受 |
| 71 | shared-agent | feat/provincial-electrical-view | dev | MERGED | 3d65914d，CI40942245365通过40m47s；统一工作台、渐进图与轻量直连集成 |
| 72 | shared-agent | chore/proportional-workbench-ci | dev | MERGED | 809046ce，开发门禁按受影响层检查，不增加发布门禁 |
| 73 | shared-agent | fix/gateway-correlation-and-artifact-lineage | dev | MERGED | bb2cd895；候选a8cad7db，CI41044673717通过；网络静默、重试记录、会话读隔离、任务关联与产物版本 |
| 70 | shared-agent | docs/non-diagram-closeout | dev | MERGED | f1e6e9fda332d324c4f6778a5325ee56c513f0cf；文档CI40416427472通过1分35秒；实际ROOT及保留功能工作树已快进，远端分支关闭；产品bcd/运行ed0/业务验收214c不变 |
| 69 | model-decision | feat/gateway-electrical-views | dev | MERGED | bcd1a5ad1d51b8ade53a305a5498ca6d557a2c7b；受检519bf75f，CI40409319046通过27分16秒，实际dev已快进；此前失败和修复保留，运行ed0c5ff2、业务验收214c2e23 |
| 68 | model-decision | feat/purpose-electrical-diagrams | dev | MERGED | 9d691624；f9010be5 的 macOS 40339429930 通过，12 分 31 秒；新网关接受另列 |
| 67 | shared-agent | feat/unified-agent-loop | dev | MERGED | 32d72c2800537fa56db46557732acf3a753e4850，13:18:09Z 正常合入；de648f58 必需 macOS 40327531795 通过；历史间歇失败根因未确认，诊断保留 |
| 66 | shared-agent | fix/gateway-failure-diagnostics | dev | MERGED | f397fbef；网关目录、请求范围与失败诊断修复；不包含PR67 |
| 62 | shared-agent | feat/streamed-thinking | dev | MERGED | 364aa6e9，2026-10-25 18:27:53UTC合入；受检80c，macOS40220567507通过；主App5173内容0dc/实际根工作树，79源码匹配；无云端发布 |
| 61 | shared-agent | docs/unified-conversation-dev-closeout | dev | MERGED | 77109781，14:50:56UTC合入；文档CI40203874616通过83秒；最终控制、验收和恢复记录收尾，运行内容afe不变 |
| 60 | shared-agent | feat/unified-conversation-diagnostics | dev | MERGED | 6f9ca536，14:32:29UTC合入；受检9367fc2b，macOS40201683198通过8分11秒、定向步骤6分14秒；旧过宽401980取消，402002旧SSE测试失败已修；运行afe，84文件对6f匹配，无发布 |
| 58 | enterprise-data | feat/enterprise-data-gateway | dev | MERGED | 48da021b；受检a3241fd4与合并树一致；macOS40172250793通过16分9秒；真实研究、追问、数值与恢复验收，本地重建通过，无发布 |
| 57 | shared-agent | docs/workspace-integration-closeout | dev | MERGED | 346de403；工作空间分支控制记录收口；运行来源另列 |
| 56 | shared-agent | fix/workspace-reading-type | dev | MERGED | e72722fc；工作空间及运行依赖合入，受检树一致，历史恢复引用保留 |
| 51 | shared-agent | chore/dev-macos-ci | dev | MERGED | a8caeff2；macOS CI38945827751通过1分46秒；合并树同a14169aa；dev只要求macOS，main/显式release保留双平台，治理配置按实际范围检查 |
| 53 | shared-agent | feat/model-decision | dev | MERGED | f5eda4e4；macOS CI39009430704第2次完整通过，合并树与00a8cd85一致；真实Provider普通问答/IEEE39/追问三轮通过；PyPSA附加缺陷单独修正 |
| 54 | model-decision | fix/pypsa-inspection-semantics | dev | MERGED | 4120e57b；时序负荷和调度语义修正已合入，业务验收范围仍以对应记录为准 |
| 52 | shared-agent | docs/conversation-delivery-control | dev | MERGED | 45913f1c；macOS文档CI38947256986通过1分28秒；合并树同af05f6e4；前端验收撤回，正常对话及成熟公共能力适配为交付标准 |
| 50 | shared-agent | feat/work-attempt-binding | dev | CLOSED | 归属审计关闭旧草稿；原简化UI已撤回，当前Work/native归dev；remote5e7fccc1和localc9e57152分别保留，不冒称旧代码已整体合入 |
| 48 | shared-agent | feat/thread-work-context | dev | MERGED | d86cc4ef；受检ed0e2e19与合并树一致；Linux5分7秒/macOS8分4秒；运行源码e58ef9a4，Work保存恢复及原专业入口通过；分支已关闭，两应用准备分支快进同源 |
| 41 | shared-agent | feat/work-research-identity | dev | MERGED | 85b6706f：受检08556cc2与合并树一致；双平台CI38898130414约6分钟通过；Work研究身份及开发期CI分层集成，生产Profile/v2前端仍待实施 |
| 30 | main | release/conversation-phase1 | main | MERGED | cf72393b；用户选择f209fb1，双平台CI38861900687完整release成功；合并树一致，分支已关闭，e2包及部署不变 |
| 36 | shared-agent | feat/shared-execution-baseline | dev | MERGED | d8fe6e27；精确711f06a8的CI38881419651双平台通过，合并树一致；执行接缝与既有基线验收完成，生产持续执行及前端闭环待后续实施 |
| 31 | pi | feat/pi-skills-integration | dev | MERGED | db167184；精确abf2f797的CI38865540607双平台通过；合并树一致，原分支关闭，工作树及数据保留 |
| 29 | autonomous | docs/pypsa-runtime-acceptance | dev | MERGED | 双平台CI38728722421全部通过，正常合入f209fb18d7abb122b689e1b1a52c54fa13bf5371；packages与f300无差异；root dev与App5173为f209fb1；修复和文档分支已关闭；后端、e2原包和其他环境不变 |
| 28 | autonomous | fix/user-local-network-view | dev | MERGED | required CI38723131332的Linux/macOS全部通过，正常合入f300d1f375ef20af005840a60af47b5e33ea62e8；受检c638及合并packages一致；root dev已快进，local-dev规范重建exit0/ready，同后端镜像与每角色1060文件SHA256及App f300身份通过（源码标签仍development）；e2归档未升级，回答算术与source建模投影限制保留 |
| 27 | dev-trial | feat/user-local-offline | dev | MERGED | 来源7c双平台CI38700786813全部通过，正常合并37529efa2f0b0e10f641a65706b330b1d94255af；7c包曾交付后撤回、不可交付，原SHA保留；root dev已快进f300且local-dev规范重建/源码核验通过；业务边界单列，图/Pi修复不在7c包内 |
| 22 | dev-trial | feat/dev-trial-deployment | dev | MERGED | 双平台38596540476通过，正常合并7832134；最终双架构镜像、匿名拉取、三案例九轮/回放/重启/浏览器及公开安装包通过；本地/远端实施分支已关闭，恢复引用和数据保留 |
| 23 | dev-trial | fix/dev-trial-user-feedback | dev | MERGED | Linux/macOS run38628243417通过，正常合并b7e68dd；完整本地及最终双架构升级/读取/回放/回退、重启、浏览器、匿名拉取和公开安装通过；未作用户LLM/整体业务验收 |
| 6 | foundation | feat/issue-operational-readiness | main | MERGED | 对话连续阅读、执行租约修复、环境身份、反馈接入与检查加固；cfd6ad6 两平台检查与审查通过，合并 c3b78bc；云端未发布 |
| 9 | answers | feat/task-answer-closure | main | MERGED | 精确2473e48两平台CI通过；合并f7baef3，树与验收源码一致；人工验收和云发布单列 |
| 10 | foundation | chore/iteration-gates | main | MERGED | 精确513a35e两平台CI通过，约32/26分钟；合并723b8e8；本地迭代/PR/发布门禁分层 |
| 11 | main | docs/project-state-sync | dev | MERGED | 原34文件积累文档及dev治理cfa6c1c已集成50d8ebc；精确CI38126098431两平台通过；68本地检查与独立审查通过；不作为产品部署 |
| 12 | main | docs/dev-baseline-control | dev | MERGED | 合入c857837；B2标签、分支关闭、Research Model旧起点及四环境前缀；不作为产品部署 |
| 13 | answers | fix/deployment-answer-acceptance | dev | CLOSED | 人工回归失败后按用户决定撤回；源码42a647b与旧补丁保留；不再作为验收通过候选 |
| 14 | answers | fix/stable-route-recovery | dev | MERGED | 精确bc08169双平台CI38181053709通过；合并6ff7094；恢复分支已关闭；新基线及两实施分支适配，业务缺陷及Issues2/3保持开放 |
| 15 | main | docs/dev-recovery-baseline-control | dev | 状态见GitHub | 全局基线台账、两实施分支适配报告及控制图；仅文档与图模板，产品来源仍为6ff7094；临时远端分支接受后关闭 |
| 16 | main | docs/autonomous-agent-discussion | dev | MERGED | 自主智能体讨论全览、五个概念、任务级进展流及研究模型详细提案；仅文档与生成器，产品与部署来源不变 |
| 17 | research | docs/autonomous-delivery-records | dev | [由PR #19替代，状态见GitHub](https://github.com/uukuguy/capstone/pull/17) | 2411210的统一设计、首期计划和真实试用报告已保留并更新到PR #19文档收尾；不将旧版状态覆盖当前验收 |
| 18 | autonomous | feat/autonomous-agent | dev | MERGED | 双平台PR38554449840、完整发布38554987581和合并后38558756435通过；合并faa6af9；统一研究循环、执行与结果证据、场景图层、模型资源和对话性能；两个demo同源注册回归及正式标签通过，整体科学业务验收仍开放 |
| 19 | main | docs/dev-integration-closeout | dev | [检查与合并状态](https://github.com/uukuguy/capstone/pull/19) | 687ba80保存23项控制图、设计和审计记录；对齐已合入dev及两个demo验收，保留科学与交互缺口；双平台文档门禁通过是合入条件，替代旧PR #17；不更改运行来源 |
| 20 | main | docs/capstone-cli-dev-trial-design | dev | [检查与合并状态](https://github.com/uukuguy/capstone/pull/20) | 用户不接触源码的固定dev镜像/Compose临时试用；Linux/macOS优先、Windows目标兼容；默认deepseek-flash、注释OpenAI及启动环境Key要求；部署包和可配置LLM未实现，现有四环境不变 |
| 21 | main | docs/aliyun-default-trial-registry | dev | [检查与合并状态](https://github.com/uukuguy/capstone/pull/21) | 阿里北京ACR/uukuguy为默认公开拉取源，GHCR可选备用；只落实设计决定，不创建仓库、构建或上传镜像；镜像构成/体积/架构继续讨论 |

## 全部分支进展

分支refactor/gateway-dynamic-bindings最终受检40c4c2e4，PR81已合入61ec56c6；精简CI及local-dev规范重建通过，目录及视图协议、真实任务通过，渲染和性能未接受。分支已验证合入，本地及远端分支已关闭；不声明人工渲染或性能接受。

当前实际dev HEAD为f1e6e9fd，PR70控制收口已合入，文档CI通过1分35秒。PR69固定产品基线bcd1a5ad及其CI通过记录保留。远端功能/文档分支关闭，保留工作树已快进f1，运行ed0c5ff2与业务验收214c2e23不变。

此表给现存分支分类；展示时与实际 Git heads 核对，未知分支显示待登记。archive 是保留的实现或资料，不等于四条永久开发主线。

| 分支 | 类型 | 关键进展 | 下一步 | 功能包 |
| --- | --- | --- | --- | --- |
| docs/dev-alignment-1222 | 控制记录 | 合入 dev 后关闭。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| chore/align-dev-1222 | #816 | 已合入 dev。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| chore/lean-dev-ci-1222 | #815 | 已合入 dev。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| feat/admin-personal-workspace-1222 | #814 | 已合入 dev。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| feat/national-case-workbench-1222 | 618340180 | 仅本地归档，等待独立验收。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| experiment/progressive-ppt-guide | 1da0c1198 | 核心机制已合入，保留旧实验。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/gateway-history-1221 | e510af8a1 | 保留 gateway-history。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/gateway-session-scope-1221 | e510af8a1 | 保留 gateway-history。 | [收口记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/work-wake-activation-limits-20261219 | 已归档 | 多轮复核 3ffd04e3b，未验收，保留 work-review。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/dky3-delivery-1221 | 已归档 | 原交付 6fd9564c1，保留历史来源。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/reader-delivery-1221 | 已关闭 | `fff758bd2` 回流修复。 | #807 合入 dev。 | shared-agent |
| docs/delivery-receipts-1221 | 已合入 dev | #808 合入 6578009c4，记录部署核验及恢复导入修正。 | 保留部署源不变。 | shared-agent |
| docs/attachment-replay-1221 | 已关闭 | #809 合入 e52d0a9c3，原附件复跑和独立复算。 | 保留未通过项。 | shared-agent |
| fix/dky3-inline-bold-1221 | 已归档 | 加粗修正 8553dee82，保留 canary。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| docs/inline-bold-1221 | 已关闭 | #810 合入 30072656c。 | 三区指向 8553dee82。 | shared-agent |
| research/reasoning-execution-1221 | 已合入 dev | #811 将 `ce0fd7f2f` 合入 `aab19b7de`。[验证记录](../reviews/2026-12-22-harness-verification.md) | 隔离运行环境已停，保留原只读回放与恢复资料。 | shared-agent |
| integration/harness-dev-1222 | 已归档 | 开发环境 c29c0417e，已通过 #816 回流，保留运行目录。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/work-lifecycle-typing-1222 | 已合入 dev | #812 将 `62abedfc8` 合入 `03c175c88`。静态检查无错误。 | 内核测试与重放已验证。 | shared-agent |
| hotfix/stable-xml-1223 | 已归档 | 三区稳定版 e812f6d2f，恢复标签 archive/20261223/stable-delivery-e812f6d2f。 | [验证](JOURNAL.md) | shared-agent |
| fix/xml-resource-preview-1223 | 已合入 dev | #830 合入 802f1cc7c。 | [回流](https://github.com/uukuguy/capstone/pull/830) | shared-agent |
| docs/stable-delivery-1223 | dev 状态同步 | 核对部署来源和图后合入 dev。 | [记录](JOURNAL.md) | shared-agent |
| feat/admin-workspace-stable-1222 | 已归档 | 稳定版 5ec09ed5a，单项部署完成，通用实现见 #814。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/deployed-revision-1222 | 已归档 | 版本显示已通过 #813 回流。 | [恢复记录](../reviews/2026-12-22-dev-alignment.md) | shared-agent |
| fix/dky3-autonomous-work-1220 | 部署检查 | 内网配置与防回归检查 `43950ba27`。 | 已通过 #802 合入 dev 并关闭。 | shared-agent |
| fix/dky3-executor-generation-1220 | 部署检查 | 启动顺序与运行开关检查 `f167ee636`。 | 已通过 #803 合入 dev 并关闭。 | shared-agent |
| fix/dky3-release-gate-1220 | 部署检查 | 统一发布入口 `0ae3dc20c`。三端只读检查与开发版真实任务通过。 | 已通过 #804 合入并关闭。下一次获准部署验证真实切换与回退。 | shared-agent |
| fix/dky3-reader-gate-1220 | 发布检查 | `f287519a7` 验证历史与执行记录接口。 | 经 PR 到 dev。页面登录后呈现待独立核对。 | shared-agent |
| docs/dky3-dev-verification-1220 | 控制记录 | 仅登记部署与实测。 | 经文档 PR 到 dev，核对控制图后关闭。 | shared-agent |
| fix/gateway-decision-context | 已关闭 | `df35c8885` 经 #737 合入 dev，树一致。 | 无剩余动作 | shared-agent |
| fix/gateway-reference-preflight | 已关闭 | `d3024b099` 经 #738 合入 dev，树一致。 | 无剩余动作 | shared-agent |
| fix/atlas-observations | 已关闭 | `41ab5e928` 经 #736 合入 dev，树一致。 | 无剩余动作 | shared-agent |
| experiment/cognitive-state | 已关闭 | `dd8a8a2d5` 经 #756 合入 `8dd4609ae`。79 项测试与 12 条认知回放。远端类型检查报 143 项。 | 已关闭 | shared-agent |
| feat/autonomous-work | 已关闭 | `9de7e5eef` 经 #757 合入 `4738cabcd`。40 项内核工作与分层测试通过。 | 已关闭 | shared-agent |
| feat/work-harness | 已关闭 | `e55f24263` 经 #758 合入 `ba8519921`。原生接入与授权接续。 | 已关闭 | shared-agent |
| feat/work-validation | 已关闭 | `213c10aa6` 经 #759 合入 `6c23f130a`。恢复可重读的观察索引。 | 已关闭 | shared-agent |
| feat/work-continuity | 已关闭 | `a61bc87f4` 经 #760 合入 `a6355070f`。嵌套观察与工作材料。 | 已关闭 | shared-agent |
| feat/work-actions | 已关闭 | `834ead3b2` 经 #761 合入 `4a9c3a3db`。业务判断依据与按回执接续。 | 已关闭 | shared-agent |
| feat/work-review | 已关闭 | `e20531c98` 经 #762 合入 `24b766e7a`。以新材料和执行限制生成决策视图。 | 已关闭 | shared-agent |
| feat/work-correction | 已关闭 | `a7527e09b` 经 #763 合入 `b36c55889`。改令后重核独立成果。 | 已关闭 | shared-agent |
| feat/work-decisions（#764） | 已关闭 | `aa6976901` 经 #764 合入 `12b445054`。同轮交接判断与依据。 | 已关闭 | shared-agent |
| feat/work-bindings | 已关闭 | `47abab0ea` 经 #765 合入 `a0087372b`。核验后交接原请求。 | 已关闭 | shared-agent |
| feat/work-convergence | 已关闭 | `fc9b51a9f` 经 #766 合入 `ad3ee9fd7`。按原件判断重复检查。 | 已关闭 | shared-agent |
| feat/work-updates | 已关闭 | `7d3dd0aa5` 经 #767 合入 `ee99e2b95`。核准后发布关键进展。 | 已关闭 | shared-agent |
| feat/reader-progress | 已关闭 | `fbb52727f` 经 #768 合入 `f61fc4d6e`。主会话保留关键进展。 | 已关闭 | shared-agent |
| feat/work-affordances | 已关闭 | `ae92d3420` 经 #769 合入 `7ba217d37`。从原件生成读取位置和可选执行请求。 | 已关闭 | shared-agent |
| feat/alignment-choice | 已关闭 | `fdd49f164` 经 #770 合入 `cf46750cf`。核对重大分歧的用户选择。 | 已关闭 | shared-agent |
| feat/work-objectives | 已关闭 | `d9ca5b116` 经 #771 合入 `51a09f602`。关联读取合并唤醒与确认接续。 | 已关闭 | shared-agent |
| feat/work-coverage | 已关闭 | `eca4c2012` 经 #772 合入 `f9c3b88c9`。交付问题、关联原件与同轮判断。 | 已关闭 | shared-agent |
| feat/work-decisions | 已关闭 | `10d3d92ad` 经 #773 合入 `b36fcc1c3`。把正式交付和判断放在一次决策中。 | 已关闭 | shared-agent |
| feat/work-resume-grants | 已关闭 | `5ae52079a` 经 #774 合入 `5f95e1068`。跨会话交接核验与首份读取进展。 | 已关闭 | shared-agent |
| fix/work-handoff-runtime | 已关闭 | `165061f7c` 经 #775 合入 `db5853eb7`。隔离执行器独立核验交接。 | 已关闭 | shared-agent |
| feat/work-capability-view | 已关闭 | `a0a9ec8a6` 经 #776 合入 `5b9b65897`。把授权能力用途与适用条件纳入决策视图。 | 已关闭 | shared-agent |
| feat/work-issued-jobs | 已关闭 | `cdd78d334` 经 #777 合入 `3ebcf5354`。按选择接续同源异名状态查询。 | 已关闭 | shared-agent |
| fix/work-review-delivery | 已关闭 | `78627b851` 经 #778 合入 `ee51df913`。区分已读取和本轮可见的材料。 | 已关闭 | shared-agent |
| feat/work-verified-sets | 已关闭 | `11bc25a04` 经 #779 合入 `e5f97bdf4`。同一决策内核对返回集合。 | 已关闭 | shared-agent |
| fix/work-typed-findings | 已关闭 | `17741bea9` 经 #780 合入 `471446f84`。正式交付前核验带编号的判断。 | 已关闭 | shared-agent |
| feat/work-alignment-preference | 已关闭 | `def3d7fed` 经 #781 合入 `491cd9eff`。按会话保留显式关闭协作对齐的选择。 | 已关闭 | shared-agent |
| feat/work-source-support | 已关闭 | `df4353c32` 经 #782 合入 `ea0cb3605`。判断依据适用范围。 | 已关闭 | shared-agent |
| feat/work-wake-control | 已关闭 | `e26864431` 经 #783 合入 `cee5e3204`。局部决策与条件等待。 | 已关闭 | shared-agent |
| feat/work-dispatch-fence | 已关闭 | `6a2f8fced` 经 #784 合入 `3c70ff66a`。主模型发送前确认。 | 已关闭 | shared-agent |
| feat/work-independent-progress | 已关闭 | `82b3f616c` 经 #785 合入 `0d73b43c3`。局部推理期间的独立执行。 | 已关闭 | shared-agent |
| feat/work-recovery-guard | 已关闭 | `3c9a4a322` 经 #786 合入 `417ad606b`。更正与交接中的未决操作核对。 | 已关闭 | shared-agent |
| fix/work-decision-readiness | 已关闭 | `b1315a49f` 经 #787 合入 `9e27aeeff`。补救路径可执行性与在途保护。 | 已关闭 | shared-agent |
| fix/work-repair-progress | 已关闭 | `bd57f7620` 经 #788 合入 `90a616fd7`。按工作进展控制纠错与受限交付。 | 已关闭 | shared-agent |
| fix/work-reused-decisions | 已关闭 | `82e023a70` 经 #789 合入 `580a5570e`。复用回执和异常优先级。 | 已关闭 | shared-agent |
| fix/product-source-badge | 已关闭 | `a4838ed62` 经 #794 合入 `de180f7e9`，源码指纹比对。 | 核对开发环境。 | shared-agent |
| fix/work-decision-closure | 已关闭 | `1d587d653` 经 #793 合入 `c2c0a6f76`，按状态展示动作。 | 跟踪未取数和未解除的限制。 | shared-agent |
| fix/work-native-observations | 已关闭 | `3d0284d65` 经 #790 合入 `a306731b0`。工作区访问限制与诊断分离。 | 已关闭 | shared-agent |
| docs/work-control-verification | 合入后关闭 | shared-agent → dev。汇总至 #790 的[控制验收及边界](../reviews/2026-12-18-work-runtime.md)，核对部署来源和恢复记录。 | 仅控制记录。合入后在 dev 刷新实时图并关闭临时分支。 | shared-agent |
| experiment/state-wake | shared-agent → dev | `6834b6993` 状态调度与指令去重。61 项测试、6 条实模轨迹。 | PR #755 已合入，分支已关闭。 | shared-agent |
| experiment/alignment-dialogue | shared-agent → dev | `f49273ea9` 主会话关键进展、纠偏与手动确认。四项测试，桌面与窄屏回放。 | PR #754 已合入，分支已关闭。 | shared-agent |
| experiment/intent-loop | shared-agent → dev | `116258143` 自然语言委托和跨进程回放，46 项测试通过。 | PR #753 已合入，分支已关闭。 | shared-agent |
| experiment/grid-loop | shared-agent → dev | `3610f5a08` 电网实验，32 项测试和真实求解回放。 | PR #752 已合入，分支已关闭。 | shared-agent |
| experiment/long-work | shared-agent → dev | `bcaed119c` 长任务实验与回放，26 项测试通过。 | PR #751 已合入，分支已关闭。 | shared-agent |
| experiment/state-loop | shared-agent → dev | `689ee14fe` 独立循环，四组实验与 16 项测试。 | PR #750 已合入，分支已关闭。 | shared-agent |
| test/decision-replay | shared-agent → dev | `104fe1942` 脱敏只读回放与受控模型对照。 | PR #749 已合入，分支已关闭。 | shared-agent |
| docs/decision-execution | shared-agent → dev | PR #748 已合入，来源 a6610c372。 | 已关闭。 | shared-agent |
| revert/agent-turns | shared-agent → dev | PR #747 已合入，来源 de339ad70。 | 已关闭。本机已重建。 | shared-agent |
| fix/preserve-discovery | shared-agent → dev | PR #745 已合入，来源 b47f3cced 与合入树一致。 | 已关闭。保留性能差距。 | shared-agent |
| fix/receipt-paths | shared-agent → dev | PR #744 已合入，来源 bc374a761 与合入树一致。 | 已关闭。限定成本复测。 | shared-agent |
| fix/adaptive-projection | shared-agent → dev | PR #743 已合入，来源 c3fb1e5ce 与合入树一致。 | 已关闭。按实际模型输入复核。 | shared-agent |
| fix/turn-history | shared-agent → dev | PR #742 已合入，来源 7f7075c40 与合入树一致。 | 已关闭。跟踪真实会话。 | shared-agent |
| perf/agent-turns | shared-agent → dev | PR #741 已合入，来源 9fb140cdb 与合入树一致。 | 已关闭。跟踪三轮验收结果。 | shared-agent |
| docs/turns-validation | shared-agent → dev | 记录耗时、取数正确性和本机部署。 | 核对图与 dev 并关闭。 | shared-agent |
| docs/atlas-regression | shared-agent → dev | 本机三轮回归、控制图与验收边界。 | 合入后核对 dev 图并关闭 | shared-agent |
| perf/preview-compact-and-compose-validation | 预览与组合修复，已合入 dev 并关闭 | PR #733 合入 `8f92fde33`（Node 91/91、Pytest 179/32 跳过、`test_ci_scope.py` 152 全通），`local-dev` 与 `dky3-dev` 部署及冒烟通过。 | 等待 `data-gateway` 侧同步收敛只读注解与试查载荷后复测 | shared-agent |
| docs/record-169ab34a9-rollout-20261217 | 部署记录，已合入 dev 并关闭 | PR #732 合入 `3ca96881e`（macOS `docs` 39s 通过）。 | 无剩余动作 | shared-agent |
| perf/slim-verify-setup-exclusions-20261217 | CI 门禁治理，已合入 dev 并关闭 | PR #731 合入 `58e6b9317`，轻量门禁跳过冗余 `make setup`/`install-pi`/`doctor`（macOS `governance` 34s 通过）。 | 无剩余动作 | shared-agent |
| perf/gateway-execution-tuning-20261217 | Capstone Agent 调优，已合入 dev 并关闭 | PR #730 合入 `169ab34a9`（Node 89/89、Pytest 263/32 跳过、macOS `thin-context` 6m24s 通过）。 | `dky3-canary` 与 `dky3-stable` 留守 `77becf9d2` 待推进；`data-gateway` 需同步放开 `readOnlyHint` | shared-agent |
| docs/harvest-20261217 | 状态收割与归档，已合入 dev 并关闭 | PR #729 合入 `7ef614bda`，归档 7 文件及 `2026-08..2026-10` 日志，精简 `INDEX.md`。 | 无剩余动作 | shared-agent |
| docs/align-status-post-pr727-20261217 | 状态对齐，已合入 dev 并关闭 | PR #728 合入 `d25da703b`（macOS `docs` 51s 通过）。 | 无剩余动作 | shared-agent |
| feat/fast-intranet-build-and-ci-slim | 部署工具与 CI 瘦身，已合入 dev 并关闭 | PR #727 合入 `a7c449a45`，受检 `c2aef6d46`（macOS `intranet-deploy` 1m49s 通过）。 | 按需使用 `incremental_build.py` 推进内网增量发布 | shared-agent |
| docs/model-stream-abort-rollout-20261217 | Capstone 部署回执，已合入 dev 并关闭 | PR #726 合入 `ef6b17d4f`，记录 PR #725 本机与 `dky3-dev` 验证。 | 无剩余动作 | shared-agent |
| fix/model-stream-abort-recovery-20261217 | Capstone Agent 与 App，已合入 dev 并关闭 | PR #725 合入 `5511bff40`，受检 `2f0546254`（macOS `failure-delivery` 4m39s 通过）。 | `dky3-canary` 与 `dky3-stable` 留守 `77becf9d2` 待推进 | shared-agent |
| docs/dky3-on-demand-history-rollout | Capstone 部署回执，已合入 dev 并关闭 | PR #724 合入 `c90a898cb`，记录 `77becf9d2` 四个入口与稳定样本验收。 | 无剩余动作 | shared-agent |
| fix/read-past-attachment-pages | Capstone App，已合入 dev 并关闭 | PR #722 合入 `77becf9d2`。读取附件页和执行明细期间保持消息顺序 | 运行证据见实测 | shared-agent |
| fix/lazy-conversation-history | Capstone App 与 Thread API，已合入 dev 并关闭 | PR #721 合入 `98767aa88`。旧接口浏览器复验及新接口定向测试通过 | 按需读取范围见实测 | shared-agent |
| fix/progressive-history-reading | capstone-app，已合入 dev 并关闭 | PR #719 合入 `5b4938603`。受控慢页、主动定位与顺序检查通过 | 保留当前原始事件分页合同 | shared-agent |
| fix/full-conversation-history | capstone-app，已合入 dev 并关闭 | PR #717 合入 `05c356765`。完整历史、正文顺序和滚动检查通过 | 长样本的网络分页仍占主要时间 | shared-agent |
| fix/thread-open-round2 | capstone-app，已合入 dev 并关闭 | PR #715 合入 `48bf52344`，本机和 macOS 定向门禁通过 | 进一步细分富文本、消息组件及布局提交 | shared-agent |
| feat/browser-debug-investigations | 已合入 dev，保留脏工作树 | PR273 合入 fb566e2e | 保护未提交的独立源码试验和日志 | shared-agent |
| fix/mission-review-settlement | 执行连续性，已合入 dev 并关闭分支 | PR241 合入 6aff8519；本机与 macOS 专项门禁通过 | 5174 原部分结论、下载及续作入口通过 | execution-continuity |
| fix/mission-review-runtime | 执行连续性，已合入 dev 并关闭分支 | PR240 合入 6ce41c9c，本机与 macOS 定向门禁通过，原 Mission 跨重建复盘已运行并保存部分结论 | 继续交付界面状态由 PR241 修复 | execution-continuity |
| fix/mission-terminal-recovery | 执行连续性，已合入 dev 并关闭分支 | PR239 合入 001f1b29，本机和 CI 专项门禁通过 | 新 Mission 完整交付已验，原 Mission 复盘兼容性由 PR240 修复 | execution-continuity |
| feat/mission-origin-goal | 执行连续性，已合入 dev 并关闭分支 | PR238 合入 73b4b160；5174 主会话两轮执行及页面标签已核对 | 结算异常由 PR239 修复 | execution-continuity |
| fix/execution-continuity-remediation | 执行连续性，已合入 dev | PR235 合入 e285d240；受检 faa11010，定向 macOS CI 通过 | 本机重建及真实会话复验 | execution-continuity |
| fix/local-dev-port-5174 | 本地开发，已合入 dev | 08d2fec9 通过定向 macOS CI；PR234 合入 d2cd6b75 | 来源已核对，保留部署镜像来源记录 | local-dev |
| fix/harness-reference-continuity-20261118 | Harness，目标 dev | 96b131ae 本机真实验收，ab387573 定向门禁；PR152 审核中 | macOS CI 通过后合入 dev | harness-reference-continuity |
| feat/durable-instruction-admission-20261118 | PR140已合dev并关闭来源分支 | 受检c2526df3，合并38a9e77f；定向CI与实际本机通过 | 保留有限回执；Mission由独立工作包接续 | shared-agent |
| feat/mission-foundation-20261118 | capstone-control/agent/App，目标dev38a9e77f | 941afaee及同一指令真实闭环通过；91Control/485后端/94App通过 | 定向CI/PR集成后验证实际5173；最终自身回执由忽略目录结算 | shared-agent |
| feat/execution-details-20261117 | PR138已合入并关闭 | f1c4dc57；189App/类型与143范围通过；最终规范重建及5174复验通过 | 完成本机复验与定向集成门禁；后续为持久指令接纳 | shared-agent |
| docs/conversation-intervention-20261117 | capstone-app设计依赖，目标dev | 2fbcd9e8，已包含于实施分支 | 随实施分支集成，保留根工作区恢复草稿 | shared-agent |
| feat/control-runtime-views-20261117 | PR137已合并并关闭来源分支 | 受检9e39bb85，合并4e81c5f6，CI44100341776通过 | 实际5173重建及原会话/文件验收通过 | shared-agent |
| feat/control-events-20261117 | PR136已合并并关闭来源分支 | 受检41db18f5，合并dc6ada7b；CI44080297410通过135秒 | 实际dev重建/六旧目标只读接口通过；云端/demo不变 | shared-agent |
| feat/control-task-board-20261117 | PR135已合入并关闭来源分支 | 产品3ff3f515、受检5ad60982、合并a7fb27d4；macOS CI通过 | 实际5173重建/真实目标及原会话验收通过；云端/demo不变 | shared-agent |
| docs/compatible-session-closeout-20261117 | capstone-app兼容恢复验收收口，目标dev6714d223 | PR133/macOS CI通过；实际5173自动恢复历史，快照与置顶不变 | 仅完成验收/台账/图的聚焦文档PR；最终自身合并回执放忽略目录，不再启动产品变更 | shared-agent |
| feat/agent-goal-mode-20261116 | PR125已合入，来源分支已关闭 | 产品9dd95faf、受检edd782b6、合并4f511d46；macOS CI43909552457通过 | 实际dev规范重建和5173恢复通过；后续阶段二归独立工作包 | shared-agent |
| fix/durable-session-pins-20261116 | PR124已合入，来源分支已关闭 | 产品981ddc3d，合并4834ebe3；原10个置顶在后续重建保留 | 保留恢复引用，不作为活动分支 | shared-agent |
| feat/recoverable-long-tasks-20261116 | PR121已合入dev并关闭来源分支 | capstone-agent/harness；受检55687333，合并00999b8a，产品40ddb637 | CI43839482466通过240秒；恢复引用及脏文件已保存，实际dev续作与刷新通过 | shared-agent |
| docs/recoverable-long-task-closeout-20261116 | PR122已合入dev并关闭来源分支 | capstone-agent/harness；受检f7eb9f7b，控制合并2cc689af，运行来源00999b8a | 单独获批macOS docs CI43845523515通过62秒；验收/控制已合入，最后自身回执与图快照保留在实际dev | shared-agent |
| fix/project-control-clean-closeout-20261116 | 控制工具干净收口交付；状态按实际Git/PR核对 | project-control tooling；目标dev；只含控制工具、测试与原9个文档，运行来源00999b8a不变 | 接受边界为获批PR合入、分支退役、两工作区干净、--live显示实际HEAD；最终自身回执在忽略目录，不再修改跟踪文件记录自身 | shared-agent |
| fix/worker-interruption-products-20261115 | 文件恢复已合入dev；PR120 | capstone-agent所有；f0976baf；116定向/123分类；真实worker丢失后原字节恢复与刷新通过 | CI43806396571通过116秒；dev44abf3c5；自动native停止仍未解决 | shared-agent |
| docs/harness-cancellation-acceptance-20261115 | PR119已合入并关闭 | shared-agent所有；受检0e1fb9f2、合并fffc881e；获批macOS docs CI43723280469通过111秒 | 实际dev同步；恢复bcde2615保留，工作树detached同步；worker崩溃验收仍独立 | shared-agent |
| docs/historical-input-closeout-20261115 | PR118已合入并关闭 | 所有者shared-agent；受检1250ac71、合并d718050c；获批macOS docs CI43708007107通过125秒 | 实际dev已同步；来源分支关闭，恢复69739de9保留；最终图按实际HEAD刷新 | shared-agent |
| feat/historical-input-receipts-20261115 | PR117已合入并关闭 | 所有者capstone-agent/capstone-app；受检6625c0bb，合并5798dad6；唯一获批macOS CI43704515136通过149秒 | 本地/远端来源分支关闭；恢复52561c4c保留；文档收口另列 | shared-agent |
| docs/resource-range-closeout-20261115 | PR116已合入并关闭 | 所有者shared-agent；受检9d50ac5d，合并e0fc951e；仅验收/控制记录，产品内容不变 | macOS docs CI43689071826通过77秒；远端/本地分支关闭，恢复工作树detached同步e0fc951e，stash81edb811保留 | shared-agent |
| feat/resource-range-reads-20261115 | PR115已合入并关闭 | 所有者capstone-agent/capstone-app；受检6f5605d4，合并f185c080，原产品21b8f7c8 | 远端及本地分支关闭；恢复工作树转文档收口分支，stashc63a3fc1保留 | shared-agent |
| research/resource-range-design-20261115 | 已交付设计依赖并关闭 | 所有者capstone-agent/capstone-app；用户确认d4814039，已随PR115进入dev | 本地设计分支关闭，精确设计来源可由合并历史恢复 | shared-agent |
| docs/result-row-closeout-20261115 | PR114合入后已关闭 | 受检ffc35a20，合并51fc1cc1；文档CI43678586237通过130秒；所有者capstone-agent/capstone-app，目标dev完成 | 回执stash554673f2与原始恢复资料保留；非活动交付 | shared-agent |
| feat/result-row-selection-20261115 | PR113合入后已关闭 | 受检acc3bd30，产品419b07b8，dev合并dc2aa71a；CI通过212秒，原远端实现引用已删除 | 恢复工作树detached dc2aa71a；草稿stash42b8f54f/0f46f231保留，非活动实现 | shared-agent |
| docs/result-row-selection-design-20261115 | 设计已接受并关闭 | a4c71edb已通过PR113进入dev；所有者capstone-agent/capstone-app，目标dev完成 | 设计/计划保留在dev，后续只在新工作包启动实现 | shared-agent |
| feat/product-comparison-adoption-20261114 | PR111已合入；目标dev已接受 | 受检7e57641f，合并c6167e5e；CI43613326116通过139秒；独立复审无阻塞 | 保留工作树未提交回执；不再作为活动实现 | shared-agent |
| research/capstone-app-workspace-20261114 | 已合并的恢复来源 | PR109已合入ae0761d1，PR110收口已合入5f33f21c；运行来源a65b35b6 | 保留未提交回执及恢复资料，不作活动交付 | shared-agent |
| archive/branch-ownership-20261114/uukuguy/ppt-template-library-20261110 | 已承接的历史实现 | 81dd3652；PPT及直接调用方已由PR104合入 | 原SHA/远端恢复标签与8个未提交文档保留，非活动研发 | shared-agent |
| uukuguy/investigation-skills-20261108 | PR100合入后已关闭 | 精确受检a1978ffb，远端dev合并d7358eac；恢复工作区保留 | IG1与业务效率接受仍开放；非远端部署 | shared-agent |
| uukuguy/presentation-templates-20261108 | 已归档，不再作为活动研发分支 | 原源cadc2f3a；archive/branch-ownership-20261114/uukuguy/presentation-templates-20261108 | 8个运行/测试文件与dev相同；余下模板工作归20261110候选 | shared-agent |
| feat/gateway-contract-context-reuse-20261107 | 已合入并关闭本地分支 | 7ea164de经PR100进入dev；恢复工作区保留 | 不再作为活动实现；既有性能限制保留 | shared-agent |
| fix/capacity-lock-wake-20261103 | 已合并关闭 | PR92合7ad2529a；来源8dd51d0b，受检eca9913d | 100项本机与批准的定向CI通过；保留恢复材料，远端部署不变 | shared-agent |
| fix/conversation-typography-20261103 | 已合并关闭 | PR93合6c55e6ee；来源2148db14，受检3e8625f5 | 已批准的macOS App CI通过；保留恢复材料，远端部署不变 | shared-agent |
| feat/execution-capacity-20261103 | 已合并关闭 | PR91合c3a0c472；产品b7dd440c，受检f8e23ab3 | 定向CI、实际dev与页面验收通过；保留恢复材料，云端/内网未更新 | shared-agent |
| fix/gateway-auto-negotiation-20261106 | 已合并关闭 | PR98合9689c434；受检9b4c0a86；本机运行9773fca6 | macOS2分43秒通过；分段复验见回执，精确能力上下文跨指令复用待优化 | shared-agent |
| fix/gateway-entry-startup | 当前启动修正，未push | 565802f9从c282dc8f分出，首轮激活已准入网关入口，业务工具按需加载；159Python/32跳过、14JS、真实SDK及类型通过，独立复核清楚 | 同一源码与控制PR一次push，待CI和合入后规范重建及可见标签页验证；未部署 | shared-agent |
| docs/gateway-dynamic-closeout（本地与远端已关闭） | 文档已合入，本地与远端已关闭 | PR82合并c282dc8f，文档专项2分42秒通过 | 本地与远端分支已关闭，工作树detach至origin/devc282dc8f；保留恢复引用，最终HEAD快照不形成提交循环 | shared-agent |
| refactor/gateway-dynamic-bindings（本地与远端已关闭） | 已验证合入，本地及远端分支已关闭 | 40c4c2e4通过精简CI，PR81合入61ec56c6；local-dev规范重建通过，目录及视图协议、真实任务通过，渲染和性能未接受 | 本地协议及真实任务通过，分支已实际关闭，工作树转docs/gateway-dynamic-closeout保留；不声明人工渲染或性能接受 | shared-agent |
| feat/unified-agent-loop | 已归档，不再作为活动研发分支 | 原源de648f58；archive/branch-ownership-20261114/feat/unified-agent-loop | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| feat/purpose-electrical-diagrams | 已归档，不再作为活动研发分支 | 原源f9010be5；archive/branch-ownership-20261114/feat/purpose-electrical-diagrams | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| feat/gateway-electrical-views | 已归档，不再作为活动研发分支 | 原源f1e6e9fd；archive/branch-ownership-20261114/feat/gateway-electrical-views | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| fix/gateway-failure-diagnostics | 已归档，不再作为活动研发分支 | 原源f397fbef；archive/branch-ownership-20261114/fix/gateway-failure-diagnostics | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| feat/streamed-thinking（已关闭远程分支） | 历史已合入来源 | PR62合入364aa6e9；受检80c，macOS40220567507与独立复核通过，App内容0dc在实际根工作树验证 | 已合入；初始化工作树暂留供下一工作包使用，不代表活跃未合入功能，cloud/demo不变 | shared-agent |
| feat/grid-scale-view（本地与远程已关闭） | 历史已合入来源 | PR64合入78f81e66；受检44e8eca2，macOS40232655933及主入口通过 | 功能归dev；初始化工作树脱离分支并保留运行数据/文档恢复副本，5175已停，不更新cloud/demo | model-decision |
| feat/unified-conversation-diagnostics | 历史已合入来源 | PR60合入6f9ca536；受检9367fc2b及定向CI40201683198通过；运行afe，84文件对6f匹配，真实Stop和诊断恢复通过 | 当前工作归dev；原失败、恢复依据和89秒效率缺口保留，cloud/demo不变 | shared-agent |
| docs/unified-conversation-dev-closeout | 历史已合入来源 | PR61合入77109781，文档CI40203874616通过83秒；版本登记、索引及图收尾完成，运行源码不变 | 本轮关闭；最终实际HEAD快照保留未提交，避免自哈希循环，不另开PR | shared-agent |
| feat/enterprise-data-gateway | 已合入来源，按合并记录关闭 | PR58合入48da021b；运行22e61786规范重建，真实双轮、数值、UID拒读及产物恢复通过 | 当前开发来源为dev；原提交可由合并历史恢复，大图、统一会话及模型计算后置 | enterprise-data |
| feat/user-local-offline | 已合入交付来源 | 精确7c包曾交付后撤回，现不可交付；PR #27正常合入37529ef，来源双CI通过 | 保留归档与原SHA，root dev快进/规范重建单列；业务失败和未跑样例继续验证，不覆盖已交付包 | dev-trial |
| fix/user-local-network-view | 已合入运行修复来源 | c638受检，PR #28双平台CI通过后正常合入f300d1f；root dev已快进，packages一致 | local-dev规范重建及真实身份核验已通过；e2归档未升级，19173/demo/cloud不变；回答算术和source建模投影边界保留 | autonomous |
| refs/archive/20261015/feat-dev-trial-deployment | 已合并实施恢复引用 | 380ede4受检，PR #22合入7832134；本地/远端实施分支已关闭；最终公开镜像/包及安装入口验收通过 | 保存原验收目录、私有状态与卷；用户业务试用待反馈 | dev-trial |
| main | 当前研发快照 | PR95合入22cd1728，注释tag已创建 | 用户授权轻量例外；三套dev已更新，不作双平台发布接受 | main |
| milestone/offline-selection-mode-20261103 | 已合并关闭 | PR90合入dev f7d40163；修复来源01732906及d599331f | 获批macOS CI41579803266通过212项/3跳过，33秒；部署不变 | shared-agent |
| feat/work-research-identity（已关闭） | 共同基座Task 2已合入来源 | 055a335f组件实现及08556cc2 CI分层通过双平台检查；PR #41合入85b6706f | dev继续生产Profile/v2前端接入 | shared-agent |
| feat/thread-version-negotiation（已关闭） | 共同基座协议准备已合入来源 | 2d3f86c6/a2efb791通过本地与双平台CI；PR #44合入32f18d24 | v1协商及升级恢复；v2/无模型入口未实现 | shared-agent |
| feat/shared-execution-baseline（已关闭） | 共同基座Task 1已合入来源 | 62f44366执行接缝与711f06a8回执通过双平台CI，PR #36合入d8fe6e27 | dev继续Task 2；来源提交保留在合并历史 | shared-agent |
| feat/business-analysis | 已归档，不再作为活动研发分支 | 原源45913f1c；archive/branch-ownership-20261114/feat/business-analysis | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | business-analysis |
| feat/model-decision | 已归档，不再作为活动研发分支 | 原源00a8cd85；archive/branch-ownership-20261114/feat/model-decision | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| feat/application-pack-selection（已关闭） | 共同基座按需装配已合入来源 | 20226bf0实现、cb08ef92限定CI；PR #46合入9eb84a34 | native/authority准备通过；生产Profile/v2前端及持续执行待实现 | shared-agent |
| feat/work-attempt-binding | 已归档，不再作为活动研发分支 | 原源c9e57152；archive/branch-ownership-20261114/feat/work-attempt-binding | 旧UI撤回、PR50已关闭；当前Work/native归dev；不得整体合并旧候选 | shared-agent |
| feat/thread-work-context（已关闭） | 共同基座Work账本已合入来源 | e58ef9a4实现与复用修正；PR #48合入d86cc4ef | v2/无模型任务保存入口；生产Claim/Profile与持续执行仍待实现 | shared-agent |
| dev | 当前集成所有者 | 自主工作已接入正式 Pi 入口。模型选择业务路径，宿主按当前授权和依赖执行。 | 按八项验收保留业务质量和长期接手的开放边界。默认模式不变。 | shared-agent |
| docs/dev-baseline-control | 收口状态同步 | 从接受的dev50d8ebc建立；登记B2标签、分支关闭与研究实施起点 | 仅文档和控制图，轻量检查后集成dev | main |
| feat/research-model | 已归档，不再作为活动研发分支 | 原源275dc00f；archive/branch-ownership-20261114/feat/research-model | 只有设计文档，R1未实现；归dev研究待办，实施时从当前dev新建切片 | research |
| recovery/autonomous-agent-merged-faa6af9 | 已合并分支的本地恢复引用 | 原feat/autonomous-agent已通过PR #18合入dev faa6af9；保留2b6ae7b与原工作树全部未提交文档和运行数据；远端已合并分支关闭 | 非在研分支；后续从dev推进，科学与交互验收仍开放 | autonomous |
| recovery/dev-control-pre-faa6af9 | 旧dev控制文档恢复引用 | 9472edf及2411210两项未推送文档提交保留；改动快照与stash另存 | 不作为运行来源；保留至文档整合完成 | main |
| docs/dev-integration-closeout | 文档入dev收尾 | PR #19对齐控制图、部署/验收及设计审计记录，保存所有剩余根工作区文档 | 门禁通过后合入并关闭；运行来源不变 | main |
| docs/capstone-cli-dev-trial-design | CLI部署讨论记录 | 用户本地临时dev试用；Linux/macOS优先、Windows目标兼容；pip/npm及脚本入口写入统一CLI设计 | 仅文档，安装包、脚本及部署工件未实现；按文档门禁接入dev | main |
| docs/aliyun-default-trial-registry | 默认镜像仓库决定 | 用户已确认阿里北京ACR/uukuguy公开拉取为缺省，GHCR可选备用；只记录设计，不构建/发布镜像 | 文档门禁后接入dev；镜像构成、体积和架构仍在讨论 | main |
| fix/deployment-answer-acceptance | 已归档，不再作为活动研发分支 | 原源42a647bf；archive/branch-ownership-20261114/fix/deployment-answer-acceptance | 原回答增强已撤回；只保留精确历史，不作为活动研发或验收通过版本 | shared-agent |
| fix/stable-route-recovery | 已合入并关闭 | PR14源bc08169合入dev6ff7094；本地及远端引用关闭，refs/archive/20261012/fix-stable-route-recovery保存精确源 | 代码继续在dev维护；原七轮业务失败及新普通误路由保留，不重启撤回的任务闭环实现 | answers |
| fix/deployment-answer-acceptance | 已归档，不再作为活动研发分支 | 原源42a647bf；archive/branch-ownership-20261114/fix/deployment-answer-acceptance | 原回答增强已撤回；只保留精确历史，不作为活动研发或验收通过版本 | shared-agent |
| improve/run-process-window | 已归档，不再作为活动研发分支 | 原源22acf1bb；archive/branch-ownership-20261114/improve/run-process-window | 补丁等价已在dev；不另开界面研发线 | shared-agent |
| improve/issue-4-active-recovery | 已归档，不再作为活动研发分支 | 原源c3b78bc1；archive/branch-ownership-20261114/improve/issue-4-active-recovery | 无独立产品代码；问题另见Issue4，不把关闭旧诊断分支当作问题修复 | shared-agent |
| feat/pi-skills-integration | 已合入并关闭 | PR #31合入dev db167184，双平台通过 | detached工作树与数据保留；refs/archive/20261016/feat-pi-skills-integration保存abf2f797 | pi |
| archive/pi-before-dev-baseline-20261012 | Pi适配前恢复引用 | 精确749e0b8；本地及远端保留 | 仅恢复/对照，活动实施在dev | pi |
| archive/research-before-dev-baseline-20261012 | Research旧起点恢复引用 | 精确50d8ebc；本地及远端保留 | 仅恢复/对照；研究设计归dev待办，需实施时再建立具名分支 | research |
| archive/dev-recovery-control-staging-20261012 | 台账准备检查点 | 39ffe2b；保存收口期间的全局记录，当前根工作区detached继续整理 | 当前全局台账通过临时文档PR集成dev；不作为产品部署或活动功能分支 | main |
| experiment/autonomous-research | 已归档，不再作为活动研发分支 | 原源bf678f21；archive/branch-ownership-20261114/experiment/autonomous-research | R0历史实验归研究参考；不直接合并为正式产品 | research |
| archive/context-segment-storage-20261011 | 历史归档，适用性未确认 | 9 月 5 日 OP-13 未提交存储实验；现用执行账本仍承担答案绑定、状态回放与交接，Thread 历史另走数据库 | 保留现用账本与实验代码；有当前场景证据后重评估，不直接续做旧设计 | context |
| archive/answer-chain-unaccepted-20261010 | 已归档，未验收 | 3e3bbfb旧回答修复；已有结果/证据保留、诊断及展示防护，正式回答未过人工验收；用户2026-10-12要求移出当前推进图 | 仅保留历史恢复与核对依据；不再列为当前待重整或活动复用来源，不原样合入或部署 | answers |
| archive/dev-before-baseline-20261010 | 旧 dev 快照 | 保存基线调整前的 Pi/skills/资源/旧修复全集；当前实验已提取到 Pi 分支 | 仅作对照与恢复来源，不继续在快照开发 | pi |
| archive/multi-binding-notes-20261010 | 资料保留 | 已提交能力在 main 中；还有未提交历史记录和 lock 文件 | 保留资料，不作为新增功能开发 | main |
| archive/branch-ownership-20261114/chore/dev-macos-ci | 历史恢复引用，非活动研发 | 原chore/dev-macos-ci，精确a14169aa | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/chore/proportional-workbench-ci | 历史恢复引用，非活动研发 | 原chore/proportional-workbench-ci，精确f339f182 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/ci-consent-policy | 历史恢复引用，非活动研发 | 原docs/ci-consent-policy，精确d1653424 | 13行政策已在dev；今后只维护AGENTS | shared-agent |
| archive/branch-ownership-20261114/docs/compact-progress-20261106 | 历史恢复引用，非活动研发 | 原docs/compact-progress-20261106，精确5b9e4a5d | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/dev-trial-release-state | 历史恢复引用，非活动研发 | 原docs/dev-trial-release-state，精确78321348 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/execution-chain-closeout-20261030 | 历史恢复引用，非活动研发 | 原docs/execution-chain-closeout-20261030，精确15db0a5d | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/repaired-light-chain-diagnosis-20261030 | 历史恢复引用，非活动研发 | 原docs/repaired-light-chain-diagnosis-20261030，精确2d0acbd0 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/shared-workspace-acceptance | 历史恢复引用，非活动研发 | 原docs/shared-workspace-acceptance，精确c09235fd | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/docs/thinking-dev-closeout | 历史恢复引用，非活动研发 | 原docs/thinking-dev-closeout，精确722f396f | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/experiment/autonomous-research | 历史恢复引用，非活动研发 | 原experiment/autonomous-research，精确bf678f21 | R0历史实验归研究参考；不直接合并为正式产品 | research |
| archive/branch-ownership-20261114/feat/business-analysis | 历史恢复引用，非活动研发 | 原feat/business-analysis，精确45913f1c | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | business-analysis |
| archive/branch-ownership-20261114/feat/gateway-electrical-views | 历史恢复引用，非活动研发 | 原feat/gateway-electrical-views，精确f1e6e9fd | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| archive/branch-ownership-20261114/feat/model-decision | 历史恢复引用，非活动研发 | 原feat/model-decision，精确00a8cd85 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| archive/branch-ownership-20261114/feat/provincial-electrical-view | 历史恢复引用，非活动研发 | 原feat/provincial-electrical-view，精确9995f0ca | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| archive/branch-ownership-20261114/feat/purpose-electrical-diagrams | 历史恢复引用，非活动研发 | 原feat/purpose-electrical-diagrams，精确f9010be5 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| archive/branch-ownership-20261114/feat/research-model | 历史恢复引用，非活动研发 | 原feat/research-model，精确275dc00f | 只有设计文档，R1未实现；归dev研究待办，实施时从当前dev新建切片 | research |
| archive/branch-ownership-20261114/feat/streamed-thinking | 历史恢复引用，非活动研发 | 原feat/streamed-thinking，精确80c11e10 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/feat/unified-agent-loop | 历史恢复引用，非活动研发 | 原feat/unified-agent-loop，精确de648f58 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/feat/work-attempt-binding | 历史恢复引用，非活动研发 | 原feat/work-attempt-binding，精确c9e57152 | 旧UI撤回、PR50已关闭；当前Work/native归dev；不得整体合并旧候选 | shared-agent |
| archive/branch-ownership-20261114/fix/deployment-answer-acceptance | 历史恢复引用，非活动研发 | 原fix/deployment-answer-acceptance，精确42a647bf | 原回答增强已撤回；只保留精确历史，不作为活动研发或验收通过版本 | shared-agent |
| archive/branch-ownership-20261114/fix/gateway-correlation-and-artifact-lineage | 历史恢复引用，非活动研发 | 原fix/gateway-correlation-and-artifact-lineage，精确9995f0ca | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | model-decision |
| archive/branch-ownership-20261114/fix/gateway-failure-diagnostics | 历史恢复引用，非活动研发 | 原fix/gateway-failure-diagnostics，精确f397fbef | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/fix/lightweight-tool-contract-handling | 历史恢复引用，非活动研发 | 原fix/lightweight-tool-contract-handling，精确ad72c353 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/improve/issue-4-active-recovery | 历史恢复引用，非活动研发 | 原improve/issue-4-active-recovery，精确c3b78bc1 | 无独立产品代码；问题另见Issue4，不把关闭旧诊断分支当作问题修复 | shared-agent |
| archive/branch-ownership-20261114/improve/run-process-window | 历史恢复引用，非活动研发 | 原improve/run-process-window，精确22acf1bb | 补丁等价已在dev；不另开界面研发线 | shared-agent |
| archive/branch-ownership-20261114/uukuguy/butterflyray | 历史恢复引用，非活动研发 | 原uukuguy/butterflyray，精确cf72393b | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | main |
| archive/branch-ownership-20261114/uukuguy/native-execution-release-20261106 | 历史恢复引用，非活动研发 | 原uukuguy/native-execution-release-20261106，精确c9be2193 | Git祖先已在dev；本引用仅保留历史，不代表旧功能仍被准入 | shared-agent |
| archive/branch-ownership-20261114/uukuguy/presentation-templates-20261108 | 历史恢复引用，非活动研发 | 原uukuguy/presentation-templates-20261108，精确cadc2f3a | 8个运行/测试文件与dev相同；余下模板工作归20261110候选 | shared-agent |
| archive/branch-ownership-20261114/uukuguy/reference-execution-research | 已归档研究 | 2bd086af；三个未提交文件保留 | 剩余问题归核心演进设计待办，具体实验从当前dev开始 | research |
| feat/presentation-closeout-20261114 | 已合入并关闭 | b089faa6经PR104合入8d97596c | 本地与远端临时分支已关闭，原提交在dev历史中 | shared-agent |
| docs/branch-ownership-audit-20261114 | 已合入并关闭的治理文档切片 | a3aafa70经PR103合入b4992b94；文档CI43480426385通过 | 分支已关闭；审计结论归dev，不作为新增实现线 | shared-agent |
| archive/answer-recovery-before-rollback-20261012 | 历史恢复引用，非活动研发 | 精确42a647bf；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |
| archive/pi-before-dev-baseline-20261015 | 历史恢复引用，非活动研发 | 精确38e19db6；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |
| recovery/architecture-retirement-local-20261114 | 历史恢复引用，非活动研发 | 精确a89afbf6；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |
| recovery/investigation-closeout-dev-20261110 | 历史恢复引用，非活动研发 | 精确d4065486；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |
| recovery/reply-phase-20261014 | 历史恢复引用，非活动研发 | 精确3f5207df；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |
| recovery/root-before-dev-20261025 | 历史恢复引用，非活动研发 | 精确6c8f531e；数据与提交保留 | 归dev项目控制；仅显式恢复复核时使用，不自动作为新开发起点 | shared-agent |

| chore/v1.1.0-dev-return | 已接受发布回流候选 | 6e8052e4；运行代码与main完全相同，治理Git证明/270检查通过，候选未推送 | 目标dev；回流已接受v1.1.0及控制记录，治理CI待批准；无部署 | shared-agent |

## 提出但未实施

控制图的“待推进的开发包”只保留尚未挂入树上开发分支的内容。开发包进入分支后，将范围、未完成工作、验收条件和 PR 关联迁入对应分支框及详情，从本区移除。已有分支中的待完成内容不重复列入本区；旧回答候选已挂树并明确待重整，因此后续完整回答增强也在该框中管理，不因新分支尚未建立再次列为待推进包。

| 项目 | 当前缺口 | 记录 |
| --- | --- | --- |
| 电网振荡传播推演 P1 | P0 已合入，P0-G 全国双层底图和八省级导航已离线验证。待接多电网、跨区选图和汇报交付 | [全国底图](../superpowers/specs/2026-12-25-grid-geography.md) |
| 长期CAPSTONE CLI安装分发 | 临时dev部署已合入7832134并发布验证；长期pip/npm命令入口仍为设计，未发布 | [CLI开发设计](../superpowers/specs/2026-09-29-agent-interaction-discussion.md#2026-10-14capstone-cli-安装与用户本地-dev-试用) |
| 统一输入命令与快捷操作 | 独立前端增强包，覆盖 Capstone 各模式的必要快捷操作；先设计统一目录和交互，Pi 三个命令仅为局部原型 | 2026-10-11 用户范围确认；10-09 业务工作区资源设计 |
| 独立 Case 模块产品接入 | 已有执行基础；当前对话入口未接入完整独立模块，范围需确认 | 核心演进讨论；10-09 资源验收 |
| 启动与中途恢复体验 | 需测量复现，休眠策略和恢复方案未确定 | Issue #4 |
| 下一稳定发布 | 基础包有已验收部分；尚未冻结包含正式回答增强的发布候选 | 发布计划待定 |

## Git 分支整理

2026-10-10 清理了 16 个已合入 main、已归入基础修订包或重复指向同一候选的本地分支名。提交保留在 `refs/archive/20261010/<原分支名>`；已有工作区只转为 detached，未删除目录、数据或文件。已关闭 PR #7/#8 的远端分支和已合入 main 的截图文档远端分支已移除。详细映射见[分支清理记录](_archive/2026-12/GIT-BRANCH-CLEANUP.md)。

当前活动分支以上方完整分支分类表及实际Git heads为准，不沿用早期三分支列表。旧OP-13存储实验归档为 `archive/context-segment-storage-20261011`，未提交代码已存入20261018私有校验归档，展开工作区已移除；当前适用性未确认，不列为待开发或回答增强依赖。旧回答候选3e3bbfb已移出当前推进图，保留在 `archive/answer-chain-unaccepted-20261010` 供历史追溯；原multi-binding未提交资料保留在对应归档。历史名称仅用于追溯。

## 两个基线

1. **基线一：最小影响对齐。** 以当前已验收云 demo `ed2524f` 为运行代码起点。先保存现有 dev 成果，再把尚未稳定的纯 Pi、skills 等开发留在分支。必要的本地部署管理工具单独列出；不顺带加入尚未验收的回答链路修复。对齐不修改云端用户数据，也不自动部署。
2. **基线二：修复增强后的稳定版本。** 从基线一推进公共回答链路修复、意图与任务理解、正式回答和故障诊断等工作。每项分别登记、验证、合并，整体经过用户问题验收后才形成下一稳定发布。

代码相同和服务健康只证明对齐或运行通过。正式回答没有满足用户问题时，产品验收仍失败。已知缺陷保留在台账中；基线一不宣称这些缺陷已解决。

## 用户反馈与 GitHub Issues

[GitHub Issues](https://github.com/uukuguy/capstone/issues) 是反馈、讨论和处理状态的唯一主台账。使用[反馈模板](../../.github/ISSUE_TEMPLATE/user-feedback.md)登记环境、版本/tag、操作、现象和期望；原因未确认时保持未确认。仓库版本台账只登记 Issue/工作包与分支、提交、基线和发布的关系，不另建重复反馈台账。

用户可只提供截图和一两句话，由 AI 补充维护字段；当前模板的长表不是用户必填要求，简化在自动处理方案实施时完成。未说明环境的用户反馈默认指 `cloud-demo`，明确说明可覆盖；默认环境不能代替发生时版本的证据。

1. 每条独立问题建立 Issue，先分流再开发。阻断使用或数据/结果错误评估 `hotfix/demo-*`；普通缺陷进入 `fix/*`；体验、性能或框架增强进入 `improve/*`；新能力进入 `feat/*`。不是所有 bug 都需要紧急发布。
2. 优先使用已有 `bug`、`enhancement`、`question` 标签。PR 按同一维护目标、依赖和验收范围组织一组修复，小改动保留为内部提交；不同设计或发布范围分组。一个 PR 可关联多个 Issue；一个 Issue 跨越明确分开的范围时可关联多个 PR。重复反馈链接原 Issue，保留原始用户事实。没有明确依赖时不为每条反馈创建分支。
3. 开发前补齐负责人、来源、依赖、目标基线和用户可观察的验收标准。提交 PR 前完成对应本地验证；公共 API/worker/App 变化先规范重建并验收受影响的 local-dev 入口。local-demo 的候选部署和产品验收属于用户发布计划。已知本地失败继续在分支修复，draft 不代替该前置条件。相关 Issue 编号进入 PR 和版本台账。
4. 按本文件合并队列和发布流程集成。普通改进随计划发布；紧急修复完成主线和受影响分支回归。记录各环境实际生效版本，不能用“已修复”代替“demo 已部署”。
5. Issue 阶段分别记录待确认、已确认、已修复、已集成、已部署、用户已验证。关闭前明确验收范围；若仍需 demo 发布或用户验证，保持打开，避免 PR 自动关闭掩盖待办。重复或不处理也必须写明理由。

历史浏览已登记为 [Issue #1](https://github.com/uukuguy/capstone/issues/1)：用户在远少于 50 条消息时就需要点击“查看之前的对话”。实际本地对话读取确认 4 条提问对应 353 条公开事件；最近 128 事件页遗漏较早问答。归入公共历史浏览工作包，在独立分支处理完整问答恢复、按需连续加载与阅读位置保持，当前不走紧急发布。

用户已授权按[Issue 处理设计](../superpowers/specs/2026-10-10-github-issue-automation-design.md)实施，采用 AI 修复到 PR、维护者确认合并；[实施计划](../superpowers/plans/2026-10-10-github-issue-automation.md)记录验证与接入。最新要求：第一阶段由用户命令或 AI 适时提醒发起，当前 AI 会话处理，不启用定时/无人值守或额外付费模型 API。实现和远端发布分别记录，不由设计获批推断后台已运行。

## 分支合并流程

1. 建分支前登记来源提交、目的、负责人、影响模块、依赖、实验开关和验收范围。公共非功能变更也必须登记。
2. 开发与针对性验证在分支进行。需要验证分支时，让 dev 环境明确记录该分支的提交；环境名称不能代替来源身份。
3. 合并按队列串行执行：依赖提供者先于使用者；公共契约变更先于依赖该契约的功能。同一模块有冲突时先确定共同契约，再处理冲突。
4. 普通开发合并前同步最新dev；发布PR核对main差异，检查并验证冲突解决。不得直接用整侧覆盖来消除冲突。记录合并提交、验证报告、默认和实验启用范围。
5. 公共框架变更验证受影响的 Domain Pack、Authority 边界和 local-dev 入口。按变更范围选择验证；稳定基线与发布执行完整验收。仅文档或 CI 配置变更做对应检查，不因未改变运行代码的修改重复整套发布测试。local-demo 在发布候选阶段验收。
6. demo紧急修复优先进入合并队列。同一修复任务内完成main与dev回流；受影响功能分支再次合并前同步修复。阻塞时记录原因和下一动作，不能标记闭环。

## 两种 demo 发布流程

**计划发布：** 登记计划日期、功能清单、实验功能排除或启用范围、候选来源及回滚目标；从 main 冻结候选；local-demo 验证用户问题；cloud-dev 验证同一候选；按生命周期将精确来源或工件提升到 cloud-demo；通过检查后创建独立的 demo 验收标签。

**紧急修复：** 从当前 cloud-demo 已验收标签建立专用分支；记录事故与最小修复范围；先在 local-demo 验证，再按云端验证与发布门禁发布。任何用户明确授权的流程例外必须记录，但不放宽证据、身份和数据隔离要求。发布后完成 main 与相关分支回归，登记对应提交及验证结果。回滚保留历史标签，创建新的验证记录，不能移动已有标签。

当前任务仅调整本地来源与管理流程，不包含新云端部署。计划发布周期和日期尚未约定，每次发布先登记，不能据此自动发布。

## 标签规范

基线使用 annotated tag 固定精确提交；冻结分支不能代替标签。标签与产品版本、环境名称分别记录，基线编号不表示产品语义版本。

| 标签类型 | 命名 | 验收条件 |
| --- | --- | --- |
| 本地基线 | `baseline-b<N>-local-<YYYYMMDD-HHMM>-<short-sha>` | 指定范围的完整检查、本地入口及工件身份验证通过；记录已知缺陷，不表示云端发布或全部产品问题已解决 |
| 云开发验收 | `cloud-dev-<YYYYMMDD-HHMM>-<short-sha>` | 云开发部署及生命周期规定的检查通过 |
| 云 demo 验收 | `demo-<YYYYMMDD-HHMM>-<short-sha>` | 精确候选完成 demo 部署与规定验收；计划发布、紧急修复和回滚均遵循此规则 |

时间统一使用 Asia/Shanghai；提交缩写至少七位，存在歧义时延长。所有标签必须指向实际验证的完整提交，不指向随后推进的 main HEAD。相同提交在不同阶段通过验收时，各建独立标签。实验分支、未完成验收的候选不能获得上述验收标签。

标签注释必须包含：类型与基线编号、验收范围、完整提交、运行来源及工件身份、启用/排除功能、验证报告路径及报告提交、部署标识（本地注明 Compose 项目）、已知限制、前一基线或回滚目标。不得包含凭据或用户数据。

创建前核对源码与验证收据；创建后核对对象类型为 `tag`、解析提交及注释。发布标签时只推送明确列出的标签，再核对远端解析提交；不能使用 `--tags` 顺带发布实验标签。云阶段验收标签按生命周期要求推送。本地标签的远端同步状态单独登记，不能由标签存在推断已发布。

标签不可移动、覆盖或复用，不使用强制推送。撤回时保留标签，台账注明撤回原因和替代标签；修改后的候选重新验证并建立新标签。回滚以已有精确提交为来源，完成阶段检查后建立新的阶段验收标签。

### 本地恢复快照（非发布或验收标签）

三份快照均为本地annotated标签，保存创建时工作区的未提交源码/文档；它们是固定恢复点，不是活动研发分支，没有移动原分支、索引或部署，也没有推送远端。按用户要求先完成快照，再继续研究增量集成。恢复收据：`ROOT/outputs/recovery-checkpoints/pre-deep-research-20261018-223637.json`；该私有操作收据不进入公开发布工件。

| 本地标签 | 快照提交 | 原工作区与基底 | 状态 |
| --- | --- | --- | --- |
| `pre-deep-research-20261018-223637` | `83e89e33dbce7b9a36a600b820bc0e4b5991efa5` | model-decision实现区，`159803897127b33d791ef77298ba9fbe5da13a2b` | 本地恢复快照；未推送；非验收/部署 |
| `pre-deep-research-20261018-223637-control` | `906f33137bf9899c118045be87aba068f74165ea` | dev控制区，`7b2adbc604f6e92a2103a246fe820593bb96773f` | 本地恢复快照；未推送；非验收/部署 |
| `pre-deep-research-20261018-223637-root` | `988ce35bba792aba223a52fd56e36c652be635bd` | root工作区，`c9e571521a687f15598c626b0b239e28bf41ad7e` | 本地恢复快照；未推送；非验收/部署 |

### 基线标签台账

| 标签 | 精确来源 | 范围与状态 |
| --- | --- | --- |
| `demo-20261014-2028-faa6af9` | `faa6af9b4a6fe567c559d0b68ab1c4e5aa1bd4fe` | PR #18合入dev后的正式demo；已推送并核对annotated对象与远端精确提交；两个demo各三用例九轮、报告证据回放及旧Thread入口通过，零Provider；源码/运行身份一致，原数据保留；[发布记录](../reviews/2026-10-14-autonomous-demo-release.md)；科学与交互缺口仍开放 |
| `baseline-b1-local-20261010-1431-a076b04` | `a076b0419788b3a67e5a2c8937fc0dcd7e927af1` | 本地基线一；运行代码 `2540bdc` 加已验证的环境忽略规则；已推送并核对远端解析提交，注释保留创建时历史状态；[对齐验收](../reviews/2026-10-10-version-baseline-alignment.md)；云端未更新，正式回答及历史浏览体验仍待改进 |
| `baseline-b2-local-20261011-1648-2473e48` | `2473e4860dcaf11d575e8d009caeb088756a4cd2` | 已推送并核对annotated对象与精确来源；正式回答/覆盖核验/运行窗口本地技术基线；完整门禁、336实际PG、独立审查、精确双平台CI、同镜像512文件、三案例九轮与浏览器通过；[报告](../reviews/2026-10-11-task-answer-local-dev.md)来源69f7825；人工回答验收待完成，未新增发电N-1，云端未更新 |

## 环境台账

下表区分历史验收与当前操作；不是四个环境都已重新验证的声明。

| 环境 | 最近记录的来源 | 状态 | 入口或证据 |
| --- | --- | --- | --- |
| local-dev | 全角色 `b56b4cd19` | 浏览器显示 `local-dev · b56b4cd19`（无版本不一致，account 模式鉴权隔离正常）。API、三 Worker（共享镜像 `d8155007e68d`）与执行器（`5862238f3f36`）同源重建通过（8/8 健康，Vite 锁定 `.capstone-agent/local-dev-app`）；容器内已核验 `SGAI-AH4` 预置及 PR #851/#853 运行时门禁（`object_id_is_not_measurement_source`、`MAX_NATIVE_DELIVERY_RECOVERY_CHECKS=30`）。 | 本地入口 http://127.0.0.1:5174/ |
| intranet-dev | 全角色源码 `4a638740` | API/worker同镜像1505ca2277ec；native0b6cf818b596；默认模型/网关与数据保留 | App http://192.168.72.63:5173/；健康、真实短任务和文件下载哈希通过；浏览器未验收。[验证](../reports/2026-11-09-intranet-development-update.md) |
| dky3-dev | 全角色 `3f95aec16` | 浏览器核验 `Verified dky3-dev · 3f95aec16`。后端 `9cd5be336cfd`、执行器 `6ebcb2fdb924`、App `63dec54507f6`；两次重启、`catalog [47, 102]` 与 Atlas 探针 `attempt_81532a59fdb711b4`（13 tools / 6 gateway successes / 6 steps）及历史回读通过；回退备份 `/data/capstone-dky3-dev-5176/runtime.env.before-4a04addb48084cd7bc8c62295bb034c3`。 | 开发入口 http://192.168.72.66:5176/ |
| dky3-canary | 全角色 `3f95aec16` | 浏览器核验 `Verified dky3-canary · 3f95aec16`。共用 `dky3-dev` 验证通过的后端 `9cd5be336cfd` 与执行器 `6ebcb2fdb924`、App `d4936f060190`；`canary_compatibility_guard` 通过，两次重启、`catalog [47, 102]` 与 Atlas 探针 `attempt_02320a079f232c20`（10 tools / 6 gateway successes / 4 steps）及历史回读通过；回退备份 `/data/capstone-dky3-canary/runtime.env.before-d95abb3ec408411ab82ed04a28cd7247`。 | 灰度入口 http://192.168.72.66:5175/ |
| dky3-stable | 全角色 `e812f6d2f` | 保持原状未动（`Up 22 hours (healthy)`）；文件预览、答复恢复和登录页版本标识。 | 稳定入口 http://192.168.72.66:5173/ [验证](JOURNAL.md) |
| local-demo | 后端 `c6cff120`，App `7ea3f08b` | API 与三 Worker 同镜像 `b4e08f3cff7c`；App 已更新，后端仍用数据探索收口版本 | App http://127.0.0.1:15173/；代理就绪，原数据卷保留。cloud-demo 基线为 faa6af9。 |
| cloud-dev | `24d9a32`，开发试用候选；已推送标签cloud-dev-20261013-1045-24d9a32 | 用户授权的基本功能检查通过：四角色SUCCESS、API就绪、前端来源与真实中文对话；非正式发布或科学解释验收 | App https://capstone-app-production-83ef.up.railway.app/；[部署记录](../reviews/2026-10-13-cloud-dev-autonomous-trial.md)；demo不变 |
| cloud-demo | App/API/两worker `faa6af9` | 四角色SUCCESS；三后端身份与dev本地529文件验收一致，安装工件与受检候选一致；三用例九轮、报告证据回放通过；local-demo已同源验收；正式标签demo-20261014-2028-faa6af9已推送 | App https://capstone-app-production-975e.up.railway.app/；上一正式标签demo-20261014-0744-bd2a200；双平台完整发布38554987581通过；cloud-dev不动 |

基线一已完成本地对齐。云端仍为 `ed2524f`，没有部署本地新增的最小契约修正；不能宣称四个环境已更新到同一提交。`release/demo-baseline-1` 固定在 `a076b04`，包含 `2540bdc` 的运行代码和已验证的环境文件忽略规则，是本地验收的冻结候选，不是新的云 demo 验收标签。台账/文档提交可以推进 main 的 HEAD；运行来源、镜像和工件身份以最后重建收据为准。

两个本地环境各完成三个注册案例、九轮执行及报告/证据回放。六个角色的运行契约、源码工件与安装工件 SHA-256 完全一致；两套环境的数据和存储保持隔离。510 个 dev 对话与两个 demo 对话的快照/历史可读取，原有 8,682/362 条事件及所有存储卷保留。详情见对齐验收报告。

撤回的 `demo-20261010-1150-2ea2266` 保留审计用途，不代表当前版本。四个环境未来统一显示 `local-dev/local-demo/cloud-dev/cloud-demo`，同时保留产品版本和来源提交；此次不单独修改云端显示。

## 分支与公共变更台账

| 项目 | 来源/当前提交 | 状态与下一步 |
| --- | --- | --- |
| 现有 dev 的纯 Pi、skills、资源扩展及相关实验 | 原始快照 `archive/dev-before-baseline-20261010`：`ca062df`；`feat/pi-skills-integration` 实验代码 `fba1f51`；规范同步提交 `331f71c` | 从事故前 `e9aca89` 重新应用在共同基线上；测试文件仅清理末尾空行；已同步公共忽略规则与 main 管理规范；未重新部署或获得稳定发布验收；后续拆分依赖和合并范围 |
| 公共回答链路修复 | [Issue #2](https://github.com/uukuguy/capstone/issues/2)；旧PR #13候选42a647b保留；回退30a3ecb | 用户撤回未稳定增强；local-dev恢复c3b78bc业务链，独立意图识别保留；原技术标签不可变，人工回归失败不计新验收；云端未更新 |
| 基线一整理 | 云 demo 起点 `ed2524f`；运行基线 `2540bdc`；`release/demo-baseline-1` 固定候选 `a076b04`；整理分支 原 `integration/demo-baseline` 已归档，管理提交已在 main | 完整离线、集成、打包及两套本地实际入口验证通过；候选补入已验证的非运行忽略规则修复；已合并 main；云端推广未执行 |
| 基线必要契约修正 | 归档 `fix/baseline-contracts`：`2540bdc` | 五个文件修正空事件/可选拓扑接口/凭据契约；13 个类型错误归零，Thread 46 项、pandapower 5 项、PyPSA 7 项针对性检查通过；不包含新 Pi 或回答策略 |
| 本地 demo 管理守护 | 归档 `fix/local-demo-secret-ignore`：`a076b04` | 历史提交保留受保护环境文件的忽略规则；针对性检查通过；已回归 main、基线整理分支和 Pi/skills 分支；不改变运行代码或工件身份 |
| 语义任务意图与回答尺度 | [Issue #3](https://github.com/uukuguy/capstone/issues/3)；PR #9源码2473e48；[设计](../superpowers/specs/2026-10-10-shared-intent-and-goal-answer-design.md) | typed v2识别、目标准入和对象/指标/场景证明已实现并在local-dev技术验收；普通/专业路由仍不等于完整任务理解。人工业务问答体验及云发布另行验收 |
| 启动和对话中恢复体验 | [Issue #4](https://github.com/uukuguy/capstone/issues/4)；[初步诊断](../reviews/2026-10-11-issue-processing.md) | ai:needs-info；4项检查确认既有隐藏页面恢复路径，已询问后台/锁屏触发；未确认云端根因，未修改睡眠策略 |
| 对话历史浏览 | [Issue #1](https://github.com/uukuguy/capstone/issues/1)；PR #6 合并 `c3b78bc`；原 PR #8 保留历史记录 | 连续历史、阅读位置及返回最新验收通过；已进入 main/local-dev。当前 local-demo 恢复线上旧版本，此功能随下次计划发布验收；云端未发布 |
| GitHub 反馈与 AI 修复 | 首版 `d70fc27`；基础修订 PR #6 合并 `c3b78bc` | 独立身份、中文回复及命令触发工具已集成；无人值守和额外模型调用仍关闭。云端未更新；[验收范围](../reviews/2026-10-10-issue-workflow.md) |
| Issue 接入准备与基础修订包 | PR #6 精确候选 `cfd6ad6`，合并 main `c3b78bc` | 本地门禁、独立审查、Python 3.12 双平台 CI 38074539207 通过；local-dev 合并来源实际入口验收通过。旧 PR #7/#8 已关闭并关联替代；无云发布 |
| 远端 CI 可移植性修复 | 旧 `bbc8811` 保留归档；[Issue #5](https://github.com/uukuguy/capstone/issues/5)；PR #6 合并 `c3b78bc` | 租约、ANSI、测试预算、缺 rg、模型依赖及浮点比较修复已集成；精确最新候选双平台检查通过。旧四项矩阵为历史证据，不代表当前门禁要求 |

上述历史功能分支的已提交 tip 均为 main 的祖先，现已按本页分支清理记录归档；这不表示功能已从 main 移除。原 capstone-optimization 工作区的未提交存储实验保留在 archive/context-segment-storage-20261011，不列为活动开发。旧回答候选只改归档名称，代码和验收失败记录仍保留。

## 每次更新的必填记录

- 分支或变更：类型、来源、当前提交、影响模块、依赖、负责人、实验状态和默认启用范围。
- 合并：目标、顺序、冲突说明、合并提交、测试与实际入口验收。
- 公共修复：主线、受影响分支和 demo 候选的对应提交；哪些已生效，哪些仍待发布。
- 发布：精确提交/工件、功能与配置清单、各角色身份、验收报告、部署标识、阶段标签及回滚目标。
- 阻塞：失败属于构建、运行、契约、计算、证据还是产品回答；未知原因明确标记未确认。

不将“开发中”“已集成”“实验可用”“demo 已验收”合并为一个完成状态。详细过程记入 JOURNAL，后续动作记入 RESUME；本文件维护当前版本关系和闭环状态。

推进图的四环境卡片使用紧凑宽度（分支卡片的 64%，上限 220px），保留独立底色、服务器/云图标和实际来源挂接；左侧环境靠主线对齐，避免无内容的宽框。

回归审计修正：原六轮整体验收撤回；概况、范围、索引、混合目标、AC诊断、场景排序修复保留。760整体10轮业务通过但缺项探针失败；f0整体筛选AC故障结果被丢弃，判失败。51f4715补齐整体负荷语义、待澄清提案与部分证据保留，84项与55项检查和审查通过；同源重建镜像00e64fdf，各角色511项与App来源通过；实际整体10轮独立业务复核与三类缺项探针通过；浏览器运行/完成窗口通过。筛选AC分支由原失败工件复放和focused反例验证，最新Thread使用完整四类检查，不能声称它覆盖了筛选分支。待人工验证，Research R1后置。
2026-12-21 [附件计算与答复交付](../reviews/2026-12-21-attachment-delivery.md)。附件修复 `6fd9564c1` 后，三区更新结构化答复加粗 `8553dee82`。PR #807 已向 dev 回流通用改动。多轮实验保持独立。
