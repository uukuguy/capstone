"""Isolated semantic decisions. Only registered read-only ranking can run."""

from datetime import date
import re

from .engine import encode, ids, require, text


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


def mention_messages(instruction):
    policy = POLICY.replace('"base":"分母逐字原文"', '"base":["分母的所有不同原文表述"]')
    policy += "同一角色在计算定义和交付要求中的写法可能不同。逐字保留各写法，按首次出现排序，禁止自行合并近义表述。"
    return [{"role": "system", "content": policy}, {"role": "user", "content": text(instruction)}]


def review_mentions(instruction, proposal):
    require(type(proposal) is dict and set(proposal) == {"ratio"}
            and type(proposal["ratio"]) is dict, "expected ratio proposal")
    body = proposal["ratio"]
    mentions = body.get("base")
    require(type(mentions) is list and 1 <= len(mentions) <= 8, "invalid mentions")
    for mention in mentions:
        action, _ = admit(instruction, {"ratio": dict(body, base=mention)}, {})
        require(action == "review", "incomplete request")
    require(mentions == sorted(set(mentions), key=instruction.index), "duplicate or unordered mentions")
    return {"request": body, "requires_equivalence_check": len(mentions) > 1}


def role_messages(instruction):
    policy = POLICY.replace('"base":"分母逐字原文"',
                            '"base":"计算定义中的分母原文","at_peak":{"numerator":"峰时分子名称原文","denominator":"峰时分母名称原文"}')
    policy += "分别逐字引用定义处和交付处。两处允许相同，也允许不一致。不得替换交付处的原文。"
    return [{"role": "system", "content": policy}, {"role": "user", "content": text(instruction)}]


def review_roles(instruction, proposal):
    require(type(proposal) is dict and set(proposal) == {"ratio"}
            and type(proposal["ratio"]) is dict, "expected ratio proposal")
    body = proposal["ratio"].copy()
    at_peak = body.pop("at_peak", None)
    action, _ = admit(instruction, {"ratio": body}, {})
    require(action == "review" and type(at_peak) is dict, "incomplete request")
    require(set(at_peak) == set(body["outputs"]) & {"numerator", "denominator"}, "wrong delivery")
    require(all(text(v) in instruction for v in at_peak.values()), "unbound delivery")
    return {"request": proposal["ratio"],
            "different_wording": at_peak.get("denominator", body["base"]) != body["base"]}


def fragments(instruction):
    return [s for s in re.split(r"[，。、（）+；]", text(instruction)) if s.strip()]


def pointer_messages(instruction):
    policy = POLICY.replace('"base":"分母逐字原文"',
                            '"base":计算定义分母片段编号,"delivery":峰时分母片段编号或null')
    policy += "输入含原文和从0开始的片段表。两个编号均为整数。分别选择定义处和交付处的片段，不要求文字相同。"
    data = {"instruction": instruction, "fragments": dict(enumerate(fragments(instruction)))}
    return [{"role": "system", "content": policy}, {"role": "user", "content": encode(data)}]


def review_pointers(instruction, proposal):
    require(type(proposal) is dict and set(proposal) == {"ratio"}
            and type(proposal["ratio"]) is dict, "expected ratio proposal")
    parts = fragments(instruction)
    body = proposal["ratio"].copy()
    base = body.get("base")
    delivery = body.pop("delivery", None)
    require(type(base) is int and 0 <= base < len(parts), "invalid definition")
    body["base"] = parts[base]
    action, _ = admit(instruction, {"ratio": body}, {})
    require(action == "review", "incomplete request")
    if "denominator" not in body["outputs"]:
        require(delivery is None, "unexpected delivery")
        return body, None
    require(type(delivery) is int and 0 <= delivery < len(parts) and delivery != base,
            "need a separate delivery reference")
    return body, parts[delivery]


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
