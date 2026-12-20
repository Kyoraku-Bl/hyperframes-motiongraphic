# Darija audition comparison — unapproved

**Status:** technical auditions only. No candidate has been inserted into the reel, aligned, mixed, captioned, rendered, or approved for publication. SILMA does not advertise Darija support; automated ASR cannot establish Moroccan accent or listening quality.

| Check | Hosted, English synthetic reference | Local pinned, Arabic synthetic reference |
|---|---:|---:|
| Candidate | `silma-darija-line-01.mp3` | `silma-darija-line-01-local-arref.mp3` |
| Duration | 3.996 s | 4.278 s |
| Sample rate / channels | 24 kHz / mono | 24 kHz / mono |
| Peak | 0.9852 | 0.7359 |
| Full-scale samples | Not measured in the first report | 0 |
| Integrated loudness | Not measured in the first report | −19.09 LUFS |
| True peak | Not measured in the first report | −2.61 dBTP |
| Corrected character similarity | 0.9057 | 0.9541 |
| Corrected word error rate | 0.4545 (5/11) | 0.3636 (4/11) |
| Approval | Pending human Moroccan listening | Pending human Moroccan listening |

## Unbiased ASR transcripts

Expected line:

> واش كتبيع بزاف، ولكن باقي ما عارفش شحال كيبقى ليك فالأخير؟

Hosted candidate:

> واش كتب يا باكن باقي ما عرفش حال كيبقى ليك فالأخير

Local candidate:

> واشك تبع بزاف ولكن باقي ما عرفش حال كيبقى ليك فالأخير.

The local Arabic-reference result is cleaner by these automated metrics, but both transcripts contain wording errors. These values are not a pass/fail linguistic certification and do not prove that the synthesized audio is acceptable.

## Provenance and QA

- Both references are Audar `demo_male_1` synthetic gallery audio, not real-person recordings. The published captions supply the exact reference transcripts after removing only non-spoken expression tags. Audar's license and provenance notices are included in this directory.
- The local run used pinned SILMA source `409fb713514bad72613993258012aecc3ae67785`, model revision `226dd7a65cadf51f9a6dbe3953fc89003b3844d5`, and Vocos revision `0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21`. Model and vocoder hashes verified.
- Local inference used the original unvocalized Darija line, seed 42, 16 NFE steps, CPU, and disabled NeMo normalization, CATT diacritization, and automatic reference transcription.
- The second hosted request stopped at ZeroGPU's anonymous quota. No token, account, or bypass was used.
- Existing local WAV SHA-256 was verified before QA recovery; synthesis was not repeated. The candidate audio is unchanged by metric correction.
- Version 1 metrics incorrectly counted Arabic punctuation as word errors. Version 2 removes punctuation and preserves Arabic letters. Original values and the correction record remain in each JSON report; `scripts/arena_budgetly_audition_metrics.py` is idempotent.

## Required before any reel work

A qualified Moroccan listener must approve the actual audio for accent, intelligibility, wording, and naturalness. Only after that approval should ASR alignment, slot fitting, mix, caption regeneration, composition checks, render, and publication verification begin.

<!-- VOXTRAL_QA_START -->
## Independent Voxtral Arabic ASR — unapproved

Hosted run: `50652913327`. Runtime/geometry checks passed for 2/2 candidates; candidate WAV hashes unchanged: **yes**.

Model: `onnx-community/Voxtral-Mini-4B-Realtime-Arabic-ONNX` at `f98e5c0c17f3d0cf706f9d43d70d1c6579830cf8`, q4 CPU, greedy decoding, with an audio-backed generation limit and encoder/decoder instrumentation.

| Candidate | Raw Voxtral transcript | Existing generic WER | Mistral-normalized WER | Mistral-normalized CER |
|---|---|---:|---:|---:|
| `silma-darija-line-01.wav` | واش كتب ياباك باقي ما عارف اشحال كيبقى ليك فالاخير؟ | 0.5455 | 0.4167 | 0.1930 |
| `silma-darija-line-01-local-arref.wav` | واش كتبيع بزاف ولكن باقي ما عارف شحال كيبقى ليك فالأخير | 0.0909 | 0.0833 | 0.0175 |

The generic WER uses the same punctuation-safe version-2 normalization as the earlier Whisper results. Mistral-normalized WER/CER use the official `normalize_arabic_asr` policy at model revision `9c6bfcd47a6c5f8937270b8c56f5ceecda8942ef`; its clitic and alias rules can change token boundaries, so the columns are not interchangeable.

**Provenance limit:** this ONNX conversion predates the official model's December 1 streaming-left-padding configuration fix. Transformers.js applies its own single 32-token left pad. This is independent ASR evidence, not the latest official checkpoint and not a linguistic certification.

ASR wording errors can come from either synthesis or recognition. Similarity/WER/CER does not establish Moroccan accent, naturalness, exact spoken wording, commercial usability, or listening approval. Approval remains **pending human Moroccan listening**; no reel insertion, alignment, mix, caption regeneration, render, or publication is authorized.
<!-- VOXTRAL_QA_END -->
