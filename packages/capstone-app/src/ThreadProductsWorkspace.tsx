import type { ResourceReadClient } from './resourceReads'
import type { RowClient } from './resultRowSelection'
import type { ResultRowSelection } from './threadProducts'
import { applicationCapacity, observeCapacity, rethrowDebugCapacity, CapacityError } from './applicationCapacity'
import { useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ResultProjectionCard } from './CapstoneAssistantThread'
import { nativePreviewMedia, nativeTextPreview } from './NativeArtifactsWorkspace'
import { officeDocumentMedia } from './officeDocumentMedia'
import type { NativeArtifact } from './nativeArtifacts'
import { productRefKey, type PptxOutline, type PptxPatch, type ProductConvertOptions, type ProductConvertResult, type ProductEditPayload, type ProductEntry, type ProductIndex, type ProductQuery, type ProductRef, type ProductResolution } from './threadProducts'
import './threadProducts.css'
import { instructionProductLabel, type InstructionProductScope } from './instructionProducts'
import type { ResultProjection } from './threadProtocol'
import { useSessionViewState, useSessionViewRef, useSessionObjectUrls, sessionObjectUrl } from './workspaceSessionCache'
import { ResourceFullscreenContext } from './resourceFullscreen'
import type { BlockReader } from './productBlocks'
import type { LocalProductSelection } from './threadProducts'
import type { SeriesClient } from './productSeries'
import WorkbenchShell from './WorkbenchShell'
import {
  filterProductEntries,
  isBundleEligible,
  ProductDirectoryBundleBar,
  ProductDirectoryControls,
  ProductDirectoryList,
  type ProductCategoryFilter,
} from './ProductDirectoryRail'
import { ProductPreviewBody, ProductPreviewHeader } from './ProductPreviewStage'
import ProductInspectorDrawer from './ProductInspectorDrawer'
import ProductInlineEditor from './ProductInlineEditor'
import PptxInlineEditor from './PptxInlineEditor'
import {
  availableConvertTargets,
  detectProductFormat,
  exportHtmlToVectorPdf,
  exportPptxBlobToVectorPdf,
  isEditableFormat,
  triggerBlobDownload,
  type ConvertTargetOption,
} from './ProductPrintExport'

type ProductClient = {
  productIndex: (threadId: string, query?: ProductQuery, signal?: AbortSignal) => Promise<ProductIndex>
  resolveProduct: (ref: ProductRef, signal?: AbortSignal) => Promise<ProductResolution>
  supportsProductBundle?: boolean
  downloadProductsBundle?: (threadId: string, refs: readonly ProductRef[], bundleName?: string, signal?: AbortSignal) => Promise<{ blob: Blob; fileName: string }>
  supportsProductConvert?: boolean
  convertProduct?: (threadId: string, ref: ProductRef, targetFormat: string, options?: ProductConvertOptions, signal?: AbortSignal) => Promise<ProductConvertResult>
  supportsProductEdit?: boolean
  readPptxOutline?: (threadId: string, ref: ProductRef, signal?: AbortSignal) => Promise<PptxOutline>
  editProduct?: (threadId: string, payload: ProductEditPayload, signal?: AbortSignal) => Promise<{ product: ProductEntry }>
  supportsDeliveries?: boolean
  supportsProductBlocks?: boolean
  readProductBlocks?: BlockReader
  supportsProductSeries?: boolean
  supportsResultRows?: boolean
} & Partial<SeriesClient> & Partial<RowClient> & ResourceReadClient

export type ProductRequest = {
  ref?: ProductRef
  origin?: ProductRef['origin']
  attemptId?: string
  artifactId?: string
  resultId?: string
  workId?: string | null
  nonce?: number
}

const presentationMedia = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
const spreadsheetMedia = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
const documentPreviews = new Set(['text/html', 'application/pdf', presentationMedia, 'text/markdown', ...officeDocumentMedia])

function newestFirst(a: ProductEntry, b: ProductEntry) {
  return (Date.parse(b.created_at) || 0) - (Date.parse(a.created_at) || 0) || b.ref.event_seq - a.ref.event_seq
}

function defaultProduct(items: ProductEntry[], attemptId?: string) {
  const available = items.filter(item => item.ref.origin !== 'process_record' && (!attemptId || item.ref.attempt_id === attemptId)).sort(newestFirst)
  return available.find(item => item.source.presentation_role === 'primary' && item.lineage?.is_current !== false)
    ?? available.find(item => item.source.presentation_role === 'primary')
    ?? available.find(item => item.ref.scope === 'task')
    ?? available[0]
}

/** Collapse superseded running previews when a completed entry shares (attempt_id, artifact_id). */
function collapseSupersededRunningEntries(items: readonly ProductEntry[]): ProductEntry[] {
  const completedKeys = new Set<string>()
  for (const item of items) {
    if (
      item.ref.origin === 'native_file'
      && item.source_status === 'completed'
      && typeof item.ref.attempt_id === 'string' && item.ref.attempt_id.length > 0
      && typeof item.source.artifact_id === 'string' && item.source.artifact_id.length > 0
    ) {
      completedKeys.add(`${item.ref.attempt_id}\0${item.source.artifact_id}`)
    }
  }
  if (!completedKeys.size) return [...items]
  return items.filter(item => !(
    item.ref.origin === 'native_file'
    && item.source_status === 'running'
    && typeof item.ref.attempt_id === 'string' && item.ref.attempt_id.length > 0
    && typeof item.source.artifact_id === 'string' && item.source.artifact_id.length > 0
    && completedKeys.has(`${item.ref.attempt_id}\0${item.source.artifact_id}`)
  ))
}

/** Host-bound available primary files from the exact instruction may open once. */
function primaryProduct(items: ProductEntry[], threadId: string, workId: string | null | undefined, attemptId?: string) {
  const mediaOrder = [...documentPreviews, 'text/plain', 'image/svg+xml', 'text/csv', 'text/tab-separated-values', spreadsheetMedia, 'application/json']
  return items.filter(item => item.ref.thread_id === threadId && item.ref.work_id === workId && item.ref.attempt_id === attemptId
    && item.ref.origin === 'native_file' && item.source.presentation_role === 'primary')
    .sort((a, b) => {
      const rank = (item: ProductEntry) => {
        const type = nativePreviewMedia(typeof item.source.file_name === 'string' ? item.source.file_name : item.title, item.media_type)
        const at = mediaOrder.indexOf(type)
        return at < 0 ? mediaOrder.length : at
      }
      return rank(a) - rank(b) || productRefKey(a.ref).localeCompare(productRefKey(b.ref))
    })[0]
}

/** A readable running file is a preview opportunity, never an inferred primary delivery. */
function runningPreviewProducts(items: ProductEntry[], threadId: string, workId: string | null | undefined, attemptId?: string) {
  if (!attemptId) return []
  const media = new Set(['text/csv', 'text/tab-separated-values', 'text/plain', 'text/html', 'text/markdown', 'application/pdf', presentationMedia])
  return items.filter(item => {
    const name = typeof item.source.file_name === 'string' ? item.source.file_name : item.title
    return item.ref.thread_id === threadId && item.ref.work_id === workId && item.ref.attempt_id === attemptId
      && item.ref.origin === 'native_file' && ['running', 'completed'].includes(item.source_status) && item.capabilities.read
      && typeof item.byte_size === 'number' && Number.isSafeInteger(item.byte_size) && item.byte_size > 0 && item.byte_size <= applicationCapacity('preview_bytes')
      && /\.(csv|tsv|html?|md|markdown|pdf|pptx)$/i.test(name) && media.has(nativePreviewMedia(name, item.media_type))
  }).sort((a, b) => {
    const rank = (entry: ProductEntry) => /\.(pptx|pdf|html?|md|markdown)$/i.test(String(entry.source.file_name || entry.title)) ? 0 : 1
    return rank(a) - rank(b) || Date.parse(b.created_at) - Date.parse(a.created_at)
  })
}

function materialVersion(entry: ProductEntry) {
  const host = typeof entry.source.host_artifact_id === 'string' ? entry.source.host_artifact_id.match(/^file-([a-f0-9]{16})-[a-f0-9]{64}$/)?.[1] : undefined
  return JSON.stringify([entry.ref.thread_id, entry.ref.work_id, entry.ref.attempt_id, host ?? entry.source.file_name ?? entry.title, entry.ref.digest])
}

const statuses: Record<string, string> = {
  completed: '已完成',
  partial: '部分结果',
  failed: '未完成',
  incomplete: '结束时未完成',
  cancelled: '已取消',
  interrupted: '已中断',
  blocked: '未执行',
}

export const productSelectionReason = (reason: string | null) =>
  reason === 'record_only'
    ? '此项是执行记录，没有可引用的文件或分析结果。'
    : reason === 'input_capacity'
      ? '此项超过本轮引用容量。'
      : reason === 'product_context_unsupported'
        ? '当前执行链尚不支持此制品引用。'
        : reason === 'unsupported_media'
          ? '当前执行链尚不能读取此文件格式。'
          : '此项暂不可引用。'

const productStatus = (entry: ProductEntry) =>
  entry.source_status === 'running'
    ? (entry.source.presentation_role === 'primary' ? '交付候选' : '可用版本')
    : entry.source.delivery_status === 'limited'
      ? '有限交付 · 含未解决项'
      : statuses[entry.source_status] || '状态未知'

function matches(entry: ProductEntry, request: ProductRequest) {
  return request.ref
    ? productRefKey(entry.ref) === productRefKey(request.ref)
    : entry.ref.origin === request.origin && entry.ref.attempt_id === request.attemptId && (!request.artifactId || entry.source.artifact_id === request.artifactId) && (!request.resultId || entry.source.result_id === request.resultId)
}

/** Read-only navigation over the host index. Viewing does not change Work or model context. */
export default function ThreadProductsWorkspace({
  client,
  threadId,
  workId,
  revision,
  requested,
  instructionScope,
  onClearInstructionScope,
  primaryAttemptId,
  runningAttemptId,
  followAvailable = true,
  onPrimaryReady,
  onIndexLoaded,
  onReference,
  onLocate,
  onBrowse,
  onFocusElement,
  onPublishedDelivery,
  onAgentRevise,
  fallback,
}: {
  client: ProductClient
  threadId: string
  workId?: string | null
  revision: number
  requested?: ProductRequest
  instructionScope?: InstructionProductScope
  onClearInstructionScope?: () => void
  primaryAttemptId?: string
  runningAttemptId?: string
  followAvailable?: boolean
  onPrimaryReady?: (entry: ProductEntry) => void
  onIndexLoaded?: (entries: readonly ProductEntry[]) => void
  onReference?: (entry: ProductEntry, excerpt?: { max_bytes: number }, local?: LocalProductSelection, row?: ResultRowSelection) => void
  onAdopt?: (artifact: NativeArtifact) => void
  onLocate?: (attemptId: string) => void
  onInspect?: (attemptId: string) => void
  onPublishedDelivery?: () => void
  onAgentRevise?: (entry: ProductEntry, hint?: string) => void
  fallback?: ReactNode
  onBrowse?: (entry: ProductEntry) => void
  onFocusElement?: (projection: ResultProjection, elementId: string) => boolean | void
}) {
  const [directoryOpen, setDirectoryOpen] = useSessionViewState<boolean | undefined>('products.directory-open', undefined)
  const resourceFullscreen = useContext(ResourceFullscreenContext)
  const collapsedForFullscreen = useRef(false)
  useEffect(() => {
    if (resourceFullscreen && !collapsedForFullscreen.current) {
      collapsedForFullscreen.current = true
      setDirectoryOpen(false)
    }
    if (!resourceFullscreen) collapsedForFullscreen.current = false
  }, [resourceFullscreen])

  const [narrowOpen, setNarrowOpen] = useState(false)
  const [inspectorOpenKey, setInspectorOpenKey] = useState('')
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<ProductCategoryFilter>('all')
  const [multiSelect, setMultiSelect] = useState(false)
  const [checkedKeys, setCheckedKeys] = useState<Set<string>>(() => new Set())
  const [bundleBusy, setBundleBusy] = useState(false)
  const [bundleError, setBundleError] = useState('')
  const [editingKey, setEditingKey] = useState('')
  const [pptxOutline, setPptxOutline] = useState<{ key: string; outline: PptxOutline } | null>(null)
  const [loadingOutline, setLoadingOutline] = useState(false)
  const [savingEdit, setSavingEdit] = useState(false)
  const [editError, setEditError] = useState<string | null>(null)
  const [convertingFormat, setConvertingFormat] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const [directory, setDirectory] = useState<{ threadId: string; items: ProductEntry[]; more: boolean; cursor: string | null }>({ threadId, items: [], more: false, cursor: null })
  const [fatalError, setFatalError] = useState<CapacityError>()
  const [selection, setSelection] = useSessionViewState<ProductRef | undefined>('products.selection', undefined)
  const [resolved, setResolved] = useState<ProductResolution>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [detailError, setDetailError] = useState('')
  const [retry, setRetry] = useState(0)
  const [fileUrl, setFileUrl] = useState<{ key: string; url: string }>()
  const request = useRef<AbortController | undefined>(undefined)
  const bundleAbort = useRef<AbortController | undefined>(undefined)
  const generation = useRef(0)
  const previewElement = useRef<HTMLElement>(null)
  const drawerToggleRef = useRef<HTMLButtonElement>(null)
  const requestedKey = JSON.stringify(requested || null)
  const consumedRequest = useRef('')
  const userSelected = useSessionViewRef('products.user-selected', false)
  const isCurrentRef = (ref: ProductRef) => ref.thread_id === threadId && ref.work_id === workId && ref.attempt_id === (runningAttemptId ?? primaryAttemptId) && !!(runningAttemptId ?? primaryAttemptId)
  const requestedCurrent = !!requested && (requested.ref ? isCurrentRef(requested.ref) : requested.attemptId === (runningAttemptId ?? primaryAttemptId) && !!(runningAttemptId ?? primaryAttemptId) && (requested.workId === undefined || requested.workId === workId))
  const sessionUrls = useSessionObjectUrls()
  const primaryNotified = useRef(new Set<string>())
  const followed = useSessionViewRef<{ attemptId?: string; seen: string[] }>('products.followed-versions', { seen: [] })

  useEffect(() => {
    if (runningAttemptId && followed.current.attemptId !== runningAttemptId) {
      followed.current = { attemptId: runningAttemptId, seen: [] }
      userSelected.current = false
    }
  }, [runningAttemptId])

  useEffect(() => () => bundleAbort.current?.abort(), [])

  const scopeKey = instructionScope?.attemptId
  const previousScope = useRef<string | undefined>(undefined)
  const scopeDefaultPending = useRef(false)
  const pendingSource = useRef<ProductRef | undefined>(undefined)

  useEffect(() => {
    if (previousScope.current === scopeKey) return
    previousScope.current = scopeKey
    const source = pendingSource.current
    if (source && source.thread_id === threadId && (!scopeKey || source.attempt_id === scopeKey)) {
      pendingSource.current = undefined
      scopeDefaultPending.current = false
      userSelected.current = true
      setSelection(source)
      return
    }
    scopeDefaultPending.current = true
    setSelection(undefined)
    setResolved(undefined)
    setDirectoryOpen(!resourceFullscreen)
    userSelected.current = false
  }, [scopeKey, resourceFullscreen])

  function openSource(ref: ProductRef) {
    if (ref.thread_id !== threadId) return
    userSelected.current = true
    scopeDefaultPending.current = false
    if (instructionScope && ref.attempt_id !== instructionScope.attemptId) {
      if (!onClearInstructionScope) {
        setDetailError('请先打开全部制品，再查看此前指令的来源。')
        return
      }
      pendingSource.current = ref
      onClearInstructionScope()
    }
    setSelection(ref)
  }

  const requestPending = !!requested && consumedRequest.current !== requestedKey
  const current = directory.threadId === threadId ? directory : undefined
  const view = (!instructionScope || resolved?.entry.ref.attempt_id === instructionScope.attemptId && resolved.entry.ref.origin !== 'process_record')
    && !requestPending
    && resolved?.entry.ref.thread_id === threadId
    && selection
    && productRefKey(resolved.entry.ref) === productRefKey(selection)
    ? resolved
    : undefined
  const viewKey = view ? productRefKey(view.entry.ref) : ''
  const inspectorOpen = Boolean(viewKey && inspectorOpenKey === viewKey)

  useLayoutEffect(() => {
    if (previewElement.current) {
      previewElement.current.scrollTop = 0
      previewElement.current.scrollLeft = 0
    }
  }, [viewKey])

  const url = fileUrl?.key === viewKey ? fileUrl.url : ''
  const fileName = view ? (typeof view.entry.source.file_name === 'string' ? view.entry.source.file_name : view.entry.title) : ''
  const previewMedia = nativePreviewMedia(fileName, view?.entry.media_type)

  async function load(older = false) {
    if (fatalError) return
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    const token = ++generation.current
    setLoading(true)
    setError('')
    const query: ProductQuery = {}
    if (older && current?.cursor) query.cursor = current.cursor
    try {
      let page = await client.productIndex(threadId, query, controller.signal)
      const loaded = [...page.products]
      const automaticAttemptId = primaryAttemptId ?? runningAttemptId
      const seekPrimary = (!instructionScope || instructionScope.attemptId === automaticAttemptId) && !!automaticAttemptId && !!onPrimaryReady && followAvailable && (!requested || requestedCurrent && consumedRequest.current === requestedKey) && !userSelected.current && (!!runningAttemptId || !primaryNotified.current.has(automaticAttemptId))
      const foundDocument = () => {
        const item = primaryProduct(loaded, threadId, workId, primaryAttemptId)
        return !!item && documentPreviews.has(nativePreviewMedia(typeof item.source.file_name === 'string' ? item.source.file_name : item.title, item.media_type))
      }
      let scanned = 1
      for (let scan = 1; (!!instructionScope || (requested && !requested.ref && !loaded.some(item => matches(item, requested))) || (seekPrimary && !foundDocument())) && page.hasMore && scan < applicationCapacity('artifact_initial_pages'); scan++) {
        if (controller.signal.aborted || token !== generation.current) return
        const cursor = page.nextCursor
        page = await client.productIndex(threadId, { ...query, cursor: cursor || undefined }, controller.signal)
        if (page.hasMore && page.nextCursor === cursor) throw new Error('目录游标未前进，请重试。')
        loaded.push(...page.products)
        scanned++
      }
      if (page.hasMore && ((requested && !requested.ref && !loaded.some(item => matches(item, requested))) || (seekPrimary && !foundDocument()))) {
        observeCapacity(scanned + 1, 'artifact_initial_pages', 'product.initial-scan')
      }
      if (controller.signal.aborted || token !== generation.current) return
      if (query.cursor && page.hasMore && page.nextCursor === query.cursor) throw new Error('目录游标未前进，请重试。')
      const items = older ? [...(current?.items || []), ...loaded] : loaded
      const unique = collapseSupersededRunningEntries([
        ...new Map(items.filter(item => item.ref.thread_id === threadId).map(item => [productRefKey(item.ref), item])).values(),
      ])
      setDirectory({ threadId, items: unique, more: page.hasMore, cursor: page.nextCursor })
      onIndexLoaded?.(unique)
      if (requested && consumedRequest.current !== requestedKey) {
        const found = unique.find(item => matches(item, requested))
        if (found) {
          consumedRequest.current = requestedKey
          userSelected.current = !isCurrentRef(found.ref)
          setSelection(found.ref)
        }
      } else if (!requested || requestedCurrent) {
        const available = runningPreviewProducts(unique, threadId, workId, runningAttemptId)
        const unseen = available.filter(item => !followed.current.seen.includes(materialVersion(item)))
        const primary = runningAttemptId
          ? (primaryProduct(unseen, threadId, workId, runningAttemptId) ?? unseen[0])
          : primaryAttemptId ? primaryProduct(unique, threadId, workId, primaryAttemptId) : undefined
        if (runningAttemptId) followed.current.seen = [...new Set([...followed.current.seen, ...available.map(materialVersion)])]
        const featured = defaultProduct(unique, instructionScope?.attemptId)
        const openPrimary = !!primary && seekPrimary && !userSelected.current && (!!runningAttemptId || !primaryNotified.current.has(automaticAttemptId!))
        if (featured) {
          const resetDefault = scopeDefaultPending.current
          scopeDefaultPending.current = false
          setSelection(previous => resetDefault ? featured.ref : openPrimary ? primary!.ref : previous?.thread_id === threadId ? previous : featured.ref)
        }
        if (primary && openPrimary) {
          primaryNotified.current.add(automaticAttemptId!)
          onPrimaryReady?.(primary)
        }
      }
    } catch (cause) {
      if (cause instanceof CapacityError && cause.fatal) {
        setFatalError(cause)
        return
      }
      rethrowDebugCapacity(cause)
      if (!controller.signal.aborted && token === generation.current) setError(cause instanceof Error ? cause.message : '制品目录暂不可用。')
    } finally {
      if (!controller.signal.aborted && token === generation.current) setLoading(false)
    }
  }

  useEffect(() => {
    void load()
    return () => {
      generation.current++
      request.current?.abort()
    }
  }, [client, threadId, workId, revision, retry, requestedKey, primaryAttemptId, runningAttemptId, followAvailable, scopeKey])

  useEffect(() => {
    if (requested?.ref?.thread_id === threadId) {
      consumedRequest.current = requestedKey
      if (instructionScope && requested.ref.attempt_id !== instructionScope.attemptId) openSource(requested.ref)
      else {
        userSelected.current = !isCurrentRef(requested.ref)
        setSelection(requested.ref)
      }
    }
  }, [requestedKey, threadId, workId, runningAttemptId, primaryAttemptId])

  const selectedKey = selection?.thread_id === threadId ? productRefKey(selection) : ''

  useEffect(() => {
    if (!selection || selection.thread_id !== threadId) return
    if (sessionUrls && view && retry === 0) return
    const controller = new AbortController()
    setDetailError('')
    void client.resolveProduct(selection, controller.signal).then(value => {
      if (value.bytes) observeCapacity(value.bytes.byteLength, 'preview_bytes', 'product.preview')
      if (!controller.signal.aborted) setResolved(value)
    }).catch(cause => {
      if (cause instanceof CapacityError && cause.fatal) {
        setFatalError(cause)
        return
      }
      rethrowDebugCapacity(cause)
      if (!controller.signal.aborted) setDetailError(cause instanceof Error ? cause.message : '制品内容暂不可用。')
    })
    return () => controller.abort()
  }, [client, threadId, selectedKey, retry])

  useEffect(() => {
    if (!view?.bytes) return
    const nextUrl = sessionObjectUrl(sessionUrls, 'product', viewKey, view.bytes, previewMedia)
    setFileUrl(previous => previous?.key === viewKey && previous.url === nextUrl ? previous : { key: viewKey, url: nextUrl })
    return () => {
      if (!sessionUrls) URL.revokeObjectURL(nextUrl)
    }
  }, [view])

  let text: string | undefined
  let textUnavailable = false
  if (view?.bytes) observeCapacity(view.bytes.byteLength, 'preview_bytes', 'product.preview')
  if (view?.bytes) ({ text, textUnavailable = false } = nativeTextPreview(view.bytes, previewMedia))

  const scopedItems = useMemo(
    () => (current?.items || []).filter(item => !instructionScope || item.ref.attempt_id === instructionScope.attemptId && item.ref.origin !== 'process_record'),
    [current?.items, instructionScope],
  )
  const [localImageUrls, setLocalImageUrls] = useState<Record<string, string>>({})
  useEffect(() => {
    if (!view || previewMedia !== 'text/markdown') {
      setLocalImageUrls({})
      return
    }
    const siblings = scopedItems.filter(item => {
      const name = (typeof item.source.file_name === 'string' && item.source.file_name) || item.title
      const media = nativePreviewMedia(name, item.media_type)
      return item.ref.thread_id === threadId && media.startsWith('image/') && item.capabilities.read
    })
    if (siblings.length === 0) {
      setLocalImageUrls({})
      return
    }
    const controller = new AbortController()
    const created: string[] = []
    void Promise.all(
      siblings.slice(0, 12).map(async item => {
        try {
          const itemKey = productRefKey(item.ref)
          const res = await client.resolveProduct(item.ref, controller.signal)
          if (controller.signal.aborted || !res.bytes) return null
          const name = (typeof item.source.file_name === 'string' && item.source.file_name) || item.title
          const media = nativePreviewMedia(name, item.media_type)
          const blobUrl = sessionObjectUrl(sessionUrls, 'product', itemKey, res.bytes, media)
          if (!sessionUrls) created.push(blobUrl)
          return { name, title: item.title, resourceId: typeof item.source.resource_id === 'string' ? item.source.resource_id : undefined, blobUrl }
        } catch {
          return null
        }
      }),
    ).then(entries => {
      if (controller.signal.aborted) return
      const next: Record<string, string> = {}
      for (const entry of entries) {
        if (!entry) continue
        const cleanName = entry.name.replace(/^\.\//, '').replace(/^\/+/, '')
        const baseName = cleanName.split('/').pop() || cleanName
        next[entry.name] = entry.blobUrl
        next[cleanName] = entry.blobUrl
        next[`./${cleanName}`] = entry.blobUrl
        next[baseName] = entry.blobUrl
        next[entry.title] = entry.blobUrl
        if (entry.resourceId) next[entry.resourceId] = entry.blobUrl
      }
      setLocalImageUrls(next)
    })
    return () => {
      controller.abort()
      for (const url of created) URL.revokeObjectURL(url)
    }
  }, [client, previewMedia, scopedItems, sessionUrls, threadId, viewKey])
  const filteredItems = useMemo(() => filterProductEntries(scopedItems, search, filter), [scopedItems, search, filter])

  const selectedBundleEntries = useMemo(
    () => scopedItems.filter(item => isBundleEligible(item) && checkedKeys.has(productRefKey(item.ref))),
    [scopedItems, checkedKeys],
  )
  const selectedBundleBytes = useMemo(
    () => selectedBundleEntries.reduce((sum, item) => sum + (item.byte_size ?? 0), 0),
    [selectedBundleEntries],
  )

  const handleToggleCheck = (entry: ProductEntry) => {
    if (!isBundleEligible(entry)) return
    const key = productRefKey(entry.ref)
    setCheckedKeys(prev => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const handleSelectEntry = (item: ProductEntry) => {
    userSelected.current = !isCurrentRef(item.ref)
    onBrowse?.(item)
    setSelection(item.ref)
    setNarrowOpen(false)
  }

  const handleBundleDownload = async () => {
    if (!client.downloadProductsBundle || !selectedBundleEntries.length || bundleBusy) return
    bundleAbort.current?.abort()
    const controller = new AbortController()
    bundleAbort.current = controller
    setBundleBusy(true)
    setBundleError('')
    try {
      const result = await client.downloadProductsBundle(
        threadId,
        selectedBundleEntries.map(item => item.ref),
        `${threadId}-products`,
        controller.signal,
      )
      if (controller.signal.aborted) return
      const blobUrl = URL.createObjectURL(result.blob)
      const anchor = document.createElement('a')
      anchor.href = blobUrl
      anchor.download = result.fileName
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      setTimeout(() => URL.revokeObjectURL(blobUrl), 1000)
    } catch (cause) {
      if (!controller.signal.aborted) {
        setBundleError(cause instanceof Error ? cause.message : '打包下载失败，请重试。')
      }
    } finally {
      if (!controller.signal.aborted) setBundleBusy(false)
    }
  }

  const productFormat = view ? detectProductFormat(fileName, view.entry.media_type) : null
  const isFileProduct = Boolean(view && (view.entry.ref.origin === 'native_file' || view.entry.ref.origin === 'task_delivery'))
  const isEditing = Boolean(viewKey && editingKey === viewKey)
  const canInlineEdit = Boolean(
    view
    && isFileProduct
    && client.supportsProductEdit
    && client.editProduct
    && isEditableFormat(productFormat)
    && (productFormat === 'pptx' ? Boolean(client.readPptxOutline) : typeof text === 'string' && !textUnavailable),
  )
  const convertTargets = useMemo(() => {
    if (!view || !isFileProduct) return []
    const all = availableConvertTargets(fileName, view.entry.media_type)
    return all.filter(target => target.clientPrintPdf || Boolean(client.supportsProductConvert && client.convertProduct))
  }, [view, isFileProduct, fileName, client.supportsProductConvert, client.convertProduct])

  useEffect(() => {
    setActionNotice(null)
    setActionError(null)
    setEditError(null)
    if (editingKey && editingKey !== viewKey) {
      setEditingKey('')
    }
  }, [viewKey])

  const handleToggleEdit = async () => {
    if (!view || !canInlineEdit) return
    setActionError(null)
    setActionNotice(null)
    setEditError(null)
    if (isEditing) {
      setEditingKey('')
      return
    }
    if (productFormat === 'pptx') {
      if (!client.readPptxOutline) return
      if (pptxOutline && pptxOutline.key === viewKey) {
        setEditingKey(viewKey)
        return
      }
      setLoadingOutline(true)
      try {
        const outline = await client.readPptxOutline(threadId, view.entry.ref)
        setPptxOutline({ key: viewKey, outline })
        setEditingKey(viewKey)
      } catch (cause) {
        setActionError(cause instanceof Error ? cause.message : '读取 PPTX 可编辑结构失败，请重试。')
      } finally {
        setLoadingOutline(false)
      }
      return
    }
    setEditingKey(viewKey)
  }

  const handleSaveTextEdit = async (contentText: string, editSummary: string) => {
    if (!view || !client.editProduct) return
    setSavingEdit(true)
    setEditError(null)
    try {
      const { product } = await client.editProduct(threadId, {
        ref: view.entry.ref,
        content_text: contentText,
        edit_summary: editSummary,
      })
      setEditingKey('')
      setActionNotice(`已保存为新版本 v${product.ref.revision ?? 1}，原版本已保留。`)
      userSelected.current = true
      setSelection(product.ref)
      onPublishedDelivery?.()
      void load(false)
    } catch (cause) {
      setEditError(cause instanceof Error ? cause.message : '保存修订版本失败，请重试。')
    } finally {
      setSavingEdit(false)
    }
  }

  const handleSavePptxEdit = async (patch: PptxPatch, editSummary: string) => {
    if (!view || !client.editProduct) return
    setSavingEdit(true)
    setEditError(null)
    try {
      const { product } = await client.editProduct(threadId, {
        ref: view.entry.ref,
        pptx_patch: patch,
        edit_summary: editSummary,
      })
      setEditingKey('')
      setPptxOutline(null)
      setActionNotice(`已无损保存为新版本 v${product.ref.revision ?? 1}，原版本已保留。`)
      userSelected.current = true
      setSelection(product.ref)
      onPublishedDelivery?.()
      void load(false)
    } catch (cause) {
      setEditError(cause instanceof Error ? cause.message : '保存 PPTX 新版本失败，请重试。')
    } finally {
      setSavingEdit(false)
    }
  }

  const handleConvert = async (target: ConvertTargetOption, saveAsProduct: boolean) => {
    if (!view) return
    setActionError(null)
    setActionNotice(null)
    setConvertingFormat(target.format)
    try {
      if (target.clientPrintPdf) {
        if (productFormat === 'pptx') {
          await exportPptxBlobToVectorPdf(url, view.entry.title)
          setActionNotice('已打开 16:9 矢量 PDF 打印窗口，请在系统打印对话框中选择“存储为 PDF”。')
        } else if (productFormat === 'html' && typeof text === 'string') {
          exportHtmlToVectorPdf(text, view.entry.title)
          setActionNotice('已打开矢量 PDF 打印窗口，请在系统打印对话框中选择“存储为 PDF”。')
        } else if (productFormat === 'md') {
          if (client.convertProduct) {
            const htmlRes = await client.convertProduct(threadId, view.entry.ref, 'html', { saveAsProduct: false })
            if (!htmlRes.saved) {
              const htmlText = await htmlRes.blob.text()
              exportHtmlToVectorPdf(htmlText, view.entry.title)
              setActionNotice('已打开矢量 PDF 打印窗口，请在系统打印对话框中选择“存储为 PDF”。')
            }
          } else {
            throw new Error('当前服务暂不支持 Markdown 渲染为打印网页')
          }
        }
        return
      }
      if (!client.convertProduct) throw new Error('当前服务暂不支持格式转换')
      const res = await client.convertProduct(threadId, view.entry.ref, target.format, { saveAsProduct })
      if (res.saved) {
        setActionNotice(`已转换为 ${res.fileName} 并存入制品目录。`)
        userSelected.current = true
        setSelection(res.product.ref)
        onPublishedDelivery?.()
        void load(false)
      } else {
        triggerBlobDownload(res.blob, res.fileName)
        setActionNotice(`已转换并开始下载 ${res.fileName}。`)
      }
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : `转换为 ${target.format.toUpperCase()} 失败，请重试。`)
    } finally {
      setConvertingFormat(null)
    }
  }

  if (fatalError) return <p role="alert">{fatalError.message}</p>

  const emptyMessage = scopedItems.length === 0 && !loading && !error
    ? (instructionScope
      ? (current?.more ? '已加载目录中暂无此指令的制品，可继续读取更早的制品。' : instructionScope.attemptId === runningAttemptId ? '正在执行，制品生成后将在这里显示。' : `${instructionProductLabel(instructionScope)}暂无生成制品。`)
      : '当前会话暂无制品。')
    : '没有符合当前筛选条件的制品。'

  const railOpen = directoryOpen ?? !resourceFullscreen
  const inspectorCount = view ? view.entry.dependencies.length || undefined : undefined

  return (
    <WorkbenchShell
      className="thread-products-workspace"
      ariaLabel="制品目录"
      topbar={instructionScope ? (
        <div className="wb-prod-scope-bar thread-products-scope">
          <div title={instructionScope.text}>
            <strong>{instructionProductLabel(instructionScope)}</strong>
            <span>{instructionScope.text}</span>
          </div>
          <button type="button" className="wb-btn" onClick={onClearInstructionScope}>全部制品</button>
        </div>
      ) : undefined}
      narrowSummary={
        <>
          <span className="wb-prod-narrow-title">浏览制品 · {view ? view.entry.title : `共 ${scopedItems.length} 项`}</span>
          <span className="wb-badge is-slate">{scopedItems.length}</span>
        </>
      }
      narrowOpen={narrowOpen}
      onNarrowOpenChange={setNarrowOpen}
      railOpen={railOpen}
      railHeader={
        <>
          {!instructionScope && <div className="thread-products-scope" style={{ fontSize: 11, fontWeight: 600, color: 'var(--wb-muted)' }}>全部制品</div>}
          <ProductDirectoryControls
            totalCount={scopedItems.length}
            search={search}
            onSearchChange={setSearch}
            filter={filter}
            onFilterChange={setFilter}
            multiSelect={multiSelect}
            onMultiSelectChange={next => {
              setMultiSelect(next)
              if (!next) setCheckedKeys(new Set())
            }}
            bundleSupported={Boolean(client.supportsProductBundle && client.downloadProductsBundle)}
          />
        </>
      }
      railContent={
        <>
          <ProductDirectoryList
            items={filteredItems}
            selectedKey={selectedKey}
            multiSelect={multiSelect}
            checkedKeys={checkedKeys}
            onToggleCheck={handleToggleCheck}
            onSelect={handleSelectEntry}
            emptyMessage={emptyMessage}
          />
          {loading && <p className="wb-prod-status" role="status">正在读取制品目录…</p>}
          {error && (
            <p className="wb-prod-status" role="alert">
              {error}
              <button type="button" className="wb-btn" onClick={() => setRetry(value => value + 1)}>重试目录</button>
            </p>
          )}
          {current?.more && (
            <button type="button" className="wb-btn wb-prod-more" disabled={loading} onClick={() => void load(true)}>
              更早的制品
            </button>
          )}
        </>
      }
      railFooter={multiSelect ? (
        <ProductDirectoryBundleBar
          count={selectedBundleEntries.length}
          totalBytes={selectedBundleBytes}
          busy={bundleBusy}
          onBundle={() => void handleBundleDownload()}
          onClear={() => setCheckedKeys(new Set())}
        />
      ) : undefined}
      documentHeader={view ? (
        <ProductPreviewHeader
          entry={view.entry}
          statusLabel={productStatus(view.entry)}
          railOpen={railOpen}
          onToggleRail={() => setDirectoryOpen(!railOpen)}
          inspectorOpen={inspectorOpen}
          onToggleInspector={() => setInspectorOpenKey(openKey => openKey === viewKey ? '' : viewKey)}
          inspectorCount={inspectorCount}
          drawerButtonRef={drawerToggleRef}
          url={url}
          onReference={onReference}
          onLocate={onLocate}
          canEdit={canInlineEdit}
          editing={isEditing}
          loadingEdit={loadingOutline}
          onToggleEdit={() => void handleToggleEdit()}
          convertTargets={convertTargets}
          convertingFormat={convertingFormat}
          onConvert={(target, saveAsProduct) => void handleConvert(target, saveAsProduct)}
          onAgentRevise={onAgentRevise ? (entry => onAgentRevise(entry)) : undefined}
          actionNotice={actionNotice}
          actionError={actionError}
        />
      ) : undefined}
      inspectorOpen={Boolean(view && inspectorOpen)}
      inspector={view ? (
        <ProductInspectorDrawer
          key={viewKey}
          open={inspectorOpen}
          onClose={() => setInspectorOpenKey('')}
          returnFocusTo={drawerToggleRef}
          client={client}
          entry={view.entry}
          bytes={view.bytes}
          fileName={fileName}
          items={current?.items ?? []}
          threadId={threadId}
          revision={revision}
          onOpenSource={openSource}
          onReference={onReference}
          onPublishedDelivery={onPublishedDelivery}
        />
      ) : undefined}
      footer="来自已保存历史；引用不会自动成为当前运行的 Authority 证据。"
    >
      {bundleError && <p role="alert">{bundleError}</p>}
      {selectedKey && !view && !detailError && <p role="status">正在读取所选制品…</p>}
      {detailError && (
        <p role="alert">
          {detailError}
          <button type="button" className="wb-btn" onClick={() => setRetry(value => value + 1)}>重新读取制品</button>
        </p>
      )}
      {error && fallback && !instructionScope && (
        <details open className="wb-card">
          <summary>原有目录（兼容读取）</summary>
          {fallback}
        </details>
      )}
      {view && (
        <article ref={previewElement} className="thread-product-view" aria-label={isEditing ? '制品轻量编辑' : '制品预览'}>
          {isEditing && productFormat === 'pptx' && pptxOutline?.key === viewKey ? (
            <PptxInlineEditor
              fileName={fileName}
              blobUrl={url}
              outline={pptxOutline.outline}
              saving={savingEdit}
              error={editError}
              onSave={(patch, editSummary) => handleSavePptxEdit(patch, editSummary)}
              onCancel={() => { setEditingKey(''); setEditError(null) }}
              onAgentRevise={onAgentRevise ? (hint => { setEditingKey(''); onAgentRevise(view.entry, hint) }) : undefined}
            />
          ) : isEditing && isEditableFormat(productFormat) && productFormat !== 'pptx' && typeof text === 'string' ? (
            <ProductInlineEditor
              fileName={fileName}
              format={productFormat}
              initialText={text}
              saving={savingEdit}
              error={editError}
              onSave={(contentText, editSummary) => handleSaveTextEdit(contentText, editSummary)}
              onCancel={() => { setEditingKey(''); setEditError(null) }}
              onAgentRevise={onAgentRevise ? (() => { setEditingKey(''); onAgentRevise(view.entry) }) : undefined}
            />
          ) : (
            <ProductPreviewBody
              entry={view.entry}
              fileName={fileName}
              previewMedia={previewMedia}
              text={text}
              textUnavailable={textUnavailable}
              url={url}
              bytes={view.bytes}
              projection={view.projection}
              record={view.record}
              viewKey={viewKey}
              localImageUrls={localImageUrls}
              rowSelection={onReference && client.supportsResultRows && client.readResultRows && client.prepareResultRows
                ? { client: client as RowClient, ref: view.entry.ref, onSelect: row => onReference(view.entry, undefined, undefined, row) }
                : undefined}
              onFocusElement={onFocusElement}
            />
          )}
        </article>
      )}
    </WorkbenchShell>
  )
}

export type { ResultProjection, ResultProjectionCard }
