/**
 * A source's key never leaves the gateway in a message (whole, or a piece of six or more characters from its start
 * or end), a refused key is said in fixed words, and a redirect is never followed by a round, the model list or the
 * Anthropic SDK: it fails with a message that asks for the final address.
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createKeyProvider, KEY_MASK, REDIRECT_MESSAGE, SampleFailure, scrubKey, testSource, type FetchLike, type RoundRequest } from '../src/index.ts';

const KEY = 'sk-test-ABCDEFGHIJKLMNOP1234';
const request: RoundRequest = { system: 's', turns: [{ role: 'user', content: 'hi' }], model: 'm', maxOutputTokens: 10 };

test('scrubKey takes out the key and any piece of 6+ characters from its start or end', () => {
  assert.equal(scrubKey(`bad key ${KEY}.`, KEY), `bad key ${KEY_MASK}.`);
  assert.equal(scrubKey('Incorrect API key provided: sk-test-AB****1234', KEY), `Incorrect API key provided: ${KEY_MASK}****1234`);
  assert.equal(scrubKey('ends in OP1234 here', KEY), `ends in ${KEY_MASK} here`);
  assert.equal(scrubKey('sk-te and 1234 are too short to mean it', KEY), 'sk-te and 1234 are too short to mean it');
  assert.equal(scrubKey('nothing', undefined), 'nothing');
});

for (const kind of ['openai', 'gemini', 'anthropic'] as const) {
  test(`${kind}: an error answer that repeats the key reaches no message; a refused key is said in fixed words`, async () => {
    const echo: FetchLike = async () => new Response(JSON.stringify({ error: { message: `Your key ${KEY} is out of credit; key begins sk-test-ABCD` } }), { status: 400, headers: { 'content-type': 'application/json' } });
    const provider = createKeyProvider(kind, { apiKey: KEY, baseUrl: 'https://models.example.com/v1', models: { default: 'm' }, label: 'Src', fetch: echo });
    await assert.rejects(provider.round(request, () => {}, new AbortController().signal), (error: SampleFailure) => {
      assert.ok(!error.message.includes('sk-test-ABCD'), error.message);
      assert.ok(!JSON.stringify(error.toJSON()).includes('ABCDEFG'));
      return true;
    });
    const refused: FetchLike = async () => new Response(JSON.stringify({ error: { message: `Incorrect API key provided: ${KEY}` } }), { status: 401, headers: { 'content-type': 'application/json' } });
    const again = createKeyProvider(kind, { apiKey: KEY, baseUrl: 'https://models.example.com/v1', models: { default: 'm' }, label: 'Src', fetch: refused });
    await assert.rejects(again.round(request, () => {}, new AbortController().signal), (error: SampleFailure) => error.code === 'session_expired' && error.message === 'Src refused the key. Check the key in the model settings.');
  });

  test(`${kind}: a redirect is not followed; the message asks for the final address`, async () => {
    const seen: RequestInit[] = [];
    const redirecting: FetchLike = async (_url, init) => {
      seen.push(init);
      return new Response(null, { status: 307, headers: { location: 'https://elsewhere.example.net/v1' } });
    };
    const provider = createKeyProvider(kind, { apiKey: KEY, baseUrl: 'https://models.example.com/v1', models: { default: 'm' }, label: 'Src', fetch: redirecting });
    await assert.rejects(provider.round(request, () => {}, new AbortController().signal), (error: SampleFailure) => error.code === 'upstream_error' && error.message === `Src ${REDIRECT_MESSAGE}`);
    assert.ok(seen.length >= 1 && seen.every((init) => init.redirect === 'manual'), 'every request says not to follow');
  });
}

test('models.test: the model list is not followed through a redirect either, and its messages carry no key', async () => {
  const seen: RequestInit[] = [];
  const redirecting: FetchLike = async (_url, init) => {
    seen.push(init);
    return new Response(null, { status: 301, headers: { location: 'https://elsewhere.example.net/models' } });
  };
  const result = await testSource({ kind: 'openai', baseUrl: 'https://models.example.com/v1', apiKey: KEY, models: {} as never }, { fetch: redirecting });
  assert.equal(result.ok, false);
  assert.match(result.message, /redirect/);
  assert.equal(seen[0]!.redirect, 'manual');
  const echo: FetchLike = async () => new Response(JSON.stringify({ error: { message: `no such key ${KEY}` } }), { status: 404 });
  const listed = await testSource({ kind: 'openai', baseUrl: 'https://models.example.com/v1', apiKey: KEY, models: {} as never }, { fetch: echo });
  assert.ok(!listed.message.includes('ABCDEFG'), listed.message);
});
