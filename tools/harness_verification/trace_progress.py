"""Independent delivery grammar for WorkTrace. Do not import the renderer.

The trace checks visible source, range, order and offered action. Full numerical
section equality is checked separately when the application reopens a receipt.
"""
import json
import re

# Golden public phrases for measurement-delivery/6 and /7. These are finite actions,
# not a classifier for model text. Never transfer response text to TLC.
ACTIONS = (
    ("请补充连续采样记录或扩大分析时窗，再复核峰频并进行滑窗回放。",
     "Provide a continuous recording or extend the window, then check the peaks and replay the rule."),
    ("可接着用已知事件的记录回放同一规则，对照正常记录检查漏报和误报。",
     "Replay the same rule on known events and normal records. Check for missed events and false alerts."),
    ("可接着检查首次候选前后的连续窗口，对照已知事件复核确认条件。",
     "Inspect consecutive windows around the first candidate. Check the confirmation rule against known events."),
    ("可接着对比首次确认前后的波形与各通道峰频，再用已知事件和正常记录校准阈值。",
     "Compare waveforms and channel peaks before and after the first confirmation. "
     "Calibrate the thresholds with known events and normal records."),
)


def _offer(observation):
    replay = observation.get("replay")
    if not replay:
        return 0
    if replay["first_confirmed_s"] is not None:
        return 3
    return 2 if replay["first_candidate_s"] is not None else 1


def _selection(nodes, refs, tools):
    rows = sorted((row["observed_at"], key, row) for key, row in nodes.items()
                  if row.get("tool") in tools and row["status"] == "ok" and row["kind"] in {"read", "external"})
    selected, latest = [], {}
    for _, key, row in rows:
        receipt = row["receipt"]
        data = json.loads(receipt["summary"])
        source, = receipt["outline"]["program_inputs"]
        if data["schema"] != "sampled-series/2" or data["sha256"] != source["sha256"]:
            raise ValueError("Unbound handoff source")
        role = receipt["outline"]["calculation"].get("role")
        item = (key, receipt["ref"], data, source)
        latest[source["id"], source["version"], source["sha256"]] = item
        if key in refs or row.get("host_required") or role in {"reference", "replacement"}:
            selected.append(item)
    return selected or list(latest.values())


def progress_projection(state, result, alias, tools):
    policy = state["scope"].get("product_policy")
    if policy is not None and policy not in {f"measurement-delivery/{n}" for n in range(1, 8)}:
        raise ValueError("Unknown product policy")
    if (policy not in {"measurement-delivery/6", "measurement-delivery/7"} or state["status"] != "done"
            or not result or result["outcome"] == "needs_input"):
        return dict(enabled=False)
    refs = result["references"]
    selected = _selection(state["nodes"], refs, tools)
    if not selected:
        return dict(enabled=False)
    zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
    heading = "#### 下一步" if zh else "#### Next step"
    lines = result["text"].split("\n\n")
    titles = ("### 已核对的计算结果", "### 补充比较") if zh else ("### Checked measurements", "### Additional comparison")
    starts = [i for i, value in enumerate(lines) if value.startswith(titles)]
    chosen, shown = [], []
    offers, actions = set(), set()
    for i, (key, ref, data, source) in enumerate(selected, 1):
        version, prefix = source["version"], source["sha256"][:12]
        first, last, size = data["start_row"], data["source_rows"], data["samples"]
        basis = (f"依据为附件第 {version} 版，内容指纹为 `{prefix}`。" if zh else
                 f"File version {version}. Content fingerprint `{prefix}`.")
        coverage = (f"第 {first}–{last} 行，共 {size} 点，" if zh else
                    f"Data rows {first}–{last} contain {size} uniform samples ")
        signature = alias.fingerprint([basis, coverage])
        chosen.append((alias(key), alias.fingerprint(ref), signature))
        offers.add((i, _offer(data)))
        if i > len(starts):
            continue
        section = lines[starts[i - 1]:starts[i] if i < len(starts) else len(lines)]
        intact = section.count(basis) == 1 and sum(v.startswith(coverage) for v in section) == 1
        shown.append((alias(key), alias.fingerprint(refs.get(key)), signature if intact else 0))
        for index, value in enumerate(section):
            if value == heading:
                text = section[index + 1] if index + 1 < len(section) else ""
                code = next((k for k, pair in enumerate(ACTIONS) if pair[0 if zh else 1] == text), 4)
                actions.add((i, code))
    if len(starts) > len(selected) or lines.count(heading) != len(actions):
        actions.add((0, 4))
    return dict(enabled=True, selected=tuple(chosen), shown=tuple(shown),
                pending=result["outcome"] == "limited", next=actions, offers=offers)
