import assert from 'node:assert/strict';
import test from 'node:test';

import {
  encodedAudioTokens,
  includesFullChunk,
  validGenerationSteps,
} from './arena_budgetly_voxtral_chunking.mjs';

test('pinned first chunk and subsequent chunk geometry', () => {
  assert.equal(encodedAudioTokens(312), 39);
  assert.equal(encodedAudioTokens(8), 1);
});

test('one-second documented example stops before the audio-less step', () => {
  // 39 first-chunk positions + five full subsequent chunks = 44 positions.
  // A 39-token prompt therefore permits six decodes, not seven.
  const totalAudioTokens = encodedAudioTokens(312) + 5 * encodedAudioTokens(8);
  assert.equal(totalAudioTokens, 44);
  assert.equal(validGenerationSteps(totalAudioTokens, 39), 6);
});

test('a chunk ending exactly at EOF is included', () => {
  assert.equal(includesFullChunk(8760, 1680, 10440), true);
  assert.equal(includesFullChunk(8760, 1680, 10439), false);
});

test('invalid or audio-less geometry fails closed', () => {
  assert.throws(() => encodedAudioTokens(0), /positive integer/);
  assert.throws(() => encodedAudioTokens(2), /no audio tokens/);
  assert.equal(validGenerationSteps(39, 39), 1);
  assert.throws(() => validGenerationSteps(38, 39), /No audio-backed/);
  assert.throws(() => includesFullChunk(0, 0, 100), /greater than zero/);
});
