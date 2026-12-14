import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clipCaptionLang, findSpeechSpans, partTimedCaptions, subripText, subripTime, timeSaidLines, timeSaidToSpeech, splitSaidText } from '../src/index.ts';

const RATE = 8000;

/** `seconds` of sound, loud noise where `talk` says, a faint hiss elsewhere. */
function sound(seconds: number, talk: ReadonlyArray<readonly [number, number]>): Float32Array {
  const samples = new Float32Array(seconds * RATE);
  let seed = 7;
  const noise = (): number => {
    seed = (seed * 1103515245 + 12345) % 2147483648;
    return seed / 2147483648 - 0.5;
  };
  for (let at = 0; at < samples.length; at++) {
    const second = at / RATE;
    const loud = talk.some(([from, to]) => second >= from && second < to);
    samples[at] = noise() * (loud ? 0.6 : 0.002);
  }
  return samples;
}

test('speech is found where the sound is loud, joined across short gaps', () => {
  const spans = findSpeechSpans([sound(6, [[1, 2], [2.1, 2.6], [4, 5]])], RATE, 10);
  assert.equal(spans.length, 2);
  assert.ok(Math.abs(spans[0]![0] - 11) < 0.05 && Math.abs(spans[0]![1] - 12.6) < 0.05);
  assert.ok(Math.abs(spans[1]![0] - 14) < 0.05 && Math.abs(spans[1]![1] - 15) < 0.05);
});

test('silence, or the same level throughout, has no speech', () => {
  assert.deepEqual(findSpeechSpans([new Float32Array(RATE * 2)], RATE), []);
  assert.deepEqual(findSpeechSpans([sound(2, [[0, 2]])], RATE), []);
});

test('typed words start where their share of the speech is said', () => {
  const text = 'Hello there friend. This is the second line.';
  const lines = timeSaidToSpeech(text, 0, 10, [
    [1, 3],
    [6, 8],
  ]);
  assert.equal(lines.length, 2);
  // The first caption waits for the speech; the second meets the second phrase rather than the middle of the gap.
  assert.equal(lines[0]!.at, 0.9);
  assert.equal(lines[1]!.at, 5.9);
  assert.ok(lines[0]!.at + lines[0]!.dur <= lines[1]!.at);
});

test('with no speech heard, or far too many words for it, the words are spread evenly', () => {
  const text = 'One line here. And another one.';
  const even = timeSaidLines(splitSaidText(text), 0, 4);
  assert.deepEqual(timeSaidToSpeech(text, 0, 4, []), even);
  assert.deepEqual(timeSaidToSpeech(text, 0, 4, [[1, 1.1]]), even);
});

test('a caption file read for a part of a video is timed from the start of the part', () => {
  const cues = [
    { from: 1, to: 2, text: 'Before' },
    { from: 5, to: 6.5, text: 'Inside' },
  ];
  assert.deepEqual(partTimedCaptions(cues, 4, 8), { lines: [{ at: 1, dur: 1.5, text: 'Inside' }], left: 0 });
});

test('the words said, as a SubRip file: long lines shared out by their length, nothing past the end', () => {
  assert.equal(subripTime(3725.5), '01:02:05,500');
  const long = 'one two three four five six seven eight nine ten';
  const text = subripText(
    [
      { at: 4, dur: 2, text: 'Last <b>' },
      { at: 0, dur: 4, text: long },
      { at: 9, dur: 1, text: 'Too late' },
      { at: 2, dur: 1, text: '   ' },
    ],
    8,
    25,
  );
  const cues = text.split('\n\n');
  assert.equal(cues.length, 3);
  assert.match(cues[0]!, /^1\n00:00:00,000 --> 00:00:0[12],\d{3}\none two three four five$/);
  assert.match(cues[1]!, /^2\n00:00:0[12],\d{3} --> 00:00:04,000\nsix seven eight nine ten$/);
  assert.equal(cues[2], '3\n00:00:04,000 --> 00:00:06,000\nLast ‹b›\n');
});

test('a clip scene says what language its captions are in', () => {
  assert.equal(clipCaptionLang("kit.video(el, { sound: true, from: FROM, captions: SAID, lang: 'pt-BR' })"), 'pt-BR');
  assert.equal(clipCaptionLang('kit.video(el, { sound: true, from: FROM, captions: SAID })'), undefined);
});
