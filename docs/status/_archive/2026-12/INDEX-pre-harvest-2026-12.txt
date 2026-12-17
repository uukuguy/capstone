2026-12-17　[PR #727](https://github.com/uukuguy/capstone/pull/727)（内网离线增量构建器与轻量 CI 门禁瘦身 `a7c449a45`，无运行时代码变更，四环境部署维持 `5511bff40`/`77becf9d2`）已合入 `dev`。见[版本台账](VERSION-CONTROL.md)与[交接](RESUME-NEXT-SESSION.md)。

2026-12-17　[PR #725](https://github.com/uukuguy/capstone/pull/725)（提供方流中断自动重试与失败诊断 `5511bff40`）已合入 `dev`，并在 `local-dev`（`:5174`）与 `dky3-dev`（`:5176`）部署及真实模型冒烟验证通过；`dky3-canary`/`dky3-stable` 留守 `77becf9d2`。见[版本台账](VERSION-CONTROL.md#环境台账)与[交接](RESUME-NEXT-SESSION.md)。

2026-12-15　按需历史 `77becf9d2` 已在 5174 和内网三条泳道验证。镜像、存储和回退记录见[版本台账](VERSION-CONTROL.md#环境台账)。同一稳定会话的部署前后数据见[内网部署复核](../reviews/2026-12-15-full-history-opening.md#内网部署复核)。

2026-12-15　[完整历史打开与滚动](../reviews/2026-12-15-full-history-opening.md)记录稳定环境只读样本、按需历史接口、主动定位、滚动复核及 5174 的字节数与来源。部署来源见[版本台账](VERSION-CONTROL.md)。

2026-12-15　[多轮会话打开第二轮](../reviews/2026-12-15-thread-open-round2.md)记录各阶段耗时、慢请求、历史顺序和 5174 验证。部署来源见[版本台账](VERSION-CONTROL.md)。

2026-12-13　[多轮会话打开验证](../reviews/2026-12-13-thread-open.md)记录首屏依赖、慢请求隔离和历史顺序复核。

2026-12-12　[深化交付与规模验证](../reviews/2026-12-12-evolution-scale.md)记录账户重启、GB 级续传、结论局部复核、正式情景和跨版本恢复。
2026-12-12　[三条演进主线验收](../reviews/2026-12-12-evolution-foundation.md)与[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)记录基础交付、深化工作和证据边界。
2026-12-12　副驾跨主会话开关与内容隔离见[操作说明](../RUNBOOK.md#嵌入式副驾和重复取数)、[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。
2026-12-12　[统一副驾会话交接](RESUME-NEXT-SESSION.md)记录验证范围、恢复命令和待评估方向。

2026-12-12　统一副驾与手动线路选择已合入，见[接入说明](../RUNBOOK.md#嵌入式副驾和重复取数)和[部署来源](VERSION-CONTROL.md)。

2026-12-12　PR #662 工作台副驾已合入，local-dev 版本与实页记录见[版本台账](VERSION-CONTROL.md)。

2026-12-12　工作台随手问、引用选区与可选审读示例见[运行手册](../RUNBOOK.md#嵌入式副驾和重复取数)。

2026-12-12　简报审读副驾示例见[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)和[运行手册](../RUNBOOK.md#嵌入式副驾和重复取数)。

2026-12-12　PR #660 宿主定制和通知的验收及 local-dev 来源见[版本台账](VERSION-CONTROL.md)。

2026-12-12　副驾宿主定制与通信见[运行手册](../RUNBOOK.md#嵌入式副驾和重复取数)和[工作清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。

2026-12-12　PR #658 的 local-dev 来源见[版本台账](VERSION-CONTROL.md)，主会话与嵌入组件的区别见[运行手册](../RUNBOOK.md#嵌入式副驾和重复取数)。

2026-12-12　C1 会话恢复隔离见[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)与[分支台账](VERSION-CONTROL.md)。

2026-12-12　[会话交接](RESUME-NEXT-SESSION.md)汇总 PR #650 至 #656、项目边界与下一次恢复步骤。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-12-12　[应用契约交接单](../handoffs/2026-12-12-capstone-supervision-contract-handoff.md)划分 Capstone 通用能力与 capstone-supervision 的业务副驾、案卷、配方及验收责任。双方独立排期。

2026-12-12　[实施与试点记录](../reviews/2026-12-12-capstone-review-implementation.md)包括真实会话、版本化资源及两个专题的技术验证。PR #651 至 #654 已合入。

2026-12-12　[取数方法复用与结论核对](../guides/reviewed-retrieval.md)说明应用签认、授权、结果转存与失效规则。

2026-12-12　评审改进进入[统一清单](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)。R1 合入、R2 专业准入与 R3 回放分支见[分支台账](VERSION-CONTROL.md#全部分支进展)。

2026-12-12：[设计、实现与产品演进评审](../reviews/2026-12-12-capstone-design-code-and-strategy-review.md)记录 `dd284370` 的复现结果和试点建议。见[版本台账](VERSION-CONTROL.md#全部分支进展)和[演进笔记](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)。

2026-12-11：工具失败原因恢复经 [PR #647](https://github.com/uukuguy/capstone/pull/647) 合入 `dev`，已用本机历史记录验证浏览器显示。见[版本台账](VERSION-CONTROL.md#pr-交付关联)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-08：dky3 三泳道更新至与 local-dev 后端相同的 `7975e9ac`，主图保留实际部署来源与关键合入，详细修补记录留在历史详情。版本和健康检查见[环境台账](VERSION-CONTROL.md#环境台账)与[项目全景](PROJECT-OVERVIEW.html)。

2026-12-06 工作空间归属与用户登录架构经 [PR #616](https://github.com/uukuguy/capstone/pull/616) 合入 dev `83194d2b`；`local-dev` 已规范重建（同镜像 `3a924c8dc65f`，默认 `open` 模式），并完成隔离真实 PostgreSQL `CAPSTONE_AUTH_MODE=account` 浏览器端到端验收。见[设计规范](../superpowers/specs/2026-12-06-workspace-user-auth-design.md)、[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-06 企业工作台全界面 Waves 1–4 与协议头对齐经 [PR #610](https://github.com/uukuguy/capstone/pull/610)–[PR #614](https://github.com/uukuguy/capstone/pull/614) 合入 dev `0e6bda4f`；`local-dev` 已规范重建（同镜像 `bb441e20b968`）并通过 1440/1280/390 实页与 ZIP 打包验收。`data-gateway` 由其自身仓库独立维护。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-05 [PR #602](https://github.com/uukuguy/capstone/pull/602) 将页头版本绑定到部署提交。local-dev 从 `ff52a8bb` 重建，API 与三个 Worker 共用镜像 `4a17d842045d`，5174 实页和部署回执均返回该提交。本次验收范围为 local-dev。 见[版本台账](VERSION-CONTROL.md)。

2026-12-04 数据导图切片视图 `source_refs` 结构化入图与唯一精确命中升级经 PR #591 合入 dev `b3f351a6`（受检 `df4fc2ca`，macOS verify 门禁 3分08秒通过），干净 `local-dev`（镜像 `5e7c6c202f3f`）重建、回填 22 个真实会话保留 24 条确认实例与 `青山500kV变电站` 5174 实页验收通过。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-04 数据导图多视角聚合（目录/拓扑/会话/透视）、量测单位分组、协同提问草稿、`←/→` 历史轨迹、4 跳最短路径寻路及窄屏浮层防遮挡经 PR #588/#589 合入 dev `e1d51cd3`（macOS verify 门禁 6分28秒 / 1分41秒通过），干净 `local-dev`（镜像 `139f00b43614`，清理 13 条合成样本保留 12 条真实会话实例）与 5174 实页 Playwright 验收全通。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-04 数据导图节点点击保缩放锚定、多来源回执历史与来源会话跳转经 PR #586 合入 dev `d758b25e`（受检 `f89511c8`，macOS verify 门禁 3分14秒通过），干净 `local-dev`（镜像 `8fe4c7be591a`）与实页缩放/会话跳转验收通过。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-04 数据导图单子项悬空边、切会话 SVG 变虚重置与量测目录提取修复经 PR #584 合入 dev `f5b50b65`（受检 `5e96b3d8`，macOS gateway-map 门禁 3分03秒通过），干净 `local-dev`（镜像 `7c98e3201d93`）与双会话实页验收通过。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-12-04 数据导图按原型标准重做经 PR #582 合入 dev `0c9ceaba`（受检 `268773bf`，macOS gateway-map 门禁 3分06秒通过），干净 `local-dev`（镜像 `b0005ade26d6`）与实页对照原型验收通过。见[版本台账](VERSION-CONTROL.md)和[设计规范](../superpowers/specs/2026-12-04-gateway-mindmap-design.md)。

2026-12-04 早期数据导图层级升级及画布修复经 PR #579、#580 合入 dev `8b09fb59`。见[版本台账](VERSION-CONTROL.md)和[实施计划](../superpowers/plans/2026-12-04-gateway-mindmap-implementation.md)。

2026-12-04 网关切片视图 V2、自动目录刷新与轻量 BM25F 工具发现经 PR #577 合入 dev，见[版本台账](VERSION-CONTROL.md)和[盲测报告](../reports/2026-12-04-slice-view-exploitation-ab-validation.md)。

2026-12-02 数据探索模板已合入 dev，见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-11-30 local-dev 的后端与 App 来源、镜像及 Mission 重建回读结果见[环境台账](VERSION-CONTROL.md#环境台账)。

就绪响应、Mission 结算锁序、委派读取、中继租约、后台标签页、SSE 帧、队列轮询、Worker 槽位、策略并发发布、存储配额、目录扫描耗时、会话入口、窗口事件、操作按钮、路由拆包与后端镜像体积的核查记录见[评审清单](2026-11-30-capstone-review-remediation-handoff.md)。

Goal 恢复的本地部署版本与首条派发记录见[版本台账](VERSION-CONTROL.md)。

2026-11-30 原始评审、pandapower 正文引用发布校验、PostgreSQL 线程存储与并发锁序验证、Goal 续行双存储与同名文件复验、全国抽蓄报告与直接选取历史产物的验收、Control 回执迁移与真实重放、Native Pi 容器配置、公开演示 Sessions 授权复核、组合工具注册授权复核、1 GiB HTTP 发布回读、Native 暂存续传与并发验收、Mission 人工核对、D-08 切片交付与恢复后的七项验收见[评审交接记录](2026-11-30-capstone-review-remediation-handoff.md)。

Goal 合成切片恢复后的窗口、分母和交付数值复算、Mission 显式恢复后的首次委派与 D-07 逐字引用复验及 Kernel 和队列合入见同一交接记录的后续合入与复验。

2026-11-29 Goal 按证据暂停、人工查数与恢复已合入 dev。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-29 网关分页导出经 PR319 合入 dev，定向 macOS 检查通过。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-27 根目录 dev 与 local-dev 5174 已统一。见[版本台账](VERSION-CONTROL.md#环境台账)。

2026-11-27 薄上下文专项已在 dev 收口。见[版本台账](VERSION-CONTROL.md)和[专项验收](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md)。

2026-11-27 视图时间窗契约与 Word 预览已在 5174 验证。见[版本台账](VERSION-CONTROL.md)和[验收计划](../superpowers/plans/2026-11-26-progressive-context-lifecycle.md)。

2026-11-27 丢响应续接薄上下文已合入 dev，两次 5174 联验通过。见[版本台账](VERSION-CONTROL.md)。

2026-11-27 网关丢响应恢复已合入 dev，并在 5174 复测。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

2026-11-26 独立 Debug 调查已合入 dev。见[版本台账](VERSION-CONTROL.md)和[项目全景](PROJECT-OVERVIEW.html)。

# docs/status INDEX

2026-11-25 local-dev 已验证右栏 XLSX 预览和正式答复格式降级。见[版本台账](VERSION-CONTROL.md#环境台账)。

2026-11-25 本机 5174 已从干净 dev 规范重建。运行来源与数据核对见[环境台账](VERSION-CONTROL.md#环境台账)。

2026-11-25 DeepSeek Flash 薄上下文与 Harness 跨版本规则审查已合入 dev。见[验收计划](../superpowers/plans/2026-11-25-deepseek-flash-thin-context.md)和[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-24 本机 Qwen 与 Harness 四批优化已通过 macOS 定向门禁并合入 dev。受检来源与合并提交见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR255 稳定本机推理请求。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR253 将网关拒绝项纳入工具发现结果。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR251 明确工具发现前的来源范围核对。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR249 精简工具组合的模型可见说明。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 将本机 Qwen 部署提交登记为[全景固定来源](VERSION-CONTROL.md#全景关键提交)。

2026-11-23 PR246 加入本机 Qwen3.8-27B 预设。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR245 更新本机 Qwen 模型菜单及欢迎卡。见[版本台账](VERSION-CONTROL.md#pr-交付关联)。

2026-11-23 PR243 加入本机 Qwen3.6-35B-A3B 预设。合入及本机运行来源见[版本台账](VERSION-CONTROL.md#环境台账)。

2026-11-23 local-dev 5174 通过主会话 Mission 三轮 Goal、整体报告、制品、完成后续聊及原 Mission 部分交付下载验收。见[版本台账](VERSION-CONTROL.md)。

2026-11-23 Goal 与 Mission 的整体报告下载已通过本机浏览器核对。见[版本台账](VERSION-CONTROL.md)。

2026-11-23 PR234、PR235 已合入 dev。local-dev 5174 已按合并源码重建，真实 Goal 与混合 Mission 验收通过。见[版本台账](VERSION-CONTROL.md#环境台账)。

2026-11-23 local-dev 混合 Mission 真实验收完成，两个子任务已核验，四项条件已满足。见[环境台账](VERSION-CONTROL.md#环境台账)。

2026-11-22 local-dev Mission 子任务模式与 Goal 上下文候选已重建。见[环境台账](VERSION-CONTROL.md#环境台账)和[项目全景](PROJECT-OVERVIEW.html)。

2026-11-22 local-dev 从 dev `6898d487` 重建，App 入口为 http://127.0.0.1:5174/。见[环境台账](VERSION-CONTROL.md#环境台账)和[项目全景](PROJECT-OVERVIEW.html)。

2026-11-21 持续任务上下文、Goal 自主推进与 Mission 自主交付已登记在[版本台账](VERSION-CONTROL.md#功能包前沿)和[项目全景](PROJECT-OVERVIEW.html)。

2026-11-20 PR180 将任务缺口放到原回答下，移除日常验收操作。真实浏览器确认有发布阻塞时仍可修改草稿。见[版本台账](VERSION-CONTROL.md#功能包前沿)。

2026-11-20 普通指令任务状态经 PR178 合入 dev。真实续接和版本绑定验收通过。见[版本台账](VERSION-CONTROL.md#功能包前沿)。

2026-11-20 Mission 复盘恢复经 PR176 合入 dev。真实复盘中断后按原绑定结算。共享任务上下文为后续交付。见[版本台账](VERSION-CONTROL.md#功能包前沿)。

PR174 的独立研究模式退役与验收见[版本台账](VERSION-CONTROL.md#功能包前沿)。

PR172 的 Mission 子任务恢复与验收见[版本台账](VERSION-CONTROL.md#功能包前沿)。

原生执行终态核对已由 PR158 合入 dev，来源及真实验收见[版本台账](VERSION-CONTROL.md#功能包前沿)。

Attempt 写入与心跳解耦已由 PR156 合入 dev，来源与验收见[版本台账](VERSION-CONTROL.md#功能包前沿)。

会话内 Goal 规划与复盘已由 PR153 合入 dev，实际本机验收见[实施计划](../superpowers/plans/2026-11-19-session-goal-planning.md)和[版本台账](VERSION-CONTROL.md#功能包前沿)。

2026-11-18 Harness 保存工具开启的模型上下文和网关视图，Mission 缺失必需回执时阻止依赖任务。追加指令的回答格式异常保留可识别正文。主会话内联完整执行记录与正式回答，保留原模型图入口。候选验收见 [审计](../reviews/2026-11-18-harness-reference-continuity.md) 和 [版本台账](VERSION-CONTROL.md#功能包前沿)。

2026-11-18 企业指令核心回复与执行过程通过真实验收并合入 dev。来源和验收见 [版本台账](VERSION-CONTROL.md#功能包前沿) 和 [项目全景](PROJECT-OVERVIEW.html)。

2026-11-18 企业主会话回复与执行过程可见性修正。真实恢复与 CI 状态见 VERSION-CONTROL。

2026-11-18 企业工作台入口首包经 PR146 合入 dev。真实提交、停止、成果查看和窄屏验收通过。来源及 CI 见 VERSION-CONTROL。

2026-11-18 Mission 注册技能配备经 PR144 合入 dev。真实技能加载、制品和暂停后第二代委派通过。来源见 VERSION-CONTROL。

2026-11-18 Mission 版本化业务资源通过 PR142 合入 dev。版本及验收见 VERSION-CONTROL 和 PROJECT-OVERVIEW。

2026-11-18 持续指令接纳已接受：PR140合入实际dev38a9e77f，定向CI及真实模型/制品/停止后继续通过。
当前为Mission渐进组织交付：feat/mission-foundation-20261118，目标dev。
941afaee已通过一次提交/两任务/两自动复盘/原字节实测与逐项验收；待定向CI及dev集成。
见[实施边界](../superpowers/plans/2026-11-18-mission-conversation.md)及
[真实验证记录](../reviews/2026-11-18-mission-conversation-local.md)；
运行差异与控制状态以VERSION-CONTROL及本机实时旁文件为准。下方候选段落保留历史。

2026-11-17 执行详情候选f1c4dc57：capstone-app，目标dev4e81c5f6；
189App/类型、143范围检查通过，规范重建及最终浏览器复验通过。VERSION-CONTROL登记实施分支
feat/execution-details-20261117与设计依赖；PROJECT-OVERVIEW同步候选节点。
PR137已合并/实际本机通过，旧候选段落为历史。见
[实施边界](../superpowers/plans/2026-11-17-conversation-intervention.md)。

2026-11-17 运行观察/诊断候选71f6ef6e，capstone-app，目标dev dc6ada7b。
86项App/类型及123项范围通过；5174真实六事件、原文件摘要及原会话定位通过。
[计划](../superpowers/plans/2026-11-17-control-runtime-views.md)。尚未CI或合入dev。
事件层PR136/CI44080297410已合dc6ada7b，本机规范重建及六旧目标只读接口通过。

2026-11-17 兼容恢复已验收：PR133合入dev6714d223，受检567d2638/macOS CI44034580886、137App/类型与191治理通过；实际5173规范重建、完成/取消任务及连续对话自动恢复通过，快照与置顶不变。[验收](../reviews/2026-11-17-compatible-session-restoration.md)。新建已走v2连续对话；重要旧记录显式转换后退役废弃兼容属于后续方向，见[计划](../superpowers/plans/2026-11-17-compatible-session-restoration.md)和[演进记录](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md)。

2026-11-17 常驻左栏实际dev验收通过：PR131/受检6eb7c637/macOS CI44026102168合入8d5fa71d；132App/类型、190治理、规范重建与实际5173严格DOM/坐标/100px滚动证明通过，节点增删0、目录GET0，原始10个置顶ID一致。当前仅docs/persistent-navigation-closeout-20261117目标dev记录收口，最终自身回执忽略保存。[验收](../reviews/2026-11-17-persistent-workspace-navigation.md)。

历史来源补正：PR129已合b0dfa1cc，PR130已合3ef7d5b2，补齐旧local-dev来源f818d2e9固定节点；两项分支均已关闭。当前精确本机来源为上方8d5fa71d。

历史元数据修正：PR128合入f818d2e9，通过125App/类型、145治理与macOS CI，但旧行数检查未证明左栏常驻，用户已纠正；完整契约由PR131重新验收。[旧验证](../reviews/2026-11-17-session-sidebar-stability-local.md)。

2026-11-17：阶段二PR126已合入dev87e780df；最终macOS CI43929754196、183后端/71App及类型通过。真实双会话/原字节/接受、重启、控制重放、预算及期限停止通过。实际dev规范重建、5173目标/四原成果/刷新与10置顶恢复通过，临时5174已停止。独立审查工具不可用。只剩控制文档PR合入和最终忽略回执，见[验收](../reviews/2026-11-17-control-delegation-local.md)。

2026-11-17 VERSION-CONTROL与控制图更新Agent目标模式本地接受、精确来源9dd95faf和PR125待合并；验收见docs/reviews/2026-11-17-agent-goal-mode-local.md。

2026-11-16 Agent目标模式：VERSION-CONTROL/PROJECT-OVERVIEW登记实施分支
feat/agent-goal-mode-20261116与来源4792b7d8；状态基础87本地通过/14数据库条件跳过，
命令和接续未实现。图已本机检查，控制稿未通过PR合入dev；恢复入口见RESUME。

持久置顶本地接受：分支fix/durable-session-pins-20261116目标dev，产品981ddc3d；原10个置顶已自动入PostgreSQL，localhost/127.0.0.1、API重启和最终规范重建恢复通过。86后端、83App、272治理检查及独立复核通过；API/三worker同镜像47cc7638。无CI批准、未合dev，云端/demo不变。[验证](../reviews/2026-11-16-durable-session-pins-local.md)。

控制图干净收口修正：用户批准忽略目录中的实时状态旁文件。9个待提交文档一并交付；默认HTML保留验收快照，--live只刷新忽略状态。最终Git/PR回执保存在runs/project-overview，避免再次留下自身合并的待提交记录。见[设计](../superpowers/specs/2026-11-16-project-control-clean-closeout-design.md)。

最终收口：PR122获批macOS docs CI43845523515通过62秒后合入实际dev2cc689af；PR121产品来源00999b8a及本地镜像不变。两条交付分支均已核对并关闭，原文件续作、下载、刷新及独立审阅通过。最后自身合并回执/图快照按恢复记录保存，不为记录自身哈希循环创建CI。

独立只读审阅已完成，无明确可操作缺陷；实际dev00999b8a续作、下载及浏览器刷新均通过。当前只剩验收/控制文档合入，需新批准的macOS docs CI；不复用已消耗的实施CI批准。

PR121已合入dev00999b8a，唯一获批macOS CI43839482466通过240秒；实际dev规范重建、原取消初稿28字节续作及1425字节报告哈希通过。源码分支已安全关闭，控制收口在docs/recoverable-long-task-closeout-20261116准备，尚无第二次CI批准。

PR121已发布受检HEAD55687333；唯一获批macOS定向CI43839482466正在运行，未合入dev。运行来源仍40ddb637。

用户已明确批准一次macOS recoverable-tasks定向CI（预计3–5分钟）；准备最终提交并创建面向dev的PR，不扩大至发布/Linux，也不自动触发第二次。

249346e6补强未知工具结果回归：持久事件明确记录取消未确认、工具结果unknown且仅执行一次；两项定向检查通过0.99秒。运行源码仍40ddb637，CI批准待回复。

worker中断文件恢复切片本地接受：候选f0976baf规范重建8952043d，真实incomplete封存、28字节读取/报告与Vivaldi刷新通过。整体worker丢失接受仍partial：native自动停止缺口未解决，实验清理是人工操作。116定向/123分类通过，待单独批准CI；见[验证](../reviews/2026-11-15-worker-loss-product-recovery.md)和[KNOWN-ISSUES](KNOWN-ISSUES.md)。以下为过程记录。

当前修正：worker中断后的文件封存与历史准入，候选f0976baf，capstone-agent所有，目标dev；116项定向检查及123项分类检查通过，规范重建/真实复验中。旧租约写入保护通过，但独立native任务在父worker丢失后仍继续，已记[KNOWN-ISSUES](KNOWN-ISSUES.md)。[验证与范围](../reviews/2026-11-15-worker-loss-product-recovery.md)明确不把本修正当作整链停止接受。无CI批准。

Harness取消/恢复证据已由PR119合入实际dev fffc881e；获批macOS docs CI43723280469通过111秒，来源分支关闭，恢复bcde2615保留。仅文档合并，运行来源仍为已验证5798dad6；worker异常退出/租约验收仍独立保留。见[验证](../reviews/2026-11-15-harness-cancellation-restoration.md)。下文为过程记录。

当前验证：Harness取消、同一Work新指令、API重启与Vivaldi刷新通过；初稿保持取消标记，未发布旧final.md，两个文件摘要不变。24项定向检查含真实PostgreSQL通过。仅证据更新，无运行代码或CI；文档分支docs/harness-cancellation-acceptance-20261115目标dev。见[验证](../reviews/2026-11-15-harness-cancellation-restoration.md)。

最终收口：PR118合入实际dev d718050c，获批macOS docs CI43708007107通过125秒；来源分支均关闭，根草稿恢复69739de9保留。运行来源仍为已验证5798dad6/镜像1cd6589b，本轮没有运行代码变化或新增部署。控制快照按实际dev HEAD刷新，不为嵌入快照自身提交号循环提交。下文为过程记录。

历史输入交付回执已由PR117合入dev5798dad6；唯一获批macOS CI43704515136通过149秒。实际dev规范重建同镜像1cd6589b、默认Vivaldi/5173两回执与7下载恢复通过；来源分支关闭，52561c4c保留原草稿。文档收口在docs/historical-input-closeout-20261115准备，需独立批准docs CI。见[验证](../reviews/2026-11-15-historical-input-delivery-local.md)。以下记录保留候选过程。

历史输入交付回执本地接受：104后端/73App及类型、规范重建、真实两条回执/7下载与Vivaldi刷新通过；未合dev，CI待单独批准。见[验证](../reviews/2026-11-15-historical-input-delivery-local.md)。下段保留实施过程。

当前实施：历史输入交付回执，capstone-agent/capstone-app所有，功能分支492b78e2，目标dev；103后端（含PostgreSQL）/73App及类型通过，规范重建与真实验证待完成。见[台账](VERSION-CONTROL.md)及[设计](../superpowers/specs/2026-11-15-historical-input-receipts-design.md)。未合并、无CI。

当前收口：[大资源范围读取](../superpowers/plans/2026-11-15-resource-range-reads.md)已由PR115合入dev f185c080；定向macOS CI通过229秒，规范重建及默认5173报告/三条回执恢复通过。文档收口PR116已合入e0fc951e，macOS文档CI通过77秒；来源分支已关闭。见[验收记录](../reviews/2026-11-15-resource-range-local.md)。

已完成：[结构化行引用](../superpowers/plans/2026-11-15-result-row-selection.md)。PR113实现及PR114收口已进入dev51fc1cc1；两次获批macOS CI通过，实际dev报告v4与原表来源恢复通过，全部相关分支关闭。见[验证记录](../reviews/2026-11-15-result-row-local.md)。

当前实施：[成果对照与采用](../superpowers/plans/2026-11-14-product-comparison-adoption.md)，系列归属与来源分离、显式采用及恢复；分支feat/product-comparison-adoption-20261114，目标dev，本地真实续作/采用/恢复通过，PR111已合入dev c6167e5e，macOS CI43613326116通过139秒，实际dev重建及采用恢复通过。见[验证记录](../reviews/2026-11-14-product-adoption-local.md)。

局部成果引用：[实现计划](../superpowers/plans/2026-11-14-workspace-local-references.md)，local-dev临时候选来源a65b35b6；研究分支7ef73be1另含定向门禁和恢复测试。真实三轮、两段独立材料、旧文件摘要保持、Vivaldi提交及刷新通过；本地160项后端、61项前端及类型检查通过，补充26项删除来源/重试检查通过。[台账](VERSION-CONTROL.md)和[控制图](PROJECT-OVERVIEW.html)为待集成草稿，尚未合入dev或运行CI。

2026-11-14：[应用工作空间研究](../capstone-app/2026-11-14-code-mapping.md)独立启动，基于dev9c855eb2；代码映射和19项定向检查通过，5项跳过。局部锚点、多选身份和恢复验证待研究；未实现或部署。

2026-11-14：PR107已合入dev0d682556，文档CI43571511523通过。[应用设计源文件索引](../capstone-app/README.md)保留3份DOCX和6份PNG；它们是研究参考，不替代现行企业基线。历史部署、结构化调用和Thinking说明与既有报告对齐；内网README精确文档门禁修正通过271项治理检查/3跳过；以上归档已由PR108合入dev9c855eb2，获批macOS治理CI43573233405通过118秒，临时分支关闭。

2026-11-14：PR106合入dev20b6cbc0，治理CI43570026586通过118秒；实际dev重建、默认App1.1.0及8新/47历史成果摘要通过。版本台账与控制图同步，旧段落保留过程记录。

2026-11-14：main b6b144c7/v1.1.0源代码发布已接受，CI43564049919双平台通过。
[接受回执](../reports/receipts/2026-11-14-v1.1.0-release-acceptance.json)记录精确tag/受检来源；
版本与控制回流dev在本地准备，复用已接受tag的治理检查270通过，尚未批准回流CI。
以下段落保留发布过程。

2026-11-14：[发布补修](../reports/2026-11-14-v1.1.0-release.md#linux-listener-repair)及
[机器回执](../reports/receipts/2026-11-14-v1.1.0-listener-repair.json)：首轮Linux连接重置，
fcc55dbc按现有连接预算修复TCP接收队列，3308后端及实际Linux60轮/真实任务通过。
macOS首轮47分07秒后SDK654通过/1失败；153d19ae修复同步假设，655项本地通过。
[SDK回执](../reports/receipts/2026-11-14-v1.1.0-sdk-fixture-repair.json)保留受控延迟对照。第二次CI未批准，main/tag未改变。下述段落保留先前验收过程。

2026-11-14：[v1.1.0发布记录](../reports/2026-11-14-v1.1.0-release.md)记录类型、依赖锁及测试入口修复；完整本地门禁及正式App构建通过，发布CI未批准。

2026-11-14：[v1.1.0发布候选](../releases/v1.1.0.md)按用户选定版本冻结；本地完整本地验收已通过，main合入和tag待接受。

2026-11-14：PR104已合入dev8d97596c，第二次定向macOS CI通过4分08秒；旧PPT与引用研究已归档，
当前仅新增用户授权的v1.1.0发布候选线。实际dev重建/默认入口恢复及47条历史下载摘要通过。
[收口回执](../reports/2026-11-14-presentation-integration.md)。下述早期段落为过程记录。

2026-11-14：[PPT 集成与引用研究收口](../reports/2026-11-14-presentation-integration.md)：
候选 29c0ce72 基于当前 dev；旧引用研究原 SHA 归档，剩余设计待办归核心演进笔记。
本地检查通过，重建和真实验证进行中，尚未合入或启动 CI。

2026-11-14：[分支归属审计](../reports/2026-11-14-branch-ownership-audit.md)明确PPT候选归dev，
引用执行研究独立暂停；旧Work草稿、历史模板、CI策略、R1设计及R0实验各有承接归属。
28个本地头原SHA归档，17个旧远端头及PR50关闭；14工作树与53个未提交文件未变。
[恢复映射](../reports/receipts/2026-11-14-branch-ownership.json)保留精确来源，不把归档当作功能合入。

2026-11-14：PR101已合入dev0616023f；[默认本地入口回执](../reports/receipts/2026-11-14-merged-dev.json)
记录规范重建、API/worker同镜像、默认App5173、原真实任务恢复及成果下载摘要通过。
6条部署引用线坐标检查无穿卡；最终控制文档已随PR102合入4b857ac9，文档CI通过。
IG1及云端规模接受保持独立；此处记录合并后回执，避免仅为快照自身提交号循环提交。

2026-11-13：[退役定向CI回执](../reports/receipts/2026-11-13-retirement-ci.json)
记录PR101受检源码20469225，macOS通过1分58秒。合并接口持续HTTP502；
实际dev仍2c4ac72e。图已刷新，未把通过CI误记成合入或部署。


2026-11-08：[独立评审与复核](../reviews/2026-11-08-session-skill-scope-independent-review.md)结论REQUEST CHANGES；原始意见与采纳/排除理由分开保存，IG1需修排除、内容身份和恢复路径，无运行代码变更或CI。

2026-11-08：[会话技能作用域](../reports/2026-11-08-session-skill-scope.md)记录406c7d7b及local-dev连接三区研发的两轮真实执行；配置冻结、排除、PG恢复与产品哈希通过，界面/独立审查未接受，无CI。

2026-11-08：[通用执行记录与8路队列](../reports/2026-11-08-tool-execution-lifecycle.md)记录最终本机源码b473fe0d及2b45bc49真实16项同批/源进程峰值8、产物哈希与刷新恢复。dev8da7dc76，待批准定向CI及PR集成；其他部署不变。

2026-11-07：[渐进发现v1实施与验证](../reports/2026-11-07-capstone-progressive-gateway-v1.md)：本机候选248865b1，首次执行零tools/list、断连后元数据与过程恢复通过；启动1.268/0.942秒，整轮110.45/133.55秒，性能未接受。独立审查及dev集成待完成，无新CI。

2026-11-07：[分段契约复验](../reports/2026-11-07-gateway-sectioned-contract-recheck.md)记录PR98及获批CI；控制PR99已合实际dev8da7dc76，图按当前HEAD刷新；完整读取归零、两项判断纠正，续轮复用与性能仍有缺口。

2026-11-07：[动态能力与网关建议](../reports/2026-11-07-gateway-capability-discovery.md)记录9773fca6本机候选、真实两轮方案及未通过的分析质量项；设计和计划见回执关联。未合dev、无CI。

2026-11-06：[网关自动协商修复](../reports/2026-11-06-gateway-auto-negotiation.md)三套dev已运行df4ddf61；已有会话切换、状态刷新和同一工作继续执行均经真实模型验证，客户端移除手动契约按钮。

2026-11-06：推进主图已精简为9个重要节点，109项细节移入折叠历史；部署引用与真实祖先关系保留。[三套dev部署](../reports/2026-11-06-three-dev-deployment.md)与推进图对齐：dev a4efea0e、main22cd1728同内容；研发快照tag已创建，三套dev均运行22cd1728，健康/源码/同镜像与真实短会话通过。

2026-11-05：[真实任务补修](../reports/2026-11-05-batch-regression.md)984131e3已部署local-dev；6链×2页实际并发4、12次查询、0工具错误，CSV下载哈希和刷新通过。原任务59/31调用组仍串行已定位；[网关缺包协查](../reports/2026-11-05-data-gateway-runtime-assist.md)通知已入队，未收到回复。

2026-11-05：[结构化工具批次](../reports/2026-11-05-structured-tool-batches.md)4ba17891已部署local-dev；141项/33环境跳过、11项新检查通过，真实模型两查询并发2及刷新恢复通过。同一组合会话共享最多4路，未知/写入独占。完整任务性能与归档后导出未接受；dev未合并，内网未更新。

2026-11-05：[理解耗时口径与单轮修复](../reports/2026-11-05-single-pass-understanding.md)核实用户103.7/13.0秒包含两轮；68bd1e07已在任务空闲后部署三区。单轮完整规划通过，尚不承诺页面耗时或两模型同时提速。

2026-11-05：[Thinking显示补修](../reports/2026-11-05-thinking-visibility.md)App22be9e5c已部署三区，66项/类型/构建通过；只更新App，未重启后端。用户算例本轮完成，三份产物下载哈希通过；数值内容未独立复核。

2026-11-05：[理解流与模型绑定修复](../reports/2026-11-05-intent-backpressure.md)cc50f8d8已部署三区；两模型真实理解及简短任务/恢复通过，完整病态算例尚未重跑。

2026-11-05 13:06：三区研发网关已连接并设为dky3-dev缺省；新会话确认来源可用。[回执](../reports/2026-11-05-dky3-dev-deployment.md)。

2026-11-05：[三区部署](../reports/2026-11-05-dky3-dev-deployment.md)已运行于192.168.72.66:5173，页面dky3-dev，独立存储与凭据；网关按用户选择待页面配置，真实任务验收未完成。

2026-11-05：[内网更新](../reports/2026-11-05-intranet-deployment.md)运行2b6dd8a3，四角色健康；真实任务理解超时，未验收、无标签，旧版本可回退。

16:44：内网 App 已换成 c0cacc597a79，脚本 index-D6zsKizj.js。页面仍是 intranet-dev · v0.1.0 · 6c55e6e，宽 HTML 表格在右栏内横向滚动。API/worker d501f0602126 与 native e4eb33b6a105 未重建。上一张 App 保留为 6c55e6ee-before-table。[回执](../reports/2026-11-04-intranet-deployment.md)。

21:11：[PR93](https://github.com/uukuguy/capstone/pull/93)已合实际dev6c55e6ee；获批macOS CI41641127761用时5分06秒，1502项App测试/构建及治理通过。字号来源2148db14，main和远端部署不变。[证据](../reports/2026-11-03-conversation-typography.md)。

20:14：[会话字号修正候选](../reports/2026-11-03-conversation-typography.md)2148db14修正初版遗漏的工作空间12px覆盖；正文/表格/行内代码统一13px，标题约16/15/14px；151项定向App、类型通过，用户截图同一会话复验及规范重建通过，未启动CI或合入dev。

19:45：PR92已合入实际dev7ad2529a；独立批准的macOS CI41629449461用时3分05秒通过，355Python/92跳过、216App及类型/文档通过。本机100项真实PG/线程验证通过；[补修记录](../reports/2026-11-03-capacity-wake-followup.md)。远端部署不变。

19:15：PR91合入dev c3a0c472；获批macOS定向CI4分02秒通过，最终页面复验通过。实际dev规范重建同镜像3bc47d1a，容量2；四份历史产物哈希保持。分支已关闭，main与内网/cloud/demo不变。[回执](../reports/2026-11-03-execution-capacity.md)。

18:57：[执行容量候选](../reports/2026-11-03-execution-capacity.md)在隔离分支实现，本机411Python/216App及真实双会话、继续读取和等待取消通过；local-dev临时b7dd440c/容量2。最终页面复验受睡眠及辅助功能阻塞，尚未合入或启动CI；dev仍f7d40163。

12:45：离线安装器权限测试修复已通过PR90合入dev f7d40163；获批macOS CI41579803266通过（212通过/3跳过，33秒）。main与部署保持原来源，研发服务器保持断开。

用户确认研发服务器当前断开；不再探测，已部署25c71f85及验收记录保留。

12:27最终快照：PR89合dev ef6effcb，获批macOS27s通过；内网已验收25c71f85，但最终SSH/HTTP超时，实时状态待链路恢复后复查。

内网验收标签`intranet-20261103-1206-25c71f85`已推送；main与运行来源见部署验收回执。

2026-11-03：[内网部署验收](../reports/2026-11-03-intranet-release.md)：main PR88合入0b68c607，双平台定向例外门禁通过；内网25c71f85健康、管理禁用，两轮真实任务/下载SHA/浏览器刷新通过。全量发布缺口保留，dev回流进行中。

2026-11-03：第四轮完整CI的macOS在旧默认模型断言失败；完整重建目标另有4项离线安装器失败，已记KNOWN-ISSUES与发布准备回执。定向main门禁例外待明确答复，内网未切换。

2026-11-03：[main与内网发布准备回执](../reports/2026-11-03-main-intranet-release.md)记录三轮CI、修正及本机分段发布检查；main与内网仍待更新。

2026-11-03：PR87第二轮CI类型失败已本地修复6c7722e8；完整本机发布检查运行中，内网更新已授权但待main合并。

2026-11-03：标签771259a7已推送；main PR87的首轮双平台CI治理检查失败，修正本地验证中，尚未合并。

2026-11-03: 内网 Skills/MCP 管理禁用开关216ce916已完成定向检查；源码待部署，运行来源保持不变。

2026-11-03: Skills/MCP安装、受管依赖、凭据与离线包本机验证通过；[报告](../reports/2026-11-03-managed-resource-installation.md)列明未完成范围。

2026-11-03: 现有Vivaldi已核对欢迎页和总览的运行来源节点、部署连线；开发摘要同步本轮四轮恢复验收。


2026-11-02: [版本台账](VERSION-CONTROL.md)及[总览](PROJECT-OVERVIEW.html)更新本机执行链修复与四轮验收；内网保持70c42dab。


2026-11-01: [Native worker session concurrency](KNOWN-ISSUES.md#native-worker-session-concurrency--2026-11-01)
is recorded for later work; no concurrency change in this deployment repair.

Intranet deployment is ready at http://192.168.72.63:5173/. Default dsv4 and
intranet gateway passed a 32.9-second CSV task with zero errors. Research is disabled.
See [deployment receipt](../reports/2026-11-01-intranet-deployment.md).

Unified main-path correction `2b347fc6` shares successful reads across direct and
composed calls, validates source tables before publication, and preserves model
network diagnostics. Focused checks, rebuild and 26-second live validation pass:
7 model responses, 8 tool executions, zero errors; reuse/refresh and CSV hashes verified.
The authorized summer rerun ended during confirmed network loss; full business
acceptance is not passed. No CI or automatic replay.
See [unified pipeline](../reports/2026-11-01-unified-observation-pipeline.md) and
[rerun diagnosis](../reports/2026-11-01-summer-rerun-reuse.md). Earlier entries follow.

Local0db2803a unifies task observation references and structured roots; b8ae7ba1
reduces redundant tool discovery. Fresh metadata task:21.9s,4 model responses,
4 tools,zero errors or repeated retrievals. Artifact hash and local image parity
verified. Full summer business acceptance remains pending; no CI or replay.
See [selector coordination](../reports/2026-11-01-gateway-selector-followup.md).

Local3e9c8c8e fixes executor identity and model-budget binding startup failures.
Real metadata validation completed40.7s:7 model responses,11 tools,zero errors;
second composition reused references with no gateway call. Ready/image parity and
artifact hash verified. No CI or historical business replay. Planning redundancy
remains separate from mechanism acceptance; see the main-path diagnosis below.

Local67650a8e restores runtime startup and deploys shared observation recovery diagnostics
and model context policies. Focused checks and readiness pass; no CI or historical replay.
See [main-path diagnosis](../reports/2026-11-01-lightweight-execution-recovery.md).

App df138a2d displays lightweight compaction records without extra model counts.
49 focused checks, types, existing-tab synthetic preview and local readiness pass.

2026-11-01 local source356b0e64: public Pi compaction lifecycle and bounded saved
observation reuse. Ready, same-image and focused checks pass; no CI or business replay.
See VERSION-CONTROL, live RESUME and the [execution audit](../reports/2026-11-01-execution-efficiency-audit.md).

Current local sourcebec075c3: reference-first startup and on-demand protected reads;
first model wait1.273s,total2.8s in the existing tab. See VERSION-CONTROL,
RESUME and the updated [implementation report](../reports/2026-10-31-latest-session-tool-errors.md).

App ad9078ef: blank-scroll recovery and concise call records;214 focused tests/types
and existing-tab trial verified. See VERSION-CONTROL and live RESUME for limits.

UI correction2e44b89a: completion preserves an already-visible instruction and
inlines token usage;151 focused tests/types pass. See VERSION-CONTROL and RESUME.

Latest verified work2026-10-31: backend6de15939/App4c7e56bf implement deterministic returned actions,
configurable tool capacity, readable diagnostics, public response intent and
completion focus. Local ready and same-image checks plus real short-task UI closeout pass; no CI/push/PR/cloud changes.
See JOURNAL and RESUME-NEXT-SESSION for exact recovery. Entries below are history.

Active startup repair2026-10-31: fix/gateway-entry-startup at565802f9, based on actual devc282dc8f.
User feedback: four searches preceded discovery on the fifth model response.
The candidate activates admitted gateway entry tools on the first turn; business tools stay on demand.
159 Python passed/32 skipped,14 JS, real SDK and types passed; independent review clear.
Not pushed, no PR, not integrated or deployed. This startup repair is active; generic-round reduction remains a separate gap.
Visible52.7s trial CSVbeijing_substations_5.csv preview/download5 rows passed, without speed acceptance.
Runtime productd9e24798/source61ec56c6/image989226e8 and other deployments remain unchanged.
Future trials use the already-open visible Capstone tab. Earlier integrated source82 records follow.

Final actual-dev snapshot2026-10-31: [PR82](https://github.com/uukuguy/capstone/pull/82)
merged c282dc8f; actual root dev and origin/dev match. Docs CI41147685192 passed2m42s.
PR81 runtime productd9e24798/image989226e8 and the other three deployments stay unchanged.
Nine prior root snapshots remain in stash adeb326b26ecf26cba82dd665ac1d81e2b5590b7.
VERSION/INDEX/HTML remain an explicit uncommitted final HEAD snapshot, avoiding a self-hash cycle.
Product branch is closed; docs closeout branch is merged and closed locally and remotely; retained worktree is detached at origin/devc282.
Visible Vivaldi taskthr_92098ce0f8f797425bca completed52.7s with27 tools and24 model responses/48.2s.
beijing_substations_5.csv preview and download are visible; the parent retains download/screenshot receipts.
Performance gap remains; no business reruns here.
Earlier product integration receipts follow.

Current integration2026-10-31: [PR81](https://github.com/uukuguy/capstone/pull/81)
merged as61ec56c6; current HEAD advanced to c282dc8f via PR82. Final40c4c2e4 passed
slim CI41145432600 in3m33s; prior d9 CI41144188892 passed4m2s.
Slim CI: Python627 passed/35 skipped in86.63s, App41 and JS35 passed;
governance229 passed/2 skipped in4.84s. Earlier
54.29s checks covered778 Python/41 skipped and remain a separate wider receipt.
Canonical local rebuild passed exit0, readiness200, healthy API/worker/PyPSA/native
on image989226e8c78d9c38111a722c22275f94feef6a8e9a754bba6537f10527f30e11.
App product revisiond9e24798244ca919dfb50cf09f2e926d5d4edf1e differs from repository
61ec56c6; dirty=false. Scoped cleanup passed. Only local-dev changed; other stages stay unchanged.
Directory taskthr_e7821b65e9b793665f98/attempt_fbabd51e4c871ebb completed in62.29s:
CSV5 rows, all downloaded artifact SHA checks and refresh restore passed.
View trialthr_807ed824f046e4e03a5e/attempt_580c4d414aa92e8d completed81.51s;
artifact SHA checks, refreshed snapshots, pinned-revision App open and189/189 read passed.
This is local protocol/task acceptance, not human browser rendering acceptance.
Performance remains unaccepted: directory62.29s included20 model responses/53.27s,
gateway1.19s,4 searches/3 loads/8 bash calls. Reduce generic execution rounds as a separate nonblocking gap.
Future lightweight business trials must start in the already-open visible Capstone tab.
[Final report](../reports/2026-10-31-gateway-dynamic-bindings.md).
Feature branch is verified and merged; local and remote branches are closed.
The worktree is retained on docs/gateway-dynamic-closeout; PR81 preserves source40c4c2e4.
No cloud/demo release, human-rendering or performance acceptance is claimed.
Earlier closeout entries below are historical.

Annotated milestone tag milestone-conversation-controls-20261031-06117a6e is
pushed at06117a6e; local verification only, not cloud/demo release acceptance.

Final 2026-10-31 repair closeout: PR79 and PR80 merged; actual root dev06117a6e.
All four conversation repairs and scoped validation are complete. Cloud/demo unchanged.

2026-10-31: conversation controls repair `8b2bd3b9` is on
`fix/conversation-small-items-20261031`; 172 focused checks and types pass.
Both canonical local rebuilds and real Escape/follow-up/refresh validation passed;
PR79 merged as25da0ae7 after focused App CI passed4m1s. Delete confirmation passed
user manual acceptance. See the [repair plan](../superpowers/plans/2026-10-31-conversation-small-items.md).

2026-10-30: execution-chain fixes integrated into dev; see [repair receipt](../reports/2026-10-30-execution-chain-repair.md) and [gateway handoff](../reports/2026-10-30-data-gateway-joint-diagnosis-handoff.md). Research mode remains planned; current focus is gateway and general execution validation. Older notes below are historical.

Earlier 2026-10-30 priority (completed integration): close lightweight execution work and integrate PR71
into dev. LLM pools are opt-in experiments; ordinary execution stays direct.
The [enterprise data research analysis discussion](../superpowers/specs/2026-10-30-enterprise-data-research-analysis.md)
and [roadmap](../superpowers/plans/2026-10-30-enterprise-analysis-roadmap.md) record
accepted future design, including explicit user acceptance of result revisions.
See VERSION-CONTROL.md and PROJECT-OVERVIEW.html for actual integration/deployment
state. The following October27 notes are historical, not the active priority.

Latest user priority: finish the non-diagram gateway work first. Diagram v2,
provincial drilldown and location work are paused. The user reports Beijing gateway
work complete; Capstone integration remains pending. Power-flow terminal integration
stays deferred. The [provincial scope/cache handoff](../superpowers/specs/2026-10-27-provincial-topology-cache-gateway-handoff.md)
is a retained follow-up, not active delivery. Visible business checks use new
conversations in the existing Vivaldi Capstone tab.

Final live snapshot (2026-10-27): [PR70](https://github.com/uukuguy/capstone/pull/70)
merged as f1e6e9fda332d324c4f6778a5325ee56c513f0cf. Documentation CI40416427472
passed in 1m35s. Actual root dev and the retained feature worktree are at f1;
remote feature/docs branches are closed. [PR69](https://github.com/uukuguy/capstone/pull/69)
at bcd1a5ad1d51b8ade53a305a5498ca6d557a2c7b remains the fixed product-integration baseline.
VERSION/INDEX/HTML remain uncommitted final merge-identity snapshot/checkpoint residue
to avoid a self-commit cycle; canonical content is already integrated by PR70.
Required CI40409319046 passed on 519bf75f in 27m16s. The feature branch is closed
for development as a merged source; its worktree and recovery references remain.
Runtime stays ed0c5ff2; fixed business acceptance stays 214c2e23. The actual-dev App
entry is verified: feature Vite PID54072 stopped; root make capstone-app-dev launched
PID92924 on port5173. lsof confirms ROOT/packages/capstone-app as cwd; entry was
checked at bcd1a5ad and the checkout is now f1e6e9fd. API readiness is 200; refreshing the existing Vivaldi thread restored CSV
downloads and products. Effective local-dev content remains ed0c5ff2 because
localBuildIdentity excludes document/test changes. Root documents are restored; the earlier
scoped stash reference remains in outputs/control-recovery-20261027/stash-ref.txt.
Initial CI40396162810 failed type checks in 3m28s; 4c70736e fixed both nullable
values (Pyright zero errors, 47 broker tests in 0.20s). CI40398582352 then failed
on the missing model.artifact.import guide; ed0c5ff2 fixed guides and stale contract
assumptions (39 passed). CI40402480242 failed on an old simulator discovery set;
e913c450 updated simulator/Pack expectations (59+2 passed). CI40405274111 failed
on a flaky backpressure test after 24m15s. Fix 519bf75f uses an Event and controlled
deadline instead of sleep(0.2); 46 file checks and ten repeated six-case runs passed.
The local full agent suite passed 2331 with 147 skipped in 144.92s; Pack passed 145
in 1.17s. Model-capability, local-rebuild and generic-tools checks passed. These
local checks remain distinct from the passed required PR gate.
Direct Git access first timed out; the earlier successful push used
the existing system proxy at 127.0.0.1:7897 without changing global configuration.
Dynamic admission (7507ce58), relay (869c482c),
initialization guidance (11e91972) and menus (1d953595) are deployed.
The canonical ed0c5ff2 rebuild passed; API and all three workers share image
sha256:cad1795d62599748f79190968b7877f96d2e43070fe36e61ac77261056651aa6.
All roles, including native, are healthy with zero restarts; scoped cleanup is complete.
Existing Vivaldi thread thr_260fbf7ddde61dd0dd89 retained all products after the
rebuild and refresh. No business calls were repeated. The earlier c470 image at
214c2e23 supplied the following fixed business acceptance evidence.
Vivaldi checks passed: ten scopes in 21s with three tools/four model requests;
five correct Beijing samples in 54.7s; same-conversation statistics/CSV in 61s,
mean 6021.43852. Product-role guidance and the misplaced output manifest were fixed
by 60468ba0/214c2e23. The final real retest took 76s/four tools: CSV is the main
product, statistics notes support it, and both restore after refresh without another
gateway query. Independent review has no Important/Critical findings; 13 Python
and seven JS focused checks passed. Timing still varies; this is not a claim of
complete performance optimization. Cloud/demo/main are unchanged.
The earlier 214c control graph passed Vivaldi source-edge and text/card checks.
This refresh generates the actual ROOT dev graph once, showing bcd1a5ad as a real
node and retaining the ed0c runtime and fixed 214c business-acceptance nodes.
The coordinator will check the new layout and source edges in Vivaldi; that check
is pending. See [the self-description and workbench report](../reviews/2026-10-27-mcp-self-discovery.md).

Previous boundary (historical): dev was 9d691624 after PR68 merged.
Required macOS CI 40339429930 passed on f9010be5 in 12m31s. Root fast-forward
preserved dirty documents through retained stash 159959f08cec3753d6e5f2f47f75419073a1906c.
The active branch feat/gateway-electrical-views has fix HEAD 3c7ace95, with broker
fix e0cc9552. Report commit 407184fe records real MCP self-description
trials: all 54 detailed tool schemas matched in 2.398s; a fresh enterprise context
made 20 calls and gave evidence-bounded analysis. A fresh grid context made
19 calls, including a 40s inspection timeout; the model view remained preparing.
An alternative directory path found eight busbars, two transformers and 14 lines.
These trials do not establish deployed Capstone Provider or workbench acceptance.
Minor issues are deferred. The main recommendation is bounded, diagnosable
continuation for long operations; the timeout alone does not prove a gateway defect.
Capstone still blocks eight published tools in its static list, including
discover_gateway and describe_gateway_contract, and discards initialize instructions.
Source commits d3a8f1a6 menus, 8fd7e93f Authority, c45af505 broker and 1d953595
host menus are not deployed. Three Important Authority findings—dtype, switch
references and demo quality binding—have fixes implemented. Independent review
passed in 5.49s: the original three reproductions and omitted boolean columns
were rejected without creating context; grant flags matched exactly. No Important
findings remain in that scope. This is source review, not deployed acceptance.
Authority focused tests passed 83 in 28.30s; broker tests passed 47 in 1.05s.
Actual East reimport retained demo=true/real=false. The subsequent AC solve did
not converge and saved result 8ccd295c; this is not calculation success. C is not complete.
See [the self-description trial report](../reviews/2026-10-27-mcp-self-discovery.md).
Earlier source checks, which do not validate all the new changes:
Source checks: root 171 passed after a NO_PROXY recheck of two proxy failures (1.94s);
agent 221 passed in 23s and JS eight passed in 0.3s. A separate 55-test
MCP/electrical provider check passed in 3.97s. Historical gateway release05 published
52 tools and seven models. The current menu lists ten models; this does not establish new self-description acceptance.
New API and three-worker image:
2a8f632b154f5068b013c3de7e3d67008d04c32ff5dd53f6d4b053603122d64c, from 9e01f5dc.
Native image is unchanged. The canonical rebuild exited 2 on a native inventory
generic RPC rejection. One automatic restart restored native health. The root
agent started the already-created API/workers. At 2026-10-26 23:56:58, ready was
200 and API/three workers were healthy with the same image; native was healthy,
with one restart.
Do not count this as canonical exit 0. The earlier 838 build (image prefix 5be)
passed. Protected North/East eight streams/pages/reopen checks passed on the prior
image. Source-only catalog metadata preparation took about 440 seconds, a recorded
performance issue; no solve ran. New real B validation and final UI checks remain
pending. C is incomplete because the Authority import interface is not connected.
Second-build scoped cleanup exited 0; receipt:
outputs/electrical-integration-20261026/gateway-self-description/cleanup-receipt.json.
HTML is generated once for the 3c7ace95 boundary. Runtime remains 9e01f5dc;
new source is not rebuilt or deployed. Other deployments,
main and PR states are unchanged.

Previous boundary: dev was 32d72c28 after PR67 merged normally
at 13:18:09Z. Required macOS CI 40327531795 passed on de648f58.
Earlier CI 40322509147 had one continuation fixture failure (2183 passed,
147 skipped); 40325864702 had a no-progress failure. Their intermittent root
cause is unconfirmed. Diagnostics remain; the record does not claim a fix.
The product diff from ce185 to 32d72c28 was empty. This was development integration,
not full analytical acceptance. Commits271d752c,2b67b2e3,6f61185f and1321831d
cover ledger replay, unified entry, adaptive execution and the type guard.

Historical runtime, superseded by the new candidate: the 429d3a35 build had
product bytes matching ce185a14. API and all three workers used image
03c1721293d1919ee43159cc159230373f815d091f16381b183e45e4cd11db5f;
native image is1b8533cf1b060fdda697f18b88a848803cc5fec787dd5d2e7537bfcabf0a7774.
The canonical rebuild exited 1 because native resource seeding exceeded its
120-second health window. Native became healthy after about three minutes.
An explicit start of the already-created API/workers restored all five roles;
ready 200 and API/worker image identity passed. Scoped cleanup passed, recorded
in .worktrees/electrical-diagrams/.capstone-agent/cache-maintenance-electrical-20261026.log.
This was a recovered rebuild, not a canonical exit-0 result. App 5173 serves
the active implementation worktree; its new rebuild and live check are pending.
Root dev 32d72c28 was checked earlier at PID 22505.
Real inventory attempt36e273a93479fde7 took12.542486s against91.583562s:
one gateway call, seven scopes, no graph or child task.
Deep Research activation passed one real delayed-upgrade check: attempt
4f3af7f303878605 in thread034c8790449839d745ee took98.652914s.
One gateway call was reused by three tasks without a duplicate query.
The4538-byte report b808554812adaebf-grid_model_scope_notes.md and task view
were inspected in Vivaldi. This is scoped evidence, not full acceptance.
Delivery was limited: one observation association was not admitted and remains
unverified text, without a whole-task retry. The downloaded report hash is
9dfcfa8c2c79891084a8b78bdba96e104907d28a22644b4e639c3f4006f924fc.
Earlier candidatee320142d added worker publication tests:15 passed.
Product sourcece185a14 follows20ae9445 and a73f9470. It limits menu handoff to
isolated organizers; task executors retain ordinary tools.22 focused SDK checks
pass. The ce185 rebuild is ready. Required CI passed after scope selection was
corrected. Earlier intermittent failures remain recorded. Stop/follow-up checks passed:
0e6afeba cancelled the running tool, then cbef9eff answered only5.
See [the adaptive-loop record](../reviews/2026-10-26-adaptive-agent-loop.md).
The1321831d guard passes Pyright with zero errors.
Deep Research starts inactive but available;
the agent can activate it at any cycle. Cloud, demo and main are unchanged.
The canonical [control graph](PROJECT-OVERVIEW.html) was regenerated.
Browser layout and edge inspection remain pending while the user is typing.

The merged branch feat/purpose-electrical-diagrams reached f9010be5, based on
9843692c. Commits 0f5c4f6b, 9370ae9e and 429d3a35 add scope discovery,
electrical projection/layout and workspace wiring; e337c6d8 refines routing,
and afeedbba applies instruction views over saved source navigation.
It merged dev in 0a5ab4d6; d988033b records the gateway response, and 6db7e673
fixes scope titles. PR68 merged it into dev 9d691624 after required CI passed.
Vivaldi displayed the real 57-node/56-connection station in the earlier checks.
The gateway's new publication is being connected by feat/gateway-electrical-views;
offline checks do not establish live acceptance or completion of C.

The user accepted generic grid model layers by purpose: overview, electrical,
powerflow and optimization. This is a design decision, not an implementation
claim or a North China special case. The data-gateway owner implements its own
model capabilities; Capstone supplies the application handoff contract.
See the [purpose-aware grid model handoff](../superpowers/specs/2026-10-26-purpose-grid-model-gateway-handoff.md).

Previous delivery (2026-10-26): code PR64 merged as78f81e66 and control PR65
merged as actual dev2c957c1c after
scoped macOS40232655933 passed. North source rendering, model release, native
business delivery and exact source replay passed; actual App5173 restores the
57-node/56-connection Chaoyang view and opens saved products. See
[source/scale verification](../reviews/2026-10-26-grid-scale-source.md).
Hardware120k/239300 cases and actual North52625/48319 full source load passed.
Same-Thread business follow-up saved five verified files; the original failed
execution remains recorded. Esc no longer hides navigation. Vivaldi reused its
existing tab; product16aa9b82 is integrated, not a cloud release. The North model
build returned explicit quality/construction gaps and no numerical result.
Credentials and user data remain protected. Cloud/demo/main are unchanged.

Historical boundary before this implementation:

Earlier boundary (2026-10-26): PR62 merged as `364aa6e9`; actual root dev was
fast-forwarded and App5173 now serves that checkout. Content revision0dcbd466,
backend/native source byte checks, readiness and scoped cleanup passed. The
accepted source80c11e10 passed scoped macOS40220567507 and independent review.
See [Thinking/task-state verification](../reviews/2026-10-26-streamed-thinking.md).
There is no session-wide business goal; targets belong to actual organized tasks.

Next authorized delivery is the complete100k+ topology implementation and real
North China source-view/question verification. Its
[owning baseline](../superpowers/specs/2026-10-25-grid-topology-view-requirements.md)
now records the gateway1.30 publication and successful source reads. The large
renderer is not implemented yet. Credentials remain only in ignored protected
operator authentication state. Cloud/demo/main/user-local are unchanged.
The [implementation plan](../superpowers/plans/2026-10-26-grid-scale-view.md)
owns the active renderer, source API, workspace integration and real acceptance.
Resource relevance is determined per instruction; the focused native policy
change7e079c91 is verified locally but not yet rebuilt or integrated.

Final snapshot (2026-10-25): actual ROOT dev HEAD is `77109781`.
[PR #61](https://github.com/uukuguy/capstone/pull/61) merged at 14:50:56 UTC;
documentation CI40203874616 passed in 83 s. Closeout is complete. PR60 commit
`6f9ca536` remains the fixed code milestone, not the current HEAD. App content
stays at `afe173cf`; its repository position is now 77109781. Feature/control
branches are historical merged sources. VERSION-CONTROL.md, INDEX.md and
PROJECT-OVERVIEW.html remain uncommitted final snapshots to avoid a self-hash
cycle. No further commit, PR, build or model rerun is required for this snapshot.

Post-merge check note (2026-10-25): automatic dev push run 40202723488 failed
the old `test_pi_delegation::test_request_budget_cancels_and_deduplicates_events`:
its 0.08 s budget expired before the first event, while the assertion expected one.
The merged 6f9ca536 tree exactly matches passed PR source 9367fc2b (empty Git diff).
PR60 acceptance is unchanged. This is a non-blocking test-stability follow-up;
no production change or broad rerun is planned. See the
[review record](../reviews/2026-10-25-unified-conversation-diagnostics.md).

Unified conversation and diagnosis (2026-10-25):
[PR #60](https://github.com/uukuguy/capstone/pull/60) merged as `6f9ca536` at
14:32:29 UTC. This is the code milestone; current dev HEAD is 77109781. Tested source
`9367fc2b` passed macOS run 40201683198 in 8 m 11 s; the affected-parts step
took 6 m 14 s. It did not run unchanged full professional suites.
The earlier broad product run 40198028306 was cancelled at 17 m 11 s as
overscoped. Scoped run 40200263790 passed backend checks (2,069 passed,
146 skipped), but had one old App SSE readiness-test failure (957 passed).
Test-only fix 9367fc2b reproduced it with 100 ms replay delay, then passed
8 focused tests in 3.51 s before the successful final CI run.
Runtime source remains `afe173cf`: all 84 file hashes match merged dev `6f9ca536`,
so no duplicate backend rebuild or paid model run is required. Root App5173
reports content revision afe173cf and current repositoryRevision 77109781. The same
Thread/Work restores grid evidence, the current answer, IEEE39 selection and the
normal composer. Readiness and scoped cache cleanup pass; only the owned Vite
process was restarted. Control metadata was accepted through PR61.
Model handoff,
actual process focus and durable bounded diagnosis are implemented. Initial
checks passed: 2,170 backend tests (2 skipped), 658 Kernel, 144 Pack, 15 client
and 3 registered checks. The final tool-focus UI `f86465fa` passed 958 App tests.
User Stop→new-instruction feedback exposed retained pending input. `bad830c7`
supersedes it for new instructions and keeps explicit retries exact; six regression
cases failed first, then passed within 74 related memory/PostgreSQL checks.
`00fb086d` adds a one-shot diagnosis report without IDs/begin/finish, with scoped
3-correction and 2-ignored-repeat limits shared by parent/child execution. Published
historical policies retain exact replay. The 107 Python and 26 Node checks and Pyright pass.
Real replay on 00fb still replanned the stopped task with the new task.
`bd386585` labels the retained Work goal as background; `48fe84e1` keeps terminal
status in native history. `afe173cf` skips the diagnosis watcher when no grant
exists. Its two SDK regressions failed first, then passed. The full native SDK
suite passed 367 tests in 16.96 s; backend passed 2,207 tests with 2 skips in 148.34 s.
The same real Work completed direct answer in 16.203 s, tool products in 70.620 s,
production-data research in 207.959 s and registered IEEE39 calculation in 26.4 s.
Saved CSV/README, sample statistics and Authority-admitted projection/evidence
were checked. These are separate results, not full acceptance. Source 816 fixed
the empty-workspace HTTP and child diagnosis observation allowlist. Its diagnosis
run was cancelled after about 226 s and 19 invalid metadata retries; three process
products remain. The new simpler report and Stop fix still need real acceptance.
Current source afe uses image 012d101db1fd across API/three workers and native
aa1b86ffa8b7. All 84 exact source hashes and readiness pass; cache receipt
211057-30406.log is saved. The fresh stopped-task/new-process test passed in
89.073 s on Thread thr_832dff3c85e0259ed969, Work work_dd109ea8c398b5776426.
Its graph contains only inspect-processes; the answer states that the old CSV
task was cancelled and was not resumed. PID/name CSV and notes are saved, and
browser refresh restores products and the normal composer. The 89 s duration
for this simple task remains a non-blocking optimization gap. Diagnosis recovery
attempt_c943fed923157cdd passed in 178.175 s (about 88 s queued and 90 s executing).
It reused saved diagnosis/probe state without recalculating the CSV, saved one
host report with zero rejections, and retained reported_only/advisory/retain_gap.
The 3,545-byte 诊断恢复说明.md has SHA256
023fc091a4c56d92a9b7aa66b61a7b17e0bd1fc9ffab3fcaf5a61581d6fad34d;
host state was checked. Local validation and PR60 integration are complete for
this slice. Actual-dev entry verification and control PR61 closeout have passed.
Prior failed runs remain recorded.
Root App5173 is the verified dev entry. Candidate App5174 is not needed to prove
the merged entry. Cloud-dev and both demo sources remain unchanged.
See [the control graph](PROJECT-OVERVIEW.html),
[verification record](../reviews/2026-10-25-unified-conversation-diagnostics.md),
[design](../superpowers/specs/2026-10-25-unified-conversation-diagnostics-design.md)
and [plan](../superpowers/plans/2026-10-25-unified-conversation-diagnostics.md).

Gateway integration focus (2026-10-25): VERSION-CONTROL.md and
PROJECT-OVERVIEW.html include design0d20a8f2, runtime22e61786 and PR58 merge48da021b.
[Real model acceptance](../reviews/2026-10-25-enterprise-data-gateway.md) records
research/follow-up, source values, protected mounts and browser recovery.
Required dev checks/integration passed. Model delivery remains topology only.
PR58 uses a bounded native-runtime development gate after the user's CI scope
correction; CI40172250793 passed in16m09s. Lifecycle and acceptance records
describe the retained consumers; full release gates are separate.

2026-10-24：[会话阅读状态与缓存验证](../reviews/2026-10-24-session-view-cache.md)记录内存LRU、磁盘阅读状态、冷/热切换验收；[缓存契约](../superpowers/specs/2026-10-24-session-view-cache.md)说明自动释放与业务归档的区别。

2026-10-24 22:52：中断恢复后的界面复验见[工作空间记录](../reviews/2026-10-24-workspace-navigation.md)；927App/类型/doctor、真实归档分页和本地规范重建通过。当前合并状态见[版本台账](VERSION-CONTROL.md)，下一集成边界见[恢复记录](RESUME-NEXT-SESSION.md)。

2026-10-22当前校准：规划策略属于共享执行层，应用/Pack仅适配授权能力、来源、领域约束与交付。App1.13/Pack1.11先验证研究入口，电网/复杂聊天未接通。原始请求235939三路并行64.165秒，但218.375秒按failure收口、无报告，不通过146秒（145.914727秒）基线。步骤号和标题行计量已修订，282项App检查/类型通过；独立复审未完成，无Git/cloud/demo变更。以ROOT最新RESUME和编排修复记录为恢复入口，不继续采用旧263.896秒口径。

- 2026-10-21：149秒为当前基线；已找回17:30记录，21:45误跑不计并行验收。执行图计量显示已修复，280项相关测试/类型通过，规范重建ready；规划过度合并仍开放。见[编排修复记录](../reviews/2026-10-20-subtask-orchestration-repair.md)。

- 2026-10-21：[企业研究应用与编排恢复](../reviews/2026-10-20-subtask-orchestration-repair.md)：新版自主有界执行与limited输入独立复核通过，R1/R2关闭；209JS/190Python通过、1可选PG跳过，规范本地重建中。142026于379.306秒取消无交付。[整链计划](../superpowers/plans/2026-10-21-graph-execution-chain-repair.md)仍待原业务指令自主规划、真实并行及可用交付验收，技术提示探针不算正式验收。

- [应用容量审计与修复](../reviews/2026-10-18-application-capacity-audit.md)：当前交付前置工作；统一初始化配置、明确容量失败及制品保留。关联[实施计划](../superpowers/plans/2026-10-18-application-capacity.md)。实际重建与真实研究交付仍待验收。

- [研究长链路效率与断流诊断](../reviews/2026-10-18-research-round-efficiency.md)：当前活跃验证；真实Provider复现4MiB转发截断、跨轮文件复用修复与上下文/构建流量核对。验收状态以版本登记和恢复记录为准。

2026-10-18 03:32：真实浏览器在独立企业研究会话上传1,077,936,128字节文件，56%暂停、刷新后重选原文件续传完成；服务端SHA与本地一致，刷新后上下文目录可见资源v1。上传入口已接分片进度/暂停/续传/取消，25项相关测试和类型检查通过。规范重建91d65912478d ready。当前只完成存储与恢复；按资源引用接入隔离执行器及按需分析仍待实现，不计GB分析验收。未提交、未合dev，其他环境不变。

2026-10-18 03:10：顶部导航与会话标题合并，统一研究会话状态栏；输入工具合为一行，历史整理收入设置。1440/768浏览器检查无横向溢出，工具栏28px；类型检查及110+29项相关测试通过。资源协议已实现分片、恢复、取消与哈希校验，真实HTTP+PostgreSQL+临时磁盘完成1,077,936,128字节上传及重启恢复（19.19秒，峰值RSS441810944字节）；40项后端检查通过。尚未接通GB浏览器上传及智能体按需读取，不能计完整资源验收。增量未提交、未合dev，云端和用户环境不变。

- 2026-10-18 02:01：[研究交付记录](../reviews/2026-10-18-research-autonomous-delivery.md)：真实界面上传和自然继续请求产出独立HTML报告，7图6表；指令预览真实状态/耗时已接入，持续修订与GB资源验收仍开放。

- 2026-10-18 01:50：[正式设计§9](../superpowers/specs/2026-10-15-enterprise-design-final.md#9-企业文件资源与任务上下文2026-10-18-用户确认)固化GB级及更大文件、存储与上下文分离、恢复及独立验收要求；[研究交付记录](../reviews/2026-10-18-research-autonomous-delivery.md)区分真实界面上传、初轮失败及自然反馈续跑，不能以小样例降低设计要求。

- 2026-10-18 01:22：[研究自主交付](../reviews/2026-10-18-research-autonomous-delivery.md)：按用户确认撤回此前报告代表自主验收的解释；研究Pack方法、成果用途契约和Pi进展漏投影已修复，真实原始请求验收待进行。

- 2026-10-18 00:45：[15分钟样例真实验证](../reviews/2026-10-18-enterprise-research-15min.md)：真实分析、引用校订与任务交付通过；6图13表、359条指标，122项独立核对通过；完整输入与审核工作簿一致。

- 2026-10-18 00:00：[Demo1真实验证](../reviews/2026-10-17-enterprise-research-demo1-live.md)：修订报告61天核对通过；任务交付v1重建后恢复和真实后续引用完成。长分析600秒截止，仍待正常收尾。local-dev镜像d39d3ac86bb2，未合dev或更新云端。

- 2026-10-17 23:40：[Demo1相近样例真实验证](../reviews/2026-10-17-enterprise-research-demo1-live.md)记录四份合成输入、真实报告与图表、62项数值核对及续跑故障。单文件审核样例已提供；完整分析续跑尚未通过，正在本地验证。此记录补充基础小文件闭环，不能用前一项成功替代复杂任务验收。

- 2026-10-17 22:30：[企业研究真实续写验证](../reviews/2026-10-17-enterprise-research-live-continuation.md)记录任务交付v1→修订v2→刷新引用→新摘要闭环。镜像bdae9325a9fb已ready；基础链路真实通过，电网循环内Pi委托仍待接入。

- 2026-10-17 20:55：VERSION-CONTROL记录持续会话候选与Pi启动修复联调；界面视口恢复、资料和交付离线检查已验证，完整本地任务验收待完成。

- 2026-10-17：核心主线调整为过程制品、显式引用和按需任务级交付。model-decision工作区已将新计算集合标为process_output，旧集合仅按指令级读取；33项后端、18项前端及类型检查通过。完整交付账本、失败制品和跨Work引用仍待实现，未集成部署。

- 2026-10-17 18:53：标题链路工作区增量已接入服务端rename_session命令、独立标题修订、PG列与快照/列表及前端解析事件；52项后端（含独立PG）和71项前端检查、类型检查通过。未提交/集成/部署；编辑UI、自动命名调度与创建预设待实施。

- 2026-10-17：持续会话标题状态转换已在 feat/work-attempt-binding 工作区实现，8项单测通过；尚未接入会话账本、命令或界面，未提交、未集成、未部署。用户手动命名接管及晚到自动候选保护已覆盖。

- 2026-10-17：[持续工作会话设计](../superpowers/specs/2026-10-17-continuous-work-session.md)与[实施计划](../superpowers/plans/2026-10-17-continuous-work-session.md)已按用户确认更新。对象先行、目标可演进、过程制品含失败、两层自主推演；新增能力尚未实现，不改变已记录部署来源。

- 2026-10-17 17:48：工作台候选15980389已登记到[版本控制](VERSION-CONTROL.md)与推进图；任务结果分组与诊断分层已实现，规范本地重建进行中。专业任务/通用聊天入口、主要工作对象及左栏顶部重设计已确认，尚未实现，不计为已交付。

- 2026-10-17 15:52: PR #53已合入dev `f5eda4e4`。IEEE39为主要验收线，PyPSA限一个用户样例。local-dev `4120e57b`规范重建与同源检查通过；PyPSA旧会话及需求口径已复验，IEEE39负荷变化计算通过但发电机归属解释仍有错误；PR #54检查中。[验证记录](../reviews/2026-10-17-shared-dialogue-adaptation.md)保留失败证据与实际范围。

- 2026-10-17: PyPSA附加真实试验发现静态负荷误读；effc9ccd已在Authority/Pack修正，126项回归及类型/评审通过，规范重建复验中。推进图新增精确修复来源，未把原错误回答计为通过。

- 2026-10-17: 用户授权后，local-dev共享工作台完成普通问答、IEEE39潮流及结果追问三轮真实对话，结果自动展开与刷新恢复通过。c9e57152无模型后端另已离线验证，未部署；PR #53完整CI第2次运行中。

- 2026-10-17: local-dev已规范重建`00a8cd85`，API与双worker各1153文件同源；570项App、88项真实PG及历史/结果/拓扑/新建入口通过。PR #53检查中，完整新回答验收另列；推进图部署边已指向精确来源。

- 2026-10-17: `6f1c3412`按原型修正工作台层级并保留成熟对话；569项App、构建与独立复审通过，静态浏览器检查覆盖1440/1280/390/1920；实际入口与业务验收仍待核验。[验证记录](../reviews/2026-10-17-shared-dialogue-adaptation.md)。

- 2026-10-17: [架构功能校准](../reviews/2026-10-17-enterprise-design-alignment.md)区分已复用资产、过渡偏离与未实现项。本地应用候选b703e37b进入推进图；8685d46b布局被否决，按定稿原型修正中，未合入dev或部署。

- 2026-10-17: 研发先复用成熟电网对话并回归原样例；不是普通/研究/电网模式硬切换。Harness统一自主组织，回复动作按真实产物呈现。`feat/model-decision`已启动共享界面适配，native后端改动保留待续、RPC父链未验收。

- 2026-10-17: PR #52已将正常对话交付标准合入dev `45913f1c`；公共对话能力完整复用，原应用专用控件按Profile适配。[推进图](PROJECT-OVERVIEW.html)已对齐三线HEAD与实际部署，应用实现仍在研发。

- 2026-10-17: 用户撤回简化对话区验收；[正常对话实施计划](../superpowers/plans/2026-10-17-enterprise-normal-conversation.md)要求新任务即会话、Profile预配置、统一发送执行及完整成熟对话功能。PR #50草稿，内部后端资产保留；macOS研发规则已由PR #51合入dev a8caeff2。

- 2026-10-17: [统一实施计划](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)当前切片为[Work绑定真实Attempt与研究状态](../reviews/2026-10-17-work-attempt-binding.md)；feat/work-attempt-binding开发中，运行与集成状态仍以已验收来源为准。

- 2026-10-17: [设计定稿](../superpowers/specs/2026-10-15-enterprise-design-final.md)记录`enterprise-research`/`grid-analysis`命名、内网缺省与可选联网增强；[三线计划](../superpowers/plans/2026-10-16-three-line-delivery.md)保留现有分支映射。

- 2026-10-16: [Work账本与无模型入口](../reviews/2026-10-16-thread-work-ledger.md)候选35e014df：同一账本、对象CAS、幂等恢复及旧专业历史视图；独立前端已撤掉并按既定设计复用修正；PR48双平台通过，已合入dev d86cc4ef，持续执行未接通。

- 2026-10-16: [Pack按需准备](../reviews/2026-10-16-application-pack-selection.md)经PR #46合入9eb84a34；双平台foundation检查通过，local-dev来源20226bf0同源；推进图区分实现、集成及部署。

- 2026-10-16: [Thread版本协商](../reviews/2026-10-16-thread-version-negotiation.md)经PR #44合入32f18d24：双平台短CI通过，local-dev来源a2efb791同源及浏览器检查通过；保留旧跨域服务、会话和草稿，v2及无模型入口仍待实施。

- 2026-10-16: 推进图补充977601f9固定节点；dev实际HEAD动态入图，同提交合并显示，避免只有顶部HEAD而无图节点。

- 2026-10-16: [Task 2研究归属切片](../reviews/2026-10-16-work-research-identity.md)：Work身份独立于模型；组件实现与生产协议/前端接入范围分开记录；开发CI依赖范围及实测耗时单列。

- 2026-10-16: d4600ddc作为实际研发控制节点进入dev主轴，按Git祖先关系连接d8fe6e27；顶部HEAD标识不能替代用户要求的图节点。

- 2026-10-16: 推进图区分当前分支HEAD、历史控制合并34cf695e和最近产品集成节点d8fe6e27，避免将历史节点标为当前开发位置。

- 2026-10-16: 推进图三线卡片新增实际分支HEAD；合并及同步分支后重新生成，当前控制接受点34cf695e明确可见。

- [main/dev收口](../superpowers/specs/2026-10-16-main-dev-convergence.md)：对话应用进入发布维护，企业自主执行收口dev；Pi分支待验证合入，未发生部署。

- [协议决定](../superpowers/specs/2026-10-16-enterprise-protocol-decisions.md)与[前置基线](../reviews/2026-10-16-enterprise-protocol-baseline.md)：v2迁移、答复生效及检查来源已细化；既有43项测试及离线探针通过，完整执行桥仍待实现验证。

- [持续推进约束审查](../reviews/2026-10-16-enterprise-progress-constraints-review.md)：缺资料可启动发现、unknown按依赖隔离、附件局部提交；明确权限/专业证据/必要持久化边界仍保留。

- [场景边界审查](../reviews/2026-10-16-enterprise-scenario-boundary-review.md)：示例不转成框架业务职责；已修订设计与计划，协议迁移、状态及检查来源已有设计决定，运行验证仍开放。
- [架构基线v1](../superpowers/specs/2026-10-15-enterprise-design-final.md)与[实施计划](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)：统一自主组织、复用既有业务资产；实施契约修订中，生产验证开放。

- [企业设计完整性评审](../reviews/2026-10-15-enterprise-design-readiness-review.md)：保留首次R1–R7发现，并记录定稿补充及设计检查；生产验证仍开放。

- [Demo2已有拓扑来源](../design/ieee39-recorded-topology.md)：IEEE-39已记录电气拓扑，复用现有组件布局/符号；不与合成方案数据绑定。

- Demo2原型补充：候选切换、影响图表、验证依据与旧结果失效交互已检查；合成数据和真实专业证据明确分离，详见[界面契约](../superpowers/specs/2026-10-15-enterprise-task-ui-design.md)。

- [执行与成果契约](../superpowers/specs/2026-10-15-enterprise-execution-contracts.md)：通用任务协议、恢复和版本关系；Demo1专业图表的数据、复现、报告级导出与独立检查要求。设计未实现。

- [企业任务界面契约](../superpowers/specs/2026-10-15-enterprise-task-ui-design.md)与[交互原型](../design/enterprise-workspace-prototype.html)：统一全宽多会话框架，Demo1报告与Demo2模型/决策视图；桌面及手机交互检查，未接运行服务。

- [Demo1通用执行评审](../reviews/2026-10-15-demo1-general-execution-review.md)：通用链路与外部专业资源，已列SPI、数据处理、产物和恢复缺口及验收矩阵；未实测。

- [Pi企业自主执行设计](../superpowers/specs/2026-10-15-pi-enterprise-execution-design.md)：方向已确认；ApplicationProfile使能、多Pack协作、自主推演、前端与恢复契约草案，未实现。

- [Pi新dev基线适配](../reviews/2026-10-15-pi-dev-baseline-adaptation.md)：98e7d0e接入f209fb1，保留原生资源与自主研究；本地检查与复查通过，未合入dev或部署。已确认统一Pack治理与Pi生态结合长程组织，尚未实施。

2026-10-15控制核对：dev及App5173已为f209fb1，PR #29双平台通过；packages与f300无差异，后端保留f300已验证来源。版本台账及生成图同步当前来源、PR与已关闭分支；e2原交付包和其他环境不变。

当前工作：PyPSA派生结果投影和AC调度输入两项修复已实现、独立审查及针对性检查通过。精确候选c638e0992e49d300e760e89d07aff63ef6eca1c5在Apple ARM宿主的Linux AMD64模拟环境完成原区域三轮及补充AC-only第4轮；没有重新dispatch，5个operations投影completed且模型修订/证据正确。南部机组第3时段增量9.999984503 MW，最大AC残差约0.00004649 MW，小于0.01 MW。PR #28的Linux/macOS required CI run38723131332全部通过，已正常合入f300d1f375ef20af005840a60af47b5e33ea62e8；root dev已快进，packages与受检c638完全一致，local-dev规范重建exit0、ready通过；API与双worker同镜像6c616058e643，各1060个受管后端文件SHA256等同f300；镜像源码标签仍development，未将该标签冒称精确提交；App5173为f300、dirty=false；候选已停止，数据保留。回答文字仍有“+5应为+7.5”的算术问题；source-modeling投影仍未实现，不称所有回答或所有Pack通过。e2交付包不含这两项新runtime修复，原包和校验值不变。见[报告](../reviews/2026-10-15-pypsa-runtime-followup-verification.md)和[计划](../superpowers/plans/2026-10-15-pypsa-runtime-followup.md)。

2026-10-15更新离线包已交付：精确源码e2eaee2403cb6d780b3f7564da86e0d083890673，根runs/user-local-offline/capstone-delivery-e2eaee2含归档、同名.sha256及README.md三文件；归档1368607944字节，SHA256为9d7c3b215b9c45631bf3142aaad8f8066ba43831380b43b2ccf8146ee1eebfe7。新README默认pandapower IEEE39，PyPSA清单在末尾可选说明；旧7c已撤回、不可交付，证据目录及原校验值保留。新包12项内部SHA与源码检查通过，runtime packages相对28020aa无差异，可复用已记录的handoff/dispatch限定实测证据；29377单次新安装及ready检查通过，六角色均linux/amd64，API与双worker同e2源码镜像；检查后正常停止并保留数据。本轮按用户要求不重跑全量测试或Provider；公开投影与AC第3时段一致性两项仍开放，不声称完整业务验收。

2026-10-15：Linux AMD64旧包精确7c曾交付后撤回、不可交付；证据保留于根runs/user-local-offline/capstone-withdrawn-7c19766，原SHA不变；PR #27在来源双平台CI38700786813全过后正常合入37529ef。安装、数据保留及九请求/回放通过不等于业务全过：7c区域没有dispatch执行；README原文1–9已用OPENAI运行，10–12未跑，完整发电N1排序仍待验证。Apple ARM上的AMD64模拟是已验环境，VM/cloud已取消。root dev已快进f300且local-dev规范重建与源码核验通过；其余三个部署及19173原来源未变。独立分支e2eaee2包含已推送61a图修复、28020交接schema及ce475用户指南修订，现均已推送；29375后端28020/App7c原三轮真实handoff/dispatch通过，1300/1900均optimal，AC均converged；第3轮4个公开投影不可用、AC第3时段一致性待查。候选已停且数据保留，未PR或正式部署。见[限定验证报告](../reviews/2026-10-15-pypsa-handoff-verification.md)、[台账](VERSION-CONTROL.md)和[离线计划](../superpowers/plans/2026-10-15-user-local-offline.md)。

2026-10-15当前：PR #23经Linux/macOS检查正常合入dev b7e68dd。capstone.sh、Git版本选择、user-local标识和共享数据兼容门禁已集成；候选双架构旧数据升级/回放/回退和旧安装接管通过。最终合并源码双架构数据升级/回放/回退及公开安装通过，版本目录已公开，原7832134安装与用户数据保留。执行[Task 7](../superpowers/plans/2026-10-14-capstone-dev-trial-deployment.md#task-7-user-local-management-and-shared-data-compatibility)。

2026-10-14：用户已同意四类镜像和linux/amd64、linux/arm64目标，执行[dev试用部署计划](../superpowers/plans/2026-10-14-capstone-dev-trial-deployment.md)。6f29b29实现无源码Compose、受限Provider及精确Git构建；69项Python和15项App检查通过，候选镜像构建中。控制图新增当前焦点及真实dev祖先边；未合入、未发布，不改现有四环境。

2026-10-14镜像分发决定：阿里云 `registry.cn-beijing.aliyuncs.com/uukuguy` 为用户试用的默认公开拉取源，GHCR可选备用；本地已有登录验证通过，两个新仓库及试用镜像尚未创建/发布验收。镜像构成、体积和架构继续讨论，见[CLI设计](../superpowers/specs/2026-09-29-agent-interaction-discussion.md#默认镜像仓库与公开分发)。

2026-10-14：用户本地部署入口已记录到[CAPSTONE CLI开发设计](../superpowers/specs/2026-09-29-agent-interaction-discussion.md#2026-10-14capstone-cli-安装与用户本地-dev-试用)。本次固定dev临时试用，用户不接触源码；我们构建镜像，用户通过Compose/配置/薄脚本启动。Linux/macOS优先、Windows目标兼容，pip/npm为以后统一CLI分发方向。当前仅设计记录，未打包或安装，现有四环境不变。

历史记录（2026-10-14）：PR #18已合入dev faa6af9；候选、完整发布和合并后双平台检查通过。local-dev、local-demo与cloud-demo均运行该合并来源；两个demo完成三用例九轮、报告证据回放和旧Thread入口检查，原数据保留。正式标签demo-20261014-2028-faa6af9已推送并核对。cloud-dev24d9a32保持不变。

文档入库通过PR #19，包含剩余23项控制/设计/审计记录；旧PR #17由此替代。控制文档提交推进dev HEAD，运行来源与demo标签仍为faa6af9。

推进图显示12个关键Git节点，突出独立e2交付重点、最新dev合并、四部署来源与在研Pi分支；撤回7c和606文档收据进入e2历史详情；dev主线保留重要云部署和大分支合并，中间候选进入历史详情。统一卡片内容、居中纵向主线、来源连线与两档间距浏览器检查通过。


## Active

当前精确状态见 RESUME / VERSION-CONTROL：e2eaee2作为独立“当前交付重点”节点，撤回7c及606文档收据在历史详情保留；e2eaee2更新离线包已构建，12内部SHA/runtime源码等价检查通过，29377单次安装/ready通过并正常停止；复用28020限定handoff实测，不重跑全量测试或Provider。原7c撤回证据及四部署保留，e2原包仍保留当时两项runtime问题；PR #28源码已修复并合入f300，local-dev规范重建通过，三后端各1060文件SHA256同f300、App f300且dirty=false。

### 历史实施记录

以下按原验证时点保留，不覆盖上方当前基线；源码已合入不代表科学与交互缺口已全部通过。


594e0b4：local-dev完整阶段计时已实测，准备、推演、核验整理均保存；同排批量展开/收起与状态保留已验证。阶段合计与任务总耗时差17毫秒；准备资源耗时与未记录目的仍待优化。见执行节点审计及版本台账，不代表整体科学验收。

[执行节点审计](../reviews/2026-10-13-execution-node-audit.md)：五连续指令准备复用与结果复用已核对；过程任务说明缺口及默认10动作修正见368ec58，实时业务推进待观察。

84bc0db：表页公共契约22项后端/30项App及类型通过；共享存储与领域分页已实现，交付/API/翻页交互未接。控制图默认可读尺寸和图内滚动，桌面/手机验证通过。

508395f：完整分析表分页的领域投影25项及类型通过，API/App及共享持久化待接入；历史追问c886已实证。现行身份见版本台账。

[三样本任务链验证](../reviews/2026-10-13-three-task-chain-validation.md)：092acb6三项真实API执行收尾完成，回复、过程和结果可打开；包含业务未达成及未证实解释，保留历史失败。仅隔离人工候选，未合入或稳定发布。

人工候选092acb6运行于隔离API8889/App5199。三专项执行闭环完成并可交人工观察，耗时40／379／73秒；概况原句21秒，约10秒目标未达到。研究记录a3895a5及参数追溯388fa89已提交；新隔离API8890/App5201参数与快照展示通过；概况73244c0复测127秒失败；d1767ff复测37秒、无AC仍超时；b49b7a0概况25秒/5只读调用、无失败无AC，10秒目标未达；连续回归中，整体未验收。业务目标和部分解释仍有局限，详见验证记录；不将终态完成写成全部结论正确。

旧回答修复3e3bbfb已归档并移出当前推进图；恢复引用与未验收状态见[版本台账](VERSION-CONTROL.md#全部分支进展)。

[自主研究首期实施计划](../superpowers/plans/2026-10-12-autonomous-agent-first-delivery.md)：人工候选092acb6与隔离部署同源，三专项及概况API验证已结束，结果页面可打开。研究记录a3895a5及参数追溯388fa89已提交；新隔离API8890/App5201参数与快照展示通过；概况73244c0复测127秒失败；d1767ff复测37秒、无AC仍超时；b49b7a0概况25秒/5只读调用、无失败无AC，10秒目标未达；连续回归中，整体未验收。稳定local-dev和demo不变，完整证据、重置与整体回归等尚未完成。

[自主研究能力基线](../reviews/2026-10-12-autonomous-agent-capability-baseline.md)：静态契约事实、未实证能力、历史整体回归与耗时记录要求。

[首期接口落点](../superpowers/specs/2026-10-12-autonomous-agent-design.md#首期接口落点源码核对后的提案)：研究持久回执、Pi实际上下文、既有结果投影及证据关联；标明可复用基础与待核对接法。

[自主研究统一设计](../superpowers/specs/2026-10-12-autonomous-agent-design.md)：五概念、单指令与必要追问、四类展示、证据与授权；含已验证基础实现和未完成范围。

[Pi研究链路验证](../reviews/2026-10-12-autonomous-agent-pi-research-verification.md)：7df7180的实际Pi离线传输、压缩/恢复、回执与上下文检查；不代表业务验收。

故障结果交付已列为优先契约：见[统一设计](../superpowers/specs/2026-10-12-autonomous-agent-design.md)和控制图M10。3f2f111保留受限回答，完整恢复与部分证据交付尚未完成。

[当前展示契约](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#当前前后端展示契约收敛草案)：正式回答／执行过程／计算结果／推演证据为现行名称，覆盖早期命名提案。

[展示关联D20](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d20正式回答与推演证据的展示关联命名已确认机制提案)：正式回答／执行过程／结果明细／推演证据；结论到证据、结果和调用的结构化关联。

[证据命名D19](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d19证据命名与避免流水账用户纠正)：采用“证据”；按结论/检查项组织，与按时间排列的执行过程分工，避免重复流水账。

[结构化表达D18](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d18结构化依据与客观简明表达用户明确要求)：技术追溯保留，三类依据以字段和事实为主，中文借鉴ASD-STE100简明原则。

[四类展示D17](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d17回答执行过程结果明细与验证依据展示提案)：回答、执行过程、结果明细、验证依据；长ID退入技术详情，业务验证必须有真实数据。

[执行展示融合D16](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d16任务展示与已有工具调用展示融合设计提案)：保留用户认可的工具链交互，在同一过程补任务含义和结果关联，不新建重复展示。

[单条主线与追问D15](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d15单条指令主线与最小多轮连续性用户明确优先级)：完整完成一条指令为首要交付，兼顾澄清、结果追问和条件补充；不扩展多研究管理。

[前端对话设计D14](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d14前端智能体对话操作设计提案)：复用现有展示，明确提交、停止、模型绑定、断线恢复和结果语义；需与实际协议核对。

[首期整体设计D13](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d13首期整体设计收敛与实施前验证工作提案)：五概念的复用/增量、最小闭环和实证要求；仍在设计阶段。

[可解释性与人在回路D12](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d12可解释性与人在回路用户建议纳入核心设计)：证据审计贯穿五概念，自动仿真与方案生成、人工采纳、真实执行隔离；不要求本轮全部实现。

[行动策略与进展评估D11](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d11行动策略与进展评估器设计提案)：选择依据、三类检查、结束与停滞，同一主循环完成；五概念工作提案已齐备，接口与实证仍待收口。

[实验工作台D10](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d10实验工作台的最小职责设计提案)：可组合授权能力和真实结果记录；复用dev，无固定工作流引擎。

[研究上下文D09](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d09研究模型与笔记的保存和上下文接入设计提案)：现有存储可复用，研究视图及受控更新待设计实现；验证真实读回和恢复。

[五概念最小协作D08](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d08五概念的最小完整协作收敛提案)：统一此前设计，单一主循环、可用研究记录、既有执行能力；未实现。

设计约束：统一五概念、保持简洁；整体能力接受三样例验证，不按样例倒推专用实现。详见[设计讨论开篇约束](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#设计缺口与讨论顺序)。

[dev接入设计D07](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d07dev接入结构与领域方法供给设计提案)：单一Pi主循环、研究状态与领域方法供给；仅设计，四项实现前缺口待确认。

[架构边界D06](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d06长期通用架构与首期验证范围用户已明确)：当前dev起步，demo仅作体验参考；长期通用框架，三个问题只作首批验证集。

[本轮边界D05](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d05本轮展示与执行时间边界用户已明确)：复用demo调用链，S01为用户确认的现有基线；重点是S02/S03业务逻辑与合理耗时，不扩展展示工程。

[工作节点与观察反馈D04](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d04自主工作节点与观察反馈契约)：局部目标、真实动作、观察、策略与评估、停止及进展；契约提案。

首版聚焦[三条原始业务指令](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d03三条单次请求的业务交付契约)：IEEE39 OPF、N-1缓解与mv_oberrhein双停运综合研究；详细口径与性能待验证。

用户明确首个自主研究交付为一次复杂指令闭环，详见[设计讨论D02](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md#d02一次复杂指令的优先交付目标)；完整跨轮管理后续展开。

[PR #16](https://github.com/uukuguy/capstone/pull/16)交付自主智能体讨论文档；[详细设计讨论](../superpowers/specs/2026-10-12-autonomous-agent-design-discussion.md)保留实现级提案，运行版本不变。

[自主智能体演进讨论](VERSION-CONTROL.md#自主智能体演进讨论)：已确认方向、职责图、统一分支建议和待定细节；讨论完成前不改运行实现。

统一分支已获实施授权；b73c4f4记录失败观察并在结果面板展示失败项。当前实施及待验收范围见
[实施计划](../superpowers/plans/2026-10-12-autonomous-agent-first-delivery.md)，包含用户指定的五条整体回归和耗时目标。
ec913ac补齐准入失败续行、请求留存及轨迹关联；整链追溯入口与业务验收仍在实施。
展示新增已确认约束：全局覆盖与原任务细节追问，详细契约见统一设计和任务5，U09仅表示设计状态。
54f6f13完成原任务记录分页验证；U09更新为记录接口已通过，App追问仍未完成。
a77e180接入前端原任务身份与分页校验；概览/追问交互尚未完成。

2026-10-12用户撤回未稳定回答增强；当前[稳态恢复记录](KNOWN-ISSUES.md)与
[活跃检查点](RESUME-NEXT-SESSION.md)记录新dev基线收口与两分支适配；实际七轮业务整体未通过。
历史整体筛查通过不能替代人工回归；[版本控制图](VERSION-CONTROL.md)登记回退范围。

[回退与真实回归报告](../reviews/2026-10-12-pre-closure-rollback.md)：30a3ecb已部署同源；
七轮真实业务保留失败，整体未验收。原候选与运行数据保留，独立意图识别继续。

[选择性补回验证](../reviews/2026-10-12-selective-ui-and-answer-restoration.md)：82b243c
补回三动作小窗、普通轻量问答与最终消息分离；两轮真实专项通过，整体验收未重做。

[dev恢复基线收口](../reviews/2026-10-12-dev-recovery-baseline.md)：用户批准合入dev及两分支适配；
PR #14双平台通过并合入6ff7094，local-dev同源；两分支适配已推送。首次普通误路由失败保留，已知业务问题继续开放。

[Pi分支适配](../reviews/2026-10-12-pi-dev-baseline-adaptation.md)与
[Research Model适配](../reviews/2026-10-12-research-baseline-adaptation.md)分别登记代码修正和计划修正。

dev默认开发集成主线和main发布主线均启用轻量保护：PR与两平台Actions检查、0审批，禁止强推和删除；main副本为发布快照。详见[组织设计](../superpowers/specs/2026-10-11-dev-integration-design.md)、[实施计划](../superpowers/plans/2026-10-11-dev-integration.md)和[版本台账](VERSION-CONTROL.md)。

[迭代门禁与旧 CLI 退出计划](../superpowers/plans/2026-10-11-retire-grid-cli.md)：513a35e已实现并审查门禁拆分；PR #10两平台CI通过，约32/26分钟并已合入main。用户已撤销grid-agent CLI兼容要求；共用运行模块迁移尚未完成。

[正式回答与运行窗口本地验收](../reviews/2026-10-11-task-answer-local-dev.md)：2473e48已在local-dev规范重建，三角色同源、注册案例和浏览器检查通过；PR #9已通过精确双平台CI并合并，人工回答验收及云发布单列。

[任务理解与正式回答实施清单](../superpowers/plans/2026-10-11-task-answer-closure.md)：契约、识别、领域覆盖与实际应用验收分别留存；当前源码2473e48，本地技术验收通过，主线集成及人工产品验收另列。

[研究模型演进计划](../superpowers/plans/2026-10-11-research-model-evolution.md)：B2为撤回增强的历史记录；feat/research-model现接入dev6ff7094并完成依赖适配，R1尚无代码；R0受控实验保留参考。R1研究模型、R2多轮连续性、R3自主推演、R4能力补齐、R5应用验收。未部署。

| File | Purpose |
| --- | --- |
| [项目推进控制全景](PROJECT-OVERVIEW.html) | 2026-10-31：local-dev精确来源d3c69284；会话实例绑定与双实例CSV验证，实际HEAD动态展示；未推送或启动CI。 |
| [线上到本地的功能范围核对](DEPLOYMENT-FUNCTION-SCOPE.md) | 功能与分支归属；近期需求遗漏核对和统一前端命令设计范围；现用执行账本仍必要，旧存储优化实验归档。 |
| [Git 分支清理记录](GIT-BRANCH-CLEANUP.md) | PR #6/#9/#10/#11合并后关闭分支名；本地目录、精确归档引用和日志保留；旧存储及R0实验未提交记录保留。 |
| `CURRENT-STATE.md` | Structural project snapshot. |
| [_archive/2026-10-26-pre-grid-source-state.txt](_archive/2026-10-26-pre-grid-source-state.txt) | Exact previous snapshot, including historical session transcripts; original relative links use docs/status as their base. |
| [多线版本控制](VERSION-CONTROL.md) | 2026-10-31：本地产品d3c69284已验证，origin/dev196e865a；其余三环境不变，CI必须先获同意。 |
| [完整回答与结果复用修复验收](../reviews/2026-10-12-answer-and-result-reuse.md) | 原始三轮专项的Authority/工具/浏览器独立核对与逐阶段耗时；整体另验，历史失败不删除。 |
| [GitHub Issues 与后台 AI 修复设计](../superpowers/specs/2026-10-10-github-issue-automation-design.md) | 已授权命令驱动实施：截图/短句反馈，默认 cloud-demo；当前 AI 会话中文处理，定时/无人值守与额外模型调用延期。 |
| [GitHub Issue automation plan](../superpowers/plans/2026-10-10-github-issue-automation.md) | 命令驱动工具已合入 main；小石 App 和独立发布已核对，后续准备 PR 待集成；无无人值守或额外模型调用。 |
| [并行开发运行准备](../superpowers/plans/2026-10-10-parallel-development-readiness.md) | 基础包已合并并关闭分支；当前计划同步了回答增强/Pi 归属、持续 PR 授权和独立发布验收；控制图与实际执行文件双向对齐。 |
| [Issue 工具验收](../reviews/2026-10-10-issue-workflow.md) | 源码审查、测试及真实 App 沙箱检查范围；区分已集成工具、待配置身份和未修复产品反馈。 |
| [Issue 处理规程](../architecture/capstone-issue-workflow.md) | 统一规范：当前 AI 会话按命令处理反馈、中文沟通、专用分支、双线验收及发布状态；不启用无人值守。 |
| [2026-10-11 Issue processing](../reviews/2026-10-11-issue-processing.md) | 独立App身份已核对；#1/#5待发布验收，#2/#3回答包处理中，#4受控诊断后等待一个触发信息；保持Issue打开，无云发布或付费模型调用。 |
| [Baseline alignment plan](../superpowers/plans/2026-10-10-version-baseline-alignment.md) | Preserve experimental development, restore minimal demo foundation and verify local-only alignment. |
| [Baseline alignment verification](../reviews/2026-10-10-version-baseline-alignment.md) | Main and isolated local-demo alignment passes full/local gates; six role identities match; experimental branches and user data retained; cloud unchanged. |
| `KNOWN-ISSUES.md` | Open business-compilation identity/coverage risks, answer-quality and startup/recovery issues; model preparation acceptance is separate from overall and baseline acceptance. |
| [Demo outcomes and failure diagnostics](../superpowers/specs/2026-10-10-demo-outcome-and-diagnostics-design.md) | Approved design, implemented on main and demo baseline; remote acceptance pending. |
| [Demo outcome repair plan](../superpowers/plans/2026-10-10-demo-outcome-and-diagnostics.md) | Incident implementation and two-baseline verification; remote release remains gated. |
| [Demo outcome repair verification](../reviews/2026-10-10-demo-n1-repair-verification.md) | Confirmed defect, tested repair sources, local rebuild and explicit remote acceptance limits. |
| [Demo N−1 repair release](../reviews/2026-10-10-demo-n1-release.md) | Withdrawn 2ea2266 release and verified rollback to ed2524f; image identities, registered cases and retained evidence. |
| [Framework answer correction and local demo](../reviews/2026-10-10-framework-answer-local-demo.md) | Infrastructure and evidence-preservation checks pass; manual goal-based answer acceptance fails. Concise conclusions, scenario relevance and response scale require design. |
| [Shared intent and goal-answer draft](../superpowers/specs/2026-10-10-shared-intent-and-goal-answer-design.md) | 同一回答增强包；稳定源码接入核对已补，实施契约待收口。旧防护复用；来源接纳与普通/专业路由均不证明用户目标完成。 |
| [Business workspace and agent resources](../superpowers/specs/2026-10-09-business-workspace-agent-resources-design.md) | Pi 实验分支拥有既有角色/skills/MCP 原型及完整业务上下文与数据共享的剩余设计；计划 Tasks8–9 已对应落实，未宣称新功能完成。 |
| [Business workspace verification](../reviews/2026-10-09-business-workspace-resources-verification.md) | Offline gates, actual SDK/MCP/Authority integration, retained-resource checks and explicit acceptance limits. |
| [Intent/context local verification](../reviews/2026-10-08-intent-context-local-verification.md) | Semantic node, shared history and real Pi loopback evidence; actual model answer acceptance remains open. |
| [Common execution projection](../reviews/2026-10-08-execution-context-projection.md) | Shared ordinary/business boundary and general evaluation; diagnostic prose does not enter execution context. |
| [Conversation context design](../superpowers/specs/2026-10-08-capstone-conversation-context-design.md) | Active ordinary-answer design: shared dialogue, native Pi configuration and semantic request understanding; keyword routing rejected. |
| [Intent/context implementation plan](../superpowers/plans/2026-10-08-capstone-intent-context.md) | Approved design execution: interchangeable intent node, shared history, Pi adapter, hosted wiring and actual answer acceptance. |
| [Pi reference isolation design](../superpowers/specs/2026-10-08-pi-reference-isolation-design.md) | Deferred CONV-04 draft; actual Capstone ordinary-answer assessment and acceptance must precede review or implementation. |
| [Demo sleep and App version acceptance](../reviews/2026-10-08-demo-sleep-and-app-version.md) | Accepted ed2524f/demo tag; exact cloud promotion, preserved history, per-page idle recovery and explicit live-traffic cold-timing limits. |
| [Cloud-dev App version acceptance](../reviews/2026-10-08-cloud-dev-app-version.md) | Accepted ed2524f/cloud tag; visible exact build identity, local dirty metadata, runtime alignment and release gates. |
| [Cloud-dev automatic sleep acceptance](../reviews/2026-10-08-cloud-dev-automatic-sleep.md) | Accepted 8b88af9/tag: real sleep with an open idle page, 20s first entry, 11s recovery, preserved workspace and small retained resource cost; demo unchanged. |
| `JOURNAL.md` | Append-only durable event log. |
| `RESUME-NEXT-SESSION.md` | Current recovery baton. |
| `INDEX.md` | This discovery index. |
| `DECISIONS.md` | Active architectural decisions, including PyPSA pack boundaries and the multi-binding direction. |
| `climb/research-tree.md` | Generated Workstream C inventory reference-domain scoring summary; resume-load. |
| `climb/session-state.json` | Active Workstream C hypothesis and deterministic next action. |
| `c2-github-repository-intelligence-candidate.md` | 🟡 historical GitHub C.2 candidate; PyPSA pack selection now governs the next approved design direction. |
| `2026-09-05-capstone-design-code-review.md` | Optimization evidence baseline R01–R13; current remediation status belongs to the canonical plan. |
| `2026-09-22-capstone-review.md` | 企业业务能力包视角的历史评审基线；后续修复和验收见优化计划。 |
| `2026-09-22-capstone-opensource-research.md` | 企业业务 API/framework 的历史选型研究；HTTP 测试实验已完成，其他候选仍待独立决策。 |
| `capstone-scope-cleanup-backlog.md` | 超纲实现清理候选、实际位置与风险；静态产物缺口已由7e9b10c补齐，当前不执行删除。 |
| `2026-10-01-capstone-m5-verification.md` | M5 provider-free 双 Authority 验证、完整 release 门禁与 clean-wheel 工件闭包。 |
| `2026-10-29-lightweight-rerun.md` | 2026-10-29 轻量执行复测历史记录；后续结果见主路径诊断报告。 |

## External execution anchors

- [Deployment answer acceptance repair](../superpowers/plans/2026-10-11-deployment-answer-acceptance.md): active priority; overall and update sample sets, captured real Provider failures, preacceptance repair and strict handoff states.
- [Deployment samples](../../validation/deployment/README.md): durable8-case/10-turn overall corpus and separate repair-specific criteria. Local-dev beef6d4 passed9 business turns plus1 professional routing turn, independent business review and actual waiting/window checks. [Local verification](../reviews/2026-10-12-lightweight-routing-local-verification.md) records phase timings and execution limits. Generation research and complete opening-time prewarm remain deferred; PR13 remains draft, awaiting manual validation. No new baseline. Local checks do not wait for CI.
- [Recognition latency repair](../superpowers/plans/2026-10-11-recognition-latency.md): user-observed19.48s recognition and absent waiting feedback; independent recognition configuration, bounded reset process reuse, timing and standard overview. f348993 source checks and review pass; exact local rebuild/Provider/browser acceptance pending. No opening-time cross-process prewarm claim.

- [Autonomous research experiment](../superpowers/plans/2026-10-11-autonomous-research-experiment.md): user-approved experimental branch; two-layer knowledge/workflow/verification plus research nodes, IEEE39 four-case corpus, not deployed.
- [Asterion P7 reference](../reviews/2026-10-11-asterion-p7-reference.md): local source and recorded public results; reusable research mechanisms, Capstone boundary adaptations and evidence limits.

- [Task understanding and formal answer implementation](../superpowers/plans/2026-10-11-task-answer-closure.md): approved package implementation; contract, recognition, Pack coverage and actual local-dev acceptance remain distinct gates.

| File | Purpose |
| --- | --- |
| [Ordinary conversation local verification](../reviews/2026-10-08-ordinary-conversation-local-verification.md) | Empty-tool Capstone session, exact selection, loopback Pi RPC, real local capability prompt, current-source rebuild and complete offline release gate; external Provider and remote acceptance not tested. |
| [Conversation delivery and maintenance](../superpowers/plans/2026-10-07-capstone-conversation-completion.md) | Phase-complete application release and maintenance history; no near-term major upgrade is scheduled. |
| [Enterprise execution worklist](../superpowers/plans/2026-10-16-enterprise-unified-execution.md) | Active dev research and implementation plan; retains working business assets and generalizes one autonomous organization mechanism. |
| [Opened grid models and current model](../superpowers/specs/2026-10-08-thread-open-models-design.md) | CONV-06 approved design: persistent nonempty model collection, current pointer, compact control and atomic close; locally implemented and verified. |
| [Opened models local verification](../reviews/2026-10-08-thread-opened-models-local-verification.md) | Durable model controls, closed-model historical replay, zero-tool access and instruction timestamps/grouping; independent review and cloud acceptance pending. |
| [Model work resume](../superpowers/specs/2026-10-08-thread-model-work-resume-design.md) | Approved continuation rule: stable member identities, saved per-model Context, separate historical views and restored camera; supersedes fresh Context on every switch. |
| [Model work resume plan](../superpowers/plans/2026-10-08-thread-model-work-resume.md) | CONV-06 continuity implementation and local acceptance plan. |
| [Model work resume verification](../reviews/2026-10-08-thread-model-work-resume-local-verification.md) | Local saved Context continuity, scoped follow-up history and actual browser camera/member checks; remote acceptance pending. |
| [Instruction model label verification](../reviews/2026-10-08-instruction-model-label-local-verification.md) | Instruction-owned model short names beside timestamps; historical association and responsive actual-entry checks. |
| [Folded answer cue verification](../reviews/2026-10-08-folded-answer-cue-local-verification.md) | Muted preview text and down/up toggle arrows with unchanged control geometry on desktop/mobile/landscape. |
| [Return current task verification](../reviews/2026-10-08-return-current-task-local-verification.md) | Explicit topology return restores current task and locates its own instruction while retaining draft, focus and folding. |
| [Thread history folding local verification](../reviews/2026-10-07-thread-history-folding-local-verification.md) | Revised history actions, new-answer full display, scroll/draft/copy checks and local acceptance; independent review and cloud release remain pending. |
| [Thread settings and instruction focus](../reviews/2026-10-07-thread-settings-and-instruction-focus-local-verification.md) | Unified useful Settings, subtle folded states and top/bottom instruction focus; current local browser/tests evidence and review/release limits. |
| [Thread system notices](../reviews/2026-10-07-thread-system-notices-local-verification.md) | Message-area errors and recovery, preserved reading focus and drafts; local checks with bounded client-notice limits. |
| [Distinct notices and global history anchors](../reviews/2026-10-08-thread-notice-and-global-anchor-local-verification.md) | Neutral system notices, stable consecutive history actions, no-op preservation and instruction/window-boundary checks; local acceptance only. |
| [Answer icon beside CAPSTONE](../reviews/2026-10-08-thread-answer-header-icon-local-verification.md) | Compact shared label/icon row, hover hints, retained mobile target and stable instruction/focus checks; local acceptance only. |
| [Compact grid-tool settings](../reviews/2026-10-07-thread-compact-grid-settings-local-verification.md) | Flat history/tool sections and public tool names; local UI checks, with unsupported all-off runtime explicitly blocked. |
| [Stable answer toggle](../reviews/2026-10-07-thread-stable-answer-toggle-local-verification.md) | Same-position collapse/expand, retained control focus and corrected final-reply scroll bound; supersedes forced instruction navigation. |
| [Registered tool/history menu correction](../reviews/2026-10-08-thread-tool-menu-local-verification.md) | All registered tool groups visible with compatibility reasons; two history actions without redundant heading/hint rows. |
| [M1–M11 status audit](../reviews/2026-10-07-capstone-m1-m11-status-audit.md) | Bounded milestone closures, deferred successor work and review-record limits; M6 must not be reopened from stale checkboxes. |
| [Capstone core evolution discussion](../superpowers/specs/2026-10-07-capstone-core-evolution-discussion.md) | Secondary research notebook; resume on user request or offer a reminder at an important boundary. Its open questions do not set delivery order. |
| [Thread client recovery design](../superpowers/specs/2026-10-05-thread-client-recovery-design.md) | Approved draft/receipt recovery and Context-bound rollback verification; cloud-dev acceptance precedes manual review and demo promotion. |
| [Network element name consistency](../reviews/2026-10-06-network-element-name-consistency.md) | Shared pandapower diagram/tool names, PyPSA name checks and visible type prefixes; local acceptance and historical replay limits. |
| [Topology name release](../reviews/2026-10-07-topology-name-release.md) | Exact-source cloud-dev and demo release checks for canonical names, display prefixes and hover status. |
| [Thread client recovery plan](../superpowers/plans/2026-10-05-thread-client-recovery.md) | Active local repair and cloud-dev acceptance work; demo deployment waits for manual acceptance. |
| [Thread recovery verification](../reviews/2026-10-06-thread-client-recovery-and-cloud-dev-verification.md) | Draft/receipt recovery, lease/configuration diagnostics and a1f028d cloud-dev evidence; normal Provider configuration blocks manual acceptance. |
| [Harness local verification](../reviews/2026-10-06-harness-provider-configuration-local-verification.md) | Shared188abe3 Provider configuration, adapter ownership guards and passing local App/release checks. |
| [Harness cloud-dev verification](../reviews/2026-10-06-harness-cloud-dev-verification.md) | All four services run188abe3; Provider-free checks pass, while missing worker credentials block ordinary AI conversation and manual acceptance. |
| [Thread session management plan](../superpowers/plans/2026-10-06-thread-session-management.md) | User-requested session controls, recovery and bounded conversation history; local App acceptance precedes cloud-dev. |
| [Thread session management verification](../reviews/2026-10-06-thread-session-management-verification.md) | Local and a2dbb5d cloud-dev acceptance for session controls, drafts and actual deployment recovery; ordinary Provider conversation and human demo approval remain blocked. |
| [Direct Thread entry and cloud Provider recovery](../reviews/2026-10-06-open-thread-and-cloud-provider-verification.md) | Current no-login entry, header correction and real PyPSA handoff/admission repair; local-first acceptance and cloud-dev Provider recovery evidence. |
| [Capstone optimization plan](../superpowers/plans/2026-09-05-capstone-optimization.md) | Canonical delivery record, including completed reviewed A–E work; strict JSON extension and OP13 deferred, no automatic C.2 or cleanup. |
| [Framework guide historical plan](../superpowers/plans/2026-08-31-capstone-framework-guide.md) | Completed architecture, bilingual README, and agent-contract documentation work. |
| [PyPSA pack and multi-binding design](../superpowers/specs/2026-09-25-pypsa-multibinding-domain-packs-design.md) | Approved four-pack boundaries, Network model reference, and multi-binding contract. |
| [Multi-binding implementation plan](../superpowers/plans/2026-09-25-multi-binding-application-implementation.md) | First code work package and later PyPSA activation order. |
| [PyPSA model-library design](../superpowers/specs/2026-09-26-pypsa-model-library-and-business-cases-design.md) | Official model asset boundary, runnable case scope, and presentation contract. |
| [PyPSA model-library implementation plan](../superpowers/plans/2026-09-26-pypsa-model-library-and-cases.md) | Local model library and scripted-case acceptance; container and frontend work remains deferred. |
| [Capstone framework](../architecture/capstone-framework.md) | Layer contracts, current-run evidence and guide-access assurance boundaries. |
| [Agent interaction discussion record](../superpowers/specs/2026-09-29-agent-interaction-discussion.md) | 🟡 Active discussion record for capstone-agent/harness, Thread/Run/Turn/Case, Pi/DSH runtime paths, model context, events, and three-pane App redesign; not an approved implementation spec. |
| [Web Thread UI primary contract](../superpowers/specs/2026-10-01-capstone-thread-web-ui-main-contract.md) | Approved Web conversation contract: typography density, assistant-ui structure, Markdown answers, activity summaries, Composer behavior, and visual acceptance gates. |
| [M6 Harness and Case design](../superpowers/specs/2026-10-02-capstone-m6-harness-case-design.md) | Approved Harness ownership, sequential Case execution, recovery, and public projection boundaries. |
| [M6 Harness and Case implementation plan](../superpowers/plans/2026-10-02-capstone-m6-harness-case.md) | Task-by-task implementation and verification plan; the lightweight Task 9 boundary closeout is recorded in the current-state and resume documents. |
| [M9 PyPSA result/Web projection](../superpowers/plans/2026-10-04-capstone-m9-pypsa-result-web.md) | PyPSA power-operation result projection into the shared Thread/Web contract; topology-specific presentation remains deferred. |
| [M10 PyPSA topology provider](../superpowers/plans/2026-10-04-capstone-m10-pypsa-topology-provider.md) | Registered-model topology projection into the unified Thread model pane. |

## Climb storage and configuration

| Path | Purpose |
| --- | --- |
| `climb/config.yaml` | Versioned Workstream C scoring policy, protected-path baseline, gate weights, and release closure. |
| `climb/session-target.md` | Machine-readable 100% Workstream C inventory reference-domain target. |
| `climb/hypotheses.yaml` | Append-only Workstream C inventory hypothesis state. |
| `climb/runs.csv` | Append-only Workstream C local score ledger. |
| `climb/calibration.json` | Local/online calibration state. |
| `climb/pending-lb.json` | Pending external score state; empty for local-gate mode. |
| `climb/adjudicator-log.md` | Append-only hypothesis decision record. |
| `climb/research-tree.json` | Machine-readable generated research tree. |
| `climb/_archive/2026-08-28-workstream-b-package-extraction/` | Completed Workstream B package extraction climb snapshot. |
| `climb/_archive/2026-08-18-full-capability/` | Completed 2026-08-18 full-capability climb session snapshot. |

- [Domain Pack diff and content audit](../reviews/2026-10-11-domain-pack-sample-contamination.md): scope/completion/evidence repairs, generic instruction cleanup and continuous-overview repair; 8-case/10-turn overall and separate repair criteria under deployed verification.

- 2026-10-13 c9387ee: 短路参数与实现失败诊断已验证，未部署；恢复入口见 RESUME-NEXT-SESSION.md。

- 2026-10-13 8bf9ada: 同版本三链已审计、内容未通过；取消附加回答生成已提交，未部署。
# Verification update: 3ea9cd8 App421 tests pass; backend a439210 isolated; task interpretation remains unaccepted.
- 2026-10-13: VERSION-CONTROL tracks fixed5173 candidate24d9a32 and authorized cloud-dev deployment; prior cloud acceptance remainsed2524f.
- 2026-10-13 cloud-dev trial: [deployment receipt](../reviews/2026-10-13-cloud-dev-autonomous-trial.md); fixed local5173/API8767 and restored original Thread.

- 43f1e73：执行目的随工具参数进入步骤记录，领域参数隔离；真实部署验证进行中，未合并或发布。

- ef6ae84：执行UI紧凑右侧耗时、目标/步骤分离、工具条锚定；ui-ux-pro-max实页检查通过；准入横幅移除，证据门禁保留。

- 57a7b2a：白底辅助面板、结果/证据字号收紧、电网图一次性命令；85App/类型与浏览器通过，local-dev规范重建ready。
2026-10-14 当前：bf7a309首批有来源场景图层已实现，契约/前端/真实派生检查通过，local-dev重建中，尚未完成三个样例图例实测。a3d3be3专用潮流字段及中文错误原因已部署；29daa7d单条原因与原始诊断入口在Vite生效。模型打开/关闭生命周期待修。详见[图层设计](../superpowers/specs/2026-10-14-network-result-annotations.md)及RESUME。

## User-local release catalog

| File | State | Purpose |
| --- | --- | --- |
| [USER-LOCAL-VERSIONS.tsv](USER-LOCAL-VERSIONS.tsv) | 🟢 active | 已验证公开安装版本；完整Git、固定安装地址及SHA256，最新在前 |

- 2026-10-16: PR #30已合入main cf72393b，发布范围f209fb1；PR #31已合入dev db167184，双平台检查通过，原分支关闭。

- 2026-10-16: local-dev验证来源abf2f797，PR #31已通过并合入dev；[收口验证](../reviews/2026-10-16-main-dev-convergence-verification.md)记录源码、数据保留及边界。

- 2026-10-16: 推进图修复发布/合入来源交叉，恢复有Git依据的dev主线；清理研发候选旧措辞。

- 2026-10-16: 已接受共同基座同时支持对话与企业执行；[定稿](../superpowers/specs/2026-10-15-enterprise-design-final.md)和[计划](../superpowers/plans/2026-10-16-enterprise-unified-execution.md)新增三工作包及双入口适用验收，台账与图同步。

- 2026-10-16: [三线阶段计划](../superpowers/plans/2026-10-16-three-line-delivery.md)：两条应用分支已创建，基座尚不足，dev先形成可人工观察的前端闭环；应用线准备后按依赖启动。

- 2026-10-16: [共同执行Task 1基线](../reviews/2026-10-16-shared-execution-baseline.md)：执行接缝及真实SDK测试已实现；生产装配和前端闭环待实现，应用分支仍准备中。

- 2026-10-16: 推进图共同基座节点优先位于dev右侧，整组居中，以两侧节点、部署卡片和留白均衡为准；local-dev来源更新为已验证62f44366，PR #36双平台通过并合入dev d8fe6e27。

2026-11-01 PDF预览：VERSION-CONTROL记录2800da79本机修复，RESUME记录内网断开、待部署；JOURNAL保留复现与检查证据。

2026-11-01 产物历史版本：VERSION-CONTROL与RESUME记录aa1cd3e8本机展示修正；旧文件内容及归属不变。

Milestone update (2026-11-02): VERSION-CONTROL records PR84/85, focused CI and annotated intranet source tag.

Model configuration update (2026-11-02): VERSION-CONTROL records Qwen3.8-Flash-Next registration and intranet defaults; not deployed.

Intranet deployment update (2026-11-02): VERSION-CONTROL records active source601b5909 and the verified Qwen CSV task.

App timing update (2026-11-02): VERSION-CONTROL records intranet App939a4d74 and delayed artifact-panel opening.

Summer chain audit (2026-11-02): VERSION-CONTROL records70c42dab rollout, measured comparison and gateway handoff in docs/reports/2026-11-02-intranet-summer-chain-audit.md.

Thinking preview trial (2026-11-05): [receipt](../reports/2026-11-05-direct-thinking-preview.md)
records三区 source073860ca, direct display, required asynchronous persistence,
real SSE/renderer checks and the remaining full-task/visual trial.

Thinking cadence correction (2026-11-05): [receipt](../reports/2026-11-05-smooth-thinking.md)
records后台f34bb4d3, nativec446063c, short display batches, trusted task matching,
and real local/三区 execution checks. User authorized cancellation before switching.

Development version alignment (2026-11-05): [receipt](../reports/2026-11-05-development-version-alignment.md)
records all roles on local-dev/intranet-dev/dky3-dev at sourcef34bb4d3, independent
environment state, exact App builds and the current63 integration focus.

Default dsv4 (2026-11-05): [current receipt](../reports/2026-11-05-default-dsv4.md)
records all three environments atbfb16344, intranet defaults18804, unchanged local
default and explicit selections, plus two real default-model checks.

2026-11-14：PPT最终运行ddc3df02，规范重建、86项渲染检查、真实四轮与47条下载摘要通过；
[回执](../reports/receipts/2026-11-14-presentation-integration.json)。引用研究已归档；待单独获批CI和dev PR。

2026-11-16: PR120 merged as `44abf3c5`; approved macOS CI `43806396571` passed in 116 seconds. Native automatic stop remains open.

Active recoverable long-task branch `feat/recoverable-long-tasks-20261116`, runtime source `40ddb637`; real worker/API/executor faults, short-outage continuation and cancellation verified locally. Focused gate583 passed/33 skipped; review/CI/dev integration and graph browser inspection pending. [Evidence](../reviews/2026-11-16-recoverable-long-task-local.md).

Recoverable execution candidate `f577d6f0`: real automatic native stop and idle ledger recovery passed; exact143-byte continuation/2340-byte report verified. Full restart/uncertain-result acceptance pending.

Candidate chain through `44fc1293`: real worker fault, API restart, short transport outage and executor unknown-outcome continuation verified. Feature evidence HEAD `f62a241c`; final cancellation/context/review/CI acceptance pending.

当前长任务候选40ddb637已完成本地多故障恢复、精确续作与取消清理核验；定向PG门禁583通过/33跳过，上下文94通过/1跳过。CI/合入dev与最新控制图浏览器复核待完成；无新CI批准。[证据](../reviews/2026-11-16-recoverable-long-task-local.md)。下文保留历史记录。
