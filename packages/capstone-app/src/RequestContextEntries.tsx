import { useEffect, useEffectEvent, useMemo, useRef, useState } from 'react'
import { ChevronRight, GitCompareArrows, Search } from 'lucide-react'
import RequestContextBody from './RequestContextBody'
import { contextCategories, type Category } from './instructionContext'
import { ThreadTransportError } from './threadHttpTransport'

export type ReadRequestContext = (attempt: string, ref: string, index?: number, signal?: AbortSignal) => Promise<unknown>
export type CompareCandidate = { attempt: string; ref: string; label: string }

const originLabels = { file: '文件', skill: '技能', compaction: '压缩摘要', history: '会话历史', handoff: '任务交接', observation: '依赖观察', runtime: '运行环境' } as const
type Origin = { kind: keyof typeof originLabels; id: string; revision: string; delivery: string; offset?: number; length?: number }
type Entry = {
  messageIndex?: number
  preview?: string
  origin?: Origin
  digest?: string
  index: number
  carrier: Category
  role: string
  name?: string
  source_id?: string
  truncated?: boolean
  redacted?: boolean
  estimated_tokens?: number
  projected_bytes?: number
}
type Snapshot = { entries: Entry[]; total_entries: number; modelId?: string }
const roles: Record<string, string> = {
  system: '系统提示',
  definition: '工具定义',
  user: '用户消息',
  assistant: '模型消息',
  toolCall: '工具调用参数',
  toolResult: '工具返回',
  unsupported: '结构或媒体块',
  other: '其他消息',
}

function asObject(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
}

function snapshotIndex(value: unknown): Snapshot {
  const raw = asObject(value)
  if (raw.schema !== 'capstone-model-context-snapshot/1' || !Array.isArray(raw.entries) || !Number.isSafeInteger(raw.total_entries))
    throw new Error('请求正文索引无效')
  const entries: Entry[] = raw.entries.map(item => {
    const row = asObject(item)
    const origin = asObject(row.origin)
    if (typeof row.carrier !== 'string' || !Object.hasOwn(contextCategories, row.carrier) || typeof row.index !== 'number' || typeof row.role !== 'string')
      throw new Error('请求正文条目无效')
    const source: Origin | undefined = (typeof origin.kind === 'string' && Object.hasOwn(originLabels, origin.kind))
      && typeof origin.id === 'string'
      && typeof origin.revision === 'string'
      && typeof origin.delivery === 'string'
      ? {
          kind: origin.kind as Origin['kind'],
          id: origin.id,
          revision: origin.revision,
          delivery: origin.delivery,
          offset: typeof origin.offset === 'number' ? origin.offset : undefined,
          length: typeof origin.length === 'number' ? origin.length : undefined,
        }
      : undefined
    return {
      origin: source,
      messageIndex: typeof row.message_index === 'number' ? row.message_index : undefined,
      preview: typeof row.preview === 'string' ? row.preview : undefined,
      index: row.index,
      carrier: row.carrier as Category,
      role: row.role,
      name: typeof row.name === 'string' ? row.name : undefined,
      digest: typeof row.digest === 'string' && /^[a-f0-9]{64}$/.test(row.digest) ? row.digest : undefined,
      source_id: typeof row.source_id === 'string' ? row.source_id : undefined,
      truncated: row.truncated === true,
      redacted: row.redacted === true,
      estimated_tokens: typeof row.estimated_tokens === 'number' && Number.isFinite(row.estimated_tokens) ? row.estimated_tokens : undefined,
      projected_bytes: typeof row.projected_bytes === 'number' && Number.isFinite(row.projected_bytes) ? row.projected_bytes : undefined,
    }
  })
  return { entries, total_entries: Number(raw.total_entries), modelId: typeof raw.model_id === 'string' ? raw.model_id : undefined }
}

function entryTokens(entry: Entry): { value: number; byBytes: boolean } | undefined {
  if (entry.estimated_tokens !== undefined) return { value: entry.estimated_tokens, byBytes: false }
  if (entry.projected_bytes !== undefined) {
    return { value: entry.projected_bytes > 0 ? Math.max(1, Math.round(entry.projected_bytes / 4)) : 0, byBytes: true }
  }
  return undefined
}

function entryTitle(entry: Entry) {
  const label = roles[entry.role] ?? contextCategories[entry.carrier]
  return entry.name ? `${label} · ${entry.name}` : label
}

function rowTitle(entry: Entry) {
  return entry.origin ? originLabels[entry.origin.kind] : entry.name ?? entryTitle(entry)
}

type Difference = { kind: 'added' | 'removed' | 'changed'; before?: Entry; after?: Entry }
const differenceLabels = { added: '新增', removed: '移除', changed: '改写' } as const

function readBody(result: unknown, index: number) {
  const entry = asObject(asObject(result).entry)
  if (entry.index !== index || typeof entry.text !== 'string') throw new Error('请求正文无效')
  return entry.text
}

function entryKey(entry: Entry, snapshot: string) {
  return JSON.stringify([
    entry.index,
    entry.digest ?? snapshot,
    entry.carrier,
    entry.role,
    entry.messageIndex,
    entry.name,
    entry.source_id,
    entry.origin,
    entry.truncated,
    entry.redacted,
  ])
}

function compareEntries(before: Entry[], after: Entry[]) {
  const remaining = [...before]
  const added: Entry[] = []
  const changed: Difference[] = []
  for (const entry of after) {
    const match = remaining.findIndex(other => entry.digest !== undefined && entry.digest === other.digest
      && entry.carrier === other.carrier && entry.role === other.role && entry.name === other.name)
    if (match >= 0) remaining.splice(match, 1)
    else added.push(entry)
  }
  for (let i = added.length - 1; i >= 0; i--) {
    const entry = added[i]
    const match = remaining.findIndex(other => other.carrier === entry.carrier && other.role === entry.role && (
      entry.source_id !== undefined && entry.source_id === other.source_id
      || entry.role === 'definition' && entry.name !== undefined && entry.name === other.name
      || entry.role === 'system' && before.filter(row => row.role === 'system').length === 1 && after.filter(row => row.role === 'system').length === 1
    ))
    if (match >= 0) {
      const [prior] = remaining.splice(match, 1)
      added.splice(i, 1)
      changed.unshift({ kind: 'changed', before: prior, after: entry })
    }
  }
  return {
    added: added.map((after): Difference => ({ kind: 'added', after })),
    removed: remaining.map((before): Difference => ({ kind: 'removed', before })),
    changed,
  }
}

function HighlightedDiffLines({ text, otherLines }: { text: string; otherLines: ReadonlySet<string> }) {
  const lines = text.split('\n')
  return (
    <pre className="context-diff-lines">
      {lines.map((line, i) => {
        const suffix = i < lines.length - 1 ? '\n' : ''
        return otherLines.has(line)
          ? <span key={i}>{line}{suffix}</span>
          : <mark key={i} className="context-diff-mark">{line}{suffix}</mark>
      })}
    </pre>
  )
}

function DifferenceBody({
  label,
  attempt,
  refId,
  entry,
  read,
  otherText,
  onBodyReady,
}: {
  label: string
  attempt: string
  refId: string
  entry: Entry
  read: ReadRequestContext
  otherText?: string
  onBodyReady?: (text: string) => void
}) {
  const [body, setBody] = useState<string>()
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    void read(attempt, refId, entry.index, controller.signal).then(value => {
      if (controller.signal.aborted) return
      const loadedText = readBody(value, entry.index)
      setBody(loadedText)
      onBodyReady?.(loadedText)
    }).catch(() => {
      if (!controller.signal.aborted) setError(true)
    })
    return () => controller.abort()
  }, [attempt, refId, entry.index, read])

  const otherSet = useMemo(() => (otherText !== undefined ? new Set(otherText.split('\n')) : undefined), [otherText])

  return (
    <div className="context-diff-version">
      <div className="context-diff-version-label">{label} · 第 {entry.index} 项</div>
      {entry.truncated && <small>正文已截断</small>}
      {entry.redacted && <small>正文包含遮蔽内容</small>}
      {body !== undefined ? (
        otherSet ? <HighlightedDiffLines text={body} otherLines={otherSet} /> : <RequestContextBody text={body} />
      ) : (
        <p role="status">{error ? '正文暂时无法读取。' : '正在读取正文…'}</p>
      )}
    </div>
  )
}

function DifferenceRow({
  difference,
  beforeAttempt,
  afterAttempt,
  previous,
  snapshot,
  read,
}: {
  difference: Difference
  beforeAttempt: string
  afterAttempt: string
  previous: string
  snapshot: string
  read: ReadRequestContext
}) {
  const [open, setOpen] = useState(false)
  const [beforeText, setBeforeText] = useState<string>()
  const [afterText, setAfterText] = useState<string>()
  const entry = difference.after ?? difference.before
  if (!entry) return null
  const title = entry.origin ? rowTitle(entry) : entryTitle(entry)
  return (
    <li>
      <details className="capstone-call-tool context-entry" open={open}>
        <summary
          className="context-entry-open"
          role="button"
          aria-label={`${differenceLabels[difference.kind]} · ${title}`}
          aria-expanded={open}
          onClick={event => {
            event.preventDefault()
            setOpen(!open)
          }}
        >
          <ChevronRight aria-hidden="true" />
          <small>{differenceLabels[difference.kind]} · </small>
          <strong className="context-entry-title">{title}</strong>
        </summary>
        {open && (
          <div className="capstone-call-tool-detail context-entry-body context-diff-bodies">
            {difference.before && (
              <DifferenceBody label="上一请求" attempt={beforeAttempt} refId={previous} entry={difference.before} read={read} otherText={afterText} onBodyReady={setBeforeText} />
            )}
            {difference.after && (
              <DifferenceBody label="本次请求" attempt={afterAttempt} refId={snapshot} entry={difference.after} read={read} otherText={beforeText} onBodyReady={setAfterText} />
            )}
          </div>
        )}
      </details>
    </li>
  )
}

type OpenEntryState = { status: 'loading' | 'ready' | 'error'; text?: string; error?: string; controller?: AbortController }

export default function RequestContextEntries({
  attempt,
  snapshot,
  previous,
  compareCandidates,
  category,
  read,
  onResetCategory,
  onIndexReady,
  onIndexUnavailable,
}: {
  attempt: string
  snapshot: string
  previous?: string
  compareCandidates?: readonly CompareCandidate[]
  category?: Category
  read: ReadRequestContext
  onResetCategory?: () => void
  onIndexReady?: () => void
  onIndexUnavailable?: () => void
}) {
  const [loaded, setLoaded] = useState<{ snapshot: string; document: Snapshot }>()
  const [openEntries, setOpenEntries] = useState<Map<string, OpenEntryState>>(() => new Map())
  const openRef = useRef(openEntries)
  openRef.current = openEntries
  const [indexStatus, setIndexStatus] = useState('')
  const [comparisonOpen, setComparisonOpen] = useState(false)
  const [comparisonStatus, setComparisonStatus] = useState('')
  const comparisonRequest = useRef<AbortController>(undefined)
  const [earlier, setEarlier] = useState<{ key: string; doc: Snapshot }>()

  const [searchQuery, setSearchQuery] = useState('')
  const [sortMode, setSortMode] = useState<'sdk' | 'tokens-desc'>('sdk')
  const [truncatedOnly, setTruncatedOnly] = useState(false)
  const [customCompareKey, setCustomCompareKey] = useState('')

  const defaultCompareKey = previous ? `${attempt}:${previous}` : (compareCandidates?.[0] ? `${compareCandidates[0].attempt}:${compareCandidates[0].ref}` : '')
  const activeCompareKey = customCompareKey || defaultCompareKey
  const compareSplit = activeCompareKey.indexOf(':')
  const compareAttempt = compareSplit > 0 ? activeCompareKey.slice(0, compareSplit) : attempt
  const compareRef = compareSplit > 0 ? activeCompareKey.slice(compareSplit + 1) : (previous ?? '')

  const loadIndex = useEffectEvent((signal: AbortSignal) => {
    setIndexStatus('正在更新请求索引…')
    void read(attempt, snapshot, undefined, signal).then(value => {
      if (signal.aborted) return
      const document = snapshotIndex(value)
      setLoaded({ snapshot, document })
      setIndexStatus('')
      onIndexReady?.()
    }).catch(error => {
      if (signal.aborted) return
      openRef.current.forEach(item => item.controller?.abort())
      setOpenEntries(new Map())
      setLoaded(undefined)
      onIndexUnavailable?.()
      setIndexStatus(error instanceof ThreadTransportError && (error.status === 403 || error.status === 401)
        ? '当前入口无法查看受保护正文。下方仍可查看用量摘要。'
        : '请求正文暂时无法读取。')
    })
  })

  useEffect(() => {
    const controller = new AbortController()
    loadIndex(controller.signal)
    setEarlier(undefined)
    setComparisonOpen(false)
    setComparisonStatus('')
    return () => {
      controller.abort()
      comparisonRequest.current?.abort()
    }
  }, [attempt, snapshot])

  useEffect(() => () => {
    openRef.current.forEach(item => item.controller?.abort())
  }, [])

  async function toggleEntry(entry: Entry) {
    if (!loaded) return
    const key = entryKey(entry, loaded.snapshot)
    const existing = openRef.current.get(key)
    if (existing) {
      existing.controller?.abort()
      setOpenEntries(prev => {
        const next = new Map(prev)
        next.delete(key)
        return next
      })
      return
    }
    const controller = new AbortController()
    setOpenEntries(prev => {
      const next = new Map(prev)
      next.set(key, { status: 'loading', controller })
      return next
    })
    try {
      const result = await read(attempt, loaded.snapshot, entry.index, controller.signal)
      if (controller.signal.aborted) return
      const text = readBody(result, entry.index)
      setOpenEntries(prev => {
        const next = new Map(prev)
        next.set(key, { status: 'ready', text })
        return next
      })
    } catch (error) {
      if (controller.signal.aborted) return
      const denied = error instanceof ThreadTransportError && (error.status === 403 || error.status === 401)
      const message = denied
        ? '当前入口无法查看受保护正文。下方仍可查看用量摘要。'
        : '请求正文暂时无法读取。'
      setOpenEntries(prev => {
        const next = new Map(prev)
        next.set(key, { status: 'error', error: message })
        return next
      })
    }
  }

  async function fetchComparisonDoc(targetAttempt: string, targetRef: string) {
    if (!targetRef) return
    comparisonRequest.current?.abort()
    const controller = new AbortController()
    comparisonRequest.current = controller
    const key = `${targetAttempt}:${targetRef}`
    setEarlier(undefined)
    setComparisonStatus('正在读取对比请求…')
    try {
      const result = await read(targetAttempt, targetRef, undefined, controller.signal)
      if (controller.signal.aborted) return
      setEarlier({ key, doc: snapshotIndex(result) })
      setComparisonStatus('')
    } catch {
      if (!controller.signal.aborted) setComparisonStatus('对比请求暂时无法读取。')
    }
  }

  async function toggleComparison() {
    if (!compareRef) return
    if (comparisonOpen) {
      comparisonRequest.current?.abort()
      setComparisonOpen(false)
      return
    }
    setComparisonOpen(true)
    if (earlier?.key === `${compareAttempt}:${compareRef}`) return
    await fetchComparisonDoc(compareAttempt, compareRef)
  }

  const document = loaded?.document
  const currentIndex = loaded?.snapshot === snapshot
  const comparison = currentIndex && document && earlier?.key === `${compareAttempt}:${compareRef}`
    ? compareEntries(earlier.doc.entries, document.entries)
    : undefined

  const trimmedQuery = searchQuery.trim().toLowerCase()
  const filteredEntries = useMemo(() => {
    const base = (document?.entries ?? []).filter(entry => {
      if (category && entry.carrier !== category) return false
      if (truncatedOnly && !entry.truncated && !entry.redacted) return false
      if (trimmedQuery) {
        const hay = `${rowTitle(entry)} ${entryTitle(entry)} ${entry.preview ?? ''} ${entry.source_id ?? ''} ${entry.origin?.id ?? ''}`.toLowerCase()
        if (!hay.includes(trimmedQuery)) return false
      }
      return true
    })
    if (sortMode === 'tokens-desc') {
      return [...base].sort((a, b) => {
        const ta = entryTokens(a)?.value ?? -1
        const tb = entryTokens(b)?.value ?? -1
        return tb - ta || a.index - b.index
      })
    }
    return base
  }, [document?.entries, category, truncatedOnly, trimmedQuery, sortMode])

  const toolCalls = new Map(document?.entries.flatMap(entry =>
    entry.role === 'toolCall' && entry.source_id ? [[entry.source_id, entry.index] as const] : []))

  const renderEntry = (entry: Entry) => {
    const key = entryKey(entry, loaded?.snapshot ?? snapshot)
    const entryState = openEntries.get(key)
    const open = Boolean(entryState)
    const tok = entryTokens(entry)
    return (
      <li key={key}>
        <details className="capstone-call-tool context-entry" open={open}>
          <summary
            className="context-entry-open"
            role="button"
            aria-label={`${entry.index} ${rowTitle(entry)}`}
            aria-expanded={open}
            onClick={event => {
              event.preventDefault()
              void toggleEntry(entry)
            }}
          >
            <ChevronRight aria-hidden="true" />
            <small className="context-entry-index">{entry.index}</small>
            <i className="context-category-dot" data-category={entry.carrier} aria-hidden="true" />
            <strong className="context-entry-title" title={entry.origin?.id ?? entryTitle(entry)}>
              {rowTitle(entry)}
            </strong>
            {(entry.origin || entry.name) && <small className="context-entry-role">{roles[entry.role] ?? contextCategories[entry.carrier]}</small>}
            {entry.role === 'toolResult' && entry.source_id && toolCalls.has(entry.source_id) && (
              <small className="context-entry-role">调用 #{toolCalls.get(entry.source_id)}</small>
            )}
            {tok && (
              <small className="wb-badge is-slate context-entry-tokens">
                {`${tok.value.toLocaleString('zh-CN')} tok${tok.byBytes ? ' · 按字节估算' : ''}`}
              </small>
            )}
            {(entry.redacted || entry.truncated) && (
              <small className="context-entry-state">{[entry.redacted ? '已遮蔽' : '', entry.truncated ? '已截断' : ''].filter(Boolean).join(' · ')}</small>
            )}
            {entry.preview && !open && <span className="context-message-preview">{entry.preview}</span>}
          </summary>
          {open && (
            <div className="capstone-call-tool-detail context-entry-body">
              {entry.origin && (
                <p className="context-entry-origin">
                  {entry.origin.id} · {entry.origin.revision}
                  {entry.origin.offset !== undefined && entry.origin.length !== undefined
                    && ` · 字节 ${entry.origin.offset}–${entry.origin.offset + entry.origin.length}（${entry.origin.delivery === 'reference' ? '范围引用' : '预览'}）`}
                </p>
              )}
              {entry.source_id && <small>{entry.carrier === 'system' ? '组装来源' : '工具调用 ID'} {entry.source_id}</small>}
              {entryState?.status === 'loading' && <p role="status">正在读取…</p>}
              {entryState?.status === 'error' && entryState.error && <p role="status">{entryState.error}</p>}
              {entryState?.status === 'ready' && entryState.text !== undefined && <RequestContextBody text={entryState.text} />}
            </div>
          )}
        </details>
      </li>
    )
  }

  const messageEntries = filteredEntries.filter(entry => entry.carrier === 'messages' || entry.carrier === 'tool_results')
  const renderedMessages = sortMode === 'tokens-desc'
    ? messageEntries.map(renderEntry)
    : messageEntries.reduce<Entry[][]>((groups, entry) => {
        const group = groups.at(-1)
        if (group && entry.messageIndex !== undefined && group[0].messageIndex === entry.messageIndex) group.push(entry)
        else groups.push([entry])
        return groups
      }, []).map(group => group[0].messageIndex === undefined
        ? renderEntry(group[0])
        : (
          <li className="context-input-message" key={`message:${group[0].messageIndex}:${group[0].index}`}>
            <small>消息 {group[0].messageIndex}</small>
            <ol>{group.map(renderEntry)}</ol>
          </li>
        ))

  return (
    <section className="context-request-entries" aria-label="实际请求正文">
      <div className="context-section-title">
        <h4>实际请求正文</h4>
        <div className="context-request-actions">
          {document && category && <button type="button" onClick={onResetCategory}>显示全部分类</button>}
          {compareCandidates && compareCandidates.length > 0 && (
            <select
              aria-label="选择对比请求"
              className="context-compare-select"
              value={activeCompareKey}
              onChange={event => {
                const nextKey = event.target.value
                setCustomCompareKey(nextKey)
                if (comparisonOpen && nextKey) {
                  const idx = nextKey.indexOf(':')
                  void fetchComparisonDoc(nextKey.slice(0, idx), nextKey.slice(idx + 1))
                }
              }}
            >
              {compareCandidates.map(cand => (
                <option key={`${cand.attempt}:${cand.ref}`} value={`${cand.attempt}:${cand.ref}`}>
                  {cand.label}
                </option>
              ))}
            </select>
          )}
          {currentIndex && compareRef && (
            <button
              className="context-compare-action"
              type="button"
              aria-pressed={comparisonOpen}
              title="与选定请求对比"
              onClick={() => void toggleComparison()}
            >
              <GitCompareArrows size={14} aria-hidden="true" />对比上一请求
            </button>
          )}
        </div>
      </div>

      {!document && indexStatus && <p role="status">{indexStatus}</p>}

      {document && (
        <>
          <div className="context-explorer-controls">
            <div className="context-explorer-search-wrap">
              <Search size={13} aria-hidden="true" />
              <input
                type="search"
                className="context-explorer-search"
                aria-label="搜索请求条目"
                placeholder="检索条目名称、正文预览、来源…"
                value={searchQuery}
                onChange={event => setSearchQuery(event.target.value)}
              />
            </div>
            <select
              aria-label="排序方式"
              className="context-explorer-sort"
              value={sortMode}
              onChange={event => setSortMode(event.target.value as 'sdk' | 'tokens-desc')}
            >
              <option value="sdk">SDK 顺序</option>
              <option value="tokens-desc">Token 降序</option>
            </select>
            <label className="context-explorer-check">
              <input
                type="checkbox"
                checked={truncatedOnly}
                onChange={event => setTruncatedOnly(event.target.checked)}
              />
              <span>仅看截断/遮蔽</span>
            </label>
          </div>

          <small>
            {!currentIndex && '正在更新 · '}
            {document.modelId && `${document.modelId} · `}
            已采集 {document.entries.length} / {document.total_entries} 项，
            {sortMode === 'tokens-desc' ? '按估算 Token 降序' : '按 SDK 输入顺序'}
          </small>

          {comparisonOpen && (
            <section className="context-request-diff capstone-call-tool-detail" aria-label="与上一请求的差异">
              {comparisonStatus && <p role="status">{comparisonStatus}</p>}
              {comparison && compareRef && (
                <>
                  <p>
                    <strong>与所选请求的差异</strong>
                    <small>新增 {comparison.added.length} · 移除 {comparison.removed.length} · 改写 {comparison.changed.length}</small>
                  </p>
                  {(['added', 'removed', 'changed'] as const).map(kind => comparison[kind].length > 0 && (
                    <ul key={kind}>
                      {comparison[kind].map(difference => (
                        <DifferenceRow
                          key={difference.after?.index ?? difference.before?.index}
                          difference={difference}
                          beforeAttempt={compareAttempt}
                          afterAttempt={attempt}
                          previous={compareRef}
                          snapshot={snapshot}
                          read={read}
                        />
                      ))}
                    </ul>
                  ))}
                </>
              )}
            </section>
          )}

          {!filteredEntries.length && <p>所选分类没有已采集条目。</p>}
          {(['system', 'tools'] as const).map(carrier => {
            const group = filteredEntries.filter(entry => entry.carrier === carrier)
            return group.length > 0 && (
              <details
                key={carrier}
                className="context-input-group"
                open={category === carrier || Boolean(trimmedQuery) || truncatedOnly || undefined}
              >
                <summary>{contextCategories[carrier]} <small>{group.length} 项</small></summary>
                <ol className="context-content-items context-request-trace">{group.map(renderEntry)}</ol>
              </details>
            )
          })}
          {messageEntries.length > 0 && (
            <>
              <h4 className="context-input-messages">消息列表</h4>
              <ol className="context-content-items context-request-trace">{renderedMessages}</ol>
            </>
          )}
        </>
      )}
    </section>
  )
}
