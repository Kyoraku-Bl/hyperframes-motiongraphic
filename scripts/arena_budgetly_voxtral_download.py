#!/usr/bin/env python3
"""Download and verify the pinned, ungated Voxtral ONNX QA inputs.

This is ASR tooling only. It does not synthesize, modify, align, mix, or insert
narration. All model artifacts stay in the caller-selected scratch directory;
only the small JSON provenance report is written into the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "darija-audition-output"
REPORT_PATH = OUTPUT / "voxtral-qa-report.json"
SCRIPT_PATH = ROOT / "budgetly-calculator-reel/assets/audio/badr-audition-script.txt"

MODEL_ID = "onnx-community/Voxtral-Mini-4B-Realtime-Arabic-ONNX"
MODEL_REVISION = "f98e5c0c17f3d0cf706f9d43d70d1c6579830cf8"
NORMALIZATION_ID = "mistralai/Voxtral-Mini-4B-Realtime-Arabic"
NORMALIZATION_REVISION = "9c6bfcd47a6c5f8937270b8c56f5ceecda8942ef"
EXPECTED_LINE = "واش كتبيع بزاف، ولكن باقي ما عارفش شحال كيبقى ليك فالأخير؟"
SCRIPT_SHA256 = "be42465dd34ac08164052154fde1fc8eda35af4bbc6ee1fb651566ceb989d824"
MINIMUM_RAM_BYTES = 12_000_000_000
MINIMUM_FREE_DISK_BYTES = 10_000_000_000

CANDIDATES = [
    {
        "file": "silma-darija-line-01.wav",
        "sha256": "caf8b4c5f26e50b114eabfc730fd960cb9e4132057a286c9467ea5f70f2a6423",
        "sourceReport": "audition-report.json",
    },
    {
        "file": "silma-darija-line-01-local-arref.wav",
        "sha256": "e703185f6b1e3268e1c4046aba2a0e0c115788d1e1c7745d255de5641bc5e7a8",
        "sourceReport": "audition-local-arref-report.json",
    },
]

# Regular Git files use their published Git blob SHA-1. LFS files use the
# published content SHA-256. These values come from the pinned HF tree API.
FILES = [
    {"path": "config.json", "kind": "git-blob", "hash": "75dd37cfd62f7eb328ce034d6c235399691bcae8", "bytes": 2022},
    {"path": "generation_config.json", "kind": "git-blob", "hash": "d9e21d769871106d5c7457ae79942f13e90f26a6", "bytes": 216},
    {"path": "preprocessor_config.json", "kind": "git-blob", "hash": "9a698cb32c667a00526cf6703806a57f716cc29e", "bytes": 335},
    {"path": "processor_config.json", "kind": "git-blob", "hash": "806b2e13fc82235ad644cf89e351d5632c196a34", "bytes": 384},
    {"path": "tokenizer_config.json", "kind": "git-blob", "hash": "8e86b1497d4fd06de1cdee1cf7229284d40dfd77", "bytes": 178304},
    {"path": "tokenizer.json", "kind": "sha256", "hash": "ee1160efb177f09f86c3c31b94761ab797776d108eb2f4aa8c26ec604368e177", "bytes": 12603093},
    {"path": "tekken.json", "kind": "sha256", "hash": "2a88a9b8fdbb6d1c65de7a0539a7f8f00ffb8d9e9d630b1c19c852dac48375bc", "bytes": 12867460},
    {"path": "onnx/audio_encoder_q4.onnx", "kind": "sha256", "hash": "637c2c207b576f68e1c5b248745452cc44eb78623014cfdb2bebc3d7494b813b", "bytes": 415778},
    {"path": "onnx/audio_encoder_q4.onnx_data", "kind": "sha256", "hash": "ccc72b5b05700c8cfe882786d369119546548fb1e1cd43037593e6a2e225fb3d", "bytes": 661142528},
    {"path": "onnx/decoder_model_merged_q4.onnx", "kind": "sha256", "hash": "86b16b9677b88d78d6a8a338120e588df696794cbd0bba9888d79ef359c5c555", "bytes": 290208},
    {"path": "onnx/decoder_model_merged_q4.onnx_data", "kind": "sha256", "hash": "d09b25574c4476f94baff870b8992340d64e2151bed7639719ed2c93aad10628", "bytes": 2006732800},
    {"path": "onnx/decoder_model_merged_q4.onnx_data_1", "kind": "sha256", "hash": "61ac1b2244519386512f3afcfcabc3dfa58027ce77874735734003554a2a0c46", "bytes": 257949696},
    {"path": "onnx/embed_tokens_q4.onnx", "kind": "sha256", "hash": "202fb30fc3b9fd508f80ad63e6040fc38b774a75a5a3c114f27a0f910f69a915", "bytes": 857},
    {"path": "onnx/embed_tokens_q4.onnx_data", "kind": "sha256", "hash": "61ac1b2244519386512f3afcfcabc3dfa58027ce77874735734003554a2a0c46", "bytes": 257949696},
]

NORMALIZATION_FILE = {
    "path": "normalization.py",
    "kind": "git-blob",
    "hash": "e6ea03e6b2c50edb198ccaba12c67c74082cefeb",
    "bytes": 21467,
}


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def verify_file(path: Path, expected: dict[str, Any]) -> dict[str, Any]:
    size = path.stat().st_size
    if size != expected["bytes"]:
        raise RuntimeError(f"Size mismatch for {expected['path']}: {size} != {expected['bytes']}")
    if expected["kind"] == "git-blob":
        # Only small regular Git metadata files use this branch.
        actual = git_blob_sha1(path.read_bytes())
    elif expected["kind"] == "sha256":
        # Stream multi-GB ONNX shards instead of loading them into RAM.
        actual = sha256_file(path)
    else:
        raise RuntimeError(f"Unknown hash kind: {expected['kind']}")
    if actual != expected["hash"]:
        raise RuntimeError(f"Hash mismatch for {expected['path']}: {actual} != {expected['hash']}")
    return {
        "path": expected["path"],
        "bytes": size,
        "hashKind": expected["kind"],
        "expectedHash": expected["hash"],
        "actualHash": actual,
        "verified": True,
    }


def save_report(report: dict[str, Any]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    temporary = REPORT_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(REPORT_PATH)


def verify_candidates() -> list[dict[str, Any]]:
    script_bytes = SCRIPT_PATH.read_bytes()
    if hashlib.sha256(script_bytes).hexdigest() != SCRIPT_SHA256:
        raise RuntimeError("Preferred audition script changed; refusing Voxtral QA")
    lines = script_bytes.decode("utf-8").splitlines()
    if len(lines) != 10 or len(script_bytes.decode("utf-8").rstrip("\n")) != 513 or len(script_bytes.decode("utf-8").split()) != 82:
        raise RuntimeError("Preferred script is not the pinned 513-character/82-word/ten-line version")
    if lines[0] != EXPECTED_LINE:
        raise RuntimeError("Preferred script first line differs from the audition reference")

    verified = []
    for item in CANDIDATES:
        path = OUTPUT / item["file"]
        source = json.loads((OUTPUT / item["sourceReport"]).read_text(encoding="utf-8"))
        if source.get("approval") != "pending-human-Moroccan-listening":
            raise RuntimeError(f"Source report approval state changed for {item['file']}")
        if source.get("candidate", {}).get("file") != item["file"]:
            raise RuntimeError(f"Source report candidate identity changed for {item['file']}")
        if source.get("candidate", {}).get("probe", {}).get("sha256") != item["sha256"]:
            raise RuntimeError(f"Source report hash changed for {item['file']}")
        if source.get("script", {}).get("original") != EXPECTED_LINE:
            raise RuntimeError(f"Source report transcript changed for {item['file']}")
        actual = sha256_file(path)
        if actual != item["sha256"]:
            raise RuntimeError(f"Candidate WAV hash mismatch for {item['file']}")
        verified.append({**item, "actualSha256": actual, "expectedText": EXPECTED_LINE, "verified": True})
    return verified


def initial_report() -> dict[str, Any]:
    return {
        "purpose": "Independent Darija-aware ASR QA of existing one-line auditions only; no synthesis or reel work.",
        "approval": "pending-human-Moroccan-listening",
        "reelWorkAuthorized": False,
        "technicalQaCompleted": False,
        "status": "initialized",
        "createdAt": utc_now(),
        "run": {
            "githubRunId": os.environ.get("GITHUB_RUN_ID"),
            "githubRunAttempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "githubSha": os.environ.get("GITHUB_SHA"),
        },
        "asrModel": {
            "id": MODEL_ID,
            "revision": MODEL_REVISION,
            "dtype": "q4",
            "device": "cpu",
            "license": "Apache-2.0 according to the pinned model card",
            "gated": False,
            "anonymousDownload": True,
            "provenanceLimit": "The ONNX conversion predates the official model's 2026-12-01 streaming_n_left_pad_tokens fix. Transformers.js applies its own single 32-token left pad; this is not represented as the latest official checkpoint.",
            "officialBaseModel": NORMALIZATION_ID,
            "officialLatestInspectedRevision": NORMALIZATION_REVISION,
        },
        "candidateInputs": verify_candidates(),
        "script": {
            "path": str(SCRIPT_PATH.relative_to(ROOT)),
            "sha256": SCRIPT_SHA256,
            "characters": 513,
            "words": 82,
            "lines": 10,
            "expectedLine": EXPECTED_LINE,
        },
        "downloads": [],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True, help="Scratch directory outside Git for model artifacts")
    args = parser.parse_args()
    model_dir = args.model_dir.resolve()
    if model_dir == ROOT or (ROOT in model_dir.parents and ".arena" not in model_dir.parts):
        raise RuntimeError("Model directory must be outside the repository or inside .arena scratch")

    report = None
    try:
        report = initial_report()
        save_report(report)
        total_bytes = sum(item["bytes"] for item in FILES) + NORMALIZATION_FILE["bytes"]
        free_bytes = shutil.disk_usage(model_dir.parent if model_dir.parent.exists() else ROOT).free
        if free_bytes < MINIMUM_FREE_DISK_BYTES:
            raise RuntimeError(f"Insufficient free disk for verified download: {free_bytes} < {MINIMUM_FREE_DISK_BYTES}")
        ram_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        report["resources"] = {
            "requiredModelBytes": total_bytes,
            "freeDiskBytes": free_bytes,
            "totalRamBytes": ram_bytes,
            "minimumRamBytes": MINIMUM_RAM_BYTES,
        }
        if ram_bytes < MINIMUM_RAM_BYTES:
            raise RuntimeError(f"Insufficient RAM for q4 CPU inference: {ram_bytes} < {MINIMUM_RAM_BYTES}")

        from huggingface_hub import hf_hub_download

        model_dir.mkdir(parents=True, exist_ok=True)
        for expected in FILES:
            print(f"Downloading {expected['path']} ({expected['bytes']} bytes)", flush=True)
            downloaded = Path(hf_hub_download(
                repo_id=MODEL_ID,
                revision=MODEL_REVISION,
                filename=expected["path"],
                local_dir=model_dir,
                local_dir_use_symlinks=False,
                token=False,
            ))
            result = verify_file(downloaded, expected)
            report["downloads"].append(result)
            save_report(report)

        print("Downloading official Arabic ASR evaluation normalization", flush=True)
        normalization = Path(hf_hub_download(
            repo_id=NORMALIZATION_ID,
            revision=NORMALIZATION_REVISION,
            filename=NORMALIZATION_FILE["path"],
            local_dir=model_dir,
            local_dir_use_symlinks=False,
            token=False,
        ))
        normalization_result = verify_file(normalization, NORMALIZATION_FILE)
        report["normalization"] = {
            "id": NORMALIZATION_ID,
            "revision": NORMALIZATION_REVISION,
            "file": NORMALIZATION_FILE["path"],
            **normalization_result,
        }
        report["resources"]["totalRamBytes"] = ram_bytes
        report["status"] = "download-complete"
        report["downloadCompletedAt"] = utc_now()
        save_report(report)
        print(json.dumps({"status": report["status"], "verifiedFiles": len(report["downloads"]) + 1, "modelDir": str(model_dir)}, indent=2), flush=True)
    except Exception as error:
        if report is None:
            report = {
                "purpose": "Independent Darija-aware ASR QA only; input validation failed before model download.",
                "approval": "pending-human-Moroccan-listening",
                "reelWorkAuthorized": False,
                "technicalQaCompleted": False,
                "createdAt": utc_now(),
            }
        report["status"] = "failed"
        report["fatal"] = repr(error)
        report["finishedAt"] = utc_now()
        save_report(report)
        raise


if __name__ == "__main__":
    main()
