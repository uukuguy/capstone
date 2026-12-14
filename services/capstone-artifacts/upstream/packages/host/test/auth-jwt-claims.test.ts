import assert from 'node:assert/strict';
import { test } from 'node:test';
import { audienceOf, JWT_SKEW_SECONDS, sameIssuer, timeClaimsProblem, trimSlash } from '../src/core/auth/jwt.ts';

const NOW = 1_800_000_000;

test('audienceOf takes a string or an array of strings, and nothing else', () => {
  assert.deepEqual(audienceOf({ aud: 'client' }), ['client']);
  assert.deepEqual(audienceOf({ aud: ['a', 'b'] }), ['a', 'b']);
  assert.deepEqual(audienceOf({ aud: [] }), []);
  assert.deepEqual(audienceOf({ aud: ['a', 7] }), []);
  assert.deepEqual(audienceOf({ aud: ['a', null] }), []);
  assert.deepEqual(audienceOf({ aud: 42 }), []);
  assert.deepEqual(audienceOf({ aud: { a: 1 } }), []);
  assert.deepEqual(audienceOf({}), []);
});

test('timeClaimsProblem: exp must be a finite number, not past the leeway', () => {
  assert.equal(JWT_SKEW_SECONDS, 60);
  assert.equal(timeClaimsProblem({}, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: String(NOW + 3600) }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: null }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: Number.NaN }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: Number.POSITIVE_INFINITY }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: NOW + 3600 }, NOW), null);
  // Inside the leeway: expired 59 s ago still passes; 60 s ago does not.
  assert.equal(timeClaimsProblem({ exp: NOW - JWT_SKEW_SECONDS + 1 }, NOW), null);
  assert.equal(timeClaimsProblem({ exp: NOW - JWT_SKEW_SECONDS }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: NOW - 3600 }, NOW), 'expired');
});

test('timeClaimsProblem: nbf, when present, must be a finite number not beyond the leeway', () => {
  const exp = NOW + 3600;
  assert.equal(timeClaimsProblem({ exp }, NOW), null);
  assert.equal(timeClaimsProblem({ exp, nbf: NOW - 10 }, NOW), null);
  assert.equal(timeClaimsProblem({ exp, nbf: String(NOW) }, NOW), 'not yet valid');
  assert.equal(timeClaimsProblem({ exp, nbf: null }, NOW), 'not yet valid');
  assert.equal(timeClaimsProblem({ exp, nbf: Number.NaN }, NOW), 'not yet valid');
  assert.equal(timeClaimsProblem({ exp, nbf: Number.NEGATIVE_INFINITY }, NOW), 'not yet valid');
  assert.equal(timeClaimsProblem({ exp, nbf: NOW + JWT_SKEW_SECONDS }, NOW), null);
  assert.equal(timeClaimsProblem({ exp, nbf: NOW + JWT_SKEW_SECONDS + 1 }, NOW), 'not yet valid');
});

test('timeClaimsProblem checks exp before nbf and takes another leeway', () => {
  assert.equal(timeClaimsProblem({ exp: NOW - 3600, nbf: NOW + 3600 }, NOW), 'expired');
  assert.equal(timeClaimsProblem({ exp: NOW - 1 }, NOW, 0), 'expired');
  assert.equal(timeClaimsProblem({ exp: NOW + 1, nbf: NOW + 1 }, NOW, 0), 'not yet valid');
});

test('sameIssuer compares issuers without trailing slashes', () => {
  assert.equal(sameIssuer('https://idp.test/realm', 'https://idp.test/realm'), true);
  assert.equal(sameIssuer('https://idp.test/realm/', 'https://idp.test/realm'), true);
  assert.equal(sameIssuer('https://idp.test/realm', 'https://idp.test/realm//'), true);
  assert.equal(sameIssuer('https://idp.test/other', 'https://idp.test/realm'), false);
  assert.equal(sameIssuer('https://idp.test/realm/x', 'https://idp.test/realm'), false);
  assert.equal(sameIssuer(undefined, 'https://idp.test/realm'), false);
  assert.equal(sameIssuer(42, 'https://idp.test/realm'), false);
  assert.equal(sameIssuer(['https://idp.test/realm'], 'https://idp.test/realm'), false);
  assert.equal(trimSlash('https://team.cloudflareaccess.com///'), 'https://team.cloudflareaccess.com');
});
