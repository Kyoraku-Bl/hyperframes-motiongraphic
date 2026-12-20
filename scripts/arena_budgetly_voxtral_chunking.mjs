// Pure geometry helpers for the pinned Voxtral Realtime ONNX QA runner.
// Keep this module dependency-free so its contract tests need no model weights.

export function encodedAudioTokens(melFrames, downsampleFactor = 4) {
  if (!Number.isInteger(melFrames) || melFrames <= 0) {
    throw new Error(`melFrames must be a positive integer; received ${melFrames}`);
  }
  if (!Number.isInteger(downsampleFactor) || downsampleFactor <= 0) {
    throw new Error(`downsampleFactor must be a positive integer; received ${downsampleFactor}`);
  }

  // These are the conv2 and pooling geometry in Transformers.js 4.3.2:
  // conv2_output = floor((1 + melFrames - 3) / 2) + 1, then pool by 4.
  const conv2OutputLength = Math.floor((1 + melFrames - 3) / 2) + 1;
  const tokens = Math.floor(conv2OutputLength / downsampleFactor);
  if (tokens <= 0) {
    throw new Error(`Chunk with ${melFrames} mel frames produces no audio tokens`);
  }
  return tokens;
}

export function validGenerationSteps(totalAudioTokens, promptLength) {
  if (!Number.isInteger(totalAudioTokens) || totalAudioTokens <= 0) {
    throw new Error(`totalAudioTokens must be a positive integer; received ${totalAudioTokens}`);
  }
  if (!Number.isInteger(promptLength) || promptLength <= 0) {
    throw new Error(`promptLength must be a positive integer; received ${promptLength}`);
  }

  // The prefill decodes once while consuming promptLength audio positions.
  // Each remaining position permits one more decode. The next position would
  // be audio-less, which is the open Transformers.js issue #1794.
  const steps = totalAudioTokens - promptLength + 1;
  if (steps <= 0) {
    throw new Error(`No audio-backed generation step: audio=${totalAudioTokens}, prompt=${promptLength}`);
  }
  return steps;
}

export function includesFullChunk(start, chunkSamples, paddedAudioLength) {
  for (const [name, value] of Object.entries({ start, chunkSamples, paddedAudioLength })) {
    if (!Number.isInteger(value) || value < 0) {
      throw new Error(`${name} must be a non-negative integer; received ${value}`);
    }
  }
  if (chunkSamples === 0) throw new Error('chunkSamples must be greater than zero');
  // Match the official WebGPU Space: a chunk ending exactly at EOF is valid.
  return start + chunkSamples <= paddedAudioLength;
}
