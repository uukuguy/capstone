import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isHostToStage, isStageToHost } from '../src/protocol.ts';
import { coversFrame, inFilmPixels, opaqueColor } from '../src/runtime/snapshot/lift.ts';

test('a backdrop is taken out only where it covers the whole frame', () => {
  assert.equal(coversFrame({ x: 0, y: 0, w: 1920, h: 1080 }, 1920, 1080), true);
  assert.equal(coversFrame({ x: -40, y: -20, w: 2000, h: 1120 }, 1920, 1080), true);
  assert.equal(coversFrame({ x: 0.004, y: 0, w: 1919.996, h: 1080 }, 1920, 1080), true);
  assert.equal(coversFrame({ x: 1, y: 0, w: 1919, h: 1080 }, 1920, 1080), false);
  assert.equal(coversFrame({ x: 0, y: 0, w: 1920, h: 1000 }, 1920, 1080), false);
  assert.equal(coversFrame({ x: 0, y: 0, w: 0, h: 0 }, 0, 0), false);
});

test('a box on screen is read in the film’s pixels, however the stage is shown', () => {
  // The stage shown at half its size, 100 px in.
  assert.deepEqual(inFilmPixels({ x: 100, y: 50, width: 960, height: 540 }, { x: 100, y: 50, width: 960, height: 540 }, 1920), { x: 0, y: 0, w: 1920, h: 1080 });
  assert.deepEqual(inFilmPixels({ x: 90, y: 50, width: 980, height: 540 }, { x: 100, y: 50, width: 960, height: 540 }, 1920), { x: -20, y: 0, w: 1960, h: 1080 });
  assert.equal(inFilmPixels({ x: 0, y: 0, width: 10, height: 10 }, { x: 0, y: 0, width: 0, height: 0 }, 1920), null);
});

test('only a color with no transparency hides what is under a backdrop', () => {
  assert.equal(opaqueColor('rgb(243, 227, 207)'), true);
  assert.equal(opaqueColor('rgba(243, 227, 207, 1)'), true);
  assert.equal(opaqueColor('rgb(243 227 207 / 100%)'), true);
  assert.equal(opaqueColor('rgba(243, 227, 207, 0.5)'), false);
  assert.equal(opaqueColor('rgb(243 227 207 / 0.99)'), false);
  assert.equal(opaqueColor('rgba(0, 0, 0, 0)'), false);
  assert.equal(opaqueColor('transparent'), false);
  assert.equal(opaqueColor('color(display-p3 1 0 0)'), false);
});

test('a frame request may ask for the backdrop to be lifted, and its answer carries only a picture as the one lifted', () => {
  const ask = { type: 'frame', seq: 2, t: 1, scale: 1, smallMedia: false, readFx: true, smooth: false };
  assert.equal(isHostToStage({ ...ask, lift: true }), true);
  assert.equal(isHostToStage(ask), true);
  assert.equal(isHostToStage({ ...ask, lift: 'yes' }), false);
  const answer = { type: 'frame', seq: 2, t: 1, svg: '<svg/>', pw: 1920, ph: 1080, ms: 20 };
  assert.equal(isStageToHost(answer), true);
  assert.equal(isStageToHost({ ...answer, under: { width: 1920, height: 1080 } }), false);
});
