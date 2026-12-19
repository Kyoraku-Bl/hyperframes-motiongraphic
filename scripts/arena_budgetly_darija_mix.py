#!/usr/bin/env python3
"""Fit generated Darija lines to the existing ten narration slots and mix 52 seconds."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "darija-output"
TIMINGS = json.loads((ROOT / "timings.json").read_text(encoding="utf-8"))
TARGET_DURATION = float(TIMINGS["duration"])
REPORT = {
    "targetDuration": TARGET_DURATION,
    "sampleRate": 48000,
    "loudnessTarget": "-16 LUFS integrated, -1.5 dBTP",
    "lines": [],
}


def run(args: list[str]) -> None:
    print("+", " ".join(str(arg) for arg in args), flush=True)
    subprocess.run([str(arg) for arg in args], check=True)


def duration(path: Path) -> float:
    value = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ], text=True)
    return float(value.strip())


def atempo_chain(value: float) -> str:
    filters = []
    while value > 2.0:
        filters.append("atempo=2.0")
        value /= 2.0
    while value < 0.5:
        filters.append("atempo=0.5")
        value /= 0.5
    filters.append(f"atempo={value:.8f}")
    return ",".join(filters)


def main() -> None:
    phrases = TIMINGS["phrases"]
    if len(phrases) != 10:
        raise RuntimeError(f"Expected ten narration slots, found {len(phrases)}")
    processed = []
    for index, phrase in enumerate(phrases, start=1):
        source = OUTPUT / f"darija-male-{index:02d}.wav"
        if not source.exists():
            raise FileNotFoundError(source)
        trimmed = OUTPUT / f"darija-male-{index:02d}-trimmed.wav"
        fitted = OUTPUT / f"darija-male-{index:02d}-fitted.wav"
        run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", source,
            "-af",
            "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-50dB:start_silence=0.04,"
            "areverse,silenceremove=start_periods=1:start_duration=0.04:start_threshold=-50dB:start_silence=0.10,"
            "areverse,aresample=48000",
            "-ac", "1", "-c:a", "pcm_s16le", trimmed,
        ])
        source_duration = duration(trimmed)
        target = float(phrase["duration"])
        tempo = source_duration / target
        # Fit the complete line to its established slot. Extreme ratios are
        # recorded for review rather than hidden.
        filter_chain = (
            f"{atempo_chain(tempo)},apad=whole_dur={target:.6f},"
            f"atrim=0:{target:.6f},aresample=48000,"
            f"afade=t=in:st=0:d=0.02,afade=t=out:st={max(0, target - 0.04):.6f}:d=0.04"
        )
        run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", trimmed,
            "-af", filter_chain, "-ac", "1", "-c:a", "pcm_s16le", fitted,
        ])
        fitted_duration = duration(fitted)
        item = {
            "index": index,
            "id": phrase["id"],
            "text": phrase["text"],
            "slotStart": float(phrase["start"]),
            "slotDuration": target,
            "trimmedDuration": source_duration,
            "tempo": tempo,
            "fittedDuration": fitted_duration,
            "tempoReviewWarning": tempo < 0.75 or tempo > 1.5,
            "source": source.name,
            "fittedFile": fitted.name,
        }
        REPORT["lines"].append(item)
        processed.append((phrase, fitted))
        (OUTPUT / "mix-report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")

    mix = OUTPUT / "budgetly-voiceover-darija-draft.wav"
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for _, path in processed:
        command += ["-i", path]
    filters = []
    labels = []
    for index, (phrase, _) in enumerate(processed):
        delay = round(float(phrase["start"]) * 1000)
        label = f"line{index}"
        filters.append(f"[{index}:a]adelay={delay}:all=1[{label}]")
        labels.append(f"[{label}]")
    filters.append(
        "".join(labels)
        + f"amix=inputs={len(processed)}:normalize=0:duration=longest,"
        + f"apad=whole_dur={TARGET_DURATION},atrim=0:{TARGET_DURATION},"
        + "loudnorm=I=-16:TP=-1.5:LRA=11:linear=true,aresample=48000[mix]"
    )
    command += ["-filter_complex", ";".join(filters), "-map", "[mix]", "-ac", "1", "-c:a", "pcm_s16le", mix]
    run(command)

    preview = OUTPUT / "budgetly-voiceover-darija-draft.mp3"
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", mix,
        "-c:a", "libmp3lame", "-b:a", "192k", "-movflags", "+faststart", preview,
    ])
    loudness = subprocess.check_output([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(mix),
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-",
    ], stderr=subprocess.STDOUT, text=True)
    REPORT["mix"] = {
        "wav": mix.name,
        "mp3": preview.name,
        "duration": duration(mix),
        "wavBytes": mix.stat().st_size,
        "wavSha256": hashlib.sha256(mix.read_bytes()).hexdigest(),
        "mp3Bytes": preview.stat().st_size,
        "mp3Sha256": hashlib.sha256(preview.read_bytes()).hexdigest(),
    }
    REPORT["loudnessAnalysis"] = loudness[loudness.rfind("{"):]
    REPORT["success"] = abs(duration(mix) - TARGET_DURATION) < 0.05
    (OUTPUT / "mix-report.json").write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(REPORT, ensure_ascii=False, indent=2), flush=True)
    if not REPORT["success"]:
        raise RuntimeError("Mixed narration duration does not match the composition")


if __name__ == "__main__":
    main()
