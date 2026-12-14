/**
 * `output: "copilot-jsonl"`: GitHub Copilot CLI's `-p … --output-format json --stream on`, one event per line, each
 * `{type, data, id, timestamp, …}`.
 *
 * - `assistant.message_delta`: `data.deltaContent` is new text.
 * - `assistant.message`: the whole message (`data.content`) and the model (`data.model`); the last one is the answer.
 * - `session.model_change` (`data.newModel`) and `model.call_start` (`data.model`) name the model.
 * - `session.usage_checkpoint`: `data.accountingSnapshot.modelMetrics.<model>.usage` holds `inputTokens` and
 *   `outputTokens` so far (the latest checkpoint is the run's total).
 * - `session.error` and any other `….error` event: `data.message` (with `data.errorType`) is a failure; so is a
 *   `model.call_finished` whose `outcome` is not `success`, and a `result` with a non-zero `exitCode`.
 *
 * Only the main agent's messages count: one with a `parentToolCallId` belongs to a subagent.
 */

import { cliError, count, isObject, jsonLines, type CliEvent, type CliOutputParser } from './common.ts';

export function copilotJsonlParser(): CliOutputParser {
  return jsonLines((line) => {
    const type = typeof line.type === 'string' ? line.type : '';
    const data = isObject(line.data) ? line.data : {};
    if (data.parentToolCallId) return [];
    switch (type) {
      case 'assistant.message_delta':
        return typeof data.deltaContent === 'string' && data.deltaContent ? [{ type: 'delta', text: data.deltaContent }] : [];
      case 'assistant.message': {
        const out: CliEvent[] = [];
        if (typeof data.model === 'string' && data.model) out.push({ type: 'model', model: data.model });
        if (typeof data.content === 'string' && data.content) out.push({ type: 'final', text: data.content });
        return out;
      }
      case 'session.model_change':
        return typeof data.newModel === 'string' && data.newModel ? [{ type: 'model', model: data.newModel }] : [];
      case 'model.call_start':
        return typeof data.model === 'string' && data.model ? [{ type: 'model', model: data.model }] : [];
      case 'model.call_finished':
        return typeof data.outcome === 'string' && data.outcome !== 'success' ? [failure(data, `The model call ended: ${data.outcome}.`)] : [];
      case 'session.usage_checkpoint':
        return usage(data);
      case 'result':
        return typeof line.exitCode === 'number' && line.exitCode !== 0 ? [cliError(`Copilot ended with exit code ${line.exitCode}.`)] : [];
      default:
        return type === 'error' || type.endsWith('.error') ? [failure(data, 'Copilot reported an error.')] : [];
    }
  });
}

function failure(data: Record<string, unknown>, fallback: string): CliEvent {
  const message = typeof data.message === 'string' && data.message ? data.message : typeof data.error === 'string' && data.error ? data.error : fallback;
  return cliError(message, typeof data.errorType === 'string' ? data.errorType : undefined);
}

function usage(data: Record<string, unknown>): CliEvent[] {
  const snapshot = isObject(data.accountingSnapshot) ? data.accountingSnapshot : null;
  const metrics = snapshot && isObject(snapshot.modelMetrics) ? snapshot.modelMetrics : null;
  if (!metrics) return [];
  let input = 0;
  let output = 0;
  let seen = false;
  for (const metric of Object.values(metrics)) {
    const used = isObject(metric) && isObject(metric.usage) ? metric.usage : null;
    if (!used || typeof used.inputTokens !== 'number') continue;
    seen = true;
    input += count(used.inputTokens);
    output += count(used.outputTokens);
  }
  return seen ? [{ type: 'usage', input, output }] : [];
}
