import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isHostToStage, isStageToHost } from '../src/protocol.ts';
import { pointIn, seatHolders } from '../src/runtime/laid/layer.ts';

const record = {
  items: [{ id: 'abc123', kind: 'shape', shape: 'rect', ink: 'accent', scene: 'intro', at: 0, dur: 2, box: { x: 0.1, y: 0.1, w: 0.2, h: 0.2 } }],
  mutes: [{ scene: 'intro', asset: 'clip' }],
};

test('a laid record tried on the stage is taken in its own shape, or none', () => {
  assert.ok(isHostToStage({ type: 'laid', record }));
  assert.ok(isHostToStage({ type: 'laid', record: null }));
  assert.ok(!isHostToStage({ type: 'laid', record: { items: [{ ...record.items[0], kind: 'banner' }], mutes: [] } }));
  assert.ok(!isHostToStage({ type: 'laid', record: { items: [], mutes: [{ scene: 'intro' }] } }));
  assert.ok(!isHostToStage({ type: 'laid' }));
});

test('the clips sound the stage reports is checked', () => {
  const use = { name: 'clip', level: 1, loop: false, at: 0, dur: 2, second: 0, rate: 1 };
  assert.ok(isStageToHost({ type: 'clip-sound', own: [use] }));
  assert.ok(isStageToHost({ type: 'clip-sound', own: [] }));
  assert.ok(!isStageToHost({ type: 'clip-sound', own: [{ ...use, level: 'loud' }] }));
  assert.ok(!isStageToHost({ type: 'clip-sound' }));
});

test('a line end is found on its box by compass point', () => {
  assert.deepEqual(pointIn('w', 100, 40), [0, 20]);
  assert.deepEqual(pointIn('se', 100, 40), [100, 40]);
  assert.deepEqual(pointIn('n', 100, 40), [50, 0]);
});

/** Just enough of an element for seating the holders among a stage's children. */
class Child {
  parentNode: Child | null = null;
  readonly children: Child[] = [];
  readonly name: string;
  readonly attribute: string;
  readonly classList: { contains: (name: string) => boolean };
  constructor(name: string, attribute = '') {
    this.name = name;
    this.attribute = attribute;
    this.classList = { contains: (want) => want === name };
  }
  get nextElementSibling(): Child | null {
    const list = this.parentNode?.children ?? [];
    return list[list.indexOf(this) + 1] ?? null;
  }
  get previousElementSibling(): Child | null {
    const list = this.parentNode?.children ?? [];
    return list[list.indexOf(this) - 1] ?? null;
  }
  get lastElementChild(): Child | null {
    return this.children.at(-1) ?? null;
  }
  insertBefore(node: Child, before: Child | null): void {
    if (node.parentNode !== null) node.parentNode.children.splice(node.parentNode.children.indexOf(node), 1);
    node.parentNode = this;
    const index = before === null ? this.children.length : this.children.indexOf(before);
    this.children.splice(index, 0, node);
  }
  querySelector(selector: string): Child | null {
    return this.children.find((child) => child.attribute !== '' && selector.includes(child.attribute)) ?? null;
  }
}

function stageOf(...names: string[]): { stage: Child; back: Child; front: Child; order: () => string } {
  const stage = new Child('stage');
  for (const name of names) {
    const attribute = name === 'held' ? 'data-film-held' : name === 'title' ? 'data-film-title' : '';
    stage.insertBefore(new Child(name === 'caption' ? 'film-caption' : name, attribute), null);
  }
  const back = new Child('back');
  const front = new Child('front');
  return { stage, back, front, order: () => stage.children.map((child) => child.name).join(' ') };
}

const seat = (s: ReturnType<typeof stageOf>): void => seatHolders(s.stage, s.back, s.front);

test('laid holders stand under the captions, the back one under a person\'s titles and the front one over them', () => {
  const plain = stageOf('film', 'caption');
  seat(plain);
  assert.equal(plain.order(), 'film back front film-caption');
  const titled = stageOf('film', 'title', 'caption');
  seat(titled);
  assert.equal(titled.order(), 'film back title front film-caption');
  seat(titled);
  assert.equal(titled.order(), 'film back title front film-caption');
});

test('while a scene comes on, the holders lie over the held picture of the scene before', () => {
  const entering = stageOf('film', 'title', 'held', 'caption');
  seat(entering);
  assert.equal(entering.order(), 'film title held back front film-caption');
});
