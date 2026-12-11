# Third-party code and models used by "Translate my speech"

RTTS Custom installs the runtime with `setup_engines.ps1 -Engine translate` (its own Python environment,
`.venv-translate`) and downloads a language's translation model the first time translation is switched on for that
language: pinned to one commit / release, checked by size and SHA-256, then converted once on this PC into a
CTranslate2 int8 model (`translate_worker/convert.py`). Nothing is bundled with RTTS, and nothing runs anywhere but
on your PC.

## Code (runtime)

| Package | Version | Licence | Source |
| --- | --- | --- | --- |
| CTranslate2 | 4.9.1 | MIT | [OpenNMT/CTranslate2](https://github.com/OpenNMT/CTranslate2), PyPI `ctranslate2` |
| SentencePiece | 0.2.3 | Apache-2.0 | [google/sentencepiece](https://github.com/google/sentencepiece), PyPI `sentencepiece` |
| NumPy | 2.5.5 | BSD-3-Clause | PyPI `numpy` (CTranslate2 needs it) |
| PyYAML | 6.0.4 | MIT | PyPI `pyyaml` (CTranslate2 needs it) |

The CTranslate2 Windows wheel ships Intel's OpenMP runtime (`libiomp5md.dll`, Intel Simplified Software License /
redistributable), oneDNN (Apache-2.0) and, unused here, CUDA / cuDNN libraries for its graphics card mode (NVIDIA's
redistributable licences). RTTS only ever uses `device="cpu"`.

## Models

| Language | Model | Licence | Author / source | Files RTTS keeps |
| --- | --- | --- | --- | --- |
| English -> Japanese | FuguMT en-ja ([staka/fugumt-en-ja](https://huggingface.co/staka/fugumt-en-ja), commit `fbb91252110cf97d90291eb808629ab0b10f7928`) | **CC BY-SA 4.0** | Satoshi Takahashi ([s-taka/fugumt](https://github.com/s-taka/fugumt), [blog](https://staka.jp/wordpress/?p=413)) | `models\translate\fugumt-en-ja\` (int8 conversion, SentencePiece models, the original README) |
| English -> Mandarin (simplified characters) | OPUS-MT / Tatoeba-MT eng-zho `opus-2021-02-23` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-zho/opus-2021-02-23.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-zho/README.md)) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-zh\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Polish (session 8) | OPUS-MT / Tatoeba-MT eng-pol `opus-2021-02-19` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-pol/opus-2021-02-19.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-pol/README.md)) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-pl\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Italian (RPTTS 0.9.1) | OPUS-MT / Tatoeba-MT eng-ita `opus+bt-2021-04-14` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-ita/opus+bt-2021-04-14.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-ita/README.md)) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-it\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Portuguese (RPTTS 0.9.2) | OPUS-MT / Tatoeba-MT eng-por `opus+bt-2021-04-14` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-por/opus+bt-2021-04-14.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-por/README.md)); RTTS asks for Brazilian Portuguese (`>>pob<<`) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-pt\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Russian (RPTTS 0.9.2) | OPUS-MT / Tatoeba-MT eng-rus `opus+bt-2021-04-14` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-rus/opus+bt-2021-04-14.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-rus/README.md)) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-ru\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> German (RPTTS 0.9.2) | OPUS-MT / Tatoeba-MT eng-deu `opus+bt-2021-04-13` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-deu/opus+bt-2021-04-13.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-deu/README.md)) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-de\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Arabic (RPTTS 0.9.2) | OPUS-MT / Tatoeba-MT eng-ara `opus-2021-02-23` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-ara/opus-2021-02-23.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-ara/README.md)); RTTS asks for Modern Standard Arabic (`>>ara<<`) | **CC BY 4.0** (the release's own LICENSE file) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-en-ar\` (int8 conversion, SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md) |
| English -> Spanish (RPTTS session 36; the only Spanish model since session 37) | OPUS-MT eng-spa, Marian transformer ([Helsinki-NLP/opus-mt-en-es](https://huggingface.co/Helsinki-NLP/opus-mt-en-es), commit `5bc4493d463cf000c1f0b50f8d56886a392ed4ab`; the Hugging Face port of Tatoeba-MT [opus-2020-08-18](https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-spa)) | **Apache-2.0** (the Hugging Face card; the original Tatoeba-MT release is CC BY 4.0) | Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT | `models\translate\opus-mt-en-es\` (CTranslate2 int8 model, both SentencePiece models, `ORIGINAL-README.md`, `NOTICE.txt`, `rtts-model.json`); converted on this PC, weights otherwise unchanged |
| English -> Korean (RPTTS session 37) | OPUS-MT / Tatoeba-MT tc-big eng-kor `opusTCv20210807-sepvoc_transformer-big_2022-07-28` ([release](https://object.pouta.csc.fi/Tatoeba-MT-models/eng-kor/opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip), [README](https://github.com/Helsinki-NLP/Tatoeba-Challenge/blob/master/models/eng-kor/README.md); the model of [Helsinki-NLP/opus-mt-tc-big-en-ko](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-ko), whose port keeps only the Korean vocabulary, so RPTTS converts the original release with both) | **CC BY 4.0** (the release's own LICENSE file and the Hugging Face card) | Language Technology Research Group, University of Helsinki (Jörg Tiedemann et al.) | `models\translate\opus-mt-tc-big-en-ko\` (CTranslate2 int8 model with separate source / target vocabularies, both SentencePiece models, ORIGINAL-LICENSE, ORIGINAL-README.md, `NOTICE.txt`, `rtts-model.json`); converted on this PC, weights otherwise unchanged |
| English -> Indonesian (RPTTS session 38) | OPUS-MT en-id, Marian transformer-align ([Helsinki-NLP/opus-mt-en-id](https://huggingface.co/Helsinki-NLP/opus-mt-en-id), commit `6e4c52d61a6b16fe3509b0267cbfec65011b860b`; the Hugging Face port of OPUS-MT [opus-2019-12-18](https://github.com/Helsinki-NLP/OPUS-MT-train/blob/master/models/en-id/README.md)) | **Apache-2.0** (the Hugging Face card; the original OPUS-MT release is CC BY 4.0) | Helsinki-NLP (University of Helsinki), OPUS-MT | `models\translate\opus-mt-en-id\` (CTranslate2 int8 model, both SentencePiece models, `ORIGINAL-README.md`, `NOTICE.txt`, `rtts-model.json`); converted on this PC, weights otherwise unchanged |
| (compared, not used) English -> Mandarin | OPUS-MT eng-zho `opusTCv20210807+bt_transformer-big_2022-05-14` | CC BY 4.0 | University of Helsinki | `models\translate\opus-mt-big-en-zh\` (only on the PC it was measured on) |

Notes on the licences, from the sources themselves (2026-12-02):

- **FuguMT**: the author's README gives the model's licence as CC BY-SA 4.0 and asks that fine-tuned versions follow
  it; it also says the model "is published for research purposes" and that the author gives no guarantee and takes
  no responsibility for results of its use. The author asks for a link to the blog when citing. FuguMT was trained on
  corpora including JESC and JSNLI (CC BY-SA 4.0), KFTT (CC BY-SA 3.0), WikiMatrix (CC BY-SA) and Tatoeba (CC BY 2.0
  FR) (the author's acknowledgements).
- **OPUS-MT** (Chinese, Polish, Italian, Portuguese and Russian): each release zip contains the full CC BY 4.0 licence text; Helsinki's OPUS-MT pages say the
  pre-trained models are CC BY 4.0. (The Hugging Face copy `Helsinki-NLP/opus-mt-en-zh` is tagged Apache-2.0; the
  Tatoeba Challenge *training data* is CC BY-NC-SA 4.0. RTTS uses the release zip and its own licence file.)

## Changes made here

- `translate_worker/convert.py`: the FuguMT weights (`pytorch_model.bin`, a PyTorch pickle) are read without
  PyTorch by a restricted reader that refuses anything but tensors, then written into CTranslate2's Transformer spec
  the way CTranslate2's own MarianMTLoader maps them, and quantized to int8. Checked: the float32 conversion's greedy
  output is identical to the original model in Hugging Face transformers on 20 test lines
  (`benchmarks/checks/translate_parity.py`). The OPUS-MT release is converted with CTranslate2's `OpusMTConverter`.
- The models' weights are otherwise unchanged (quantization only). RTTS adds no training and no fine-tuning.

## If RTTS Custom is ever packaged with these models (redistribution)

Today nothing is redistributed: each player's copy downloads the models from the original sources. If an installer
or archive ever ships the converted models (`models\translate\...`), it must:

1. **FuguMT (CC BY-SA 4.0)**: credit Satoshi Takahashi and link the source (and preferably the blog), include or link
   the CC BY-SA 4.0 licence, say that the model was changed (converted to CTranslate2 int8), and distribute the
   converted model under CC BY-SA 4.0 too (share-alike; no added restrictions). Mention the author's
   "research purposes, no guarantee" statement.
2. **OPUS-MT (CC BY 4.0)**: credit the University of Helsinki's OPUS-MT / Tatoeba-MT project, link the release,
   include the licence (the release's `LICENSE`, kept as `ORIGINAL-LICENSE` next to the model) and say it was
   converted to CTranslate2 int8.
3. **Runtime**: keep the MIT / Apache-2.0 / BSD notices of CTranslate2, SentencePiece, NumPy and PyYAML (pip wheels
   carry them in their `.dist-info` folders), and Intel's OpenMP redistribution terms for `libiomp5md.dll`.
4. Keep this file and the models' `ORIGINAL-*` files with the models.
