import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { failureTone, troubleToast } from '../src/toast-tone.ts';

describe('failure and warning toasts', () => {
  it('signs a failure as an error, unless it stays until dismissed', () => {
    assert.equal(failureTone(), 'error');
    assert.equal(failureTone(6000), 'error');
    assert.equal(failureTone(0), 'warning');
  });

  it('takes one line as the title and keeps the usual time when none is given', () => {
    assert.deepEqual(troubleToast('Could not copy link', 'error'), { title: 'Could not copy link', type: 'error' });
  });

  it('carries a description and a duration through', () => {
    assert.deepEqual(troubleToast({ title: 'Not saved', description: 'Try again.' }, 'warning', 12000), {
      title: 'Not saved',
      description: 'Try again.',
      type: 'warning',
      timeout: 12000,
    });
    assert.deepEqual(troubleToast('Kept', 'warning', 0), { title: 'Kept', type: 'warning', timeout: 0 });
  });
});
