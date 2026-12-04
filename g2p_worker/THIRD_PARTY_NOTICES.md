# Third-party code used by Kokoro's Japanese and Mandarin reader

RPTTS 0.9.1. Kokoro's Japanese and Mandarin voices were made with misaki's readings (text to phonemes). RPTTS reads
those two languages with misaki in a small helper process (`g2p_worker\worker.py`), in its own Python environment
(`.venv-languages`), which `setup_languages.ps1` installs from PyPI (versions pinned in `requirements-languages.txt`).
Nothing is bundled with RPTTS: the packages come from PyPI only when you set this up. No models, no graphics card:
dictionaries only, on the processor. Messages are never written to its log.

| Package | Version | Licence | What it does here |
| --- | --- | --- | --- |
| [misaki](https://github.com/hexgrad/misaki) (hexgrad) | 0.9.4 | Apache-2.0 | Kokoro's own grapheme-to-phoneme library: its cutlet reader (Japanese) and ZHG2P (Mandarin), in the modes Kokoro v1.0's voices were made with |
| [fugashi](https://github.com/polm/fugashi) | 1.5.2 | MIT, and BSD-3-Clause for the bundled [MeCab](https://taku910.github.io/mecab/) (Taku Kudo, Nippon Telegraph and Telephone Corporation) | Splits Japanese into words |
| [unidic-lite](https://github.com/polm/unidic-lite) | 1.0.8 | MIT; the [UniDic](https://clrd.ninjal.ac.jp/unidic/) dictionary in it: BSD-3-Clause (The UniDic Consortium) | MeCab's Japanese dictionary |
| [jaconv](https://github.com/ikegami-yukino/jaconv) | 0.5.0 | MIT | Kana conversion |
| [mojimoji](https://github.com/studio-ousia/mojimoji) | 0.0.13 | Apache-2.0 | Full-width / half-width conversion |
| [jieba](https://github.com/fxsjy/jieba) | 0.42.1 | MIT | Splits Chinese into words |
| [pypinyin](https://github.com/mozillazg/python-pinyin) | 0.55.0 | MIT | Chinese characters to pinyin with tones |
| [cn2an](https://github.com/Ailln/cn2an) | 0.5.24 | MIT | Numbers to Chinese words |
| [proces](https://github.com/Ailln/proces) | 0.1.7 | MIT | Text clean-up (used by cn2an) |
| [ordered-set](https://github.com/rspeer/ordered-set) | 4.1.0 | MIT | (used by misaki) |
| [addict](https://github.com/mewwts/addict) | 2.4.0 | MIT | (used by misaki) |
| [regex](https://github.com/mrabarnett/mrab-regex) | 2026.12.2 | Apache-2.0 AND CNRI-Python | (used by misaki) |

Each package's full licence text is in its folder under `.venv-languages\Lib\site-packages\` (`*.dist-info`). The
Python interpreter of the environment is CPython 3.12 (PSF License), downloaded by uv from Astral's releases.

## Changes made here

- None to the packages. `g2p_worker/worker.py` (RPTTS's own code) imports misaki's cutlet reader directly instead of
  `misaki.ja`, which needs pyopenjtalk at import time for a mode Kokoro v1.0's voices don't use. Words in Latin
  letters are read by RPTTS itself, with eSpeak NG's English (as Kokoro reads English), before the rest goes to the
  helper.
