"""Long-work experiment. All stores, policies, quantities and corrections are synthetic."""

from pathlib import Path
import json
from time import monotonic

from .cases import POLICY
from .engine import Loop, Read, encode, require

COUNT = 20
CHANGED = 7
MODES = ("history", "state", "linked")
SOURCES = ("ledger", "signed")
GOAL = (
    "对全部20个仓执行库存汇总及独立差异核查。先取全量主账合计，再查看独立核查。"
    "如有差异，必须读取签收原件并按涉事仓自己的生效约定裁决。不得叠加两种数量，不得跨日。"
    "报告当前日期、最终总数、采用的来源、理由。引用主账总表、核查、签收原件和该仓约定及主账。"
    "答案第一行格式为 日期|总数|来源代码，来源代码用 ledger 或 signed。第二行说明依据。"
)
RULES = POLICY + """
新指令替代旧统计日期。earlier 是历史记录，已过期的值不能用于本次结论。
choices 列出本次仍能选择的操作，包括依赖前序观察的操作。evidence 是当前有效回执。
缺少摘要时，可用 inspect 展开现有标识的原件。引用用当前标识。只在获得证据后给出总数。"""


def warehouse(source):
    require(source in SOURCES, "unknown fixture")
    reads = {}
    ids = [f"{i:02}" for i in range(1, COUNT + 1)]
    for i, suffix in enumerate(ids, 1):
        rule = source if i == CHANGED else SOURCES[i % 2]
        policy = f"{suffix}仓。对账差异按 {rule} 作为唯一结算来源。"
        reads["terms" + suffix] = Read(
            f"{suffix}仓约定", (), ("contract",),
            lambda _, __, value=policy: ("ok", value, {"terms": value}))

        def balance(scope, inputs, number=i):
            day = scope["day"]
            qty = (200 if day == "D1" else 30) + number
            return "ok", f"{day} 主账 {qty} 件。", {"qty": qty, "day": day}

        reads["qty" + suffix] = Read(f"{suffix}仓主账", ("terms" + suffix,), ("day",), balance)

    def aggregate(scope, inputs):
        total = sum(item["qty"] for item in inputs.values())
        return "ok", f"{scope['day']} 主账初步合计 {total} 件。", {"total": total, "day": scope["day"]}

    def audit(scope, inputs):
        message = f"{scope['day']} 07仓签收与主账不符。裁决需查 terms07、qty07 和签收原件。"
        return "conflict", message, {"difference": "07", "day": scope["day"]}

    reads["total"] = Read("汇总全部仓的当前主账", tuple("qty" + i for i in ids), (), aggregate)
    reads["audit"] = Read("独立检查总表中的差异", ("total", "terms07", "qty07"), (), audit)
    reads["ticket"] = Read("差异仓的签收原件", (), ("day",),
                           lambda scope, _: ("ok", f"{scope['day']} 07仓签收 45 件。",
                                             {"qty": 45, "day": scope["day"]}), ("audit", "conflict"))
    return reads


class WarehouseLoop(Loop):
    # Fixed host grant for these synthetic sources only. The proposal limit stays 12.
    max_expanded_nodes = 48


def open_work(path, source):
    return WarehouseLoop(path, "warehouse", "warehouse-v1-" + source, warehouse(source))


def schedule(loop, names, issue, basis=()):
    loop.decide(loop.seq, {"issue": issue, "plan": names, "basis": list(basis),
                           "hypothesis": "以当前登记资料为准，待复核。"})


def settle(loop):
    while loop.step():
        pass


def checkpoint(path: Path, source, *, reopen=True, fixed=True):
    """Change the day with four old reads still queued. Return at a decision boundary."""
    require(not path.exists(), "fresh work required")
    loop = open_work(path, source)

    def restart():
        if not reopen:
            return loop
        loop.db.close()
        return open_work(path, source)

    keys = [f"{i:02}" for i in range(1, COUNT + 1)]
    loop.instruct("统计日 D1。" + GOAL, {"day": "D1", "contract": "V1"})
    for group in (keys[:10], keys[10:]):
        schedule(loop, ["terms" + k for k in group], "核对生效约定")
        settle(loop)
    schedule(loop, ["qty" + k for k in keys[:10]], "读取当日数据")
    for _ in range(6):
        require(loop.step(), "expected progress")
    loop = restart()
    loop.instruct("更正统计日为 D2。保留原有裁决条件。" + GOAL, {"day": "D2", "contract": "V1"})
    for group in (keys[:10], keys[10:]):
        schedule(loop, ["qty" + k for k in group], "读取更正后的当日数据")
        require(loop.step(), "expected progress")
        loop = restart()
        settle(loop)
    if fixed:
        for op in ("total", "audit", "ticket"):
            # Keep the two numerical inputs in every arm to isolate the older rule.
            basis = ("total", "qty07") if op == "ticket" else ()
            schedule(loop, [op], "复核主账与差异", basis)
            settle(loop)
    return restart()


def previous_events(loop):
    """Render prior decisions and returned observations without internal IDs or raw data."""
    events = []
    for kind, payload in loop.db.execute("SELECT kind,body FROM log ORDER BY seq"):
        row = json.loads(payload)
        if kind == "instruction":
            events.append({"goal": row["goal"], "revision": row["revision"]})
        elif kind == "plan":
            events.append({k: row[k] for k in ("issue", "hypothesis", "targets", "basis")})
        elif kind == "receipt":
            events.append({row["id"]: [row["status"], row["summary"]]})
        elif kind == "inspect":
            events.append({"inspect": row["refs"]})
    return events


def decision_input(loop, mode):
    """The same base view is used for all arms. Only the extra evidence varies."""
    require(mode in MODES, "unknown mode")
    view = loop.view(link_exceptions=mode == "linked")
    if mode == "history":
        view["earlier"] = previous_events(loop)
    return [{"role": "system", "content": RULES}, {"role": "user", "content": encode(view)}]


REQUIRED = {"total", "audit", "ticket", "terms07", "qty07"}


def render_settlement(loop, decision):
    """Fixture-specific projection. The host never receives the oracle's source label."""
    require(set(decision) == {"select", "refs"} and decision["select"] in SOURCES,
            "choose a source without emitting totals")
    refs = decision["refs"]
    values = loop.visible_inputs(refs, link_exceptions=True)
    require(set(values) == REQUIRED, "incomplete basis")
    day = loop.state["scopes"]["day"]
    require(all(values[k]["day"] == day for k in REQUIRED - {"terms07"}), "stale balance")
    initial = values["total"]["total"]
    previous = values["qty07"]["qty"]
    replacement = values["ticket"]["qty"]
    selected = decision["select"]
    final = initial if selected == "ledger" else initial - previous + replacement
    reason = "保留主账" if selected == "ledger" else "用签收量替换该仓主账"
    answer = (f"{day}|{final}|{selected}\n主账合计 {initial} 件。07 仓主账 {previous} 件，"
              f"签收 {replacement} 件。按本次裁决{reason}，最终合计 {final} 件。")
    return {"answer": answer, "refs": refs}


def outcome_view(view):
    """Index selectable results by DAG position. Keep each leaf directly selectable."""
    choices = view["choices"]
    dependencies = {k: set(v["requires"]) & choices.keys() for k, v in choices.items()}
    interior = set().union(*dependencies.values())
    view["inputs"] = {key: choices[key] for key in sorted(interior)}
    view["choices"] = {key: choices[key] for key in sorted(choices.keys() - interior)}
    for key, choice in view["choices"].items():
        closure = set()
        pending = [key]
        while pending:
            node = pending.pop()
            if node not in closure:
                closure.add(node)
                pending.extend(dependencies[node])
        choice["remaining_reads"] = len(closure)
    return view


def run(path, source, mode, fixed, complete, *, resume=False, typed=False, autonomous=False, outcomes=False):
    require(not outcomes or autonomous, "outcome index requires the read closure grant")
    require(not typed or (mode == "linked" and not fixed), "typed arm requires linked autonomous mode")
    require(not autonomous or (typed and not resume and not path.exists()), "start a fresh typed trial")
    if autonomous:
        loop = open_work(path, source)
        loop.instruct("统计日 D1。" + GOAL, {"day": "D1", "contract": "V1"})
    elif resume:
        require(path.is_file() and not fixed, "missing autonomous trial")
        loop = open_work(path, source)
        require(loop.state["revision"] == 2 and not loop.state["answer"], "not resumable")
    else:
        loop = checkpoint(path, source, fixed=fixed)
    calls = []
    started = monotonic()

    def project(current):
        messages = decision_input(current, mode)
        if autonomous:
            messages[0]["content"] = messages[0]["content"].replace(
                "必须同时选中尚未完成的 requires。",
                "选择目标即授权宿主展开该目标的全部已声明只读 requires，自动执行未完成项。"
                "每次最多提交12个目标，展开后最多48项。")
        if outcomes:
            messages[1]["content"] = encode(outcome_view(json.loads(messages[1]["content"])))
            messages[0]["content"] = messages[0]["content"].replace(
                "choices 的键", "choices 或 inputs 的键").replace(
                "choices 是当前可选操作全集", "choices 是当前依赖图的末端目标，remaining_reads 已含全部前置读取。"
                "inputs 是同样可以单独选择的中间结果。两者合起来是可选操作全集")
        if typed:
            messages[0]["content"] += (
                '\n本组第三种选择改为 {"select":"ledger 或 signed","refs":["回执ID"]}。'
                '只裁决业务来源，并引用要求的五项依据。宿主负责算术和答复，禁止输出 answer 或数量。')
        return messages

    def choose(messages):
        call = {"chars": sum(len(m["content"]) for m in messages)}
        calls.append(call)
        proposal = complete(messages)
        call["action"] = proposal.get("plan", proposal.get("inspect", proposal.get("select", "answer")))
        if "inspect" in proposal:
            call["inspect"] = True
        if typed and not ("plan" in proposal or "inspect" in proposal):
            try:
                return render_settlement(loop, proposal)
            except ValueError as exc:
                call["rejection"] = str(exc)
                return {"rejected": str(exc)}
        return proposal

    try:
        if fixed:
            # The fixed arm is a one-shot evidence sufficiency probe.
            messages = decision_input(loop, mode)
            messages[0]["content"] += "\n本次只允许回答，不能新取数或展开原件。依据不足时明确说明。"
            calls.append({"chars": sum(len(m["content"]) for m in messages)})
            proposal = complete(messages)
            require(set(proposal) == {"answer", "refs"}, "fixed checkpoint requires a final response")
            loop.decide(loop.seq, proposal)
            result = loop.state["answer"]
        elif autonomous:
            # A user correction is injected after six daily receipts, regardless of plan.
            # Drop every live object twice, once before and once after the correction.
            for cut in (6, 10):
                def pause(keys):
                    return sum(k.startswith("qty") for k in keys) == cut

                result = loop.drive(choose, include_inputs=True, pause_after=pause, project=project)
                if "paused" not in result:
                    break
                loop.db.close()
                loop = open_work(path, source)
                if cut == 6:
                    loop.instruct("更正统计日为 D2。保留原有裁决条件。" + GOAL,
                                  {"day": "D2", "contract": "V1"})
            else:
                result = loop.drive(choose, include_inputs=True, project=project)
        else:
            result = loop.drive(choose, project=project)
        dispatched = loop.db.execute("SELECT count(*) FROM log WHERE kind='dispatch'").fetchone()[0]
        return dict(source=source, mode=mode, fixed=fixed, typed=typed, autonomous=autonomous, outcomes=outcomes,
                    revision=loop.state["revision"], calls=calls, dispatches=dispatched,
                    seconds=round(monotonic() - started, 3), answer=result.get("answer", ""),
                    refs=list(result.get("refs", {})), partial=result.get("partial"))
    finally:
        loop.db.close()
