import { describe, expect, it } from 'vitest'
import {
  buildAlignmentCardCandidate,
  buildAlignmentReplyText,
  parseCheckpointFence,
  validAlignmentResponse,
  type AlignmentCheckpointPayload,
} from './alignmentCheckpoint'

const VALID_PAYLOAD: AlignmentCheckpointPayload = {
  schema: 'capstone-alignment-checkpoint/1',
  checkpoint_id: 'acp_' + 'a'.repeat(20),
  source_attempt_id: 'attempt_123',
  reason: 'ambiguity',
  summary: '已匹配千松坝站及两套口径，确认后直接取数。',
  confirmed_anchors: [{ label: '站名', value: '千松坝站 · 500kV' }],
  estimated_scope: '1 省网 · 7 天',
  decisions: [
    {
      id: 'scope',
      title: '归属口径',
      multi_select: false,
      recommended: ['dispatch'],
      options: [
        { id: 'dispatch', label: '调度省网归属', hint: '国调运行统计常用' },
        { id: 'admin', label: '行政省份归属', hint: '按地理位置统计' },
      ],
    },
  ],
  remember_default: true,
}

describe('alignmentCheckpoint parser & builders', () => {
  it('parses a valid fenced checkpoint alongside leading and trailing markdown', () => {
    const md = `**需要确认方向**：说明文字\n\n\`\`\`capstone-alignment-checkpoint\n${JSON.stringify(VALID_PAYLOAD)}\n\`\`\`\n\n后续备注`
    const parsed = parseCheckpointFence(md)
    expect(parsed).not.toBeNull()
    expect(parsed?.before).toBe('**需要确认方向**：说明文字')
    expect(parsed?.after).toBe('后续备注')
    expect(parsed?.payload).toEqual(VALID_PAYLOAD)
  })

  it('returns null when fence is missing, JSON is invalid, or payload violates contract', () => {
    expect(parseCheckpointFence('普通文本说明')).toBeNull()
    expect(parseCheckpointFence('```capstone-alignment-checkpoint\n{bad json\n```')).toBeNull()
    expect(
      parseCheckpointFence(`\`\`\`capstone-alignment-checkpoint\n${JSON.stringify({ ...VALID_PAYLOAD, checkpoint_id: 'bad' })}\n\`\`\``),
    ).toBeNull()
    expect(
      parseCheckpointFence(`\`\`\`capstone-alignment-checkpoint\n${JSON.stringify({ ...VALID_PAYLOAD, summary: '太短' })}\n\`\`\``),
    ).toBeNull()
    expect(
      parseCheckpointFence(
        `\`\`\`capstone-alignment-checkpoint\n${JSON.stringify({
          ...VALID_PAYLOAD,
          decisions: [{ ...VALID_PAYLOAD.decisions[0], recommended: ['missing'] }],
        })}\n\`\`\``,
      ),
    ).toBeNull()
  })

  it('validates alignment_response and builds concise reply text and card candidates', () => {
    const decisions = [
      {
        decision_id: 'scope',
        title: '归属口径',
        option_ids: ['dispatch'],
        option_labels: ['调度省网归属'],
      },
    ]
    expect(validAlignmentResponse({ checkpoint_id: VALID_PAYLOAD.checkpoint_id, decisions, note: '仅昨天', remember_card: true })).toBe(true)
    expect(validAlignmentResponse({ checkpoint_id: 'bad', decisions })).toBe(false)
    expect(buildAlignmentReplyText(decisions, '只看昨天')).toBe('按以下方向继续：归属口径=调度省网归属；补充：只看昨天')

    const candidate = buildAlignmentCardCandidate('thr_1', VALID_PAYLOAD, decisions, '只看昨天')
    expect(candidate.schema).toBe('capstone-alignment-card/1')
    expect(candidate.source).toEqual({
      thread_id: 'thr_1',
      attempt_id: 'attempt_123',
      checkpoint_id: VALID_PAYLOAD.checkpoint_id,
    })
    expect(candidate.decisions).toEqual([{ title: '归属口径', choice_labels: ['调度省网归属'] }])
  })
})
