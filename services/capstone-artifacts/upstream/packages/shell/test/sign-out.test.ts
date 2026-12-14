/** Signing out of a site forgets the account's model keys in this browser first, even when the host's sign-out fails. */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { signOutSteps, type SignOutSteps } from '../src/lib/sign-out.ts';

function steps(fetch: SignOutSteps['fetch']): SignOutSteps & { log: string[] } {
  const log: string[] = [];
  return {
    log,
    forgetKeys: (account) => void log.push(`forget ${account}`),
    fetch: async (url, init) => {
      log.push(`fetch ${url}`);
      return fetch(url, init);
    },
    accessLogout: async () => null,
    go: (target) => void log.push(`go ${target}`),
    failed: (message) => void log.push(`failed ${message}`),
  };
}

test('the keys go before the request, and still go when it fails or cannot be sent', async () => {
  const ok = steps(async () => new Response('{}', { status: 200 }));
  await signOutSteps('/out', 'usr_ada', ok);
  assert.deepEqual(ok.log, ['forget usr_ada', 'fetch /out', 'go null']);
  const down = steps(async () => {
    throw new TypeError('Failed to fetch');
  });
  await signOutSteps('/out', 'usr_ada', down);
  assert.deepEqual(down.log, ['forget usr_ada', 'fetch /out', 'failed Failed to fetch']);
  const refused = steps(async () => new Response('{}', { status: 500 }));
  await signOutSteps('/out', 'usr_ada', refused);
  assert.deepEqual(refused.log, ['forget usr_ada', 'fetch /out', 'failed HTTP 500']);
  const anonymous = steps(async () => new Response('{}', { status: 401 }));
  await signOutSteps('/out', undefined, anonymous);
  assert.deepEqual(anonymous.log, ['fetch /out', 'go null']);
});
