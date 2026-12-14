import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { DRAG_COVER_ATTRIBUTE, dragCover, type DragCoverEvent, type DragCoverLayer } from '../src/drag-cover.ts';

type Listener = (event: DragCoverEvent) => void;

class FakeLayer implements DragCoverLayer {
  attributes = new Map<string, string>();
  style = { cssText: '' };
  parent: FakeParent | null = null;
  get isConnected(): boolean {
    return this.parent !== null;
  }
  setAttribute(name: string, value: string): void {
    this.attributes.set(name, value);
  }
  remove(): void {
    this.parent = null;
  }
}

class FakeParent {
  readonly name: string;
  constructor(name: string) {
    this.name = name;
  }
  append(layer: FakeLayer): void {
    layer.parent = this;
  }
}

/** A document and window that keep their listeners, so a test can fire events. */
function page(fullscreen = false) {
  const listeners = new Map<string, Set<Listener>>();
  const view = {
    addEventListener(type: string, listener: Listener): void {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type)!.add(listener);
    },
    removeEventListener(type: string, listener: Listener): void {
      listeners.get(type)?.delete(listener);
    },
  };
  let layer: FakeLayer | null = null;
  const doc = {
    createElement: (): FakeLayer => (layer = new FakeLayer()),
    body: new FakeParent('body'),
    fullscreenElement: fullscreen ? new FakeParent('fullscreen') : null,
    defaultView: view,
  };
  const fire = (type: string, buttons?: number): void => {
    for (const listener of [...(listeners.get(type) ?? [])]) listener({ type, ...(buttons === undefined ? {} : { buttons }) });
  };
  return { doc, fire, layer: (): FakeLayer => layer!, listening: (): number => [...listeners.values()].reduce((n, set) => n + set.size, 0) };
}

describe('drag cover', () => {
  it('is a hidden, see-through layer with the resize cursor, put up once', () => {
    const { doc, layer } = page();
    const cover = dragCover(doc, 'col-resize');
    cover.show();
    cover.show();
    assert.equal(layer().parent?.name, 'body');
    assert.equal(layer().attributes.get(DRAG_COVER_ATTRIBUTE), '');
    assert.equal(layer().attributes.get('aria-hidden'), 'true');
    assert.match(layer().style.cssText, /position:fixed;inset:0;z-index:2147483647;background:transparent/);
    assert.match(layer().style.cssText, /cursor:col-resize$/);
  });

  it('goes inside the full-screen element in full screen', () => {
    const { doc, layer } = page(true);
    dragCover(doc, 'row-resize').show();
    assert.equal(layer().parent?.name, 'fullscreen');
  });

  it('comes down when hidden or when the window loses focus, and stops listening', () => {
    const { doc, fire, layer, listening } = page();
    const cover = dragCover(doc, 'col-resize');
    cover.show();
    cover.hide();
    assert.equal(layer().isConnected, false);
    assert.equal(listening(), 0);
    cover.show();
    fire('blur');
    assert.equal(layer().isConnected, false);
    assert.equal(listening(), 0);
  });

  it('comes down on a move with the button up, once a move with it down was seen', () => {
    const { doc, fire, layer } = page();
    const cover = dragCover(doc, 'col-resize');
    cover.show();
    fire('pointermove', 0);
    assert.equal(layer().isConnected, true, 'no button seen down yet');
    fire('pointermove', 1);
    fire('mousemove', 1);
    assert.equal(layer().isConnected, true);
    fire('mousemove', 0);
    assert.equal(layer().isConnected, false);
  });

  it('forgets the button of an earlier drag when put up again', () => {
    const { doc, fire, layer } = page();
    const cover = dragCover(doc, 'col-resize');
    cover.show();
    fire('pointermove', 1);
    cover.hide();
    cover.show();
    fire('pointermove', 0);
    assert.equal(layer().isConnected, true);
  });
});
