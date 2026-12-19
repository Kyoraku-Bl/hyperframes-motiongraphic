#!/usr/bin/env python3
"""Run one anonymous, hosted SILMA Darija audition with a synthetic reference.

This script deliberately does not touch the reel, its captions, or its mix.  The
reference is Audar's synthetic demo_male_1 English gallery sample, not a real
person's recording.  Its spoken transcript comes from Audar's official model
card, which says that gallery captions match the audio word for word and that
inline expression tags are highlighted rather than spoken.

Automated ASR and signal checks are not listening approval, a Moroccan-accent
assessment, or linguistic certification.  Output remains an unapproved candidate.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.request

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
# A clean runner has no HF credential.  Do not accidentally turn this anonymous
# public-API audition into an authenticated request from a developer machine.
os.environ.pop("HF_TOKEN", None)
os.environ.pop("HUGGING_FACE_HUB_TOKEN", None)

import numpy as np
import soundfile as sf
from gradio_client import Client, handle_file
from huggingface_hub import hf_hub_download

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".audition-work"
OUTPUT = ROOT / "darija-audition-output"
WORK.mkdir(parents=True, exist_ok=True)
OUTPUT.mkdir(parents=True, exist_ok=True)
REPORT_PATH = OUTPUT / "audition-report.json"

SPACE_ID = "silma-ai/silma-tts-v1-demo"
SPACE_REVISION = "fa37bc0dd1e7320cd19776278f78b9beebeebf41"
SILMA_MODEL_ID = "silma-ai/silma-tts"
SILMA_MODEL_REVISION = "226dd7a65cadf51f9a6dbe3953fc89003b3844d5"
AUDAR_MODEL_ID = "audarai/Audar-TTS-V1-Flash"
AUDAR_MODEL_REVISION = "addf2d80538edab4de2103843678825bc11ddce1"
REFERENCE_FILE = "samples/demo_male_1_en.wav"
REFERENCE_SHA256 = "bdfb925bfc2e021b229ef32dc220667fd0cba75016de1c6040dcc228aa108721"
REFERENCE_TEXT = (
    "Oh, you have to hear this — we just closed the biggest deal of the entire year, "
    "and honestly, I still can't quite believe it!"
)
REFERENCE_CAPTION_WITH_TAGS = (
    "Oh, you have to hear this — [excited] we just closed the biggest deal of the entire year, "
    "and honestly, I still can't quite believe it!"
)
SCRIPT_PATH = ROOT / "budgetly-calculator-reel/assets/audio/badr-audition-script.txt"
ORIGINAL_TEXT = SCRIPT_PATH.read_text(encoding="utf-8").splitlines()[0].strip()
# Pronunciation marks only: removing Arabic tashkeel must reproduce the
# preferred script exactly.  Three or more marks disable the Space's automatic
# CATT diacritization path, which must not recast Darija as MSA.
GENERATION_TEXT = "وَاش كَتَبِيع بْزَاف، وَلَكِن بَاقِي مَا عَارْفَش شْحَال كِيبْقَى لِيك فَالْأَخِير؟"

report = {
    "purpose": "One-line technical audition only; not inserted into the reel and not approved for publication.",
    "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "approval": "pending-human-Moroccan-listening",
    "anonymousPublicApi": True,
    "space": {"id": SPACE_ID, "revision": SPACE_REVISION, "endpoint": "/do_inference"},
    "synthesisModel": {
        "id": SILMA_MODEL_ID,
        "documentedRevision": SILMA_MODEL_REVISION,
        "license": "Apache-2.0",
        "advertisedLanguages": ["ar", "en"],
        "darijaSupportClaimed": False,
        "hostedAppPinsModelRevision": False,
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
        "transcriptNote": "Removed only the inline [excited] control tag; the model card says tags are highlighted, not spoken.",
    },
    "script": {
        "source": str(SCRIPT_PATH.relative_to(ROOT)),
        "line": 1,
        "original": ORIGINAL_TEXT,
        "submitted": GENERATION_TEXT,
        "pronunciationMarksOnly": True,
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


def strip_marks(text: str) -> str:
    # Remove pronunciation/tashkeel marks only.  Do not use NFD + category Mn:
    # that would decompose أ into ا + hamza and incorrectly erase a meaningful
    # letter when comparing the submitted line with the preferred script.
    return "".join(
        char for char in text
        if not ("\u064b" <= char <= "\u0652" or char == "\u0670" or "\u06d6" <= char <= "\u06ed")
    )


def normalize_for_comparison(text: str) -> str:
    text = strip_marks(text).strip().lower()
    text = re.sub(r"[^\w\u0600-\u06ff]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def levenshtein(a: list[str], b: list[str]) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, start=1):
        current = [i]
        for j, right in enumerate(b, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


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
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def download_url(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "Budgetly-Audition/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response, destination.open("wb") as handle:
        shutil.copyfileobj(response, handle)


def run_asr(audio: Path) -> dict:
    # Imported only after successful synthesis so an ASR dependency/model failure
    # cannot be mistaken for a TTS failure.
    from faster_whisper import WhisperModel

    print("Loading faster-whisper turbo for unbiased Arabic ASR...", flush=True)
    model = WhisperModel("turbo", device="cpu", compute_type="int8", cpu_threads=2, download_root=str(WORK / "asr-models"))
    segments_iter, info = model.transcribe(
        str(audio),
        language="ar",
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False,
        # Deliberately no initial_prompt: the expected script must not bias ASR.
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


def main() -> None:
    if strip_marks(GENERATION_TEXT) != ORIGINAL_TEXT:
        raise RuntimeError("Pronunciation-marked audition text does not preserve the preferred script exactly")
    report["checks"]["pronunciationMarksPreserveScript"] = True
    save_report()

    print("Downloading the pinned synthetic Audar gallery reference...", flush=True)
    reference = Path(hf_hub_download(
        repo_id=AUDAR_MODEL_ID,
        filename=REFERENCE_FILE,
        revision=AUDAR_MODEL_REVISION,
        cache_dir=str(WORK / "hf"),
    ))
    actual_hash = sha256(reference)
    if actual_hash != REFERENCE_SHA256:
        raise RuntimeError(f"Reference hash mismatch: expected {REFERENCE_SHA256}, got {actual_hash}")
    reference_probe = probe(reference)
    report["reference"]["probe"] = reference_probe
    report["reference"]["sha256Verified"] = True
    if not 5.0 <= reference_probe["durationSeconds"] <= 8.05:
        raise RuntimeError(f"Reference duration {reference_probe['durationSeconds']} is outside the audition's 5-8.05 s bounds")
    save_report()

    # Preserve license/provenance notices with the candidate.  The reference
    # itself remains in .audition-work and is never staged or inserted.
    license_path = Path(hf_hub_download(
        repo_id=AUDAR_MODEL_ID,
        filename="LICENSE",
        revision=AUDAR_MODEL_REVISION,
        cache_dir=str(WORK / "hf"),
    ))
    shutil.copyfile(license_path, OUTPUT / "AUDARAI-OPEN-LICENSE-v1.0.txt")
    rights = f"""# Unapproved SILMA Darija audition — rights and provenance

- Candidate only; not approved, inserted into the reel, or endorsed by SILMA or AudarAI.
- Synthesis: official public SILMA Space `{SPACE_ID}` at `{SPACE_REVISION}`, endpoint `/do_inference`, called anonymously.
- SILMA model documentation: `{SILMA_MODEL_ID}` at `{SILMA_MODEL_REVISION}` (Apache-2.0). The hosted app does not pin that model revision internally.
- Reference: `{AUDAR_MODEL_ID}` / `{REFERENCE_FILE}` at `{AUDAR_MODEL_REVISION}`; SHA-256 `{REFERENCE_SHA256}`.
- Audar describes `demo_male_1` as a synthetic interpolated male voice that does not replicate or resemble a real individual and says gallery voices are free to use.
- The reference transcript is the official gallery caption with only the non-spoken `[excited]` control tag removed.
- AudarAI Open License v1.0 permits commercial Outputs without a revenue cap; a license copy is included beside this notice. Third-party rights and applicable law still apply.
- No NeuCodec weights, gated model, real-person reference, account, API key, or access-control bypass was used.
- Automated ASR/signal checks do not establish Moroccan accent, wording quality, or listening approval.

Source: {report['reference']['captionSource']}
License: {report['reference']['licenseUrl']}
"""
    (OUTPUT / "RIGHTS.md").write_text(rights, encoding="utf-8")

    print("Calling the official public SILMA Gradio endpoint anonymously...", flush=True)
    client = Client(SPACE_ID, verbose=True)
    result = client.predict(
        ref_audio=handle_file(str(reference)),
        ref_text=REFERENCE_TEXT,
        gen_text=GENERATION_TEXT,
        api_name="/do_inference",
    )
    report["checks"]["hostedRequestCompleted"] = True
    save_report()

    candidate = OUTPUT / "silma-darija-line-01.wav"
    if isinstance(result, dict):
        local_path = result.get("path")
        url = result.get("url")
    else:
        local_path = str(result) if result else None
        url = None
    if local_path and Path(local_path).is_file():
        shutil.copyfile(local_path, candidate)
    elif url:
        download_url(url, candidate)
    else:
        raise RuntimeError(f"Gradio returned no downloadable audio: {result!r}")

    candidate_probe = probe(candidate)
    report["candidate"] = {"file": candidate.name, "probe": candidate_probe}
    report["checks"]["nonSilentAudio"] = candidate_probe["durationSeconds"] >= 0.45 and candidate_probe["rms"] >= 0.0001
    report["checks"]["finiteSamples"] = bool(np.isfinite(candidate_probe["rms"]) and np.isfinite(candidate_probe["peak"]))
    save_report()
    if not report["checks"]["nonSilentAudio"] or not report["checks"]["finiteSamples"]:
        raise RuntimeError(f"Candidate failed signal validation: {candidate_probe}")

    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(candidate),
        "-c:a", "libmp3lame", "-b:a", "192k", str(OUTPUT / "silma-darija-line-01.mp3"),
    ], check=True)

    silence = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(candidate),
        "-af", "silencedetect=noise=-35dB:d=0.6", "-f", "null", "-",
    ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True).stdout
    report["checks"]["silenceAnalysis"] = silence
    save_report()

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
