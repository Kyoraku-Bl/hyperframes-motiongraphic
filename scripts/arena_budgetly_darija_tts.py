#!/usr/bin/env python3
"""Generate an evaluation-only Moroccan Darija narration with a local GGUF model.

The fine-tune card says Apache-2.0, but its OuteTTS-0.2 base model is marked
CC-BY-NC-4.0. Treat the result as a non-commercial review draft, not cleared for
commercial publication. No reference recording or account is used.
"""

from __future__ import annotations

import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import wave

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import numpy as np
import outetts
from huggingface_hub import hf_hub_download, snapshot_download
from outetts.models.config import GenerationConfig

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "darija-output"
OUTPUT.mkdir(parents=True, exist_ok=True)
SCRIPT = ROOT / "script.txt"
MODEL_ID = "KandirResearch/DarijaTTS-v0.1-500M"
REPORT_PATH = OUTPUT / "generation-report.json"

report = {
    "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "model": MODEL_ID,
    "modelRevision": "50e0d221de8cb9ff39b72b5fddb586622e7aa60a",
    "backend": "local CPU GGUF",
    "intendedSpeaker": "en_male_1 (explicit bundled male speaker; no voice cloning)",
    "usageRestriction": (
        "Evaluation/non-commercial review only. The fine-tune card says Apache-2.0, "
        "but base model OuteAI/OuteTTS-0.2-500M is marked CC-BY-NC-4.0; commercial "
        "rights are not verified."
    ),
    "temperature": 0.3,
    "repetitionPenalty": 1.1,
    "phrases": [],
}


def save_report() -> None:
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def probe(path: Path) -> dict:
    with wave.open(str(path), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        raw = wav.readframes(frames)
    samples = np.frombuffer(raw, dtype="<i2" if width == 2 else np.uint8).astype(np.float64)
    if width == 2:
        samples /= 32768.0
    else:
        samples = (samples - 128.0) / 128.0
    rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    return {
        "duration": frames / rate if rate else 0,
        "sampleRate": rate,
        "channels": channels,
        "sampleWidth": width,
        "rms": rms,
        "peak": peak,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def main() -> None:
    phrases = [line.strip() for line in SCRIPT.read_text(encoding="utf-8").splitlines() if line.strip()]
    report["scriptCharacters"] = sum(len(line) for line in phrases)
    report["phraseCount"] = len(phrases)
    save_report()

    print("Downloading tokenizer and quantized model...", flush=True)
    snapshot_download(
        MODEL_ID,
        revision=report["modelRevision"],
        allow_patterns=[
            "config.json", "generation_config.json", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "added_tokens.json", "vocab.json", "merges.txt",
        ],
    )
    model_path = hf_hub_download(
        MODEL_ID,
        filename="unsloth.Q8_0.gguf",
        revision=report["modelRevision"],
    )
    report["modelPath"] = model_path
    report["modelBytes"] = Path(model_path).stat().st_size
    save_report()

    print("Loading local CPU interface...", flush=True)
    config = outetts.GGUFModelConfig_v2(
        model_path=model_path,
        tokenizer_path=MODEL_ID,
        n_gpu_layers=0,
        max_seq_length=4096,
        additional_model_config={
            "n_threads": min(4, os.cpu_count() or 2),
            "n_batch": 256,
            "seed": 42,
            "verbose": False,
        },
    )
    interface = outetts.InterfaceGGUF(model_version="0.3", cfg=config)
    interface.print_default_speakers()
    speaker = interface.load_default_speaker("en_male_1")
    report["speakerLoaded"] = True
    report["speakerReferenceText"] = speaker.get("text")
    save_report()

    for index, text in enumerate(phrases, start=1):
        started = time.monotonic()
        item = {"index": index, "text": text, "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        report["phrases"].append(item)
        save_report()
        print(f"[{index}/{len(phrases)}] {text}", flush=True)
        try:
            output = interface.generate(
                config=GenerationConfig(
                    text=text,
                    speaker=speaker,
                    temperature=report["temperature"],
                    repetition_penalty=report["repetitionPenalty"],
                    max_length=4096,
                )
            )
            if output.audio is None:
                raise RuntimeError("Model returned no audio samples")
            path = OUTPUT / f"darija-male-{index:02d}.wav"
            output.save(str(path))
            item["file"] = path.name
            item["probe"] = probe(path)
            item["elapsedSeconds"] = round(time.monotonic() - started, 3)
            if item["probe"]["duration"] < 0.45 or item["probe"]["rms"] < 0.0001:
                raise RuntimeError(f"Generated audio failed duration/RMS validation: {item['probe']}")
            item["success"] = True
            print(f"  -> {path.name}: {item['probe']}", flush=True)
        except Exception as error:
            item["success"] = False
            item["error"] = repr(error)
            save_report()
            raise
        save_report()

    report["success"] = len(report["phrases"]) == len(phrases) and all(p.get("success") for p in report["phrases"])
    report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_report()
    print(json.dumps({"success": report["success"], "phrases": report["phrases"]}, ensure_ascii=False, indent=2), flush=True)

    # Release the model before the separate ASR step starts.
    del speaker
    del interface
    gc.collect()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        report["fatal"] = repr(error)
        save_report()
        raise
