"""Render one admitted sampled-series result. This module has no numerical runtime."""

from collections import Counter
import json
import re

from capability_agent.runtime.work_graph import digest, require
from capability_agent.runtime.work_runtime import delivery_limits

from .answer_presentation import UNCONFIRMED
from .native_materials import (DISCOVERY, DRAFT_POLICY, MEASUREMENTS, OPEN, RANGE, SERIES, STAGED_POLICIES,
                               _series_source, guidance_only, material_limits, staged_ranges, uncovered_previews)
from .reader_handoff import Product, handoff
from .reader_notation import unbound_number
from .reader_policy import DRAFT_ROUTES, MATERIAL_ROUTES, RECOVERY_HINTS, REVIEW_NUMBER


LEGACY_POLICY = "measurement-delivery/1"
PLAN_POLICY = "measurement-delivery/2"
TIMEOUT_POLICY = "measurement-delivery/3"
REFERENCE_POLICY = "measurement-delivery/4"
RESUME_POLICY = "measurement-delivery/5"
POLICY = "measurement-delivery/9"
FIELD_POLICIES = (POLICY, "measurement-delivery/8")
ASSESSMENT_POLICIES = (*FIELD_POLICIES, "measurement-delivery/7")
HANDOFF_POLICIES = (*ASSESSMENT_POLICIES, "measurement-delivery/6")
REPORT_POLICIES = (*HANDOFF_POLICIES, RESUME_POLICY, REFERENCE_POLICY)
TIMEOUT_POLICIES = (*REPORT_POLICIES, TIMEOUT_POLICY)
POLICIES = (*TIMEOUT_POLICIES, PLAN_POLICY, LEGACY_POLICY)
LEGACY_DRAFT = "file-draft/1"
NOTICE_ROUTES = frozenset({"coverage", "partialReport", "directory", "previous", "limited"})
EMPTY_INPUTS = digest({"schema": "work-inputs/1", "attached": []})
RECOVERY_POLICY = "work-recovery-notice/1"
REVIEW_NOTES = ("对照计算结果表复核这项判断的数值、通道和单位。",
                "Check the value, channel and unit against the measurement table.")


def measurement_assessment(item, sources, instruction, fields=None):
    """A model citation is not a field-level binding. Preserve the evidence and question links."""
    if item.get("kind") != "finding" or item.get("status") not in ("supported", "refuted", "limited"):
        return item
    text, refs = item.get("text"), item.get("refs", [])
    # Leave malformed proposals unchanged for the normal schema checks.
    if (not isinstance(text, str) or len(text) > 1024 or not isinstance(refs, list)
            or not all(isinstance(k, str) for k in refs)):
        return item
    roots = (sources.get(k, {}).get("source_node", k) for k in refs)
    measured = any(sources.get(root, {}).get("tool") in MEASUREMENTS for root in roots)
    bound = (len(refs) == 1 and not item.get("diagnostics") and item["status"] == "supported"
             and text in (fields or {}).get(refs[0], {}).values())
    if not REVIEW_NUMBER[measured, any(c.isdecimal() for c in text), bound, text in REVIEW_NOTES]:
        return item
    note = REVIEW_NOTES[0 if re.search(r"[\u3400-\u9fff]", instruction) else 1]
    return dict(item, status="limited", text=note)


def assessment_view(nodes, instruction, *, policy=POLICY):
    """Apply current visibility to legacy material without mutating its journal."""
    fields = measurement_fields(nodes, instruction) if policy in FIELD_POLICIES else {}
    return {k: measurement_assessment(row, nodes, instruction, fields) for k, row in nodes.items()}


def draft_route(state, text=None):
    """A preview can prepare a calculation but cannot supply its result.

    The route for a prospective quantity also describes the current menu.
    Prior judgments, navigation and the mere existence of a file are not
    observations of its values. No method is selected in this check.
    """
    scope = state["scope"]
    if "draft_policy" not in scope:
        return "review"
    require(scope["draft_policy"] in (*STAGED_POLICIES, "file-draft/2", LEGACY_DRAFT), "Unsupported file delivery policy")
    fragments = scope["draft_policy"] != LEGACY_DRAFT
    current = {k: row for k, row in state["nodes"].items()
               if row.get("revision") == state["revision"] and row.get("scope") == scope
               and row.get("kind") in {"read", "external"} and row["status"] != "invalidated"}
    opened = {k: row["receipt"]["outline"]["material"] for k, row in current.items()
              if row.get("tool") == OPEN and row["status"] == "ok"
              and row.get("receipt", {}).get("outline", {}).get("material")}
    staged = fragments and any(r.get("tool") == RANGE and r["status"] == "ok" for r in current.values())
    tracked = bool(opened or staged or "recheck_0" in scope or "replacement" in scope
                   or scope.get("work_inputs", EMPTY_INPUTS) != EMPTY_INPUTS)
    if not tracked:
        return "review"
    previews = set(uncovered_previews(state["nodes"]))

    def usable(key, row):
        if row["status"] != "ok" or row["tool"] in DISCOVERY or not row.get("receipt", {}).get("ref"):
            return False
        if row["tool"] == OPEN:
            return key in opened and key not in previews
        if row["tool"] == RANGE:
            # This receipt identifies staged bytes. It contains neither
            # the fragment's contents nor an analysis of those contents.
            return not fragments
        if row["tool"] == "bash":
            return bool(row["receipt"].get("outline", {}).get("program_inputs"))
        outline = row["receipt"].get("outline") or {}
        return row["tool"] in MEASUREMENTS or bool(outline.get("observation_ref"))

    evidence = any(usable(k, row) for k, row in current.items())
    prepared = (any(k in previews and item.get("clock") and item.get("variable") for k, item in opened.items())
                and SERIES in state["binding"].get("direct", ())
                and all(row["tool"] in DISCOVERY or row["tool"] == OPEN or fragments and row["tool"] == RANGE
                        for row in current.values()))
    independent = (scope["draft_policy"] == DRAFT_POLICY and not current and "recheck_0" in scope
                   and "replacement" not in scope and scope.get("work_inputs") == EMPTY_INPUTS
                   and scope.get("series_reference") == "{}")
    quantity = text is None or unbound_number(text, independent=independent)
    return DRAFT_ROUTES[tracked, evidence, prepared, quantity]


def check_draft(state, text):
    route = draft_route(state, text)
    require(route != "advance", "The current file preview is incomplete. Choose a processing operation or request clarification.")
    require(route != "bind", "No current data supports quantities. Select a result or give an independent qualitative answer.")


def check_projected_draft(state, text, *, final):
    """Only a host-owned replacement of the whole draft can bypass the number check."""
    if "draft_policy" not in state["scope"]:
        return
    route, _ = _material_route(state["nodes"])
    if route == "ordinary" or (not final and (route in {"previous", "limited"} or draft_route(state) == "advance")):
        check_draft(state, text)


def _fmt(value):
    return f"{value:.6g}"


def _channel(item, zh):
    label = item["label"].strip()
    ordinal = f'第 {item["column"]} 列' if zh else f'Column {item["column"]}'
    return f"{ordinal} `{label}`" if label else ordinal


def _peak(item, seconds):
    if "repeated_peak_hz" in item:
        return item["repeated_peak_hz"], item["repeated_amplitude"]
    if item["fft_hz"] * seconds >= 6 - 1e-8:
        return item["fft_hz"], item["amplitude"]
    return None, None


def _repeating(record):
    counts = Counter(hz for row in record["signals"]
                     if (hz := _peak(row, record["coverage_seconds"])[0]) is not None)
    common = counts.most_common(2)
    return common[0] if common and (len(common) == 1 or common[0][1] > common[1][1]) else None


def _field_texts(record, zh):
    """Render only named fields. The caller chooses the source, never a value, label or unit."""
    rows, seconds = record["signals"], record["coverage_seconds"]
    samples, rate = record["samples"], _fmt(record["sample_rate_hz"])
    fields = {"sampling": (f"采样率 {rate} Hz，共 {samples} 点，覆盖 {_fmt(seconds)} 秒。" if zh else
                           f"Sample rate {rate} Hz. {samples} samples cover {_fmt(seconds)} s.")}
    if common := _repeating(record):
        hz, count = common
        fields["repeating"] = (f"{len(rows)} 个通道中有 {count} 个通道的最强重复分量为 {_fmt(hz)} Hz。" if zh else
                               f"The strongest repeating component in {count} of {len(rows)} channels is {_fmt(hz)} Hz.")
    for row in rows:
        peak, _ = _peak(row, seconds)
        if peak is not None:
            label = _channel(row, zh)
            fields[f"signal.{row['column']}"] = (f"{label} 的最强重复分量为 {_fmt(peak)} Hz。" if zh else
                                                f"{label} has a repeating peak at {_fmt(peak)} Hz.")
    for method, label in (("prony", "Prony"), ("matrix_pencil", "矩阵束" if zh else "Matrix pencil")):
        if fit := record.get("modes", {}).get(method):
            hz, ratio = _fmt(fit["frequency_hz"]), _fmt(fit["damping_ratio"])
            column = rows[0]["column"]
            fields[method] = (f"第 {column} 列的 {label} 估计频率为 {hz} Hz，阻尼比为 {ratio}。" if zh else
                              f"{label} estimates {hz} Hz and damping ratio {ratio} for column {column}.")
    if trace := record.get("replay"):
        amplitude, at, column = _fmt(trace["max_amplitude"]), _fmt(trace["max_at_s"]), trace["column"]
        fields["replay"] = (f"第 {column} 列离线回放的最大窗幅值为 {amplitude}，出现在 {at} 秒。" if zh else
                            f"Column {column} has a maximum window amplitude of {amplitude} at {at} s in offline replay.")
    return fields


def measurement_fields(nodes, instruction):
    """Revalidate a receipt before offering fields or accepting its stored assessment."""
    zh = bool(re.search(r"[\u3400-\u9fff]", instruction))
    fields = {}
    for key, row in nodes.items():
        if (row.get("tool") not in MEASUREMENTS or row.get("status") != "ok"
                or row.get("kind") not in {"read", "external"}):
            continue
        record = json.loads(row["receipt"]["summary"])
        if record.get("schema") == "sampled-series/2":
            _series_source(row, nodes)
            fields[key] = _field_texts(record, zh)
    return fields


def _spectrum(record, zh):
    rows = record["signals"]
    seconds = record["coverage_seconds"]
    rate = record["sample_rate_hz"]
    lo, hi = record["band_hz"]
    band = f"{_fmt(lo)}–{_fmt(hi)} Hz"
    full = [lo, hi] == [0, rate / 2]
    peaks = [_peak(row, seconds) for row in rows]
    lines = []
    if common := _repeating(record):
        hz, best = common
        lines.append(
            f"在 {len(rows)} 个测量通道中，有 {best} 个通道的最强重复分量为 **{_fmt(hz)} Hz**，"
            f"对应周期约 {_fmt(1 / hz)} 秒。"
            if zh else
            f"The strongest repeating component in {best} of {len(rows)} channels is **{_fmt(hz)} Hz**. "
            f"Its period is about {_fmt(1 / hz)} s.")
    elif all(hz is None for hz, _ in peaks):
        lines.append("所选时窗未分辨出覆盖至少六个周期的分量。" if zh else
                     "No resolved component spans at least six cycles in this window.")
    lines.append(
        f"第 {record['start_row']}–{record['source_rows']} 行，共 {record['samples']} 点，"
        f"等间隔采样 {_fmt(rate)} Hz，覆盖 {_fmt(seconds)} 秒。分析频带为 {band}。"
        if zh else
        f"Data rows {record['start_row']}–{record['source_rows']} contain {record['samples']} uniform samples "
        f"at {_fmt(rate)} Hz over {_fmt(seconds)} s. The analysis band is {band}.")
    if record["auxiliary_time_columns"]:
        clocks = ", ".join(map(str, record["auxiliary_time_columns"]))
        lines.append(f"第 {clocks} 列与时间轴对应，已从测量通道中排除。" if zh else
                     f"Columns {clocks} represent time coordinates. They are excluded from the signals.")
    header = (["通道", "FFT 最大峰 (Hz)", "重复峰 (Hz)", "重复峰幅值", "Welch 峰 (Hz)"] if zh else
              ["Channel", "FFT maximum (Hz)", "Repeating peak (Hz)", "Peak amplitude", "Welch peak (Hz)"])
    if not full:
        header.append("带内能量占比" if zh else "Band energy share")
    table = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for item, (hz, amplitude) in zip(rows, peaks):
        values = [_channel(item, zh), _fmt(item["fft_hz"]), _fmt(hz) if hz else "—",
                  _fmt(amplitude) if amplitude else "—", _fmt(item["welch_hz"]) if "welch_hz" in item else "—"]
        if not full:
            values.append(f'{item["band_fraction"]:.2%}' if "band_fraction" in item else "—")
        table.append("| " + " | ".join(values) + " |")
    lines.append("\n".join(table))
    lines.append(
        f"重复峰只比较覆盖至少六个周期的频点。幅值沿用各列原单位。Welch 每段 {record['welch_samples']} 点。"
        "破折号表示当前分辨率下缺少结果。"
        if zh else
        f"Repeating peaks span at least six cycles. Amplitudes use each channel's units. "
        f"Welch uses {record['welch_samples']} samples per segment. A dash means no resolved result.")
    return lines


def _fits(record, zh, *, policy=POLICY):
    modes = record["modes"]
    label = _channel(record["signals"][0], zh)
    lines = [f"#### {label} 的离线估计" if zh else f"#### Offline estimates for {label}"]
    if "narrow_hz" in modes:
        band = "–".join(map(_fmt, modes["narrow_hz"]))
        values = " / ".join(map(_fmt, modes["narrow_rms"]))
        lines.append(f"围绕 {_fmt(modes['target_hz'])} Hz 做 {band} Hz 零相位带通滤波。"
                     f"前、中、后三段的均方根值依次为 {values}。" if zh else
                     f"Zero-phase filtering at {band} Hz around {_fmt(modes['target_hz'])} Hz gives RMS values "
                     f"of {values} for the first, middle and last thirds.")
    if "fit_samples" in modes:
        start, rate, n = modes["fit_start_s"], modes["fit_rate_hz"], modes["fit_samples"]
        lines.append(f"另用去均值信号做模态拟合。从窗口起点后 {_fmt(start)} 秒开始，"
                     f"取 {n} 点，拟合采样率为 {_fmt(rate)} Hz。" if zh else
                     f"The separate mode fit uses the mean-removed signal. It starts {_fmt(start)} s into the "
                     f"window and uses {n} samples at {_fmt(rate)} Hz.")
    fits = []
    for method, label in (("prony", "Prony"), ("matrix_pencil", "矩阵束" if zh else "Matrix pencil")):
        fit = modes.get(method)
        if fit is not None:
            hz, ratio = _fmt(fit["frequency_hz"]), _fmt(fit["damping_ratio"])
            fits.append(f"- {label} 估计频率为 {hz} Hz，阻尼比为 {ratio}。" if zh else
                        f"- {label} estimates {hz} Hz with damping ratio {ratio}.")
        else:
            fits.append(f"- {label} 未取得与目标匹配的有效估计。" if zh else
                        f"- {label} produced no matching estimate.")
    lines.append("\n".join(fits))
    left, right = modes.get("prony"), modes.get("matrix_pencil")
    if left and right and policy in REPORT_POLICIES:
        delta = _fmt(abs(left["frequency_hz"] - right["frequency_hz"]))
        a, b = left["damping_ratio"], right["damping_ratio"]
        points = _fmt(100 * abs(a - b))
        comparison = (f"同一拟合段内，两种方法的频率估计相差 {delta} Hz，阻尼比相差 {points} 个百分点。" if zh else
                      f"On the same segment the frequency estimates differ by {delta} Hz and the damping estimates "
                      f"differ by {points} percentage points.")
        if (a < 0 < b or b < 0 < a) and policy in HANDOFF_POLICIES:
            comparison += ("两项阻尼估计符号相反，需对照相邻时窗中的幅值变化判断增长或衰减。" if zh else
                           " The estimates have opposite signs. Compare amplitudes in adjacent windows to check the trend.")
        elif a < 0 < b or b < 0 < a:
            comparison += ("两项阻尼估计符号相反，无法据此确定振幅增长或衰减。" if zh else
                           " The estimates have opposite signs. They do not establish growth or decay.")
        lines.append(comparison)
    if policy in HANDOFF_POLICIES:
        lines.append("阻尼比受方法和时窗影响。请用其他时窗与通道复核，再结合运行记录判断振荡来源和风险等级。" if zh else
                     "Damping depends on the method and window. Check other windows, channels and operating records "
                     "before assigning a source or risk level.")
        return lines
    lines.append("阻尼比受方法和时窗影响。需用其他时窗与通道复核。单段数据无法确定振荡来源或风险等级。" if zh else
                 "Damping estimates depend on the method and window. Check other windows and channels. "
                 "This record alone cannot establish a source or a risk level.")
    return lines


def _monitoring_plan(record, zh):
    """Describe the checked window rule and separate proposed actions from observations."""
    trace = record["replay"]
    maximum = _fmt(trace["max_amplitude"])
    at = _fmt(trace["max_at_s"])
    lower, upper = map(_fmt, record["band_hz"])
    if zh:
        return [
            f"全部滑窗的幅值最大值为 **{maximum}**，出现在 {at} s。"
            f"回放逐窗跟踪 {lower}–{upper} Hz 内的最大非直流分量，各窗峰值可能对应不同频率。"
            "若只监测特定振荡，应限定频带，并核对相邻窗口的峰频是否连续。",
            "#### 实时接入与通知建议",
            "- **接入。** 接收通道标识、采样时间、测量值和质量标志。按采样时间对齐、去重。"
            "缺样或失步时单独报告数据质量，停止累计连续窗，恢复后重新积累完整窗口。\n"
            "- **首次越限。** 立即向值班台推送候选事件。附通道、起始时间、峰频、幅值、阈值和最近波形。"
            "候选阶段明确标注待确认。\n"
            "- **确认与跟踪。** 满足连续窗条件后用同一事件号升级通知，按订阅同步到移动端。"
            "逐窗更新峰频和幅值趋势，标记确认、峰值和解除时刻，避免每窗重复推送。\n"
            "- **人工复核。** 比对同时段其他通道和原始波形。幅值持续增长或影响范围扩大时，"
            "升级给值班负责人并附相应处置预案。满足解除条件后通知并保留事件片段。",
        ]
    return [
        f"The maximum window amplitude was **{maximum}** at {at} s. Each window selects the largest "
        f"non-DC component in {lower}–{upper} Hz. This can select different frequencies. To track one "
        "oscillation, set the target band and check frequency continuity between windows.",
        "#### Proposed live feed and notifications",
        "- **Input.** Collect the channel, timestamp, value and quality flag. Align times and remove duplicates. "
        "Report gaps or loss of time sync separately. Reset the counters and wait for a complete window.\n"
        "- **Candidate.** Notify the operator immediately. Mark the event as unconfirmed. Include the channel, "
        "start time, peak frequency, amplitude, threshold and recent waveform.\n"
        "- **Confirmation.** Update the same event and notify subscribers. Update frequency and amplitude trends "
        "each window. Mark confirmation, peak and clearance times. Avoid duplicate alerts.\n"
        "- **Review.** Compare other channels and the original waveform. If amplitude or scope keeps growing, "
        "notify the lead operator and attach the applicable procedure. Report clearance and save the event data.",
    ]


def _replay(record, zh, policy):
    trace = record.get("replay")
    if not trace:
        return ["当前参数未生成滑窗告警回放。" if zh else "No sliding-window replay is available for these parameters."]
    window, hop, count = _fmt(trace["window_s"]), _fmt(trace["hop_s"]), trace["windows"]
    reference = _fmt(trace["reference"])
    trigger, clear = _fmt(trace["confirm_above"]), _fmt(trace["clear_below"])
    lines = [
        f"#### 第 {trace['column']} 列的告警规则回放" if zh else f"#### Alert rule replay for column {trace['column']}",
        f"每 {hop} 秒用过去 {window} 秒的样本计算带内最大幅值，共 {count} 窗。"
        f"首窗参考值为 {reference}。超过 {trigger} 时立即标记候选，连续 {trace['confirm_windows']} 窗超过该值后确认。"
        f"连续 {trace['clear_windows']} 窗低于 {clear} 后解除。" if zh else
        f"Every {hop} s, the detector checks the maximum band amplitude over the preceding {window} s, "
        f"for {count} windows. The initial reference is {reference}. Above {trigger}, flag a candidate immediately. "
        f"Confirm after {trace['confirm_windows']} consecutive exceedances. Clear after {trace['clear_windows']} "
        f"consecutive windows below {clear}."
    ]
    events = []
    for name, label in (("first_candidate_s", "首次候选" if zh else "First candidate"),
                        ("first_confirmed_s", "首次确认" if zh else "First confirmation"),
                        ("first_clear_s", "首次解除" if zh else "First clearance")):
        value = trace[name]
        if value is not None:
            events.append(f"{label} {_fmt(value)} s")
    state = ({"baseline": "基线", "watch": "观察", "candidate": "候选", "confirmed": "确认"}[trace["final_state"]]
             if zh else trace["final_state"])
    if not events:
        events.append("未触发候选" if zh else "No candidate")
    events.append(f"末窗状态为{state}" if zh else f"Final state is {state}")
    lines.append(("时间从所选窗口起点算起。" + "，".join(events) + "。" if zh else
                  "Times are relative to the selected window. " + ". ".join(events) + "."))
    if policy != LEGACY_POLICY:
        lines.extend(_monitoring_plan(record, zh))
    lines.append("以上为离线示例，未接入实时流或发送通知。上线前需用正常工况和已知事件校准阈值与误报率。"
                 if zh else "This offline example has no live feed and sends no alerts. "
                 "Calibrate thresholds and test false alerts on normal operation and known events before deployment.")
    return lines


def render_series(record, zh, *, policy=POLICY):
    """Project only values checked by the sampled-series contract."""
    require(policy in POLICIES, "Unknown measurement delivery policy")
    return "\n\n".join([*_spectrum(record, zh), *_fits(record, zh, policy=policy), *_replay(record, zh, policy)])


def _calculation_history(proof, zh, policy):
    if "replacement" in proof:
        if policy in (*HANDOFF_POLICIES, RESUME_POLICY) and "via" in proof["replacement"]["origin"]:
            return ("已恢复上次未完成的文件切换。沿用前次选定的分析范围，本轮对上次换入的附件重新计算。" if zh else
                    "This run resumed the pending file change. It used the previous analysis bounds "
                    "and calculated new results for the previously selected file.")
        return ("沿用前次选定的分析范围。以下结果均来自本轮新附件的重新计算。" if zh else
                "This run applied the previous analysis bounds to the new file and calculated new results.")
    if "revalidation" in proof:
        if "reference" in proof:
            return ("已核对文件版本、计算方法和参数，按引用取回此前的结果。本轮没有重新读取原文件或重新计算。" if zh else
                    "This run verified the file version, method and parameters. It reused the result by reference "
                    "without reopening the original file or repeating the calculation.")
        return ("本轮重新核对了附件内容、版本和计算参数，复用了此前的计算结果。" if zh else
                "This run checked the file contents, version and parameters again and reused the verified result.")
    if "repetition" in proof:
        matches = proof["repetition"]["result_digest"] == proof["result_digest"]
        if zh:
            return "本轮对同一版本的附件按相同参数重新计算。" + (
                "计算结果与前次一致。" if matches else "计算结果与前次不同，需核对差异。")
        return "This run recomputed the same file version with the same parameters. " + (
            "The result matches the previous result." if matches else "The results differ. Check the discrepancy.")
    return ""


def _next_step(record, zh):
    """Offer a review of this observation. This is never an execution grant."""
    replay = record.get("replay")
    if not replay:
        return ("请补充连续采样记录或扩大分析时窗，再复核峰频并进行滑窗回放。" if zh else
                "Provide a continuous recording or extend the window, then check the peaks and replay the rule.")
    if replay["first_confirmed_s"] is not None:
        return ("可接着对比首次确认前后的波形与各通道峰频，再用已知事件和正常记录校准阈值。" if zh else
                "Compare waveforms and channel peaks before and after the first confirmation. "
                "Calibrate the thresholds with known events and normal records.")
    if replay["first_candidate_s"] is not None:
        return ("可接着检查首次候选前后的连续窗口，对照已知事件复核确认条件。" if zh else
                "Inspect consecutive windows around the first candidate. Check the confirmation rule against known events.")
    return ("可接着用已知事件的记录回放同一规则，对照正常记录检查漏报和误报。" if zh else
            "Replay the same rule on known events and normal records. Check for missed events and false alerts.")


def _basis(source, zh):
    version, fingerprint = source["version"], source["sha256"]
    require(type(version) is int and version > 0 and re.fullmatch(r"[a-f0-9]{64}", fingerprint),
            "Invalid measurement source identity")
    return (f"依据为附件第 {version} 版，内容指纹为 `{fingerprint[:12]}`。" if zh else
            f"File version {version}. Content fingerprint `{fingerprint[:12]}`.")


def _assemblies(nodes, refs, zh, *, policy=POLICY, published=None):
    """Preserve reference coverage alongside explicitly selected comparisons.

    Rebuild this selection during receipt recovery. Observations carried as
    history and invalidated receipts cannot become calculation products.
    """
    rows = sorted(((key, row) for key, row in nodes.items()
                   if row.get("tool") in MEASUREMENTS and row["status"] == "ok"
                   and row["kind"] in {"read", "external"}), key=lambda pair: (pair[1]["observed_at"], pair[0]))
    latest = {}
    selected = {}
    for key, row in rows:
        source = _series_source(row, nodes)
        summary = json.loads(row["receipt"]["summary"])
        require(summary["schema"] == "sampled-series/2", "Unbound measurements cannot be promoted")
        role = row["receipt"]["outline"]["calculation"].get("role")
        if key in refs or row.get("host_required") or role in {"reference", "replacement"}:
            selected[key] = summary
        latest[source] = (key, summary)
    if not selected:
        selected = dict(latest.values())
    products = []
    remaining = published["text"] if published is not None else ""
    separator = "\n\n#### 下一步\n\n" if zh else "\n\n#### Next step\n\n"
    for key, record in selected.items():
        title = "### 已核对的计算结果" if zh else "### Checked measurements"
        if nodes[key]["receipt"]["outline"]["calculation"].get("role") == "comparison":
            title = "### 补充比较" if zh else "### Additional comparison"
        if len(selected) > 1:
            title += f" · {record['sha256'][:10]} · {len(products) + 1}"
        proof = nodes[key]["receipt"]["outline"]["calculation"]
        history = _calculation_history(proof, zh, policy) if policy in REPORT_POLICIES else ""
        section = "\n\n".join(s for s in (title, history, render_series(record, zh, policy=policy)) if s)
        if policy in HANDOFF_POLICIES:
            receipt = nodes[key]["receipt"]
            source, = receipt["outline"]["program_inputs"]
            section += "\n\n" + _basis(source, zh)
            step = _next_step(record, zh)
            if published is not None:
                # Read back only a complete public section. A later model paragraph
                # cannot satisfy the receipt, section or next-step requirement.
                actual, marker, tail = remaining.partition(separator)
                proposed, _, remaining = tail.partition("\n\n")
                chosen = Product(key, receipt["ref"], section)
                shown = Product(key, published["references"].get(key, ""), actual)
                require(handoff([chosen], [shown], published["outcome"] == "limited",
                                [step], proposed if marker else None), "Invalid measurement handoff")
            section += separator + step
        products.append(section)
    return list(selected), "\n\n".join(products)


def _commentary(text, *, policy=POLICY):
    """Accept self-contained qualitative paragraphs, with no numeric assertions.

    Never edit numbers out of a sentence. An invalid paragraph cannot be
    used as evidence. Envelopes and broken multiline blocks have no salvage
    path in this narrower field.
    """
    if (text == UNCONFIRMED or len(text) > 16000 or any(c in text for c in "{}<>|") or "```" in text
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]", text)):
        return ""
    sections = []
    for paragraph in re.split(r"\n[ \t]*\n+", text.strip()):
        lines = paragraph.splitlines()
        if not lines:
            continue
        # An ordered list number gives position and carries no measurement.
        section = "\n".join(re.sub(r"^\s*\d+[.)、]\s+", "- ", line).strip() for line in lines)
        if (not section or re.search(r"\d|[=%％]|(?:agent_|CAPSTONE_INPUT_)\w+", section)
                or section.startswith(("#", "[", "~~~")) or section.endswith((":", "："))
                or section.count("**") % 2 or section.count("`") % 2):
            continue
        if policy == POLICY:
            # Removing unsupported paragraphs can strand headings and rules.
            # A divider is never a separate interpretation of a result.
            section = "\n".join(line for line in section.splitlines() if any(c.isalpha() for c in line))
            if not section:
                continue
        sections.append(section)
    return "\n\n".join(sections)


def _compose(panel, notes, zh, limited, *, policy=POLICY):
    items = [panel]
    if notes:
        items += ["### 解读与建议" if zh else "### Interpretation and next steps", notes]
    if limited and policy not in HANDOFF_POLICIES:
        items.append("已保留上面的计算结果。还有要求或说明未能核实，可在本会话继续补充。" if zh else
                     "The measurements above are saved. Some requirements or explanations remain unverified. "
                     "You can continue in this conversation.")
    return "\n\n".join(items)


def _material_route(nodes, *, timed_out=False):
    missing = uncovered_previews(nodes)
    route, ranges = staged_ranges(nodes)
    if ranges and not timed_out:
        return route, ranges
    computed = any(r.get("tool") in MEASUREMENTS and r["status"] == "ok" for r in nodes.values())
    failed = any(r.get("tool") in MEASUREMENTS and r["status"] in {"error", "gap", "unknown", "partial", "conflict"}
                 for r in nodes.values())
    return MATERIAL_ROUTES[timed_out, computed, bool(missing) or (failed and not computed), guidance_only(nodes)], missing


def _coverage_report(nodes, instruction, route, missing, *, policy=POLICY, published=None):
    """No draft text enters a material coverage notice, even after a limited verdict."""
    zh = bool(re.search(r"[\u3400-\u9fff]", instruction))
    keys, panel = [], ""
    if route in {"previous", "limited"}:
        note = ("本轮只取得了文件片段，尚未得到可核对的处理结果。" if zh else
                "Only file fragments were staged. No processing result was verified in this turn. ")
        if route == "previous":
            note += ("同一版本的文件已有计算结果，可在本会话上一次核对过的答复中查看。本轮没有重新计算。"
                     if zh else "See the previous checked answer in this conversation for the same file version. "
                     "This turn did not repeat the calculation.")
        else:
            note += ("已保存执行记录，可在本会话继续处理文件。" if zh else
                     "The record is saved. You can continue processing the file here.")
        return [], note
    if route == "directory":
        return [], ("本轮只查到了可用工具或会话记录，尚未取得可核对的数据结果。"
                    "已保存执行记录，可在本会话继续核对数据。" if zh else
                    "Only tool or conversation information was available. No data result was verified. "
                    "The execution record is saved. You can continue here.")
    if route == "partialReport":
        keys, panel = _assemblies(nodes, (), zh, policy=policy, published=published)
        require(keys, "Missing checked products")
    if missing:
        # Only report verified read counts. Never republish a preview as a raw answer.
        counts = [nodes[key]["receipt"]["outline"]["material"]["bytes"] for key in missing]
        require(all(type(v) is int and 0 <= v <= 4096 for v in counts), "Invalid preview size")
        if len(counts) == 1:
            note = (f"有一份附件只核对了开头的 {counts[0]} 字节。" if zh else
                    f"Only a preview of the first {counts[0]} bytes was checked for one file. ")
        else:
            note = (f"有 {len(counts)} 次文件读取只核对了开头的部分内容。" if zh else
                    f"Only a preview was checked for {len(counts)} file reads. ")
        note += ("这些预览不足以确认完整数据或指定范围的计算结果。" if zh else
                 "A preview cannot establish results for the full file or the requested range. ")
    else:
        note = "本轮未取得可核对的时序计算结果。" if zh else "The time series calculation has no verified result. "
    note += ("已保留执行记录，可在本会话继续核对数据范围并完成计算。" if zh else
             "The execution record is saved. You can continue here to check the range and complete the calculation.")
    return keys, "\n\n".join(part for part in (panel, note) if part)


def _extract_view_commentary(raw: str) -> str:
    stripped = raw.strip()
    if not stripped.startswith("{"):
        return raw
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return raw
    if not isinstance(parsed, dict) or parsed.get("schema") != "capstone-answer-view/1":
        return raw
    parts = []
    if isinstance(parsed.get("verdict"), str) and parsed["verdict"].strip():
        parts.append(parsed["verdict"].strip())
    if isinstance(parsed.get("findings"), list):
        parts.extend(str(item).strip() for item in parsed["findings"] if isinstance(item, str) and item.strip())
    return "\n\n".join(parts)


def bind_report(nodes, delivery, instruction):
    """Add exact product references before Work commits a delivery."""
    if delivery["outcome"] == "needs_input":
        return delivery
    route, missing = _material_route(nodes)
    if route in NOTICE_ROUTES:
        keys, body = _coverage_report(nodes, instruction, route, missing)
        gaps = material_limits(nodes, keys or delivery_limits(nodes))
        return dict(delivery, text=body, outcome="limited", refs=keys,
                    limits=list(dict.fromkeys([*delivery.get("limits", ()), *gaps])))
    if route == "ordinary":
        return delivery
    require(route == "measured", "Unsupported report route")
    zh = bool(re.search(r"[\u3400-\u9fff]", instruction))
    keys, panel = _assemblies(nodes, delivery["refs"], zh)
    require(keys, "Missing checked calculation")
    notes = _commentary(_extract_view_commentary(delivery["text"]))
    limited = delivery["outcome"] == "limited" or not notes
    return dict(delivery, text=_compose(panel, notes, zh, limited), outcome="limited" if limited else "complete",
                refs=list(dict.fromkeys([*delivery["refs"], *keys])))


def recovery_notice(state):
    """Describe an unused choice after a stop. Never displace work or grant a next action."""
    scope = state["scope"]
    if "recovery_policy" not in scope:
        return None
    require(scope["recovery_policy"] == RECOVERY_POLICY, "Unknown recovery notice policy")
    held = (state.get("repair") or {}).get("stage") == "held"
    passive = (bool(state.get("predecessor")) and len(state["instructions"]) == 1 and not state.get("interruption")
               and not state["unresolved"] and not state["prior_direct"] and not state.get("retired_direct")
               and all(r["kind"] == "decision" and r["status"] == "selected" and not r.get("targets")
                       and not r.get("refs") for r in state["nodes"].values()))
    saved = ("staged_source" in scope and "recheck_0" in scope and "recheck_1" not in scope
             and scope.get("work_inputs") == EMPTY_INPUTS)
    offered = "scope_choice" in scope and "replacement" in scope
    hint = RECOVERY_HINTS[held, passive, saved, offered]
    zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
    if hint == "pending":
        return ("换入的附件尚未计算，未套用旧文件的结果。已停止重复尝试并保存进度。"
                "可回复“继续”重新核对文件和分析范围，也可以直接指定新范围。" if zh else
                "The replacement file has not been analyzed. No result from the old file was used. "
                "Retries stopped and progress was saved. Reply “Continue” to recheck the file and scope, "
                "or specify a new range.")
    if hint == "previous":
        return ("本轮未重新读取文件或计算，已停止重复尝试并保存进度。"
                "本会话中仍有这份文件上次核对过的答复。可要求查看原结果或重新计算。" if zh else
                "No file was reopened or recalculated in this turn. Retries stopped and progress was saved. "
                "See the previous checked answer for this file in this conversation. "
                "You can ask to show the saved result or recalculate.")
    return None


def output_notice(state):
    """Report the failed stage. Do not copy a tool error, preview or draft into a reply."""
    nodes = state["nodes"]
    row = nodes[state["scope"]["output_read"]]
    require(row["status"] != "ok" and row["tool"] == SERIES, "Unexpected measurement failure")
    zh = bool(re.search(r"[\u3400-\u9fff]", state["instruction"]))
    if any(nodes[key]["status"] != "ok" for key in row["depends"]):
        return ("未能取得指定版本的文件，计算尚未开始。已保存执行记录。请检查该文件是否仍可用。" if zh else
                "The selected file version was unavailable. The calculation did not start. "
                "The record is saved. Check that the file is still available.")
    reason = (row.get("receipt") or {}).get("outline", {}).get("rejected")
    if reason == "source_version":
        return ("文件内容与所选版本不一致，已停止计算并保存记录。请重新选择文件版本。" if zh else
                "The file contents differ from the selected version. The calculation stopped. "
                "The record is saved. Select the file version again.")
    if reason == "window_too_long":
        return ("文件中的采样数据不足以覆盖指定时窗，未缩短时窗计算。已保存记录。请指定更短的时窗或补充数据。" if zh else
                "The samples do not cover the requested interval. No shorter interval was substituted. "
                "The record is saved. Select a shorter interval or provide more data.")
    if reason == "window_too_short":
        return ("所选时窗内的采样点太少，无法完成计算。已保存记录。请指定更长的时窗。" if zh else
                "The selected interval has too few samples. The record is saved. Select a longer interval.")
    return ("未能核实指定范围的时序计算结果。已保存执行记录。请检查文件的时间列、采样范围和所选参数。" if zh else
            "The selected calculation did not produce a verified result. The record is saved. "
            "Check the time column, sample range and selected parameters.")


def measurement_reply(nodes, instruction, *, policy=POLICY, selected=None, published=None):
    """Render a closed measurement or the precise product selected for display."""
    route, _ = _material_route(nodes)
    require(route == "measured" and not delivery_limits(nodes), "Incomplete measurement")
    keys, panel = _assemblies(nodes, (), bool(re.search(r"[\u3400-\u9fff]", instruction)),
                              policy=policy, published=published)
    if selected is None:
        require(len(keys) == 1 and nodes[keys[0]].get("host_required"), "Ambiguous measurement")
    else:
        require(keys == [selected] and len(nodes) == 1 and nodes[selected].get("report") is True,
                "Unexpected report target")
        proof = nodes[selected]["receipt"]["outline"]["calculation"]
        require(proof.get("role") == "result" and proof.get("reference", {}).get("operation") in ("recall", "refresh")
                or proof.get("role") == "replacement" and "replacement" in proof, "Unsupported result selection")
    return dict(text=panel, refs=keys, outcome="complete", limits=[])


def timeout_report(nodes, instruction, *, check_coverage=True, policy=POLICY, published=None):
    """Construct a partial report from immutable measurements alone."""
    route, missing = _material_route(nodes, timed_out=True)
    require(route == "timeout", "No independent delivery after timeout")
    zh = bool(re.search(r"[\u3400-\u9fff]", instruction))
    if missing and check_coverage:
        keys, panel = _coverage_report(nodes, instruction, "partialReport", missing, policy=policy, published=published)
    else:
        keys, panel = _assemblies(nodes, (), zh, policy=policy, published=published)
    require(keys, "No independent calculation to deliver")
    if policy in HANDOFF_POLICIES:
        notice = ("本轮解读超时。计算结果已保存，可在本会话继续解读。" if zh else
                  "Interpretation timed out. The results are saved. Continue the interpretation here.")
        return keys, panel + "\n\n" + notice
    notice = ("已保存计算结果。模型解读超时，以下只列出已核对的计算和离线说明。"
              "可在本会话继续解读这些结果。" if zh else
              "The calculations are saved. Interpretation timed out. Only checked measurements and offline notes "
              "follow. You can continue the interpretation in this conversation.")
    return keys, notice + "\n\n" + panel


def verify_report(nodes, result, instruction, *, policy=POLICY, timed_out=False, check_coverage=True, direct=False):
    """Check the panel, its owner refs and its separation from prose on replay."""
    require(policy in POLICIES, "Unknown measurement delivery policy")
    if policy in ASSESSMENT_POLICIES:
        require(assessment_view(nodes, instruction, policy=policy) == nodes, "Unbound measurement assessment")
    if direct or "reported_from" in result:
        require(not direct or "reported_from" not in result, "Ambiguous delivery")
        reply = measurement_reply(nodes, instruction, policy=policy, selected=result.get("reported_from"), published=result)
        require(not timed_out and result["text"] == reply["text"] and result["outcome"] == "complete"
                and result["references"] == {k: nodes[k]["receipt"]["ref"] for k in reply["refs"]},
                "Direct delivery differs from the checked measurement")
        return
    if timed_out:
        keys, expected = timeout_report(nodes, instruction, check_coverage=check_coverage, policy=policy, published=result)
        require(policy in TIMEOUT_POLICIES and result["outcome"] == "limited" and result["text"] == expected
                and result["references"] == {k: nodes[k]["receipt"]["ref"] for k in keys},
                "Timeout delivery differs from the checked products")
        return
    if result["outcome"] == "needs_input":
        return
    if check_coverage:
        route, missing = _material_route(nodes)
        if route in NOTICE_ROUTES:
            keys, expected = _coverage_report(nodes, instruction, route, missing, policy=policy, published=result)
            require(result["outcome"] == "limited" and result["text"] == expected
                    and result["references"] == {k: nodes[k]["receipt"]["ref"] for k in keys},
                    "Material coverage differs from the checked receipts")
            return
    zh = bool(re.search(r"[\u3400-\u9fff]", instruction))
    refs = result["references"]
    keys, panel = _assemblies(nodes, refs, zh, policy=policy, published=result)
    if not keys:
        return
    require(all(refs.get(key) == nodes[key]["receipt"]["ref"] for key in keys), "Missing measurement reference")
    text = result["text"]
    limited = result["outcome"] == "limited"
    marker = "\n\n### 解读与建议\n\n" if zh else "\n\n### Interpretation and next steps\n\n"
    notes = text.removeprefix(panel + marker)
    if limited:
        if text == _compose(panel, "", zh, True, policy=policy):
            return
        if policy not in HANDOFF_POLICIES:
            notes = notes.removesuffix(_compose("", "", zh, True, policy=policy))
    require(bool(notes) and notes == _commentary(notes, policy=policy)
            and text == _compose(panel, notes, zh, limited, policy=policy),
            "Measurement delivery differs from its sources")
