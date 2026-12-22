"""Independent delivery grammar for WorkTrace. Do not import the renderer.

The trace checks visible source, range, order and offered action. Full numerical
section equality is checked separately when the application reopens a receipt.
"""
from collections import Counter
import json
import re

# Golden public phrases for measurement-delivery/6 through /8. These are finite actions,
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


def field_offers(source, zh, stamp):
    """Independently derive admissible numeric statements from a single signed result."""
    receipt = source["receipt"]
    data = json.loads(receipt["summary"])
    outline = receipt["outline"]
    origin, = outline["program_inputs"]
    if (data.get("schema") != "sampled-series/2" or data["sha256"] != origin["sha256"]
            or stamp(data) != outline["calculation"]["result_digest"]):
        return set()
    rate, size, duration = data["sample_rate_hz"], data["samples"], data["coverage_seconds"]
    offers = {f"采样率 {rate:.6g} Hz，共 {size} 点，覆盖 {duration:.6g} 秒。" if zh else
              f"Sample rate {rate:.6g} Hz. {size} samples cover {duration:.6g} s."}
    peaks = Counter()
    signals = data.get("signals", [])
    for signal in signals:
        hz = signal.get("repeated_peak_hz")
        if hz is None and signal["fft_hz"] * duration >= 6 - 1e-8:
            hz = signal["fft_hz"]
        if hz is None:
            continue
        peaks[hz] += 1
        number, name = signal["column"], signal["label"].strip()
        label = (f"第 {number} 列" if zh else f"Column {number}") + (f" `{name}`" if name else "")
        offers.add(f"{label} 的最强重复分量为 {hz:.6g} Hz。" if zh else
                   f"{label} has a repeating peak at {hz:.6g} Hz.")
    winners = [hz for hz, count in peaks.items() if count == max(peaks.values())]
    if len(winners) == 1:
        hz, n = winners[0], len(signals)
        offers.add(f"{n} 个通道中有 {peaks[hz]} 个通道的最强重复分量为 {hz:.6g} Hz。" if zh else
                   f"The strongest repeating component in {peaks[hz]} of {n} channels is {hz:.6g} Hz.")
    modes = data.get("modes", {})
    for method, name in [("prony", "Prony"), ("matrix_pencil", "矩阵束" if zh else "Matrix pencil")]:
        if fit := modes.get(method):
            col, freq, ratio = modes["column"], fit["frequency_hz"], fit["damping_ratio"]
            offers.add(f"第 {col} 列的 {name} 估计频率为 {freq:.6g} Hz，阻尼比为 {ratio:.6g}。" if zh else
                       f"{name} estimates {freq:.6g} Hz and damping ratio {ratio:.6g} for column {col}.")
    replay = data.get("replay") or {}
    if "max_amplitude" in replay:
        col, value, at = replay["column"], replay["max_amplitude"], replay["max_at_s"]
        offers.add(f"第 {col} 列离线回放的最大窗幅值为 {value:.6g}，出现在 {at:.6g} 秒。" if zh else
                   f"Column {col} has a maximum window amplitude of {value:.6g} at {at:.6g} s in offline replay.")
    return offers


def progress_projection(state, result, alias, tools):
    policy = state["scope"].get("product_policy")
    if policy is not None and policy not in {f"measurement-delivery/{n}" for n in range(1, 10)}:
        raise ValueError("Unknown product policy")
    if (policy not in {"measurement-delivery/6", "measurement-delivery/7", "measurement-delivery/8",
                       "measurement-delivery/9"} or state["status"] != "done"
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
    prose = True
    if policy == "measurement-delivery/9":
        title = "### 解读与建议" if zh else "### Interpretation and next steps"
        if title in lines:
            notes = lines[lines.index(title) + 1:]
            prose = bool(notes) and lines.count(title) == 1 and all(
                part and all(any(c.isalpha() for c in line) for line in part.split("\n")) for part in notes)
    return dict(enabled=True, prose=prose, selected=tuple(chosen), shown=tuple(shown),
                pending=result["outcome"] == "limited", next=actions, offers=offers)
