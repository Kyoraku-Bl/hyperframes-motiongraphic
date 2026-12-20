#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


metrics = load("arena_budgetly_voxtral_metrics", "arena_budgetly_voxtral_metrics.py")
download = load("arena_budgetly_voxtral_download", "arena_budgetly_voxtral_download.py")


class VoxtralQATests(unittest.TestCase):
    def test_git_blob_and_streamed_sha256_verification(self) -> None:
        self.assertEqual(download.git_blob_sha1(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        self.assertEqual(download.git_blob_sha1(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "artifact.bin"
            path.write_bytes(b"verified\x00audio")
            expected = {
                "path": "artifact.bin",
                "bytes": path.stat().st_size,
                "kind": "sha256",
                "hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            result = download.verify_file(path, expected)
            self.assertTrue(result["verified"])
            expected["hash"] = "0" * 64
            with self.assertRaisesRegex(RuntimeError, "Hash mismatch"):
                download.verify_file(path, expected)

    def test_arabic_punctuation_is_not_a_word(self) -> None:
        result = metrics.generic_metrics("واش كتبيع بزاف،", "واش كتب بزاف")
        self.assertEqual(result["expectedWordTokens"], ["واش", "كتبيع", "بزاف"])
        self.assertEqual(result["recognizedWordTokens"], ["واش", "كتب", "بزاف"])
        self.assertEqual(result["levenshteinDistance"], 1)
        self.assertAlmostEqual(result["wordErrorRate"], 1 / 3)
        self.assertFalse(result["normalizedExactMatch"])

    def test_official_metric_contract_with_identity_normalizer(self) -> None:
        result = metrics.official_metrics(lambda text: text, "أ ب", "أ خ")
        self.assertEqual(result["wordLevenshteinDistance"], 1)
        self.assertEqual(result["characterLevenshteinDistance"], 1)
        self.assertAlmostEqual(result["wordErrorRate"], 1 / 2)
        self.assertAlmostEqual(result["characterErrorRate"], 1 / 3)

    def test_comparison_section_preserves_approval_gate(self) -> None:
        generic = metrics.generic_metrics("واش كتبيع", "واش كتبيع")
        official = metrics.official_metrics(lambda text: text, "واش كتبيع", "واش كتبيع")
        report = {
            "run": {"githubRunId": "123"},
            "candidateHashVerification": [{"unchanged": True}],
            "asr": [{
                "file": "candidate.wav",
                "recognizedText": "واش كتبيع",
                "runtimeValid": True,
                "metrics": {"genericVersion2": generic, "mistralArabicNormalization": official},
            }],
        }
        section = metrics.build_comparison_section(report)
        self.assertIn(metrics.START, section)
        self.assertIn(metrics.END, section)
        self.assertIn("pending human Moroccan listening", section)
        self.assertIn("no reel insertion", section)
        self.assertIn("1/1 candidates", section)
        json.dumps(report, ensure_ascii=False)  # Report values must remain JSON-serializable.


if __name__ == "__main__":
    unittest.main()
