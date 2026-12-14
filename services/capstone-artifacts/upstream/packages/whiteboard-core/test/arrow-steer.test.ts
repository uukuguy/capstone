import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import { arrowLegHandles } from '../src/arrows/bend-drag.ts';
import { arrowGeometry, indexElementsById, planBoardArrows, type ElementLayoutBoxResolver } from '../src/arrows/layout.ts';
import type { RouteBox, RoutePoint } from '../src/arrows/routing.ts';
import { routeObstacles } from '../src/arrows/steer.ts';
import { normalizeElement } from '../src/normalize.ts';
import type { ArrowElement, BoardElement } from '../src/schema.ts';

/** Texts lay out 120 × 30 here; everything else takes its own box. */
const layoutBox: ElementLayoutBoxResolver = (element) =>
  element.type === 'text' ? { x: element.x, y: element.y, w: 120, h: 30 } : 'w' in element && 'h' in element ? { x: element.x, y: element.y, w: element.w, h: element.h } : undefined;

const item = (raw: Record<string, unknown>): BoardElement => {
  const element = normalizeElement(raw);
  assert.ok(element, JSON.stringify(raw));
  return element;
};
const block = (id: string, box: RouteBox) => item({ type: 'shape', id, kind: 'rect', ...box });
const start = block('a', { x: 0, y: 0, w: 100, h: 60 });
const end = block('b', { x: 400, y: 300, w: 100, h: 60 });
const arrow = (extra: Partial<ArrowElement> = {}) => item({ type: 'arrow', id: 'ar', from: 'a', to: 'b', ...extra });
/** On the usual route's middle leg (bottom of `a` to top of `b`, across at y 180). */
const wall = { x: 200, y: 140, w: 100, h: 80 };

const plan = (...elements: BoardElement[]) => {
  const board = indexElementsById([start, end, ...elements]);
  const stored = board.get('ar') as ArrowElement;
  return { sides: planBoardArrows(board, layoutBox).get('ar')?.sides, elbow: arrowGeometry(stored, board, layoutBox)?.elbow ?? [] };
};

const crosses = (elbow: readonly RoutePoint[], box: RouteBox): boolean =>
  elbow.slice(1).some(([x, y], index) => {
    const [px, py] = elbow[index]!;
    return Math.min(x, px) < box.x + box.w && Math.max(x, px) > box.x && Math.min(y, py) < box.y + box.h && Math.max(y, py) > box.y;
  });

describe('arrows around solid blocks', () => {
  it('keeps the usual sides when nothing is in the way', () => {
    const { sides, elbow } = plan(arrow());
    assert.equal(sides, undefined);
    assert.ok(crosses(elbow, wall), 'the usual route runs where the wall would be');
  });

  it('takes other sides around a solid block', () => {
    const { sides, elbow } = plan(arrow(), block('w', wall));
    assert.deepEqual(sides, ['right', 'top']);
    assert.ok(!crosses(elbow, wall), JSON.stringify(elbow));
    assert.equal(elbow.length, 3, 'one turn');
  });

  it('puts the leg handles of a rerouted arrow on its new legs', () => {
    const board = indexElementsById([start, end, arrow(), block('w', wall)]);
    const stored = board.get('ar') as ArrowElement;
    const line = arrowGeometry(stored, board, layoutBox);
    assert.ok(line?.elbow);
    for (const handle of arrowLegHandles(stored, line, board, layoutBox, undefined, 1, false)) {
      const [a, b] = [line.elbow[handle.leg]!, line.elbow[handle.leg + 1]!];
      assert.ok(handle.level ? Math.abs(handle.y - a[1]) < 1e-6 : Math.abs(handle.x - a[0]) < 1e-6, 'on its leg');
      assert.ok(Math.min(a[0], b[0]) <= handle.x && handle.x <= Math.max(a[0], b[0]) && Math.min(a[1], b[1]) <= handle.y && handle.y <= Math.max(a[1], b[1]));
    }
  });

  it('runs through texts, small items and sections', () => {
    assert.equal(plan(arrow(), item({ type: 'text', id: 't', x: 190, y: 165, text: 'In the way' })).sides, undefined);
    assert.equal(plan(arrow(), block('w', { x: 230, y: 160, w: 30, h: 30 })).sides, undefined);
    assert.equal(plan(arrow(), item({ type: 'container', id: 's', x: 150, y: 120, w: 200, h: 120, title: 'Area' })).sides, undefined);
  });

  it('ignores a block touching either end', () => {
    assert.equal(plan(arrow(), block('w', { x: 40, y: 50, w: 400, h: 140 })).sides, undefined);
  });

  it('keeps a pinned side and turns only the other one', () => {
    assert.deepEqual(plan(arrow({ fromSide: 'bottom' }), block('w', wall)).sides, ['bottom', 'left']);
  });

  it('leaves arrows with both sides pinned, or with a jog, as they are', () => {
    assert.equal(plan(arrow({ fromSide: 'bottom', toSide: 'top' }), block('w', wall)).sides, undefined);
    assert.equal(plan(arrow({ jog: 10 }), block('w', wall)).sides, undefined);
  });

  it('prefers a way around that also misses texts', () => {
    const note = item({ type: 'text', id: 't', x: 380, y: 100, text: 'On the right' });
    assert.deepEqual(plan(arrow(), block('w', wall), note).sides, ['bottom', 'left']);
  });

  it('counts blank texts, strokes and stickers as nothing', () => {
    const obstacles = routeObstacles(
      [item({ type: 'text', id: 't', x: 0, y: 0, text: '  ' }), item({ type: 'sticker', id: 'k', x: 0, y: 0, art: 'star' }), arrow()],
      (element) => layoutBox(element),
    );
    assert.deepEqual(obstacles, []);
  });
});
