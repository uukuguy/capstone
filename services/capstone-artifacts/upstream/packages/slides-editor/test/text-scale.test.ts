import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { TEXT_SCALE_SCRIPT, readsTextScale } from '../src/lib/text-scale.ts';

const ANDROID = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36';
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1';

/** Runs the exported page's script against a stand-in page; returns the metas it added. */
function runScript(userAgent: string): { name: string; content: string }[] {
  const added: { name: string; content: string }[] = [];
  const page = { head: { appendChild: (meta: { name: string; content: string }) => added.push(meta) }, createElement: () => ({ name: '', content: '' }) };
  new Function('navigator', 'document', TEXT_SCALE_SCRIPT)({ userAgent }, page);
  return added;
}

describe('following the system text size on Android', () => {
  it('is asked for by Android browsers only', () => {
    assert.equal(readsTextScale(ANDROID), true);
    assert.equal(readsTextScale(IPHONE), false);
    assert.equal(readsTextScale('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5)'), false);
  });

  it('is added to an exported page on Android, and not elsewhere', () => {
    assert.deepEqual(runScript(ANDROID), [{ name: 'text-scale', content: 'scale' }]);
    assert.deepEqual(runScript(IPHONE), []);
  });
});
