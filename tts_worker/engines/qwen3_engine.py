"""Qwen3-TTS 12 Hz CustomVoice (Alibaba Qwen, Apache-2.0), 0.6B or 1.7B, through faster-qwen3-tts (MIT), which
captures each decoding step as a CUDA graph and streams the audio while it is made.

Voices are Qwen's nine built-in speakers; each can speak every supported language, so a voice id is
"<language>/<speaker>" (e.g. "en/ryan"). The 1.7B model also follows a short style instruction (an emotion or a
way of speaking); 0.6B ignores it.

Model folder layout: the Hugging Face repo as it is (config.json, model.safetensors, ...). Both sizes use the same
speech tokenizer (682 MB): when <model_dir>/speech_tokenizer is missing it is hard-linked from the
"tokenizer_dir" option (no second copy on disk).
"""

import os
import time
from pathlib import Path

import numpy as np

from .base import (IMPROV_S, BaseEngine, Timer, VocalFx, apply_tags, fx_pieces, improv_key, speech_level,
                   split_tags, tag_parts, tags_in)

LANGUAGES = {"en": "English", "es": "Spanish", "fr": "French", "pt": "Portuguese", "de": "German",
             "ru": "Russian", "zh": "Chinese", "it": "Italian", "ja": "Japanese", "ko": "Korean"}
# (speaker, label) in the order RTTS lists them: native English speakers first
SPEAKERS = [("ryan", "Ryan (male)"), ("aiden", "Aiden (male)"), ("vivian", "Vivian (female)"),
            ("serena", "Serena (female)"), ("ono_anna", "Ono Anna (female)"), ("sohee", "Sohee (female)"),
            ("uncle_fu", "Uncle Fu (male)"), ("dylan", "Dylan (male)"), ("eric", "Eric (male)")]
TOKENIZER_FILES = ("config.json", "configuration.json", "model.safetensors", "preprocessor_config.json")
# sound tags typed in chat -> a style instruction for the 1.7B model (it has no sound tags of its own)
TAG_STYLE = {"laugh": "Laughing, amused.", "chuckle": "Amused, with a light chuckle.", "sigh": "Sighing, weary.",
             "gasp": "Surprised, gasping.", "groan": "Annoyed, groaning.", "cry": "Sad, close to tears.",
             "whisper": "Whispering quietly.", "yell": "Shouting loudly.", "angry": "Angry.", "sad": "Sad.",
             "happy": "Happy and excited.", "excited": "Very excited.", "crying": "Sad, close to tears.",
             "whispering": "Whispering quietly.", "surprised": "Surprised and curious.",
             "sarcastic": "Sarcastic, dry and unimpressed.", "fear": "Scared and nervous.", "dramatic": "Dramatic."}
# Speaking tones (session 7, RTTS's Voice Options > Tone): one style instruction for the whole message, sent as the
# request's "tone" option, never in the text (so it is never typed, translated or read out). It fills in only where
# nothing else set an instruction: a style tag keeps its own for the words it covers, the [laugh:native] and
# improvisation parts keep theirs, an "instruct" option (tests) holds for everything. The 0.6B model takes no
# instructions (instruct_ok), so it ignores tones (RTTS doesn't send them to it either).
TONES = {"plain": "Plain, neutral and natural, without strong emotion.",
         "soft": "Soft-spoken and gentle, calm and quiet.",
         "serious": "Serious and focused, steady and measured.",
         "nonchalant": "Nonchalant and casual, relaxed, as if it is no big deal.",
         "flat": "Flat and monotone, with little expression.",
         "playful": "Playful and teasing, lighthearted and bright.",
         "authoritative": "Authoritative and commanding, firm and confident."}


def tone_text(opts):
    """The instruction of the tone in a request's options, or None (no tone, Off, or a name RTTS doesn't know)."""
    return TONES.get(str((opts or {}).get("tone") or "").strip().lower())


def _on(value):
    return str(value).lower() not in ("0", "false", "no", "off", "none")


# Vocal sounds Qwen3-TTS can't make (measured 2026-11-30: [laugh] as a style instruction gave amused speech, not a
# laugh; [sigh] / [cough] no event), played from recordings Chatterbox Turbo made in the Chatterbox voice built from
# the same Qwen speaker (tts_worker\make_vocal_fx.py -> models\vocal-fx\<voice>\<sound>-<n>.wav, at FX_LEVEL_DB)
FX_SOUNDS = {"laugh", "chuckle", "sigh", "cough", "gasp", "groan", "sniff", "clear throat", "shush"}
FX_ALIASES = {"laughing": "laugh", "giggle": "chuckle", "sniffle": "sniff", "clearthroat": "clear throat",
              "sighing": "sigh"}
FX_VOICE = {"vivian": "vivian", "serena": "serena", "ono_anna": "ono-anna", "sohee": "default", "ryan": "ryan",
            "aiden": "ryan", "uncle_fu": "ryan", "dylan": "ryan", "eric": "ryan"}
# (level, gap, lengths: tts_worker/engines/base.py VocalFx. A recorded sound can have a length, [laugh:short],
# [laugh:long], [laugh:uncontrolled] = [laugh:fit]: separate takes made for that length (make_vocal_fx.py --lengths),
# each one performance, never a loop or a stretch)
# [laugh:native] (experimental): Qwen3-TTS makes the sound itself from this text and style instruction, as its own
# part of the message (a different take every time; may come out as a laugh, as laughing speech, or now and then as
# something else). Prompts picked by measurement: benchmarks/checks/vocal_lengths.py
NATIVE = {"laugh": ("Hahahahaha! Hahahaha!", "Laughing hysterically, unable to stop laughing.")}
NATIVE_MAX_S = 8.0                 # the most audio one native sound may take (then it ends with a fade)
# Experimental (session 5): spontaneous vocal improvisation, [random], [random:long], [sing], [jsing], [csing],
# [jchatter], [cchatter], [hum] / [hum:native]. Like [laugh:native], each is its own part that the model makes fresh
# every time (no recordings): a few syllables of text, a style instruction (1.7B) and, for the J / C ones, Japanese
# or Chinese as the language of that part only (the voice stays the same; the speech around it keeps its own
# language). Each kind: (language code or None = the voice's own, texts (one picked at random), instruction).
# How long each may run: base.IMPROV_S (the part ends sooner when the model stops by itself). [random] picks a kind
# at random; [random:long] chains two different kinds within its 10 s. Measured (benchmarks/checks/improv_probe.py,
# 96 takes): sing 2.3-3.8 s, jsing often the full 10 s, csing 3-10 s, hum 2-7 s, chatter 3-6.5 s; a single syllable
# with no instruction (to summon the runaway babble on purpose) mostly stopped after 0.4-0.8 s, so it isn't used.
IMPROV = {
    "sing": (None, ["La la la, la la la la, la la!", "Na na na, na-na, na na na!", "Doo doo doo, da da da, doo!"],
             "Singing a short, cheerful little melody."),
    "jsing": ("ja", ["ら、ら、ら〜、ららら〜、るる〜", "ラララ、ラララ、ラーラーラー", "ふんふん、ららら、ふーんふん〜"],
              "Singing a short, playful little melody."),
    "csing": ("zh", ["啦啦啦～啦啦～啦啦啦～", "啦～啦～啦～，啦啦啦啦～", "嗯嗯～啦啦～啦啦啦～"],
              "Singing a short, cheerful little melody."),
    "jchatter": ("ja", ["えっとね、それでね、あのね、ほんとにね！", "あれ？なんだっけ…まあいいや、えへへ。",
                        "ねえねえ、聞いて聞いて！すごいんだよ！"],
                 "Chattering quickly and playfully, as if talking to oneself."),
    "cchatter": ("zh", ["哎呀，那个，就是说嘛，你懂的！", "嗯…等一下，我想想，哈哈，算了算了。",
                        "你知道吗？我跟你说，真的超好玩的！"],
                 "Chattering quickly and playfully, as if talking to oneself."),
    "hum": (None, ["Hmm hmm hmm, mm-hmm, hmm hmm.", "Mmm, mm-mm, mmm, mm-hmm.", "Hmm-hmm, hmm, hmm-hmm-hmm."],
            "Humming a gentle little tune with lips closed."),
}
IMPROV_RANDOM = ["sing", "jsing", "csing", "jchatter", "cchatter", "hum"]
# livelier than speech (0.9 / top-k 50 / repetition 1.05): without the repetition penalty the sung kinds hold their
# notes (measured, Vivian + Serena: jsing 80 % voiced vs 54 %, csing's voiced runs 1.34 s vs 0.82 s; lengths alike)
IMPROV_SAMPLING = {"temperature": 1.0, "top_k": 80, "repetition_penalty": 1.0}
IMPROV_CHAIN_MIN_S = 1.5           # [random:long]: a second kind only when at least this much of the 10 s is left


def segment_budget(text):
    """The most audio one spoken part can need (the worker's speech_budget, per part: a part that runs away, like
    Vivian's 45 s for "Hmm.", ends there and the message goes on)."""
    wide = sum(1 for c in text if 0x2E80 <= ord(c) <= 0x9FFF or 0xAC00 <= ord(c) <= 0xD7AF)
    return 2.0 + 0.2 * (len(text.strip()) - wide) + 0.6 * wide


class DecoderGraphs:
    """The speech tokenizer's decoder (codes -> 24 kHz audio) as CUDA graphs, one per window length, sharing one
    memory pool (only one runs at a time).

    Measured eager on the RTX 4060 Ti (2026-11-30): 16.1 ms for 4 frames, 21.6 ms for 29: the decoder is a long
    chain of small kernels (causal convs, a sliding-window transformer, upsampling, Snake activations), so on
    Windows its time is mostly kernel launches. Streaming decodes the same few window lengths over and over (the
    first chunks whole, then 25 context frames + the new chunk), so each length is captured once at load.

    `decode` is a drop-in for Qwen3TTSTokenizer.decode({"audio_codes": (1, T, 16)}): the same computation as the
    tokenizer's own path for T <= 300 frames (one decoder pass, codes clamped at 0, audio cut to T x 1920 samples),
    and anything else (other lengths, batches, padding) goes to the original."""

    def __init__(self, tokenizer, lengths, log):
        import torch
        self.torch = torch
        self.orig = tokenizer.decode
        self.dec = tokenizer.model.decoder
        self.nq = int(self.dec.config.num_quantizers)
        self.up = int(tokenizer.model.get_decode_upsample_rate())
        self.sr = int(tokenizer.model.get_output_sample_rate())
        self.pool = torch.cuda.graph_pool_handle()
        # one capture stream for every graph: PyTorch gives each stream its own cuBLAS workspace (~8 MB, kept for
        # the graph), so a new stream per capture cost 8 MB per graph
        self.stream = torch.cuda.Stream()
        self.graphs = {}
        t = time.perf_counter()
        before = torch.cuda.memory_reserved()
        # largest first: the smaller graphs then fit in the blocks the largest one freed (ascending order, each
        # graph needing slightly bigger blocks than the last, reserved +646 MB for 29 lengths)
        for n in sorted({int(n) for n in lengths}, reverse=True):
            self._capture(n)
        tokenizer.decode = self.decode
        log("Decoder graphs: %d lengths (%d-%d frames) in %.2f s, +%d MB reserved" % (
            len(self.graphs), min(self.graphs), max(self.graphs), time.perf_counter() - t,
            (torch.cuda.memory_reserved() - before) / 2 ** 20))

    def _capture(self, n):
        torch = self.torch
        codes = torch.zeros(1, self.nq, n, dtype=torch.long, device="cuda")
        with torch.inference_mode():          # autograd off: the graph keeps no intermediates for a backward pass
            s = self.stream
            s.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(s):
                for _ in range(2):
                    self.dec(codes)
            torch.cuda.current_stream().wait_stream(s)
            g = torch.cuda.CUDAGraph()
            with torch.cuda.graph(g, pool=self.pool, stream=s):
                out = self.dec(codes)
        self.graphs[n] = (g, codes, out)

    def decode(self, encoded):
        torch = self.torch
        codes = encoded.get("audio_codes") if isinstance(encoded, dict) and len(encoded) == 1 else None
        if (not isinstance(codes, torch.Tensor) or codes.dim() != 3 or codes.shape[0] != 1
                or codes.shape[1] not in self.graphs or codes.shape[2] != self.nq or not codes.is_cuda
                or bool((codes[0, :, 0] < 0).any())):
            return self.orig(encoded)
        n = codes.shape[1]
        g, buf, out = self.graphs[n]
        with torch.inference_mode():
            buf.copy_(torch.clamp(codes, min=0).transpose(1, 2))
            g.replay()
            wav = out.squeeze(1)[0, :n * self.up].to(torch.float32).cpu().numpy()
        return [wav], self.sr

    def replay_smallest(self):
        g = self.graphs[min(self.graphs)][0]
        g.replay()


def link_tokenizer(model_dir, tokenizer_dir):
    dest = Path(model_dir) / "speech_tokenizer"
    if (dest / "model.safetensors").is_file() or not tokenizer_dir:
        return
    src = Path(tokenizer_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for name in TOKENIZER_FILES:
        if not (dest / name).exists():
            try:
                os.link(src / name, dest / name)
            except OSError:
                import shutil
                shutil.copyfile(src / name, dest / name)


class Engine(BaseEngine):
    def __init__(self, model_dir, variant, device, options, log):
        super().__init__(model_dir, variant, device, options, log)
        import torch
        if device != "cuda":
            raise ValueError("Qwen3-TTS needs a graphics card (NVIDIA CUDA, or AMD ROCm in RPTTS's experimental AMD "
                             "build).")
        self.torch = torch
        link_tokenizer(model_dir, self.options.get("tokenizer_dir"))
        from faster_qwen3_tts import FasterQwen3TTS
        self.model = FasterQwen3TTS.from_pretrained(
            str(model_dir), device="cuda", dtype=torch.bfloat16, attn_implementation="sdpa",
            max_seq_len=int(self.options.get("max_seq_len") or 1024), local_files_only=True)
        self.lean = {}
        if _on(self.options.get("lean", True)):
            self._lean()
        self.weights = "bf16"
        if str(self.options.get("weights") or "bf16").lower() == "int8":      # experimental, off by default
            self._int8(int(self.options.get("int8_group") or 128), self.options.get("int8_predictor"))
        self.model.warmup(prefill_len=100)
        self.size = getattr(self.model.model.model, "tts_model_size", "")
        self.chunk = int(self.options.get("chunk_size") or 4)
        self.dec_graphs = None
        dg = str(self.options.get("decoder_graphs", False)).lower()
        if _on(dg):
            try:
                # Streaming decodes the first chunks whole (4, 8, ... 28 frames, once per message), then windows of
                # 25 context frames + the new chunk (29) for the rest. Each graph costs ~8 MB of card memory
                # outside PyTorch (measured), so "true" captures only the first chunk (first-audio latency) and the
                # steady window; "all" every length up to 25 + chunk. Measured on 1.7B (bit-identical audio):
                # true +104 MB card, 2.08x -> 2.15x real time, first piece -12 ms; all +286 MB, 2.21x. Off by
                # default (memory first) until it proves itself next to a game.
                lengths = range(1, 26 + self.chunk) if dg == "all" else (self.chunk, 25 + self.chunk)
                self.dec_graphs = DecoderGraphs(self.model.speech_tokenizer, lengths, log)
            except Exception as err:                    # eager decoding still works
                log("Decoder graphs unavailable, decoding eagerly: %r" % err)
                self.dec_graphs = None
        self.first_chunk = int(self.options.get("first_chunk") or 0)
        have = {s.lower() for s in (self.model.model.get_supported_speakers() or [])}
        self.speakers = [(s, label) for s, label in SPEAKERS if s in have] or [(s, s) for s in sorted(have)]
        self.fx_voice = dict(FX_VOICE)
        self.imported = {}             # voice id -> its models/qwen3-voices/<id>.json
        if _on(self.options.get("imported_voices", True)):
            try:
                self._import_voices()
            except Exception as err:                    # the built-in speakers still work
                log("Imported voices unavailable: %r" % err)
        self.instruct_ok = "0b6" not in str(self.size)
        self.fx_dir = Path(self.options.get("vocal_fx_dir") or (Path(model_dir).parent / "vocal-fx"))
        self.fx_on = _on(self.options.get("vocal_fx", True)) and self.fx_dir.is_dir()
        self.fx = VocalFx(self.fx_dir)
        self._time_stages()

    def _time_stages(self):
        """Per-message timings for RTTS's diagnostics, split where faster-qwen3-tts doesn't: preparing the prompt
        (tokenizing the text, looking up its embeddings, building the speaker / instruction prompt) and the speech
        tokenizer's decoder (codes -> audio). Two perf_counter calls around each; nothing else changes."""
        self.clock = {"prep_s": 0.0, "dec_s": 0.0, "decs": 0, "dec_first_s": None}
        clock = self.clock
        prep = self.model._prepare_generation_custom

        def timed_prep(*a, **k):
            t = time.perf_counter()
            try:
                return prep(*a, **k)
            finally:
                clock["prep_s"] += time.perf_counter() - t

        self.model._prepare_generation_custom = timed_prep
        tok = self.model.speech_tokenizer
        decode = tok.decode

        def timed_decode(*a, **k):
            t = time.perf_counter()
            try:
                return decode(*a, **k)
            finally:
                d = time.perf_counter() - t
                clock["dec_s"] += d
                clock["decs"] += 1
                if clock["dec_first_s"] is None:
                    clock["dec_first_s"] = d

        tok.decode = timed_decode

    def _lean(self):
        """Video memory that making speech with the built-in speakers doesn't need (see lean.py): the text-token
        table (151,936 x 2,048, 594 MB in both sizes) is only looked up when a message is prepared, so it stays in
        RAM; the speech tokenizer's encoder (107 MB with its buffers) only turns reference recordings into codes
        (voice cloning, which the CustomVoice models don't do), so it goes to RAM as well (decoding never reads it:
        the tokenizer keeps the device it was loaded on). Measured: the card 712 MB lighter for 1.7B, audio
        bit-identical (benchmarks/checks/lean_parity.py)."""
        from .lean import RamEmbedding, free_cached, module_mb
        talker = self.model.model.model.talker
        emb = talker.model.text_embedding
        self.lean["text_embedding_mb"] = round(module_mb(emb), 1)
        talker.model.text_embedding = RamEmbedding(emb, "cuda")
        del emb
        enc = getattr(getattr(self.model.speech_tokenizer, "model", None), "encoder", None)
        if enc is not None:
            self.lean["tokenizer_encoder_mb"] = round(module_mb(enc), 1)
            enc.to("cpu")
        free_cached()
        self.log("Lean loading: %s MB moved to RAM" % self.lean)

    def _import_voices(self):
        """Voices made by tts_worker/make_qwen_voice.py (models/qwen3-voices/<id>.json + <id>.<1b7|0b6>.npy): the
        speaker embedding Qwen3-TTS Base's speaker encoder made from a recording of another voice. CustomVoice's
        built-in speakers are rows of the codec embedding table in that same space (measured: each speaker's own
        speech embeds closest to its row, cosine 0.96), and the row is the only thing that tells the model who
        speaks (one prompt slot before the text). So each imported voice is written into an unused row (one that
        was never trained: its norm is ~0.02, a speaker's ~15) and registered as one more speaker: the model,
        streaming, CUDA graphs (only the prompt changes), style instructions and int8 weights are untouched, and
        the built-in speakers keep their rows. Option "voice_scale": "raw" (default, the embedding as the encoder
        made it) or "rows" (scaled to the built-in rows' mean length)."""
        import json
        import torch
        folder = Path(self.options.get("voices_dir") or (Path(self.model_dir).parent / "qwen3-voices"))
        if not folder.is_dir():
            return
        m = self.model.model.model
        cfg = m.config.talker_config
        table = m.talker.get_input_embeddings().weight
        head = getattr(m.talker, "codec_head", None)
        if head is not None and head.weight.data_ptr() == table.data_ptr():
            raise RuntimeError("codec embedding tied to the output head")       # rows would change what it says
        tag = "0b6" if "0b6" in str(getattr(m, "tts_model_size", "")) else "1b7"
        builtin = set(cfg.spk_id)
        used = set(cfg.spk_id.values()) | set(cfg.codec_language_id.values())
        used |= {v for k, v in cfg.to_dict().items() if k.startswith("codec_") and isinstance(v, int)}
        norms = table.detach().float().norm(dim=1)
        rows = [r for r in range(2900, 3000) if r not in used and float(norms[r]) < 0.5]
        mean_norm = float(norms[sorted(cfg.spk_id.values())].mean())
        scale = str(self.options.get("voice_scale") or "raw").lower()
        for path in sorted(folder.glob("*.json")):
            try:
                meta = json.loads(path.read_text("utf-8"))
                vid = str(meta["id"])
                emb = (meta.get("embeddings") or {}).get(tag)
                if not emb or vid in builtin or vid in self.imported or not vid.replace("_", "").isalnum():
                    continue
                vec = np.load(folder / emb["file"], allow_pickle=False).astype(np.float32).reshape(-1)
                if vec.size != table.shape[1] or not np.isfinite(vec).all():
                    raise ValueError("embedding has %d values, the model needs %d" % (vec.size, table.shape[1]))
                if not rows:
                    raise ValueError("no unused rows left")
                if scale == "rows":
                    vec = vec * (mean_norm / float(np.linalg.norm(vec)))
                row = rows.pop(0)
                with torch.no_grad():
                    table[row].copy_(torch.from_numpy(vec).to(table.device, table.dtype))
                cfg.spk_id[vid] = row
                cfg.spk_is_dialect[vid] = False
                label = str(meta.get("label") or vid)
                self.speakers.append((vid, label))
                self.imported[vid] = meta
                self.fx_voice[vid] = str(meta.get("fx") or "default")
            except Exception as err:
                self.log("Imported voice %s skipped: %r" % (path.name, err))
        if self.imported:
            self.log("Imported voices: %s (rows of the codec embedding table, %s scale)" % (
                ", ".join("%s=%d" % (v, cfg.spk_id[v]) for v in self.imported), scale))

    def _int8(self, group, predictor=None):
        """int8 weights for the talker's 28 layers (and the code predictor's 5) instead of bf16 (see int8.py).
        Without the compiled kernel the model stays bf16 (NVIDIA). RPTTS session 39: on a ROCm build without a working
        HIP kernel the int8 weights stay and use PyTorch's dequantize + matmul ("torch" path); the code predictor
        then stays bf16 unless int8_predictor says otherwise (it runs 15 times per frame: dequantizing it each time
        would cost more than its ~70 MB of bf16 saves)."""
        from .int8 import choose, quantize_layers
        from .lean import free_cached
        try:
            ext, path = choose(self.options.get("int8_kernel"), self.log)
        except Exception as err:
            self.log("int8 weights unavailable (%r): the model stays bf16. Build the kernel with "
                     "tts_worker\\kernels\\build_kernels.py" % err)
            return
        predictor = _on(predictor) if predictor is not None else ext is not None
        talker = self.model.model.model.talker
        t = time.perf_counter()
        n = quantize_layers(talker.model.layers, group, ext)
        if predictor:
            n += quantize_layers(talker.code_predictor.model.layers, group, ext)
        free_cached()
        self.int8_path = path
        self.weights = "int8-g%d%s%s" % (group, "" if predictor else "-talker", "" if ext is not None else "-torch")
        self.log("int8 weights: %.0f M weights in %.1f s (%s)" % (n / 1e6, time.perf_counter() - t, self.weights))

    def warm(self):
        """First-use setup: one short generation with a fixed seed, stopped after ~2 s of audio (the CUDA graphs are
        already captured by model.warmup). The unseeded full-length warm-up sometimes ran on to the 1024-step limit:
        33.8 s instead of ~2 s in the user's log (2026-11-30), 30.3 s in a session 5 stress run, which then failed
        with a CUDA device-side assert. Afterwards the random generator gets a fresh seed, so speech stays varied."""
        made = 0
        for piece in self._stream_text("Hello there, this is a quick test.", "", {"seed": 1234}, lambda: False):
            made += np.asarray(piece).size
            if made >= 2 * self.sr:
                break
        self.torch.manual_seed(int.from_bytes(os.urandom(8), "little") & 0x7FFFFFFFFFFFFFFF)

    def voices(self):
        return [["%s/%s" % (lang, s), label, lang] for lang in LANGUAGES for s, label in self.speakers]

    def wake(self, ms=None):
        """Wakes the graphics card with the kernels a message uses. "step" (the original): a real, tiny generation
        (prefill and two steps through the CUDA graphs, no audio decode), ~138 ms of GPU work each. "replay": one
        replay of the predictor, talker and smallest decoder graphs (~35 ms; the graphs' static buffers are
        overwritten before the next message reads them: prefill resets the talker's cache, the predictor resets
        its own every frame). (Plain matrix maths made the next prefill slower.) Measured end to end, 1.7B with the
        character voice (e2e.py, 5 messages, 2026-11-30): step 0.75 s to first audio with the card 31 % busy while
        typing; replay 0.71 s, 11 %; none 0.87 s, 9 %. So replay is the default."""
        mode = self.options.get("wake", "replay") if ms is None or ms >= 0 else "none"
        if mode == "burst":
            return BaseEngine.wake(self, ms)
        if mode == "replay":
            pg = self.model.predictor_graph
            pg.run(pg.input_buf)
            self.model.talker_graph.graph.replay()
            if self.dec_graphs:
                self.dec_graphs.replay_smallest()
            return
        if mode != "step":
            return
        from faster_qwen3_tts.streaming import fast_generate_streaming
        m, talker, config, tie, tam, tth, tpe = self.model._prepare_generation_custom(
            text="Hi.", language="English", speaker=self.speakers[0][0], instruct=None, non_streaming_mode=True)
        for _codes, _timing in fast_generate_streaming(
                talker=talker, talker_input_embeds=tie, attention_mask=tam, trailing_text_hiddens=tth,
                tts_pad_embed=tpe, config=config, predictor_graph=self.model.predictor_graph,
                talker_graph=self.model.talker_graph, max_new_tokens=2, min_new_tokens=2, chunk_size=2):
            break

    def info(self):
        return {"engine": "qwen3", "size": str(self.size), "chunk_size": self.chunk, "instruct": self.instruct_ok,
                "languages": list(LANGUAGES), "lean": self.lean, "weights": self.weights,
                "int8_path": getattr(self, "int8_path", None),
                "decoder_graphs": bool(self.dec_graphs), "imported_voices": sorted(self.imported),
                "auto_language": True}

    def _voice(self, voice):
        lang, _, spk = (voice or "").partition("/")
        if not spk:
            lang, spk = "en", lang
        if lang not in LANGUAGES:
            lang = "en"
        if spk not in {s for s, _ in self.speakers}:
            spk = self.speakers[0][0]
        return LANGUAGES[lang], spk

    def _language(self, opts, language, speaker):
        """The language conditioning of a request: the voice's own unless the request's "language" option says
        otherwise (RTTS Custom, session 8: a message translated into a language the voice isn't set to). A code in
        LANGUAGES picks that language; "auto" gives no language hint (Qwen3-TTS's own automatic mode, the prompt one
        token shorter; for a language it wasn't trained on, such as Polish, the pronunciation is experimental).
        Qwen's dialect speakers (Eric: Sichuan, Dylan: Beijing) would be put into their Chinese dialect by "auto"
        (faster-qwen3-tts does that for "auto" and "chinese"), so they keep the voice's language."""
        want = str((opts or {}).get("language") or "").strip().lower()
        if not want:
            return language
        if want == "auto":
            try:
                dialect = (self.model.model.model.config.talker_config.spk_is_dialect or {}).get(speaker.lower())
            except Exception:
                dialect = None
            return language if dialect else "Auto"
        return LANGUAGES.get(want, language)

    # ---------------------------------------------------------------- vocal sounds (models/vocal-fx)
    def _fx_sound(self, tag):
        tag = FX_ALIASES.get(tag, tag)
        return tag if tag in FX_SOUNDS else None

    def _fx_clip(self, sound, speaker, length=""):
        """One recording of `sound` for this speaker (its matching voice, else the built-in Chatterbox voice's), or
        None. Takes are played in turn. `length` ("short", "long", "fit") picks that version's takes (fx.json key
        "laugh:long"); a sound without that version plays its normal takes (never a loop or a stretched take)."""
        return self.fx.clip(sound, list(dict.fromkeys((self.fx_voice.get(speaker, "default"), "default"))), length)

    def _segments(self, text, speaker, fx=True):
        """[("text", words, style) / ("fx", audio, None)] when the message has a sound this speaker has a recording
        of, or (1.7B) a style tag after the first words, else None (one generation as before). A style tag applies
        from where it is to the next style tag (inline switching: "[angry] You did what? [happy] Just kidding!" is
        two parts with their own instruction; before, both went into one instruction for the whole line)."""
        parts, split, styles = [], False, []
        for kind, value in split_tags(text):
            if kind == "text":
                if parts and parts[-1][0] == "text" and parts[-1][2] == " ".join(styles):
                    parts[-1] = ("text", parts[-1][1] + value, parts[-1][2])
                else:
                    parts.append(("text", value, " ".join(styles)))
                continue
            name, length = tag_parts(value)
            imp = improv_key(value)
            if imp and _on(self.options.get("improv", True)):
                parts.append(("improv", imp, None))    # fresh vocal improvisation (experimental, session 5)
                if imp == "random:long":
                    parts.append(("improv", "random:long+", None))     # a second, different kind (if time is left)
                split = True
                continue
            sound = self._fx_sound(name)
            if sound in NATIVE and length == "native" and _on(self.options.get("native_fx", True)):
                parts.append(("native", sound, None))   # the model makes the sound itself (experimental)
                split = True
                continue
            clip = self._fx_clip(sound, speaker, length) if sound and fx else None
            if clip is not None:
                parts.append(("fx", clip, None))
                split = True
            elif self.instruct_ok and name in TAG_STYLE and not sound:
                if any(k == "text" and any(c.isalnum() for c in v) for k, v, _s in parts):
                    split = True                     # a new style after some words: a new part from here
                    styles = []
                if TAG_STYLE[name] not in styles:
                    styles.append(TAG_STYLE[name])
        return parts if split else None

    def stream(self, text, voice, opts, cancelled):
        """Speech pieces of one message. A message with sounds Qwen can't make ([laugh], [sigh], [cough] ...) is
        spoken in parts, with the sound's recording between them (models/vocal-fx); otherwise one generation."""
        _language, speaker = self._voice(voice)
        segments = self._segments(text, speaker, self.fx_on and _on(opts.get("vocal_fx", True)))
        if segments is None:
            yield from self._stream_text(text, voice, opts, cancelled)
            return
        fixed = (opts.get("instruct") or "").strip()      # an instruction given in the options holds for all
        level, after_speech, stats, total = None, False, [], 0
        chain = {"kind": None, "made_s": 0.0}             # [random:long]'s first part (the second avoids its kind)
        try:
            for kind, value, style in segments:
                if cancelled():
                    return
                if kind == "fx":                        # (long takes, a laughing fit up to 8 s, go out in pieces)
                    for piece in fx_pieces(value, level, after_speech, cancelled, self.sr):
                        total += piece.size
                        yield piece
                    after_speech = False
                    continue
                part_voice = voice
                if kind == "native":                    # the sound made by the model: its own text and instruction
                    words, instruction = NATIVE[value]
                    part_opts = dict(opts, instruct=instruction)
                    part_opts.pop("language", None)     # (a sound, not words: the voice's own language)
                    cap_s = NATIVE_MAX_S
                elif kind == "improv":                  # improvisation: its own text, instruction, language, sampling
                    if value == "random:long+":
                        left = IMPROV_S["random:long"] - chain["made_s"]
                        if left < IMPROV_CHAIN_MIN_S:
                            continue
                        words, part_voice, part_opts, _cap = self._improv_part("random", voice, opts, len(stats),
                                                                               avoid=chain["kind"])
                        cap_s = left
                    else:
                        words, part_voice, part_opts, cap_s = self._improv_part(value, voice, opts, len(stats))
                        if value == "random:long":
                            cap_s = IMPROV_S["random"]          # the first of the two parts (the second gets the rest)
                else:
                    words = apply_tags(value)
                    if not any(c.isalnum() for c in words):
                        continue
                    part_opts = dict(opts, instruct=fixed or style or "")
                    cap_s = segment_budget(words)
                cap, made = int(self.sr * cap_s), 0
                for piece in self._stream_text(words, part_voice, part_opts, cancelled):
                    piece = np.asarray(piece, dtype=np.float32).reshape(-1)
                    if made + piece.size > cap:                   # this part ran away: end it here, go on
                        piece = piece[:max(0, cap - made)].copy()
                        k = min(piece.size, self.sr // 50)
                        if k:
                            piece[piece.size - k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
                        self.log("Stopped a part at its length limit (%.1f s): %r" % (cap / float(self.sr), words[:40]))
                    made += piece.size
                    level = speech_level(level, piece)
                    after_speech = True
                    yield piece
                    if made >= cap:
                        break
                total += made
                if kind == "improv" and value == "random:long":
                    chain.update(kind=self.last_improv, made_s=made / float(self.sr))
                stats.append(self.stats if kind != "improv" else
                             dict(self.stats, improv=self.last_improv, cap_s=cap_s, capped=made >= cap))
        finally:
            # (in finally: a message stopped early reports its finished parts, not the previous message's)
            tone = tone_text(opts) if self.instruct_ok else None
            self.stats = {"parts": len(segments), "audio_s": total / float(self.sr),
                          "instruct": " | ".join(fixed or s or tone or "-" for k, _v, s in segments
                                                 if k == "text"),
                          "part_stats": stats}

    def _improv_part(self, key, voice, opts, n, avoid=None):
        """(text, voice, options, seconds allowed) for one improvisation part ([random], [jsing] ...): a kind (picked
        at random for [random], never `avoid`), one of its texts at random, its language for this part only,
        livelier sampling. A new random draw every time; with a seed in the options (tests) it is repeatable."""
        import random
        rng = random.Random(int(opts["seed"]) * 31 + n) if opts.get("seed") is not None else random.SystemRandom()
        kind = rng.choice([k for k in IMPROV_RANDOM if k != avoid]) if key.startswith("random") else key
        lang_code, texts, instruction = IMPROV[kind]
        lang, speaker = self._voice(voice)
        code = lang_code or next((c for c, name in LANGUAGES.items() if name == lang), "en")
        part_opts = dict(opts, instruct=instruction or "", **{k: v for k, v in IMPROV_SAMPLING.items()
                                                              if k not in opts})
        part_opts.pop("tone", None)                 # (an improvisation keeps its own delivery, tone or not)
        part_opts.pop("language", None)             # (... and its own language: [jsing] stays Japanese)
        if opts.get("seed") is not None:
            part_opts["seed"] = int(opts["seed"]) * 31 + 7 * n + 1
        self.last_improv = kind
        return rng.choice(texts), "%s/%s" % (code, speaker), part_opts, IMPROV_S[key]

    def _stream_text(self, text, voice, opts, cancelled):
        clock = Timer()
        language, speaker = self._voice(voice)
        language = self._language(opts, language, speaker)
        instruct = (opts.get("instruct") or "").strip() or None
        if instruct is None and self.instruct_ok:
            styles = [TAG_STYLE[t] for t in tags_in(text) if t in TAG_STYLE]
            instruct = " ".join(dict.fromkeys(styles)) or None
        if instruct is None and self.instruct_ok:     # the speaking tone, where no option or tag set a style
            instruct = tone_text(opts)
        text = apply_tags(text)                       # no sound tags in Qwen3-TTS: they would be read out
        if not any(c.isalnum() for c in text):
            raise ValueError("nothing speakable")
        first = None
        first_timing = None
        samples = n = 0
        steps = 0
        steps_ms = 0.0
        t_prep = clock()
        if opts.get("seed") is not None:            # repeatable takes (tests, A/B listening sets)
            self.torch.manual_seed(int(opts["seed"]))
        stage = self.clock
        stage.update(prep_s=0.0, dec_s=0.0, decs=0, dec_first_s=None)
        gen = self.model.generate_custom_voice_streaming(
            text=text, speaker=speaker, language=language, instruct=instruct if self.instruct_ok else None,
            chunk_size=self.chunk, temperature=float(opts.get("temperature", 0.9)),
            top_k=int(opts.get("top_k", 50)), repetition_penalty=float(opts.get("repetition_penalty", 1.05)))
        try:
            for audio, sr, timing in gen:
                if cancelled():
                    break
                audio = np.asarray(audio, dtype=np.float32).reshape(-1)
                if sr != 24000:
                    raise RuntimeError("Qwen3-TTS made %d Hz audio, expected 24000" % sr)
                if first is None:
                    first = clock()
                    if isinstance(timing, dict):          # where the first piece's time went
                        # prep: tokenizing / embedding the text and building the prompt; prefill: the talker over
                        # the prompt (to the first speech token); decode_ms: the first chunk's steps (code predictor
                        # + talker graphs); speech_ms: codes -> audio for that chunk
                        first_timing = {"prep_ms": round(1000 * stage["prep_s"], 1),
                                        "prefill_ms": round(timing.get("prefill_ms", 0), 1),
                                        "decode_ms": round(timing.get("decode_ms", 0), 1),
                                        "speech_ms": round(1000 * (stage["dec_first_s"] or 0), 1),
                                        "before_ms": round(1000 * t_prep, 1)}
                samples += audio.size
                n += 1
                if isinstance(timing, dict):
                    steps = timing.get("total_steps_so_far", steps)
                    steps_ms += float(timing.get("decode_ms", 0) or 0)
                yield audio
        finally:
            gen.close()
            # (here, so a message the worker stops early, at the length limit or cancelled, reports its own numbers
            # rather than the previous message's)
            total = clock()
            self.stats = {"first_s": first, "total_s": total, "audio_s": samples / 24000.0, "pieces": n,
                          "steps": steps, "instruct": instruct, "language": language,
                          "rtf": (samples / 24000.0) / total if total else None,
                          "first_timing": first_timing, "steps_ms": round(steps_ms, 1),
                          "ms_per_step": round(steps_ms / steps, 2) if steps else None,
                          "speech_ms": round(1000 * stage["dec_s"], 1), "decodes": stage["decs"],
                          "prep_ms": round(1000 * stage["prep_s"], 1), "weights": self.weights}
