# 把“保留成果，告诉用户下一步”写成 TLA+ 和 Lean

设想一次分析已经算出了通道峰频，告警规则还要复核。工程师需要知道哪些结果可以用、它们来自哪份数据、下一步该核对什么。先把这三个问题写成程序可读的事实。证明不要求给“有帮助”打分。

## 先把原则拆成可观察的承诺

| 业务要求 | 程序拿什么比较 | 刻意放入的错误 |
| --- | --- | --- |
| 保留本轮选定的成果 | 按顺序比较结果标识、来源回执及公开段落。顺序和重复次数都算 | 从两项分析中删掉第二项 |
| 结论能追溯 | 比较回执归属、附件版本、内容摘要和计算范围 | 把同名文件的另一版填入正文 |
| 有待处理工作时，给出下一步 | 检查每项成果对应的建议 | 两项分析共用第一项的建议 |
| 建议与事实相符 | 建议必须来自该项当前允许的集合 | 离线回放只发现候选，却写成已开启在线监控 |

这里的“选定”来自执行记录、必做项与来源规则。不能先拿答复里出现的段落当成全部应交成果，再用这份清单检查答复。对可选的对比项，模型仍需明确选择它。遗漏了用户真实意图的问题要另用原题和独立目标检查。

## 第一步，写 TLA+ 的轨迹约束

[WorkTrace.tla](WorkTrace.tla) 的状态变量 `pos` 指向本次回放的位置。`Next` 每次消费一条事件，`Check` 按事件检查约束。新版本交付时，下面的谓词检查已经写入的事实。

下面是一个可单独运行的文件 `HandoffDemo.tla`。`Handoff` 逐行取自实际规格。`Cases` 是五个候选交付，依次为原样交付、漏掉成果、没有建议、给出未获准建议、漏掉第二项建议。实际系统用事件记录代替这五个候选。

```tla
---------------------- MODULE HandoffDemo ----------------------
EXTENDS Naturals, Sequences
VARIABLE pos

Handoff(h) ==
    /\ h.selected = h.shown
    /\ (h.pending => h.next # {})
    /\ h.next \subseteq h.offers
    /\ (h.pending => \A i \in DOMAIN h.selected : \E a \in h.next : a[1] = i)

Good == [selected |-> <<"A", "B">>, shown |-> <<"A", "B">>, pending |-> TRUE,
         offers |-> {<<1, "review">>, <<2, "compare">>},
         next |-> {<<1, "review">>, <<2, "compare">>}]
Cases == <<Good, [Good EXCEPT !.shown = <<"A">>],
           [Good EXCEPT !.next = {}],
           [Good EXCEPT !.next = {<<1, "review">>, <<2, "startLive">>}],
           [Good EXCEPT !.next = {<<1, "review">>}]>>
Init == pos = 1
Next == IF pos < Len(Cases) THEN pos' = pos + 1 ELSE UNCHANGED pos
Expected == Handoff(Cases[pos]) = (pos = 1)
================================================================
```

将下面的内容存为同目录下的 `HandoffDemo.cfg`。它指定初始状态、如何前进一步、每一步都必须满足的条件。

```text
INIT Init
NEXT Next
INVARIANT Expected
```

`Expected` 断言只有第一个候选可以交付。按[环境说明](README.md)准备 TLC。将两个示例文件放在 `runs/verification/handoff-example/`，从仓库根目录执行。

```sh
jar="$PWD/runs/verification/tla2tools.jar"
cd runs/verification/handoff-example
java -cp "$jar" tlc2.TLC -workers 1 HandoffDemo
```

可看到 `5 distinct states`。去掉 `Handoff` 中含 `DOMAIN` 的一整行，保留第 5 例，重新运行。TLC 将报告 `Invariant Expected is violated` 和 `pos = 5`。这说明规则放过了一个应该拒绝的候选。

- `/\` 表示同时满足。`selected` 和 `shown` 是有序序列，分别表示应保留的成果和实际交付。
- `=>` 是蕴含。`# {}` 表示集合非空。`pending` 表示这个交付还需继续处理。
- `\subseteq` 表示每个实际提出的行动必须在本次允许的建议里。
- 最后一行按位置检查。对每个成果位置 `i`，都要能找到一个标了该位置的行动。即使第一项给了建议，第二项仍可能漏掉。

例如两项成果都保留了，`pending = TRUE`，允许的建议为 `{<<1, 3>>, <<2, 2>>}`。实际只给出 `{<<1, 3>>}`。前三条都成立，最后一条在 `i = 2` 失败。数字是动作类别标识，没有权重和评分。TLC 将该事件标为 `Handoff`，报告出错位置。

[独立投影](trace_progress.py)只把临时编号和有限状态交给 TLC。它独立读取回执及正文里的版本、内容指纹、行范围和建议。它不计算频谱，也不验证每个单元格。完整段落逐字比较由应用执行。回放检查实际记录，范围限于已输入的轨迹。对有限状态空间的穷举另见 [Harness.tla](Harness.tla)。

## 第二步，写 Lean 4 的验收函数和定理

[Reader.lean](Reader.lean) 用同一个类型表示三个身份字段。它们可以是任意字符串，证明与具体频率无关。

```lean
structure Product where
  result : String
  source : String
  sectionId : String
  deriving DecidableEq

def deliverable (preserved pending proposed offered : Bool) : Bool :=
  preserved && (!pending || proposed) && (!proposed || offered)

def handoff (chosen shown : List Product) (pending : Bool)
    (offers : List String) (next : Option String) : Bool :=
  deliverable (decide (chosen = shown)) pending next.isSome
    (match next with
     | none => false
     | some action => decide (action ∈ offers))

theorem sameProducts {chosen shown : List Product} {pending : Bool}
    {offers : List String} {next : Option String}
    (ok : handoff chosen shown pending offers next = true) : chosen = shown := by
  simp [handoff, deliverable] at ok
  exact ok.1.1

theorem nextStepRequired (chosen shown : List Product) (offers : List String) :
    handoff chosen shown true offers none = false := by
  simp [handoff, deliverable]

theorem nextStepOffered {chosen shown : List Product} {pending : Bool}
    {offers : List String} {action : String}
    (ok : handoff chosen shown pending offers (some action) = true) : action ∈ offers := by
  simp [handoff, deliverable] at ok
  exact ok.2

theorem progressCanShip (products : List Product) (step : String) (offers : List String)
    (available : step ∈ offers) : handoff products products true offers (some step) = true := by
  simp [handoff, deliverable, available]
```

`decide` 把“两个列表是否相等”变成布尔值。`Option String` 区分没有建议的 `none` 和有建议的 `some action`。`!pending || proposed` 就是“如果还需继续，就得有建议”。当 `pending = true` 且 `next = none`，它化简成 `false || false`，整条验收必定返回 `false`。`simp` 展开定义并完成这一步，Lean 内核检查证明。无论成果列表多长、来源叫什么，结论都成立。

`sameProducts` 从“验收为真”反推交付与选定成果相同。`nextStepOffered` 证明已接受的建议一定属于允许集合。`progressCanShip` 还证明，只要保留成果并给出允许的行动，有待办也能交付。它防止把“全部拒绝”误当成安全。

把以下代码放在上述定义之后可以看到四个具体结果，依次为 `true`、`false`、`false`、`false`。

```lean
def resultA : Product := ⟨"peak", "receipt-A", "table-A"⟩
def resultB : Product := ⟨"peak", "receipt-B", "table-A"⟩

#eval handoff [resultA] [resultA] true ["compare"] (some "compare")
#eval handoff [resultA] [resultB] true ["compare"] (some "compare")
#eval handoff [resultA] [resultA] true ["compare"] none
#eval handoff [resultA] [resultA] true ["compare"] (some "startLive")
```

## 第三步，接入状态机的交付路径

TLA+ 一次检查整条事件中的全部成果。上面的 Lean 函数接收一个可选行动，因此应用要对每项成果分别调用。下面四个值均由宿主计算。正式结果标识、回执和段落都相同，第一项才为真。

```python
return DELIVERABLE[chosen == shown, pending, next_step is not None,
                   next_step is not None and next_step in offers]
```

例如两项都保留，第二项漏掉了建议。核验第二项时查到的行是 `(True, True, False, False)`，判定为 `False`。第一项的建议不能代替第二项。形式化保证还依赖外层确实逐项调用。为此要把两项同时写入日志，故意删掉第二项建议，再让另一套检查器独立读出这次错误。

[跨层对照](handoff_agreement.py)枚举 1 到 3 项成果。每项都有两种来源状态和三种行动状态，整份报告还有待办与无待办两种情况。一共 `2 × (6 + 36 + 216) = 516` 种。Python 对每项使用由 Lean 生成的表，合并各项决定。TLC 对同一批输入独立计算 `Handoff`，逐项确认两边结果相同。合法的有 17 种，另外 499 种拒绝。该检查覆盖这个有限范围。源数据是否被正确抽取，仍要用前面的实际工作日志检查。

1. 状态机推进已获授权的工作。需要解释、选择或判断时才调用模型。计算结果和来源凭据由执行记录提供。
2. [生成程序](reader_check.py)用 Lean 执行四个布尔输入的全部 16 种组合，审计证明依赖并检查故障变体。Python 的[有限判定表](../../packages/capstone-agent/src/capstone_agent/reader_policy.py)要和输出逐项一致。
3. [运行时适配](../../packages/capstone-agent/src/capstone_agent/reader_handoff.py)用实际列表比较、行动是否存在和集合成员关系查表。[时序报告](../../packages/capstone-agent/src/capstone_agent/native_series_report.py)按选定顺序逐段从回执重建结果，单独读取候选正文与引用。当前每段提供一个行动，外层还按完整报告检查顺序、附加说明与交付范围。
4. 模型草稿含内部 JSON 或未绑定数值时，保留已核对的计算面板，按回放事实给出建议。恢复中发现存档与凭据不符时，拒绝该候选，保留原记录供诊断。离线 TLC 不修改历史，不触发模型，也不取得下一轮执行权限。
5. 对“下一步”的追问作为新指令进入会话状态机。先核实权限、引用、来源版本和范围。建议比较一个时窗，并不表示系统已经执行了比较或开启实时监控。

## 在本地运行

按[环境说明](README.md)准备固定版本的 Lean、TLC 和项目环境。用上面的两个 Lean 代码块依次组成 `HandoffDemo.lean`，执行 `lean HandoffDemo.lean` 即可查看四个返回值。在仓库根目录执行以下命令。

```sh
make check-harness-handoff
```

这条命令核对交付定理、有限表、实际 Python 例子和中英文双成果轨迹。反例用临时工作日志生成，重建校验链后送入同一回放器。这样可以确认错误由 `Handoff` 或 `Assessment` 规则识别。先检查正常轨迹能通过，再逐个删除、替换或交换对应字段。[反例源码](trace_replay.py)中的函数名为 `progress_sample`。完整的跨层回归入口为 `make check-harness`。

## 保证到哪里

报告契约 `measurement-delivery/6` 和 `/7` 覆盖已选且有凭据的时序计算，包括引用交付、部分结果与模型解读超时后保留的计算。旧版本按原契约重放。普通问答、待确认和只有文件预览的场景有各自的规则。前端也只显示与当前指令和答复同源的进展。内部问题数量不能解释成用户尚未完成的任务数。

Lean 证明的是给定输入下的判定关系。源数据真实性、抽取与分类正确性、模型是否选全了用户关心的问题、下一步是否最有业务价值，各有独立验证责任。保留证据能让人复查。业务上是否足够由用户和领域验收决定。

## 另一个例子，避免把“有依据”推成“问题都答完了”

一次 WAMS 首问产生了四个问题，接着生成五条判断。每条判断都引用了同一份有效测量，但都没给出对应问题。用 `5 ≥ 4` 会得出错误结论。这里需要集合关系。

在 [Acceptance.lean](Acceptance.lean) 里，`unlinkedRemainsOpen` 证明没有显式关联时，不论是否有在途动作、判断是否自称有依据、来源是否有效，该问题都保持未回答。[WorkTrace.tla](WorkTrace.tla) 的 `Questions` 逐个核对尚未解决的问题是否仍保留在交付记录中。模型本轮可见的判断结构使用 `refs` 列出数据来源，使用 `answers` 列出对应问题。没有回答任何开放问题时可以提供空列表。即使模型漏掉链接，系统也不会根据名称、数量或排序猜出关系。已取得的成果仍可交给用户继续使用。

## 连上了问题与证据，为什么还要检查判断

本地 WAMS 回放出现过这样一条记录。计算表里是 0.58 Hz，模型把它写成了 58 Hz。公开表格从计算回执重建，显示正确。内部判断引用了真实的结果，还关联了四个问题。只检查引用和关联，就会允许它把四个问题都标成已回答。

解决办法是明确每条引用能够证明什么。引用整份计算只能定位那次计算。要认可某个数值主张，还需把来源、通道、字段、单位和对应值绑定起来。即使数值恰好相同，频率和幅值也不能互换。

当前 `measurement-delivery/7` 的自由文本判断没有这样的字段绑定。对引用测量结果或它的检查视图、含十进制数字的判断，应用保留引用和问题关联，改为提示复核数值、通道与单位，状态为 `limited`。引用指向的结果和报告里的正式计算表均保持原样。这条保守规则同样拦下正确手抄的数字、全角数字和带编号的通道名。它没有检查数字的中文写法，也不自动判断定性解释的业务正确性。

- [Reader.lean](Reader.lean) 中的 `reviewNumber` 判定是否需要复核。`numberNeedsReview` 证明满足条件后只能写入待复核的判断，`assessmentLinks` 证明无论输入如何，处理前后的引用与问题关联保持一致。`noticeCannotConfirm` 阻止把系统生成的复核说明直接提升成已确认结论。
- [执行入口](../../packages/capstone-agent/src/capstone_agent/native_work.py)把两种判断输入都送到[同一个检查函数](../../packages/capstone-agent/src/capstone_agent/native_series_report.py)。线上查询 8 种布尔组合，原有的问题判定据此保留未结项。数值报告仍可以正常交付。
- [WorkTrace.tla](WorkTrace.tla) 的 `Assessment` 逐次检查有测量来源的已记录判断。记录中不可保留未绑定的数字，保留的复核说明不得被标成已确认。投影重新查找来源和字符，不读在线结论。用 `trace_check.py --stdin --current-assessments` 可按新规则复查旧轨迹。该例按原契约通过，按新规则在第 28 个事件报出 `Assessment`。原事件和已发布答复不改写。

把检查放在“这项判断能否关闭问题”的入口，用户就能先使用已有的计算结果。下一轮复查时仍知道要核对哪一项、证据在哪里。核心约束是对事实和状态转换的限制，不需要为原则设一个分数。

### 已核验的字段选择

`measurement-delivery/8` 允许在 `agent_work.findings` 里选择一个来源的一个字段。例如 `{"refs":["r"],"field":"signal.2","answers":["peak"]}` 中的 `r` 必须出现在本次 `eligible_refs` 中，并在 `inputs.measurement_fields.r` 提供该字段。列号按原表计数。模型不能同时提交 `text` 或指定数值。重复峰并列时不提供多数峰，拟合和回放缺失时不提供对应项。定性分析可以另写一项。

应用核对文件版本、内容、请求参数、结果摘要和当前引用，在输出和读回时从结果重建整句。Lean 生成的判断表只对精确匹配的受支持字段保留数值。TLC 独立从回执重建候选语句，在每个事件按来源比较匿名标识。旧版回执保留原验收规则。形式化验收不判定问题和业务结论是否语义相关。
