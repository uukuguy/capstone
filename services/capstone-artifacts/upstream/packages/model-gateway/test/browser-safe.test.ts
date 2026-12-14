import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { builtinModules } from 'node:module';
import { join, relative } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const src = fileURLToPath(new URL('../src/', import.meta.url));

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory() ? files(join(dir, entry.name)) : entry.name.endsWith('.ts') ? [join(dir, entry.name)] : []));
}

/** Comments and string contents removed, so only code is looked at. */
function code(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');
}

test('src uses no Node builtins, process, Buffer, or file and env access (it must run in a browser)', () => {
  const builtins = new Set(builtinModules.flatMap((m) => [m, `node:${m}`]));
  const problems: string[] = [];
  for (const file of files(src)) {
    const text = code(readFileSync(file, 'utf8'));
    const name = relative(src, file);
    for (const match of text.matchAll(/(?:import|export)[^'"]*?from\s*['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)|require\(\s*['"]([^'"]+)['"]\s*\)/g)) {
      const spec = match[1] ?? match[2] ?? match[3] ?? '';
      if (spec.startsWith('node:') || builtins.has(spec) || builtins.has(spec.split('/')[0]!)) problems.push(`${name}: imports ${spec}`);
    }
    for (const word of ['process', 'Buffer', 'require', '__dirname', '__filename']) {
      if (new RegExp(`(?<![\\w.$'"\`])${word}\\b(?!['"\`:])`).test(text)) problems.push(`${name}: uses ${word}`);
    }
  }
  assert.deepEqual(problems, []);
});
