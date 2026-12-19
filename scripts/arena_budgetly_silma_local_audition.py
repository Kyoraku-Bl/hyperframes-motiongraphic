#!/usr/bin/env python3
"""Run one pinned, local-CPU SILMA Darija audition with a synthetic reference.

No account, hosted GPU quota, real-person recording, or gated codec is used.
The reference is Audar's synthetic demo_male_1 Arabic gallery sample. Its
spoken transcript is the official word-for-word gallery caption minus only
bracketed expression-control tags. Edge silence and uniform whole-file tempo
are the only permitted reference transformations; internal cuts are forbidden.

The original Darija script is submitted without added tashkeel. NeMo text
normalization, CATT diacritization, and automatic reference transcription are
explicitly disabled. Automated ASR/signal checks are not listening approval,
a Moroccan-accent assessment, or linguistic certification. Nothing is inserted
into the reel, its captions, or its mix.
"""

from __future__ import annotations

import difflib
import gc
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import types

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.pop("HF_TOKEN", None)
os.environ.pop("HUGGING_FACE_HUB_TOKEN", None)

import numpy as np
import soundfile as sf
from huggingface_hub import hf_hub_download

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".audition-work"
SOURCE = WORK / "silma-src"
OUTPUT = ROOT / "darija-audition-output"
WORK.mkdir(parents=True, exist_ok=True)
OUTPUT.mkdir(parents=True, exist_ok=True)
VARIANT = "local-arref"
REPORT_PATH = OUTPUT / f"audition-{VARIANT}-report.json"
RIGHTS_PATH = OUTPUT / f"RIGHTS-{VARIANT}.md"
CANDIDATE_STEM = f"silma-darija-line-01-{VARIANT}"

SILMA_SOURCE_REVISION = "409fb713514bad72613993258012aecc3ae67785"
SILMA_MODEL_ID = "silma-ai/silma-tts"
SILMA_MODEL_REVISION = "226dd7a65cadf51f9a6dbe3953fc89003b3844d5"
SILMA_MODEL_SHA256 = "f43256d0b78b8803c638aed0875da5a4b372b4a784690a0156e5baff14f7336c"
VOCOS_MODEL_ID = "charactr/vocos-mel-24khz"
VOCOS_MODEL_REVISION = "0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21"
VOCOS_MODEL_SHA256 = "97ec976ad1fd67a33ab2682d29c0ac7df85234fae875aefcc5fb215681a91b2a"
AUDAR_MODEL_ID = "audarai/Audar-TTS-V1-Flash"
AUDAR_MODEL_REVISION = "addf2d80538edab4de2103843678825bc11ddce1"
REFERENCE_FILE = "samples/demo_male_1_ar.wav"
REFERENCE_SHA256 = "5b5178a399f3106d4fca48f2090546631bf4d96b6babfe56914c08f141d84164"
REFERENCE_TEXT = (
    "لا يمكنني الانتظار لأخبرك — لقد أنجزنا المشروع أخيراً بعد كلّ هذا التعب، "
    "وصدّقني، إنه أجمل شعورٍ على الإطلاق!"
)
REFERENCE_CAPTION_WITH_TAGS = (
    "لا يمكنني الانتظار لأخبرك — [excited] لقد أنجزنا المشروع أخيراً بعد كلّ هذا التعب، "
    "[laughs] وصدّقني، إنه أجمل شعورٍ على الإطلاق!"
)
SCRIPT_PATH = ROOT / "budgetly-calculator-reel/assets/audio/badr-audition-script.txt"
ORIGINAL_TEXT = SCRIPT_PATH.read_text(encoding="utf-8").splitlines()[0].strip()

report = {
    "variant": "pinned local CPU; synthetic Arabic male reference; original unvocalized Darija script",
    "purpose": "One-line technical audition only; not inserted into the reel and not approved for publication.",
    "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "approval": "pending-human-Moroccan-listening",
    "anonymousLocalInference": True,
    "source": {
        "repository": "https://github.com/SILMA-AI/silma-tts",
        "revision": SILMA_SOURCE_REVISION,
        "codeLicense": "MIT",
    },
    "synthesisModel": {
        "id": SILMA_MODEL_ID,
        "revision": SILMA_MODEL_REVISION,
        "weightsLicense": "Apache-2.0",
        "advertisedLanguages": ["ar", "en"],
        "darijaSupportClaimed": False,
        "expectedModelSha256": SILMA_MODEL_SHA256,
    },
    "vocoder": {
        "id": VOCOS_MODEL_ID,
        "revision": VOCOS_MODEL_REVISION,
        "license": "MIT",
        "expectedModelSha256": VOCOS_MODEL_SHA256,
    },
    "reference": {
        "modelId": AUDAR_MODEL_ID,
        "revision": AUDAR_MODEL_REVISION,
        "file": REFERENCE_FILE,
        "expectedSha256": REFERENCE_SHA256,
        "voice": "demo_male_1",
        "gender": "male",
        "synthetic": True,
        "realPersonCloningConsentRequired": False,
        "license": "AudarAI Open License v1.0; gallery voices explicitly free to use",
        "licenseUrl": "https://www.audarai.com/license/audarai-open-license-v1.0/",
        "captionSource": f"https://huggingface.co/{AUDAR_MODEL_ID}/blob/{AUDAR_MODEL_REVISION}/README.md#voice-gallery",
        "publishedCaption": REFERENCE_CAPTION_WITH_TAGS,
        "spokenTranscript": REFERENCE_TEXT,
        "transcriptNote": "Removed only inline expression control tags; the model card says tags are highlighted, not spoken. No words are cut or reordered.",
    },
    "script": {
        "source": str(SCRIPT_PATH.relative_to(ROOT)),
        "line": 1,
        "original": ORIGINAL_TEXT,
        "submitted": ORIGINAL_TEXT,
        "addedTashkeel": False,
        "automaticNormalization": False,
        "automaticDiacritization": False,
    },
    "checks": {},
}


def save_report() -> None:
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def probe(path: Path) -> dict:
    samples, rate = sf.read(str(path), always_2d=True, dtype="float64")
    mono = samples.mean(axis=1)
    rms = float(np.sqrt(np.mean(np.square(mono)))) if mono.size else 0.0
    peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    return {
        "durationSeconds": len(mono) / rate if rate else 0,
        "sampleRate": rate,
        "channels": samples.shape[1],
        "rms": rms,
        "peak": peak,
        "nonFiniteSamples": int(np.count_nonzero(~np.isfinite(mono))),
        "fullScaleSamples": int(np.count_nonzero(np.abs(mono) >= 0.999)),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def strip_marks(text: str) -> str:
    # Preserve meaningful hamza/maddah letters; remove tashkeel only.
    return "".join(
        char for char in text
        if not ("\u064b" <= char <= "\u0652" or char == "\u0670" or "\u06d6" <= char <= "\u06ed")
    )


def normalize_for_comparison(text: str) -> str:
    text = strip_marks(text).strip().lower()
    # Unicode \w already preserves Arabic letters. Adding the whole Arabic
    # block would also preserve Arabic punctuation (، and ؟) as word tokens.
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def levenshtein(a: list[str], b: list[str]) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, start=1):
        current = [i]
        for j, right in enumerate(b, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def caption_without_tags(caption: str) -> str:
    return " ".join(re.sub(r"\s*\[[^\]]+\]\s*", " ", caption).split())


def pinned_download(repo_id: str, filename: str, revision: str, expected_sha256: str | None = None) -> tuple[Path, str]:
    path = Path(hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        revision=revision,
        cache_dir=str(WORK / "hf"),
    ))
    actual = sha256(path)
    if expected_sha256 is not None and actual != expected_sha256:
        raise RuntimeError(f"{repo_id}/{filename} hash mismatch: expected {expected_sha256}, got {actual}")
    return path, actual


def prepare_reference(source: Path) -> Path:
    """Fit the reference without internal cuts or any transcript change."""
    source_probe = probe(source)
    report["reference"]["sourceProbe"] = source_probe
    report["reference"]["processing"] = []
    current = source
    if source_probe["durationSeconds"] > 8.05:
        samples, rate = sf.read(str(source), always_2d=True, dtype="float64")
        mono = samples.mean(axis=1)
        peak = float(np.max(np.abs(mono))) if mono.size else 0.0
        threshold = max(peak * (10 ** (-50 / 20)), 1e-5)
        active = np.flatnonzero(np.abs(mono) > threshold)
        if not active.size:
            raise RuntimeError("Reference contains no samples above the edge-silence threshold")
        start = max(0, int(active[0]) - round(0.05 * rate))
        end = min(len(mono), int(active[-1]) + round(0.08 * rate) + 1)
        trimmed = WORK / f"reference-{VARIANT}-edge-trimmed.wav"
        sf.write(str(trimmed), mono[start:end], rate, subtype="PCM_16")
        report["reference"]["processing"].append({
            "operation": "trim-only-edge-silence",
            "thresholdRelativeDb": -50,
            "startSeconds": start / rate,
            "endSeconds": end / rate,
            "leadingPadSeconds": 0.05,
            "trailingPadSeconds": 0.08,
            "internalCuts": 0,
        })
        current = trimmed

    current_probe = probe(current)
    if current_probe["durationSeconds"] > 8.05:
        target_duration = 7.8
        tempo = current_probe["durationSeconds"] / target_duration
        if tempo > 1.35:
            raise RuntimeError(f"Reference would require extreme tempo ratio {tempo:.3f}; refusing the audition")
        adjusted = WORK / f"reference-{VARIANT}-uniform-tempo.wav"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(current),
            "-af", f"atempo={tempo:.8f},aresample=24000", "-ac", "1", "-c:a", "pcm_s16le", str(adjusted),
        ], check=True)
        report["reference"]["processing"].append({
            "operation": "uniform-tempo-whole-file",
            "atempo": tempo,
            "targetDurationSeconds": target_duration,
            "internalCuts": 0,
            "pitchShift": "none (FFmpeg atempo)",
            "transcriptChanged": False,
        })
        current = adjusted

    final_probe = probe(current)
    report["reference"]["probe"] = final_probe
    report["reference"]["processedSha256"] = final_probe["sha256"]
    return current


def disabled_call(name: str):
    def call(*args, **kwargs):
        raise RuntimeError(f"Disabled optional path was invoked: {name}")
    return call


def install_optional_import_stubs() -> None:
    """Allow module import while making NeMo/CATT execution impossible."""
    class DisabledOptional:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("Disabled NeMo/CATT optional model was instantiated")

    module_names = [
        "nemo_text_processing",
        "nemo_text_processing.text_normalization",
        "nemo_text_processing.text_normalization.normalize",
        "catt_tashkeel",
    ]
    modules = {name: types.ModuleType(name) for name in module_names}
    modules["nemo_text_processing.text_normalization.normalize"].Normalizer = DisabledOptional
    modules["catt_tashkeel"].CATTEncoderOnly = DisabledOptional
    sys.modules.update(modules)


def run_local_synthesis(reference: Path, candidate: Path, files: dict[str, Path]) -> dict:
    install_optional_import_stubs()
    sys.path.insert(0, str(SOURCE / "src"))

    import torch
    from omegaconf import OmegaConf
    from silma_tts.infer import utils_infer as infer
    from silma_tts.model.backbones.dit import DiT
    from silma_tts.model.utils import seed_everything

    # These guards make accidental heavy/automatic paths fail closed. The exact
    # reference transcript is supplied, so none of these paths is needed.
    infer.transcribe = disabled_call("automatic reference transcription")
    infer.initialize_asr_pipeline = disabled_call("Transformers ASR pipeline")
    infer.load_nemo_text_normalizer = disabled_call("NeMo normalizer")
    infer.normalize_text = disabled_call("NeMo text normalization")
    infer.load_tashkeel_model = disabled_call("CATT diacritization")
    report["checks"]["optionalHeavyPathsDisabled"] = [
        "automatic reference transcription",
        "Transformers ASR pipeline",
        "NeMo normalizer",
        "NeMo text normalization",
        "CATT diacritization",
    ]

    torch.set_num_threads(2)
    config = OmegaConf.load(str(files["config"]))
    if config.model.backbone != "DiT":
        raise RuntimeError(f"Unexpected SILMA backbone: {config.model.backbone}")

    print("Loading pinned SILMA checkpoint on CPU...", flush=True)
    model = infer.load_model(
        model_cls=DiT,
        model_cfg=config.model.arch,
        ckpt_path=str(files["model"]),
        mel_spec_type="vocos",
        vocab_file=str(files["vocab"]),
        ode_method="euler",
        use_ema=False,
        device="cpu",
    )
    print("Loading pinned Vocos vocoder on CPU...", flush=True)
    vocoder = infer.load_vocoder(
        vocoder_name="vocos",
        is_local=True,
        local_path=str(files["vocos_dir"]),
        device="cpu",
        hf_cache_dir=None,
    )

    ref_file, preprocessed_text = infer.preprocess_ref_audio_text(
        str(reference),
        REFERENCE_TEXT,
        show_info=print,
        max_allowed_ref_duration=8.05,
    )
    preprocessed_path = Path(ref_file)
    preprocessed_probe = probe(preprocessed_path)
    seed = 42
    seed_everything(seed)
    print("Running one local inference with the original Darija line...", flush=True)
    wav, sample_rate, _ = infer.infer_process(
        ref_audio=ref_file,
        ref_text=preprocessed_text,
        gen_text=ORIGINAL_TEXT,
        model_obj=model,
        vocoder=vocoder,
        mel_spec_type="vocos",
        show_info=print,
        progress=None,
        target_rms=0.1,
        cross_fade_duration=0,
        nfe_step=16,
        cfg_strength=2.0,
        sway_sampling_coef=-1.0,
        speed=1.0,
        fix_duration=None,
        device="cpu",
        force_tashkeel=False,
    )
    if wav is None:
        raise RuntimeError("SILMA returned no waveform")
    sf.write(str(candidate), wav, sample_rate, subtype="PCM_16")
    result = {
        "device": "cpu",
        "torchVersion": torch.__version__,
        "seed": seed,
        "nfeStep": 16,
        "cfgStrength": 2.0,
        "speed": 1.0,
        "useEma": False,
        "forceTashkeel": False,
        "normalizeNumbers": False,
        "submittedText": ORIGINAL_TEXT,
        "preprocessedReferenceText": preprocessed_text,
        "preprocessedReferenceProbe": preprocessed_probe,
        "preprocessedReferenceNote": "SILMA adds one second of trailing silence after its duration check; the prepared input itself was not clipped and automatic transcription remained disabled.",
        "modelEvalModeAfterSampling": not model.training,
    }
    del model
    del vocoder
    gc.collect()
    return result


def run_asr(audio: Path) -> dict:
    from faster_whisper import WhisperModel

    print("Loading faster-whisper turbo for unbiased Arabic ASR...", flush=True)
    model = WhisperModel(
        "turbo", device="cpu", compute_type="int8", cpu_threads=2,
        download_root=str(WORK / "asr-models"),
    )
    segments_iter, info = model.transcribe(
        str(audio),
        language="ar",
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False,
        # Deliberately no initial_prompt: expected text must not bias ASR.
    )
    segments = []
    for segment in segments_iter:
        item = {
            "id": segment.id,
            "start": segment.start,
            "end": segment.end,
            "text": segment.text,
            "avgLogprob": segment.avg_logprob,
            "noSpeechProb": segment.no_speech_prob,
            "words": [
                {"start": word.start, "end": word.end, "word": word.word, "probability": word.probability}
                for word in (segment.words or [])
            ],
        }
        segments.append(item)
        print(f"ASR [{segment.start:.2f}-{segment.end:.2f}] {segment.text}", flush=True)
    recognized = "\n".join(segment["text"].strip() for segment in segments)
    expected_normalized = normalize_for_comparison(ORIGINAL_TEXT)
    recognized_normalized = normalize_for_comparison(recognized)
    expected_words = expected_normalized.split()
    recognized_words = recognized_normalized.split()
    distance = levenshtein(expected_words, recognized_words)
    return {
        "model": "faster-whisper turbo",
        "language": info.language,
        "languageProbability": info.language_probability,
        "duration": info.duration,
        "initialPromptUsed": False,
        "segments": segments,
        "recognizedText": recognized,
        "expectedText": ORIGINAL_TEXT,
        "characterSimilarity": difflib.SequenceMatcher(None, expected_normalized, recognized_normalized).ratio(),
        "wordErrorRate": distance / max(1, len(expected_words)),
        "wordCount": sum(len(segment["words"]) for segment in segments),
        "interpretationLimit": "ASR similarity is not accent validation, listening approval, or linguistic certification.",
    }


def measure_loudness(path: Path) -> tuple[dict, str]:
    result = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-",
    ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True).stdout
    # FFmpeg builds can emit extra log lines or more than one JSON object.
    # Decode complete objects instead of slicing at the last opening brace.
    decoder = json.JSONDecoder()
    measurements = []
    for match in re.finditer(r"(?m)^\{", result):
        try:
            value, _ = decoder.raw_decode(result[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and {"input_i", "input_tp", "input_lra", "input_thresh"} <= value.keys():
            measurements.append(value)
    if not measurements:
        raise RuntimeError(f"No loudnorm measurement object found in FFmpeg output:\n{result[-4000:]}")
    return measurements[-1], result


def write_rights() -> None:
    rights = f"""# Unapproved local SILMA Darija audition — rights and provenance

- Candidate only; not approved, inserted into the reel, or endorsed by SILMA or AudarAI.
- Synthesis: local CPU using SILMA source `{SILMA_SOURCE_REVISION}` and model `{SILMA_MODEL_ID}` at `{SILMA_MODEL_REVISION}`; checkpoint SHA-256 `{SILMA_MODEL_SHA256}`.
- SILMA code is MIT and its model card marks weights Apache-2.0. SILMA advertises Arabic/English, not Darija; Moroccan output remains unvalidated.
- Vocoder: `{VOCOS_MODEL_ID}` at `{VOCOS_MODEL_REVISION}` (MIT); model SHA-256 `{VOCOS_MODEL_SHA256}`.
- Reference: `{AUDAR_MODEL_ID}` / `{REFERENCE_FILE}` at `{AUDAR_MODEL_REVISION}`; SHA-256 `{REFERENCE_SHA256}`.
- Audar describes `demo_male_1` as a synthetic interpolated male voice that does not replicate or resemble a real individual and says gallery voices are free to use.
- The reference transcript equals the official gallery caption after removing only non-spoken inline expression control tags; no words are cut or reordered.
- Reference preparation is limited to edge-silence trimming and, if needed, uniform whole-file tempo adjustment. Exact operations and hashes are in the adjacent QA report; this is a modification notice, not an AudarAI endorsement.
- The original Darija line is submitted without added tashkeel. NeMo normalization, CATT diacritization, and automatic reference transcription are disabled and guarded to fail closed.
- AudarAI Open License v1.0 permits commercial Outputs without a revenue cap; a license copy is included. Third-party rights and applicable law still apply.
- No hosted GPU quota, NeuCodec weights, gated model, real-person reference, account, API key, or access-control bypass was used.
- Automated ASR/signal checks do not establish Moroccan accent, wording quality, or listening approval.

Reference caption: {report['reference']['captionSource']}
Audar license: {report['reference']['licenseUrl']}
SILMA model: https://huggingface.co/{SILMA_MODEL_ID}/blob/{SILMA_MODEL_REVISION}/README.md
SILMA source: https://github.com/SILMA-AI/silma-tts/tree/{SILMA_SOURCE_REVISION}
"""
    RIGHTS_PATH.write_text(rights, encoding="utf-8")


def main() -> None:
    if caption_without_tags(REFERENCE_CAPTION_WITH_TAGS) != REFERENCE_TEXT:
        raise RuntimeError("Reference transcript differs from the official caption after control-tag removal")
    report["checks"]["referenceCaptionMatchesTranscriptAfterTagRemoval"] = True
    report["reference"]["removedControlTags"] = re.findall(r"\[[^\]]+\]", REFERENCE_CAPTION_WITH_TAGS)
    source_revision = subprocess.check_output(["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True).strip()
    if source_revision != SILMA_SOURCE_REVISION:
        raise RuntimeError(f"SILMA source revision mismatch: {source_revision}")
    report["source"]["verifiedRevision"] = source_revision
    save_report()

    print("Downloading the pinned synthetic Audar gallery reference...", flush=True)
    reference, reference_hash = pinned_download(
        AUDAR_MODEL_ID, REFERENCE_FILE, AUDAR_MODEL_REVISION, REFERENCE_SHA256,
    )
    report["reference"]["sha256Verified"] = reference_hash == REFERENCE_SHA256
    reference = prepare_reference(reference)
    reference_probe = report["reference"]["probe"]
    if not 5.0 <= reference_probe["durationSeconds"] <= 8.05:
        raise RuntimeError(f"Prepared reference duration {reference_probe['durationSeconds']} is outside 5-8.05 s")
    save_report()

    print("Downloading pinned SILMA and Vocos files...", flush=True)
    model_path, model_hash = pinned_download(
        SILMA_MODEL_ID, "model.pt", SILMA_MODEL_REVISION, SILMA_MODEL_SHA256,
    )
    vocab_path, vocab_hash = pinned_download(SILMA_MODEL_ID, "vocab.txt", SILMA_MODEL_REVISION)
    config_path, config_hash = pinned_download(SILMA_MODEL_ID, "config.yaml", SILMA_MODEL_REVISION)
    vocos_config, vocos_config_hash = pinned_download(VOCOS_MODEL_ID, "config.yaml", VOCOS_MODEL_REVISION)
    vocos_model, vocos_model_hash = pinned_download(
        VOCOS_MODEL_ID, "pytorch_model.bin", VOCOS_MODEL_REVISION, VOCOS_MODEL_SHA256,
    )
    vocos_dir = WORK / "vocos"
    vocos_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(vocos_config, vocos_dir / "config.yaml")
    shutil.copyfile(vocos_model, vocos_dir / "pytorch_model.bin")
    report["synthesisModel"]["files"] = {
        "model.pt": {"sha256": model_hash, "verified": model_hash == SILMA_MODEL_SHA256},
        "vocab.txt": {"sha256": vocab_hash},
        "config.yaml": {"sha256": config_hash},
    }
    report["vocoder"]["files"] = {
        "config.yaml": {"sha256": vocos_config_hash},
        "pytorch_model.bin": {"sha256": vocos_model_hash, "verified": vocos_model_hash == VOCOS_MODEL_SHA256},
    }
    save_report()

    audar_license, _ = pinned_download(AUDAR_MODEL_ID, "LICENSE", AUDAR_MODEL_REVISION)
    shutil.copyfile(audar_license, OUTPUT / "AUDARAI-OPEN-LICENSE-v1.0.txt")
    shutil.copyfile(SOURCE / "LICENSE", OUTPUT / "SILMA-SOURCE-LICENSE.txt")
    write_rights()

    candidate = OUTPUT / f"{CANDIDATE_STEM}.wav"
    report["inference"] = run_local_synthesis(reference, candidate, {
        "model": model_path,
        "vocab": vocab_path,
        "config": config_path,
        "vocos_dir": vocos_dir,
    })
    report["checks"]["localInferenceCompleted"] = True
    save_report()

    candidate_probe = probe(candidate)
    report["candidate"] = {"file": candidate.name, "probe": candidate_probe}
    report["checks"]["nonSilentAudio"] = candidate_probe["durationSeconds"] >= 0.45 and candidate_probe["rms"] >= 0.0001
    report["checks"]["finiteSamples"] = candidate_probe["nonFiniteSamples"] == 0
    report["checks"]["signalWarnings"] = (
        ["peak reaches full scale; listening/clipping review required"]
        if candidate_probe["fullScaleSamples"] else []
    )
    save_report()
    if not report["checks"]["nonSilentAudio"] or not report["checks"]["finiteSamples"]:
        raise RuntimeError(f"Candidate failed signal validation: {candidate_probe}")

    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(candidate),
        "-c:a", "libmp3lame", "-b:a", "192k", str(OUTPUT / f"{CANDIDATE_STEM}.mp3"),
    ], check=True)
    silence = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(candidate),
        "-af", "silencedetect=noise=-35dB:d=0.6", "-f", "null", "-",
    ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True).stdout
    report["checks"]["silenceAnalysis"] = silence
    loudness, loudness_log = measure_loudness(candidate)
    report["checks"]["loudnessAnalysis"] = loudness
    report["checks"]["loudnessRawLog"] = loudness_log
    save_report()

    gc.collect()
    report["asr"] = run_asr(candidate)
    report["checks"]["asrDetectedSpeech"] = report["asr"]["wordCount"] > 0
    report["technicalQaCompleted"] = True
    report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_report()
    print(json.dumps({
        "candidate": str(candidate.relative_to(ROOT)),
        "technicalQaCompleted": True,
        "approval": report["approval"],
        "asrRecognizedText": report["asr"]["recognizedText"],
        "wordErrorRate": report["asr"]["wordErrorRate"],
    }, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        report["fatal"] = repr(error)
        report["technicalQaCompleted"] = False
        save_report()
        raise
