import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  BASELINE_ATTEMPT,
  BASELINE_ONLY_ATTEMPTS,
  ENCODER_ATTEMPTS,
  FIRST_ATTEMPT,
  REALTIME_ATTEMPT,
  attemptsFor,
  avcBaselineCodecString,
  avcHighCodecString,
  avcLevelFor,
  encoderAttemptOptions,
} from '../src/video/attempts.ts';
import { describeVideoFormat } from '../src/video/format.ts';

test('the Baseline codec string names the smallest level the frame fits', () => {
  assert.equal(avcBaselineCodecString({ width: 640, height: 360 }), 'avc1.42001e');
  assert.equal(avcBaselineCodecString({ width: 1280, height: 720 }), 'avc1.42001f');
  assert.equal(avcBaselineCodecString({ width: 1920, height: 1080 }), 'avc1.420028');
  assert.equal(avcBaselineCodecString({ width: 7680, height: 4320 }), 'avc1.420033');
});

test('only the Baseline attempt names a codec string, and software only when asked', () => {
  const size = { width: 1280, height: 720 };
  assert.equal(encoderAttemptOptions(FIRST_ATTEMPT, size, false).fullCodecString, undefined);
  assert.equal(encoderAttemptOptions(BASELINE_ATTEMPT, size, false).fullCodecString, 'avc1.42001f');
  assert.equal(encoderAttemptOptions(FIRST_ATTEMPT, size, true).hardwareAcceleration, 'prefer-software');
  assert.equal(encoderAttemptOptions(FIRST_ATTEMPT, size, false).hardwareAcceleration, undefined);
});

test('a format other than H.264 with AAC says why', () => {
  assert.equal(describeVideoFormat('avc', 'aac').note, undefined);
  assert.ok(describeVideoFormat('avc', null).note !== undefined);
  const vp9 = describeVideoFormat('vp9', 'aac');
  assert.equal(vp9.audioCodec, null);
  assert.equal(vp9.label, 'MP4 · VP9, no audio');
});

test('a frame much wider than tall needs the level its longer side asks for', () => {
  assert.deepEqual(avcLevelFor({ width: 1920, height: 1080 }), { level: '28', raised: false });
  assert.deepEqual(avcLevelFor({ width: 1080, height: 1920 }), { level: '28', raised: false });
  // 120 × 13 macroblocks fit level 3.0 by area, but a side of 120 needs 120² / 8 = 1800 of them.
  assert.deepEqual(avcLevelFor({ width: 1920, height: 200 }), { level: '1f', raised: true });
  assert.equal(avcBaselineCodecString({ width: 1920, height: 200 }), 'avc1.42001f');
});

test('only an H.264 video whose level was raised names a High profile codec string', () => {
  const avc = { videoCodec: 'avc' as const };
  assert.equal(avcHighCodecString({ width: 1920, height: 200, format: avc }), 'avc1.64001f');
  assert.equal(avcHighCodecString({ width: 1920, height: 1080, format: avc }), undefined);
  assert.equal(avcHighCodecString({ width: 1920, height: 200, format: { videoCodec: 'vp9' } }), undefined);
  assert.equal(avcHighCodecString({ width: 1920, height: 200 }), undefined);
  assert.equal(encoderAttemptOptions(FIRST_ATTEMPT, { width: 1920, height: 200, format: avc }, false).fullCodecString, 'avc1.64001f');
  assert.equal(encoderAttemptOptions(REALTIME_ATTEMPT, { width: 1920, height: 200, format: avc }, false).fullCodecString, 'avc1.64001f');
  assert.equal(encoderAttemptOptions(BASELINE_ATTEMPT, { width: 1920, height: 200, format: avc }, false).fullCodecString, 'avc1.42001f');
});

test('an encoder that takes H.264 as Baseline only is tried with Baseline set-ups alone', () => {
  const plan = (format: Parameters<typeof describeVideoFormat>[0], baselineOnly: boolean) => ({
    width: 1280,
    height: 720,
    fps: 30,
    frames: 30,
    videoBitrate: 1,
    format: { ...describeVideoFormat(format, 'aac'), ...(baselineOnly ? { baselineOnly: true as const } : {}) },
  });
  assert.deepEqual(attemptsFor(plan('avc', true)), [...BASELINE_ONLY_ATTEMPTS]);
  assert.ok(attemptsFor(plan('avc', true)).every((attempt) => attempt.baseline === true));
  assert.deepEqual(attemptsFor(plan('avc', false)), [...ENCODER_ATTEMPTS]);
  assert.deepEqual(attemptsFor(plan('vp9', false)), [FIRST_ATTEMPT, REALTIME_ATTEMPT]);
});
