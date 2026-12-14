import { test } from 'node:test';
import assert from 'node:assert/strict';
import { captionsTrackNames } from '../src/captions-file.ts';

test('saved captions are named for the film, and for each language when there are several', () => {
  assert.deepEqual(captionsTrackNames('Our shop', [{ subrip: 'x' }]), ['Our shop.srt']);
  assert.deepEqual(captionsTrackNames('Our shop', [{ lang: 'es', subrip: 'x' }]), ['Our shop.srt']);
  assert.deepEqual(captionsTrackNames('Our shop', [{ subrip: 'x' }, { lang: 'es', subrip: 'y' }]), ['Our shop.srt', 'Our shop.es.srt']);
});
