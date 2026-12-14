/** A 32-bit integer mixer with good avalanche: every input bit moves about half the output bits. */
export function mix32(x: number): number {
  let h = x | 0;
  h ^= h >>> 16;
  h = Math.imul(h, 0x21f0aaad);
  h ^= h >>> 15;
  h = Math.imul(h, 0x735a2d97);
  h ^= h >>> 15;
  return h >>> 0;
}

/** FNV-1a over the UTF-16 units of a string. */
export function stringSeed(text: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 0x01000193);
  return h >>> 0;
}

const seedOf = (seed: unknown): number => {
  if (typeof seed === 'string') return stringSeed(seed);
  const n = Number(seed);
  if (!Number.isFinite(n)) return 0;
  // 1.5 and 1 give different streams: the fraction counts too.
  return (Math.floor(n) ^ Math.round((n - Math.floor(n)) * 0x10000)) >>> 0;
};

/** A seeded stream of numbers in [0, 1): the same seed gives the same stream on every device. */
export function rng(seed: unknown): () => number {
  let state = mix32(seedOf(seed) ^ 0x6a09e667);
  return (): number => {
    state = (state + 0x9e3779b9) >>> 0;
    return mix32(state) / 4294967296;
  };
}

/** A number in [0, 1) that depends only on `n`; numbers 1/4096 apart already differ. */
export function hash(n: number): number {
  const whole = Number.isFinite(n) ? Math.floor(n * 4096) : 0;
  return mix32(whole ^ 0x5bd1e995) / 4294967296;
}

const lattice = (i: number, j: number): number => mix32(Math.imul(i | 0, 0x27d4eb2d) ^ mix32(j ^ 0x165667b1)) / 4294967296;
const smooth = (t: number): number => t * t * (3 - 2 * t);

/** Smooth value noise in [−1, 1]: whole numbers are its lattice, and it eases between them. */
export function noise(x: number, y: number = 0): number {
  if (!Number.isFinite(x) || !Number.isFinite(y)) return 0;
  const i = Math.floor(x);
  const j = Math.floor(y);
  const u = smooth(x - i);
  const v = smooth(y - j);
  const top = lattice(i, j) + (lattice(i + 1, j) - lattice(i, j)) * u;
  const bottom = lattice(i, j + 1) + (lattice(i + 1, j + 1) - lattice(i, j + 1)) * u;
  return (top + (bottom - top) * v) * 2 - 1;
}

/** From 0 at t = 0 to 1, overshooting and settling: `hz` swings a second, `damp` how fast they die (per second). */
export const spring = (t: number, hz: number = 3, damp: number = 6): number => (t > 0 ? 1 - Math.exp(-damp * t) * Math.cos(2 * Math.PI * hz * t) : 0);

/** A knock that rings out round 0. */
export const kick = (t: number, hz: number = 4, damp: number = 8): number => (t > 0 ? Math.exp(-damp * t) * Math.sin(2 * Math.PI * hz * t) : 0);
