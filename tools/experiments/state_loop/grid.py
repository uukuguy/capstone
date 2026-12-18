"""Isolated grid experiment. Only registered gridctl reads are exposed to the planner."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from uuid import uuid4

from .continuity import outcome_view
from .engine import Loop, Read, encode, require


def grid_reads(root):
    from pandapower_domain.authority import PandapowerArtifactAuthority
    from pandapower_domain.execution import GridctlExecutor

    authority = PandapowerArtifactAuthority(root)
    executor = GridctlExecutor(
        executable=Path(__file__).resolve().parents[3] / "packages/grid-simulator/.venv/bin/gridctl",
        workspace=root,
    )

    def call(name, **params):
        response = executor.invoke(name, params)
        authority.admit(name, response, tuple(response.get("evidence_refs", [])))
        return response

    def network(scope, _):
        model = scope["model"]
        require(model in {"case9", "case14"}, "unregistered trial")
        data = call("context.open", model_id=model)
        require(data["model"] == model, "wrong model")
        return "ok", model, {k: data[k] for k in ("context_ref", "revision_ref")}

    def solve(_, inputs):
        context = inputs["network"]
        result = call("analysis.run", operation="powerflow.ac",
                      context_ref=context["context_ref"], options={})
        require(all(result[k] == v for k, v in context.items()), "changed context")
        require(result["status"] == "succeeded" and result["summary"]["converged"] is True
                and result["evidence_refs"], "unverified power flow")
        counts = {row["dataset"]: row["row_count"] for row in result["datasets"]
                  if row["dataset"] in {"result.res_line", "result.res_trafo"}}
        return "ok", "交流潮流收敛", dict(context, result_ref=result["result_ref"],
                                         evidence_refs=result["evidence_refs"], counts=counts)

    reads = {"network": Read("注册电网及修订", (), ("model",), network),
             "solve": Read("交流潮流", ("network",), (), solve)}

    def register(kind, label):
        coverage = kind + "_coverage"

        def check(_, inputs):
            result = inputs["solve"]
            count = result["counts"].get("result.res_" + kind)
            require(type(count) is int and count >= 0, "missing dataset metadata")
            return ("ok" if count else "gap", f"{label}结果 {count} 行",
                    {k: result[k] for k in ("result_ref", "revision_ref", "context_ref")})

        def rank(_, inputs):
            source = inputs[coverage]
            result = call("result.branches.rank", result_ref=source["result_ref"],
                          metric="loading_percent", direction="descending", limit=1, element_kind=kind)
            require(all(result[k] == v for k, v in source.items()), "rank source changed")
            require(len(result["branches"]) == 1 and result["metric_unit"] == "percent", "invalid ranking")
            row = result["branches"][0]
            require(row["element_kind"] == kind, "wrong element kind")
            return "ok", f"{label}最大负载率已核验", dict(source, row=row)

        reads[coverage] = Read(label + "结果覆盖", ("solve",), (), check)
        reads[kind] = Read(label + "最大负载率和元件索引", (coverage,), (), rank)

    register("line", "线路")
    register("trafo", "变压器")
    return reads


def evidence_view(loop, indexed):
    view = loop.view()
    roots = [k for k, r in view["evidence"].items() if r["status"] in ("ok", "gap")
             and ("summary" in r or k in ("line", "trafo"))]
    rows = loop.state["receipts"]
    for key in loop.support(roots, depth=3) | set(roots):
        view["evidence"][key]["summary"] = rows[key]["summary"]
    return outcome_view(view) if indexed else view


def deliver(loop, selection, required):
    """Bind the chosen delivery to this work's complete paths, including explicit gaps."""
    rows = loop.state["receipts"]
    require(isinstance(selection, list) and all(isinstance(k, str) for k in selection)
            and len(selection) == len(required) and set(selection) == set(required), "incomplete delivery")
    refs, parts = [], []
    for key in required:
        label = {"line": "线路", "trafo": "变压器"}[key]
        coverage = key + "_coverage"
        missing = rows.get(coverage, {}).get("status") == "gap"
        leaf = coverage if missing else key
        expected = {"network", "solve"} if missing else {"network", "solve", coverage}
        require(leaf in rows and loop.support([leaf], depth=3) == expected, "broken lineage")
        require(all(rows[k]["status"] == "ok" for k in expected), "unverified ancestors")
        if missing:
            parts.append(label + "结果集为空，无法排名。")
        else:
            require(rows[leaf]["status"] == "ok", "no verified rank")
            row = loop._original(rows[leaf])["row"]
            parts.append(f"{label}索引 {row['pandapower_index']}，最大负载率 {row['metric_value']:.4f}%。")
        refs.append(leaf)
    return {"answer": "".join(parts), "refs": ["network", "solve", *refs]}


POLICY = """你是电网静态分析实验的决策者。仅返回 JSON，不提供内部推理。
选择一段工作 {"plan":["目标ID"]}，从 choices 或 inputs 选择所需目标，宿主自动展开全部 requires。
只读操作同一个任务只做一次。结果集空时对应排名不可执行，保留其他分支。观察包含所有已执行动作。
交付时 {"deliver":["类型ID"]}，类型 ID 为 line 或 trafo，包含用户要求的所有类型，包括确认空结果的类型。
请勿自行填写数值。宿主按证据计算展示。"""


def scoped_reads(reads, required):
    """The fixture supplies accepted result types. No inference from user text."""
    selected = {}
    pending = list(required)
    while pending:
        key = pending.pop()
        if key not in selected:
            selected[key] = reads[key]
            pending.extend(reads[key].inputs)
    return {k: v for k, v in reads.items() if k in selected}


def complete(rows, required):
    return all(rows.get(k, {}).get("status") == "ok" or
               rows.get(k + "_coverage", {}).get("status") == "gap" for k in required)


def experiment(root, model, required, choose, *, indexed=True, auto_finish=True):
    from pandapower_domain.authority import ContentReferenceVerifier
    require(required and len(set(required)) == len(required) and set(required) <= {"line", "trafo"},
            "unsupported request")
    root.mkdir(parents=True, exist_ok=False)
    reads = scoped_reads(grid_reads(root), required)
    work = uuid4().hex

    def reopen():
        return Loop(root / "work.db", work, "grid-1", reads)

    loop = reopen()
    names = "、".join({"line": "线路", "trafo": "变压器"}[k] for k in required)
    loop.instruct(f"对 {model} 做交流潮流，分别给出{names}最大负载率和索引，缺项明确说明。",
                  {"model": model})
    choices = []
    jobs = {}
    resumed = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        def submit(ref, fn, scope, inputs):
            jobs[ref] = pool.submit(fn, scope, inputs)

        try:
            for _ in range(7):
                require(not loop.state["stopped"], "repeated invalid selection")
                view = evidence_view(loop, indexed)
                if auto_finish and complete(loop.state["receipts"], required):
                    pick = {"deliver": required}
                else:
                    view["requested_outputs"] = required
                    pick = choose([{"role": "system", "content": POLICY},
                                   {"role": "user", "content": encode(view)}])
                    choices.append(pick)
                if set(pick) == {"deliver"}:
                    selected = pick["deliver"]
                    if not (complete(loop.state["receipts"], required)
                            and isinstance(selected, list) and all(isinstance(x, str) for x in selected)
                            and sorted(selected) == sorted(required)):
                        loop._commit("rejected", {"error": "未完成或范围不匹配，检查 requested_outputs",
                                                  "rejected_plan": encode(pick)[:300]})
                        continue
                    result = deliver(loop, pick["deliver"], required)
                    solution = loop._original(loop.state["receipts"]["solve"])
                    diagnostics = ContentReferenceVerifier(root).audit_answer_references(
                        tuple(solution["evidence_refs"]), (solution["result_ref"],))
                    require(not diagnostics, "unverified result or evidence link")
                    loop.decide(loop.seq, result)
                    break
                require(set(pick) == {"plan"}, "unexpected model fields")
                try:
                    loop.decide(loop.seq, dict(pick, basis=[], issue=names, hypothesis="等待注册来源核验"),
                                include_inputs=True)
                except ValueError as exc:
                    if str(exc) == "stale writer":
                        raise
                    loop._commit("rejected", {"error": str(exc), "rejected_plan": encode(pick)[:300]})
                    continue
                while loop.step(submit=submit):
                    if jobs:
                        loop.db.close()
                        loop = reopen()
                        resumed.extend(loop.state["pending"])
                        loop.step(collect=lambda ref: jobs.pop(ref).result(timeout=75))
                require(not any(r["status"] in ("error", "unknown") for r in loop.state["receipts"].values()),
                        "read failed, inspect the saved journal")
            require(loop.state["answer"], "decision limit")
            record = dict(model=model, indexed=indexed, required=required, choices=choices,
                          resumed=resumed, auto_finish=auto_finish,
                          receipts={k: r["status"] for k, r in loop.state["receipts"].items()},
                          solution=solution, answer=loop.state["answer"])
            (root / "report.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
            return record
        finally:
            loop.db.close()
