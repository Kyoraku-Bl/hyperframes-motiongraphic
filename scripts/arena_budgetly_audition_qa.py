#!/usr/bin/env python3
"""Recover QA for the existing local SILMA candidate without resynthesis.

The candidate hash and expected script must match the original report. All
inference provenance is preserved. Only signal/loudness analysis and unbiased
ASR are rerun; no model weights are downloaded and no reel media is touched.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts/arena_budgetly_silma_local_audition.py"
SPEC = importlib.util.spec_from_file_location("budgetly_local_audition", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Cannot load audition helpers from {MODULE_PATH}")
audition = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audition)

REPORT_PATH = audition.REPORT_PATH
previous = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
candidate = audition.OUTPUT / Path(previous["candidate"]["file"]).name
expected_hash = previous["candidate"]["probe"]["sha256"]

if not candidate.is_file():
    raise RuntimeError(f"Existing candidate is missing: {candidate}")
if audition.sha256(candidate) != expected_hash:
    raise RuntimeError("Candidate hash differs from the original inference report; refusing QA recovery")
if audition.ORIGINAL_TEXT != previous["script"]["original"]:
    raise RuntimeError("Preferred script changed since the original inference; refusing QA recovery")

# Preserve all original model/reference/inference metadata and the prior error.
audition.report.clear()
audition.report.update(previous)
audition.report["qaRecovery"] = {
    "reason": "Fix FFmpeg loudness-log parsing and complete QA without resynthesis",
    "previousFatal": previous.get("fatal"),
    "candidateSha256Verified": True,
    "scriptUnchanged": True,
    "synthesisRepeated": False,
    "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}
audition.report.pop("fatal", None)
audition.report.pop("finishedAt", None)
audition.report["technicalQaCompleted"] = False
checks = audition.report.setdefault("checks", {})


def save() -> None:
    audition.save_report()


try:
    candidate_probe = audition.probe(candidate)
    if candidate_probe["sha256"] != expected_hash:
        raise RuntimeError("Candidate changed during QA setup")
    audition.report["candidate"] = {"file": candidate.name, "probe": candidate_probe}
    checks["nonSilentAudio"] = candidate_probe["durationSeconds"] >= 0.45 and candidate_probe["rms"] >= 0.0001
    checks["finiteSamples"] = candidate_probe["nonFiniteSamples"] == 0
    checks["signalWarnings"] = (
        ["peak reaches full scale; listening/clipping review required"]
        if candidate_probe["fullScaleSamples"] else []
    )
    if not checks["nonSilentAudio"] or not checks["finiteSamples"]:
        raise RuntimeError(f"Candidate failed signal validation: {candidate_probe}")
    save()

    silence = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(candidate),
        "-af", "silencedetect=noise=-35dB:d=0.6", "-f", "null", "-",
    ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True).stdout
    checks["silenceAnalysis"] = silence
    loudness, loudness_log = audition.measure_loudness(candidate)
    checks["loudnessAnalysis"] = loudness
    checks["loudnessRawLog"] = loudness_log
    save()

    audition.report["asr"] = audition.run_asr(candidate)
    checks["asrDetectedSpeech"] = audition.report["asr"]["wordCount"] > 0
    audition.report["technicalQaCompleted"] = True
    audition.report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    audition.report["qaRecovery"]["completedAt"] = audition.report["finishedAt"]
    save()
    print(json.dumps({
        "candidate": str(candidate.relative_to(ROOT)),
        "candidateSha256Verified": True,
        "synthesisRepeated": False,
        "technicalQaCompleted": True,
        "approval": audition.report["approval"],
        "loudness": loudness,
        "asrRecognizedText": audition.report["asr"]["recognizedText"],
        "wordErrorRate": audition.report["asr"]["wordErrorRate"],
    }, ensure_ascii=False, indent=2), flush=True)
except Exception as error:
    audition.report["fatal"] = repr(error)
    audition.report["technicalQaCompleted"] = False
    save()
    raise
