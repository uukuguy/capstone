# Next-Session Handoff

> Updated: 2026-12-24 19:11 CST

设计记录已通过 #843 合入 dev（`3988f5013`）。文档 CI 通过。没有更新应用版本或部署。

待排期设计 · [电网振荡传播推演](../superpowers/specs/2026-12-24-grid-oscillation-report.md)。若启动，先从受限浙江 V4 样本提取脱敏反例，验证断网重建、站名稳定及双制品回读，保留现有执行链优先级。下列代码与环境记录沿用 16:00 快照。

## 一、当前状态

- `dev` 与 `origin/dev` 已同步至最新代码基准 `b789f3a4a`（PR #841；此前含 PR #840 `af06add11`）。
- `local-dev` 已基于精确提交 `b789f3a4a` 完成规范重建（镜像 `b57966da7ef9`，8/8 容器健康，App/Backend/Executor 同版显示 `Verified local-dev · b789f3a4a`，预置 SGAI 算例为 `['SGAI-AH4']`）。
- 实战样本库已完整归档并离线验包：
  1. **样本 01（S01，`runs/dky3-1223/README.md`）**：完成形式化修复与 Round 5 双轨盲测审计（见 `runs/dky3-1223/validation-r5/REPORT.md`）。
  2. **样本 02（S02，`runs/dky3-offline/02/README.md`）**：离线验包通过（`02 events 3791 prompts 5, 5328 verified points, Offline evidence OK`），待开展状态机形式化建模与盲测。
  3. **11 组历史候选库（`runs/dky3-offline-history/README.md`）**：离线验包通过（11 案例、84 次执行、89,475 事件、1,060 文件引用、457 去重对象、0 缺失），待按优先清单逐步转入形式化反例与盲测。

## 二、部署基准

| 环境 | 源码版本 | 状态 |
|---|---|---|
| local-dev | `b789f3a4a` | 已重建同版验证（镜像 `b57966da7ef9`，App 锁定于 `.capstone-agent/local-dev-app`） |
| dky3-dev | `c29c0417e` | 未更新 |
| dky3-canary | `8553dee82` | 保持原状 |
| dky3-stable | `e812f6d2f` | 文件预览和答复恢复已验证，通用修复经 #830 合入 dev |

## 三、本次完成

- **PR #840（`af06add11`）**：多节点 SGAI 预置算例清理与数据网关 IEEE 级真实算例交接：
  - `deploy/stage_sgai_presets.py` 增加 `--min-buses 4` 与 `station_equivalent` 自动分页发现，移除 6 个 2 节点局部单线实验（`SGAI-L01`–`L06`），仅保留 `SGAI-AH4`（4 节点/6 线路收敛）。
  - 发布 [docs/handoffs/2026-12-24-data-gateway-ieee-scale-sgai-cases.md](../handoffs/2026-12-24-data-gateway-ieee-scale-sgai-cases.md)。
- **PR #841（`b789f3a4a`）**：S01 实战驱动的通用执行链形式化修复（Kernel 零改动，零 S01 硬编码）：
  - **`Reader.lean` 新增 10 条定理（共 66 条发布定理、69 组故障变异拦截）**：
    - `MaterialBindMode`（4 定理 / `MATERIAL_BINDING_ROUTES`）：支持字面变量、精确 `resource_id`、动态 `CAPSTONE_INPUT_` 遍历与任务 `resources/` 扫描，保持无关命令零绑定并与已打开资源严格交集。
    - `allowWorkDeliver`（3 定理 / `ALLOW_WORK_DELIVER`）：统一 `projectWorkTools` 与 `decisionBrief` 修复提示门控，彻底消除 `draft='advance'` 时提示与 Schema 冲突。
    - `allowWorkChanges`（3 定理 / `ALLOW_WORK_CHANGES`）：纯本地文件精简模式隐藏网关图变更字段 `changes`（消除 35B 模型连续误传 `op`/`reason` 触发 `held` 的根因）。
  - **多主交付卡、只读目录契约与非表格时序门控**：`compactWork` 注入 `.capstone-products.json` 多 `slot` 主卡契约；`file_access` 显式声明 `read_only: true` 与未打开文件并行打开说明；非表格文件（`.zip`/`.json`/`.g`）隐藏 `agent_series_analyze` 防止失败探针污染 `bind_report`；AJV 校验错误剥离 `Received arguments:` 避免草稿泄漏并列出违规键名与允许键名。
  - **TLC `trace_check.py` 修复**：最终状态数正则锚定 `0 states left on queue.` 汇总行，并将 Java 堆由 `-Xmx512m` 升至 `-Xmx2g`。
  - **门禁与实测证据**：`make check-harness-lean` 7/7 全绿、pytest 24/24 + `test_native_work.py` 回归全绿、Node 97/97 全绿；S01 Track A（`thr_4446b7bdc837a91218b5`）自主产出两份 `role=primary` 独立 `slot` JSON 交付卡并验证 HTTP 下载 SHA-256 一致（电压 104/104 覆盖、96/104 站 `<0.01 kV`，有功 125/126 覆盖、11/126 `<0.1 MW`；TLC 61 & 288 事件 `rc=0`）；Track B（`thr_ee79b06ee2485d9244f3`）第 1 轮精准去重 104 站且前 5 轮全部通过 TLC（`rc=0`），第 6 轮在可写工作区解码 `structure_utf8.xml` 与中间 JSON 后于 1800s 时限超时。

## 四、下一阶段

1. **补齐 S01 Track B 第 5 轮捕获的伪工具文本反例**：在 `COMMIT_GATE`（`Reader.lean` + `_presentation_admitted`）拦截纯文本伪工具调用输出（如 `TOOL (agent_tool_load, parameters: ...)`）。
2. **推进样本 02（`runs/dky3-offline/02/README.md`）形式化验证与双场盲测**：按其第 3 节状态机规格接入 Lean 4 / TLA+（多地区多槽位覆盖、同修订回执绑定、重复发布去重、来源错填拦截）并在 `local-dev` 隔离离线适配器上跑通两场盲测。
3. **分批转化 11 组历史候选库（`runs/dky3-offline-history/README.md`）**：按优先表抽提脱敏反例纳入 `tools/harness_verification/` 与回归套件。
4. 验证稳定后评估向 `dky3-dev` 推广升级（`b789f3a4a` 含 PR #829–#841 全部能力）。

## 五、必须延续的架构原则

- 状态机负责执行主线，按需唤醒模型；发现失误漏洞优先以 Lean 4 / TLA+ 形式化验证固化不变量。
- 严格遵守盲测纪律：绝不向被测会话注入解题脚本、校核答案、参考 SHA-256 或人工提示，生产代码绝不硬编码样本文件名或参考值。
- 保持四层归属边界（`Application -> Domain Pack -> Kernel -> Authority`），优先在应用/执行链层解决，避免非必要改动 `capability-agent-kernel`。

## 六、恢复入口

```bash
git status -sb
git log -5 --oneline
curl -fsS http://127.0.0.1:5174/api/v1/deployment-version
```

保留 `.observations/`、`runs/dky3-1223/`、`runs/dky3-offline/`、`runs/dky3-offline-history/` 及 `.grid-agent/acceptance/station-ranking-v1/` 离线验收资料。
