import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  WHOLE_VIEW,
  anchorShare,
  centredOn,
  edgeMovedTo,
  overviewKeyPan,
  keepView,
  mostZoom,
  pannedBy,
  revealed,
  rulerTicks,
  sliderShare,
  zoomAtShare,
  zoomViewBy,
  zoomedIn,
  zoomedOut,
} from '../src/timeline/view.ts';

describe('timeline view', () => {
  it('zooms in a step at a time around the playhead, and out to the whole film', () => {
    const one = zoomedIn(WHOLE_VIEW, 9, 0);
    assert.equal(one.zoom, 1.5);
    assert.equal(one.offset, 0, 'the playhead at the start stays at the left edge');
    const two = zoomedIn(one, 9, 0);
    assert.equal(two.zoom, 2.25);
    assert.equal(zoomedOut(two, 9, 0).zoom, 1.5);
    assert.deepEqual(zoomedOut(one, 9, 0), WHOLE_VIEW);
  });

  it('goes no further in than three seconds across', () => {
    assert.equal(mostZoom(9), 3);
    assert.equal(mostZoom(2), 1);
    assert.equal(zoomViewBy(WHOLE_VIEW, 9, 100, 0.5).zoom, 3);
    assert.deepEqual(zoomedIn(WHOLE_VIEW, 2, 1), WHOLE_VIEW);
  });

  it('keeps the window inside the film, and the moment under the anchor in place', () => {
    assert.deepEqual(keepView({ zoom: 2, offset: 8 }, 10), { zoom: 2, offset: 5 });
    assert.deepEqual(keepView({ zoom: 2, offset: -3 }, 10), { zoom: 2, offset: 0 });
    const view = zoomViewBy({ zoom: 1, offset: 0 }, 10, 2, 0.5);
    assert.deepEqual(view, { zoom: 2, offset: 2.5 });
    assert.equal(anchorShare(view, 10, 5), 0.5);
    assert.equal(anchorShare(view, 10, 9), 0.5, 'out of sight: the middle');
    assert.deepEqual(pannedBy(view, 10, 1), { zoom: 2, offset: 3.5 });
  });

  it('moves the slider on a log scale', () => {
    assert.equal(sliderShare(WHOLE_VIEW, 9), 0);
    assert.equal(sliderShare({ zoom: 3, offset: 0 }, 9), 1);
    assert.ok(Math.abs(zoomAtShare(0.5, 9) - Math.sqrt(3)) < 1e-9);
  });

  it('reveals a stretch that is out of sight', () => {
    const view = { zoom: 2, offset: 0 };
    assert.equal(revealed(view, 10, 1, 2), view);
    assert.deepEqual(revealed(view, 10, 6, 7), { zoom: 2, offset: 2 });
    assert.deepEqual(revealed({ zoom: 2, offset: 5 }, 10, 1, 2), { zoom: 2, offset: 1 });
  });

  it('marks the ruler so labels have room', () => {
    assert.deepEqual(rulerTicks(9, 450), { step: 1, ticks: [1, 2, 3, 4, 5, 6, 7, 8] });
    assert.equal(rulerTicks(60, 600).step, 5);
    assert.deepEqual(rulerTicks(0, 100).ticks, []);
  });
});

describe('filmstrip height', async () => {
  const { heightAfterKey, shownStripHeight, stripMost } = await import('../src/timeline/strip-height.ts');

  it('defaults to 44 px (20 for the short strip) and stays under 30% of the window, at most 240', () => {
    assert.equal(shownStripHeight(null, false, 900), 44);
    assert.equal(shownStripHeight(null, true, 900), 20);
    assert.equal(stripMost(500), 150);
    assert.equal(stripMost(2000), 240);
    assert.equal(stripMost(40), 20);
    assert.equal(shownStripHeight(220, false, 500), 150);
    assert.equal(shownStripHeight(5, false, 900), 20);
  });

  it('steps 8 px on the arrow keys, 32 on the page keys, and goes to the ends or back to the default', () => {
    assert.equal(heightAfterKey(44, 'ArrowUp', 240), 52);
    assert.equal(heightAfterKey(44, 'ArrowDown', 240), 36);
    assert.equal(heightAfterKey(44, 'PageUp', 240), 76);
    assert.equal(heightAfterKey(30, 'PageDown', 240), 20);
    assert.equal(heightAfterKey(236, 'ArrowUp', 240), 240);
    assert.equal(heightAfterKey(44, 'Home', 240), 20);
    assert.equal(heightAfterKey(44, 'End', 150), 150);
    assert.equal(heightAfterKey(90, 'Enter', 240), 'default');
    assert.equal(heightAfterKey(44, 'a', 240), null);
  });
});

describe('timeline overview', () => {
  it('centres the window where it is clicked, kept inside the film', () => {
    const view = { zoom: 2, offset: 0 };
    assert.deepEqual(centredOn(view, 12, 6), { zoom: 2, offset: 3 });
    assert.deepEqual(centredOn(view, 12, 11), { zoom: 2, offset: 6 }, 'not past the end');
    assert.deepEqual(centredOn(view, 12, 0.5), { zoom: 2, offset: 0 });
  });

  it('moves one edge of the window and zooms to fit, keeping three seconds at the least', () => {
    assert.deepEqual(edgeMovedTo('end', 2, 8, 12), { zoom: 2, offset: 2 });
    assert.deepEqual(edgeMovedTo('start', 8, 4, 12), { zoom: 3, offset: 4 });
    assert.deepEqual(edgeMovedTo('end', 2, 3, 12), { zoom: 4, offset: 2 }, 'three seconds across at the most zoom');
    assert.deepEqual(edgeMovedTo('start', 12, 0, 12), WHOLE_VIEW, 'the whole film again');
  });

  it('pans a tenth of the window an arrow, ten times that with Shift, a window a page, to either end with Home and End', () => {
    const view = { zoom: 2, offset: 2 };
    assert.equal(overviewKeyPan('ArrowRight', false, view, 12), 0.6);
    assert.equal(overviewKeyPan('ArrowLeft', true, view, 12), -6);
    assert.equal(overviewKeyPan('PageUp', false, view, 12), 6);
    assert.equal(overviewKeyPan('Home', false, view, 12), -12);
    assert.equal(overviewKeyPan('a', false, view, 12), null);
  });
});
