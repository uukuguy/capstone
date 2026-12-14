/**
 * `output: "claude-stream-json"`: Claude Code's `-p --output-format stream-json --include-partial-messages --verbose`.
 *
 * - `stream_event` lines carry the Messages API's own stream: `content_block_delta` with a `text_delta` is the text as
 *   it is written; `message_start` names the model; `message_delta` says how it stopped (`max_tokens`, `refusal`).
 * - `system` `init` names the model too; `assistant` is the whole message (its `error`, when set, is a failure).
 * - `result` ends the run: `result` is the whole answer, `usage` the tokens (input counted with the cache's reads and
 *   writes), `is_error` an error in its own words (`result`, or `errors`).
 * - `rate_limit_event` with `status: "rejected"`: the person's plan is out of its limit.
 *
 * Only the top-level conversation counts (`parent_tool_use_id` null): a subagent's text is not the answer.
 */

import { cliError, contentText, count, isObject, jsonLines, type CliEvent, type CliOutputParser } from './common.ts';

export function claudeStreamJsonParser(): CliOutputParser {
  return jsonLines((line) => {
    if (line.parent_tool_use_id) return [];
    switch (line.type) {
      case 'stream_event':
        return streamEvent(line.event);
      case 'system':
        return line.subtype === 'init' && typeof line.model === 'string' && line.model ? [{ type: 'model', model: line.model }] : [];
      case 'assistant': {
        const message = isObject(line.message) ? line.message : {};
        if (typeof line.error === 'string' && line.error) return [cliError(contentText(message.content) || line.error, line.error)];
        return typeof message.model === 'string' && message.model ? [{ type: 'model', model: message.model }] : [];
      }
      case 'rate_limit_event': {
        const info = isObject(line.rate_limit_info) ? line.rate_limit_info : {};
        if (info.status !== 'rejected') return [];
        const type = typeof info.rateLimitType === 'string' ? ` (${info.rateLimitType})` : '';
        return [{ type: 'error', code: 'rate_limited', message: `The plan's usage limit is reached${type}.` }];
      }
      case 'result':
        return result(line);
      default:
        return [];
    }
  });
}

function streamEvent(event: unknown): CliEvent[] {
  if (!isObject(event)) return [];
  if (event.type === 'content_block_delta' && isObject(event.delta) && event.delta.type === 'text_delta' && typeof event.delta.text === 'string') {
    return event.delta.text ? [{ type: 'delta', text: event.delta.text }] : [];
  }
  if (event.type === 'message_start' && isObject(event.message) && typeof event.message.model === 'string' && event.message.model) {
    return [{ type: 'model', model: event.message.model }];
  }
  if (event.type === 'message_delta' && isObject(event.delta)) {
    if (event.delta.stop_reason === 'max_tokens') return [{ type: 'stop', stop: 'length' }];
    if (event.delta.stop_reason === 'refusal') return [{ type: 'stop', stop: 'refusal' }];
  }
  return [];
}

function result(line: Record<string, unknown>): CliEvent[] {
  const out: CliEvent[] = [];
  const usage = isObject(line.usage) ? line.usage : null;
  if (usage && typeof usage.input_tokens === 'number') {
    out.push({
      type: 'usage',
      input: count(usage.input_tokens) + count(usage.cache_creation_input_tokens) + count(usage.cache_read_input_tokens),
      output: count(usage.output_tokens),
    });
  }
  const models = isObject(line.modelUsage) ? Object.keys(line.modelUsage) : [];
  if (models.length === 1) out.push({ type: 'model', model: models[0]! });
  const text = typeof line.result === 'string' ? line.result : '';
  if (line.is_error === true) {
    const errors = Array.isArray(line.errors) ? line.errors.filter((e): e is string => typeof e === 'string') : [];
    const message = text || errors.join(' ') || `Claude Code ended with ${typeof line.subtype === 'string' ? line.subtype : 'an error'}.`;
    out.push(cliError(message, typeof line.api_error_status === 'number' ? String(line.api_error_status) : undefined));
  } else if (text) out.push({ type: 'final', text });
  return out;
}
