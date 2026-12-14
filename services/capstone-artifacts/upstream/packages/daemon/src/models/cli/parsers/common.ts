/**
 * What every output reader shares: the events it reports, the splitting of a byte stream into lines (a chunk may end
 * mid-line or mid-character), and how a message a command line printed about itself becomes a failure code.
 */

/** What a reader found in the output, in order. */
export type CliEvent =
  /** More of the answer's text, as it is written. */
  | { type: 'delta'; text: string }
  /** The whole answer, as the command line reports it at the end (used when nothing streamed). */
  | { type: 'final'; text: string }
  /** The model that answers. */
  | { type: 'model'; model: string }
  /** Token counts as the command line reports them (the latest replaces earlier ones). */
  | { type: 'usage'; input: number; output: number }
  /** How the answer ended, when it says. */
  | { type: 'stop'; stop: 'length' | 'refusal' }
  /** A failure the command line reported in its own output, in its own words. */
  | { type: 'error'; code: CliErrorCode; message: string; modelNotFound?: boolean };

/** The failure codes an in-band error maps onto. */
export type CliErrorCode = 'session_expired' | 'rate_limited' | 'upstream_error';

/** An output reader: bytes in as they arrive, events out. Pure apart from its own buffer. */
export interface CliOutputParser {
  push(chunk: Uint8Array): CliEvent[];
  /** The output ended. */
  end(): CliEvent[];
}

/** Longest line a reader keeps, in characters: a longer one is dropped (a runaway or a binary dump, not an event). */
export const MAX_LINE_CHARS = 8 * 1024 * 1024;

/** A reader of JSON lines: `onLine` gets each line that parses as a JSON object; other lines are skipped. */
export function jsonLines(onLine: (value: Record<string, unknown>) => CliEvent[], onEnd: () => CliEvent[] = () => []): CliOutputParser {
  const decoder = new TextDecoder();
  let buffer = '';
  let skipping = false;
  const take = (line: string): CliEvent[] => {
    const trimmed = line.trim();
    if (!trimmed.startsWith('{')) return [];
    let value: unknown;
    try {
      value = JSON.parse(trimmed);
    } catch {
      return [];
    }
    return value && typeof value === 'object' && !Array.isArray(value) ? onLine(value as Record<string, unknown>) : [];
  };
  const lines = (text: string): CliEvent[] => {
    const out: CliEvent[] = [];
    buffer += text;
    let at: number;
    while ((at = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, at);
      buffer = buffer.slice(at + 1);
      if (skipping) skipping = false;
      else out.push(...take(line));
    }
    if (buffer.length > MAX_LINE_CHARS) {
      buffer = '';
      skipping = true;
    }
    return out;
  };
  return {
    push: (chunk) => lines(decoder.decode(chunk, { stream: true })),
    end: () => {
      const out = lines(decoder.decode());
      if (buffer && !skipping) out.push(...take(buffer));
      buffer = '';
      return [...out, ...onEnd()];
    },
  };
}

const NOT_SIGNED_IN = /not (?:logged|signed) in|not authenticated|log ?in (?:again|required)|please (?:run \/?login|log ?in|sign in|authenticate)|\/login\b|authenticat(?:e|ion) (?:failed|required|error)|unauthori[sz]ed|invalid (?:api[ _-]?key|token|credentials?)|(?:oauth )?token (?:has )?expired|session expired|no credentials/i;
const LIMITED = /rate[ _-]?limit|usage limit|limit (?:reached|exceeded)|hit your (?:usage )?limit|out of (?:credits|quota)|quota|too many requests|\b429\b|premium requests?/i;
const NO_SUCH_MODEL = /model\b[^.\n]*\b(?:not found|does not exist|not exist|unknown|is not supported|not supported|not available|unavailable|invalid)|no such model|unknown model|invalid model|model_not_found|not a valid model/i;

/** The failure a command line's own message means: not signed in, a usage or rate limit, else any other failure. */
export function cliError(message: string, hint?: string): CliEvent & { type: 'error' } {
  const said = `${hint ?? ''} ${message}`;
  if (NOT_SIGNED_IN.test(said)) return { type: 'error', code: 'session_expired', message };
  if (LIMITED.test(said)) return { type: 'error', code: 'rate_limited', message };
  return NO_SUCH_MODEL.test(said) ? { type: 'error', code: 'upstream_error', message, modelNotFound: true } : { type: 'error', code: 'upstream_error', message };
}

export const isObject = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
export const count = (value: unknown): number => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0);

/** The text blocks of a message's `content` (a string, or `[{type: 'text', text}]`), joined. */
export function contentText(content: unknown): string {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.map((block) => (isObject(block) && (block.type === undefined || block.type === 'text') && typeof block.text === 'string' ? block.text : '')).join('');
}
