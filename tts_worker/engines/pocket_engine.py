"""Pocket TTS (Kyutai, 100M parameters, made to run on the processor), with its built-in voices.

RTTS uses the "without voice cloning" weights (CC BY 4.0), which need no Hugging Face account: the voice-cloning
copy is gated behind a sign-in. The built-in voices are states precomputed by Kyutai (safetensors). Pocket's own
code fetches files from Hugging Face; here every hf:// path it asks for is mapped to RTTS's models folder instead,
so nothing is downloaded at run time.

RPTTS 0.9.1: one model per language, picked by the load option "model_language" (none = English, as before):
- "it": Kyutai's Italian model (same repository and licence), with Kyutai's states of its voices for that model.
- "ja": takuma104/pocket-tts-ja-cc (CC BY 4.0, Pocket TTS fine-tuned on CC BY Japanese speech; it keeps voice
  cloning). Its ten voices are short recordings made with Irodori-TTS from text descriptions (nobody's voice): each
  is turned into a voice state the first time it is used and kept as embeddings/<voice>.safetensors next to them.
RPTTS 0.9.2:
- "de" / "pt": Kyutai's German and Portuguese models (same repository and licence), with Kyutai's states of its
  voices for each (Juergen speaks German natively, Rafael Portuguese; the rest are the English voices' speakers).
- "ru": ArtShtorm/Shtorm-PocketTTS-RU v2 "fast" (CC BY 4.0, Pocket TTS fine-tuned for Russian, voice cloning, no
  voices of its own). Its voices are Russian recordings made for RPTTS (models/pocket-voices/ru/<voice>.wav), turned
  into states once like the Japanese ones. It reads Cyrillic only (its card: Latin letters and digits aren't
  supported), so digits are written out as Russian words and Latin letters are spelled in Cyrillic first (ru_text).
Voices of another language than English are "<language>/<voice>" ("it/giovanni", "ja/female_01").

Model folder layout (made by RTTS's downloader):
    <model_dir>/english/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/italian/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/japanese/japanese.yaml, model.safetensors, tokenizer.model, voices/<voice>.wav
    <model_dir>/german/..., <model_dir>/portuguese/... (as italian)
    <model_dir>/russian/config.yaml, model_fast.safetensors, tokenizer.model (+ embeddings/<voice>.safetensors, made
    from <model_dir>/../pocket-voices/ru/<voice>.wav)
"""

import os
import re
import threading
from pathlib import Path

import numpy as np

from .base import BaseEngine, Timer, apply_tags

REPO = "kyutai/pocket-tts-without-voice-cloning"
JA_REPO = "takuma104/pocket-tts-ja-cc"
RU_REPO = "ArtShtorm/Shtorm-PocketTTS-RU"

# (id, label): voices with licences that allow reuse (CC BY 4.0 / CC0 / Kyutai's own recordings); see
# THIRD_PARTY_NOTICES.md. Labels say what they sound like.
VOICES = [
    ("alba", "Alba (female)"), ("anna", "Anna (female)"), ("azelma", "Azelma (female)"),
    ("eponine", "Eponine (female)"), ("eve", "Eve (female)"), ("fantine", "Fantine (female)"),
    ("jane", "Jane (female)"), ("mary", "Mary (female)"), ("vera", "Vera (female)"),
    ("caro_davy", "Caro (female)"), ("cosette", "Cosette (female)"),
    ("charles", "Charles (male)"), ("george", "George (male)"), ("michael", "Michael (male)"),
    ("paul", "Paul (male)"), ("javert", "Javert (male)"), ("marius", "Marius (male)"), ("jean", "Jean (male)"),
    ("bill_boerst", "Bill (male)"), ("peter_yearsley", "Peter (male)"), ("stuart_bell", "Stuart (male)"),
]
# Italian: Giovanni speaks Italian natively (Common Voice, CC0); the others are the English voices' speakers
IT_VOICES = [("giovanni", "Giovanni (male)")] + VOICES
# Japanese: the model's own synthetic voices (its voices/voices.json describes them)
JA_VOICES = [
    ("female_01", "Calm announcer (female)"), ("female_02", "Bright, cheerful (female)"),
    ("female_03", "Gentle (female)"), ("female_04", "Low, cool (female)"), ("female_05", "High, cute (female)"),
    ("male_01", "Calm narrator (male)"), ("male_02", "Bright, fresh (male)"), ("male_03", "Gentle (male)"),
    ("male_04", "Deep, older (male)"), ("male_05", "Light (male)"),
]
# German / Portuguese (RPTTS 0.9.2): the native speaker first, then the English voices' speakers
DE_VOICES = [("juergen", "Jürgen (male)")] + VOICES
PT_VOICES = [("rafael", "Rafael (male)")] + VOICES
# Russian: recordings made for RPTTS with Qwen3-TTS 1.7B's speakers speaking Russian
RU_VOICES = [("vivian", "Vivian (female)"), ("serena", "Serena (female)"), ("sohee", "Sohee (female)"),
             ("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("uncle_fu", "Uncle Fu (male)")]
# language code -> (Pocket's folder / language name, voices)
LANGUAGES = {"en": ("english", VOICES), "it": ("italian", IT_VOICES), "ja": ("japanese", JA_VOICES),
             "de": ("german", DE_VOICES), "pt": ("portuguese", PT_VOICES), "ru": ("russian", RU_VOICES)}
CONFIG_FILE = {"ja": "japanese.yaml", "ru": "config.yaml"}   # models that aren't Pocket's own languages
WARM_TEXT = {"it": "Ciao, questa è una breve prova.", "ja": "こんにちは、これは短いテストです。",
             "de": "Hallo, das ist ein kurzer Test.", "pt": "Olá, este é um teste rápido.",
             "ru": "Привет, это короткая проверка."}


class Engine(BaseEngine):
    def __init__(self, model_dir, variant, device, options, log):
        super().__init__(model_dir, variant, device, options, log)
        import torch
        self.torch = torch
        code = str(self.options.get("model_language") or "en")
        if code not in LANGUAGES:
            raise ValueError("Pocket TTS has no %s model" % code)
        self.code = code
        self.lang, self.catalog = LANGUAGES[code]
        root = Path(model_dir)
        self._patch_downloads(root)
        from pocket_tts import TTSModel
        quantize = bool(self.options.get("quantize")) and device == "cpu"
        if code in CONFIG_FILE:    # (not one of Pocket's own languages: its config comes with the model)
            self.model = TTSModel.load_model(config=str(root / self.lang / CONFIG_FILE[code]),
                                             temp=self.options.get("temperature"), quantize=quantize)
        else:
            self.model = TTSModel.load_model(language=self.lang, temp=self.options.get("temperature"),
                                             quantize=quantize)
        if self.model.has_voice_cloning and code not in CONFIG_FILE:
            log("Pocket TTS: voice cloning weights loaded")
        if device == "cuda":
            self.model.to("cuda")
        self.states = {}
        self.voice_dir = root / self.lang / "embeddings"
        # (Russian: the recordings packed with RPTTS, next to the model folder)
        self.wav_dir = root.parent / "pocket-voices" / "ru" if code == "ru" else root / self.lang / "voices"
        self.prefix = "" if code == "en" else code + "/"
        self.quantized = quantize

    def _patch_downloads(self, root):
        """Pocket TTS resolves hf://repo/path@revision with huggingface_hub. Map those to local files."""
        import pocket_tts.models.tts_model as tm
        import pocket_tts.modules.text_conditioner as tc
        import pocket_tts.utils.config as cfg
        import pocket_tts.utils.utils as pu

        def local(file_path):
            file_path = str(file_path)
            if file_path.startswith("hf://"):
                rest = file_path[5:].split("@", 1)[0]
                if rest.startswith(REPO + "/languages/"):
                    path = root / rest[len(REPO + "/languages/"):]
                elif rest.startswith(JA_REPO + "/"):            # its files keep their own names under japanese\
                    sub = rest[len(JA_REPO) + 1:]
                    path = root / "japanese" / (sub[len("japanese/"):] if sub.startswith("japanese/") else sub)
                elif rest.startswith(RU_REPO + "/"):            # (RPTTS 0.9.2) under russian\, its own names
                    path = root / "russian" / rest[len(RU_REPO) + 1:]
                else:
                    raise FileNotFoundError("not part of RTTS's Pocket TTS files: " + file_path)
                if not path.is_file():
                    raise FileNotFoundError(str(path))
                return path
            if file_path.startswith(("http://", "https://")):
                raise FileNotFoundError("RTTS doesn't let Pocket TTS download " + file_path)
            return Path(file_path)

        for mod in (tm, tc, cfg, pu):
            if hasattr(mod, "download_if_necessary"):
                mod.download_if_necessary = local

    def _has(self, name):
        return (self.voice_dir / (name + ".safetensors")).is_file() or (self.wav_dir / (name + ".wav")).is_file()

    def voices(self):
        return [[self.prefix + v, label, self.code] for v, label in self.catalog if self._has(v)]

    def warm(self):
        """As BaseEngine.warm; another language warms up with its own words and the voice that is picked (load option
        "voice"), so a Japanese voice's state is made now rather than on the first message (about 2 s once)."""
        text = WARM_TEXT.get(self.code, "Hello there, this is a quick test.")
        for _ in self.stream(text, str(self.options.get("voice") or ""), {}, lambda: False):
            pass

    def info(self):
        return {"engine": "pocket", "voice_cloning": bool(self.model.has_voice_cloning),
                "quantized": self.quantized, "language": self.code}

    def _state(self, voice):
        name = voice[len(self.prefix):] if self.prefix and voice.startswith(self.prefix) else voice
        if name not in dict(self.catalog) or not self._has(name):
            name = next((v for v, _label in self.catalog if self._has(v)), self.catalog[0][0])
        st = self.states.get(name)
        if st is None:
            emb = self.voice_dir / (name + ".safetensors")
            if emb.is_file():
                st = self.model.get_state_for_audio_prompt(emb)
            else:            # (Japanese, Russian: from its recording, once; the state is kept for the next time)
                st = self.model.get_state_for_audio_prompt(self.wav_dir / (name + ".wav"))
                try:
                    from pocket_tts.models.model_state import export_model_state
                    emb.parent.mkdir(parents=True, exist_ok=True)
                    tmp = emb.with_name(emb.name + ".part")
                    export_model_state(st, tmp)
                    os.replace(tmp, emb)
                except Exception as e:
                    self.log("Pocket TTS: couldn't keep the voice state of %s (%s)" % (name, e))
            self.states[name] = st
        return st

    def stream(self, text, voice, opts, cancelled):
        clock = Timer()
        text = apply_tags(text)                      # Pocket TTS has no sound tags
        if self.code == "ru":                        # (its Russian model reads Cyrillic letters only)
            text = ru_text(text)
        if not any(c.isalnum() for c in text):
            raise ValueError("nothing speakable")
        state = self._state(voice)
        stop = threading.Event()
        first = None
        samples = 0
        n = 0
        # (no inference_mode here: Pocket TTS generates on its own threads, under its own no_grad)
        gen = self.model.generate_audio_stream(state, text, copy_state=True, stop=stop)
        try:
            for chunk in gen:
                if cancelled():
                    stop.set()
                    break
                audio = chunk.detach().float().cpu().numpy().reshape(-1)
                if first is None:
                    first = clock()
                samples += audio.size
                n += 1
                yield audio
        finally:
            stop.set()
            gen.close()
            # (here, so a message the worker stops early, at the length limit or cancelled, reports its own
            # numbers rather than the previous message's)
            total = clock()
            self.stats = {"first_s": first, "total_s": total, "audio_s": samples / 24000.0, "pieces": n,
                          "rtf": (samples / 24000.0) / total if total > 0 else None}


# ---------------------------------------------------------------- Russian text for the Russian model (RPTTS 0.9.2)
_RU_ONES = ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять",
            "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать",
            "восемнадцать", "девятнадцать"]
_RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят",
            "девяносто"]
_RU_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот",
                "девятьсот"]
# (one, two-four, five+) forms of each power of a thousand; thousands are feminine (одна / две тысячи)
_RU_POWERS = [("тысяча", "тысячи", "тысяч"), ("миллион", "миллиона", "миллионов"),
              ("миллиард", "миллиарда", "миллиардов")]


def _ru_below_1000(n, feminine=False):
    words = []
    if n >= 100:
        words.append(_RU_HUNDREDS[n // 100])
        n %= 100
    if n >= 20:
        words.append(_RU_TENS[n // 10])
        n %= 10
    if n or not words:
        if not n and words:
            pass
        elif feminine and n in (1, 2):
            words.append("одна" if n == 1 else "две")
        else:
            words.append(_RU_ONES[n])
    return [w for w in words if w]


def ru_number(n):
    """A whole number as Russian words (the plain counting form: "21" -> "двадцать один")."""
    if n == 0:
        return _RU_ONES[0]
    if n >= 10 ** 12:                 # (beyond what a chat message needs: digit by digit)
        return " ".join(_RU_ONES[int(d)] for d in str(n))
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    words = []
    for power in range(len(groups) - 1, -1, -1):
        g = groups[power]
        if not g:
            continue
        if not (power == 1 and g == 1):          # ("1000" -> "тысяча", not "одна тысяча")
            words += _ru_below_1000(g, feminine=(power == 1))
        if power:
            one, few, many = _RU_POWERS[power - 1]
            last2, last = g % 100, g % 10
            words.append(one if last == 1 and last2 != 11 else
                         few if 2 <= last <= 4 and not 12 <= last2 <= 14 else many)
    return " ".join(words)


# Latin letters spelled in Cyrillic (a rough reading of English names and words, so they're spoken rather than
# skipped); digraphs first
_RU_LATIN = [("sch", "ш"), ("sh", "ш"), ("ch", "ч"), ("th", "т"), ("ph", "ф"), ("kh", "х"), ("zh", "ж"),
             ("ts", "ц"), ("ee", "и"), ("oo", "у"), ("ck", "к"), ("qu", "кв"), ("x", "кс"), ("j", "дж"), ("y", "й"),
             ("w", "в"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("e", "е"), ("f", "ф"), ("g", "г"),
             ("h", "х"), ("i", "и"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"),
             ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"), ("z", "з")]
_RU_LATIN_RE = re.compile("|".join(re.escape(a) for a, _b in _RU_LATIN), re.I)
_RU_LATIN_MAP = dict(_RU_LATIN)
_RU_NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)|\d+(?:[.,]\d+)?")


def _ru_spell(m):
    t = m.group(0)
    out = _RU_LATIN_MAP[t.lower()]
    return out.capitalize() if t[:1].isupper() else out


def _ru_digits(m):
    t = re.sub("[ \u00a0\u202f]", "", m.group(0))
    whole, _sep, frac = re.sub("[.,]", " ", t).partition(" ")
    if not frac:
        return ru_number(int(whole))
    return "%s запятая %s" % (ru_number(int(whole)), ru_number(int(frac)))   # ("3.5": "три запятая пять")


def ru_text(text):
    """Text the Russian model can read: digits as words ("в 5 минут" -> "в пять минут"), Latin letters in Cyrillic
    ("Kaito" -> "Каито"). Cyrillic text is unchanged."""
    text = _RU_NUMBER.sub(_ru_digits, text)
    return _RU_LATIN_RE.sub(_ru_spell, text)
