"""Compare loop policies on identical offline sources. The caller supplies the model."""

from time import monotonic

from .cases import POLICY
from .engine import Loop, encode, require


def trial(path, case, arm, complete):
    """A serial, B graph with history, C graph with state, D state with read closure."""
    require(arm in ("A", "B", "C", "D") and not path.exists(), "use a fresh trial")
    goal, scopes, reads = case()
    engine = Loop(path, "trial", "fixtures-1", reads)
    engine.instruct(goal, scopes)
    policy = POLICY
    if arm == "A":
        policy = policy.replace("可以一次选择多个独立和依赖动作。", "每次只能选一个已具备所有输入的动作。")
        policy = policy.replace('["a","b"]', '"a"').replace("操作 ID 数组", "单个操作 ID 字符串")
    if arm == "D":
        policy = policy.replace("必须同时选中尚未完成的 requires。",
                                "直接选择需要的目标。选择即包含其公开 requires 的全部只读依赖，宿主会自动补齐并推进。")
    history = []
    issued = set()
    calls = []

    def project(current):
        view = current.view()
        if arm == "A":
            view["choices"] = {k: v for k, v in view["choices"].items()
                               if set(v["requires"]) <= issued}
        if arm in ("C", "D"):
            messages = [{"role": "user", "content": encode(view)}]
        else:
            if history:
                view.pop("goal")
                view.pop("scopes")
                view.pop("questions")
                view["evidence"] = {k: v for k, v in view["evidence"].items()
                                    if k not in issued or "detail" in v}
            issued.update(view["evidence"])
            history.append({"role": "user", "content": encode(view)})
            messages = history
        prompt = [{"role": "system", "content": policy}, *messages]
        calls.append(dict(wake=view["reason"], chars=sum(len(m["content"]) for m in prompt)))
        return prompt

    def choose(prompt):
        choice = complete(prompt)
        if arm in ("A", "B"):
            history.append({"role": "assistant", "content": encode(choice)})
        if arm == "A" and "plan" in choice:
            choice = dict(choice, plan=[choice["plan"]])
        return choice

    start = monotonic()
    try:
        answer = engine.drive(choose, include_inputs=arm == "D", project=project)
        return dict(arm=arm, elapsed=round(monotonic() - start, 3), decisions=calls,
                    reads=[r["id"] for r in engine.state["receipts"].values() if r["status"] != "blocked"],
                    answer=answer.get("answer"), refs=list(answer.get("refs", {})))
    finally:
        engine.db.close()
