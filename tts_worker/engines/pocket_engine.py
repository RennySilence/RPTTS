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
RPTTS session 37:
- "ko": seastar105/pocket-tts-korean-100m (CC BY 4.0, a community Korean model distilled from its author's 24-layer
  teacher, voice cloning, no voices of its own). Its voices are Korean recordings made for RPTTS
  (models/pocket-voices/ko/<voice>.wav), like the Russian ones. Its card: English reading is very poor and numbers
  weren't evaluated, so digits are written out as Korean words first (ko_text).
RPTTS session 38:
- "id": anak10thn/pocket-tts-indonesian, its 6-layer student (CC BY 4.0, a community Indonesian model distilled from
  its author's 24-layer teacher, voice cloning). Its voices are the four Common Voice Indonesian prompts its author
  picked (CC0; models/pocket-voices/id/<voice>.wav). As its card says: EOS threshold -6.0 (EOS), digits and "!" are
  out of its vocabulary (id_text writes numbers as Indonesian words and keeps only what its tokenizer knows), and a
  generation now and then comes back silent (retried once with the threshold nudged to -5.0: SILENT_RETRY).
Voices of another language than English are "<language>/<voice>" ("it/giovanni", "ja/female_01").

Model folder layout (made by RTTS's downloader):
    <model_dir>/english/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/italian/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/japanese/japanese.yaml, model.safetensors, tokenizer.model, voices/<voice>.wav
    <model_dir>/german/..., <model_dir>/portuguese/... (as italian)
    <model_dir>/russian/config.yaml, model_fast.safetensors, tokenizer.model (+ embeddings/<voice>.safetensors, made
    from <model_dir>/../pocket-voices/ru/<voice>.wav)
    <model_dir>/korean/korean.yaml, model.safetensors, tokenizer.model (+ embeddings/<voice>.safetensors, made from
    <model_dir>/../pocket-voices/ko/<voice>.wav)
    <model_dir>/indonesian/indonesian_6l.yaml, 6l/model.safetensors, tokenizer.model (+ embeddings/<voice>.safetensors,
    made from <model_dir>/../pocket-voices/id/<voice>.wav)
"""

import os
import re
import threading
import unicodedata
from pathlib import Path

import numpy as np

from .base import BaseEngine, Timer, apply_tags

REPO = "kyutai/pocket-tts-without-voice-cloning"
JA_REPO = "takuma104/pocket-tts-ja-cc"
RU_REPO = "ArtShtorm/Shtorm-PocketTTS-RU"
KO_REPO = "seastar105/pocket-tts-korean-100m"
ID_REPO = "anak10thn/pocket-tts-indonesian"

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
# Korean (session 37): the same kind of recordings, Qwen3-TTS 1.7B's speakers speaking Korean (Sohee natively)
KO_VOICES = [("sohee", "Sohee (female)"), ("vivian", "Vivian (female)"), ("serena", "Serena (female)"),
             ("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("uncle_fu", "Uncle Fu (male)")]
# Indonesian (session 38): Common Voice 22.0 Indonesian prompts (CC0), two women and two men (median pitch 262 / 192
# and 112 / 122 Hz)
ID_VOICES = [("cv_female_a", "Speaker A (female)"), ("cv_female_b", "Speaker B (female)"),
             ("cv_male_a", "Speaker C (male)"), ("cv_male_b", "Speaker D (male)")]
# language code -> (Pocket's folder / language name, voices)
LANGUAGES = {"en": ("english", VOICES), "it": ("italian", IT_VOICES), "ja": ("japanese", JA_VOICES),
             "de": ("german", DE_VOICES), "pt": ("portuguese", PT_VOICES), "ru": ("russian", RU_VOICES),
             "ko": ("korean", KO_VOICES), "id": ("indonesian", ID_VOICES)}
CONFIG_FILE = {"ja": "japanese.yaml", "ru": "config.yaml", "ko": "korean.yaml",     # models that aren't Pocket's own
               "id": "indonesian_6l.yaml"}
PACKED_VOICES = ("ru", "ko", "id")  # voices packed with RPTTS: models/pocket-voices/<language>/<voice>.wav
# (session 38) the end-of-speech threshold a model's card asks for (none = its config's / Pocket's own)
EOS = {"id": -6.0}
# (session 38) models whose card says a generation can come back silent: (threshold for the one retry, the seconds of
# quiet start after which the generation counts as silent and is stopped). Audio is held back only while it is quiet.
SILENT_RETRY = {"id": (-5.0, 2.0)}
SILENT_PEAK = 0.03                  # a piece whose peak is under this (-30 dBFS) is quiet
MAX_CHARS_S = 35.0                  # a take faster than this many letters a second stopped too soon (measured 12-22;
HOLD_S = 0.4                        # the broken one 237: 0.3 s); at most this much audio is held back to check it
WARM_TEXT = {"it": "Ciao, questa è una breve prova.", "ja": "こんにちは、これは短いテストです。",
             "de": "Hallo, das ist ein kurzer Test.", "pt": "Olá, este é um teste rápido.",
             "ru": "Привет, это короткая проверка.", "ko": "안녕하세요, 짧은 테스트입니다.",
             "id": "Halo, ini tes singkat."}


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
                                             temp=self.options.get("temperature"), quantize=quantize,
                                             eos_threshold=EOS.get(code))
        else:
            self.model = TTSModel.load_model(language=self.lang, temp=self.options.get("temperature"),
                                             quantize=quantize)
        if self.model.has_voice_cloning and code not in CONFIG_FILE:
            log("Pocket TTS: voice cloning weights loaded")
        if device == "cuda":
            self.model.to("cuda")
        self.states = {}
        self.voice_dir = root / self.lang / "embeddings"
        # (Russian, Korean, Indonesian: the recordings packed with RPTTS, next to the model folder)
        self.wav_dir = root.parent / "pocket-voices" / code if code in PACKED_VOICES else root / self.lang / "voices"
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
                elif rest.startswith(KO_REPO + "/"):            # (session 37) under korean\, its own names
                    path = root / "korean" / rest[len(KO_REPO) + 1:]
                elif rest.startswith(ID_REPO + "/"):            # (session 38) under indonesian\, its own names
                    path = root / "indonesian" / rest[len(ID_REPO) + 1:]
                else:
                    raise FileNotFoundError("not part of RPTTS's Pocket TTS files: " + file_path)
                if not path.is_file():
                    raise FileNotFoundError(str(path))
                return path
            if file_path.startswith(("http://", "https://")):
                raise FileNotFoundError("RPTTS doesn't let Pocket TTS download " + file_path)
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
            else:            # (Japanese, Russian, Korean, Indonesian: from its recording, once; the state is kept)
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
        elif self.code == "ko":                      # (session 37: its Korean model wasn't taught digits)
            text = ko_text(text)
        elif self.code == "id":                      # (session 38: digits, "!" and quotes aren't in its vocabulary)
            text = id_text(text)
        if not any(c.isalnum() for c in text):
            raise ValueError("nothing speakable")
        state = self._state(voice)
        first = None
        samples = 0
        n = 0
        retry = SILENT_RETRY.get(self.code)
        # (a model that can come back silent or stop at once: the start is held back until it has a loud piece and
        # at least `need` samples, at most HOLD_S; a take that ends before that is retried once)
        need = int(min(HOLD_S, sum(c.isalpha() for c in text) / MAX_CHARS_S) * 24000) if retry else 0
        try:
            for attempt in range(2 if retry else 1):
                held, heard, loud = [], retry is None, False
                eos = self.model.eos_threshold
                if attempt:
                    self.model.eos_threshold = retry[0]
                    self.log("Pocket TTS: %s take, retrying with EOS threshold %.1f"
                             % ("a too short" if loud_before else "a silent", retry[0]))
                try:
                    for audio in self._generate(state, text, cancelled):
                        if not heard:
                            held.append(audio)
                            loud = loud or float(np.abs(audio).max(initial=0.0)) >= SILENT_PEAK
                            size = sum(a.size for a in held)
                            if not loud and size >= retry[1] * 24000:
                                break                # (stopped: it counts as silent)
                            if not loud or size < need:
                                continue
                            heard = True
                            pieces, held = held, []
                        else:
                            pieces = [audio]
                        for piece in pieces:
                            if first is None:
                                first = clock()
                            samples += piece.size
                            n += 1
                            yield piece
                finally:
                    self.model.eos_threshold = eos
                if heard or cancelled():
                    break
                loud_before = loud
            if retry and not heard and not cancelled():
                self.log("Pocket TTS: the retry was %s too" % ("too short" if loud else "silent"))
                for piece in held:                   # (what the second take made, whatever it is)
                    if first is None:
                        first = clock()
                    samples += piece.size
                    n += 1
                    yield piece
        finally:
            # (here, so a message the worker stops early, at the length limit or cancelled, reports its own
            # numbers rather than the previous message's)
            total = clock()
            self.stats = {"first_s": first, "total_s": total, "audio_s": samples / 24000.0, "pieces": n,
                          "rtf": (samples / 24000.0) / total if total > 0 else None}

    def _generate(self, state, text, cancelled):
        """One generation's audio pieces (float32, 24 kHz)."""
        stop = threading.Event()
        # (no inference_mode here: Pocket TTS generates on its own threads, under its own no_grad)
        gen = self.model.generate_audio_stream(state, text, copy_state=True, stop=stop)
        try:
            for chunk in gen:
                if cancelled():
                    stop.set()
                    break
                yield chunk.detach().float().cpu().numpy().reshape(-1)
        finally:
            stop.set()
            gen.close()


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


# ---------------------------------------------------------------- Korean text for the Korean model (session 37)
# Digits as Korean words: Sino-Korean (일, 이, 삼 ... 십, 백, 천, 만, 억, 조; "1" before 십 / 백 / 천 / 만 is left out,
# as it is said), except a whole number of 1-99 directly before a counter that takes native numbers (한 개, 세 명, 두
# 시, 스무 살): the native words, in their short forms before a counter. Decimals: "3.5" -> 삼 점 오.
_KO_DIGITS = "영일이삼사오육칠팔구"
_KO_SMALL = [(1000, "천"), (100, "백"), (10, "십")]
_KO_BIG = [(10 ** 12, "조"), (10 ** 8, "억"), (10 ** 4, "만")]
_KO_NATIVE_ONES = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]
_KO_NATIVE_TENS = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
# counters said with native numbers (time of day 시, but minutes 분 / seconds 초 are Sino-Korean)
_KO_COUNTERS = ("개", "명", "시", "마리", "살", "번", "잔", "권", "대", "사람", "송이", "장", "가지", "시간", "달",
                "벌", "켤레", "그릇", "병", "곳", "판", "통", "척", "채", "발")
_KO_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?:\.\d+)?")


def _ko_below_10000(n):
    words = []
    for unit, name in _KO_SMALL:
        d, n = divmod(n, unit)
        if d:
            words.append(("" if d == 1 else _KO_DIGITS[d]) + name)
    if n:
        words.append(_KO_DIGITS[n])
    return "".join(words)


def ko_number(n):
    """A whole number in Sino-Korean words: 0 -> 영, 15 -> 십오, 250 -> 이백오십, 10000 -> 만, 23456 -> 이만삼천사백오십육."""
    if n == 0:
        return _KO_DIGITS[0]
    if n >= 10 ** 16:                                 # (beyond 조: digit by digit)
        return " ".join(_KO_DIGITS[int(d)] for d in str(n))
    words = []
    for unit, name in _KO_BIG:
        d, n = divmod(n, unit)
        if d:
            words.append(("" if d == 1 and name == "만" else _ko_below_10000(d)) + name)
    if n:
        words.append(_ko_below_10000(n))
    return " ".join(words)


def ko_native(n):
    """1-99 in native Korean words, the forms said before a counter (한, 두, 세, 네, 스무)."""
    tens, ones = divmod(n, 10)
    if tens == 2 and ones == 0:
        return "스무"
    return _KO_NATIVE_TENS[tens] + _KO_NATIVE_ONES[ones]


def _ko_digits(m):
    t = m.group(0).replace(",", "")
    after = m.string[m.end():]
    if "." in t:
        whole, frac = t.split(".", 1)
        return ko_number(int(whole)) + " 점 " + " ".join(_KO_DIGITS[int(d)] for d in frac)
    n = int(t)
    if 1 <= n <= 99 and not t.startswith("0"):
        if after.lstrip(" ").startswith(_KO_COUNTERS):
            return ko_native(n)
    return ko_number(n)


def ko_text(text):
    """What the Korean model reads: digits written out as Korean words (Latin letters are left as they are: the
    model can't read English, and a name kept by the dictionary has no fixed Korean spelling)."""
    return _KO_NUMBER.sub(_ko_digits, text)


# ---------------------------------------------------------------- Indonesian text for the Indonesian model (session 38)
# Its tokenizer (4000 BPE pieces, nmt_nfkc_cf) knows the letters a-z and . , ? only; "-" becomes a space (anak-anak is
# fine). Digits, "!", ";", ":", quotes, brackets and accented letters were <unk> (measured on its tokenizer.model).
_ID_ONES = ["nol", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan"]
_ID_BIG = [(10 ** 12, "triliun"), (10 ** 9, "miliar"), (10 ** 6, "juta")]
_ID_KNOWN = set("abcdefghijklmnopqrstuvwxyz.,? ")
# 1.000 / 1,000 / 1.000.000 (groups of three: thousands, whichever mark), a decimal (3,5 / 2.75), a plain number
_ID_NUMBER = re.compile(r"\d{1,3}(?:([.,])\d{3})(?:\1\d{3})*(?![\d.,]*\d)|\d+(?:[.,]\d+)?")
_ID_PUNCT = {"!": ".", ";": ",", ":": ",", "\u2014": ",", "\u2013": ",", "\u2026": ".", "&": " dan ",
             "%": " persen", "+": " plus ", "=": " sama dengan ", "@": " et ", "#": " nomor "}


def _id_below_1000(n):
    words = []
    hundreds, rest = divmod(n, 100)
    if hundreds:
        words.append("seratus" if hundreds == 1 else _ID_ONES[hundreds] + " ratus")
    if rest >= 20:
        tens, ones = divmod(rest, 10)
        words.append(_ID_ONES[tens] + " puluh" + ("" if not ones else " " + _ID_ONES[ones]))
    elif rest >= 12:
        words.append(_ID_ONES[rest - 10] + " belas")
    elif rest == 11:
        words.append("sebelas")
    elif rest == 10:
        words.append("sepuluh")
    elif rest:
        words.append(_ID_ONES[rest])
    return " ".join(words)


def id_number(n):
    """A whole number in Indonesian words: 15 -> "lima belas", 1500 -> "seribu lima ratus", 2000000 -> "dua juta"."""
    if n == 0:
        return _ID_ONES[0]
    if n >= 10 ** 15:
        return " ".join(_ID_ONES[int(d)] for d in str(n))
    words = []
    for unit, name in _ID_BIG:
        if n >= unit:
            words.append(_id_below_1000(n // unit) + " " + name)
            n %= unit
    if n >= 1000:
        words.append("seribu" if n // 1000 == 1 else _id_below_1000(n // 1000) + " ribu")
        n %= 1000
    if n:
        words.append(_id_below_1000(n))
    return " ".join(words)


def _id_digits(m):
    t = m.group(0)
    if m.group(1):                                   # thousands marks
        return id_number(int(re.sub(r"[.,]", "", t)))
    whole, _sep, frac = t.replace(",", ".").partition(".")
    if len(whole) > 1 and whole.startswith("0"):    # a phone number, a code: digit by digit
        out = " ".join(_ID_ONES[int(d)] for d in whole)
    else:
        out = id_number(int(whole))
    if frac:
        out += " koma " + " ".join(_ID_ONES[int(d)] for d in frac)
    return " " + out + " "


def id_text(text):
    """Text the Indonesian model can read (session 38): numbers as words ("ke-3" -> "ketiga", "ke-1" -> "pertama",
    "15%" -> "lima belas persen", "Rp5.000" -> "lima ribu rupiah", "$5" -> "lima dolar"), "!" -> ".", ";" / ":" / dashes ->
    ",", accents removed (é -> e), anything else its tokenizer doesn't know -> a space."""
    text = re.sub(r"(?i)\bke-?1\b", "pertama", text)
    text = re.sub(r"(?i)\bke-(\d+)\b", lambda m: "ke" + id_number(int(m.group(1))), text)
    text = re.sub(r"(?i)\bRp\.? ?(\d+(?:[.,]\d+)*)", r"\1 rupiah", text)
    text = re.sub(r"\$ ?(\d+(?:[.,]\d+)*)", r"\1 dolar", text)
    text = re.sub(r"(\d)\s*-\s*(?=\d)", r"\1 sampai ", text)     # 3-5 -> tiga sampai lima
    text = _ID_NUMBER.sub(_id_digits, text)
    text = "".join(_ID_PUNCT.get(c, c) for c in text)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = "".join(c if c.lower() in _ID_KNOWN or c == "-" else " " for c in text)
    text = re.sub(r"\s+([.,?])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return re.sub(r"([.,?])(?:[.,?]\s*)+", r"\1", text)
