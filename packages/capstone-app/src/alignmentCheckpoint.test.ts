import { describe, expect, it } from 'vitest'
import type { EventEnvelope } from './threadProtocol'
import {
  alignmentChoices,
  pendingCheckpoint,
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
  it('binds only public matching questions and replays accepted option IDs in order', () => {
    const card = {...VALID_PAYLOAD,schema:'capstone-alignment-checkpoint/2',
      decisions:[{...VALID_PAYLOAD.decisions[0],recommended:[]}],remember_default:false}
    const {checkpoint_id,source_attempt_id} = card
    const fence = (value: unknown) => '```capstone-alignment-checkpoint\n'+JSON.stringify(value)+'\n```'
    const text = fence(card)
    const terminal: EventEnvelope = {eventId:'evt-1',eventType:'attempt_completed',eventSeq:7,threadId:'thread',
      eventVersion:1,runId:'run',attemptId:source_attempt_id,occurredAt:'',visibility:'public',
      payload:{alignment_checkpoint_id:checkpoint_id,answer:text}}
    const choice = {checkpoint_id,source_attempt_id,decisions:[{decision_id:'scope',option_ids:['admin']}]}
    const accepted = {...terminal,eventId:'evt-2',attemptId:'next',eventType:'command_accepted',eventSeq:8,
      payload:{work_mode:'aligned',alignment_choice:choice}}
    expect(pendingCheckpoint(text,source_attempt_id,[terminal])).toEqual(card)
    expect(pendingCheckpoint(text,'another',[terminal])).toBeUndefined()
    expect(pendingCheckpoint(fence(VALID_PAYLOAD),source_attempt_id,[terminal])).toBeUndefined()
    expect(pendingCheckpoint(text,source_attempt_id,[])).toBeUndefined()
    expect(pendingCheckpoint(text,source_attempt_id,[{...terminal,visibility:'diagnostic'}])).toBeUndefined()
    expect(pendingCheckpoint(text,source_attempt_id,[terminal,accepted])).toBeUndefined()
    const key = source_attempt_id+'-'+checkpoint_id
    expect(alignmentChoices([accepted,terminal,accepted]).get(key)?.get('scope')).toEqual(['admin'])
    for (const change of [{threadId:'other'},{runId:'other'},{eventSeq:5},{visibility:'diagnostic' as const},
      {payload:{work_mode:'aligned',alignment_choice:{...choice,decisions:choice.decisions.concat(choice.decisions)}}}]) {
      expect(alignmentChoices([terminal,{...accepted,...change}]).size).toBe(0)
    }
    const note = {...accepted,payload:{work_mode:'aligned',alignment_choice:{...choice,decisions:[]}}}
    expect(alignmentChoices([terminal,note,{...accepted,eventSeq:9}]).get(key)?.size).toBe(0)
    expect(parseCheckpointFence(fence({...card,schema:VALID_PAYLOAD.schema}))).toBeNull()
    const fallback = '**需要确认方向**：'+card.summary+'\n\n- 归属口径\n\n请明确选择，或在输入框补充要求。等待期间不会自动选择。'
    expect(parseCheckpointFence('正文\n\n'+fallback+'\n\n'+text)?.before).toBe('正文')
  })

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
    expect(validAlignmentResponse({ checkpoint_id: VALID_PAYLOAD.checkpoint_id, decisions:[] })).toBe(false)
    expect(validAlignmentResponse({ checkpoint_id: VALID_PAYLOAD.checkpoint_id, decisions:[], note:'补充' })).toBe(true)
    expect(validAlignmentResponse({ checkpoint_id: VALID_PAYLOAD.checkpoint_id, decisions:decisions.concat(decisions) })).toBe(false)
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
