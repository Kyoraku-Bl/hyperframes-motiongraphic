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
