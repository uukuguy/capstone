import { useMemo } from 'react'
import { ArrowUpRight, LocateFixed, RotateCcw, Sparkles } from 'lucide-react'
import type { ArtifactType, InteractiveArtifactRecord } from './artifactStudioClient'
import { usePublishCopilotScene, type CopilotReference, type CopilotScene } from './copilot/scenes'

export type ArtifactOutcomeCardData =
  | {
      kind: 'edit-receipt'
      artifactId: string
      title: string
      workingRevision: number
      summary: string
      anchorLabel?: string
    }
  | {
      kind: 'new-artifact'
      artifactId: string
      artifactType: ArtifactType
      title: string
    }
  | {
      kind: 'escalate-main-thread'
      reason: string
      draftInstruction: string
    }

export const ARTIFACT_TYPE_LABELS: Record<ArtifactType, string> = {
  docs: '长文档',
  slides: '演示稿',
  sheets: '电子表格',
  data: '数据看板',
  whiteboard: '白板草图',
  design: '平面设计',
  'design-system': '品牌规范',
  motion: '动态视觉',
  page: 'HTML 交互页',
}

export function ArtifactCopilotOutcomeCard({
  card,
  onLocate,
  onUndo,
  onOpenArtifact,
  onEscalateMainThread,
}: {
  card: ArtifactOutcomeCardData
  onLocate?: (artifactId: string, anchorLabel?: string) => void
  onUndo?: (artifactId: string, workingRevision: number) => void
  onOpenArtifact?: (artifactId: string) => void
  onEscalateMainThread?: (draftInstruction: string) => void
}) {
  if (card.kind === 'edit-receipt') {
    return (
      <article className="wb-card capstone-artifact-outcome" data-outcome-kind="edit-receipt" aria-label="制品编辑回执">
        <div className="capstone-artifact-outcome-head">
          <span className="sg-badge sg-badge--verified">已修改 · rev {card.workingRevision}</span>
          <strong>{card.title}</strong>
        </div>
        <p>{card.summary}</p>
        {card.anchorLabel && <small>位置：{card.anchorLabel}</small>}
        <div className="capstone-artifact-outcome-actions">
          {onLocate && (
            <button type="button" className="wb-btn" onClick={() => onLocate(card.artifactId, card.anchorLabel)}>
              <LocateFixed size={13} aria-hidden="true" /> 定位
            </button>
          )}
          {onUndo && (
            <button type="button" className="wb-btn" onClick={() => onUndo(card.artifactId, card.workingRevision)}>
              <RotateCcw size={13} aria-hidden="true" /> 撤回
            </button>
          )}
        </div>
      </article>
    )
  }

  if (card.kind === 'new-artifact') {
    return (
      <article className="wb-card capstone-artifact-outcome" data-outcome-kind="new-artifact" aria-label="新增交互制品">
        <div className="capstone-artifact-outcome-head">
          <span className="sg-badge sg-badge--knowledge-only">{ARTIFACT_TYPE_LABELS[card.artifactType] ?? card.artifactType}</span>
          <strong>{card.title}</strong>
        </div>
        <div className="capstone-artifact-outcome-actions">
          {onOpenArtifact && (
            <button type="button" className="wb-btn is-primary" onClick={() => onOpenArtifact(card.artifactId)}>
              <ArrowUpRight size={13} aria-hidden="true" /> 在右侧打开
            </button>
          )}
        </div>
      </article>
    )
  }

  return (
    <article className="wb-card capstone-artifact-outcome" data-outcome-kind="escalate-main-thread" aria-label="升级主会话建议">
      <div className="capstone-artifact-outcome-head">
        <span className="sg-badge sg-badge--gap">需主会话取数/重算</span>
      </div>
      <p>{card.reason}</p>
      <div className="capstone-artifact-outcome-actions">
        {onEscalateMainThread && (
          <button type="button" className="wb-btn is-primary" onClick={() => onEscalateMainThread(card.draftInstruction)}>
            <Sparkles size={13} aria-hidden="true" /> 转交主会话草稿
          </button>
        )}
      </div>
    </article>
  )
}

function toCopilotReference(
  artifact: InteractiveArtifactRecord,
  anchorLabel?: string,
  sourceSummary?: { hasStaleSources?: boolean; verifiedSourceCount?: number },
): CopilotReference {
  const versionText = artifact.latest_published_rev > 0 ? `v${artifact.latest_published_rev}` : `草稿 rev ${artifact.working_revision}`
  return {
    key: artifact.artifact_id,
    label: `${ARTIFACT_TYPE_LABELS[artifact.artifact_type] ?? artifact.artifact_type} · ${artifact.title} (${versionText})`,
    data: {
      artifact_id: artifact.artifact_id,
      artifact_type: artifact.artifact_type,
      title: artifact.title,
      working_revision: artifact.working_revision,
      latest_published_rev: artifact.latest_published_rev,
      lifecycle_state: artifact.lifecycle_state,
      ...(artifact.source_file_name ? { source_file_name: artifact.source_file_name } : {}),
      ...(anchorLabel ? { active_anchor: anchorLabel } : {}),
      ...(sourceSummary?.verifiedSourceCount !== undefined ? { verified_source_count: sourceSummary.verifiedSourceCount } : {}),
      ...(sourceSummary?.hasStaleSources !== undefined ? { has_stale_sources: sourceSummary.hasStaleSources } : {}),
    },
  }
}

export function useArtifactCopilotScene({
  active,
  artifacts,
  selected,
  role,
  anchorLabel,
  hasStaleSources,
  verifiedSourceCount,
  onSelectArtifact,
  onCreateArtifact,
  onPublishSelected,
  onEscalateToMainThread,
}: {
  active: boolean
  artifacts: readonly InteractiveArtifactRecord[]
  selected: InteractiveArtifactRecord | null
  role: 'owner' | 'editor' | 'viewer'
  anchorLabel?: string
  hasStaleSources?: boolean
  verifiedSourceCount?: number
  onSelectArtifact: (artifact: InteractiveArtifactRecord) => void
  onCreateArtifact: (type: ArtifactType) => Promise<InteractiveArtifactRecord>
  onPublishSelected: () => Promise<number | void>
  onEscalateToMainThread?: (draftInstruction: string) => void
}) {
  const artifactsKey = artifacts.map(item => `${item.artifact_id}:${item.working_revision}:${item.lifecycle_state}`).join('|')

  const scene = useMemo<CopilotScene | null>(() => {
    if (!active || !selected) return null
    const canWrite = role !== 'viewer' && selected.lifecycle_state !== 'locked' && selected.lifecycle_state !== 'trashed'
    const summary = { hasStaleSources, verifiedSourceCount }
    const current = toCopilotReference(selected, anchorLabel, summary)
    return {
      id: 'artifact-editor',
      revision: `${selected.artifact_id}:${selected.working_revision}:${selected.latest_published_rev}:${selected.lifecycle_state}:${anchorLabel || ''}:${role}:${String(hasStaleSources)}:${verifiedSourceCount ?? 0}`,
      current,
      resolve: key => {
        const match = artifacts.find(item => item.artifact_id === key)
        return match ? toCopilotReference(match, key === selected.artifact_id ? anchorLabel : undefined, key === selected.artifact_id ? summary : undefined) : undefined
      },
      suggestions: [
        { id: 'polish-layout', label: '优化排版与结构', prompt: `请围绕当前聚焦制品《${selected.title}》优化排版、层级与重点摘要。` },
        { id: 'build-slides', label: '基于当前数据新建演示稿', prompt: `请结合《${selected.title}》的当前内容新建一份汇报演示稿（slides）。` },
        { id: 'check-authority-gap', label: '核对数据缺口并转交主会话', prompt: `请检查《${selected.title}》是否缺少上游权威计算或数据库检索证据，如有缺口请给出回流主会话重算的指令草稿。` },
      ],
      tools: ['capstone_artifact'],
      authorize: permission => (permission === 'write' ? canWrite : true),
      picker: artifacts.length > 1 ? (
        <label className="capstone-artifact-copilot-picker">
          <span>切换聚焦制品</span>
          <select
            aria-label="切换副驾聚焦制品"
            value={selected.artifact_id}
            onChange={event => {
              const target = artifacts.find(item => item.artifact_id === event.target.value)
              if (target) onSelectArtifact(target)
            }}
          >
            {artifacts.map(item => (
              <option key={item.artifact_id} value={item.artifact_id}>
                {item.title} ({ARTIFACT_TYPE_LABELS[item.artifact_type] ?? item.artifact_type})
              </option>
            ))}
          </select>
        </label>
      ) : undefined,
      render: reference => {
        const match = artifacts.find(item => item.artifact_id === reference.key) ?? selected
        return (
          <span className="capstone-artifact-focus-chip" data-testid="artifact-focus-chip">
            <span className="sg-badge sg-badge--knowledge-only">{ARTIFACT_TYPE_LABELS[match.artifact_type] ?? match.artifact_type}</span>
            <span>{match.title}</span>
            <span className="sg-badge sg-badge--verified">
              {match.latest_published_rev > 0 ? `v${match.latest_published_rev}` : `草稿 rev ${match.working_revision}`}
            </span>
            {anchorLabel && reference.key === selected.artifact_id && (
              <small className="capstone-artifact-focus-anchor">{anchorLabel}</small>
            )}
          </span>
        )
      },
      actions: [
        {
          id: 'create-artifact',
          label: '在当前会话新建制品',
          permission: 'write',
          run: async () => {
            const created = await onCreateArtifact('slides')
            return `已新建交互制品《${created.title}》（${created.artifact_type}）。`
          },
        },
        {
          id: 'publish-artifact',
          label: '保存发布当前制品',
          permission: 'write',
          run: async () => {
            const rev = await onPublishSelected()
            return `已发布《${selected.title}》${rev ? ` v${rev}` : ''}。`
          },
        },
        {
          id: 'escalate-main-thread',
          label: '转交主会话重算/补数',
          permission: 'read',
          input: 'confirmed-draft',
          run: (_requestId, draft) => {
            onEscalateToMainThread?.(draft || '')
            return `已将关于《${selected.title}》的补数/重算草稿送回主会话输入框。`
          },
        },
      ],
    }
  }, [
    active,
    selected?.artifact_id,
    selected?.working_revision,
    selected?.latest_published_rev,
    selected?.lifecycle_state,
    selected?.title,
    selected?.artifact_type,
    anchorLabel,
    hasStaleSources,
    verifiedSourceCount,
    role,
    artifactsKey,
  ])

  usePublishCopilotScene(scene)
  return scene
}
