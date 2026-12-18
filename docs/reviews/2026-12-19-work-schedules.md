# 工作状态调度的交错复查

2026-12-19 · [内核验证和适用范围](2026-12-18-work-runtime.md) · 开发代码 `a306731b0`

## 判定方法

一个目标已有冲突，模型已排队。另一个目标在等一项读取，还有一个已选后继。用户可以在任一阶段更正范围。检验不依赖题目、模型采样、网络延迟或真实凭据。

| 事件 | 输入 | 应满足的条件 |
| --- | --- | --- |
| P | 尝试取得发送许可 | 仅原请求在当前修订下可获得一次许可 |
| S | 独立读取返回 | 已更正时核对原请求。不得接纳旧值 |
| W | 尝试在局部判断进行时派发后继 | 许可有效、判断未结束、输入就绪且仍获授权，才允许派发一次 |
| D | 后继回执到达 | 没有派发就没有回执。已派发的回执按原请求核对 |
| R | 尝试接纳或拒绝该次模型响应 | 只能提交一次。更正后原决策不可再提交 |
| C | 用户更正范围 | 下一次判断针对新修订。保留此前已完成且不依赖变化范围的回执 |

约束是 P 在 R 之前、W 在 D 之前。每种顺序分别模拟判断获准或被拒，独立分支依赖或不依赖新范围。全程用临时存储，每个事件前重开工作，每个事件后从头重放。用已提交的状态判断正确性，不把时间当作顺序依据。

## 复查命令

在已完成本地安装的仓库根目录运行。使用仓库内核及其公开测试夹具。无需 `runs/` 目录的历史文件，不启动模型、网关、容器或后台任务。

```sh
PYTHONPATH=packages/capability-agent-kernel/tests/runtime \
  uv run --project packages/capability-agent-kernel python - <<'PY'
from collections import Counter
from itertools import permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from test_work_runtime import start, select, open_work, question, read, observe, InvalidPlan


if not __debug__:
    raise RuntimeError("Run with Python assertions enabled.")


def stale(w, call):
    before = w.snapshot()
    try:
        call()
    except InvalidPlan:
        assert before == w.snapshot()
    else:
        raise AssertionError("unexpected admission")


def scenario(path, order, rejected, scoped, totals):
    w = start(path)
    select(w, question("a"), question("b"), read("issue", targets=["a"], scope=["day"]),
           read("source", targets=["b"], scope=["day"] if scoped else []),
           read("child", targets=["b"], depends=["source"]))
    calls = {c["id"]: c for c in w.dispatch(2)}
    source = calls["source"]
    assert observe(w, calls["issue"], "conflict")
    claim = w.claim(capacity=2, managed=True)
    w.bind_dispatch(claim["request"], "request-2")
    req = claim["request"]
    child = None
    processed = set()
    for event in order:
        w = open_work(path)
        before = w.snapshot()
        assert w.next(2) == open_work(path).next(2) and w.snapshot() == before
        current = "C" not in processed
        if event == "P":
            def send():
                return w.permit_dispatch(req, "request-2", claim["digest"])
            if current:
                assert send()
                totals["issued"] += 1
            else:
                totals["superseded_before_permit"] += 1
            stale(w, send)
        elif event == "C":
            assert w.instruct("new-scope", "Use the new scope", scope={"day": "D2"}, expected=1) == 2
            if "P" in processed and "R" not in processed:
                totals["superseded_after_permit"] += 1
        elif event in ("S", "D"):
            call = source if event == "S" else child
            if call:
                assert observe(w, call) is current
                assert not observe(w, call)
                if not current:
                    w.confirm_retired_read(call)
                    stale(w, lambda: w.confirm_retired_read(call))
                    totals["late"] += 1
        elif event == "W":
            if current and "P" in processed and "R" not in processed:
                calls = w.dispatch(2, during=req)
                if "S" in processed:
                    child, = calls
                    assert child["id"] == "child"
                    totals["parallel_child"] += 1
                else:
                    assert calls == []
                assert not w.dispatch(2, during=req)
            else:
                stale(w, lambda: w.dispatch(2, during=req))
        elif event == "R":
            def respond():
                if rejected:
                    return w.reject(req, "unaccepted decision")
                return w.decide(req, {"changes": [question("detail", refs=["issue"])]})
            if current:
                respond()
                totals["reject" if rejected else "accept"] += 1
            stale(w, respond)
        processed.add(event)
        assert w.journal.load(replay=True) == open_work(path).journal.load()
    state = w.journal.load()
    assert state["revision"] == 2 and not state["claim"] and not state["unresolved"]
    assert state["read_count"] == 2 + bool(child)
    assert state["model_count"] == 2
    assert w.next(2) == {"action": "model", "reason": "correction"}
    fresh = w.claim(capacity=2, managed=True)
    assert fresh["request"] != req and fresh["view"]["revision"] == 2
    kept = set()
    if not scoped and order.index("S") < order.index("C"):
        kept.add("source")
        if child and order.index("D") < order.index("C"):
            kept.add("child")
    assert set(fresh["view"]["eligible_refs"]) == kept, (fresh["view"]["eligible_refs"], kept)
    assert set(fresh["view"]["observations"]) <= kept
    if kept:
        totals["unaffected"] += 1
    assert "recovery" not in fresh["view"]["decision_need"]
    assert w.journal.load(replay=True) == open_work(path).journal.load()
    totals["completed"] += 1


totals = Counter()
for order in permutations("PSWDRC"):
    if order.index("P") < order.index("R") and order.index("W") < order.index("D"):
        for rejected, scoped in product((False, True), repeat=2):
            with TemporaryDirectory() as path:
                try:
                    scenario(Path(path), order, rejected, scoped, totals)
                except Exception:
                    print("failed", "".join(order), rejected, scoped, totals)
                    raise
assert totals["completed"] == 720
assert totals["superseded_before_permit"] + totals["issued"] == totals["completed"]
assert totals["accept"] + totals["reject"] + totals["superseded_after_permit"] == totals["issued"]
print(totals)
PY
```

## 已验证的范围

共 180 种顺序，四种条件组合，720 条轨迹。每条都检查旧请求隔离、独立分支能否继续、接收的原件范围以及重放一致性。检查中有 384 次迟到回执、48 次判断期间派发的独立后继和 180 条保留不受更正影响的结果的轨迹。分类有交集。

在本机 macOS 和同一提交构建的本地 Pi Linux 镜像中核对，分类一致。镜像内使用相同的纯内核夹具，无需安装测试框架。该实验只覆盖上表的事件及先后关系。外部服务产生的实际副作用和多宿主所有权转移需按各自协议另验。
