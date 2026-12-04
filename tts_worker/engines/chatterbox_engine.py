"""Chatterbox (Resemble AI, MIT): Standard (0.5B, Llama backbone), Turbo (350M) and Nano (110M), with streaming.

Resemble's code makes a whole message at once. Here it streams, the way its decoder's origin (CosyVoice 2) streams:

    T3 (speech tokens, 25 per second of audio) --tokens one at a time--> S3Gen flow (tokens -> mel, 50 frames/s)
    --new mel frames--> HiFT vocoder (-> 24 kHz audio)

* T3's sampling loop is Resemble's own (same logits processors, same order), turned into a generator.
* Every `hop` tokens, the flow model runs on all tokens so far (plus the voice prompt) with the last 3 tokens held
  back (its look-ahead), and only the mel frames that are new are kept. The flow's starting noise is one fixed buffer
  per message, so frames computed twice come out the same.
* The vocoder gets the new frames plus the last 8 of the previous chunk; its sine source carries on from the cached
  one and the overlap is cross-faded (CosyVoice 2's mel / source / speech cache), so the joins can't be heard.
* Every piece is watermarked with Resemble's PerTh watermark, like the whole-message audio of the original code.

Model folder layout (RTTS's downloader): Turbo / Nano: <model_dir>/t3_turbo_v1.safetensors (or t3_nano_v1) and,
in the "common_dir" option, ve.safetensors, s3gen_meanflow.safetensors, conds.pt and the GPT-2 tokenizer files.
Standard: <model_dir>/t3_cfg.safetensors, s3gen.safetensors, tokenizer.json, conds.pt (+ ve from common_dir).
"""

import json
import time
from pathlib import Path

import numpy as np

from .base import (FX_LENGTHS, BaseEngine, Timer, VocalFx, apply_tags, fx_pieces, speech_level, split_tags,
                   tag_parts, tags_in)

# Turbo / Nano's own tags (from its tokenizer's added tokens)
TURBO_TAGS = {"advertisement", "angry", "chuckle", "clear throat", "cough", "crying", "dramatic", "fear", "gasp",
              "groan", "happy", "laugh", "narration", "sarcastic", "shush", "sigh", "sniff", "surprised",
              "whispering"}
TAG_ALIASES = {"whisper": "whispering", "cry": "crying", "sniffle": "sniff", "clearthroat": "clear throat",
               "giggle": "chuckle", "laughing": "laugh", "scared": "fear", "surprise": "surprised", "sad": "crying"}
TURBO_SOUNDS = {"laugh", "chuckle", "sigh", "gasp", "cough", "groan", "sniff", "shush", "clear throat"}
# A sound with a length ([laugh:short], [laugh:long], [laugh:uncontrolled] = [laugh:fit], [cough:fit] ...) is played
# from recorded takes of that length in the voice (models/vocal-fx, tts_worker/make_vocal_fx.py --lengths), with the
# speech either side made as its own part. Measured (benchmarks/checks/vocal_lengths.py, 2026-12-01): a repeated tag
# makes Turbo carry a laugh on for at most ~2.6 s alone (8 tags) and barely longer inside a sentence (+0.95 s for one
# [laugh], +1.36 s for five), so a laughing fit can't be asked of the model. Without takes of that length (or with
# :native) the plain tag is used.
SPEECH_VOCAB = 6561                     # tokens >= this are start / stop / special
MEL_CACHE = 8                           # vocoder overlap, mel frames (CosyVoice 2)
HOP_SAMPLES = 480                       # 24 kHz samples per mel frame
LOOKAHEAD = 3                           # tokens the flow model looks ahead (its pre-lookahead layer)
SEED = 20261129


def _on(value):
    return str(value).lower() not in ("0", "false", "no", "off", "none")


def graph_safe_masks():
    """CosyVoice's add_optional_chunk_mask (which S3Gen's decoder calls) ends with a sanity check that reads a value
    back from the graphics card, which a CUDA graph can't contain. For the decoder's call (no chunking) it returns
    the mask unchanged, and the check can't fire (a message is never all padding): the same without the check."""
    import chatterbox.models.s3gen.decoder as dec
    orig = dec.add_optional_chunk_mask
    if getattr(orig, "rtts_graph_safe", False):
        return

    def masks_only(xs, masks, use_dynamic_chunk, use_dynamic_left_chunk, decoding_chunk_size, static_chunk_size,
                   num_decoding_left_chunks, enable_full_context=True):
        if use_dynamic_chunk or static_chunk_size > 0:
            return orig(xs, masks, use_dynamic_chunk, use_dynamic_left_chunk, decoding_chunk_size, static_chunk_size,
                        num_decoding_left_chunks, enable_full_context)
        return masks

    masks_only.rtts_graph_safe = True
    dec.add_optional_chunk_mask = masks_only


class EstimatorGraphs:
    """S3Gen's flow estimator (the U-Net the CFM solver calls 2 or 10 times per chunk) in fp16 as CUDA graphs.

    Measured on an RTX 4060 Ti at 700 frames: 39 ms per call eager (fp32 or fp16: launch-bound), 28 ms as an fp32
    graph, 9.7 ms as an fp16 graph; fp16 moves the output by 0.26% of its range (CosyVoice 2 runs this decoder in
    fp16 under TensorRT). The length changes every chunk, so inputs are padded to buckets of `bucket` frames with the
    padding masked out: frames inside the message don't depend on what is in the padding (checked: identical), only
    rounding differs, as between any two lengths. The buckets a message can reach are captured at load (see
    Engine.__init__): a capture during a message synchronizes the card, runs Python's garbage collector and empties
    PyTorch's cache (about 70 ms mid-stream). They share one memory pool.

    Captures run in inference mode. With autograd on (as before 2026-11-30) a capture kept every intermediate of the
    pass for a backward that never comes: measured at T=768, 494 MB per graph (Turbo / Nano) and 1030 MB (standard,
    batch 2) instead of ~26 MB, with bit-identical output (benchmarks/checks/estimator_graph_mode.py)."""

    def __init__(self, est, batch, bucket=128, log=None):
        self.est = est
        self.B = batch
        self.bucket = bucket
        self.log = log or (lambda *a: None)
        self.graphs = {}
        self.pool = None
        self.failed = False
        self.stream = None          # one capture stream for every bucket (PyTorch gives each stream its own cuBLAS
                                    # workspace, ~8 MB, which a graph keeps)

    def _capture(self, T):
        import torch
        dt, d = self.est.dtype, next(self.est.parameters()).device
        try:
            with torch.inference_mode():
                ins = {"x": torch.zeros(self.B, 80, T, device=d, dtype=dt),
                       "mask": torch.zeros(self.B, 1, T, device=d, dtype=dt),
                       "mu": torch.zeros(self.B, 80, T, device=d, dtype=dt),
                       "t": torch.zeros(self.B, device=d, dtype=dt),
                       "spks": torch.zeros(self.B, 80, device=d, dtype=dt),
                       "cond": torch.zeros(self.B, 80, T, device=d, dtype=dt)}
                if getattr(self.est, "meanflow", False):
                    ins["r"] = torch.ones(self.B, device=d, dtype=dt)
                ins["mask"][:, :, : T // 2] = 1
                if self.stream is None:
                    self.stream = torch.cuda.Stream()
                s = self.stream
                s.wait_stream(torch.cuda.current_stream())
                with torch.cuda.stream(s):
                    for _ in range(2):
                        self.est.forward(**ins)
                torch.cuda.current_stream().wait_stream(s)
                g = torch.cuda.CUDAGraph()
                with torch.cuda.graph(g, pool=self.pool, stream=s):
                    out = self.est.forward(**ins)
            if self.pool is None:
                self.pool = g.pool()
        except Exception as e:
            self.log("Flow CUDA graphs not used (%s); running the decoder the normal way" % e)
            self.failed = True
            return None
        self.graphs[T] = (g, ins, out)
        return self.graphs[T]

    def prepare(self, lengths):
        for T in lengths:
            Tb = -(-int(T) // self.bucket) * self.bucket
            if Tb not in self.graphs and not self.failed:
                self._capture(Tb)

    def __call__(self, x, mask, mu, t, spks, cond, r=None):
        T = x.shape[2]
        Tb = -(-T // self.bucket) * self.bucket
        entry = None if self.failed else (self.graphs.get(Tb) or self._capture(Tb))
        if entry is None:
            return self.est.forward(x=x, mask=mask, mu=mu, t=t, spks=spks, cond=cond, r=r)
        g, ins, out = entry
        for k, v in (("x", x), ("mask", mask), ("mu", mu), ("cond", cond)):
            ins[k][:, :, :T].copy_(v)
            ins[k][:, :, T:].zero_()
        ins["t"].copy_(t.expand(self.B) if t.numel() == 1 else t)
        ins["spks"].copy_(spks)
        if "r" in ins and r is not None:
            ins["r"].copy_(r.expand(self.B) if r.numel() == 1 else r)
        g.replay()
        return out[:, :, :T].clone()


class Engine(BaseEngine):
    def __init__(self, model_dir, variant, device, options, log):
        super().__init__(model_dir, variant or "turbo", device, options, log)
        import torch
        self.torch = torch
        self.kind = self.variant if self.variant in ("standard", "turbo", "nano") else "turbo"
        self.turbo = self.kind != "standard"
        common = Path(self.options.get("common_dir") or model_dir)
        here = Path(model_dir)
        self._load(here, common)
        self.lean = {}
        if self.device == "cuda" and str(self.options.get("lean", True)).lower() not in ("0", "false", "no", "off"):
            self._lean()
        # chunk sizes in tokens (40 ms of speech each): the first chunk small so speech starts soon, the next ones
        # bigger (fewer decoder passes). The standard model makes tokens slower, so its first two are a bit bigger:
        # measured, its second chunk otherwise came 0.05 s late.
        first, second, later = (12, 16, 24) if self.kind == "standard" else (10, 20, 24)
        self.first_hop = int(self.options.get("first_hop") or first)
        self.second_hop = int(self.options.get("second_hop") or second)
        self.hop = int(self.options.get("hop") or later)
        self.watermark = self.options.get("watermark", True)
        self.noise = None
        self.t3_graph = None
        self.t3_dtype = None
        # fp16 T3 on the graphics card: measured against fp32, logits within 0.01 (on a scale of about 13), the
        # same top token 60 of 60 steps and the same top 5; each token takes half as long (bf16 was less exact)
        half = str(self.options.get("t3_dtype", "fp16" if self.device == "cuda" else "")).lower()  # "none": fp32
        # more voices (Turbo / Nano): models\chatterbox-voices\<id>.pt, made from a reference recording by
        # tts_worker\make_voice.py. Their prompt embedding is made from this fp32 copy of the speech table, exactly as
        # the built-in voice's (below), even after the table itself goes to half precision
        self.voice_dir = Path(self.options.get("voices_dir") or (Path(model_dir).parent / "chatterbox-voices"))
        self.voice_id = "default"
        # recorded vocal sounds of other lengths ([laugh:uncontrolled] ...), per voice folder (built-in: "default")
        self.fx = VocalFx(self.options.get("vocal_fx_dir") or (Path(model_dir).parent / "vocal-fx"))
        self.speech_emb_fp32 = self.t3.speech_emb.weight.detach().float().cpu() if self.turbo else None
        if self.device == "cuda" and half in ("bf16", "fp16"):
            # T3's transformer, speech embedding and head in half precision: each token reads half the bytes. The
            # voice's prompt embedding is made first, in fp32 (the conditioning encoder stays fp32)
            with torch.inference_mode():
                self.t3.prepare_conditioning(self.tts.conds.t3)
            self.t3_dtype = torch.bfloat16 if half == "bf16" else torch.float16
            for mod in (self.t3.tfmr, self.t3.speech_emb, self.t3.speech_head):
                mod.to(self.t3_dtype)
        if self.device == "cuda" and self.options.get("t3_graph", True):
            from .t3_graph import GPT2StepGraph, LlamaCFGStepGraph
            if self.turbo:
                self.t3_graph = GPT2StepGraph(self.t3, max_len=int(self.options.get("t3_max_len", 1280)), log=log)
            else:
                self.t3_graph = LlamaCFGStepGraph(self.t3, max_len=int(self.options.get("t3_max_len", 1536)),
                                                  log=log)
        self.est_graphs = None
        if self.device == "cuda" and self.options.get("flow_graphs", True):
            graph_safe_masks()
            est = self.s3gen.flow.decoder.estimator
            est.half()
            self.est_graphs = EstimatorGraphs(est, 1 if self.meanflow else 2, log=log)
            prompt = int(self.tts.conds.gen["prompt_feat"].shape[1])
            # every bucket up to `flow_graph_tokens` speech tokens (750 = 30 s; a 200-character chat message is
            # ~14 s), so no capture happens while a message plays; longer ones are captured when needed
            t = time.perf_counter()
            first = prompt + 2 * (self.first_hop + LOOKAHEAD)
            last = prompt + 2 * (int(self.options.get("flow_graph_tokens", 750)) + LOOKAHEAD)
            step = self.est_graphs.bucket
            self.est_graphs.prepare(list(range(first, last + step, step)))
            log("Flow graphs: %d length buckets (%d-%d frames) in %.2f s" % (
                len(self.est_graphs.graphs), min(self.est_graphs.graphs or [0]), max(self.est_graphs.graphs or [0]),
                time.perf_counter() - t))

    # ---------------------------------------------------------------- loading
    def _lean(self):
        """Video memory that speaking with the built-in voice doesn't need (see lean.py). S3Gen's speech tokenizer
        (472 MB, fp32) and CAMPPlus speaker encoder (26 MB) only turn a reference recording into a voice, and the
        built-in voice's is already made (conds.pt); T3's text head only serves training. T3's text-token table
        (Turbo 196 MB, Nano 147 MB, fp32) is only looked up when a message starts, so it stays in RAM."""
        from .lean import RamEmbedding, Removed, free_cached, module_mb
        s3, t3 = self.s3gen, self.t3
        self.lean["s3_tokenizer_mb"] = round(module_mb(s3.tokenizer), 1)
        s3.tokenizer = Removed("S3Gen's speech tokenizer", device=self.device)   # S3Gen.device reads it
        self.lean["speaker_encoder_mb"] = round(module_mb(s3.speaker_encoder), 1)
        s3.speaker_encoder = Removed("S3Gen's speaker encoder (CAMPPlus)")
        self.lean["t3_text_head_mb"] = round(module_mb(t3.text_head), 1)
        t3.text_head = Removed("T3's text head (training only)")
        self.lean["t3_text_emb_mb"] = round(module_mb(t3.text_emb), 1)
        t3.text_emb = RamEmbedding(t3.text_emb, self.device)
        free_cached()
        self.log("Lean loading: %s MB off the graphics card" % self.lean)

    def _load(self, here, common):
        torch = self.torch
        from safetensors.torch import load_file
        from chatterbox.models.s3gen import S3Gen
        from chatterbox.models.t3 import T3
        from chatterbox.models.t3.modules.t3_config import T3Config
        from chatterbox.models.voice_encoder import VoiceEncoder
        dev = self.device
        map_location = torch.device("cpu") if dev == "cpu" else None
        ve = VoiceEncoder()
        ve.load_state_dict(load_file(common / "ve.safetensors"))
        ve.to(dev).eval()
        if self.turbo:
            from transformers import AutoTokenizer
            from chatterbox.tts_turbo import ChatterboxTurboTTS, Conditionals
            hp = T3Config(text_tokens_dict_size=50276)
            hp.llama_config_name = "GPT2_small" if self.kind == "nano" else "GPT2_medium"
            hp.speech_tokens_dict_size = 6563
            hp.input_pos_emb = None
            hp.speech_cond_prompt_len = 375
            hp.use_perceiver_resampler = False
            hp.emotion_adv = False
            t3 = T3(hp)
            state = load_file(here / ("t3_nano_v1.safetensors" if self.kind == "nano" else "t3_turbo_v1.safetensors"))
            if "model" in state.keys():
                state = state["model"][0]
            t3.load_state_dict(state)
            del t3.tfmr.wte
            t3.to(dev).eval()
            s3gen = S3Gen(meanflow=True)
            s3gen.load_state_dict(load_file(common / "s3gen_meanflow.safetensors"), strict=True)
            s3gen.to(dev).eval()
            tokenizer = AutoTokenizer.from_pretrained(str(common), local_files_only=True)
            if tokenizer.pad_token is None:
                tokenizer.pad_token = tokenizer.eos_token
            conds = Conditionals.load(common / "conds.pt", map_location=map_location).to(dev)
            self.tts = ChatterboxTurboTTS(t3, s3gen, ve, tokenizer, dev, conds=conds,
                                          model_label="Nano" if self.kind == "nano" else "Turbo")
            self.n_cfm = 2
        else:
            from chatterbox.models.tokenizers import EnTokenizer
            from chatterbox.tts import ChatterboxTTS, Conditionals
            t3 = T3()
            state = load_file(here / "t3_cfg.safetensors")
            if "model" in state.keys():
                state = state["model"][0]
            t3.load_state_dict(state)
            t3.to(dev).eval()
            fast = bool(self.options.get("meanflow_decoder")) and (common / "s3gen_meanflow.safetensors").is_file()
            s3gen = S3Gen(meanflow=fast)
            s3gen.load_state_dict(load_file(common / "s3gen_meanflow.safetensors") if fast else
                                  load_file(here / "s3gen.safetensors"), strict=fast)
            s3gen.to(dev).eval()
            tokenizer = EnTokenizer(str(here / "tokenizer.json"))
            conds = Conditionals.load(here / "conds.pt", map_location=map_location).to(dev)
            self.tts = ChatterboxTTS(t3, s3gen, ve, tokenizer, dev, conds=conds)
            self.n_cfm = 2 if fast else 10
            from chatterbox.models.t3.inference.t3_hf_backend import T3HuggingfaceBackend
            self.backend = T3HuggingfaceBackend(config=t3.cfg, llama=t3.tfmr, speech_enc=t3.speech_emb,
                                                speech_head=t3.speech_head)
        self.t3, self.s3gen = t3, s3gen
        self.meanflow = bool(s3gen.meanflow)

    def voices(self):
        out = [["default", "Default voice (female)", "en"]]
        for vid, label in self._voice_files():
            out.append([vid, label, "en"])
        return out

    def _voice_files(self):
        """[(voice id, label)] of models\\chatterbox-voices\\*.pt (Turbo / Nano only), label from <id>.json."""
        if not self.turbo or not self.voice_dir.is_dir():
            return []
        found = []
        for p in sorted(self.voice_dir.glob("*.pt")):
            label = p.stem.replace("-", " ").replace("_", " ").title()
            try:
                meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
                label = str(meta.get("label") or label)
            except (OSError, ValueError):
                pass
            found.append((p.stem, label))
        return found

    def _use_voice(self, voice):
        """Make `voice` the conditioning for the next message (Turbo / Nano). Unknown -> the built-in voice."""
        voice = voice or "default"
        if voice == self.voice_id or not self.turbo:
            return
        import torch.nn.functional as F
        from chatterbox.tts_turbo import Conditionals
        path = self.voice_dir / ("%s.pt" % voice)
        if voice == "default" or not path.is_file():
            path, voice = Path(self.options.get("common_dir") or self.model_dir) / "conds.pt", "default"
        conds = Conditionals.load(path, map_location="cpu")
        shape = tuple(conds.gen["prompt_feat"].shape)
        if shape != tuple(self.tts.conds.gen["prompt_feat"].shape):
            # the decoder's CUDA graphs are sized for the built-in voice's 10 s prompt; make_voice.py makes the same
            self.log("Voice %s has a prompt of %s frames (expected %s): longer messages may pause once" % (
                voice, shape, tuple(self.tts.conds.gen["prompt_feat"].shape)))
        t3c = conds.t3
        if t3c.cond_prompt_speech_tokens is not None:
            t3c.cond_prompt_speech_emb = F.embedding(t3c.cond_prompt_speech_tokens.long(), self.speech_emb_fp32)
        self.tts.conds = conds.to(self.device)
        self.voice_id = voice
        self.log("Voice: %s" % voice)

    def wake(self, ms=None):
        """Wake the graphics card with the work a message starts with: one T3 step and one decoder pass (their CUDA
        graphs; the cache they write into is cleared when the next message starts)."""
        if self.device != "cuda" or (ms is not None and ms < 0):
            return
        if self.t3_graph is None and self.est_graphs is None:
            return BaseEngine.wake(self, ms)
        torch = self.torch
        with torch.inference_mode():
            if self.t3_graph is not None:
                self.t3_graph.wake()
            if self.est_graphs is not None and self.est_graphs.graphs:
                g, _ins, _out = next(iter(self.est_graphs.graphs.values()))
                g.replay()
            torch.cuda.synchronize()

    def info(self):
        return {"engine": "chatterbox", "variant": self.kind, "meanflow": self.meanflow, "cfm_steps": self.n_cfm,
                "tags": sorted(TURBO_TAGS) if self.turbo else [], "lean": self.lean}

    # ---------------------------------------------------------------- text -> tokens
    def _text_tokens(self, text):
        torch = self.torch
        import torch.nn.functional as F
        if self.turbo:
            from chatterbox.tts_turbo import punc_norm
            text = punc_norm(text)
            ids = self.tts.tokenizer(text, return_tensors="pt", padding=True, truncation=True).input_ids
            return ids.to(self.device)
        from chatterbox.tts import punc_norm
        text = punc_norm(text)
        tt = self.tts.tokenizer.text_to_tokens(text).to(self.device)
        tt = torch.cat([tt, tt], dim=0)                              # two rows for classifier-free guidance
        tt = F.pad(tt, (1, 0), value=self.t3.hp.start_text_token)
        return F.pad(tt, (0, 1), value=self.t3.hp.stop_text_token)

    def _turbo_tokens(self, text_tokens, opts, cancelled):
        """ChatterboxTurboTTS / T3.inference_turbo's sampling loop as a generator of speech tokens (ints)."""
        torch = self.torch
        import torch.nn.functional as F
        from transformers.generation.logits_process import (LogitsProcessorList, RepetitionPenaltyLogitsProcessor,
                                                            TemperatureLogitsWarper, TopKLogitsWarper,
                                                            TopPLogitsWarper)
        t3 = self.t3
        temperature = float(opts.get("temperature", 0.8))
        top_k, top_p = int(opts.get("top_k", 1000)), float(opts.get("top_p", 0.95))
        rep = float(opts.get("repetition_penalty", 1.2))
        procs = LogitsProcessorList()
        if temperature > 0 and temperature != 1.0:
            procs.append(TemperatureLogitsWarper(temperature))
        if top_k > 0:
            procs.append(TopKLogitsWarper(top_k))
        if top_p < 1.0:
            procs.append(TopPLogitsWarper(top_p))
        if rep != 1.0:
            procs.append(RepetitionPenaltyLogitsProcessor(rep))
        stop = t3.hp.stop_speech_token
        start = t3.hp.start_speech_token * torch.ones_like(text_tokens[:, :1])
        embeds, _ = t3.prepare_input_embeds(t3_cond=self.tts.conds.t3, text_tokens=text_tokens,
                                            speech_tokens=start, cfg_weight=0.0)
        if self.t3_dtype is not None:
            embeds = embeds.to(self.t3_dtype)
        out = t3.tfmr(inputs_embeds=embeds, use_cache=True)
        past = out.past_key_values
        logits = t3.speech_head(out[0][:, -1:]).float()
        tok = torch.multinomial(F.softmax(procs(start, logits[:, -1, :]), dim=-1), num_samples=1)
        g = self.t3_graph
        if g is not None and (temperature, top_k, top_p, rep) == (g.temperature, g.top_k, g.top_p, g.penalty):
            # the rest through the CUDA graph (same model and sampling, one launch per token)
            g.start(past, tok)
            t = int(tok)
            for _ in range(min(int(opts.get("max_tokens", 1000)), g.room())):
                if t == stop:
                    return
                yield t
                if cancelled():
                    return
                t = int(g.step())
            return
        generated = [tok]
        for _ in range(int(opts.get("max_tokens", 1000))):
            t = int(tok)
            if t == stop:
                return
            yield t
            if cancelled():
                return
            out = t3.tfmr(inputs_embeds=t3.speech_emb(tok), past_key_values=past, use_cache=True)
            past = out.past_key_values
            logits = t3.speech_head(out[0]).float()
            processed = procs(torch.cat(generated, dim=1), logits[:, -1, :])
            if torch.all(processed == -float("inf")):
                return
            tok = torch.multinomial(F.softmax(processed, dim=-1), num_samples=1)
            generated.append(tok)

    def _standard_tokens(self, text_tokens, opts, cancelled):
        """ChatterboxTTS / T3.inference's sampling loop (classifier-free guidance) as a generator."""
        torch = self.torch
        from transformers.generation.logits_process import (MinPLogitsWarper, RepetitionPenaltyLogitsProcessor,
                                                            TopPLogitsWarper)
        t3 = self.t3
        cfg_weight = float(opts.get("cfg_weight", 0.5))
        temperature = float(opts.get("temperature", 0.8))
        exaggeration = float(opts.get("exaggeration", 0.5))
        cond = self.tts.conds.t3
        if float(cond.emotion_adv[0, 0, 0]) != exaggeration:
            from chatterbox.models.t3.modules.cond_enc import T3Cond
            cond = T3Cond(speaker_emb=cond.speaker_emb, cond_prompt_speech_tokens=cond.cond_prompt_speech_tokens,
                          cond_prompt_speech_emb=cond.cond_prompt_speech_emb,     # (made once, in fp32)
                          emotion_adv=exaggeration * torch.ones(1, 1, 1)).to(device=self.device)
            self.tts.conds.t3 = cond
        embeds, _ = t3.prepare_input_embeds(t3_cond=cond, text_tokens=text_tokens,
                                            speech_tokens=t3.hp.start_speech_token * torch.ones_like(
                                                text_tokens[:, :1]), cfg_weight=cfg_weight)
        bos = torch.tensor([[t3.hp.start_speech_token]], dtype=torch.long, device=self.device)
        bos_embed = t3.speech_emb(bos) + t3.speech_pos_emb.get_fixed_embedding(0)
        inputs = torch.cat([embeds, torch.cat([bos_embed, bos_embed])], dim=1)
        generated = bos.clone()
        top_p = TopPLogitsWarper(top_p=float(opts.get("top_p", 1.0)))
        min_p = MinPLogitsWarper(min_p=float(opts.get("min_p", 0.05)))
        rep = RepetitionPenaltyLogitsProcessor(penalty=float(opts.get("repetition_penalty", 1.2)))
        if self.t3_dtype is not None:
            inputs = inputs.to(self.t3_dtype)
        out = self.backend(inputs_embeds=inputs, past_key_values=None, use_cache=True, output_attentions=False,
                           output_hidden_states=True, return_dict=True)
        past = out.past_key_values
        cfg = torch.as_tensor(cfg_weight, device=self.device)
        g = self.t3_graph
        if g is not None and cfg_weight > 0 and (temperature, float(opts.get("min_p", 0.05)),
                                                 float(opts.get("top_p", 1.0)),
                                                 float(opts.get("repetition_penalty", 1.2))) ==                 (g.temperature, g.min_p, g.top_p, g.penalty):
            g.set_cfg(cfg_weight)
            # the first token from the prompt pass as before, the rest through the CUDA graph
            step = out.logits[:, -1, :].float()
            logits = step[0:1] + cfg.to(step.dtype) * (step[0:1] - step[1:2])
            ids = generated[:1, ...]
            logits = rep(ids, logits)
            if temperature != 1.0:
                logits = logits / temperature
            logits = top_p(ids, min_p(ids, logits))
            tok = torch.multinomial(torch.softmax(logits, dim=-1), num_samples=1)
            g.start(past, tok, bos)
            t = int(tok)
            for _ in range(min(int(opts.get("max_tokens", 1000)), g.room())):
                if t == t3.hp.stop_speech_token:
                    return
                yield t
                if cancelled():
                    return
                t = int(g.step())
            return
        for i in range(int(opts.get("max_tokens", 1000))):
            step = out.logits[:, -1, :].float()
            logits = step[0:1] + cfg.to(step.dtype) * (step[0:1] - step[1:2])
            ids = generated[:1, ...]
            logits = rep(ids, logits)
            if temperature != 1.0:
                logits = logits / temperature
            logits = top_p(ids, min_p(ids, logits))
            tok = torch.multinomial(torch.softmax(logits, dim=-1), num_samples=1)
            generated = torch.cat([generated, tok], dim=1)
            t = int(tok)
            if t == t3.hp.stop_speech_token:
                return
            yield t
            if cancelled():
                return
            emb = t3.speech_emb(tok) + t3.speech_pos_emb.get_fixed_embedding(i + 1)
            if self.t3_dtype is not None:
                emb = emb.to(self.t3_dtype)
            out = self.backend(inputs_embeds=torch.cat([emb, emb]), past_key_values=past, output_attentions=False,
                               output_hidden_states=True, return_dict=True)
            past = out.past_key_values

    # ---------------------------------------------------------------- tokens -> mel -> audio
    def _flow(self, tokens, finalize):
        """S3Gen's flow (CausalMaskedDiffWithXvec.inference + its CFM solver) on all tokens so far, with the fixed
        noise buffer. Returns the mel frames of the generated part: (1, 80, frames)."""
        torch = self.torch
        import torch.nn.functional as F
        from chatterbox.models.s3gen.utils.mask import make_pad_mask
        flow = self.s3gen.flow
        ref = self.tts.conds.gen
        dev, dtype = self.device, self.s3gen.dtype
        prompt_token = torch.atleast_2d(ref["prompt_token"]).to(dev)
        prompt_feat = ref["prompt_feat"].to(dev, dtype)
        token = torch.cat([prompt_token, tokens.view(1, -1)], dim=1)
        token_len = torch.tensor([token.shape[1]], device=dev)
        emb = flow.spk_embed_affine_layer(F.normalize(torch.atleast_2d(ref["embedding"]).to(dev, dtype), dim=1))
        mask = (~make_pad_mask(token_len)).unsqueeze(-1).to(emb)
        h, _h_masks = flow.encoder(flow.input_embedding(token.long()) * mask, token_len)
        if not finalize:
            h = h[:, :-LOOKAHEAD * flow.token_mel_ratio]
        # (Resemble's code takes the lengths from the encoder's mask, which still counts the look-ahead frames it
        # just cut: that only works with finalize=True, the one way it is called there)
        h_lengths = torch.tensor([h.shape[1]], device=dev)
        mel_len1 = prompt_feat.shape[1]
        mel_len2 = h.shape[1] - mel_len1
        h = flow.encoder_proj(h)
        conds = torch.zeros([1, mel_len1 + mel_len2, flow.output_size], device=dev).to(h.dtype)
        conds[:, :mel_len1] = prompt_feat
        conds = conds.transpose(1, 2)
        mask = (~make_pad_mask(h_lengths)).unsqueeze(1).to(h)
        mu = h.transpose(1, 2).contiguous()
        T = mu.shape[2]
        if self.noise is None or self.noise.shape[2] < T:
            g = torch.Generator(device="cpu").manual_seed(SEED)
            self.noise = torch.randn(1, 80, max(T, 6000), generator=g).to(dev, dtype)
        x = self._euler(self.noise[:, :, :T].clone(), mu, mask, emb, conds)
        return x[:, :, mel_len1:]

    def _euler(self, x, mu, mask, spks, cond):
        """The CFM decoder's Euler steps (basic_euler for the distilled meanflow decoder, solve_euler with
        classifier-free guidance and the cosine schedule for the original one), without its progress bar."""
        torch = self.torch
        dec = self.s3gen.flow.decoder
        est = dec.estimator
        t_span = torch.linspace(0, 1, self.n_cfm + 1, device=mu.device, dtype=mu.dtype)
        in_dtype = x.dtype
        cast = lambda *a: [v.to(est.dtype) if v is not None else None for v in a]
        if self.meanflow:
            x, t_span, mu, mask, spks, cond = cast(x, t_span, mu, mask, spks, cond)
            run = self.est_graphs or (lambda x, mask, mu, t, spks, cond, r: est.forward(
                x, mask=mask, mu=mu, t=t, spks=spks, cond=cond, r=r))
            for t, r in zip(t_span[:-1], t_span[1:]):
                t, r = t[None], r[None]
                x = x + (r - t) * run(x, mask, mu, t, spks, cond, r)
            return x.to(in_dtype)
        if dec.t_scheduler == "cosine":
            t_span = 1 - torch.cos(t_span * 0.5 * torch.pi)
        x, t_span, mu, mask, spks, cond = cast(x, t_span, mu, mask, spks, cond)
        T = x.size(2)
        x_in = torch.zeros([2, 80, T], device=x.device, dtype=x.dtype)
        mask_in = torch.zeros([2, 1, T], device=x.device, dtype=x.dtype)
        mu_in = torch.zeros([2, 80, T], device=x.device, dtype=x.dtype)
        t_in = torch.zeros([2], device=x.device, dtype=x.dtype)
        spks_in = torch.zeros([2, 80], device=x.device, dtype=x.dtype)
        cond_in = torch.zeros([2, 80, T], device=x.device, dtype=x.dtype)
        rate = dec.inference_cfg_rate
        for t, r in zip(t_span[:-1], t_span[1:]):
            x_in[:1] = x_in[1:] = x
            mask_in[:1] = mask_in[1:] = mask
            mu_in[:1] = mu
            t_in[:] = t
            spks_in[:1] = spks
            cond_in[:1] = cond
            if self.est_graphs is not None:
                d = self.est_graphs(x_in, mask_in, mu_in, t_in, spks_in, cond_in)
            else:
                d = est.forward(x=x_in, mask=mask_in, mu=mu_in, t=t_in, spks=spks_in, cond=cond_in, r=None)
            dxdt, cfg_dxdt = torch.split(d, [1, 1], dim=0)
            x = x + (r - t) * ((1.0 + rate) * dxdt - rate * cfg_dxdt)
        return x.to(in_dtype)

    def _vocode(self, mel, state, finalize):
        """New mel frames -> audio, with CosyVoice 2's vocoder cache (mel / source / speech overlap)."""
        torch = self.torch
        hift = self.s3gen.mel2wav
        cache = state.get("cache")
        mel = mel.to(self.s3gen.dtype)
        if cache is not None:
            mel = torch.cat([cache["mel"], mel], dim=2)
            source = cache["source"]
        else:
            source = torch.zeros(1, 1, 0, device=self.device, dtype=self.s3gen.dtype)
        speech, src = hift.inference(speech_feat=mel, cache_source=source)
        n = MEL_CACHE * HOP_SAMPLES
        if cache is not None:
            ov = min(n, speech.shape[1], cache["speech"].shape[1])
            w = state["window"]
            speech[:, :ov] = speech[:, :ov] * w[:ov] + cache["speech"][:, -ov:] * w[n:n + ov]
        if state.get("first", True):
            fade = self.s3gen.trim_fade
            k = min(len(fade), speech.shape[1])
            speech[:, :k] *= fade[:k]
            state["first"] = False
        if finalize:
            state["cache"] = None
            return speech
        state["cache"] = {"mel": mel[:, :, -MEL_CACHE:], "source": src[:, :, -n:], "speech": speech[:, -n:]}
        return speech[:, :-n]

    def _audio(self, speech):
        wav = speech.squeeze(0).float().cpu().numpy()
        if self.watermark and wav.size:
            wav = self.tts.watermarker.apply_watermark(wav, sample_rate=self.tts.sr)
        return np.asarray(wav, dtype=np.float32).reshape(-1)

    def _length_parts(self, text):
        """[("text", words) / ("fx", take)] when the message has a sound with a length that has recorded takes in
        this voice (else the built-in voice's), else None: one generation, as before."""
        if not self.turbo or not self.fx.available() or not _on(self.options.get("vocal_fx", True)):
            return None
        parts, split = [], False
        for kind, value in split_tags(text):
            if kind == "tag":
                name, length = tag_parts(value)
                name = TAG_ALIASES.get(name, name)
                # the voice's own takes; for long ones the built-in voice's when it has none (no model alternative),
                # for a short one Turbo's own sound instead (it is short already, and in the right voice)
                folders = [self.voice_id] if length == "short" else list(dict.fromkeys((self.voice_id, "default")))
                take = self.fx.clip(name, folders, length, exact=True) if length in FX_LENGTHS else None
                if take is not None:
                    parts.append(("fx", take))
                    split = True
                    continue
                value = " [%s] " % name                     # as Turbo knows it (the length left out)
            if parts and parts[-1][0] == "text":
                parts[-1] = ("text", parts[-1][1] + value)
            else:
                parts.append(("text", value))
        return parts if split else None

    def _stream_parts(self, parts, voice, opts, cancelled):
        """A message with recorded sounds in it: each spoken part made as a message of its own, the takes played in
        between (level matched to the speech before them, in half-second pieces)."""
        level, after, total, stats = None, False, 0, []
        try:
            for kind, value in parts:
                if cancelled():
                    return
                if kind == "fx":
                    for piece in fx_pieces(value, level, after, cancelled):
                        total += piece.size
                        yield piece
                    after = False
                    continue
                # nothing to say in this part: no words and no sound Turbo makes (a lone style tag would make noise)
                if not any(c.isalnum() for c in apply_tags(value)) and \
                        not set(TAG_ALIASES.get(t, t) for t in tags_in(value)) & TURBO_SOUNDS:
                    continue
                for piece in self.stream(value, voice, opts, cancelled):    # no lengths left in it: one generation
                    level = speech_level(level, piece)
                    total += piece.size
                    after = True
                    yield piece
                stats.append(self.stats)
        finally:
            # (in finally: a message stopped early reports its finished parts, not the previous message's)
            self.stats = {"parts": len(parts), "audio_s": total / 24000.0, "part_stats": stats}

    def stream(self, text, voice, opts, cancelled):
        torch = self.torch
        clock = Timer()
        self._use_voice(voice)
        parts = self._length_parts(text)
        if parts is not None:
            yield from self._stream_parts(parts, voice, opts, cancelled)
            return
        if not self.turbo and tags_in(text) and "exaggeration" not in opts:
            # the standard model has no tags; an emotion / sound tag turns up its expressiveness instead (Resemble's
            # advice for dramatic speech: exaggeration about 0.7, guidance about 0.3)
            opts = dict(opts, exaggeration=0.7, cfg_weight=opts.get("cfg_weight", 0.3))
        text = apply_tags(text, TURBO_TAGS, "[%s]", TAG_ALIASES) if self.turbo else apply_tags(text)
        if not any(c.isalnum() for c in text):
            raise ValueError("nothing speakable")
        first_hop = int(opts.get("first_hop") or self.first_hop)
        second_hop = int(opts.get("second_hop") or self.second_hop)
        hop = int(opts.get("hop") or self.hop)
        from chatterbox.models.s3gen.const import S3GEN_SIL
        window = torch.from_numpy(np.hamming(2 * MEL_CACHE * HOP_SAMPLES).astype(np.float32)).to(self.device)
        state = {"window": window, "first": True, "cache": None}
        times = {"t3_s": 0.0, "flow_s": 0.0, "voc_s": 0.0, "wm_s": 0.0}
        tokens, offset, first, samples, n_out = [], 0, None, 0, 0
        chunk = 0
        if opts.get("seed") is not None:            # repeatable takes (tests, A/B listening sets)
            torch.manual_seed(int(opts["seed"]))
        try:
            with torch.inference_mode():
                text_tokens = self._text_tokens(text)
                gen = (self._turbo_tokens if self.turbo else self._standard_tokens)(text_tokens, opts, cancelled)
                t_mark = clock()
                for tok in gen:
                    if tok < SPEECH_VOCAB:
                        tokens.append(tok)
                    size = first_hop if chunk == 0 else (second_hop if chunk == 1 else hop)
                    if len(tokens) < offset + size + LOOKAHEAD:
                        continue
                    times["t3_s"] += clock() - t_mark
                    for audio in self._emit(tokens[:offset + size + LOOKAHEAD], offset, False, state, times, clock):
                        if first is None:
                            first = clock()
                        samples += audio.size
                        n_out += 1
                        yield audio
                    offset += size
                    chunk += 1
                    t_mark = clock()
                    if cancelled():
                        gen.close()
                        return
                times["t3_s"] += clock() - t_mark
                if cancelled():
                    return
                if not tokens:
                    raise ValueError("Chatterbox made no speech for that message")
                final = tokens + [S3GEN_SIL] * 3                           # as Resemble's code ends a message
                for audio in self._emit(final, offset, True, state, times, clock):
                    if first is None:
                        first = clock()
                    samples += audio.size
                    n_out += 1
                    yield audio
        finally:
            # (in finally, so a message the worker stops early, at the length limit or cancelled, reports its
            # own numbers rather than the previous message's)
            total = clock()
            self.stats = dict({k: round(v, 3) for k, v in times.items()}, first_s=first, total_s=total,
                              audio_s=samples / 24000.0, pieces=n_out, tokens=len(tokens),
                              tok_per_s=len(tokens) / times["t3_s"] if times["t3_s"] else None,
                              rtf=(samples / 24000.0) / total if total else None)

    def _emit(self, toks, offset, finalize, state, times, clock):
        torch = self.torch
        t = clock()
        mel = self._flow(torch.tensor(toks, dtype=torch.long, device=self.device), finalize)
        mel = mel[:, :, offset * self.s3gen.flow.token_mel_ratio:]
        t2 = clock()
        times["flow_s"] += t2 - t
        speech = self._vocode(mel, state, finalize) if mel.shape[2] else None
        t3 = clock()
        times["voc_s"] += t3 - t2
        if speech is not None and speech.shape[1]:
            audio = self._audio(speech)
            times["wm_s"] += clock() - t3
            yield audio
