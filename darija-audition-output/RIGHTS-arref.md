# Unapproved SILMA Darija audition — rights and provenance

- Candidate only; not approved, inserted into the reel, or endorsed by SILMA or AudarAI.
- Synthesis: official public SILMA Space `silma-ai/silma-tts-v1-demo` at `fa37bc0dd1e7320cd19776278f78b9beebeebf41`, endpoint `/do_inference`, called anonymously.
- SILMA model documentation: `silma-ai/silma-tts` at `226dd7a65cadf51f9a6dbe3953fc89003b3844d5` (Apache-2.0). The hosted app does not pin that model revision internally.
- Reference: `audarai/Audar-TTS-V1-Flash` / `samples/demo_male_1_ar.wav` at `addf2d80538edab4de2103843678825bc11ddce1`; SHA-256 `5b5178a399f3106d4fca48f2090546631bf4d96b6babfe56914c08f141d84164`.
- Audar describes `demo_male_1` as a synthetic interpolated male voice that does not replicate or resemble a real individual and says gallery voices are free to use.
- The reference transcript equals the official gallery caption after removing only non-spoken inline expression control tags; no words are cut or reordered.
- Reference preparation is limited to edge-silence trimming and, if needed, uniform whole-file tempo adjustment to meet SILMA's limit. Exact operations and hashes are in the adjacent QA report; this is a modification notice, not an AudarAI endorsement.
- AudarAI Open License v1.0 permits commercial Outputs without a revenue cap; a license copy is included beside this notice. Third-party rights and applicable law still apply.
- No NeuCodec weights, gated model, real-person reference, account, API key, or access-control bypass was used.
- Automated ASR/signal checks do not establish Moroccan accent, wording quality, or listening approval.

Source: https://huggingface.co/audarai/Audar-TTS-V1-Flash/blob/addf2d80538edab4de2103843678825bc11ddce1/README.md#voice-gallery
License: https://www.audarai.com/license/audarai-open-license-v1.0/
