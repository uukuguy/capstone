/** The zoom tool held on Z: its steps, what counts as a drag, its key, and where clicks and drags leave the camera. */

import assert from 'node:assert/strict';
import { beforeEach, describe, it } from 'node:test';
import { MAX_ZOOM, MIN_ZOOM } from '../src/lib/camera.ts';
import { isZoomToolBox, isZoomToolKey, zoomToolStep, type ZoomToolKey } from '../src/lib/zoom-tool.ts';
import { onAnnouncement } from '../src/services/announce.ts';
import { sheetDown, sheetLost, sheetMove, sheetUp, zoomToolClick, zoomToolDragBox, zoomToolFrame } from '../src/services/zoom-tool.ts';
import { useZoomTool } from '../src/state/zoom-tool.ts';
import { useCamera } from '../src/state/camera.ts';

const key = (overrides: Partial<ZoomToolKey> = {}): ZoomToolKey => ({ key: 'z', code: 'KeyZ', metaKey: false, ctrlKey: false, shiftKey: false, ...overrides });

describe('zoom tool steps', () => {
  it('passes over the in-between zooms going in', () => {
    const seen: number[] = [];
    for (let zoom = 0.5; zoom < MAX_ZOOM; ) seen.push((zoom = zoomToolStep(zoom, 1, MIN_ZOOM, MAX_ZOOM)));
    assert.deepEqual(seen, [1, 2, 4, 8]);
  });

  it('passes over them going out, down to the smallest zoom', () => {
    const seen: number[] = [];
    for (let zoom = 8; zoom > MIN_ZOOM; ) seen.push((zoom = zoomToolStep(zoom, -1, MIN_ZOOM, MAX_ZOOM)));
    assert.deepEqual(seen, [4, 2, 1, 0.5, 0.25, 0.1, MIN_ZOOM]);
  });

  it('goes from an odd zoom to the next kept step', () => {
    assert.equal(zoomToolStep(0.8, 1, MIN_ZOOM, MAX_ZOOM), 1);
    assert.equal(zoomToolStep(1.4, 1, MIN_ZOOM, MAX_ZOOM), 2);
    assert.equal(zoomToolStep(1.4, -1, MIN_ZOOM, MAX_ZOOM), 1);
  });
});

describe('zoom tool drags', () => {
  it('counts a box 16 screen pixels across as a drag, smaller as a click', () => {
    assert.equal(isZoomToolBox({ x: 0, y: 0, w: 16, h: 2 }, 1), true);
    assert.equal(isZoomToolBox({ x: 0, y: 0, w: 15, h: 15 }, 1), false);
    assert.equal(isZoomToolBox({ x: 0, y: 0, w: 8, h: 8 }, 2), true);
  });
});

describe('the zoom tool key', () => {
  it('is Z, also with ⌥, while single-letter keys are on', () => {
    assert.equal(isZoomToolKey(key(), true), true);
    assert.equal(isZoomToolKey(key({ key: 'Z' }), true), true);
    assert.equal(isZoomToolKey(key({ key: 'Ω' }), true), true, '⌥Z on a Mac types Ω');
    assert.equal(isZoomToolKey(key(), false), false);
  });

  it('is not ⌘Z, Ctrl+Z or ⇧Z', () => {
    assert.equal(isZoomToolKey(key({ metaKey: true }), true), false);
    assert.equal(isZoomToolKey(key({ ctrlKey: true }), true), false);
    assert.equal(isZoomToolKey(key({ shiftKey: true }), true), false);
  });

  it('follows the letter typed on Latin layouts and the key on others', () => {
    assert.equal(isZoomToolKey(key({ key: 'w', code: 'KeyZ' }), true), false, 'AZERTY: this key types W');
    assert.equal(isZoomToolKey(key({ key: 'z', code: 'KeyW' }), true), true);
    assert.equal(isZoomToolKey(key({ key: 'я', code: 'KeyZ' }), true), true);
  });
});

describe('zooming with the tool', () => {
  beforeEach(() => {
    useCamera.setState({ camera: { x: 0, y: 0, zoom: 1 }, width: 1000, height: 800, insets: { top: 0, right: 0, bottom: 0, left: 0 } });
  });

  it('zooms a click in a step around the pointer, and out with ⌥', () => {
    zoomToolClick({ x: 200, y: 100 }, false);
    assert.deepEqual(useCamera.getState().camera, { x: 100, y: 50, zoom: 2 });
    zoomToolClick({ x: 200, y: 100 }, true);
    zoomToolClick({ x: 200, y: 100 }, true);
    const { camera } = useCamera.getState();
    assert.equal(camera.zoom, 0.5);
    assert.deepEqual({ x: camera.x + 200 / camera.zoom, y: camera.y + 100 / camera.zoom }, { x: 200, y: 100 }, 'the board point under the pointer stays');
  });

  it('shows a dragged box, past 100% when it is small', () => {
    zoomToolFrame({ x: 100, y: 100, w: 100, h: 50 });
    const { camera, width, height } = useCamera.getState();
    assert.ok(camera.zoom > 1 && camera.zoom <= MAX_ZOOM, String(camera.zoom));
    assert.ok(Math.abs(camera.x + width / 2 / camera.zoom - 150) < 1e-6 && Math.abs(camera.y + height / 2 / camera.zoom - 125) < 1e-6, 'centered on the box');
  });

  it('says the new zoom', () => {
    const said: string[] = [];
    const stop = onAnnouncement((message) => said.push(message));
    zoomToolClick({ x: 0, y: 0 }, false);
    stop();
    assert.deepEqual(said, ['Zoom 200%']);
  });
});

describe('pressing on the sheet', () => {
  const pointer = (x: number, y: number, altKey = false) => ({ pointerId: 7, at: { x, y }, altKey });
  beforeEach(() => {
    useCamera.setState({ camera: { x: 0, y: 0, zoom: 1 }, width: 1000, height: 800, insets: { top: 0, right: 0, bottom: 0, left: 0 } });
    useZoomTool.setState({ held: true, out: false, drag: null });
  });

  it('takes a short press as a click', () => {
    sheetDown(pointer(200, 100));
    sheetMove(pointer(205, 104), true);
    assert.equal(zoomToolDragBox(), undefined, 'too small to show');
    sheetUp(pointer(205, 104));
    assert.equal(useCamera.getState().camera.zoom, 2);
    assert.equal(useZoomTool.getState().drag, null);
  });

  it('shows the box of a drag, whichever way it went, and zooms to it', () => {
    sheetDown(pointer(500, 300));
    sheetMove(pointer(300, 200), true);
    assert.deepEqual(zoomToolDragBox(), { x: 300, y: 200, w: 200, h: 100 });
    sheetUp(pointer(300, 200));
    const { camera } = useCamera.getState();
    assert.ok(camera.zoom > 2, String(camera.zoom));
  });

  it('turns a drag into a step out when ⌥ is down at the end', () => {
    sheetDown(pointer(500, 300));
    sheetMove(pointer(300, 200, true), true);
    assert.equal(zoomToolDragBox(), undefined, 'no box while ⌥ is down');
    sheetUp(pointer(300, 200, true));
    assert.equal(useCamera.getState().camera.zoom, 0.5);
  });

  it('drops the drag when the button is no longer down or the pointer is lost', () => {
    sheetDown(pointer(500, 300));
    sheetMove(pointer(300, 200), false);
    assert.equal(useZoomTool.getState().drag, null);
    sheetDown(pointer(500, 300));
    sheetLost(7);
    assert.equal(useZoomTool.getState().drag, null);
    sheetUp(pointer(300, 200));
    assert.equal(useCamera.getState().camera.zoom, 1, 'nothing happens without a drag');
  });
});
