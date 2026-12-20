#!/usr/bin/env node
// Independent ASR only. No speech synthesis, audio editing, alignment, or reel insertion.

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import { cpus } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import {
  encodedAudioTokens,
  includesFullChunk,
  validGenerationSteps,
} from './arena_budgetly_voxtral_chunking.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPORT_PATH = path.join(ROOT, 'darija-audition-output/voxtral-qa-report.json');
const MODEL_DIR = process.env.VOXTRAL_MODEL_DIR ? path.resolve(process.env.VOXTRAL_MODEL_DIR) : null;
const RUNTIME_DIR = path.resolve(process.env.VOXTRAL_RUNTIME_DIR ?? path.join(ROOT, 'scripts/arena-budgetly-voxtral-runtime'));
const THREADS = Math.max(1, Math.min(4, cpus().length));

function sha256File(file) {
  return createHash('sha256').update(readFileSync(file)).digest('hex');
}

function saveReport(report) {
  const temporary = `${REPORT_PATH}.tmp`;
  writeFileSync(temporary, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
  renameSync(temporary, REPORT_PATH);
}

function decodePcmFloat32Le(buffer) {
  if (buffer.length % 4 !== 0) throw new Error(`FFmpeg returned ${buffer.length} bytes, not aligned to float32`);
  const samples = new Float32Array(buffer.length / 4);
  for (let index = 0; index < samples.length; ++index) samples[index] = buffer.readFloatLE(index * 4);
  if (samples.length === 0 || !samples.every(Number.isFinite)) throw new Error('Resampled audio is empty or non-finite');
  return samples;
}

function resampleTo16kMono(file) {
  const result = spawnSync('ffmpeg', [
    '-hide_banner', '-loglevel', 'error', '-i', file,
    '-map', '0:a:0', '-ac', '1', '-ar', '16000',
    '-c:a', 'pcm_f32le', '-f', 'f32le', 'pipe:1',
  ], { maxBuffer: 64 * 1024 * 1024 });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`FFmpeg failed for ${file}: ${result.stderr.toString('utf8')}`);
  return decodePcmFloat32Le(result.stdout);
}

async function loadRuntime() {
  const modulePath = path.join(RUNTIME_DIR, 'node_modules/@huggingface/transformers/dist/transformers.node.mjs');
  const transformers = await import(pathToFileURL(modulePath).href);
  const { env } = transformers;
  env.allowLocalModels = true;
  env.allowRemoteModels = false;
  return transformers;
}

async function prepareChunks(processor, originalSamples) {
  const rightPadSamples = processor.num_right_pad_tokens * processor.raw_audio_length_per_tok;
  let padded = new Float32Array(originalSamples.length + rightPadSamples);
  padded.set(originalSamples);
  let shortPaddingSamples = 0;
  if (padded.length < processor.num_samples_first_audio_chunk) {
    shortPaddingSamples = processor.num_samples_first_audio_chunk - padded.length;
    const extended = new Float32Array(processor.num_samples_first_audio_chunk);
    extended.set(padded);
    padded = extended;
  }

  const first = await processor(padded.subarray(0, processor.num_samples_first_audio_chunk), {
    is_streaming: true,
    is_first_audio_chunk: true,
  });
  const features = [first.input_features];
  const descriptors = [{ start: 0, end: processor.num_samples_first_audio_chunk, first: true }];
  const { hop_length: hopLength, n_fft: nFft } = processor.feature_extractor.config;
  let melFrame = processor.num_mel_frames_first_audio_chunk;
  let start = melFrame * hopLength - Math.floor(nFft / 2);

  while (includesFullChunk(start, processor.num_samples_per_audio_chunk, padded.length)) {
    const end = start + processor.num_samples_per_audio_chunk;
    const chunk = await processor(padded.slice(start, end), {
      is_streaming: true,
      is_first_audio_chunk: false,
    });
    const frames = chunk.input_features.dims[2];
    if (frames !== processor.audio_length_per_tok) {
      throw new Error(`Unexpected subsequent chunk geometry: ${frames} mel frames, expected ${processor.audio_length_per_tok}`);
    }
    features.push(chunk.input_features);
    descriptors.push({ start, end, first: false });
    melFrame += frames;
    start = melFrame * hopLength - Math.floor(nFft / 2);
  }

  return { first, features, descriptors, rightPadSamples, shortPaddingSamples, paddedSamples: padded.length };
}

async function transcribeCandidate({ model, processor, candidate, downsampleFactor }) {
  const file = path.join(ROOT, 'darija-audition-output', candidate.file);
  const beforeHash = sha256File(file);
  if (beforeHash !== candidate.sha256) throw new Error(`Candidate hash changed before ASR: ${candidate.file}`);
  const originalSamples = resampleTo16kMono(file);
  const prepared = await prepareChunks(processor, originalSamples);
  const promptLength = prepared.first.input_ids.dims[1];
  const plannedChunkTokens = prepared.features.map((feature) => encodedAudioTokens(feature.dims[2], downsampleFactor));
  const plannedAudioTokens = plannedChunkTokens.reduce((sum, value) => sum + value, 0);

  // This pinned processor must apply one 32-token left pad, not a doubled pad.
  if (plannedChunkTokens[0] !== promptLength) {
    throw new Error(`First-chunk/prompt mismatch: audio=${plannedChunkTokens[0]}, prompt=${promptLength}`);
  }
  if (plannedChunkTokens.slice(1).some((value) => value !== 1)) {
    throw new Error(`Unexpected subsequent audio-token geometry: ${plannedChunkTokens.slice(1)}`);
  }
  const steps = validGenerationSteps(plannedAudioTokens, promptLength);
  const counters = { encoderCalls: 0, decoderCalls: 0, actualChunkTokens: [] };
  const result = {
    file: candidate.file,
    expectedText: candidate.expectedText,
    sha256Before: beforeHash,
    input: {
      originalSamples: originalSamples.length,
      sampleRate: 16000,
      channels: 1,
      durationSeconds: originalSamples.length / 16000,
      rightPadSamples: prepared.rightPadSamples,
      shortPaddingSamples: prepared.shortPaddingSamples,
      paddedSamples: prepared.paddedSamples,
      chunkCount: prepared.features.length,
      chunks: prepared.descriptors,
    },
    generation: {
      promptLength,
      plannedChunkTokens,
      plannedAudioTokens,
      maxNewTokens: steps,
      doSample: false,
      endOfAudioGuard: 'Precomputed max_new_tokens stops after the last audio-backed position; encoder/decoder instrumentation must agree.',
    },
    counters,
    runtimeValid: false,
  };

  activeCounters = counters;
  try {
    const outputs = await model.generate({
      input_ids: prepared.first.input_ids,
      input_features: prepared.features,
      max_new_tokens: steps,
      do_sample: false,
    });
    const ids = outputs.tolist()[0].map(Number);
    const generatedIds = ids.slice(promptLength);
    const decoded = processor.batch_decode(outputs, { skip_special_tokens: true })[0];
    result.generatedIds = generatedIds;
    result.rawDecodedText = decoded;
    result.recognizedText = decoded.trim().replace(/\s+/g, ' ');
    result.generation.generatedTokens = generatedIds.length;
    result.generation.endedByEos = generatedIds.at(-1) === 2;
    result.generation.endedByAudioLimit = generatedIds.length === steps && !result.generation.endedByEos;
    result.generation.actualAudioTokens = counters.actualChunkTokens.reduce((sum, value) => sum + value, 0);

    const expectedPrefix = plannedChunkTokens.slice(0, counters.actualChunkTokens.length);
    const geometryMatches = JSON.stringify(counters.actualChunkTokens) === JSON.stringify(expectedPrefix);
    const allAudioConsumed = counters.actualChunkTokens.length === plannedChunkTokens.length;
    const earlyEos = result.generation.endedByEos && generatedIds.length < steps;
    result.checks = {
      candidateHashUnchanged: sha256File(file) === beforeHash,
      encoderDecoderCallCountsMatch: counters.decoderCalls === generatedIds.length,
      actualChunkGeometryMatches: geometryMatches,
      noDecoderCallBeyondAudioLimit: counters.decoderCalls <= steps,
      audioConsumptionConsistent: allAudioConsumed || earlyEos,
      nonEmptyTranscript: result.recognizedText.length > 0,
    };
    result.runtimeValid = Object.values(result.checks).every(Boolean);
    if (!result.runtimeValid) throw new Error(`Voxtral runtime validation failed: ${JSON.stringify(result.checks)}`);
  } catch (error) {
    if (error && typeof error === 'object') error.qaResult = result;
    throw error;
  } finally {
    activeCounters = null;
    result.sha256After = sha256File(file);
    result.candidateHashUnchanged = result.sha256After === beforeHash;
  }
  return result;
}

let activeCounters = null;
let report;
let model;
let originalEncoderRun;
let originalDecoderRun;

try {
  if (!MODEL_DIR || MODEL_DIR === path.parse(MODEL_DIR).root || MODEL_DIR === ROOT) {
    throw new Error('VOXTRAL_MODEL_DIR must name the verified scratch model directory outside the repository root');
  }
  report = JSON.parse(readFileSync(REPORT_PATH, 'utf8'));
  if (report.status !== 'download-complete') throw new Error(`Downloader did not complete: ${report.status}`);
  if (report.approval !== 'pending-human-Moroccan-listening' || report.reelWorkAuthorized !== false) {
    throw new Error('Report approval/scope state changed; refusing ASR');
  }

  const transformers = await loadRuntime();
  const processor = await transformers.VoxtralRealtimeProcessor.from_pretrained(MODEL_DIR, { local_files_only: true });
  console.log('Processor loaded; loading pinned q4 CPU model');
  model = await transformers.VoxtralRealtimeForConditionalGeneration.from_pretrained(MODEL_DIR, {
    dtype: 'q4',
    device: 'cpu',
    local_files_only: true,
    session_options: { intraOpNumThreads: THREADS, interOpNumThreads: 1 },
  });

  const encoder = model.sessions.audio_encoder;
  const decoder = model.sessions.decoder_model_merged;
  originalEncoderRun = encoder.run.bind(encoder);
  originalDecoderRun = decoder.run.bind(decoder);
  encoder.run = async (...args) => {
    const output = await originalEncoderRun(...args);
    if (activeCounters) {
      activeCounters.encoderCalls += 1;
      activeCounters.actualChunkTokens.push(output.audio_embeds.dims[1]);
    }
    return output;
  };
  decoder.run = async (...args) => {
    const output = await originalDecoderRun(...args);
    if (activeCounters) activeCounters.decoderCalls += 1;
    return output;
  };

  const transformersPackage = JSON.parse(readFileSync(path.join(RUNTIME_DIR, 'node_modules/@huggingface/transformers/package.json'), 'utf8'));
  const onnxPackage = JSON.parse(readFileSync(path.join(RUNTIME_DIR, 'node_modules/onnxruntime-node/package.json'), 'utf8'));
  report.runtime = {
    transformersJs: transformersPackage.version,
    onnxRuntimeNode: onnxPackage.version,
    device: 'cpu',
    dtype: 'q4',
    intraOpNumThreads: THREADS,
    interOpNumThreads: 1,
    remoteModelsAllowed: false,
    knownIssue: 'https://github.com/huggingface/transformers.js/issues/1794',
    sessions: Object.fromEntries(Object.entries(model.sessions).map(([name, session]) => [name, {
      dtype: session.config?.dtype,
      device: session.config?.device,
      inputNames: session.inputNames,
      outputNames: session.outputNames,
    }])),
  };
  report.asr = [];
  report.status = 'asr-running';
  await saveReport(report);

  const downsampleFactor = model.config.downsample_factor;
  if (downsampleFactor !== 4) throw new Error(`Unexpected downsample factor: ${downsampleFactor}`);
  for (const candidate of report.candidateInputs) {
    console.log(`Transcribing ${candidate.file}`);
    try {
      const result = await transcribeCandidate({ model, processor, candidate, downsampleFactor });
      report.asr.push(result);
      console.log(JSON.stringify({ file: candidate.file, text: result.recognizedText, checks: result.checks }, null, 2));
    } catch (error) {
      const failure = error?.qaResult ? { ...error.qaResult } : { file: candidate.file, expectedText: candidate.expectedText };
      failure.runtimeValid = false;
      failure.error = String(error?.stack ?? error);
      report.asr.push(failure);
      console.error(`ASR failed for ${candidate.file}:`, error);
    }
    report.status = report.asr.every((item) => item.runtimeValid) ? 'asr-complete' : 'asr-completed-with-errors';
    await saveReport(report);
  }
  report.candidateHashVerification = report.candidateInputs.map((candidate) => {
    const actualSha256 = sha256File(path.join(ROOT, 'darija-audition-output', candidate.file));
    return { file: candidate.file, expectedSha256: candidate.sha256, actualSha256, unchanged: actualSha256 === candidate.sha256 };
  });
  if (report.candidateHashVerification.some((item) => !item.unchanged)) {
    report.status = 'failed';
    report.fatal = 'A candidate WAV changed during ASR';
    await saveReport(report);
    throw new Error(report.fatal);
  }
  await saveReport(report);
  if (report.status !== 'asr-complete') process.exitCode = 1;
} catch (error) {
  if (report) {
    report.status = 'failed';
    report.fatal = String(error?.stack ?? error);
    report.finishedAt = new Date().toISOString();
    await saveReport(report);
  }
  throw error;
} finally {
  if (model && originalEncoderRun) model.sessions.audio_encoder.run = originalEncoderRun;
  if (model && originalDecoderRun) model.sessions.decoder_model_merged.run = originalDecoderRun;
}
