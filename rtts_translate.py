"""RTTS Custom (session 6): "Translate my speech". A finished chat message is translated from English into the voice's
language on this PC, then spoken by the usual voice and character voice.

    Enter -> say(): the request is sent at once (a queued message is translated while the one before it plays)
          -> run_job: the translation (normally ready) replaces the text -> voice engine -> character voice -> output

The translator is CTranslate2 (int8, processor only, no PyTorch, no graphics card) in its own worker process
(translate_worker/worker.py, environment .venv-translate), started when translation is switched on and ended when it
is switched off. Only the model of the language that is picked is loaded.

What is sent to the translator is only ever plain text: a message is split at every tag ([laugh], <sigh>,
[laugh:long], [jsing] ...), the text between tags is translated, and the tags go back where they were. Words in the
player's dictionary travel as placeholders that must come back exactly once (checked; never silently lost).

Language pairs are data (MODELS / PAIRS below): a new pair is one more entry and a download, nothing else.
This file has no heavy imports: it is imported by RTTS even while translation is off.
"""

import json
import os
import queue
import re
import threading
import time
from pathlib import Path

# ----------------------------------------------------------------------------------------------- the models
# A model entry: where its files come from (pinned, checked by size and SHA-256), how it is turned into a
# CTranslate2 model once (recipe), how the worker calls it, and its licence. Sizes in bytes.
HF = "https://huggingface.co/%s/resolve/%s/%s"
_FUGU = ("staka/fugumt-en-ja", "fbb91252110cf97d90291eb808629ab0b10f7928")
TATOEBA = "https://object.pouta.csc.fi/Tatoeba-MT-models/"


def _hf(repo_rev, folder, items):
    repo, rev = repo_rev
    return [dict(name="%s/%s" % (folder, path), url=HF % (repo, rev, path), size=size, sha=sha)
            for path, size, sha in items]


MODELS = {
    "fugumt-en-ja": dict(
        name="FuguMT (English to Japanese)", src="en", tgt="ja", recipe="hf-marian", params="60M",
        files=_hf(_FUGU, "translate/downloads/fugumt-en-ja", [
            ("pytorch_model.bin", 121192965, "8b2d3d3b7da2f66dfd46187646dd1ea48918e9a5406f0153c497478432425fe8"),
            ("config.json", 1032, "5b4ff210716e782cc407508f1b68a29cd5563e807cbbd6f55985a625565958a5"),
            ("generation_config.json", 289, "449c2099e7ef43fd1ebd71d6e7d62dcf6b66831b01eda640b6f579498b3a0570"),
            ("source.spm", 768297, "92fcbf6449e47457866ec98891dab09ef625e57d9637fe3fdbbe44fc1a365b6d"),
            ("target.spm", 768297, "92fcbf6449e47457866ec98891dab09ef625e57d9637fe3fdbbe44fc1a365b6d"),
            ("vocab.json", 791091, "2c0b445181f51bdea35b976a909ba450447ca9d00a2e8d9c978ae1ef46ef964e"),
            ("special_tokens_map.json", 74, "5e4d1f5e759d74cb1c2fe1d165cfc62b5237aa904de759380cd6f43042eec723"),
            ("tokenizer_config.json", 42, "3694dea2589d0672ce7c10986b3f9f8e6b06c62dcfc78d62b91d197f77eb93a0"),
            ("README.md", 1266, "edc699b2385025b0a48c4cde79096332fcc31055df6fb227b01ab6dcd054874f")]),
        licence="CC BY-SA 4.0", author="Satoshi Takahashi (staka)",
        home="https://huggingface.co/staka/fugumt-en-ja", source_prefix="",
        styles=("xnum", "zx"), split="sentence", decode={"beam": 4}, disk_mb=65, ram_mb=110),
    "opus-mt-en-zh": dict(
        name="OPUS-MT (English to Chinese)", src="en", tgt="zh", recipe="opus-mt", params="77M",
        files=[dict(name="translate/downloads/opus-mt-en-zh.zip", url=TATOEBA + "eng-zho/opus-2021-02-23.zip",
                    size=289002938, sha="94a6ae35600ec289471f39afe17632e264810cdb7cba5921579e6f90a1cbcbb9",
                    unpack="translate/downloads/opus-mt-en-zh")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-zho",
        source_prefix=">>cmn_Hans<<", styles=("xnum", "zx"), split="sentence", decode={"beam": 1}, disk_mb=86,
        ram_mb=132),
    "opus-mt-big-en-zh": dict(
        name="OPUS-MT big (English to Chinese)", src="en", tgt="zh", recipe="opus-mt", params="~230M",
        files=[dict(name="translate/downloads/opus-mt-big-en-zh.zip",
                    url=TATOEBA + "eng-zho/opusTCv20210807+bt_transformer-big_2022-05-14.zip",
                    size=878468956, sha="9bfe340595d7c80fe869a2fe3dd4d03e2d9751514ff8c35724be464819b36a8e",
                    unpack="translate/downloads/opus-mt-big-en-zh")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-zho",
        source_prefix=">>cmn_Hans<<", styles=("xnum", "zx"), split="sentence", decode={"beam": 4}, disk_mb=249,
        ram_mb=286),
    # RTTS Custom (session 8): Polish. The same OPUS-MT / Tatoeba-MT family and recipe as Chinese (a Marian
    # "transformer", 6+6 layers, SentencePiece 32k); one target language, so no language token. FLORES-200 devtest
    # chrF 49.8 / BLEU 19.0 (the Tatoeba-Challenge results table), Tatoeba test chrF 67.3 / BLEU 47.5 (its README).
    # Measured here (translate_eval.py, references translate_lines.PL): beam 4 chrF 74.8 vs greedy 72.5 for +12 ms;
    # no broken-looking sentences; both placeholder styles 7/7; 86 MB converted, 130 MB loaded (translate_model_check).
    "opus-mt-en-pl": dict(
        name="OPUS-MT (English to Polish)", src="en", tgt="pl", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-pl.zip", url=TATOEBA + "eng-pol/opus-2021-02-19.zip",
                    size=289452816, sha="b8106bc3a1034649a06fb9a7a62b8267d1924fc273afe6032c4d58ea40a4865c",
                    unpack="translate/downloads/opus-mt-en-pl")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-pol",
        source_prefix="", styles=("xnum", "zx"), split="sentence", decode={"beam": 4}, disk_mb=86, ram_mb=130),
    # RPTTS 0.9.1: Italian, the same family and recipe as Polish (a Marian "transformer-align", one target language,
    # no language token), trained on OPUS + back-translations. Tatoeba test BLEU 48.3 / chrF 0.696 (its README).
    # Measured here (translate_eval.py, references translate_lines.IT): beam 4 chrF 76.3 vs greedy 75.1 for +18 ms;
    # no broken-looking sentences; placeholders 7/7 in both styles, "zx" first (names chrF 79 vs 77: with "xnum" the
    # model glued an article to names, "l'Kaito"); the accents it types as apostrophes are fixed (italian_accents).
    "opus-mt-en-it": dict(
        name="OPUS-MT (English to Italian)", src="en", tgt="it", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-it.zip", url=TATOEBA + "eng-ita/opus+bt-2021-04-14.zip",
                    size=267209615, sha="c122e572b85a31a8a6f7e52690a266768840fd4df81b50599bb6f7e489f8bc0d",
                    unpack="translate/downloads/opus-mt-en-it")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-ita",
        source_prefix="", styles=("zx", "xnum"), split="sentence", decode={"beam": 4}, disk_mb=86, ram_mb=130),
    # RPTTS 0.9.2: Portuguese and Russian, the same family and recipe as Polish and Italian (a Marian
    # "transformer-align", 6+6 layers, SentencePiece 32k, trained on OPUS + back-translations; the transformer-big
    # releases are about three times the size and time). Portuguese is a two-target model (European "por",
    # Brazilian "pob"): ">>pob<<" asks for Brazilian Portuguese, like every Portuguese voice here (eSpeak pt-br,
    # Kokoro, Piper Faber, Qwen3-TTS). Published (their READMEs): Portuguese Tatoeba test BLEU 43.8 / chrF 0.651,
    # tico19 eng-pob 48.2 / 0.725; Russian Tatoeba test BLEU 45.6 / chrF 0.652, newstest2019 27.1 / 0.540.
    "opus-mt-en-pt": dict(
        name="OPUS-MT (English to Portuguese)", src="en", tgt="pt", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-pt.zip", url=TATOEBA + "eng-por/opus+bt-2021-04-14.zip",
                    size=280280629, sha="566ca26aa9e8a0d3a161511265a56915460b4589c5d4720c83a0b77de35e147b", unpack="translate/downloads/opus-mt-en-pt")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-por",
        source_prefix=">>pob<<", styles=("xnum", "zx"), split="sentence", decode={"beam": 4}, disk_mb=86,
        ram_mb=130),
    "opus-mt-en-ru": dict(
        name="OPUS-MT (English to Russian)", src="en", tgt="ru", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-ru.zip", url=TATOEBA + "eng-rus/opus+bt-2021-04-14.zip",
                    size=281027061, sha="12ef1f0f47df54b94892a9a3bf17ed822a10fcce9515f4769090c6feb492212f", unpack="translate/downloads/opus-mt-en-ru")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-rus",
        source_prefix="", styles=("xnum", "zx"), split="sentence", decode={"beam": 4}, disk_mb=86, ram_mb=130),
    # RPTTS 0.9.2 phase 1: German and Arabic, the same family and recipe (6+6 layers, SentencePiece 32k; the
    # transformer-big releases are about three times the size and time). German: opus+bt (Tatoeba test BLEU 45.7 /
    # chrF 0.654, newstest2019 41.3 / 0.659). Arabic is a multi-target model (Standard Arabic "ara" and dialects):
    # ">>ara<<" asks for Modern Standard Arabic; the plain OPUS release (Tatoeba test 14.0 / 0.437, tico19 22.2 /
    # 0.530) scored a little above the back-translation one on Tatoeba and the same on tico19. Measured here
    # (translate_eval.py, references translate_lines.DE / AR): German chrF 70.3 beam 4 (69.5 greedy), placeholders "zx"
    # 7/7, "xnum" 6/7; Arabic 60.3 beam 4 (60.7 greedy; its output carries some vowel marks the references don't),
    # "zx" 5/7, "xnum" 1/7, the pipeline kept 12/12 dictionary words.
    "opus-mt-en-de": dict(
        name="OPUS-MT (English to German)", src="en", tgt="de", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-de.zip", url=TATOEBA + "eng-deu/opus+bt-2021-04-13.zip",
                    size=289685411, sha="ca3aa1eb966745009887e842d488c45f3706a704613af2de5360874250b0ee89", unpack="translate/downloads/opus-mt-en-de")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-deu",
        source_prefix="", styles=("zx", "xnum"), split="sentence", decode={"beam": 4}, disk_mb=86, ram_mb=130),
    "opus-mt-en-ar": dict(
        name="OPUS-MT (English to Arabic)", src="en", tgt="ar", recipe="opus-mt", params="~77M",
        files=[dict(name="translate/downloads/opus-mt-en-ar.zip", url=TATOEBA + "eng-ara/opus-2021-02-23.zip",
                    size=284565615, sha="857a0d6383f4cb4b990a4915f3a21cb9ab9d00d8837d99ed73bd9f8a5df3af7a", unpack="translate/downloads/opus-mt-en-ar")],
        licence="CC BY 4.0", author="Helsinki-NLP (University of Helsinki), OPUS-MT / Tatoeba-MT",
        home="https://github.com/Helsinki-NLP/Tatoeba-Challenge/tree/master/models/eng-ara",
        source_prefix=">>ara<<", styles=("zx", "xnum"), split="sentence", decode={"beam": 4}, disk_mb=86,
        ram_mb=130),
}
# styles: placeholder styles in the order tried (PLACEHOLDER_STYLES says why these); split: "sentence" ("short" = a short message whole: measured, it
# dropped sentences now and then); decode: beam size and options for the worker (OPUS-MT zh: greedy had the best
# chrF and the fewest broken sentences, benchmarks/checks/translate_eval.py); disk_mb / ram_mb: the converted model
# on disk and the worker's memory with it loaded (benchmarks/translate_bench.py), shown before the download.

# (source language, target language) -> model id. English -> English is passthrough (no model). The target is the
# voice's language or Voice > Into (session 8: any of these, whatever the voice speaks; Polish has no voice of its own)
PAIRS = {("en", "ja"): "fugumt-en-ja", ("en", "zh"): "opus-mt-en-zh", ("en", "pl"): "opus-mt-en-pl",
         ("en", "it"): "opus-mt-en-it", ("en", "pt"): "opus-mt-en-pt", ("en", "ru"): "opus-mt-en-ru",
         ("en", "de"): "opus-mt-en-de", ("en", "ar"): "opus-mt-en-ar"}
SOURCE = "en"                               # what the player types (the only source language so far)


def model_for(lang):
    """The model id that translates English into `lang`, or None (no translator for it)."""
    over = os.environ.get("RTTS_TRANSLATE_MODEL_" + str(lang).upper())   # tests / comparisons only
    if over and over in MODELS:
        return over
    return PAIRS.get((SOURCE, lang))


def model_dir(models_root, mid):
    """The converted (CTranslate2 int8) model of `mid`."""
    return Path(models_root) / "translate" / mid


def download_dir(models_root, mid):
    return Path(models_root) / "translate" / "downloads" / mid


MARKER = "rtts-model.json"                  # written last by the conversion: the model is complete
RECIPE_VERSION = 1


def installed(models_root, mid):
    folder = model_dir(models_root, mid)
    try:
        meta = json.loads((folder / MARKER).read_text("utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(meta, dict) and meta.get("id") == mid and meta.get("recipe_version") == RECIPE_VERSION
            and all((folder / name).is_file() for name in ("model.bin", "config.json", "source.spm", "target.spm")))


def download_mb(mid):
    return sum(f["size"] for f in MODELS[mid]["files"]) / 1e6


# ----------------------------------------------------------------------------------------------- the message text
# Every tag the voice engines know is preserved, and so is any other bracketed word: this is the same pattern the
# PyTorch voices use (tts_worker/engines/base.py TAG) and RTTS's own engines (RTTS.CHAT_TAG, which ignores the
# length's value): <laugh>, [laugh], [laugh:long], [laugh;fit], [whispering], [jsing], [random:long], [AFK] ...
# (benchmarks/checks/translate_check.py checks the patterns are identical)
TAG = re.compile(r"<\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*([a-z]{1,16}))?\s*>"
                 r"|\[\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*([a-z]{1,16}))?\s*\]", re.I)
LATIN = re.compile(r"[A-Za-z]")
NO_SPACE = {"ja", "zh"}                     # languages written without spaces between words and sentences
# words whose full stop doesn't end a sentence ("Dr. Kim", "e.g. this")
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "etc", "e.g", "i.e", "prof", "sgt", "lt", "capt",
                 "col", "gen", "cmdr", "mt", "ft", "approx", "dept", "est"}
CLOSERS = "\"')]”’"
SENTENCE_END = re.compile(r"[.!?…]+[" + re.escape(CLOSERS) + r"]*(?=\s)")
LANG_TOKEN = re.compile(r">>[A-Za-z_]{2,12}<<")      # a multi-target model's language token, never to be spoken


def split_message(text):
    """[("tag", raw) or ("text", raw)] in order."""
    out, pos = [], 0
    for m in TAG.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()]))
        out.append(("tag", m.group(0)))
        pos = m.end()
    if pos < len(text):
        out.append(("text", text[pos:]))
    return out


# ----------------------------------------------------------------------------------------------- placeholders
# A dictionary word travels through the translator as a placeholder the model copies, and must come back exactly
# once: a placeholder that is lost, doubled or garbled is never let through (the sentence is translated again with
# the other style, and as a last resort in pieces around the word, which keeps the word for certain). Measured on
# both models (16 sentences with names, benchmarks/checks/translate_eval.py + a placeholder probe): "X7301" and
# "ZX1" came back intact 16/16 in Japanese and Chinese; a plain number ("7301") was intact but OPUS-MT zh read it as
# a year / age / number in 4 of 16 ("in 7301" -> "7301年", left behind as "夜之城年"); a code like "QXA" was garbled
# by OPUS-MT zh 16/16; made-up names were translated or transliterated (0-2/16). "ZX1" once came back as "...区".
PLACEHOLDER_STYLES = {
    "xnum": lambda i: "X%d" % (7301 + 248 * i),                        # X7301, X7549 ... (an ID-like code)
    "zx": lambda i: "ZX%d" % (i + 1),                                  # ZX1, ZX2 ...
}
STYLE_ORDER = ("xnum", "zx")
EDGE = r"0-9A-Za-z０-９Ａ-Ｚａ-ｚ"           # half- and full-width letters / digits


def _fullwidth(c):
    o = ord(c)
    return chr(o + 0xFEE0) if 0x21 <= o <= 0x7E else c


def placeholder_pattern(ph):
    """Finds `ph` in a translation: any letter case, half- or full-width characters (ＱＸＡ), a stray space
    between its characters, and not glued to more letters / digits."""
    body = r"\s?".join("[%s%s]" % (re.escape(c), re.escape(_fullwidth(c))) for c in ph)
    return re.compile("(?<![" + EDGE + "])" + body + "(?![" + EDGE + "])", re.I)


GARBLED = {"xnum": re.compile(r"[XxＸｘ]\s?[0-9０-９]{3}"), "zx": re.compile(r"[ZzＺｚ]\s?[XxＸｘ]\s?[0-9０-９]")}


def restore(output, slots, style):
    """(the translation with each placeholder replaced by its text, None), or (None, why) when a placeholder didn't
    come back exactly once or a garbled one is left. slots: [(placeholder, text to put back)]."""
    spans = []
    for ph, text in slots:
        found = list(placeholder_pattern(ph).finditer(output))
        if len(found) != 1:
            return None, "lost" if not found else "duplicated"
        spans.append((found[0].start(), found[0].end(), text))
    spans.sort()
    out, rest, last = [], [], 0
    for a, b, text in spans:
        if a < last:
            return None, "overlap"
        out.append(output[last:a])
        rest.append(output[last:a])
        out.append(text)
        last = b
    out.append(output[last:])
    rest.append(output[last:])
    garbled = GARBLED.get(style)
    if garbled is not None and garbled.search("".join(rest)):     # e.g. "QX" without its letter
        return None, "garbled"
    return "".join(out), None


# ----------------------------------------------------------------------------------------------- the dictionary
DICT_FORMAT = "rtts-translation-dictionary"
DICT_VERSION = 1
DICT_LANGUAGES = ("all", "ja", "zh", "pl", "it", "pt", "ru", "de", "ar", "en")   # "all" = every language that is translated (not English passthrough)
MAX_ENTRIES = 2000
MAX_TERM = 80
MAX_REPLACEMENT = 200
FORBIDDEN = re.compile(r"[\[\]<>\r\n\t]")


class DictionaryError(Exception):
    """A dictionary file or entry that can't be used; the message is meant for the player."""


def clean_entry(e):
    """A dictionary entry checked and normalised, or DictionaryError."""
    if not isinstance(e, dict):
        raise DictionaryError("not an entry")
    kind = str(e.get("type") or "").strip().lower()
    if kind not in ("protect", "replace"):
        raise DictionaryError("type must be \"protect\" or \"replace\"")
    term = re.sub(r"\s+", " ", str(e.get("term") or "")).strip()
    if not term or len(term) > MAX_TERM:
        raise DictionaryError("the word or phrase must be 1-%d characters" % MAX_TERM)
    if FORBIDDEN.search(term) or not re.search(r"[0-9A-Za-z]", term):
        raise DictionaryError("the word or phrase needs a letter or digit, and no [ ] < >")
    lang = str(e.get("language") or "all").strip().lower()
    if lang not in DICT_LANGUAGES:
        raise DictionaryError("unknown language %r" % lang)
    out = {"type": kind, "term": term, "language": lang, "match_case": bool(e.get("match_case", False))}
    if kind == "replace":
        rep = re.sub(r"[ \t]+", " ", str(e.get("replacement") or "")).strip()
        if not rep or len(rep) > MAX_REPLACEMENT or FORBIDDEN.search(rep):
            raise DictionaryError("the replacement must be 1-%d characters, without [ ] < >" % MAX_REPLACEMENT)
        out["replacement"] = rep
    note = re.sub(r"\s+", " ", str(e.get("note") or "")).strip()
    if note:
        out["note"] = note[:200]
    return out


def entry_key(e):
    return (e["term"].casefold(), e["language"])


def _sorted(entries):
    return sorted(entries, key=lambda x: (x["term"].casefold(), DICT_LANGUAGES.index(x["language"])))


class Dictionary:
    """The player's translation dictionary: %APPDATA%\\RTTS-Custom\\translation_dictionary.json (readable JSON)."""

    def __init__(self, path):
        self.path = Path(path)
        self.entries = []
        self.skipped = 0
        self.lock = threading.Lock()

    def load(self):
        """Read the file (a missing file is an empty dictionary; unusable entries are skipped and counted)."""
        try:
            data = json.loads(self.path.read_text("utf-8-sig"))
        except FileNotFoundError:
            data = {"entries": []}
        except (OSError, ValueError) as e:
            raise DictionaryError("The translation dictionary couldn't be read (%s)." % e)
        entries, skipped = self._parse(data)
        with self.lock:
            self.entries, self.skipped = entries, skipped
        return len(entries), skipped

    @staticmethod
    def _parse(data):
        items = data.get("entries") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise DictionaryError("This isn't an RTTS translation dictionary (no entry list).")
        merged, skipped = {}, 0
        for item in items[:MAX_ENTRIES * 2]:
            try:
                e = clean_entry(item)
            except DictionaryError:
                skipped += 1
                continue
            merged[entry_key(e)] = e                  # a later duplicate wins
        return _sorted(list(merged.values())[:MAX_ENTRIES]), skipped + max(0, len(items) - MAX_ENTRIES * 2)

    def save(self):
        with self.lock:
            data = {"format": DICT_FORMAT, "version": DICT_VERSION, "entries": list(self.entries)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, self.path)

    def put(self, entry, old=None):
        """Add or change one entry (old = the entry it replaces). Returns the cleaned entry."""
        e = clean_entry(entry)
        with self.lock:
            keep = [x for x in self.entries if x is not old and entry_key(x) != entry_key(e)]
            if len(keep) >= MAX_ENTRIES:
                raise DictionaryError("The dictionary is full (%d entries)." % MAX_ENTRIES)
            self.entries = _sorted(keep + [e])
        return e

    def remove(self, entry):
        with self.lock:
            self.entries = [x for x in self.entries if x is not entry]

    def import_file(self, path, replace=False):
        """Merge another dictionary file in (replace=True: use it instead). Returns (added, updated, skipped)."""
        try:
            data = json.loads(Path(path).read_text("utf-8-sig"))
        except (OSError, ValueError) as e:
            raise DictionaryError("That file couldn't be read as a dictionary (%s)." % e)
        new, skipped = self._parse(data)
        with self.lock:
            base = {} if replace else {entry_key(x): x for x in self.entries}
            added = sum(1 for e in new if entry_key(e) not in base)
            updated = len(new) - added
            base.update({entry_key(e): e for e in new})
            over = max(0, len(base) - MAX_ENTRIES)
            self.entries = _sorted(list(base.values())[:MAX_ENTRIES])
        return added, updated, skipped + over

    def export_file(self, path):
        with self.lock:
            data = {"format": DICT_FORMAT, "version": DICT_VERSION, "entries": list(self.entries)}
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        return len(data["entries"])

    def for_language(self, lang):
        """The entries that apply when translating into `lang` (a language's own entry wins over an "all" entry for
        the same word). English (passthrough) uses only the entries marked English."""
        with self.lock:
            entries = list(self.entries)
        if lang == SOURCE:
            return [e for e in entries if e["language"] == SOURCE]
        own = {e["term"].casefold() for e in entries if e["language"] == lang}
        return [e for e in entries if e["language"] == lang
                or (e["language"] == "all" and e["term"].casefold() not in own)]


def term_pattern(e):
    """A dictionary word in a sentence: whole words only, any spacing between its words, any case unless asked."""
    body = r"\s+".join(re.escape(w) for w in e["term"].split(" "))
    head = "(?<![0-9A-Za-z])" if re.match(r"[0-9A-Za-z]", e["term"]) else ""
    tail = "(?![0-9A-Za-z])" if re.search(r"[0-9A-Za-z]$", e["term"]) else ""
    return re.compile(head + body + tail, 0 if e.get("match_case") else re.I)


def find_terms(text, entries):
    """[(start, end, entry)] of the dictionary words in `text`: longest first, never overlapping, in order."""
    spans = []
    for e in sorted(entries, key=lambda x: -len(x["term"])):
        for m in term_pattern(e).finditer(text):
            if all(m.end() <= a or m.start() >= b for a, b, _e in spans):
                spans.append((m.start(), m.end(), e))
    return sorted(spans, key=lambda s: s[0])


def apply_passthrough(text, entries):
    """English passthrough: only English replacement entries change anything (tags never)."""
    if not entries:
        return text
    out = []
    for kind, raw in split_message(text):
        if kind == "tag":
            out.append(raw)
            continue
        pos = 0
        for a, b, e in find_terms(raw, entries):
            out.append(raw[pos:a])
            out.append(e["replacement"] if e["type"] == "replace" else raw[a:b])
            pos = b
        out.append(raw[pos:])
    return "".join(out)


# ----------------------------------------------------------------------------------------------- one message
# A broken translation (measured on the roleplay lines: OPUS-MT zh made "е禲" of "Run!", looped "后退 后退 后退 ..."
# on "Fall back!", copied "Copy that." untranslated): a script that doesn't belong, a loop, far too long, mostly the
# English left as it was. Such a sentence is translated once more with other settings; if it is still broken, the
# message is spoken in English (the player's choice for a failed translation).
FOREIGN_SCRIPT = re.compile("[Ͱ-ϿЀ-ԯ֐-׿؀-ۿ฀-๿ᄀ-ᇿ"
                            "가-힯]")
CJK = re.compile("[぀-ヿ㐀-䶿一-鿿가-힯ｦ-ﾟ]")  # (in a Latin-script target)
# (RPTTS 0.9.2) a target written in Cyrillic letters (Russian): every script FOREIGN_SCRIPT lists but Cyrillic
CYRILLIC = {"ru"}
NOT_CYRILLIC = re.compile("[Ͱ-Ͽ֐-׿؀-ۿ฀-๿ᄀ-ᇿ가-힯]")
# (RPTTS 0.9.2 phase 1) Arabic: every script FOREIGN_SCRIPT lists but Arabic. A target with its own script: the
# script rule leaves that script out, and mostly Latin letters = English left untranslated
NOT_ARABIC = re.compile("[Ͱ-ϿЀ-ԯ֐-׿฀-๿ᄀ-ᇿ가-힯]")
OWN_SCRIPT = {"ru": NOT_CYRILLIC, "ar": NOT_ARABIC}
# letters per English letter below which a sentence of 30+ letters lost a clause (default 0.4): Arabic writes most
# vowels as nothing (measured: median 0.82, a correct line 0.46)
SHORT_RATIO = {"ar": 0.25}
LOOP = re.compile(r"(.{2,8}?)\1{2,}|(.)\2{4,}")
LOOP_WORDS = re.compile(r"(.{6,24}?)\1{2,}")            # (a Latin-script target: words are longer than CJK units)
RETRY = {"beam": 1, "repetition_penalty": 1.3, "no_repeat_ngram_size": 3}
# where a tag inside a sentence may go in the translation: after punctuation or a space (or at either end)
CLAUSE_BREAK = re.compile(r"[、。，．！？；：,.!?;:…\s]+")


# Chat shorthand, written out before translating (only in what goes to the translator; English passthrough and the
# dictionary are unaffected). Measured: both models left "idk", "brb", "lol", "ur" as they were or misread them
# ("ur call" -> "our phone").
SHORTHAND = {
    "u": "you", "ya": "you", "im": "I'm", "ive": "I've", "i": "I", "dont": "don't", "cant": "can't", "wont": "won't",
    "didnt": "didn't", "doesnt": "doesn't", "isnt": "isn't", "wasnt": "wasn't", "arent": "aren't",
    "werent": "weren't", "couldnt": "couldn't", "wouldnt": "wouldn't", "shouldnt": "shouldn't", "havent": "haven't",
    "hasnt": "hasn't", "thats": "that's", "whats": "what's", "wheres": "where's", "whos": "who's", "hows": "how's",
    "theres": "there's", "youre": "you're", "theyre": "they're", "gonna": "going to", "wanna": "want to",
    "gotta": "got to", "kinda": "kind of", "sorta": "sort of", "dunno": "don't know", "lemme": "let me",
    "gimme": "give me", "pls": "please", "plz": "please", "thx": "thanks", "ty": "thank you",
    "tysm": "thank you so much", "np": "no problem", "nvm": "never mind", "idk": "I don't know",
    "idc": "I don't care", "ikr": "I know, right", "imo": "in my opinion", "imho": "in my opinion",
    "tbh": "to be honest", "ngl": "not going to lie", "btw": "by the way", "rn": "right now", "omg": "oh my god",
    "omfg": "oh my god", "wtf": "what the hell", "brb": "be right back", "gtg": "got to go", "g2g": "got to go",
    "jk": "just kidding", "irl": "in real life", "ofc": "of course", "bc": "because", "cuz": "because",
    "tho": "though", "ppl": "people", "smth": "something", "lol": "haha", "lmao": "haha", "lmfao": "haha",
    "rofl": "haha", "xd": "haha",
}
YOURE_NEXT = {"welcome", "the", "a", "an", "so", "not", "right", "wrong", "gonna", "going", "such", "too", "very",
              "really", "just", "always", "never", "still", "being", "doing", "kidding", "joking", "crazy", "insane",
              "late", "here", "there", "back", "done", "dead", "lying", "fine", "good", "bad", "sure"}
SHORT_WORD = re.compile(r"(?<![\w'])([A-Za-z][A-Za-z0-9]*)(?![\w'])")


def expand_shorthand(text):
    """Chat shorthand written out: "idk u r right lol" -> "I don't know you are right haha"."""
    words = [(m.start(), m.end(), m.group(1)) for m in SHORT_WORD.finditer(text)]
    out, pos = [], 0
    for i, (a, b, w) in enumerate(words):
        low = w.lower()
        nxt = words[i + 1][2].lower() if i + 1 < len(words) else ""
        prev = words[i - 1][2].lower() if i else ""
        rep = SHORTHAND.get(low)
        if low == "ur":
            rep = "you're" if nxt in YOURE_NEXT or nxt.endswith("ing") else "your"
        elif low == "r":
            rep = "are" if prev in ("u", "you", "we", "they", "these", "those") or nxt in ("u", "you", "we",
                                                                                          "they") else None
        if rep is None or (low == "i" and w == "I"):
            continue
        out.append(text[pos:a])
        out.append(rep[0].upper() + rep[1:] if w[0].isupper() and rep[0].islower() else rep)
        pos = b
    out.append(text[pos:])
    return "".join(out)


def suspect(out, src, lang=None):
    """Why a translation looks broken, or None. `out` without the dictionary words, `src` the English without them
    (shorthand written out), `lang` the translation's language."""
    core = re.sub(r"[\W_]+", "", out)
    src_core = re.sub(r"[\W_]+", "", src.lower())
    if not core:
        return "empty" if src_core else None
    if OWN_SCRIPT.get(lang, FOREIGN_SCRIPT).search(out):
        return "script"
    if LOOP.search(core) and not LOOP.search(src_core):
        return "loop"
    if len(core) > 3 * len(src_core) + 10:
        return "long"
    latin = len(re.findall(r"[A-Za-z]", core))
    # mostly Latin letters in a language with its own script: English left as it was (in a Latin-script language that
    # is no sign)
    if (lang in NO_SPACE or lang in OWN_SCRIPT) and latin >= 6 and latin > 0.5 * len(core):
        return "untranslated"
    # a dropped clause or sentence (measured: "All units, hold your positions until further notice." -> "各分队待命";
    # Japanese / Chinese take about 0.3-0.7 characters per English letter)
    if lang in NO_SPACE and len(src_core) >= 20 and len(core) < 0.2 * len(src_core):
        return "short"
    # (session 8) a language written with spaces: Latin script (Polish, Italian, Portuguese) or Cyrillic (Russian)
    if lang not in (None, SOURCE) and lang not in NO_SPACE:
        if CJK.search(out):
            return "script"
        if LOOP_WORDS.search(core) and not LOOP_WORDS.search(src_core):   # "Wycofać się! Wycofać się! Wycofać się!"
            return "loop"
        # the English given back as it was ("Copy that." -> "Copy that."): a few words alike are normal (names, "OK",
        # "Okay okay okay")
        if core.lower() == src_core and len({w.lower() for w in re.findall(r"[A-Za-z']+", src)}) >= 3:
            return "untranslated"
        # a dropped clause or sentence (Polish takes about 0.9-1.3 letters per English letter, Italian 1.0-1.3;
        # RPTTS 0.9.2, translate_eval.py: Portuguese median 1.10, Russian 1.02, lines of 30+ letters >= 0.73)
        if len(src_core) >= 30 and len(core) < SHORT_RATIO.get(lang, 0.4) * len(src_core):
            return "short"
    return None


def sentence_spans(text):
    """[(start, end)] of the sentences in `text`, without surrounding spaces: split after . ! ? ... followed by a
    space, except after abbreviations ("Dr. Kim")."""
    spans, start = [], 0

    def add(a, b):
        seg = text[a:b]
        if seg.strip():
            spans.append((a + len(seg) - len(seg.lstrip()), b - (len(seg) - len(seg.rstrip()))))
    for m in SENTENCE_END.finditer(text):
        if m.group(0).rstrip(CLOSERS) == ".":
            word = re.search(r"(\S+)$", text[start:m.start()])
            if word and word.group(1).lower().lstrip("(\"'") in ABBREVIATIONS:
                continue
        add(start, m.end())
        start = m.end()
    add(start, len(text))
    return spans


def sentences(text):
    return [text[a:b] for a, b in sentence_spans(text)]


class Unit:
    """One piece of the message sent to the translator (a sentence, or a short message whole): its English, the
    dictionary words in it, the tags that sat inside it, and the result."""

    def __init__(self, text, terms, start, end):
        self.text, self.terms, self.start, self.end = text, terms, start, end
        self.inner = []                    # [(position 0..1 in the English, raw tag)]
        self.result = None
        self.how = None                    # "plain", a placeholder style, "split" or "copy"
        self.rest = ""                     # the translation without its dictionary words (for suspect())

    def term_text(self, a, b, e):
        return e["replacement"] if e["type"] == "replace" else self.text[a:b]

    def source(self, style, lower=False):
        """The English with each dictionary word replaced by a placeholder, and the slots to put back."""
        out, slots, pos = [], [], 0
        for i, (a, b, e) in enumerate(self.terms):
            ph = PLACEHOLDER_STYLES[style](i)
            out.append(expand_shorthand(self.text[pos:a]))
            out.append(ph)
            slots.append((ph, self.term_text(a, b, e)))
            pos = b
        out.append(expand_shorthand(self.text[pos:]))
        src = "".join(out)
        if lower and src[:1].isupper() and not (self.terms and self.terms[0][0] == 0):
            src = src[0].lower() + src[1:]           # "Run!" -> "run!" (a retry: measured to fix OPUS-MT zh)
        return src, slots

    def chunks(self):
        """The English in pieces around its dictionary words: [("text", s) / ("term", s)]."""
        out, pos = [], 0
        for a, b, e in self.terms:
            if self.text[pos:a].strip():
                out.append(("text", expand_shorthand(self.text[pos:a].strip())))
            out.append(("term", self.term_text(a, b, e)))
            pos = b
        if self.text[pos:].strip():
            out.append(("text", expand_shorthand(self.text[pos:].strip())))
        return out

    def needs_model(self):
        """False when nothing but dictionary words has letters (e.g. "Kaito!"): copied, not translated."""
        return any(k == "text" and LATIN.search(x) for k, x in self.chunks())

    def substituted(self):
        """The English with each dictionary word's text in place (for a piece that is only words)."""
        out, pos = [], 0
        for a, b, e in self.terms:
            out.append(self.text[pos:a])
            out.append(self.term_text(a, b, e))
            pos = b
        out.append(self.text[pos:])
        return "".join(out)

    def english(self):
        """The English without its dictionary words, shorthand written out (what suspect() compares with)."""
        return " ".join(x for k, x in self.chunks() if k == "text")

    def take(self, out, slots, style):
        """Accept a translation if every placeholder comes back exactly once. Returns False if not."""
        out = clean_output(out)
        if not slots:
            self.result, self.how, self.rest = out, "plain", out
            return True
        done, _why = restore(out, slots, style)
        if done is None:
            return False
        rest = out
        for ph, _text in slots:
            rest = placeholder_pattern(ph).sub(" ", rest)
        self.result, self.how, self.rest = done, style, rest
        return True

    def with_tags(self):
        """The translation with the tags that were inside the English sentence put back where it breaks naturally
        nearest to the same relative place (after punctuation or a space; never inside a dictionary word): the
        sentence is translated whole, so its grammar stays intact."""
        s = self.result or ""
        if not self.inner:
            return s
        banned = set()
        for a, b, e in self.terms:
            word = self.term_text(a, b, e)
            for m in re.finditer(re.escape(word), s):
                banned.update(range(m.start() + 1, m.end()))
        cands = sorted(({0, len(s)} | {m.end() for m in CLAUSE_BREAK.finditer(s)}) - banned)
        placed, last = [], 0
        for r, raw in self.inner:
            want = r * len(s)
            pos = max(last, min(cands, key=lambda c: (abs(c - want), c)))
            placed.append((pos, raw))
            last = pos
        out, prev = [], 0
        for pos, raw in placed:
            out.append(s[prev:pos])
            out.append(" %s " % raw)
            prev = pos
        out.append(s[prev:])
        return "".join(out)


FULL_MARKS = {"?": "\uff1f", "!": "\uff01", ".": "\u3002", "\u2026": "\u2026"}
TRAILING_MARK = re.compile("[\u3002\uff01\uff1f!?.\u2026\uff0e\u300d\u300f)\uff09\"'\u201d\u2019]\\s*$")


def end_mark(result, english):
    """Japanese / Chinese: when the English sentence ended with . ? ! or ... and its translation lost the mark
    (OPUS-MT zh often does), add the full-width one: joined without spaces, "我饿死了" + "之后想吃点东西吗?" otherwise read
    as one run-on sentence, and the voice needs the stop to pause."""
    m = re.search(r"(\.\.\.|[.?!\u2026])[\"')\]\u201d\u2019]*\s*$", english)
    if not m or TRAILING_MARK.search(result):
        return result
    mark = m.group(1)
    return result.rstrip() + FULL_MARKS.get("\u2026" if mark == "..." else mark[-1], "\u3002")


def clean_output(text):
    text = LANG_TOKEN.sub("", text).replace("⁇", "")
    return re.sub(r"\s{2,}", " ", text).strip()


# RPTTS 0.9.1: OPUS-MT Italian often types a word's final accented vowel as vowel + apostrophe, the typewriter way
# ("perche'", "unita'", "E' stato", "c'e'"), and the voices then stress the wrong syllable (eSpeak's rules read
# "perche'" as PERche). Such a word becomes the accented letter when it has two or more syllables or is one of the
# usual accented short words; an apostrophe before a letter is an elision ("dov'e'" -> "dov'è"), and true
# truncations stay as they are ("un po'", "di' a lui", "fa'", "va'").
IT_FINAL = re.compile(r"(?<![A-Za-zÀ-ÿ])([A-Za-z]*[aeiouAEIOU])['’](?![A-Za-zÀ-ÿ])")
IT_SHORT = {"e": "è", "gia": "già", "piu": "più", "puo": "può", "cio": "ciò",
            "giu": "giù", "si": "sì", "li": "lì", "la": "là", "ne": "né",
            "se": "sé", "cioe": "cioè"}
IT_GRAVE = {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù"}
QUOTE_OPEN = re.compile(r"(^|[\s(\[\"])['‘’][A-Za-z]")


def italian_accents(text, english="", keep=()):
    """See IT_FINAL. `keep`: dictionary words, never changed; nothing changes if the English quotes with single
    quotes (a closing quote after a vowel would look like an accent)."""
    if QUOTE_OPEN.search(english) or QUOTE_OPEN.search(text):
        return text
    banned = set()
    for word in keep:
        for m in re.finditer(re.escape(word), text):
            banned.update(range(m.start(), m.end() + 1))

    def fix(m):
        if m.start() in banned or m.end() - 1 in banned:
            return m.group(0)
        word = m.group(1)
        low = word.lower()
        if low in IT_SHORT:
            new = IT_SHORT[low]
        elif len(re.findall(r"[aeiou]+", low)) >= 2:
            last = low[-1]
            new = low[:-1] + ("é" if last == "e" and (low.endswith("che") or low.endswith("tre"))
                              else IT_GRAVE[last])
        else:
            return m.group(0)
        if word.isupper() and len(word) > 1:
            return new.upper()
        return "".join(c.upper() if o.isupper() else c for o, c in zip(word, new))

    return IT_FINAL.sub(fix, text)


def without_tags(text):
    """(the message without its tags, [(offset in that text, raw tag)])."""
    plain, tags = [], []
    pos = 0
    for kind, raw in split_message(text):
        if kind == "tag":
            tags.append((pos, raw))
        else:
            plain.append(raw)
            pos += len(raw)
    return "".join(plain), tags


def translate_message(text, lang, entries, run, styles=STYLE_ORDER, split="sentence", whole_chars=220):
    """Translate one chat message into `lang`. run(sources, options=None) -> translations (the worker).

    Tags are never sent: the message is translated without them; a tag between sentences (or at either end) goes
    back exactly where it was, and a tag inside a sentence goes back where the translated sentence breaks nearest to
    the same place (measured: translating the pieces either side of such a tag separately broke the grammar). Text
    without Latin letters is kept as typed. Every dictionary word comes back exactly once, or the sentence is
    translated again another way (the other placeholder style, then in pieces around the word). split: "sentence"
    (one piece per sentence) or "short" (a message of up to `whole_chars` characters in one piece). Returns
    (text, report); report["suspect_left"] > 0 means part of it still looked broken (the caller speaks English)."""
    plain, tags = without_tags(text)
    report = {"tags": len(tags), "inner_tags": 0, "units": 0, "protected": 0, "replaced": 0, "fallback_style": 0,
              "fallback_split": 0, "suspect_retry": 0, "suspect_left": 0, "suspect_why": [], "rounds": 0,
              "chars_in": len(text)}
    spans = sentence_spans(plain)
    if split == "short" and spans and len(plain.strip()) <= whole_chars:
        spans = [(spans[0][0], spans[-1][1])]
    units = []
    for a, b in spans:
        u = Unit(plain[a:b], find_terms(plain[a:b], entries), a, b)
        for _x, _y, e in u.terms:
            report["protected" if e["type"] == "protect" else "replaced"] += 1
        if not LATIN.search(u.text):
            u.result, u.how = u.text, "copy"         # nothing English to translate (numbers, "...", pasted CJK)
        elif not u.needs_model():
            u.result, u.how = u.substituted(), "copy"
        units.append(u)
    boundary = []
    for off, raw in tags:
        u = next((u for u in units if u.start < off < u.end), None)
        if u is None:
            boundary.append((off, raw))
        else:
            u.inner.append(((off - u.start) / float(u.end - u.start), raw))
            report["inner_tags"] += 1
    report["units"] = len(units)

    todo = [u for u in units if u.result is None]
    for n, style in enumerate(styles):            # round 1: the first style; then the other one for what failed
        if not todo:
            break
        sources = [u.source(style) for u in todo]
        outs = run([s for s, _slots in sources])
        report["rounds"] += 1
        todo = [u for u, (_s, slots), out in zip(todo, sources, outs) if not u.take(out, slots, style)]
        if n == 0:
            report["fallback_style"] = len(todo)
    if todo:                                      # last resort: the words for certain, the rest in pieces
        report["fallback_split"] = len(todo)
        pieces = [(u, u.chunks()) for u in todo]
        texts = [x for _u, ch in pieces for k, x in ch if k == "text" and LATIN.search(x)]
        outs = iter(run(texts) if texts else [])
        report["rounds"] += 1 if texts else 0
        for u, ch in pieces:
            bits, rest = [], []
            for k, x in ch:
                if k == "text" and LATIN.search(x):
                    t = clean_output(next(outs))
                    bits.append(t)
                    rest.append(t)
                else:
                    bits.append(x)
            u.result, u.how, u.rest = " ".join(b for b in bits if b), "split", " ".join(rest)

    bad = [u for u in units if u.how not in ("copy", None) and suspect(u.rest, u.english(), lang)]
    if bad:                                       # one more try with other settings (and "Run!" as "run!")
        report["suspect_retry"] = len(bad)
        report["rounds"] += 1
        style = styles[0]
        sources = [u.source(style, lower=len(u.text.split()) <= 4) for u in bad]
        outs = run([s for s, _slots in sources], RETRY)
        for u, (_s, slots), out in zip(bad, sources, outs):
            old = (u.result, u.how, u.rest)
            if not u.take(out, slots, style) or suspect(u.rest, u.english(), lang):
                u.result, u.how, u.rest = old
        left = [u for u in bad if suspect(u.rest, u.english(), lang)]
        report["suspect_left"] = len(left)
        report["suspect_why"] = [suspect(u.rest, u.english(), lang) for u in left]

    if lang == "it":                             # (RPTTS 0.9.1) "perche'" -> "perché" (see italian_accents)
        for u in units:
            if u.result and u.how != "copy":
                u.result = italian_accents(u.result, u.text, [u.term_text(a, b, e) for a, b, e in u.terms])
    joiner = "" if lang in NO_SPACE else " "
    if lang in NO_SPACE:                         # a sentence that lost its full stop / ? / ! gets it back
        for u in units:
            if u.result and u.how != "copy":
                u.result = end_mark(u.result, u.text)
    items = sorted([(u.start, 1, u) for u in units] + [(off, 0, raw) for off, raw in boundary],
                   key=lambda x: (x[0], x[1]))
    out, after_text = [], False
    for _pos, kind, value in items:
        if kind == 0:
            out.append(" %s " % value)
            after_text = False
        else:
            if after_text:
                out.append(joiner)
            out.append(value.with_tags())
            after_text = True
    final = re.sub(r"\s{2,}", " ", "".join(out)).strip()
    report["chars_out"] = len(final)
    report["how"] = [u.how for u in units]
    return final, report


# ----------------------------------------------------------------------------------------------- RTTS's side
THREADS = 2                 # CTranslate2 threads per translation (4: 15-20 ms faster, 40-60 % more processor time)
PRIORITY = "below"          # the worker's Windows priority class: a game gets the processor first
# OpenMP's threads spin 1 ms after each step instead of 200 ms (Intel's default). Measured (2 threads, medium lines):
# 1 ms keeps a translation as fast as 200 ms (FuguMT 53 ms, OPUS-MT zh 63 ms) for half the processor time (~125-157
# vs 328-359 ms per message incl. the spin afterwards); 0 ms made it as slow as one thread (86 / 90 ms)
WORKER_ENV = {"KMP_BLOCKTIME": "1"}
WAIT_S = 8.0                # the most a message waits for its translation (the worker may still be starting)
REQUEST_TIMEOUT = 20        # one translate request (normally well under 0.5 s)
LOAD_TIMEOUT = 90
CONVERT_TIMEOUT = 900


class TranslateError(Exception):
    """Something the player should see (not set up, model missing, worker stopped)."""


class Pending:
    """One message's translation, filled in by the translator's thread. error: why it failed ("cancelled",
    "unsupported", "missing", "unreliable", or the worker's message); the message is then spoken as typed."""

    def __init__(self, text, lang, entries, gen):
        self.text, self.lang, self.entries, self.gen = text, lang, entries, gen
        self.done = threading.Event()
        self.result, self.report, self.error = None, {}, None
        self.t_submit = time.perf_counter()
        self.t_start = self.t_end = None

    def finish(self, result=None, report=None, error=None):
        self.result, self.error = result, error
        self.report = dict(report or {})
        self.t_end = time.perf_counter()
        self.done.set()

    def wait(self, timeout):
        return self.done.wait(timeout)


class Translator:
    """RTTS's side of "Translate my speech": the worker process (started when translation is switched on, ended
    when it is switched off), the model of the language that is picked, and the messages, translated one after
    another in the order they were sent. Everything that waits on the worker runs on this object's own thread:
    the window thread never waits (configure / submit / install only queue a command)."""

    def __init__(self, app_dir, models_root, log_path, job_fn=None, threads=THREADS, priority=PRIORITY,
                 current_gen=lambda: 0, on_state=None, on_event=None, log=lambda text: None):
        self.app_dir, self.models_root, self.log_path = Path(app_dir), Path(models_root), Path(log_path)
        self.job_fn, self.threads, self.priority = job_fn, threads, priority
        self.current_gen, self.on_state, self.on_event, self.log = current_gen, on_state, on_event, log
        self.worker = None
        self.loaded = None                 # the model id in the worker
        self.want = (False, None)          # what the player picked last: (enabled, voice language)
        self.status = ("off", "")
        self.count_since_load = 0
        self.closing = threading.Event()
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self._loop, name="translator", daemon=True)
        self.thread.start()

    # ---- from any thread (never waits on the worker)
    def configure(self, enabled, lang):
        self.want = (bool(enabled), lang)
        self.q.put(("config",))

    def submit(self, text, lang, entries, gen):
        p = Pending(text, lang, list(entries), gen)
        self.q.put(("translate", p))
        return p

    def install(self, mid, fetch, done=None):
        """Download (fetch(files): RTTS's downloader, which raises on failure) and convert `mid`, then use it."""
        self.q.put(("install", mid, fetch, done))

    def close(self):
        self.closing.set()
        self.q.put(("quit",))
        self.thread.join(4)
        w = self.worker
        if w is not None:
            w.stop(polite=False, why="RTTS closed")

    def pid(self):
        w = self.worker
        return w.pid if w is not None and w.alive() else None

    # ---- the translator's thread
    def _set(self, state, detail=""):
        self.status = (state, detail)
        if self.on_state is not None:
            try:
                self.on_state(state, detail)
            except Exception:
                pass

    def _event(self, what, **details):
        """For RTTS's diagnostics (rtts_diag.event; never message text)."""
        if self.on_event is not None:
            try:
                self.on_event(what, **details)
            except Exception:
                pass

    def _loop(self):
        while True:
            item = self.q.get()
            kind = item[0]
            try:
                if kind == "quit":
                    self._stop("RTTS closed")
                    return
                if kind == "config":
                    if self.q.empty() or not all(i[0] == "config" for i in list(self.q.queue)):
                        self._apply()             # (several switches in a row: only the last one matters)
                elif kind == "translate":
                    self._translate(item[1])
                elif kind == "install":
                    try:
                        self._install(item[1], item[2])
                    except Exception as e:
                        if item[3] is not None:
                            item[3](e)
                        raise
                    if item[3] is not None:
                        item[3](None)
                    self._apply()
            except Exception as e:
                self.log("Translation: %s failed: %r" % (kind, e))
                if kind == "translate":
                    item[1].finish(error=str(e) or e.__class__.__name__)
                elif kind in ("config", "install"):
                    self._set("error", str(e) or e.__class__.__name__)

    def _apply(self):
        enabled, lang = self.want
        if not enabled:
            if self.worker is not None:
                self._stop("translation switched off")
            self._set("off")
            return
        if lang == SOURCE:
            self._unload()
            self._set("passthrough")
            return
        mid = model_for(lang)
        if mid is None:
            self._unload()
            self._set("unsupported", lang)
            return
        if not installed(self.models_root, mid):
            self._unload()
            self._set("missing", mid)
            return
        self._ensure(mid)

    def _start(self):
        from rtts_tts import TTSWorker
        w = TTSWorker(self.app_dir, "translate", self.log_path, self.job_fn)
        w.script = self.app_dir / "translate_worker" / "worker.py"
        w.extra_env = dict(WORKER_ENV)
        if w.missing():
            raise TranslateError(w.setup_problem())
        t = time.perf_counter()
        w.start()
        w.set_priority(self.priority)
        self.worker, self.loaded = w, None
        self._event("translator_start", ms=round((time.perf_counter() - t) * 1000), pid=w.pid,
                    priority=self.priority, threads=self.threads)

    def _stop(self, why):
        w, self.worker, self.loaded = self.worker, None, None
        if w is not None:
            w.stop(why=why)
            self._event("translator_stop", why=why)

    def _unload(self):
        if self.worker is not None and self.worker.alive() and self.loaded:
            self.worker.request({"cmd": "unload"}, timeout=LOAD_TIMEOUT)
            self._event("translator_unload", model=self.loaded)
            self.loaded = None

    def _ensure(self, mid):
        """The worker running with `mid` loaded."""
        if self.loaded == mid and self.worker is not None and self.worker.alive():
            return
        self._set("loading", mid)
        if self.worker is None or not self.worker.alive():
            self._start()
        reply = self.worker.request({"cmd": "load", "model_dir": str(model_dir(self.models_root, mid)),
                                     "threads": self.threads, "prefix": MODELS[mid]["source_prefix"]},
                                    timeout=LOAD_TIMEOUT)[0]
        self.loaded = mid
        self.count_since_load = 0
        stats = reply.get("stats") or {}
        self._event("translator_load", model=mid, ms=reply.get("ms"), warm_ms=reply.get("warm_ms"),
                    private_mb=stats.get("private_mb"), ws_mb=stats.get("ws_mb"))
        self._set("ready", mid)

    def _translate(self, p):
        p.t_start = time.perf_counter()
        if p.gen != self.current_gen():
            p.finish(error="cancelled")
            return
        if p.lang == SOURCE:
            p.finish(result=apply_passthrough(p.text, p.entries), report={"passthrough": True})
            return
        mid = model_for(p.lang)
        if mid is None:
            p.finish(error="unsupported")
            return
        if not installed(self.models_root, mid):
            p.finish(error="missing")
            return
        cold = self.loaded != mid
        self._ensure(mid)
        m = MODELS[mid]
        calls = {"calls": 0, "worker_ms": 0.0, "cpu_ms": 0.0, "tok_in": 0, "tok_out": 0, "limit": 0}

        def run(texts, options=None):
            req = dict(m.get("decode") or {}, cmd="translate", texts=texts, prefix=m["source_prefix"])
            req.update(options or {})
            reply = self.worker.request(req, timeout=REQUEST_TIMEOUT)[0]
            calls["calls"] += 1
            calls["worker_ms"] += float(reply.get("ms") or 0)
            calls["cpu_ms"] += float(reply.get("cpu_ms") or 0)
            calls["tok_in"] += sum(reply.get("tok_in") or [])
            calls["tok_out"] += sum(reply.get("tok_out") or [])
            calls["limit"] += sum(1 for x in (reply.get("limit") or []) if x)
            return reply["outputs"]

        text, report = translate_message(p.text, p.lang, p.entries, run, styles=tuple(m.get("styles") or STYLE_ORDER),
                                         split=m.get("split") or "sentence")
        self.count_since_load += 1
        report.update(calls, model=mid, cold=cold, nth=self.count_since_load,
                      worker_ms=round(calls["worker_ms"], 1), cpu_ms=round(calls["cpu_ms"], 1))
        if report["suspect_left"]:
            p.finish(error="unreliable", report=report)
        else:
            p.finish(result=text, report=report)
        if not self.want[0] and self.q.empty():   # switched off after this message was sent
            self._stop("translation switched off")

    def _install(self, mid, fetch):
        from rtts_install import model_install_lock

        self._set("installing", mid)
        lock_dir = self.models_root / "translate" / "locks" / mid
        with model_install_lock(lock_dir, self.closing.is_set):
            if not self.closing.is_set() and not installed(self.models_root, mid):
                self._convert_install(mid, fetch)

    def _convert_install(self, mid, fetch):
        import shutil
        m = MODELS[mid]
        fetch(m["files"])
        self._set("converting", mid)
        if self.worker is None or not self.worker.alive():
            self._start()
        src = download_dir(self.models_root, mid)
        sources = {Path(f["name"]).name: f["sha"] for f in m["files"]}
        t = time.perf_counter()
        try:
            self.worker.request({"cmd": "convert", "recipe": m["recipe"], "src_dir": str(src),
                                 "out_dir": str(model_dir(self.models_root, mid)), "model_id": mid,
                                 "extra": {"sources": sources, "licence": m["licence"], "author": m["author"],
                                           "home": m["home"]}}, timeout=CONVERT_TIMEOUT)
        except Exception as e:
            # An extracted source file may have disappeared or been damaged after the archive was verified.
            # Missing-input errors invalidate the extraction marker. Other conversion failures keep their sources.
            if getattr(e, "etype", None) == "FileNotFoundError":
                for f in m["files"]:
                    if f.get("unpack"):
                        (src / (Path(f["name"]).name + ".ok")).unlink(missing_ok=True)
            raise
        self._event("translator_install", model=mid, convert_ms=round((time.perf_counter() - t) * 1000))
        shutil.rmtree(src, ignore_errors=True)       # the originals aren't needed any more

