# Unapproved local SILMA Darija audition — rights and provenance

- Candidate only; not approved, inserted into the reel, or endorsed by SILMA or AudarAI.
- Synthesis: local CPU using SILMA source `409fb713514bad72613993258012aecc3ae67785` and model `silma-ai/silma-tts` at `226dd7a65cadf51f9a6dbe3953fc89003b3844d5`; checkpoint SHA-256 `f43256d0b78b8803c638aed0875da5a4b372b4a784690a0156e5baff14f7336c`.
- SILMA code is MIT and its model card marks weights Apache-2.0. SILMA advertises Arabic/English, not Darija; Moroccan output remains unvalidated.
- Vocoder: `charactr/vocos-mel-24khz` at `0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21` (MIT); model SHA-256 `97ec976ad1fd67a33ab2682d29c0ac7df85234fae875aefcc5fb215681a91b2a`.
- Reference: `audarai/Audar-TTS-V1-Flash` / `samples/demo_male_1_ar.wav` at `addf2d80538edab4de2103843678825bc11ddce1`; SHA-256 `5b5178a399f3106d4fca48f2090546631bf4d96b6babfe56914c08f141d84164`.
- Audar describes `demo_male_1` as a synthetic interpolated male voice that does not replicate or resemble a real individual and says gallery voices are free to use.
- The reference transcript equals the official gallery caption after removing only non-spoken inline expression control tags; no words are cut or reordered.
- Reference preparation is limited to edge-silence trimming and, if needed, uniform whole-file tempo adjustment. Exact operations and hashes are in the adjacent QA report; this is a modification notice, not an AudarAI endorsement.
- The original Darija line is submitted without added tashkeel. NeMo normalization, CATT diacritization, and automatic reference transcription are disabled and guarded to fail closed.
- AudarAI Open License v1.0 permits commercial Outputs without a revenue cap; a license copy is included. Third-party rights and applicable law still apply.
- No hosted GPU quota, NeuCodec weights, gated model, real-person reference, account, API key, or access-control bypass was used.
- Automated ASR/signal checks do not establish Moroccan accent, wording quality, or listening approval.

Reference caption: https://huggingface.co/audarai/Audar-TTS-V1-Flash/blob/addf2d80538edab4de2103843678825bc11ddce1/README.md#voice-gallery
Audar license: https://www.audarai.com/license/audarai-open-license-v1.0/
SILMA model: https://huggingface.co/silma-ai/silma-tts/blob/226dd7a65cadf51f9a6dbe3953fc89003b3844d5/README.md
SILMA source: https://github.com/SILMA-AI/silma-tts/tree/409fb713514bad72613993258012aecc3ae67785
