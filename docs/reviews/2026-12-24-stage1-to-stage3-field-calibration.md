# 状态机执行链路实战验证与校准报告（S1–S7）

日期：2026-12-24 · 环境：`local-dev`（`http://127.0.0.1:5174/`，`personal-admin`）· 校准分支：`feat/stage2-state-machine-calibration-1224`（`675a8c90c`）

本报告记录在 `dev` 基准 `4d9ee8d2c` 上开展的四阶段实战摸底、状态机链路适配及 `675a8c90c` 重建全矩阵复验。所有案例均按统一四项维度核验：① 自主执行（零人工补脚本/补摘要/重传）、② 控制轨迹（`trace_check.check_product_delivery_events` 零违规 + Lean/TLC 证明）、③ 独立数值/专业口径复核、④ `local-dev` `5174` 页面展示与真实下载核验。

---

## 一、阶段 1 基线摸底（`4d9ee8d2c`）

| 案例 | 会话 ID | 耗时 | 结果 | 发现的真实问题 |
|---|---|---|---|---|
| **S2** `station-ranking-v1` 首轮直出（16 厂站 / 224 MB CSV） | `thr_39e1c3626ed987498258` | 90.69s | **通过** | 单轮 16/16 与 `reference.csv` 零误差一致；405 事件 0 PD 违规；唯一 `primary` `厂站最大峰谷差排名表.csv`（1,979 B） |
| **S5-A** IEEE-39 潮流 → 复用 Top 3 → 概况防污染 | `thr_2cc531231a14a115886b` | 30.7s / 36.9s / 23.9s | **通过** | Turn 1 收敛网损 43.6411 MW；Turn 2 未重算直接复用排出 Top 3 线路（`[21] 73.37%`、`[11] 67.15%`、`[26] 65.73%`）；Turn 3 纯只读无污染；0 PD 违规 |
| **S5-B** IEEE-39 母线 31 1.3× 负荷增长 | `thr_fb1433b33214277ba21f` | 48.92s | **通过** | 准确派生 9.2→11.96 MW 情景，检出母线索引 35 越上限 `1.0636 p.u. > 1.06 p.u.`；0 PD 违规 |
| **S6** PyPSA `regional-six-bus` 基准+增长调度 | `thr_3deaa21d10a9db6f1101` | 50.82s | **通过** | 基准与 +10 MW 增长调度均最优收敛，目标 1300→2100（+61.5%），边界声明准确；0 PD 违规 |
| **S4-B** `SGAI-L01` 选定算例交流潮流 | `thr_1225b8dd68b18834c6c8` | 37.05s | **失败（缺陷 #1）** | 全部 `grid_*` 调用被 `context_scope_rejected` 阻断；根因为 `runtime.py` 构造 `RuntimeHost.extra_environment` 漏传 `CAPSTONE_GRID_MODEL_LIBRARY_DIR` |
| **S4-A** 无模型隔离 → 自然语言打开 `SGAI-AH4` | `thr_a1f27ec96e23aba60504` | 18.1s / 98.7s | **Turn 1 通过 / Turn 2 失败（缺陷 #2）** | Turn 1 隔离正常（0 工具）；Turn 2 因 `require_open_model_for_model_packs=True` 彻底剥离离线发现目录，导致无模型会话无法通过自然语言按需发现并打开注册电网算例 |
| **S1** 样本 01（`dky3-1223`）双主 JSON + 多版拓扑 | 架构核对 | — | **缺口（缺陷 #3）** | 原 PD2 强制单轮至多 1 份 `primary`，导致第 2 份 JSON 降级为 `support` 并在 `InstructionFiles.tsx` 中折叠，违反“末条答复默认展示两张卡片” |

---

## 二、阶段 2 状态机与形式化闭环适配（`675a8c90c`，Kernel 零改动）

1. **SGAI 预置算例环境透传**：`packages/capstone-agent/src/capstone_agent/runtime.py` 透传 `CAPSTONE_GRID_MODEL_LIBRARY_DIR` 至 `RuntimeHost.extra_environment`。
2. **静默按需发现（两态隔离兼顾自然语言打开）**：`domain_tool_grant.py`、`delegated_runtime.py`、`general_pi_server.py` 与 `resources/general-sdk.mjs` 支持 `silent_discovery=True`——无打开算例时零 pandapower/PyPSA 工具定义与说明文本进入初始 LLM 上下文，仅保留通用 `agent_tool_search`/`agent_tool_load` 供按需发现并打开已注册算例。
3. **S1 多槽位主产物 + 版本绑定 + 形式化闭环（PD7–PD8）**：
   - `ProductDelivery.lean` 扩展至 **10 条定理 / 10 项变异注入 / 106 项判定**（新增 `missingSlotOutputLimited`、`duplicateDigestCannotSatisfyTwoSlots`、`staleInputBlocksAdvance`）；`make check-harness-lean` 7/7 套件全通过。
   - `ProductDelivery.tla` 与 `product_delivery_replay.py` 扩展至 **9 项故障注入与真实运行入口回放**（新增 `stale_input_revision`、`duplicate_receipt_padding`，358 状态 / 180 不同状态 / 0 队列残留）。
   - `native_product_roles.py`、`general_pi_executor.py`、`native_artifact_projection.py`、`thread_service.py`、`thread_products.py`、`trace_check.py` 与前端 `nativeArtifacts.ts` 支持显式 `deliverable_slot` 并列 `primary`（上限 4 槽位、禁止跨槽位重复摘要充数、每槽位独立版本链、同槽位竞争仍确定性降级）。
   - 聚焦后端 pytest **135/135 通过**（含 S1 全部 6 条反例 `test_s1_benchmark_calibration.py`）、前端 Vitest **68/68** + `tsc --noEmit && vite build` 通过。

---

## 三、阶段 3 `local-dev`（`675a8c90c`）实战复验矩阵

`make capstone-local-rebuild` 核验 `Verified local-dev · 675a8c90c`（8/8 容器健康，镜像 `dae91980eca0`）后，全部 5 组校准复验在 `personal-admin` 均一次通过且 0 PD 违规：

| 案例 | 会话 ID | 耗时 | 控制轨迹 | 数值/专业复核与交付核验 |
|---|---|---|---|---|
| **S4-B** `SGAI-L01` 选定算例交流潮流 | `thr_b68d5151055797179210` | 30.89s | 97 事件，**0 PD 违规** | 缺陷 #1 消除；交流潮流收敛，准确报告局部单线实验边界与无约束声明 |
| **S4-A** 无模型隔离 → 自然语言打开 `SGAI-AH4` | `thr_e237fae7bbe61d550bdb` | 4.65s / 71.19s | 390 事件，**0 PD 违规** | Turn 1 仅 4.65s、0 工具调用；Turn 2 自主 `agent_tool_search` → `agent_tool_load` → `grid_context_open(SGAI-AH4)` → `grid_analysis_powerflow_ac`，收敛且总有功网损 `19.6988 MW` |
| **S1-Micro** 样本 01 缩微双主 JSON 全链路 | `thr_43e145751bf5fe796530` | 127.76s | 356 事件，**0 PD 违规** | 同时交付两份默认可见 `primary` JSON：`场站电压幅值.json`（`slot=voltage_ranking`，12,583 B）与 `线路有功峰谷差.json`（`slot=power_ranking`，12,984 B），独立 SHA-256 且真实 HTTP 下载有效；精准通过 GBK XML 解码、保留缺坐标站D、严格用 `topology_corrected.json` v2 弃用 v1、站B连续零判 `null`、站C缺1点禁拼接（有效窗 51/101）、站A-站B并联交替同侧求和峰谷差=`0` |
| **S3** 20 Hz / 800 点时序振荡 + 追问 | `thr_a3c5579398a5de513896` | 22.82s / 16.74s | **0 PD 违规** | Turn 1 准确识别 20 Hz、800 点、主频 `0.650 Hz`；Turn 2 复用上传 CSV 算出前后 400 点峰峰值均为 `2.000000 MW` |
| **S7** 跨模式切换（附件 → `SGAI-AH4` → 附件） | `thr_5f240b42206f317280f8` | 18.29s / 42.53s / 15.23s | 512 事件，**0 PD 违规** | Turn 1（附件）无电网工具污染；Turn 2 临时打开 `SGAI-AH4` 交流潮流收敛（19.6988 MW）；Turn 3 干净切回原附件算出均值 `0.000000 MW`、总体标准差 `0.707107 MW` |

---

## 四、离线边界与待内网恢复终验项

- **样本 01（`dky3-1223`）原始 104 站 10 批 ZIP 与 G 原件**当前处于内网隔离，本报告的 S1-Micro 已完成状态机机制、双主 JSON 默认卡片展示、6 条注入反例与缩微数值口径的完整闭环验证，**不替代原始 104 站数据的全链路最终验收**。待内网原件到位后，直接复跑相同四维验收口径并与两份校核版 JSON 逐项比对。
