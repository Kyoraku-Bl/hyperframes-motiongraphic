#!/usr/bin/env node
// Runtime-geometry smoke test only. Tiny random weights have no linguistic value.

import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { encodedAudioTokens, includesFullChunk, validGenerationSteps } from './arena_budgetly_voxtral_chunking.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPORT_PATH = path.join(ROOT, 'darija-audition-output/voxtral-smoke-report.json');
const MODEL_DIR = process.env.VOXTRAL_SMOKE_MODEL_DIR ? path.resolve(process.env.VOXTRAL_SMOKE_MODEL_DIR) : null;
const RUNTIME_DIR = path.resolve(process.env.VOXTRAL_RUNTIME_DIR ?? path.join(ROOT, 'scripts/arena-budgetly-voxtral-runtime'));
const REVISION = 'cb79c8896184e5b5ebf5eb2e9cf4fe84a96e442b';
const report = {
  purpose: 'Transformers.js/Voxtral ONNX geometry smoke test only; random weights and output tokens have no linguistic value.',
  fixture: 'onnx-internal-testing/tiny-random-VoxtralRealtimeForConditionalGeneration',
  revision: REVISION,
  status: 'running',
  approval: 'not-applicable-random-fixture',
};

function save() {
  const temporary = `${REPORT_PATH}.tmp`;
  writeFileSync(temporary, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  renameSync(temporary, REPORT_PATH);
}

let model;
let originalDecoderRun;
let originalEncoderRun;
try {
  if (!MODEL_DIR) throw new Error('VOXTRAL_SMOKE_MODEL_DIR is required');
  report.downloads = JSON.parse(readFileSync(path.join(MODEL_DIR, 'download-hashes.json'), 'utf8'));
  save();
  const modulePath = path.join(RUNTIME_DIR, 'node_modules/@huggingface/transformers/dist/transformers.node.mjs');
  const { env, VoxtralRealtimeForConditionalGeneration, VoxtralRealtimeProcessor } = await import(pathToFileURL(modulePath).href);
  env.allowLocalModels = true;
  env.allowRemoteModels = false;
  const processor = await VoxtralRealtimeProcessor.from_pretrained(MODEL_DIR, { local_files_only: true });
  model = await VoxtralRealtimeForConditionalGeneration.from_pretrained(MODEL_DIR, {
    dtype: 'fp32', device: 'cpu', local_files_only: true,
  });

  // Documented one-second case from Transformers.js issue #1794: 44 audio
  // positions and a 39-token prompt permit six decodes, never a seventh.
  const audio = Float32Array.from({ length: 16000 }, (_, index) => Math.sin(2 * Math.PI * 440 * index / 16000));
  const first = await processor(audio.subarray(0, processor.num_samples_first_audio_chunk), {
    is_streaming: true, is_first_audio_chunk: true,
  });
  const features = [first.input_features];
  const { hop_length: hopLength, n_fft: nFft } = processor.feature_extractor.config;
  let melFrame = processor.num_mel_frames_first_audio_chunk;
  let start = melFrame * hopLength - Math.floor(nFft / 2);
  while (includesFullChunk(start, processor.num_samples_per_audio_chunk, audio.length)) {
    const end = start + processor.num_samples_per_audio_chunk;
    const chunk = await processor(audio.slice(start, end), { is_streaming: true, is_first_audio_chunk: false });
    features.push(chunk.input_features);
    melFrame += chunk.input_features.dims[2];
    start = melFrame * hopLength - Math.floor(nFft / 2);
  }
  const promptLength = first.input_ids.dims[1];
  const plannedChunkTokens = features.map((feature) => encodedAudioTokens(feature.dims[2], model.config.downsample_factor));
  const plannedAudioTokens = plannedChunkTokens.reduce((sum, value) => sum + value, 0);
  const steps = validGenerationSteps(plannedAudioTokens, promptLength);
  const actualChunkTokens = [];
  let decoderCalls = 0;
  const encoder = model.sessions.audio_encoder;
  const decoder = model.sessions.decoder_model_merged;
  originalEncoderRun = encoder.run.bind(encoder);
  originalDecoderRun = decoder.run.bind(decoder);
  encoder.run = async (...args) => {
    const output = await originalEncoderRun(...args);
    actualChunkTokens.push(output.audio_embeds.dims[1]);
    return output;
  };
  decoder.run = async (...args) => {
    const output = await originalDecoderRun(...args);
    decoderCalls += 1;
    return output;
  };

  const outputs = await model.generate({
    input_ids: first.input_ids,
    input_features: features,
    max_new_tokens: steps,
    do_sample: false,
    eos_token_id: null,
  });
  const ids = outputs.tolist()[0].map(Number);
  const generatedTokens = ids.length - promptLength;
  const actualAudioTokens = actualChunkTokens.reduce((sum, value) => sum + value, 0);
  Object.assign(report, {
    promptLength,
    plannedChunkTokens,
    plannedAudioTokens,
    maxNewTokens: steps,
    generatedTokens,
    decoderCalls,
    actualChunkTokens,
    actualAudioTokens,
    audioLessDecoderCalls: Math.max(0, decoderCalls - steps),
  });
  report.checks = {
    documentedGeometry: plannedAudioTokens === 44 && promptLength === 39 && steps === 6,
    actualGeometryMatches: JSON.stringify(actualChunkTokens) === JSON.stringify(plannedChunkTokens),
    generatedTokenCountMatches: generatedTokens === steps,
    decoderCallCountMatches: decoderCalls === steps,
    noAudioLessDecoderCall: decoderCalls <= steps,
  };
  report.status = Object.values(report.checks).every(Boolean) ? 'passed' : 'failed';
  save();
  console.log(JSON.stringify(report, null, 2));
  if (report.status !== 'passed') process.exitCode = 1;
} catch (error) {
  report.status = 'failed';
  report.fatal = String(error?.stack ?? error);
  save();
  throw error;
} finally {
  if (model && originalEncoderRun) model.sessions.audio_encoder.run = originalEncoderRun;
  if (model && originalDecoderRun) model.sessions.decoder_model_merged.run = originalDecoderRun;
}
