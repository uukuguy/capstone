import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { fixPrompt, fixPromptOwner, slideErrors } from '../src/lib/fix-prompt.ts';

const slides = {
  a: { held: 'Unclosed <div>', diagnostics: [{ level: 'error' as const, line: 4, message: 'Unclosed <div>' }, { level: 'warning' as const, message: 'Wide' }] },
  b: { held: 'The file is too large', diagnostics: [] },
  c: { diagnostics: [] },
};

describe('the request to fix held slides', () => {
  it('takes each slide’s errors, or the reason it is held', () => {
    assert.deepEqual(slideErrors(slides, ['a', 'b', 'c', 'gone']), [
      { slide: 'a', messages: ['line 4: Unclosed <div>'] },
      { slide: 'b', messages: ['The file is too large'] },
    ]);
  });

  it('names the files and fences the errors', () => {
    const text = fixPrompt(slideErrors(slides, ['a']));
    assert.match(text, /^Fix the errors that hold project\/slides\/a\.html read-only\.\n\n/);
    assert.match(text, /line 4: Unclosed <div>/);
    assert.notEqual(text.indexOf('slide errors'), -1);
  });

  it('belongs to the slide and its errors as they were', () => {
    const owner = fixPromptOwner('a', slides.a);
    assert.equal(fixPromptOwner('a', { ...slides.a, diagnostics: [...slides.a.diagnostics] }), owner);
    assert.notEqual(fixPromptOwner('b', slides.a), owner);
    assert.notEqual(fixPromptOwner('a', { ...slides.a, diagnostics: [{ level: 'error', line: 5, message: 'Unclosed <div>' }] }), owner);
    assert.notEqual(fixPromptOwner('a', { ...slides.a, held: 'Other' }), owner);
  });
});
