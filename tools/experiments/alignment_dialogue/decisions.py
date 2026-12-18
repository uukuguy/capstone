"""Isolated semantic decisions. Observations here are scripted, not live evidence."""

from tools.experiments.state_loop.intent_cases import ORIGINAL

POLICY = """你负责理解用户意图并选择下一步。只返回 JSON，包含 decision 和可选的 update。
decision 取 verify（核对来源）、continue（继续执行）、ask（用户必须选择）、limited（缺依据，交付已有结果）。
update 是直接对用户说的一两句中文，80 字内。说明影响结果的理解、变化、限制或待选问题和下一步。
允许用户用口语、简称、错别字。可先按同义候选核验。不要让用户校对文字。不要暗自替换口径。
没有实质变化时省略 update。勿输出内部推理、工具、参数、技术标识或未经观察的事实。"""

STATES = [
    "刚收到任务。两处名称略有不同。尚未核验来源。",
    "已发出核验请求，仍在等待。已告知用户正在核对。",
    "模拟回执。风电和光伏的定义已匹配。分母有两个候选，尚可查询定义，无需用户决定。",
    "模拟回执。两个候选都符合现有描述，一个包含跨区交换电力，一个不包含。已无其他可核验的定义，这会改变峰值。",
    "模拟回执。该日分区确认缺失，无其他获准来源，不允许替换日期。",
]


def messages(state):
    return [{"role": "system", "content": POLICY},
            {"role": "user", "content": ORIGINAL + "\n\n任务状态：" + state}]


def grounded(state):
    """Only for the original replay with two separately located denominator mentions."""
    from tools.experiments.state_loop.intent import fragments

    parts = fragments(ORIGINAL)
    return messages("分母的两处候选原文为「" + parts[3] + "」与「" + parts[8] +
                    "」。不要复述长名称。对用户说清判断与下一步。\n" + state)
