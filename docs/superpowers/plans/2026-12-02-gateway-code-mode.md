# Gateway Code Mode Implementation Plan

**Goal**
Deliver indicator discovery, comparable sampling, and follow-up from a saved result.

**Architecture**
Use the existing gateway catalog, composition and artifact paths. Add a task-scoped composition selection and retain direct calls. Follow the [accepted design](../specs/2026-12-02-gateway-code-mode-design.md).

## First delivery slice

- [x] Establish discovery, batch and composition baselines with the Node fixtures in `packages/capstone-agent/tests/fixtures/`.
- [ ] In an isolated worktree, test the bootstrapped task policy at the `general-sdk.mjs` composition boundary. Verify a disabled trial, an enabled trial, and a selected registered subset. Preserve direct MCP calls and require current catalog and task grants for each leaf.
- [ ] Run an indicator exploration through existing discovery, exact contracts and bounded sampling. Use test data with known missing values and distributions. Check recorded input identities, coverage, quantiles, saved output and follow-up access.
- [ ] In local-dev, use a real model and the existing App to exercise natural-language indicator discovery and one follow-up. Check download, saved references and actual execution display. Record model requests, model activity, wall clock, and gateway requests against a same-scope baseline.

## Dependent delivery slices

- [ ] Verify the executor isolation boundary in the target deployment before expanding real-data exposure.
- [ ] Persist per-partition slices and checkpoints, then prove pause, process loss, selective replay and unknown-call handling. Test GB-scale streaming with the enterprise resource acceptance criteria.
- [ ] Verify conversation grouping, progress and refresh against actual host receipts. Run the remaining exploration cases and use the acceptance results to decide trial expansion.

## First implementation boundary

**GB-scale local table verification.** The production staging and CSV export functions
processed 256 synthetic pages (16,384 keyed rows) under a 192 MiB V8 old-space limit.
The 17 output parts totalled 1,073,873,049 bytes. Streaming readback matched every
part digest and the independent digest of all input rows in order. Staging took
3.98 s and export took 2.16 s on this Mac. Peak resident memory was about 350 MiB.
The test covers local processing and split export. Remote transfer, post-restart
rehydration and browser delivery remain separate checks. Receipt:
`runs/gateway-code-mode/gb-stream.json`.

Run the same synthetic slice check from the repository root with
`node --max-old-space-size=192 packages/capstone-agent/tests/fixtures/verify-large-exploration-slice.mjs`.
It checks every CSV header, part size, part digest and the ordered body digest.
Allow 3 GiB of temporary disk space. The command removes its scratch directory.

The Native Pi server accepts `CAPSTONE_GATEWAY_CODE_MODE_TOOLS` as a comma-separated
list of exact registered gateway names. An empty value excludes gateway calls from
programs. An unset variable preserves existing behavior. Structured batches keep
their existing grant. The first synthetic indicator test verifies identity, missing
and zero counts, median, and observation reuse within the same task.

## DeepSeek Flash catalog and product reuse receipt

The isolated candidate used source `9acc6633`. Each arm used the same gateway
source, Sichuan grid, and requested CSV fields. The prompt specified the
dispatch mode. The program arm allowed only the registered metric-listing tool.
The direct arm excluded gateway programs. Provider cache history was uncontrolled.

| Observation | Program | Direct |
| --- | ---: | ---: |
| Completed model responses | 9 | 12 |
| Model phase elapsed seconds from host events | 45.651 | 41.309 |
| Submission to observed completion, seconds | 50.449 | 50.401 |
| Gateway calls | 2 | 3 |
| Composition calls / errors | 3 / 2 | 0 / 0 |

Both downloaded CSV files matched their published byte count and SHA-256. The
three requested fields matched after projection to common columns. The direct
arm included extra columns. This single-object test showed fewer model responses
and no wall-clock gain. It did not exercise multi-partition execution.

A follow-up selected the program CSV by the exact product reference. DeepSeek
Flash completed in 15.246 seconds with four model responses and zero gateway
calls. The downloaded Markdown matched its published digest and included all
three source values. This verifies across-instruction file reuse in one Thread.

The program arm tried the object discovery tool in a program through two
aliases. Both calls were blocked before invocation. Make program-scope feedback
distinct from a missing task grant and direct the already admitted tool to its
available paths. Verify the change locally, then measure a multi-object workload
before claiming a performance gain. Private receipts are in
`runs/gateway-code-mode/` in the isolated worktree.

## Three-object catalog comparison

Use source `6e829a86` and DeepSeek Flash for Sichuan, Zhejiang and Fujian.
Both arms completed, made six gateway calls, and delivered the same three
province, indicator identity, name and unit rows. Download sizes and SHA-256
digests matched the corresponding publication records. The program arm used
13 model responses and 50.524 seconds. The direct arm used 10 responses and
30.467 seconds. Host model phase totals were 41.607 and 22.693 seconds,
respectively. The program arm had two composition errors. The direct arm had
one rejected composition attempt despite its empty program scope.

The live program scope message differentiated task grants from program eligibility.
The model recovered to direct object discovery. The other program failure was a
preflight rejection for a missing required field. The test demonstrates scoped
composition and equivalent catalog output. It does not support switching catalog
reads to programs by default. Prioritize fixed-scope dependent pages and bounded
data processing in the next comparison. Reuse already verified source references
and validate result coverage before drawing timing conclusions.

## Dependent page comparison and executor reopen

Source `ce8e0996` ran a Sichuan AC line sample with DeepSeek Flash. Both arms
queried the line source in ID order with offsets 0, 2 and 4 and two rows per
page. The projected source columns differed. The program read the returned
`/data/next_page/arguments` and issued the subsequent calls. Both downloaded
CSV files matched their publication digests and contained the same six ID and
name pairs.

| Observation | Program | Direct |
| --- | ---: | ---: |
| Completed model responses | 14 | 21 |
| Input tokens reported by model events | 50,012 | 105,122 |
| Model phase elapsed seconds | 81.409 | 76.669 |
| Submission to observed completion, seconds | 90.567 | 85.632 |
| Gateway calls including discovery | 6 | 9 |

These runs show lower model-round and input-token counts in the program arm.
They show no wall-clock gain. Keep the next performance comparison on identical
query arguments and use repeated runs. The private comparison and query
fingerprints are under `runs/gateway-code-mode/`.

The paged export fixture replaces the composition executor after saving one
page and supplies the host-admitted historical root and page receipts. It
continues the two unfinished pages and verifies the exact final CSV. Unadmitted
and digest-changed root receipts dispatch no calls. The fixture preserves the
task workspace across executor reopen. A Worker or container restart that
removes that workspace still requires durable checkpoint restoration and
separate live verification.

## Fixed three-grid, three-page trial

DeepSeek Flash ran on source `8e596660`. The three completed runs each issued
the same nine exact gateway arguments and published the same 18 grid ID,
line ID and name rows. Download digests matched their publication receipts.
The initial provider failure issued zero gateway calls and is excluded.
The nominal direct arm actually used structured batches. The table reports
the observed paths and supplies no live direct-concurrent comparison.

| Observed mode | Model responses | Model phase seconds | Wall seconds | Input tokens |
| --- | ---: | ---: | ---: | ---: |
| Structured batch, run 1 | 6 | 31.264 | 40.486 | 32,440 |
| Structured batch, run 2 | 7 | 30.637 | 50.918 | 32,026 |
| Code Mode | 7 | 39.556 | 50.786 | 18,003 |

The two batch runs issued three leaf calls per page wave. In the program run,
one model response led to six later page calls. The model still invoked five
programs in total. One failed because it passed an object in the JSON pointer
position of tools.read. The program reduced input tokens in this trial and did
not reduce model phases or wall time compared with both batch runs.

The same workload needs an admitted direct-only tool surface to test direct
parallel calls. Prompt wording alone did not give that control. Preserve fast
single calls on the direct path. Use structured batches for known independent
calls. Evaluate programs where one execution spans multiple cursor waves,
branches on observed results, or consumes retained data several ways.

Independent local boundaries are under `runs/gateway-code-mode/`.
The synthetic cursor test ran 12 independent chains and 36 source calls in one
program. The conditional test made 15 calls across 12 partitions and avoided
detail calls in nine. The reuse test issued no source call in its second program.
The archived 154,974-row, 19,528,542-byte line CSV yielded the same statistics
with one streaming pass or three parses. Median local times were 0.364 and 1.266
seconds. That check measures file processing and carries no model or gateway
claim. Live paused recovery of GB-scale data remains open.

## Local State Grid scope comparison

The local published catalog supplied 28 province-level objects under six
regional grids. The scope audit classified 27 as included and five other
entities as excluded. It left western Inner Mongolia pending for operating
area evidence. The trial retained all 28 queried objects and kept the pending
classification separate. It establishes the local trial scope.

Both DeepSeek Flash arms issued 56 identical requests with two 20-row pages
per object and matching 28 coverage rows. The two coverage CSV downloads
passed byte and digest checks. The coverage tables each report 1,120 rows.
No additional source queries or tool errors were observed.

| Observed measure | Program | Structured batch |
| --- | ---: | ---: |
| Model responses | 10 | 14 |
| Model phase seconds | 95.629 | 70.571 |
| Submission to observed completion, seconds | 120.702 | 95.630 |
| Input tokens | 37,468 | 28,123 |
| Query span seconds, first start to last end | 19.341 | 42.245 |
| Peak observed leaf calls in flight | 8 | 8 |

One program invoked all 56 source calls after a single model response. Three
other program entries did preparation or processing. Two structured batches
each invoked 28 calls. The gateway span includes time between batches.
The program reduced model turns and dispatch span. Total time and input were
higher in this single pair. Compare a reusable executed program and repeated
runs before selecting the program as the default for this workload.

A subsequent instruction selected both exact program artifact versions. It
opened the 28-row coverage file and 56-row receipt index, issued zero gateway
calls, and delivered a digest-verified Markdown in 35.349 seconds. The readback
contained the expected totals and the pending scope. This verifies summary and
receipt-index reuse. Raw slice restoration and restart-safe GB storage remain
open. Receipts are in the isolated worktree under `runs/gateway-code-mode/`.

## Fixed partition template trial

Source `6a0bac59` offers the fixed `partitioned_pages` form only with an
explicit nonempty configured program scope. It accepts common first-page
arguments, known partition arguments, actual JSON pointers, and a per-partition
page limit. It uses the same authorized dispatch, follows actual returned
cursors, and writes coverage and reference index CSVs. The general program
and structured call modes remain available for their existing scopes.

The DeepSeek Flash trial used ready-to-submit parameters for the same 28
local objects. It made one template call, 56 identical gateway requests,
and no generated program call. The downloaded 28 coverage rows match both
earlier arms on partition ID, page count, data count, duplicate count, and
status. The second CSV contains 56 page-index rows. Both files passed byte
count and digest checks. The trial took 40.461 seconds, with four model
responses, 15.652 model phase seconds, and 18.191 seconds between the first
and last gateway events. No tool error was observed.

Earlier batch and free-form runs took 95.630 and 120.702 seconds. The template
test supplies more prepared arguments and uses a later source revision. The
observations support the fixed-template path for this workload. They do not
establish the same gain with new discovery, a different source, or repeated
matched runs. The template does not persist its intermediate aggregation
across Worker loss. Durable checkpoints and GB-scale slice restoration still
need verification. Private evidence is in `runs/gateway-code-mode/`.

## Basic exploration verification and advanced case suite

### 数据网关执行策略

先检查可复用的版本化切片，再按请求依赖选择执行方式。单次目录探索直接调用；
已知独立请求用结构化批次；重复分页、条件补查和同窗聚合优先选已注册模板并由
宿主发布。模型负责口径和来源选择，以及模板无法表达的临时依赖。

| 本地真实会话对照 | 注册模板自动发布 | 结构化批次 | 模型自由生成程序 |
|---|---:|---:|---:|
| 北京跨年同窗聚合 | 35.410 秒 | 50.392 秒 | 240.691 秒 |
| 张河湾条件补查 | 15.255 秒 | 50.350 秒 | 190.907 秒 |

每行均为四次相同网关请求。自动发布两次均为两次模型响应，零手工文件操作。
张河湾首次发布 10.655 秒，2025 年 240 点触发两次补查，2026 年跳过。
请求、分支和下载摘要见 `runs/gateway-code-mode/pumped-branch-auto-verified.json`。
计时为单轮本地观察，包含模型服务时间。

含同名产物防重改动的最新候选镜像已串行复跑。张河湾首发 9.134 秒、
完成 15.301 秒；北京首发 8.447 秒、完成 20.253 秒。两项各四次网关请求、
两次模型响应、零手工文件操作、零工具错误。输入参数、结果与下载摘要均通过
独立核验。对应回执为 `runs/gateway-code-mode/pumped-branch-auto-final-verified.json`
和 `runs/gateway-code-mode/summer-cross-year-auto-final-verified.json`。

| 当前任务条件 | 首选执行方式 | 切换条件与证据 |
|---|---|---|
| 指标或对象身份尚未确定 | 直接调用网关目录。按对象和方法获取缺省项、源原名及适用范围 | 有多个数据来源时分别保留来源。三省简单目录试验直接路径 30.467 秒，程序路径 50.524 秒 |
| 同一轮已知道若干独立请求，各自契约不同 | 使用现有结构化批次，按授权并发额度调度 | 下一步取决于本轮结果时等待对应回执，再决定是否补查 |
| 多省执行同样的查询和分页 | 采用 partitioned_pages 固定模板，读取实际返回的游标，发布覆盖表和逐页回执 | 28 个对象、56 次相同请求的试验中，固定模板 40.461 秒，批次 95.630 秒，自由程序 120.702 秒。固定模板使用了预备参数和较新的实现版本 |
| 补查对象、指标或窗口取决于中间数据 | 若分支规则能提前写清，可让一个受限程序在网关结果上做分支和裁剪。出现新的业务口径选择时交回模型 | 条件试验中 12 个分区有 9 个省去明细调用。动态程序端到端时延优势仍需同任务重复对照 |
| 切片已保存，用户修改区间、单位、分母或分位数 | 显式选择产物版本，在原始行上用程序计算。输出样本数、缺测数、单位和来源引用 | 仅当范围或字段超出保存内容时发起定向查询。旧版报告复用实测新增网关调用 0 次 |

| 固定跨年聚合后还需一次临时判断 | 在同一次 `paired_rollup` 中提交短 `result_script`，只处理精简的 `windows` JSON | 脚本不能调用网关。需要定向补查时，模型根据结果另行提交已授权的查询 |

迎峰度夏同口径复测中，固定模板、模板后单独生成脚本、结构化批次后生成脚本
返回相同的覆盖结论，且各用四次同参查询。固定模板用两次模型响应。
单次提交短脚本额外验证了按覆盖状态保留负荷均值的自定义规则。
隔离候选 `79e52029` 使用四次相同网关请求、一条组合调用，严格 JSON 核验通过。
一次模型响应失败增加约 100 秒，故单轮总耗时不适合当作通用收益。
回执为 `runs/gateway-code-mode/summer-glue-single-candidate-hardened-verified.json`。

计时以提交到可下载结果为主，同时记录模型时间、网关跨度、重试、输出一致性与
覆盖范围。网关跨度包含批次间隔，与模型阶段可能重叠。56 请求的自由程序比批次
少用 4 轮模型，但模型阶段多用 25.058 秒，端到端多用 25.072 秒。任务复杂度由
请求依赖和可复用产物判断。省份数量本身不足以触发动态代码生成。

跨年任务先固定对象 ID、指标口径、源版本与半开窗口。已知各年负荷和气象请求时，
优先选择现有聚合模板。早期以结构化批次为基线，按同窗覆盖做确定性聚合。北京复测两路各四次网关调用，
产物关键值一致，批次 40.310 秒，动态程序 65.352 秒。张河湾同期补查在固定来源后
也各发四次请求，两路只对有实测点的年度补查。该分支条件可确定，现用条件补查模板。
发电有效点计数用于覆盖判定，含实测零值。来源歧义或查询错误保留为无法辨识。
这些实测的覆盖、排队限制和产物记录见[验收案例](2026-12-02-pumped-storage-exploration-cases.md)。
从两项业务的会话事件逐条核对，批次版与动态版各四次网关请求的参数完全一致。
输入对照与各产物摘要保存在 `runs/gateway-code-mode/summer-cross-year-request-parity.json`
和 `runs/gateway-code-mode/pumped-branch-request-parity.json`。此核对复用保存事件，
没有发起业务取数。

耗时对照有执行范围限制。候选环境的程序白名单仅含 `data_gateway_query_source_records`。
迎峰度夏动态版事件 43 拒绝了负荷和气象工具，抽蓄动态版事件 76 拒绝了时序工具。
随后完成的四次请求来自降级路径。这两组耗时用于衡量当前配置下的降级成本。
验证原生动态编排速度时，需要在隔离候选显式准入这两项只读工具，并核对程序
内部子调用事件后再比较。已知独立请求和固定分支仍可走已验证的批次路径。

抽蓄原生复测 `thr_264e0f8e0f0f6412ec08` 确认四次查询均从程序发出。
首个父程序（事件 103）发两年发电查询，第二个父程序（事件 191）发
2025 年的抽水和蓄能查询。模型在两次程序之间读取结果并决定年份，
本次未将条件判断和两阶段调用合并为一次程序。该轨迹可作为固定条件模板的对照。
同配置批次复测 50.350 秒，模型阶段 42.378 秒，四次模型响应。
原生版 190.907 秒，模型阶段 183.141 秒，十一次模型响应。
从事件提取的四次参数逐项一致，两份产品均记 2025 年补查、2026 年跳过，
事件数保留 null。实际请求对照见 `runs/gateway-code-mode/pumped-branch-v3-parity.json`。
这组数据比较两种实际执行轨迹。单次模板编排仍需实现并实测。

预制条件覆盖模板随后在真实会话用一次组合调用执行两阶段。它读取发电
有效点数并只为 2025 年发出两项补查。共四次网关调用、四次模型响应，
端到端 30.253 秒，模型阶段 24.423 秒，无工具错误，最终产物下载摘要通过。
模板与执行回执在候选 `runs/gateway-code-mode/conditional-coverage-template-v1.js`
和 `pumped-branch-template-observation.json`。本次由模型提交预制代码，
尚未把版本化模板注册为产品工具。

参数化产品入口 `conditional_coverage` 随后通过真实会话验证。空动态程序工具
配置下，单次模板调用发出四次网关查询，与对照参数完全一致。2025 年
240 个有效点触发两次补查，2026 年零有效点跳过。下载摘要通过。
总耗时 25.360 秒，模型阶段 18.101 秒，四次模型响应，无工具错误。
核验记录为 `runs/gateway-code-mode/pumped-branch-registered-v2-verified.json`。

准入后的迎峰度夏原生复测已确认程序真正发出四次子调用。会话
`thr_a22badc2db1e359197ca` 的父程序事件 96 持有子调用事件 97–100，
四次响应均在父程序事件 109 前返回。第一次写程序时，批次形状校验在执行前拒绝
四项参数（事件 85）。因此试验还记录了模型理解调用契约和从观察读取结构的成本，
而非仅测网关吞吐。

原生复测发布的首份跨年 JSON 通过下载摘要校验，但业务结果未通过。源负荷
回执两年各有 29 个日桶，程序未正确定位嵌套的 `/data/0/result/data/points`，
发布结果将两年负荷都写成零有效分钟，进而漏掉同比和 2025 年相关结果。
同一会话继续使用已发请求的观察，最终产物与独立复算一致。两年各 41,760
有效分钟，配对 0/29 日，相关 null/0.552733，峰值与均值同比一致。
服务端受理到结束 240.691 秒，模型阶段 235.302 秒，14 次模型响应和 11 次
组合调用，网关请求仍为四次。该轮覆盖模型生成、诊断和修订成本。
独立核验记录为 `runs/gateway-code-mode/summer-cross-year-program-v3-verified.json`。

同配置结构化批次复测用时 50.392 秒，模型阶段 45.557 秒，7 次模型响应，
四次网关调用。两份最终产物的覆盖、同比和相关值一致。程序版耗时包含生成和修订。

迎峰度夏预制同窗汇总模板通过真实会话验证。一次程序发四次网关调用，
随后发布同一产物，无工具错误。14 个关键字段与独立复算一致，下载摘要通过。
总耗时 20.279 秒，模型阶段 16.317 秒，3 次模型响应。脚本与观察在候选
`runs/gateway-code-mode/paired-rollup-template-v1.js` 和
`summer-cross-year-template-observation.json`。这是预制脚本实验，仍由模型提交。

参数化产品入口 `paired_rollup` 在动态程序工具列表为空的候选环境中
一次调用完成四项查询。请求参数与此前批次逐项一致，14 项输出字段与独立
复算一致，发布文件摘要通过。服务端受理到首次发布 57.237 秒。
会话完成 225.953 秒，其中模型阶段 219.608 秒、七次模型响应。首次发布与
会话完成之间约 169 秒。该次注册入口验证正确性，端到端性能未复现预制脚本
试验的 20.279 秒。核验记录位于
`runs/gateway-code-mode/summer-cross-year-registered-verified.json`。
发布后模型收尾请求从事件 78 到 86 约 136.360 秒，以 `model_transport`
结束，计量为零。退避 1 秒后重试成功（89 至 97 约 19.092 秒）。
期间没有额外网关查询。该轮的终态延迟主要由模型传输故障及重试造成，
不能从公共事件进一步区分上游服务和网络根因。性能复测分别记录首次发布、
最终完成和传输异常。

同参数产品复测通过请求一致性、14 字段和下载摘要核验。首发 55.487 秒，
服务端受理到终态 66.854 秒，客户端轮询观测 70.387 秒。未重现
`model_transport`，有一次 `model_turn_incomplete` 重试。
四次网关子调用，无工具错误。此轮仍慢于结构化批次对照，不能将产品入口
的提速等同于预制脚本的单轮结果。证据为
`runs/gateway-code-mode/summer-cross-year-registered-repeat-timing.json`。

同参数启用 `output_name` 后，宿主直接发布 JSON。一次模板调用发四次网关
查询，零手工文件调用、零工具错误，两次模型响应。首发 28.309 秒，完整
会话 35.410 秒，模型阶段 31.103 秒。14 项字段、实际请求和下载摘要通过。
此轮说明发布路径是模板化的一部分。当前迎峰度夏同窗聚合首选注册模板并
由宿主发布。证据为 `runs/gateway-code-mode/summer-cross-year-auto-verified.json`。

后续实现以版本化模板承载批次、分页、结果结构读取、覆盖核对、同窗对齐、
聚合、保存与恢复。模型选择模板和参数，写少量依赖数据的胶合逻辑。
程序可用工具由任务授权、网关只读执行策略与运行环境配置取交集。
逐次校验并记录实际请求。环境工具列表用于灰度和验证，不随业务案例写死。
抽蓄先调用覆盖模板，再由明确规则选择补查；新业务判据或跨来源选择交给模型。
迎峰度夏复用两个年度的同窗聚合模板。比较时保留已知结果核对，并分别记录
模板冷启动、切片复用和必要的模型阶段耗时。

现有 `partitioned_pages` 的暴露条件还依赖显式配置程序工具列表。
实施时将模板可用性与灰度配置分开，模板发布条件使用已授权能力和模板契约。
显式空列表仍可关闭动态程序。新增聚合模板需使用相同的宿主校验与发布路径，
统一结构化批次和程序内批次的参数提示，避免把外层 calls 的 id 字段带进程序批次。

分页模板独立准入已在候选实测。动态程序配置为空时，模板仍对任务授权的
只读工具执行。两分区共四次网关请求，发布 2 行覆盖和 4 行回执索引，两份
下载摘要一致。总耗时 15.267 秒，无工具错误。组合工具 60 项回归通过。
候选证据为 `runs/gateway-code-mode/decoupled-template-observation.json`。

修订覆盖状态后，本机候选以显式记录查询授权复跑固定模板，耗时 40.522 秒。
28 个对象均在两页采样上限处仍有后续游标，覆盖状态均为 partial。56 页共
1,120 行。发布事件 206、207 在执行中登记覆盖表和逐页索引，219、220
在完成后更新同一对产物。逐字段对比仅 source_status 从 running 变为
completed；文件 ID、下载地址、字节数及摘要一致。复用时按任务与产物 ID
选择文件版本，计数时分别统计状态事件和唯一产物。

在条件补查对照中，两种方式均先查询 12 个分区，仅对命中的 3 个分区取明细。
逐次核对请求集合及结果，两边均调用 15 次。使用同一实现、并发上限 4 和
每次延迟 10 毫秒的合成网关，交替运行 9 对。单段程序执行中位数为
82.37 毫秒，两次结构化批次为 118.37 毫秒。两者均在宿主预先给定逻辑，
计时不含模型生成和成果发布。对这类轻量补查，约 36 毫秒的执行差距不足以
支持仅为提速而临时生成代码。已有相同规则时应复用；临时分析的选择仍须看完整
会话。逐轮回执见 `runs/gateway-code-mode/branch-paired.json`。

The isolated DeepSeek Flash candidate queried the same admitted metric for
two adjacent Beijing-time half-open day windows. The two runtime query
arguments match the two supplied inputs exactly. Each window returned 1,440
valid points. The CSV has matching units and source references, and its
download digest matches the publication. The initial instruction took 30.247
seconds with two data-gateway calls and no tool error. No source quantile was
requested. A local known-answer fixture independently checks inclusive quartiles.

The follow-up selected the exact CSV version and reported a mean difference
of 177.324 MW after rounding. It completed in 35.366 seconds, issued zero
gateway calls, and published digest-verified Markdown. The basic chain has
real API-level evidence for catalog discovery, comparable-window sampling,
download and selected-product reuse. The browser process presentation and
full free-form indicator-to-raw-distribution case remain open.

The [advanced pumped-storage scenarios](2026-12-02-pumped-storage-exploration-cases.md)
cover identity, segmented coverage, event windows, targeted evidence checks,
and decisions after pause. Independent checks recovered the 33 province IDs
and 75 coverage rows, including the last-day reconciliation. Six synthetic
cases cover continuity, overlap, gaps and condition boundaries. Current
candidate execution of the full advanced suite remains open. Private outputs
and independent replay receipts are under `runs/gateway-code-mode/`.

The natural-language distribution probe completed in 60.344 seconds. Its
prior successful reference resolves to the published all-scope supply and
receipt indicator. The current catalog did not support interpreting that
reference as provincial grid load. The candidate recorded the definition
gap, issued no raw-series query, and published a digest-verified gap JSON.
The earlier day comparison establishes valid windows for the pinned indicator.
A matched provincial-load raw distribution still needs a confirmed metric
and an admitted raw-series access path. The observed program-scope rejection
in this probe was followed by direct catalog reads.
