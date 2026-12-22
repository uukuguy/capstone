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

```tla
Handoff(h) ==
    /\ h.selected = h.shown
    /\ (h.pending => h.next # {})
    /\ h.next \subseteq h.offers
    /\ (h.pending => \A i \in DOMAIN h.selected : \E a \in h.next : a[1] = i)
```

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

1. 状态机推进已获授权的工作。需要解释、选择或判断时才调用模型。计算结果和来源凭据由执行记录提供。
2. [生成程序](reader_check.py)用 Lean 执行四个布尔输入的全部 16 种组合，审计证明依赖并检查故障变体。Python 的[有限判定表](../../packages/capstone-agent/src/capstone_agent/reader_policy.py)要和输出逐项一致。
3. [运行时适配](../../packages/capstone-agent/src/capstone_agent/reader_handoff.py)用实际列表比较、行动是否存在和集合成员关系查表。[时序报告](../../packages/capstone-agent/src/capstone_agent/native_series_report.py)按选定顺序逐段从回执重建结果，单独读取候选正文与引用。当前每段提供一个行动，外层还按完整报告检查顺序、附加说明与交付范围。
4. 模型草稿含内部 JSON 或未绑定数值时，保留已核对的计算面板，按回放事实给出建议。恢复中发现存档与凭据不符时，拒绝该候选，保留原记录供诊断。离线 TLC 不修改历史，不触发模型，也不取得下一轮执行权限。
5. 对“下一步”的追问作为新指令进入会话状态机。先核实权限、引用、来源版本和范围。建议比较一个时窗，并不表示系统已经执行了比较或开启实时监控。

## 在本地运行

按[环境说明](README.md)准备固定版本的 Lean、TLC 和项目环境。在仓库根目录执行以下命令。

```sh
make check-harness-handoff
```

这条命令核对交付定理、有限表、实际 Python 例子和中英文双成果轨迹。反例用临时工作日志生成，重建校验链后送入同一回放器。这样可以确认错误由 `Handoff` 规则识别。先检查正常轨迹能通过，再逐个删除、替换或交换对应字段。[反例源码](trace_replay.py)中的函数名为 `progress_sample`。完整的跨层回归入口为 `make check-harness`。

## 保证到哪里

新报告契约 `measurement-delivery/6` 覆盖已选且有凭据的时序计算，包括引用交付、部分结果与模型解读超时后保留的计算。旧版本按原契约重放。普通问答、待确认和只有文件预览的场景有各自的规则。前端也只显示与当前指令和答复同源的进展。内部问题数量不能解释成用户尚未完成的任务数。

Lean 证明的是给定输入下的判定关系。源数据真实性、抽取与分类正确性、模型是否选全了用户关心的问题、下一步是否最有业务价值，各有独立验证责任。保留证据能让人复查。业务上是否足够由用户和领域验收决定。
