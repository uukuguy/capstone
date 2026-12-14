/**
 * `output: "cursor-stream-json"`: Cursor's `cursor-agent -p --output-format stream-json --stream-partial-output`, as
 * its output-format reference describes it and a captured run confirms.
 *
 * - `system` `init` names the model (`model`, its display name).
 * - `assistant` with `timestamp_ms` and no `model_call_id` is new text (a delta); with `model_call_id` it is the text
 *   so far, flushed before a tool call, and without `timestamp_ms` the whole message at the end of the turn: both are
 *   repeats, kept only as the final text in case nothing streamed (without `--stream-partial-output` every
 *   `assistant` line is a whole message).
 * - `thinking` lines are the model's reasoning, never the answer, and are skipped.
 * - `result` ends a good run: `result` is the whole answer, `usage` the tokens when the version reports them
 *   (`inputTokens` and `outputTokens`, as Cursor counts them); `is_error: true` is a failure in its words.
 *
 * A failure (not signed in, a team policy, an untrusted folder) goes to standard error with a non-zero exit, which the
 * source reads.
 */

import { cliError, contentText, count, isObject, jsonLines, type CliEvent, type CliOutputParser } from './common.ts';

export function cursorStreamJsonParser(): CliOutputParser {
  let whole = '';
  return jsonLines(
    (line) => {
      switch (line.type) {
        case 'system':
          return line.subtype === 'init' && typeof line.model === 'string' && line.model ? [{ type: 'model', model: line.model }] : [];
        case 'assistant': {
          const text = contentText(isObject(line.message) ? line.message.content : undefined);
          if (!text) return [];
          if (line.timestamp_ms !== undefined && line.model_call_id === undefined) return [{ type: 'delta', text }];
          if (line.timestamp_ms === undefined) whole += text;
          return [];
        }
        case 'result': {
          const text = typeof line.result === 'string' ? line.result : '';
          if (line.is_error === true || (typeof line.subtype === 'string' && line.subtype !== 'success')) {
            return [cliError(text || `Cursor ended with ${typeof line.subtype === 'string' ? line.subtype : 'an error'}.`)];
          }
          const out: CliEvent[] = [];
          const usage = isObject(line.usage) ? line.usage : null;
          if (usage && typeof usage.inputTokens === 'number') {
            out.push({ type: 'usage', input: count(usage.inputTokens), output: count(usage.outputTokens) });
          }
          if (text) {
            out.push({ type: 'final', text });
            whole = '';
          }
          return out;
        }
        case 'error':
          return [cliError(typeof line.message === 'string' ? line.message : 'Cursor reported an error.')];
        default:
          return [];
      }
    },
    () => (whole ? [{ type: 'final', text: whole }] : []),
  );
}
