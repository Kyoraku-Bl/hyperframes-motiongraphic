#!/usr/bin/env python3
"""Correct audition ASR metrics without rerunning ASR or changing audio.

Version 1 incorrectly retained Arabic punctuation because the normalization
range covered the whole Arabic Unicode block. Version 2 removes punctuation
while preserving Unicode letters, removes tashkeel, and records the previous
values for audit. This script is idempotent and does not assess accent quality.
"""

from __future__ import annotations

import difflib
import json
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parents[1]
REPORTS = [
    ROOT / "darija-audition-output/audition-report.json",
    ROOT / "darija-audition-output/audition-local-arref-report.json",
]


def strip_marks(text: str) -> str:
    return "".join(
        char for char in text
        if not ("\u064b" <= char <= "\u0652" or char == "\u0670" or "\u06d6" <= char <= "\u06ed")
    )


def normalize(text: str) -> str:
    text = strip_marks(text).strip().lower()
    return " ".join(re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).split())


def levenshtein(a: list[str], b: list[str]) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, start=1):
        current = [i]
        for j, right in enumerate(b, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def main() -> None:
    for path in REPORTS:
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        asr = report.get("asr")
        if not asr or not asr.get("recognizedText"):
            print(f"Skipping {path.relative_to(ROOT)}: no completed ASR transcript")
            continue
        before = json.dumps(asr, ensure_ascii=False, sort_keys=True)
        expected = normalize(asr["expectedText"])
        recognized = normalize(asr["recognizedText"])
        expected_words = expected.split()
        recognized_words = recognized.split()
        distance = levenshtein(expected_words, recognized_words)
        previous_similarity = asr.get("characterSimilarity")
        previous_wer = asr.get("wordErrorRate")

        asr["normalizedExpectedText"] = expected
        asr["normalizedRecognizedText"] = recognized
        asr["expectedWordTokens"] = expected_words
        asr["recognizedWordTokens"] = recognized_words
        asr["levenshteinDistance"] = distance
        asr["characterSimilarity"] = difflib.SequenceMatcher(None, expected, recognized).ratio()
        asr["wordErrorRate"] = distance / max(1, len(expected_words))
        asr["metricNormalization"] = "version 2: remove tashkeel and punctuation; preserve Unicode letters; whitespace tokenization"
        asr["metricInterpretation"] = "Levenshtein word edits divided by expected word count. ASR errors are not proof of TTS errors, accent quality, or listening approval."

        recovery = asr.get("metricRecovery")
        if not recovery or recovery.get("normalizationVersion") != 2:
            asr["metricRecovery"] = {
                "normalizationVersion": 2,
                "reason": "Version 1 retained Arabic comma/question mark inside the Unicode Arabic block and counted punctuation as word errors.",
                "previousCharacterSimilarity": previous_similarity,
                "previousWordErrorRate": previous_wer,
                "recomputedFrom": "Stored unbiased ASR expected/recognized transcripts only",
                "asrRerun": False,
                "audioChanged": False,
                "recomputedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
        after = json.dumps(asr, ensure_ascii=False, sort_keys=True)
        if before != after:
            path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "report": str(path.relative_to(ROOT)),
            "changed": before != after,
            "characterSimilarity": asr["characterSimilarity"],
            "wordErrorRate": asr["wordErrorRate"],
            "levenshteinDistance": distance,
            "expectedWordCount": len(expected_words),
            "recognitionUnchanged": True,
            "audioChanged": False,
            "approval": report.get("approval"),
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
