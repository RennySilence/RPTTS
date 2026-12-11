# Third-party code and models used by the TTS worker

RTTS Custom installs these with `setup_engines.ps1` (each in its own Python environment) and downloads the model
files the first time a voice is picked, from Hugging Face, pinned to one commit and checked by SHA-256. Nothing is
bundled with RTTS, and nothing runs anywhere but on your PC.

| Engine | Code | Model weights |
| --- | --- | --- |
| Chatterbox, Chatterbox Turbo, Chatterbox Nano | [resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox) (MIT, commit ab55923). Its S3Gen decoder is adapted from [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) (Apache-2.0). Watermarking: [resemble-ai/Perth](https://github.com/resemble-ai/Perth) (MIT) | [ResembleAI/chatterbox](https://huggingface.co/ResembleAI/chatterbox), [chatterbox-turbo](https://huggingface.co/ResembleAI/chatterbox-turbo), [chatterbox-nano](https://huggingface.co/ResembleAI/chatterbox-nano) (MIT) |
| Pocket TTS | [kyutai-labs/pocket-tts](https://github.com/kyutai-labs/pocket-tts) 4.0.1 (MIT) | [kyutai/pocket-tts-without-voice-cloning](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning) (CC BY 4.0): English and (RPTTS 0.9.1) Italian. Japanese (RPTTS 0.9.1): [takuma104/pocket-tts-ja-cc](https://huggingface.co/takuma104/pocket-tts-ja-cc) (CC BY 4.0), takuma104's fine-tune of Kyutai's [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) (CC BY 4.0, Kyutai, arXiv 2509.06926) |
| Qwen3-TTS 0.6B / 1.7B | [faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts) 0.5.4 (MIT), qwen-tts-hf 0.1.1.post1 (Apache-2.0, a Transformers 5 build of [QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)) | [Qwen3-TTS-12Hz-0.6B-CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice), [1.7B-CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) (Apache-2.0) |

Resemble AI retired Chatterbox in August 2026: the code and models stay public under MIT but are no longer
maintained. Every Chatterbox output carries Resemble's PerTh watermark (inaudible), as in Resemble's own code; RTTS
applies it to each streamed piece.

## Changes made here (tts_worker/engines)

- `chatterbox_engine.py`: Resemble's T3 sampling loops (`T3.inference`, `T3.inference_turbo`) turned into
  generators, and streaming added the way CosyVoice 2 streams its decoder (flow model on all tokens so far with the
  look-ahead held back, a fixed noise buffer, vocoder mel / source / speech cache with cross-fades). Fixed a length
  bug in the flow model's `finalize=False` path, which Resemble's code never uses. The flow estimator runs in fp16
  as CUDA graphs over padded, masked lengths.
- `t3_graph.py`: T3's GPT-2 (Turbo / Nano) and Llama (standard, with classifier-free guidance) decoding step
  re-implemented over a fixed-size cache and captured as a CUDA graph; same weights and sampling rules (checked:
  logits identical to Hugging Face's in fp32).
- `pocket_engine.py`: Pocket TTS's Hugging Face downloads mapped to RTTS's models folder.

## Pocket TTS voices

The built-in voices are Kyutai's precomputed states of recordings from these sources (see
[kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices)):

| Voices | Source | Licence |
| --- | --- | --- |
| Alba | alba-mackenna | CC BY 4.0 |
| Anna, Azelma, Charles, Eponine, Eve, Fantine, George, Jane, Mary, Michael, Paul, Vera | VCTK | CC BY 4.0 |
| Bill, Caro, Peter, Stuart | voice-zero (LibriVox) | CC0 |
| Javert, Marius | voice donations | CC0 |
| Cosette | Expresso | CC BY-NC 4.0 (non-commercial use only) |
| Jean | EARS | CC BY-NC 4.0 (non-commercial use only) |

Italian (RPTTS 0.9.1): Giovanni speaks Italian natively (Common Voice, CC0); the other Italian voices are the speakers
above, as Kyutai computed them for its Italian model (same sources and licences). Kyutai's Spanish, German,
Portuguese, French and Dutch speakers are not offered.

German and Portuguese (RPTTS 0.9.2): Kyutai's own German and Portuguese models (same repository and licence, CC BY
4.0). Juergen speaks German natively and Rafael Portuguese; Kyutai publishes their states with the models under the
repository's licence but doesn't document the source recordings (its README links `de-DE-juergen.mp3` and
`g-Vi8PgmSY0-enhanced-v2.wav` on an undocumented branch). The other German and Portuguese voices are the speakers
above, as Kyutai computed them for each model (same sources and licences). Kyutai's Spanish, French, Italian and
Dutch speakers are not offered with these models.

### Pocket TTS Russian (RPTTS 0.9.2)

Model: [ArtShtorm/Shtorm-PocketTTS-RU](https://huggingface.co/ArtShtorm/Shtorm-PocketTTS-RU) v2 "fast"
(`model_fast.safetensors`, `config.yaml`, `tokenizer.model`; weights CC BY 4.0), by ArtShtorm, fine-tuned from
Kyutai's Pocket TTS (CC BY 4.0; the card: "Основа — Kyutai pocket-tts © Kyutai Labs"). Made for reading books, with
voice cloning and no voices of its own. Its card asks for voice cloning only with the voice owner's explicit
consent and forbids impersonation and disinformation. Known limits from the card: Latin letters and digits aren't
supported (RPTTS writes digits as Russian words and spells Latin letters in Cyrillic before it speaks), stress marks
help (translated text has none), pauses at punctuation are sometimes long, and the volume can drop towards the end
of a long piece.

Its six voices (`models\pocket-voices\ru\*.wav`, packed with RPTTS) are short Russian recordings made for RPTTS on
the developer's PC with Qwen3-TTS 1.7B (Apache-2.0) and its built-in speakers Vivian, Serena, Sohee, Ryan, Aiden and
Uncle Fu speaking a neutral sentence (`benchmarks/checks/voice_refs.py --passage ru`): synthetic voices, nobody's
recording, like the Chatterbox voices made from the same speakers. RPTTS turns each into a voice state the first
time it is used and keeps it in `models\pocket-tts\russian\embeddings\`.

### Pocket TTS Korean (RPTTS session 37)

Model: [seastar105/pocket-tts-korean-100m](https://huggingface.co/seastar105/pocket-tts-korean-100m) (commit
`fed23331d461a7a0bfc6bfa30ca6b0099f4e9ad3`; `korean.yaml`, `model.safetensors`, `tokenizer.model`; weights **CC BY
4.0**), by seastar105: a community model, not an official Kyutai release. A 6-layer student depth-distilled from the
author's 24-layer Korean teacher (seastar105/pocket-tts-korean-300m), initialised from Kyutai's English Pocket TTS
(CC BY 4.0), trained on seastar105/emilia-yodas-ko-filtered-pocket-tts; Mimi codec frozen. Voice cloning, no voices of
its own. Its card asks for voice prompts from speakers who consented to voice cloning. Known limits from the card:
English reading is very poor (Korean only in practice), numbers / abbreviations / rare names untested (RPTTS writes
digits as Korean words before it speaks; Latin letters are left as they are).

Its six voices (`models\pocket-voices\ko\*.wav`, packed with RPTTS) are short Korean recordings made for RPTTS on
the developer's PC with Qwen3-TTS 1.7B (Apache-2.0) and its built-in speakers Sohee (Qwen's native Korean speaker),
Vivian, Serena, Ryan, Aiden and Uncle Fu speaking a neutral sentence (`benchmarks/checks/voice_refs.py --passage
ko`): synthetic voices, nobody's recording, like the Russian ones. RPTTS turns each into a voice state the first time
it is used and keeps it in `models\pocket-tts\korean\embeddings\`.

### Pocket TTS Indonesian (RPTTS session 38)

Model: [anak10thn/pocket-tts-indonesian](https://huggingface.co/anak10thn/pocket-tts-indonesian) (commit
`17257664e384561c957b02ac92edd1a24807f0e5`, the revision its card's usage names; `indonesian_6l.yaml`,
`6l/model.safetensors`, `tokenizer.model`; weights **CC BY 4.0**, following its training data), by anak10thn: a
community model, not an official Kyutai release. The 6-layer student its card recommends, depth-distilled from the
author's 24-layer Indonesian teacher, initialised from Kyutai's English Pocket TTS (CC BY 4.0), trained on 502 hours of
the LEMAS Indonesian speech dataset (LEMAS-Project/LEMAS-Dataset-train). Voice cloning. RPTTS runs it with the EOS
threshold its card recommends (-6.0), writes digits as Indonesian words and leaves out characters its tokenizer
doesn't know before it speaks.

Its four voices (`models\pocket-voices\id\*.wav`, packed with RPTTS) are the Common Voice 22.0 Indonesian prompts the
model's author picked for it (its `voices/` folder): four volunteers' recordings from Mozilla Common Voice, released
under **CC0 1.0** (public domain), resampled to 24 kHz. RPTTS turns each into a voice state the first time it is used
and keeps it in `models\pocket-tts\indonesian\embeddings\`.

### Pocket TTS Japanese (RPTTS 0.9.1)

Model: [takuma104/pocket-tts-ja-cc](https://huggingface.co/takuma104/pocket-tts-ja-cc) (weights CC BY 4.0), by
takuma104, fine-tuned from Kyutai's Pocket TTS (CC BY 4.0). Its model card asks users to credit the model and the
original: **Pocket TTS Japanese by takuma104, based on Pocket TTS by Kyutai.** It was trained only on material its
card lists as usable this way: YODAS3 Japanese (CC BY 3.0; YODAS v3, Chen et al., Interspeech 2026), the CC BY part of
Emilia-YODAS Japanese (CC BY 4.0; Emilia, He et al., arXiv:2501.15907) and synthetic speech made with Irodori-TTS
(MIT) from CC BY / CC BY-SA / public-domain texts. Its CC BY-NC sibling (`takuma104/pocket-tts-ja`) is not used.

Its ten voices are short recordings the model's author made with Irodori-TTS-v4.1-Small (MIT) from text descriptions
(nobody's voice; `voices/voices.json` describes them), downloaded with the model. RPTTS turns each into a voice state
the first time it is used and keeps it next to them (`embeddings\`). The card points to Pocket TTS's prohibited uses,
which include impersonating or cloning a voice without explicit and lawful consent and presenting generated speech
as genuine recordings of real people or events. Known limits from the card: about 5 % of test sentences misread,
rare looping, short trailing sounds.
