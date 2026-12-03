"""Pocket TTS (Kyutai, 100M parameters, made to run on the processor), with its built-in voices.

RTTS uses the "without voice cloning" weights (CC BY 4.0), which need no Hugging Face account: the voice-cloning
copy is gated behind a sign-in. The built-in voices are states precomputed by Kyutai (safetensors). Pocket's own
code fetches files from Hugging Face; here every hf:// path it asks for is mapped to RTTS's models folder instead,
so nothing is downloaded at run time.

Model folder layout (made by RTTS's downloader):  <model_dir>/english/model.safetensors, tokenizer.json,
embeddings/<voice>.safetensors
"""

import os
import threading
from pathlib import Path

import numpy as np

from .base import BaseEngine, Timer, apply_tags

REPO = "kyutai/pocket-tts-without-voice-cloning"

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


class Engine(BaseEngine):
    def __init__(self, model_dir, variant, device, options, log):
        super().__init__(model_dir, variant, device, options, log)
        import torch
        self.torch = torch
        self.lang = "english"
        self._patch_downloads(Path(model_dir))
        from pocket_tts import TTSModel
        quantize = bool(self.options.get("quantize")) and device == "cpu"
        self.model = TTSModel.load_model(language=self.lang, temp=self.options.get("temperature"),
                                         quantize=quantize)
        if self.model.has_voice_cloning:
            log("Pocket TTS: voice cloning weights loaded")
        if device == "cuda":
            self.model.to("cuda")
        self.states = {}
        self.voice_dir = Path(model_dir) / self.lang / "embeddings"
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
                if not rest.startswith(REPO + "/languages/"):
                    raise FileNotFoundError("not part of RTTS's Pocket TTS files: " + file_path)
                path = root / rest[len(REPO + "/languages/"):]
                if not path.is_file():
                    raise FileNotFoundError(str(path))
                return path
            if file_path.startswith(("http://", "https://")):
                raise FileNotFoundError("RTTS doesn't let Pocket TTS download " + file_path)
            return Path(file_path)

        for mod in (tm, tc, cfg, pu):
            if hasattr(mod, "download_if_necessary"):
                mod.download_if_necessary = local

    def voices(self):
        return [[v, label, "en"] for v, label in VOICES if (self.voice_dir / (v + ".safetensors")).is_file()]

    def info(self):
        return {"engine": "pocket", "voice_cloning": bool(self.model.has_voice_cloning),
                "quantized": self.quantized}

    def _state(self, voice):
        if voice not in dict(VOICES) or not (self.voice_dir / (voice + ".safetensors")).is_file():
            voice = "alba"
        st = self.states.get(voice)
        if st is None:
            st = self.model.get_state_for_audio_prompt(self.voice_dir / (voice + ".safetensors"))
            self.states[voice] = st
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
        total = clock()
        self.stats = {"first_s": first, "total_s": total, "audio_s": samples / 24000.0, "pieces": n,
                      "rtf": (samples / 24000.0) / total if total > 0 else None}
