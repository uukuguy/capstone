import type {CommittedTurn} from './types'

export function readerAnswerText(turn: CommittedTurn): string {
  if (typeof turn.answer_summary === 'string' && turn.answer_summary.trim()) {
    return turn.answer_summary
  }
  if (!/^scripted semantic execution completed for question \d+\s*:/i.test(turn.answer_output)) {
    return turn.answer_output
  }
  return turn.result_refs.length > 0 || turn.evidence_refs.length > 0
    ? '本步已完成，结果与证据已写入当前运行。'
    : '本步已完成。'
}
