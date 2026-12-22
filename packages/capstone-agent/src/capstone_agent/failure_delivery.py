"""Reader summaries copied from admitted results, without new scientific claims."""

from collections.abc import Mapping, Sequence

from .result_projection import ResultProjection


NATIVE_FAILURE_SPECS: dict[str, tuple[str, str]] = {
    'native_execution_outcome_unknown': ('上次执行结果未知', '未自动重复任务，继续前请核对原操作状态。'),
    'native_launch_not_started': ('执行进程未能启动', '执行器已接纳任务但未启动进程，已保存本轮诊断。'),
    'native_result_retention_expired': ('上次执行结果已过保留期', '未自动重复任务，请核对现有来源和产物后继续。'),
    'native_process_cleanup_unconfirmed': ('本地执行进程状态待确认', '请先核对执行状态，避免重复执行。'),
    'native_product_delivery_incomplete': ('报告或文件尚未完成保存', '可基于已保存的数据、图表和草稿继续修复，无需重新取数。'),
    'native_session_skill_content_changed': ('本轮绑定的技能内容已变化', '请核对当前技能版本，或解除/更新固定绑定后再发起新指令。'),
    'native_session_skill_content_unavailable': ('无法读取本轮绑定的技能内容', '请检查技能安装状态和版本绑定后再发起新指令。'),
    'native_session_skill_unavailable': ('本轮绑定的技能当前不可用', '请检查技能状态或解除过期绑定后再发起新指令。'),
    'native_capacity_exceeded': ('本轮执行超出运行容量限制', '具体项目、实际用量和配置上限见失败详情。'),
    'native_transport_timeout': ('执行器连接超时', '未能正常收尾，请稍后重试。'),
    'native_transport_failed': ('执行器连接中断', '未能正常收尾，请稍后重试。'),
    'native_executor_http_rejected': ('执行器拒绝了系统请求', '已停止执行，请核对执行器状态后重试。'),
    'native_task_deadline': ('达到执行时间上限', '可拆小任务范围或调整执行时限后重试。'),
    'native_child_cancelled': ('执行器已取消本轮执行', '现有回执未提供取消原因，可重试本次指令。'),
    'native_execution_interrupted': ('本轮执行授权已失效', '请在本会话继续。系统会先核对已保存的结果，再处理剩余工作。'),
    'native_deadline_exceeded': ('执行等待超过时限', '请稍后重试或缩小本轮范围。'),
    'native_response_too_large': ('执行记录超过系统传输容量', '请缩小输出或查询范围后重试。'),
    'native_event_history_limit': ('执行事件数量达到系统上限', '请拆小任务后重试。'),
    'native_event_identity_changed': ('执行记录一致性校验未通过', '请重试本次指令。'),
    'native_research_response_invalid': ('研究记录格式校验未通过', '请重试本次指令。'),
    'native_research_source_invalid': ('研究资料来源校验未通过', '请核对输入来源后重试。'),
    'native_contract_rejected': ('执行结果系统校验未通过', '请查看执行过程后重试。'),
    'native_receipt_persistence_failed': ('执行记录保存失败', '请检查存储状态后重试。'),
    'native_artifact_persistence_failed': ('生成文件未能完整保存', '执行器已返回但交付未完成，请重试。'),
    'native_execution_error': ('系统执行异常', '未记录到更具体的原因，请查看执行过程或日志。'),
    'native_research_runtime_invalid': ('研究流程状态或配置校验未通过', '请核对配置后重试。'),
    'native_research_branch_invalid': ('研究子任务链路校验未通过', '系统已停止执行，需修复研究执行链路后继续。'),
    'native_research_checkpoint_failed': ('研究进度保存未获确认', '未将本轮标记为完成，请重试。'),
    'native_continuation_no_progress': ('后续动作无新进展，已停止续跑', '可补充明确指令或基于已有产物继续处理。'),
    'native_goal_blocked': ('任务存在未解决的阻塞条件', '缺少必要输入、权限或能力，具体缺口见执行过程。'),
    'native_runtime_dependency_missing': ('执行器缺少必需的运行组件', '请联系维护人员修复执行器环境后重试，无需修改任务指令或重新上传资料。'),
    'native_model_context_limit': ('{subject}上下文容量不足', '请精简上下文或切换更大上下文的模型后重试。'),
    'native_model_output_limit': ('{subject}单轮输出达到上限', '可能思考过程耗尽输出配额，可调大输出上限后重试。'),
    'native_model_empty_answer': ('{subject}未返回有效答复', '可在本会话继续补充或重试指令。'),
    'native_executor_process_ended': ('执行进程意外退出', '任务在收尾前中断，请检查执行器日志后重试。'),
    'native_executor_request_rejected': ('执行进程拒绝了任务请求', '请核对执行器状态后重试。'),
    'native_model_rate_limit': ('{subject}请求被限流', '请稍后重试或切换其他模型。'),
    'native_model_authentication': ('{subject}身份验证失败', '请检查模型服务的鉴权配置。'),
    'native_model_output_invalid': ('{subject}返回结果无法处理', '请重试或切换其他模型。'),
    'native_model_output_rejected': ('{subject}拒绝了本次回复', '请调整指令或切换其他模型后重试。'),
    'native_model_stream_aborted': ('{subject}主动中止了本次输出', '模型服务在生成结束前中止了响应流，自动重试后仍未恢复，请重试本次指令或检查模型服务日志。'),
    'native_model_turn_incomplete': ('{subject}回复未正常结束', '系统未取得更具体的错误原因，可重试本次指令。'),
    'native_model_request_timeout': ('{subject}单次请求超时', '请求已取消，可简化输入或重试。'),
    'native_model_read_timeout': ('{subject}响应超时', '请检查网络或模型服务连接后重试。'),
    'native_model_connection_failed': ('{subject}连接失败', '请检查网络或模型服务状态，或切换其他模型后重试。'),
}

NATIVE_FAILURE_REASONS = {
    code: headline.format(subject='模型服务')
    for code, (headline, _) in NATIVE_FAILURE_SPECS.items()
}


def _model_subject(model: object) -> str:
    if not isinstance(model, str):
        return '模型服务'
    clean = ''.join(
        ch for ch in ' '.join(model.split())
        if ord(ch) >= 32 and ch not in '*`[]<>'
    )[:80].strip()
    return f'{clean} 模型' if clean else '模型服务'


def format_failure_reply(
    *,
    code: str,
    stage: str,
    model: object = None,
    recovery_attempted: bool = False,
    transport_detail: str = '',
    retained_completed: bool = False,
    execution_unknown: bool = False,
    capacity_failure: Mapping[str, object] | None = None,
    timeout_seconds: float | None = None,
    has_partial_results: bool = False,
    retained_file_count: int = 0,
    failure_origin: Sequence[Mapping[str, object]] | None = None,
) -> str:
    """Build a scannable headline + single hint paragraph without duplicated boilerplate."""
    hints: list[str] = []
    if stage == 'routing':
        headline = '未能启动任务处理'
        hints.append('请求处理服务暂时不可用，尚未执行计算，请稍后重试。')
    elif capacity_failure is not None:
        headline = '本轮执行达到运行容量限制'
        hints.append('已保存的内容可在后续消息中继续使用。')
        detail = capacity_failure.get('capacity')
        if isinstance(detail, Mapping) and detail.get('dimension') == 'context_references':
            hints.append('结果与证据的数量限制不表示这些计算失败。')
    elif code == 'answer_reference_capacity_exceeded':
        headline = '结果与证据数量超出单次回答容量'
        hints.append('未能汇总全部结论，数量限制不表示计算失败。')
    elif stage == 'answer_check':
        headline = '正式回答未通过核验'
        hints.append('尚不能据此作出结论。')
    else:
        template, default_hint = NATIVE_FAILURE_SPECS.get(
            code,
            ('执行意外中断', '系统未记录具体原因，尚不能给出完整结论。'),
        )
        headline = template.format(subject=_model_subject(model))
        hints.append(default_hint)

    if code in {'native_executor_http_rejected', 'native_transport_timeout'} and transport_detail.strip():
        hints.append(transport_detail.strip())
    if retained_completed:
        hints.append('已取得原执行的完成回执，系统会继续核对交付。')
    elif execution_unknown:
        hints.append('原执行终态尚未确认，系统会继续核对。')
    if recovery_attempted:
        hints.append('已尝试纠正回答，但未能通过核验。')
    if code in {'native_task_deadline', 'native_deadline_exceeded'} and timeout_seconds is not None:
        hints.append(f'本轮生效执行时限为 {timeout_seconds:g} 秒。')

    if has_partial_results:
        hints.append('已核验的计算结果和证据已保留，整个任务尚未完成。')
    elif stage != 'routing':
        hints.append('已有工具记录、文件与执行过程仍保留。')

    if retained_file_count > 0:
        hints.append(f'本次指令有 {retained_file_count} 份独立文件已保存，可从制品入口查看和下载。')
    if failure_origin:
        origin = failure_origin[-1]
        loc = f"{origin.get('module', '')}.{origin.get('function', '')}:{origin.get('line', '')}".strip('.:')
        if loc:
            hints.append(f'故障定位：`{loc}`。')

    return f'**{headline}**\n\n{"".join(hints)}'


def native_transport_summary(value: object) -> str:
    """Render only registered transport fields, never a server response body."""
    if not isinstance(value, Mapping):
        return ''
    operations = {'task_admission', 'task_status', 'research_bootstrap', 'research_pending', 'research_acknowledge'}
    operations |= {'resource_status', 'resource_part', 'resource_complete'}
    if set(value) == {'operation', 'transport_phase'}:
        phases = {'ReadTimeout', 'WriteTimeout', 'ConnectTimeout', 'PoolTimeout', 'TimeoutError', 'task_deadline'}
        if (isinstance(value['operation'], str) and value['operation'] in operations
                and isinstance(value['transport_phase'], str) and value['transport_phase'] in phases):
            return f" 系统请求：{value['operation']}；等待阶段：{value['transport_phase']}。"
        return ''
    if set(value) != {'operation', 'http_status', 'protocol_code'}:
        return ''
    codes = {'invalid_task', 'task_not_found', 'research_owner_conflict', 'unauthorized',
             'executor_validation_unavailable',
             'executor_capacity', 'resource_not_found', 'research_transport_file_changed', 'unrecognized_response'}
    if (not isinstance(value['operation'], str) or not isinstance(value['protocol_code'], str)
            or value['operation'] not in operations or value['protocol_code'] not in codes
            or type(value['http_status']) is not int or not 400 <= value['http_status'] <= 599):
        return ''
    return (f" 系统请求：{value['operation']}；HTTP {value['http_status']}；原因：{value['protocol_code']}。")


def _text(value: object) -> str:
    return " ".join(str(value).split()).replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")


def retained_result_summary(projections: Sequence[ResultProjection]) -> str:
    if not projections:
        return ""
    lines = ["", "", "已核验的部分结果（各项对应其原计算场景）：", "",
             "| 结果 | 记录状态 | 已保存的数据 |", "| --- | --- | --- |"]
    length = sum(len(line) + 1 for line in lines)
    shown = 0
    statuses = {"completed": "已完成", "partial": "部分结果", "unavailable": "无法展示"}
    for index, projection in enumerate(projections, start=1):
        values = []
        for metric in projection.summary:
            value = ("未提供" if metric.value is None else "是" if metric.value is True
                     else "否" if metric.value is False
                     else format(metric.value, ".6g") if isinstance(metric.value, float)
                     else _text(metric.value))
            unit = "" if metric.unit is None else " " + _text(metric.unit)
            values.append(f"{_text(metric.label)}：{value}{unit}")
        if projection.tables:
            values.append("数据表：" + "、".join(_text(table.title) for table in projection.tables))
        details = "；".join(values) or "未提供摘要指标"
        line = f"| {index} · {_text(projection.model_id)} | {statuses[projection.status]} | {details} |"
        if length + len(line) > 12_000:
            break
        lines.append(line)
        length += len(line) + 1
        shown += 1
    if shown < len(projections):
        lines.extend(["", f"其余 {len(projections) - shown} 项请在计算结果中查看；全部记录仍保留。"])
    lines.extend(["", "以上是已保存的计算观察，不能替代尚未完成的检查或最终业务结论。"])
    return "\n".join(lines)


def recorded_failure_summary(events: Sequence[Mapping[str, object]]) -> str:
    messages: list[str] = []
    for event in events:
        failure = event.get("failure")
        if event.get("ok") is not False or not isinstance(failure, Mapping):
            continue
        message = failure.get("message")
        if isinstance(message, str) and message.strip() and message not in messages:
            messages.append(message)
    if not messages:
        return ""
    # These are already redacted public tool observations, never exception text.
    lines = ["", "", "执行中记录的失败（不等于后续重试仍失败）：", ""]
    lines.extend("- " + _text(message) for message in messages[-5:])
    if len(messages) > 5:
        lines.append("其余失败及后续处理请在执行过程中查看。")
    return "\n".join(lines)
