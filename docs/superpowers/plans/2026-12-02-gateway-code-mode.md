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

| 当前任务条件 | 首选执行方式 | 切换条件与证据 |
|---|---|---|
| 指标或对象身份尚未确定 | 直接调用网关目录。按对象和方法获取缺省项、源原名及适用范围 | 有多个数据来源时分别保留来源。三省简单目录试验直接路径 30.467 秒，程序路径 50.524 秒 |
| 同一轮已知道若干独立请求，各自契约不同 | 使用现有结构化批次，按授权并发额度调度 | 下一步取决于本轮结果时等待对应回执，再决定是否补查 |
| 多省执行同样的查询和分页 | 采用 partitioned_pages 固定模板，读取实际返回的游标，发布覆盖表和逐页回执 | 28 个对象、56 次相同请求的试验中，固定模板 40.461 秒，批次 95.630 秒，自由程序 120.702 秒。固定模板使用了预备参数和较新的实现版本 |
| 补查对象、指标或窗口取决于中间数据 | 若分支规则能提前写清，可让一个受限程序在网关结果上做分支和裁剪。出现新的业务口径选择时交回模型 | 条件试验中 12 个分区有 9 个省去明细调用。动态程序端到端时延优势仍需同任务重复对照 |
| 切片已保存，用户修改区间、单位、分母或分位数 | 显式选择产物版本，在原始行上用程序计算。输出样本数、缺测数、单位和来源引用 | 仅当范围或字段超出保存内容时发起定向查询。旧版报告复用实测新增网关调用 0 次 |

计时以提交到可下载结果为主，同时记录模型时间、网关跨度、重试、输出一致性与
覆盖范围。网关跨度包含批次间隔，与模型阶段可能重叠。56 请求的自由程序比批次
少用 4 轮模型，但模型阶段多用 25.058 秒，端到端多用 25.072 秒。任务复杂度由
请求依赖和可复用产物判断。省份数量本身不足以触发动态代码生成。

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
