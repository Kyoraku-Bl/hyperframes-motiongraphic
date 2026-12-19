#!/usr/bin/env python3
"""Independent ASR and signal QA for the generated evaluation narration."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "darija-output"
AUDIO = OUTPUT / "budgetly-voiceover-darija-draft.wav"
SCRIPT = (ROOT / "script.txt").read_text(encoding="utf-8")

print("Loading faster-whisper small for independent Arabic ASR...", flush=True)
model = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4)
segments_iter, info = model.transcribe(
    str(AUDIO),
    language="ar",
    beam_size=5,
    word_timestamps=True,
    vad_filter=True,
    condition_on_previous_text=False,
    initial_prompt=SCRIPT,
)
segments = []
for segment in segments_iter:
    segments.append({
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
    })
    print(f"[{segment.start:.2f}-{segment.end:.2f}] {segment.text}", flush=True)

silence = subprocess.run([
    "ffmpeg", "-hide_banner", "-nostats", "-i", str(AUDIO),
    "-af", "silencedetect=noise=-35dB:d=0.6", "-f", "null", "-",
], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True).stdout
report = {
    "purpose": "Automated signal/ASR QA only; not listening approval or linguistic certification.",
    "audio": AUDIO.name,
    "asrModel": "faster-whisper small",
    "asrLanguage": info.language,
    "asrLanguageProbability": info.language_probability,
    "asrDuration": info.duration,
    "segments": segments,
    "recognizedText": "\n".join(segment["text"].strip() for segment in segments),
    "expectedScript": SCRIPT,
    "silenceAnalysis": silence,
    "segmentCount": len(segments),
    "wordCount": sum(len(segment["words"]) for segment in segments),
}
(OUTPUT / "asr-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({key: value for key, value in report.items() if key not in {"segments", "silenceAnalysis", "expectedScript"}}, ensure_ascii=False, indent=2), flush=True)
if not segments or report["wordCount"] == 0:
    raise RuntimeError("ASR found no speech; generated narration is not verified")
