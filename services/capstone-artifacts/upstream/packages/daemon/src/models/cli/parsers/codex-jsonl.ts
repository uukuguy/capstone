/**
 * `output: "codex-jsonl"`: Codex's `codex exec --json`, as its non-interactive documentation describes it and a
 * captured run confirms.
 *
 * - `item.completed` with an `agent_message` item: a message in whole (`item.text`). Codex may write a few while it
 *   works; the last one is the answer, so nothing streams.
 * - `turn.completed`: `usage` with `input_tokens` (cached ones included) and `output_tokens`.
 * - `turn.failed` (`error.message`) is a failure. An `error` event (`message`) is one too, unless an answer comes
 *   after it (Codex also says so while it retries).
 *
 * The events do not name the model.
 */

import { cliError, count, isObject, jsonLines, type CliEvent, type CliOutputParser } from './common.ts';

export function codexJsonlParser(): CliOutputParser {
  let answer = '';
  let lastError: CliEvent | null = null;
  return jsonLines(
    (line) => {
      switch (line.type) {
        case 'item.completed': {
          const item = isObject(line.item) ? line.item : {};
          if (item.type === 'agent_message' && typeof item.text === 'string' && item.text) {
            answer = item.text;
            lastError = null;
          }
          return [];
        }
        case 'turn.completed': {
          const usage = isObject(line.usage) ? line.usage : null;
          return usage && typeof usage.input_tokens === 'number' ? [{ type: 'usage', input: count(usage.input_tokens), output: count(usage.output_tokens) }] : [];
        }
        case 'turn.failed': {
          const error = isObject(line.error) ? line.error : {};
          return [cliError(typeof error.message === 'string' && error.message ? error.message : 'Codex: the turn failed.')];
        }
        case 'error':
          lastError = cliError(typeof line.message === 'string' && line.message ? line.message : 'Codex reported an error.');
          return [];
        default:
          return [];
      }
    },
    () => (answer ? [{ type: 'final', text: answer }] : lastError ? [lastError] : []),
  );
}
