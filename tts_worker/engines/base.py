"""What every engine in the TTS worker shares: the interface, emotion tags and a few text helpers."""

import re
import time

import numpy as np

SR = 24000

# Sound tags people type in chat. RTTS's Orpheus voices read <laugh> style tags; Chatterbox Turbo and Nano know
# [laugh] style ones. Both spellings work with every engine: an engine that knows a tag gets it in its own form,
# the others drop it (instead of reading the word "laugh" out loud). A tag can carry a length after a colon:
# [laugh:short], [laugh:long], [laugh:uncontrolled] / [cough:fit] (the longest, most intense), and [laugh:native]
# (Qwen3-TTS making the sound itself, experimental); an engine without lengths treats it as the plain tag.
TAG = re.compile(r"<\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*([a-z]{1,16}))?\s*>"
                 r"|\[\s*([a-z][a-z _-]{1,20})(?:\s*[:;]\s*([a-z]{1,16}))?\s*\]", re.I)
# (";" works like ":": "[laugh;fit]" was a real typo that got read out as words)
VARIANTS = {"short": "short", "quick": "short", "brief": "short", "long": "long", "longer": "long",
            "prolonged": "long", "fit": "fit", "uncontrolled": "fit", "hysterical": "fit", "native": "native"}
# Experimental (Qwen3-TTS, session 5): fresh, unpredictable vocal improvisation the model makes itself each time
# (qwen3_engine.IMPROV): the most audio each tag may add, in seconds (the part ends earlier if the model stops)
IMPROV_S = {"random": 6.0, "random:long": 10.0, "sing": 10.0, "jsing": 10.0, "csing": 10.0, "jchatter": 8.0,
            "cchatter": 8.0, "hum": 8.0}


def improv_key(value):
    """The IMPROV_S key of a split_tags() tag value, or None: "random" / "random:long" (or :fit), and the others with
    any length word ("hum:native" -> "hum")."""
    name, _, var = value.partition(":")
    if name == "random":
        return "random:long" if var in ("long", "fit") else "random"
    return name if name in IMPROV_S else None


def split_tags(text):
    """[(kind, value)] with kind "text" or "tag" (lower case, spaces for _ and -; a length as "laugh:long", an unknown
    length word is ignored)."""
    out, pos = [], 0
    for m in TAG.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()]))
        name = (m.group(1) or m.group(3)).lower().replace("_", " ").replace("-", " ").strip()
        var = VARIANTS.get((m.group(2) or m.group(4) or "").lower(), "")
        out.append(("tag", "%s:%s" % (name, var) if var else name))
        pos = m.end()
    if pos < len(text):
        out.append(("text", text[pos:]))
    return out


def tag_parts(value):
    """("laugh", "long") for "laugh:long", ("laugh", "") for "laugh"."""
    name, _, var = value.partition(":")
    return name, var


def apply_tags(text, known=(), fmt="[%s]", aliases=None, expand=None):
    """Text with the tags in `known` written as fmt % tag and every other tag removed. `expand(tag, length)` may
    give an engine's own text for a tag with a length (None: the plain tag)."""
    aliases = aliases or {}
    parts = []
    for kind, value in split_tags(text):
        if kind == "text":
            parts.append(value)
            continue
        name, var = tag_parts(value)
        name = aliases.get(name, name)
        if name in known:
            parts.append(" " + ((expand(name, var) if expand and var else None) or fmt % name) + " ")
    return re.sub(r"\s{2,}", " ", "".join(parts)).strip()


def tags_in(text):
    """The tag names in a message (lengths left out)."""
    return [tag_parts(v)[0] for k, v in split_tags(text) if k == "tag"]


def frames_db(x, sr=SR):
    """Level of each 10 ms frame, dBFS."""
    n = sr // 100
    k = len(x) // n
    if k == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(np.asarray(x[:k * n], np.float64).reshape(k, n) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-7))


FX_LENGTHS = ("short", "long", "fit")        # lengths with their own recorded takes (make_vocal_fx.py --lengths)
FX_LEVEL_DB = -28.0                          # the takes' level (mean of their active 10 ms frames)
FX_GAP_S = 0.08                              # a breath of silence between speech and the sound that follows it


class VocalFx:
    """Recorded vocal sounds: models/vocal-fx/<voice folder>/fx.json lists the takes of each sound ("laugh", and
    "laugh:long" for a length, tts_worker/make_vocal_fx.py). Takes are played in turn, so repeats differ."""

    def __init__(self, folder):
        from pathlib import Path
        self.dir = Path(folder)
        self.meta, self.cache, self.turn = {}, {}, {}

    def available(self):
        return self.dir.is_dir()

    def clip(self, sound, folders, length="", exact=False):
        """One take of `sound` (at `length` if there are takes of that length) from the first of `folders` that
        has one, or None. A voice's own normal take comes before another voice's take of that length. exact=True:
        only takes of that length (no normal take instead)."""
        import json
        import wave
        keys = ([sound + ":" + length] if length in FX_LENGTHS else []) + ([] if exact and length else [sound])
        for folder, key in [(f, k) for f in folders for k in keys]:
            if folder not in self.meta:
                try:
                    self.meta[folder] = json.loads((self.dir / folder / "fx.json").read_text("utf-8"))["sounds"]
                except (OSError, ValueError, KeyError):
                    self.meta[folder] = {}
            names = self.meta[folder].get(key) or []
            if not names:
                continue
            turn = self.turn.get(key, 0)
            self.turn[key] = turn + 1
            name = names[turn % len(names)]
            if (folder, name) not in self.cache:
                try:
                    with wave.open(str(self.dir / folder / name)) as w:
                        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
                    self.cache[(folder, name)] = pcm.astype(np.float32) / 32768.0
                except (OSError, EOFError, ValueError):
                    continue
            return self.cache[(folder, name)]
        return None


def fx_pieces(clip, level, after_speech, cancelled, sr=SR):
    """A recorded take as it goes out: level matched to the speech before it (2 dB under, within -12 / +6 dB),
    a breath of silence after speech, in half-second pieces (the character voice converts long takes as they come,
    and a stop is seen between pieces)."""
    gain = 1.0 if level is None else 10 ** (max(-12.0, min(6.0, level - 2.0 - FX_LEVEL_DB)) / 20.0)
    clip = clip * gain
    if after_speech:
        clip = np.concatenate([np.zeros(int(sr * FX_GAP_S), np.float32), clip])
    step = sr // 2
    for i in range(0, clip.size, step):
        if cancelled():
            return
        yield clip[i:i + step]


def speech_level(level, piece):
    """Running level of the speech (the mean of its active frames, smoothed), for fx_pieces."""
    db = frames_db(piece)
    act = db[db > -60]
    if not act.size:
        return level
    return float(np.mean(act)) if level is None else 0.7 * level + 0.3 * float(np.mean(act))


class BaseEngine:
    sr = SR

    def __init__(self, model_dir, variant, device, options, log):
        self.model_dir = model_dir
        self.variant = variant
        self.device = device
        self.options = dict(options or {})
        self.log = log
        self.stats = {}

    def voices(self):
        """[[voice id, label, language code], ...]"""
        return []

    def info(self):
        return {}

    def warm(self):
        """First-use setup (kernels, graphs) now instead of on the first chat message."""
        for _ in self.stream("Hello there, this is a quick test.", "", {}, lambda: False):
            pass

    def wake(self, ms=None):
        """A short burst of work (about `ms` milliseconds of matrix maths) that brings an idle graphics card back to
        its full clock speed: after a few idle seconds the first piece of a message is otherwise about 0.3 s later.
        RTTS sends it about once a second while a chat message is typed."""
        if self.device != "cuda":
            return
        import torch
        ms = float(self.options.get("wake_ms", 15) if ms is None else ms)
        if ms <= 0:
            return
        a = getattr(self, "_wake_a", None)
        if a is None:
            a = self._wake_a = torch.randn(1536, 1536, device="cuda", dtype=torch.float16)
        t = time.perf_counter()
        while (time.perf_counter() - t) * 1000 < ms:
            for _ in range(4):
                b = a @ a
            torch.cuda.synchronize()
        del b

    def stream(self, text, voice, opts, cancelled):
        """Yield float32 24 kHz audio pieces while the message is being made."""
        raise NotImplementedError

    def synth(self, text, voice, opts):
        pieces = list(self.stream(text, voice, opts, lambda: False))
        return np.concatenate(pieces) if pieces else np.zeros(0, np.float32)

    def last_stats(self):
        return self.stats


class Timer:
    def __init__(self):
        self.t0 = time.perf_counter()

    def __call__(self):
        return time.perf_counter() - self.t0
