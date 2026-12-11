function quotedField(text: string, name: string): string | undefined {
  const match = text.match(new RegExp(`"${name}"\\s*:\\s*"((?:\\\\.|[^"\\\\])*)"`))
  if (!match) return undefined
  try { return JSON.parse(match[0].slice(match[0].indexOf(':') + 1)) } catch { return undefined }
}

/** Older receipts can end inside the first MCP text block. */
function truncatedMcpDiagnostic(text: string): unknown {
  const prefix = /^\{\s*"content"\s*:\s*\[\s*\{\s*"text"\s*:\s*"((?:\\(?:u[\da-fA-F]{4}|["\\/bfnrt])|[^"\\\u0000-\u001f])*)/u.exec(text)
  if (!prefix) return undefined
  const inner: string = JSON.parse('"' + prefix[1] + '"')
  const gap = /^\{\s*"status"\s*:\s*"(?:error|failed|denied)"\s*,\s*"data"\s*:\s*null\s*,\s*"gaps"\s*:\s*\[\s*\{([^{}]*)/u.exec(inner)
  if (!gap) return undefined
  const message = quotedField(gap[1], 'message')
  if (!message || /(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|authorization|password|secret)["']?\s*[:=]/i.test(message)) return undefined
  return { message, request_id: quotedField(inner, 'request_id') }
}

/** A tool receipt may be JSON followed by host guidance, or cut off mid-object. */
function leadingDiagnostic(text: string): unknown {
  const start = text.indexOf('{')
  if (start < 0) return undefined
  const slice = text.slice(start)
  try { return JSON.parse(slice) } catch { /* Trailing guidance or a cut receipt. */ }
  let depth = 0
  let inString = false
  let escape = false
  for (let index = 0; index < slice.length; index += 1) {
    const char = slice[index]
    if (inString) {
      if (escape) escape = false
      else if (char === '\\') escape = true
      else if (char === '"') inString = false
      continue
    }
    if (char === '"') inString = true
    else if (char === '{') depth += 1
    else if (char === '}' && depth > 0 && --depth === 0) {
      try { return JSON.parse(slice.slice(0, index + 1)) } catch { break }
    }
  }
  const mcp = truncatedMcpDiagnostic(slice)
  if (mcp) return mcp
  const message = quotedField(slice, 'message')
  const code = quotedField(slice, 'code')
  return message || code ? { ...(message ? { message } : {}), ...(code ? { code } : {}) } : undefined
}

/** Reader-facing recovery text for bounded service codes; never expose raw exceptions. */
function diagnosticSummary(text: string): string | undefined {
  if (!text.trim().startsWith('{')) return text
    .replace(/(^|；)executed=false(?=；|$)/g,'$1未执行（executed=false）')
    .replace(/(^|；)executed=true(?=；|$)/g,'$1已执行（executed=true）')
    .replace(/(^|；)rejected_value=/g,'$1拒绝值=')
    .replace(/(^|；)legal_values_source=/g,'$1合法值来源=')
    .replace(/(^|；)suggestion=/g,'$1纠正建议=')
  try {
    let value: unknown = leadingDiagnostic(text)
    if (value === undefined) throw new Error('unrecognized diagnostic')
    const locations: string[] = []
    for (let depth = 0; depth < 8; depth++) {
      if (typeof value === 'string') {
        if (value.trim().startsWith('{')) { value = JSON.parse(value); continue }
        return [...new Set([value.slice(0, 400), ...locations])].join('；').slice(0, 600)
      }
      if (!value || typeof value !== 'object' || Array.isArray(value)) break
      const record = value as Record<string, unknown>
      if (record.structuredContent && typeof record.structuredContent === 'object') {
        value = record.structuredContent
        continue
      }
      const gap = Array.isArray(record.gaps) ? record.gaps[0] : undefined
      const requestId = record.provenance && typeof record.provenance === 'object'
        ? (record.provenance as Record<string, unknown>).request_id : record.request_id
      if (typeof requestId === 'string') locations.push(`request_id=${requestId.slice(0, 100)}`)
      const detail = gap && typeof gap === 'object' ? gap : record.error && typeof record.error === 'object' ? record.error : {}
      const scope = detail.scope && typeof detail.scope === 'object' ? detail.scope : {}
      const index = scope.query_index
      if (Number.isInteger(index) && Array.isArray(record.data) && index >= 0 && index < record.data.length) {
        const child = record.data[index]?.result
        if (child && typeof child === 'object' && child.status === 'error' && (child.gaps?.length || child.error)) {
          value = child
          continue
        }
      }
      const path = detail.path ?? scope.path ?? record.path
      if (typeof path === 'string') locations.unshift(`path=${path.slice(0, 100)}`)
      const fields=[detail,scope,record]
      const execution=fields.find(item=>typeof item.executed==='boolean')?.executed
      if(execution!==undefined)locations.push(execution?'已执行（executed=true）':'未执行（executed=false）')
      const rejected=fields.find(item=>Object.hasOwn(item,'rejected_value'))?.rejected_value
      if(['string','number','boolean'].includes(typeof rejected)){
        const protectedValue=/(?:token|password|secret|authorization|api[_ -]?key)/i.test(String(path))
        locations.push(`拒绝值=${protectedValue?'[REDACTED]':String(rejected).slice(0,80)}`)
      }
      const source=fields.map(item=>item.legal_values_source??item.allowed_values_source).find(item=>typeof item==='string')
      if(typeof source==='string')locations.push(`合法值来源=${source.slice(0,120)}`)
      const suggestion=fields.map(item=>item.suggestion).find(item=>typeof item==='string')
      if(typeof suggestion==='string'&&!/(?:token|password|secret|authorization|api[_ -]?key)/i.test(String(path)))locations.push(`纠正建议=${suggestion.slice(0,120)}`)
      const content = Array.isArray(record.content) ? record.content.find(item => item && typeof item === 'object' && typeof item.text === 'string')?.text : undefined
      value = record.summary ?? record.message ?? record.detail ?? record.error ?? gap ?? content
    }
  } catch { /* The original diagnostic remains available in the process record. */ }
}

export function toolFailureReason(failure?: { code?: string; message?: string; summary?: string }): string | undefined {
  if (!failure) return undefined
  const summary = failure.summary && diagnosticSummary(failure.summary)
  if (summary) return summary
  const rawMessage = failure.message?.trim()
  const structuredMessage = rawMessage?.startsWith('{')
  const message = rawMessage && structuredMessage ? diagnosticSummary(rawMessage) : failure.message
  if (structuredMessage && message) return message
  if (failure?.message && /[\u3400-\u9fff]/.test(failure.message)) return failure.message
  const reasons: Record<string, string> = {
    result_field_unavailable: '查询字段不存在；此记录未保存具体字段。',
    analysis_prerequisite_missing: '缺少必要参数，未产生结果；此记录未保存缺失项。',
    invalid_arguments: '输入参数不符合工具契约。',
    result_not_rankable: '该结果没有可用于支路排名的数据。',
    result_integrity_failed: '保存结果与其引用的完整性校验未通过。',
    unknown_result: '该工作区中没有请求的结果。',
    powerflow_failed: '潮流求解未完成；已保存的其它结果保留。',
  }
  return reasons[failure.code || ''] || message || '工具调用失败，当前记录未提供具体原因。'
}

export function toolFailureCopy(code?: string): string {
  const messages: Record<string, string> = {
    result_not_rankable: '该结果不支持支路排名',
    result_integrity_failed: '结果完整性校验未通过',
    unknown_result: '此工作区中找不到该结果',
    invalid_arguments: '参数不符合工具契约',
    result_field_unavailable: '查询字段不存在',
    analysis_prerequisite_missing: '缺少必要计算条件',
    powerflow_failed: '潮流计算未完成',
    solver_failed: '求解器未完成计算',
  }
  return messages[code || ''] || '调用失败；原因见推演证据'
}

export function commandRejectionCopy(code?: string): string {
  const messages: Record<string, string> = {
    task_handoff_unavailable: '无法读取所选续作版本。请确认两个会话属于同一工作区，并从原会话重新复制引用。',
    session_skill_unavailable: '会话方法已不可用，本次指令未执行。请打开“会话技能”读取最新配置并重新选择，或在本轮技能中排除该方法后再发送。输入内容已保留。',
    session_skill_content_changed: '会话方法的内容已变化，本次指令未执行。请打开“会话技能”读取最新配置，移除后重新选择以确认新内容。输入内容已保留。',
    session_skill_reselect_required: '旧会话方法尚未确认内容版本，本次指令未执行。请在“会话技能”中移除后重新选择，或在本轮技能中排除后发送。输入内容已保留。',
    session_skill_content_unavailable: '当前无法核对方法的内容身份，本次指令未执行。请读取最新会话技能配置后重选。输入内容已保留。',
    session_skill_selection_conflict: '本轮同时选择并排除了同一方法，指令未执行。请保留一种选择后发送，输入内容已保留。',
    skill_exclusion_invalid: '会话方法配置已变化，本次指令未执行。请在本轮技能中清除排除项并重新选择，输入内容已保留。',
    revision_conflict: '任务已更新，本次请求未执行。输入内容已保留，请同步最新状态后重试。',
    task_state_revision_conflict: '任务结果版本已变化。请查看当前结果后重新提交验收决定。',
    stale_event_seq: '页面状态已变化，本次指令未发送。请等待同步完成后重试，输入内容已保留。',
    context_change_pending: '模型或能力正在切换，请等待完成后再发送。',
    worker_unavailable: '所选模型的服务尚未就绪，请稍后重试或选择其他模型。',
    diagram_limit: '所选模型超过完整拓扑显示容量，请选择目录中可用的模型。',
    diagram_invalid: '所选模型的拓扑数据未通过校验，请选择其他模型。',
    model_unavailable: '所选模型当前不可用，请在模型目录确认名称和可用状态。',
    model_not_open: '此模型已关闭，请从模型目录重新打开。',
    last_model_required: '会话至少保留一个电网模型。请先打开另一个模型。',
    model_revision_unavailable: '此历史模型版本暂时无法重新打开，历史消息和电网图仍可查看。',
    model_preparation_failed: '模型未能打开，当前模型保持不变。请稍后重试。',
    opened_model_limit: '已打开模型数量已达上限。请先关闭暂时不用的模型。',
    attempt_in_progress: '上一条指令仍在运行，请等待完成或先取消。',
    goal_control_required: '原目标仍在执行或复盘。您可以等它结束，或先暂停目标再发送新指令。输入内容已保留。',
    model_already_active: '此模型已经打开，可以直接继续分析。',
    attempt_active: '上一条指令仍在运行，请等待完成或先取消。',
    run_not_open: '本次会话已关闭，请创建新会话后继续。',
    idempotency_conflict: '本次提交与已有命令冲突，请重新同步后重试。',
  }
  return `${messages[code || ''] || '本次操作未提交。请查看当前会话状态后重试，输入内容已保留。'}${code ? `（诊断代码：${code}）` : ''}`
}

export function attemptFailureCopy(code?: string): string {
  const messages: Record<string, string> = {
    runtime_configuration_invalid: '服务的 AI 配置未就绪。请联系管理员检查配置，修复后再重试；已完成的历史回答仍保留。',
    capability_required: '本次回答缺少所需的权威系统校验，未能提交。请查看执行过程后重试本次指令。',
    solver_failed: '计算未能完成。请查看执行过程中的求解器信息，调整计算条件后重试。',
    harness_failed: '执行服务未能完成本次指令。请查看执行过程后重试。',
    answer_required: '本次执行没有生成可提交的回答，请重试本次指令。',
    attempt_lease_unavailable: '执行连接已失效，请重新同步后重试本次指令。',
  }
  return `${messages[code || ''] || '本次指令未完成。请查看执行过程后重试；已完成的历史回答仍保留。'}${code ? `（诊断代码：${code}）` : ''}`
}
