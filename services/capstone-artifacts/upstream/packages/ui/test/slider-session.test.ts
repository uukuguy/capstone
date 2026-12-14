import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { endsDrag, isContextClick, largeStepOf, sliderValueText } from '../src/slider-session.ts';

describe('a slider drag', () => {
  it('ends on a release or cancel of the pointer that started it only', () => {
    assert.equal(endsDrag({ type: 'pointerup', pointerId: 1 }, 1), true);
    assert.equal(endsDrag({ type: 'pointercancel', pointerId: 1 }, 1), true);
    assert.equal(endsDrag({ type: 'pointerup', pointerId: 2 }, 1), false);
    assert.equal(endsDrag({ type: 'pointercancel', pointerId: 2 }, 1), false);
  });

  it('ends on a touch end or cancel and when the window loses focus', () => {
    for (const type of ['touchend', 'touchcancel', 'blur']) assert.equal(endsDrag({ type }, 1), true, type);
    assert.equal(endsDrag({ type: 'pointermove', pointerId: 1 }, 1), false);
  });
});

describe('slider keys and reading', () => {
  it('moves ten steps with PageUp and PageDown', () => {
    assert.equal(largeStepOf(1), 10);
    assert.equal(largeStepOf(0.05), 0.5);
  });

  it('reads "Mixed" for different values, and a percentage in the language’s format', () => {
    assert.equal(sliderValueText(40, { mixed: true, unit: '%' }), 'Mixed');
    assert.equal(sliderValueText(40, { unit: '%', locale: 'en-US' }), '40%');
    assert.equal(sliderValueText(40, { unit: '%', locale: 'de-DE' }), '40\u00a0%');
    assert.equal(sliderValueText(12.5, { unit: '%', locale: 'en-US' }), '12.5%');
    assert.equal(sliderValueText(40), null);
  });
});

describe('a context click on a slider', () => {
  const press = (pointerType: string, ctrlKey = true, button = 0) => ({ pointerType, ctrlKey, button });

  it('is Control with the main button of a mouse on an Apple platform', () => {
    assert.equal(isContextClick(press('mouse'), true, 0), true);
    assert.equal(isContextClick(press('mouse'), true, 5), true);
    assert.equal(isContextClick(press('mouse', false), true, 0), false);
    assert.equal(isContextClick(press('mouse', true, 2), true, 0), false);
  });

  it('counts a pen only on a screen without touch', () => {
    assert.equal(isContextClick(press('pen'), true, 0), true);
    assert.equal(isContextClick(press('pen'), true, 5), false);
    assert.equal(isContextClick(press('touch'), true, 0), false);
  });

  it('is never one elsewhere, where Control with a click is a click', () => {
    assert.equal(isContextClick(press('mouse'), false, 0), false);
    assert.equal(isContextClick(press('pen'), false, 0), false);
  });
});
