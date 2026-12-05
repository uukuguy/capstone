import { useState, type RefObject } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { applicationCapacity } from './applicationCapacity'
import { parseNativeArtifact } from './nativeArtifacts'
import ProductComparison from './ProductComparison'
import ProductParagraphPicker from './ProductParagraphPicker'
import ResourceReadSources from './ResourceReadSources'
import TaskDeliveriesWorkspace from './TaskDeliveriesWorkspace'
import WorkbenchInspectorDrawer from './WorkbenchInspectorDrawer'
import type { CapstoneThreadClient } from './threadClient'
import { productRefKey, type LocalProductSelection, type ProductEntry, type ProductRef, type ResultRowSelection } from './threadProducts'
import type { BlockReader } from './productBlocks'
import type { ResourceReadClient } from './resourceReads'
import type { SeriesClient } from './productSeries'

type InspectorClient = Partial<SeriesClient> & ResourceReadClient & {
  supportsProductSeries?: boolean
  supportsProductBlocks?: boolean
  readProductBlocks?: BlockReader
  supportsResultRows?: boolean
  supportsDeliveries?: boolean
}

export default function ProductInspectorDrawer({
  open,
  onClose,
  returnFocusTo,
  client,
  entry,
  bytes,
  fileName,
  items,
  threadId,
  revision,
  onOpenSource,
  onReference,
  onPublishedDelivery,
}: {
  open: boolean
  onClose: () => void
  returnFocusTo?: RefObject<HTMLElement | null>
  client: InspectorClient
  entry: ProductEntry
  bytes?: Uint8Array | null
  fileName: string
  items: ProductEntry[]
  threadId: string
  revision: number
  onOpenSource: (ref: ProductRef) => void
  onReference?: (entry: ProductEntry, excerpt?: { max_bytes: number }, local?: LocalProductSelection, row?: ResultRowSelection) => void
  onPublishedDelivery?: () => void
}) {
  const [tab, setTab] = useState<'versions' | 'sources' | 'local'>('versions')
  const producerAttemptId = entry.ref.producer_attempt_id ?? entry.ref.attempt_id
  const showProductSeries = Boolean(client.supportsProductSeries && entry.ref.origin !== 'process_record')
  const showResourceReads = Boolean(client.listResourceReads && client.supportsResourceReads !== false && producerAttemptId)

  let adoptableArtifact: ReturnType<typeof parseNativeArtifact> | undefined
  if (entry.ref.origin === 'native_file' && entry.ref.attempt_id && onPublishedDelivery && client.supportsDeliveries) {
    try {
      const parsed = parseNativeArtifact(entry.source, threadId, entry.ref.attempt_id)
      if (parsed.sha256 === entry.ref.digest) adoptableArtifact = parsed
    } catch {
      adoptableArtifact = undefined
    }
  }

  return (
    <WorkbenchInspectorDrawer
      open={open}
      title="产物检视与治理"
      onClose={onClose}
      returnFocusTo={returnFocusTo}
      tabs={[
        { id: 'versions', label: '版本与采用' },
        { id: 'sources', label: '来源与依据', badge: entry.dependencies.length || undefined },
        { id: 'local', label: '局部引用' },
      ]}
      selectedTab={tab}
      onSelectTab={id => setTab(id as 'versions' | 'sources' | 'local')}
    >
      {tab === 'versions' && (
        <div className="wb-inspector-stack">
          {showProductSeries ? (
            <ProductComparison
              client={client as SeriesClient}
              entry={entry}
              items={items}
              onOpen={onOpenSource}
            />
          ) : (
            <div className="wb-card">
              <p>当前产物类型不支持跨版本系列对照。</p>
            </div>
          )}
          {adoptableArtifact && onPublishedDelivery && (
            <details className="wb-card wb-tech-details">
              <summary>发布为任务交付</summary>
              <TaskDeliveriesWorkspace
                client={client as CapstoneThreadClient}
                threadId={threadId}
                revision={revision}
                requestedArtifact={adoptableArtifact}
                onPublished={onPublishedDelivery}
              />
            </details>
          )}
        </div>
      )}

      {tab === 'sources' && (
        <div className="wb-inspector-stack">
          {entry.dependencies.length > 0 && (
            <div className="wb-card">
              <div className="wb-card-title"><span>上游支撑成果 ({entry.dependencies.length})</span></div>
              <div className="wb-dep-list">
                {entry.dependencies.map(ref => (
                  <button
                    type="button"
                    key={productRefKey(ref)}
                    className="wb-btn"
                    onClick={() => onOpenSource(ref)}
                  >
                    <ArrowUpRight size={13} aria-hidden="true" />
                    <span>查看支撑{ref.scope === 'task' ? '交付' : '产物'}{ref.revision ? ` v${ref.revision}` : ''}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {showResourceReads && producerAttemptId && (
            <ResourceReadSources
              client={client}
              threadId={threadId}
              attemptId={producerAttemptId}
              revision={revision}
            />
          )}
          {!entry.dependencies.length && !showResourceReads && (
            <div className="wb-card">
              <p>本产物没有上游依赖或外部文件读取记录。</p>
            </div>
          )}
        </div>
      )}

      {tab === 'local' && (
        <div className="wb-inspector-stack">
          {bytes && /\.(md|markdown)$/i.test(fileName) && client.supportsProductBlocks && client.readProductBlocks && (
            <div className="wb-card">
              <ProductParagraphPicker
                source={entry.ref}
                bytes={bytes}
                read={client.readProductBlocks.bind(client)}
                onSelect={local => onReference?.(entry, undefined, local)}
              />
            </div>
          )}
          {entry.ref.origin === 'domain_result' && client.supportsResultRows && (
            <div className="wb-card">
              <div className="wb-card-title"><span>结果表格行引用</span></div>
              <p>请在主阅读区表格中勾选需要引用到下一轮的行与列，系统将附带表版本与行号校验。</p>
            </div>
          )}
          <div className="wb-card">
            <div className="wb-card-title"><span>整份与摘录引用</span></div>
            {entry.capabilities.select ? (
              <button
                type="button"
                className="wb-btn is-primary"
                disabled={!onReference}
                onClick={() => onReference?.(entry)}
              >
                <ArrowUpRight size={13} aria-hidden="true" />
                <span>引用整份成果</span>
              </button>
            ) : entry.capabilities.select_excerpt ? (
              <button
                type="button"
                className="wb-btn"
                disabled={!onReference}
                onClick={() => onReference?.(entry, { max_bytes: applicationCapacity('product_excerpt_bytes') })}
              >
                <ArrowUpRight size={13} aria-hidden="true" />
                <span>引用开头摘录（最多{Math.ceil(applicationCapacity('product_excerpt_bytes') / 1024)}KiB）</span>
              </button>
            ) : (
              <p>当前条目不支持引用为下轮输入上下文。</p>
            )}
          </div>
        </div>
      )}
    </WorkbenchInspectorDrawer>
  )
}
