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
Voices of another language than English are "<language>/<voice>" ("it/giovanni", "ja/female_01").

Model folder layout (made by RTTS's downloader):
    <model_dir>/english/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/italian/model.safetensors, tokenizer.json, embeddings/<voice>.safetensors
    <model_dir>/japanese/japanese.yaml, model.safetensors, tokenizer.model, voices/<voice>.wav
"""

import os
import threading
from pathlib import Path

import numpy as np

from .base import BaseEngine, Timer, apply_tags

REPO = "kyutai/pocket-tts-without-voice-cloning"
JA_REPO = "takuma104/pocket-tts-ja-cc"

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
# language code -> (Pocket's folder / language name, voices)
LANGUAGES = {"en": ("english", VOICES), "it": ("italian", IT_VOICES), "ja": ("japanese", JA_VOICES)}
WARM_TEXT = {"it": "Ciao, questa è una breve prova.", "ja": "こんにちは、これは短いテストです。"}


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
        if code == "ja":     # (not one of Pocket's own languages: its config comes with the model)
            self.model = TTSModel.load_model(config=str(root / self.lang / "japanese.yaml"),
                                             temp=self.options.get("temperature"), quantize=quantize)
        else:
            self.model = TTSModel.load_model(language=self.lang, temp=self.options.get("temperature"),
                                             quantize=quantize)
        if self.model.has_voice_cloning and code != "ja":
            log("Pocket TTS: voice cloning weights loaded")
        if device == "cuda":
            self.model.to("cuda")
        self.states = {}
        self.voice_dir = root / self.lang / "embeddings"
        self.wav_dir = root / self.lang / "voices"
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
            else:            # (Japanese: from its recording, once; the state is kept for the next time)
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
