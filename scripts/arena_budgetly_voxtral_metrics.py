#!/usr/bin/env python3
"""Score completed Voxtral ASR without changing audio or granting approval."""

from __future__ import annotations

import copy
import difflib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "darija-audition-output"
REPORT_PATH = OUTPUT / "voxtral-qa-report.json"
COMPARISON_PATH = OUTPUT / "COMPARISON.md"
START = "<!-- VOXTRAL_QA_START -->"
END = "<!-- VOXTRAL_QA_END -->"


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def save_json(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def strip_marks(text: str) -> str:
    return "".join(
        char for char in text
        if not ("\u064b" <= char <= "\u0652" or char == "\u0670" or "\u06d6" <= char <= "\u06ed")
    )


def normalize_generic(text: str) -> str:
    """The existing audition version-2 metric, retained for comparability."""
    text = strip_marks(text).strip().lower()
    return " ".join(re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).split())


def levenshtein(a: list[Any], b: list[Any]) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, start=1):
        current = [i]
        for j, right in enumerate(b, start=1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def generic_metrics(expected: str, recognized: str) -> dict[str, Any]:
    expected_normalized = normalize_generic(expected)
    recognized_normalized = normalize_generic(recognized)
    expected_words = expected_normalized.split()
    recognized_words = recognized_normalized.split()
    distance = levenshtein(expected_words, recognized_words)
    return {
        "normalizedExpectedText": expected_normalized,
        "normalizedRecognizedText": recognized_normalized,
        "expectedWordTokens": expected_words,
        "recognizedWordTokens": recognized_words,
        "levenshteinDistance": distance,
        "characterSimilarity": difflib.SequenceMatcher(None, expected_normalized, recognized_normalized).ratio(),
        "wordErrorRate": distance / max(1, len(expected_words)),
        "normalizedExactMatch": expected_normalized == recognized_normalized,
    }


def official_metrics(normalize, expected: str, recognized: str) -> dict[str, Any]:
    expected_normalized = normalize(expected)
    recognized_normalized = normalize(recognized)
    expected_words = expected_normalized.split()
    recognized_words = recognized_normalized.split()
    word_distance = levenshtein(expected_words, recognized_words)
    character_distance = levenshtein(list(expected_normalized), list(recognized_normalized))
    return {
        "normalizedExpectedText": expected_normalized,
        "normalizedRecognizedText": recognized_normalized,
        "expectedWordTokens": expected_words,
        "recognizedWordTokens": recognized_words,
        "wordLevenshteinDistance": word_distance,
        "characterLevenshteinDistance": character_distance,
        "wordErrorRate": word_distance / max(1, len(expected_words)),
        "characterErrorRate": character_distance / max(1, len(expected_normalized)),
        "normalizedExactMatch": expected_normalized == recognized_normalized,
    }


def load_official_normalizer(model_dir: Path, provenance: dict[str, Any]):
    path = model_dir / "normalization.py"
    expected = {
        "path": "normalization.py",
        "bytes": provenance["bytes"],
        "kind": provenance["hashKind"],
        "hash": provenance["expectedHash"],
    }
    spec = importlib.util.spec_from_file_location("arena_budgetly_voxtral_download", ROOT / "scripts/arena_budgetly_voxtral_download.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load download verification helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.verify_file(path, expected)

    normalization_spec = importlib.util.spec_from_file_location("mistral_voxtral_arabic_normalization", path)
    if normalization_spec is None or normalization_spec.loader is None:
        raise RuntimeError("Cannot load official Arabic normalization")
    normalization = importlib.util.module_from_spec(normalization_spec)
    normalization_spec.loader.exec_module(normalization)
    return normalization.normalize_arabic_asr


def build_comparison_section(report: dict[str, Any]) -> str:
    rows = []
    for result in report["asr"]:
        generic = result["metrics"]["genericVersion2"]
        official = result["metrics"]["mistralArabicNormalization"]
        recognized = result["recognizedText"].replace("|", "\\|")
        rows.append(
            f"| `{result['file']}` | {recognized} | "
            f"{generic['wordErrorRate']:.4f} | {official['wordErrorRate']:.4f} | {official['characterErrorRate']:.4f} |"
        )
    valid = sum(1 for result in report["asr"] if result.get("runtimeValid"))
    hashes = all(item["unchanged"] for item in report.get("candidateHashVerification", []))
    run_id = report.get("run", {}).get("githubRunId") or "local"
    return "\n".join([
        START,
        "## Independent Voxtral Arabic ASR — unapproved",
        "",
        f"Hosted run: `{run_id}`. Runtime/geometry checks passed for {valid}/{len(report['asr'])} candidates; candidate WAV hashes unchanged: **{'yes' if hashes else 'no'}**.",
        "",
        "Model: `onnx-community/Voxtral-Mini-4B-Realtime-Arabic-ONNX` at `f98e5c0c17f3d0cf706f9d43d70d1c6579830cf8`, q4 CPU, greedy decoding, with an audio-backed generation limit and encoder/decoder instrumentation.",
        "",
        "| Candidate | Raw Voxtral transcript | Existing generic WER | Mistral-normalized WER | Mistral-normalized CER |",
        "|---|---|---:|---:|---:|",
        *rows,
        "",
        "The generic WER uses the same punctuation-safe version-2 normalization as the earlier Whisper results. Mistral-normalized WER/CER use the official `normalize_arabic_asr` policy at model revision `9c6bfcd47a6c5f8937270b8c56f5ceecda8942ef`; its clitic and alias rules can change token boundaries, so the columns are not interchangeable.",
        "",
        "**Provenance limit:** this ONNX conversion predates the official model's December 1 streaming-left-padding configuration fix. Transformers.js applies its own single 32-token left pad. This is independent ASR evidence, not the latest official checkpoint and not a linguistic certification.",
        "",
        "ASR wording errors can come from either synthesis or recognition. Similarity/WER/CER does not establish Moroccan accent, naturalness, exact spoken wording, commercial usability, or listening approval. Approval remains **pending human Moroccan listening**; no reel insertion, alignment, mix, caption regeneration, render, or publication is authorized.",
        END,
    ])


def update_comparison(report: dict[str, Any]) -> bool:
    section = build_comparison_section(report)
    existing = COMPARISON_PATH.read_text(encoding="utf-8") if COMPARISON_PATH.exists() else "# Darija audition comparison — unapproved\n"
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), flags=re.DOTALL)
    if pattern.search(existing):
        updated = pattern.sub(lambda _: section, existing, count=1)
    else:
        updated = existing.rstrip() + "\n\n" + section + "\n"
    if updated == existing:
        return False
    temporary = COMPARISON_PATH.with_suffix(".md.tmp")
    temporary.write_text(updated, encoding="utf-8")
    temporary.replace(COMPARISON_PATH)
    return True


def main() -> int:
    if not REPORT_PATH.is_file():
        print("Voxtral report is missing; no metrics fabricated", file=sys.stderr)
        return 1
    report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if report.get("status") == "failed":
        print(f"Preserving existing failure: {report.get('fatal')}", file=sys.stderr)
        return 1
    if report.get("status") not in {"asr-complete", "asr-completed-with-errors", "completed-unapproved"}:
        print(f"ASR did not complete: {report.get('status')}", file=sys.stderr)
        return 1

    before = copy.deepcopy(report)
    try:
        model_dir = Path(os.environ["VOXTRAL_MODEL_DIR"]).resolve()
        normalize = load_official_normalizer(model_dir, report["normalization"])
        for result in report["asr"]:
            if not result.get("runtimeValid") or not result.get("recognizedText"):
                continue
            result["metrics"] = {
                "genericVersion2": generic_metrics(result["expectedText"], result["recognizedText"]),
                "mistralArabicNormalization": official_metrics(normalize, result["expectedText"], result["recognizedText"]),
                "interpretationLimit": "ASR metrics are not accent validation, exact-speech certification, or human listening approval.",
            }
            result["metricsComputed"] = True

        expected_count = len(report["candidateInputs"])
        hashes_unchanged = all(item["unchanged"] for item in report.get("candidateHashVerification", []))
        report["technicalQaCompleted"] = (
            len(report["asr"]) == expected_count
            and all(item.get("runtimeValid") and item.get("metricsComputed") for item in report["asr"])
            and hashes_unchanged
        )
        report["automatedRawTranscriptExactMatch"] = (
            report["technicalQaCompleted"]
            and all(item.get("recognizedText") == item.get("expectedText") for item in report["asr"])
        )
        report["automatedNormalizedTranscriptExactMatch"] = (
            report["technicalQaCompleted"]
            and all(item["metrics"]["genericVersion2"]["normalizedExactMatch"] for item in report["asr"])
        )
        report["approval"] = "pending-human-Moroccan-listening"
        report["reelWorkAuthorized"] = False
        report["status"] = "completed-unapproved" if report["technicalQaCompleted"] else "failed"
        if not report["technicalQaCompleted"]:
            report["fatal"] = "One or more candidates failed ASR runtime/hash validation; see per-candidate errors"
        else:
            report.pop("fatal", None)
        if report != before:
            report["finishedAt"] = utc_now()
            save_json(REPORT_PATH, report)
        comparison_changed = update_comparison(report) if report["technicalQaCompleted"] else False
        print(json.dumps({
            "status": report["status"],
            "technicalQaCompleted": report["technicalQaCompleted"],
            "automatedRawTranscriptExactMatch": report["automatedRawTranscriptExactMatch"],
            "automatedNormalizedTranscriptExactMatch": report["automatedNormalizedTranscriptExactMatch"],
            "approval": report["approval"],
            "comparisonChanged": comparison_changed,
            "transcripts": [{"file": item["file"], "text": item.get("recognizedText")} for item in report["asr"]],
        }, ensure_ascii=False, indent=2))
        return 0 if report["technicalQaCompleted"] else 1
    except Exception as error:
        report["status"] = "failed"
        report["technicalQaCompleted"] = False
        report["fatal"] = repr(error)
        report["finishedAt"] = utc_now()
        save_json(REPORT_PATH, report)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
