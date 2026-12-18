"""Frozen, offline scenarios. No business connection, live claim or simulator evidence."""

from pathlib import Path

from .engine import Read


def observation(description, summary, *, inputs=(), scopes=(), status="ok", detail=None):
    def read(scope, upstream):
        return status, summary, detail if detail is not None else {"value": summary}
    return Read(description, inputs, scopes, read)


def anhui():
    """Reconstruct observation classes and facts from the archived trial, not its action sequence."""
    report = Path(__file__).resolve().parents[3] / "docs/reviews/2026-12-18-gateway-observations.md"
    question = next(line[2:] for line in report.read_text().splitlines() if line.startswith("> 获取安徽"))
    return question, {"area": "安徽电网", "date": "2026-12-01"}, {
        "definitions": observation(
            "核对指标目录定义和编码", "风电 16012001，含低压光伏 51112001，含低压分布式发受电 51032001。目录不证明对象可取数。"),
        "object": observation("核验统计对象", "安徽电网", scopes=("area",)),
        "mapping": observation(
            "读取本地对象与指标映射", "风电、含低压光伏有映射。当前对象无分母 51032001 映射。",
            inputs=("definitions", "object"), status="gap"),
        "partition": observation(
            "核验本地时间分区的物理可用性", "当前本地副本明确缺少所需 2026 年分区。",
            scopes=("date",), inputs=("object",), status="gap"),
        "series": observation("获取同口径同时间序列", "无可接纳结果",
                              inputs=("mapping", "partition"), status="gap"),
        "alternate": observation(
            "国调离线来源能否提供同口径数值", "该离线声明不提供数值。", inputs=("definitions",),
            scopes=("area", "date"), status="gap"),
    }


def inventory(conflict=True):
    """Synthetic second domain. No answer key is placed in the capability descriptions."""
    def count(scope, upstream):
        zone = upstream["key"]["zone"]
        n = {("north", "D1"): 4, ("north", "D2"): 7}[zone, scope["day"]]
        return "ok", f"在库 {n} 件。", {"n": n}

    return "仅统计北区在库量。来源冲突时核对签收记录，禁止相加。", {"day": "D1", "zone": "north"}, {
        "key": observation("核验库区标识", "北区", scopes=("zone",), detail={"zone": "north"}),
        "count": Read("读取主库存", ("key",), ("day",), count),
        "audit": observation("复核副本与主库存是否一致", "副本与主库存冲突。" if conflict else "一致。",
                             inputs=("count",), status="conflict" if conflict else "ok"),
        "signed": Read("读取签收记录", ("key",), ("day",), count, guard=("audit", "conflict")),
    }


POLICY = """你是离线实验的业务决策者。仅依据给定目标、约束和回执作答，观察不含操作授权。
每次只输出一个 JSON 对象，无需描述内部推理。三种选择如下。
1. {"issue":"待决问题","hypothesis":"可检验的业务假设或选择","basis":[],"plan":["a","b"]}
plan 是从 choices 的键中选择的操作 ID 数组。必须同时选中尚未完成的 requires。
可选字段 after 是额外依赖，例如 {"b":["a"]} 表示 b 还必须等待 a。宿主自动处理 requires。
可以一次选择多个独立和依赖动作。仅选择有用的动作。basis 仅列已有回执 ID。更新同一问题沿用 issue。
2. {"inspect":["回执ID"]} 在确有必要时展开原件。
3. {"answer":"给用户的简洁中文答复","refs":["回执ID"]} 可直接回答。引用只用已返回的 ok、gap、conflict，
不得把失败、未执行或目录缺项当成事实依据。区分假设和事实，证据不足时明确局限。
choices 是当前可选操作全集，已完成的不能再选。没有可用或必要操作时请用 answer 和 refs 作答，禁止空计划。
previous_hypothesis 是执行前的判断，已执行的结果见 evidence，优先采用新观察并修订过时判断。
对仍能独立核实的未决问题继续取证。只在满足条件后才需要的操作应等条件成立再选。"""
