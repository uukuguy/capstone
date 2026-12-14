/** `output: "text"`: standard output is the answer, handed on as it arrives. No model, usage or in-band errors. */

import type { CliOutputParser } from './common.ts';

export function textParser(): CliOutputParser {
  const decoder = new TextDecoder();
  return {
    push: (chunk) => {
      const text = decoder.decode(chunk, { stream: true });
      return text ? [{ type: 'delta', text }] : [];
    },
    end: () => {
      const text = decoder.decode();
      return text ? [{ type: 'delta', text }] : [];
    },
  };
}
