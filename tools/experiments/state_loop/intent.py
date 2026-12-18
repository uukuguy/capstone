"""Isolated semantic decisions. Only registered read-only ranking can run."""

from datetime import date
import re

from .engine import ids, require, text


POLICY = """只输出一个 JSON。区分否定、改口、咨询和要求执行。不得猜测对象、指标或日期。
1. 用户明确要求交流潮流下各类元件最大负载率和索引，提交
{"rank":{"network":"原文中的网络名","kinds":["line","trafo"]}}。line 线路，trafo 变压器。仅选最终要求的类别。
允许 case9、case14。空集会说明缺项。不能执行其他计算或写入。
2. 时序比率峰值分析只登记待核验需求，不调用来源。使用
{"ratio":{"area":"原文地域","day":"YYYY-MM-DD","terms":["分子各加项的逐字原文"],"base":"分母逐字原文","outputs":["peak","time","numerator","denominator"]}}。
仅选要求的峰值、峰时、峰时分子和峰时分母。保留口径限定词，数组中每个加项单列。
3. 信息不足返回 {"ask":"具体追问"}。明确超范围或仅咨询返回 {"hold":"原因"}。不生成数值。"""


def messages(instruction):
    return [{"role": "system", "content": POLICY}, {"role": "user", "content": text(instruction)}]


def resolve(instruction, choose, grants):
    proposal = choose(messages(instruction))
    return admit(instruction, proposal, grants)


def admit(instruction, proposal, grants):
    """Check structure and authority. Verbatim quotes cannot prove intent."""
    require(type(proposal) is dict and len(proposal) == 1, "expected one decision")
    action, body = next(iter(proposal.items()))
    if action in ("ask", "hold"):
        return action, text(body)
    require(type(body) is dict, "expected object")
    if action == "rank":
        require(set(body) == {"network", "kinds"}, "invalid ranking")
        network = body["network"]
        require(isinstance(network, str), "invalid network")
        if (network not in ("case9", "case14") or network not in grants
                or not re.search(r"(?<![A-Za-z0-9_])" + network + r"(?![A-Za-z0-9_])", instruction)):
            options = sorted({"case9", "case14"} & grants.keys())
            if not options:
                return "hold", "当前没有获准的电网。"
            return "ask", "无法确认获准的计算对象。请选择电网（" + "、".join(options) + "）。"
        kinds = ids(body["kinds"], {"line", "trafo"} & set(grants[network]))
        require(kinds, "no requested outputs")
        return action, (network, tuple(sorted(kinds)))
    require(action == "ratio" and set(body) == {"area", "day", "terms", "base", "outputs"},
            "invalid observation request")
    try:
        day = text(body["day"])
        require(date.fromisoformat(day).isoformat() == day, "invalid day")
    except ValueError:
        return "ask", "请指定分析日期（YYYY-MM-DD）。"
    terms = body["terms"]
    require(type(terms) is list and 1 <= len(terms) <= 8, "invalid terms")
    spans = [text(x) for x in [body["area"], *terms, body["base"]]]
    require(len(set(spans)) == len(spans) and all(x in instruction for x in spans), "unbound quote")
    require(ids(body["outputs"], {"peak", "time", "numerator", "denominator"}), "missing outputs")
    return "review", body
