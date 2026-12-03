"""Streaming character voice: speech arrives a little at a time, the converted voice comes out a little at a time.

Input is Orpheus's SNAC sound codes (decoded here, on the graphics card) or plain TTS audio. Output frames are
converted in chunks of `hop` 10 ms frames. Each chunk is made from a fixed window of `window` frames:

    | left context ..................... | margin | hop (sent) | crossfade | lookahead |
                                                  ^ s (next frame to send)              ^ end of window

The whole window goes through HuBERT and RMVPE (the context they need), the synthesizer only around the new part.
Chunks overlap by `crossfade` frames and are cross-faded. The sine excitation's phase and both noise sources carry
on from chunk to chunk (they are tied to the position in the message), so the overlapping audio is nearly the same
and the joins can't be heard. Because the window is always the same size, each model is captured once as a CUDA
graph: one launch per chunk instead of hundreds of small ones (about 3x less time, almost no CPU).

The outer ends of the message are reflect-padded, like RVC's 1 s padding of the whole message.
"""

import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy import signal

import hubert as hubert_mod
import pipeline
import snac as snac_mod
from rmvpe import RMVPE

WIN = 160                      # samples per 10 ms frame at 16 kHz
FRAME24 = 240                  # samples per 10 ms frame of the 24 kHz TTS audio
NOISE_FRAMES = 4096            # length of the repeatable synthesizer noise (about 41 s, then it repeats)
SNAC_NOISE_FRAMES = 600        # the same for SNAC, in its 85 ms frames (about 51 s)
SNAC_BEFORE, SNAC_AFTER = 4, 2 # SNAC context frames: decoding in pieces then matches decoding it all at once
SNAC_STEP = 4                  # at most this many new SNAC frames per decode
SNAC_FIXED = SNAC_BEFORE + SNAC_STEP + SNAC_AFTER     # the window size decoded as a CUDA graph
SEED = 20261128

DEFAULTS = {
    "window": 250,             # frames per analysis window (2.5 s); even
    "f0_window": 100,          # pitch is found on the window's last part; earlier pitch is remembered
    "first_hop": 24,           # frames in the first chunk (smaller = sound starts sooner)
    "hop": 24,                 # frames in later chunks unless the caller asks for another size
    "hops": (),                # other chunk sizes to prepare, so a message can pick them
    "crossfade": 4,
    "lookahead": 10,           # frames after the crossfade that the models see before a chunk is made
    "margin": 4,               # extra frames the vocoder makes before the chunk, then drops
    "graphs": True,            # CUDA graphs
    "trim_silence": True,      # skip near-silence before the first word
    "trim_preroll": 8,         # frames of it kept
    # the first sample above this level counts as the start (-46 dBFS, the TTS worker's own lead trim level: at
    # -40 dBFS this second trim cut the first 30 ms of a soft "Hmm" the worker had kept, measured 2026-11-30)
    "trim_level": 0.005,
    # the end of a message: the converted voice gets this much real silence after the TTS audio, so it can decay.
    # Measured 2026-11-30 (benchmarks\checks\edges_probe.py): Qwen3-TTS stops 0-60 ms after its last sound, and with
    # the end mirrored (RVC's padding) the voice kept sounding to the last sample (a -28 dBFS step at the end)
    "end_pad_ms": 150,
    # click-proof edges: fade in the first / fade out the last few ms of a message. RVC turns silence into a faint
    # noise floor, which otherwise started / stopped with a step (up to -29 dBFS at the start)
    "fade_in_ms": 5,
    "fade_out_ms": 20,
    "hubert_device": "cuda",   # or "cpu" (for comparison: much slower, adds delay)
    "rmvpe_device": "cuda",
}


class Graph:
    """fn captured as a CUDA graph for fixed input shapes. Falls back to plain calls when graphs are off or the
    capture fails (an unusual driver or model), which is only slower."""

    def __init__(self, fn, examples, use_graph, log=None, name=""):
        self.fn = fn
        self.graph = None
        if not use_graph:
            return
        try:
            self.inputs = [x.clone() for x in examples]
            for _ in range(3):
                fn(*self.inputs)
            torch.cuda.synchronize()
            graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph):
                self.out = fn(*self.inputs)
            self.graph = graph
        except Exception as e:
            if log:
                log("CUDA graph for %s not used (%s); running it the normal way" % (name, e))
            self.graph = None

    def __call__(self, *args):
        if self.graph is None:
            return self.fn(*args)
        for target, value in zip(self.inputs, args):
            target.copy_(value)
        self.graph.replay()
        return self.out


class StreamEngine:
    """The models prepared for streaming one voice (reused for every message)."""

    def __init__(self, conv, voice, params=None, snac=None, log=None):
        self.conv = conv
        self.voice = voice
        self.log = log or (lambda *a: None)
        p = dict(DEFAULTS, **(params or {}))
        self.T = int(p["window"]) // 2 * 2
        self.hop = max(4, int(p["hop"]))
        self.first_hop = max(4, int(p["first_hop"]))
        self.hops = sorted({self.first_hop, self.hop} | {max(4, int(h)) for h in p["hops"] or ()})
        self.C = max(1, int(p["crossfade"]))
        self.R = max(0, int(p["lookahead"]))
        self.M = max(0, int(p["margin"]))
        # pitch window: long enough to cover every frame that can still change (largest chunk + overlap + lookahead)
        self.F = min(self.T, max(int(p["f0_window"]) // 2 * 2, self.hops[-1] + self.C + self.R + 16))
        self.trim = bool(p["trim_silence"])
        self.preroll = max(0, int(p["trim_preroll"]))
        self.trim_level = float(p["trim_level"])
        self.end_pad = max(0, int(FRAME24 * 100 * float(p["end_pad_ms"]) / 1000.0))      # 24 kHz samples
        self.fade_in = max(0, int(voice.tgt_sr * float(p["fade_in_ms"]) / 1000.0))       # output samples
        self.fade_out = max(0, int(voice.tgt_sr * float(p["fade_out_ms"]) / 1000.0))
        if self.hops[-1] + self.C + self.R + self.M >= self.T:
            raise ValueError("the streaming window is too short for these chunk sizes")
        self.params = p
        self.dev = conv.device
        self.dtype = conv.dtype
        self.cuda = self.dev.type == "cuda"
        self.use_graphs = self.cuda and bool(p["graphs"])
        self.hop_v = voice.tgt_sr // 100
        self.snac = snac
        self.dim = 768 if voice.version == "v2" else 256
        self.cpu = torch.device("cpu")
        self.hubert, self.hubert_dev = conv.hubert, self.dev
        self.rmvpe = conv.rmvpe
        self.rmvpe_dev = self.dev
        if self.cuda and p["hubert_device"] == "cpu":
            self.hubert = hubert_mod.load(Path(conv.base_dir) / "hubert_base.safetensors", self.cpu, False)
            self.hubert_dev = self.cpu
        if self.cuda and p["rmvpe_device"] == "cpu":
            self.rmvpe = RMVPE(Path(conv.base_dir) / "rmvpe.safetensors", False, self.cpu)
            self.rmvpe_dev = self.cpu
        self.ivf = self.centroids = None
        if voice.index is not None and self.cuda and self.hubert_dev == self.dev:
            self._prepare_index()
        t = time.perf_counter()
        self.snac_g = None
        with torch.inference_mode():
            self._make_noise()
            self._make_graphs()
            self.warm()
            if self.snac is not None:                  # first-use setup now, not on the first message
                frames = np.zeros((SNAC_FIXED, 7), np.int64)
                for n in (4, len(frames)):
                    self._snac_eager(*self._snac_inputs(frames, 0, n))
                self.snac_g = Graph(self._snac_eager, self._snac_inputs(frames, 0, SNAC_FIXED), self.use_graphs,
                                    self.log, "SNAC")
        if self.cuda:
            torch.cuda.synchronize()
        self.prepare_seconds = time.perf_counter() - t

    # ---------------------------------------------------------------- preparation
    def _make_noise(self):
        g = torch.Generator(device="cpu").manual_seed(SEED)
        inter = self.voice.net.enc_p.out_channels
        self.z_noise = torch.randn(1, inter, NOISE_FRAMES, generator=g).to(self.dev, self.dtype)
        self.sine_noise = torch.randn(1, NOISE_FRAMES * self.hop_v, 1, generator=g).to(self.dev, self.dtype)
        self.snac_noise = None
        if self.snac is not None:
            self.snac_noise = [torch.randn(1, 1, n, generator=g).to(self.dev, self.snac_dtype)
                               for n in self.snac.noise_lengths(SNAC_NOISE_FRAMES)]

    @property
    def snac_dtype(self):
        return next(self.snac.parameters()).dtype

    def _prepare_index(self):
        """Most of a faiss IVF search is comparing every frame with every cluster centre, which the graphics card does
        in no time. The vectors stay in system RAM; faiss only searches the clusters picked. Same neighbours."""
        try:
            import faiss
            ivf = faiss.extract_index_ivf(self.voice.index)
            centres = ivf.quantizer.reconstruct_n(0, ivf.nlist).astype(np.float32)
            if ivf.metric_type != faiss.METRIC_L2:
                return
            self.ivf = ivf
            self.centroids = torch.from_numpy(centres).to(self.dev)
            self.centroid_norms = (self.centroids * self.centroids).sum(1)
        except Exception as e:                        # not an IVF index: search it the usual way
            self.log("Index searched on the processor only (%s)" % e)

    def _hubert_fn(self, wav):
        feats = self.hubert.features(wav, self.voice.version)
        if self.centroids is None:
            return feats
        x = feats[0].float()
        dist = self.centroid_norms - 2 * x @ self.centroids.T + (x * x).sum(1, keepdim=True)
        dq, iq = torch.topk(dist, self.ivf.nprobe, dim=1, largest=False)
        return feats, dq, iq

    def search_index(self, npy, coarse):
        """faiss neighbours for npy, blended like RVC (pipeline.index_neighbours)."""
        if coarse is None:
            return pipeline.index_neighbours(self.voice, npy)
        dq = coarse[0].cpu().numpy().astype(np.float32)
        iq = coarse[1].cpu().numpy().astype(np.int64)
        score, ix = self.ivf.search_preassigned(np.ascontiguousarray(npy), 8, iq, dq)
        return pipeline.mix_neighbours(self.voice, npy, score, ix)

    def _rmvpe_fn(self, wav):
        mel = self.rmvpe.mel_extractor(wav, center=True)
        n = mel.shape[-1]
        mel = F.pad(mel, (0, 32 * ((n - 1) // 32 + 1) - n))
        mel = mel.half() if self.rmvpe.is_half else mel.float()
        return self.rmvpe.model(mel)[:, :(wav.shape[-1] - 80) // WIN]

    def _synth_fn(self, head, length):
        net = self.voice.net
        f0_model = self.voice.f0

        def fn(feats_idx, feats_raw, pitch, pitchf, z_noise, sine_noise, phase0, protect):
            feats = F.interpolate(feats_idx.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
            if f0_model:
                raw = F.interpolate(feats_raw.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
                # RVC's "protect": unvoiced frames lean back toward the original features (1.0 = off)
                mix = torch.where(pitchf > 0, torch.ones_like(pitchf), protect.expand_as(pitchf))
                mix = torch.where(pitchf < 1, protect.expand_as(pitchf), mix).unsqueeze(-1)
                feats = (feats * mix + raw * (1 - mix)).to(raw.dtype)
            lengths = torch.full((1,), self.T, dtype=torch.long, device=feats.device)
            sid = torch.zeros(1, dtype=torch.long, device=feats.device)
            return net.infer_window(feats, lengths, pitch, pitchf, sid, z_noise, head, length,
                                    phase0=phase0, sine_noise=sine_noise)

        return fn

    def _decode_len(self, hop):
        return self.M + hop + self.C + min(self.R, self.M)

    def _make_graphs(self):
        n16 = WIN * self.T + 80
        half = torch.zeros(1, n16, device=self.hubert_dev, dtype=torch.float16 if self.hubert_dev == self.dev
                           and self.conv.half else torch.float32)
        full = torch.zeros(1, WIN * self.F + 80, device=self.rmvpe_dev, dtype=torch.float32)
        self.hubert_g = Graph(self._hubert_fn, [half], self.use_graphs and self.hubert_dev == self.dev, self.log,
                              "HuBERT")
        self.rmvpe_g = Graph(self._rmvpe_fn, [full], self.use_graphs and self.rmvpe_dev == self.dev, self.log, "RMVPE")
        # a message's first chunk: pitch over the whole window, whose start is padding the voice also sees
        whole = torch.zeros(1, n16, device=self.rmvpe_dev, dtype=torch.float32)
        self.rmvpe_first_g = Graph(self._rmvpe_fn, [whole], self.use_graphs and self.rmvpe_dev == self.dev,
                                   self.log, "RMVPE (first)")
        self.synth_g = {}
        for hop in self.hops:
            length = self._decode_len(hop)
            head = self.T - hop - self.C - self.R - self.M
            examples = self._synth_examples(length)
            self.synth_g[hop] = (Graph(self._synth_fn(head, length), examples, self.use_graphs, self.log,
                                       "the voice"), head, length)

    def _synth_examples(self, length):
        T, d = self.T, self.dev
        return [torch.zeros(1, T // 2, self.dim, device=d, dtype=self.dtype),
                torch.zeros(1, T // 2, self.dim, device=d, dtype=self.dtype),
                torch.ones(1, T, device=d, dtype=torch.long),
                torch.zeros(1, T, device=d, dtype=torch.float32),
                torch.zeros(1, self.voice.net.enc_p.out_channels, T, device=d, dtype=self.dtype),
                torch.zeros(1, length * self.hop_v, 1, device=d, dtype=self.dtype),
                torch.zeros(1, 1, 1, device=d, dtype=torch.float32),
                torch.ones((), device=d, dtype=torch.float32)]

    def warm(self):
        """A tiny bit of work, to bring an idle graphics card back to full speed (and set up kernels once)."""
        with torch.inference_mode():
            wav = torch.zeros(1, WIN * self.T + 80, device=self.hubert_dev,
                              dtype=torch.float16 if self.hubert_dev == self.dev and self.conv.half else torch.float32)
            self.hubert_g(wav)
            if self.cuda:
                torch.cuda.synchronize()

    # ---------------------------------------------------------------- per chunk
    def _snac_inputs(self, codes, lo, hi):
        c = [torch.from_numpy(x).to(self.dev) for x in snac_mod.split_codes(codes[lo:hi])]
        noise = [self._slice_noise(buf, lo * 4 * scale, (hi - lo) * 4 * scale, 2)
                 for buf, scale in zip(self.snac_noise, self.snac.noise_scales)]
        return c + noise

    def _snac_eager(self, c0, c1, c2, *noise):
        # cuDNN off for SNAC: it compiles new kernels (about 1 s!) for every new clip length of SNAC's depthwise
        # convolutions. PyTorch's own kernels are just as fast here and don't.
        with torch.backends.cudnn.flags(enabled=False):
            return self.snac(c0, c1, c2, list(noise))

    def decode_snac(self, codes, lo, hi):
        """SNAC frames codes[lo:hi] -> float32 audio, with the noise tied to the frame position."""
        inputs = self._snac_inputs(codes, lo, hi)
        if hi - lo == SNAC_FIXED and self.snac_g is not None:
            return self.snac_g(*inputs).clone()        # the graph's output buffer is reused
        return self._snac_eager(*inputs)

    def _slice_noise(self, buf, start, n, dim):
        start %= buf.shape[dim]
        part = buf.narrow(dim, start, min(n, buf.shape[dim] - start))
        if part.shape[dim] < n:
            part = torch.cat([part, buf.narrow(dim, 0, n - part.shape[dim])], dim=dim)
        return part


class Utterance:
    """One message being converted. push_codes() / push_audio() return whatever converted audio is ready; finish()
    returns the rest."""

    def __init__(self, engine, pitch=0.0, index_rate=0.75, protect=0.33, source="snac", first_hop=None, hop=None):
        self.e = engine
        self.first_hop = first_hop if first_hop in engine.synth_g else engine.first_hop
        self.hop = hop if hop in engine.synth_g else engine.hop
        self.pitch = float(pitch)
        self.index_rate = float(index_rate)
        self.protect = float(protect) if protect < 0.5 else 1.0
        self.source = source
        self.codes = []                   # SNAC frames (7 codes each)
        self.decoded = 0                  # SNAC frames decoded so far
        self.tts = np.zeros(0, np.float32)        # 24 kHz TTS audio, from the first word
        self.waiting = np.zeros(0, np.float32)    # audio before the first word was found
        self.started = not engine.trim
        self.trimmed = 0                  # 24 kHz samples dropped before the first word
        self.peak = 0.0
        self.s = 0                        # next 10 ms frame to send
        self.tail = None                  # crossfade audio kept from the previous chunk
        self.origin = engine.T            # f0 history index of frame 0 (frames before it: the start padding)
        self.f0 = np.zeros(4096, np.float64)
        self.locked = 0                   # f0 history entries before this index don't change any more
        self.out_samples = 0
        self.done = False
        self.padded = False               # the silence after the end has been added (finish)
        self.stats = {"chunks": 0, "snac_ms": 0.0, "analysis_ms": 0.0, "index_ms": 0.0, "synth_ms": 0.0}

    def set_hop(self, frames):
        """The size of the following chunks: the largest prepared size up to `frames` (else the smallest)."""
        if frames:
            fits = [h for h in self.e.hops if h <= frames]
            self.hop = fits[-1] if fits else self.e.hops[0]

    # ---------------------------------------------------------------- input
    def push_codes(self, codes):
        self.codes.extend(codes)
        return self._run(final=False)

    def push_audio(self, audio):
        self._add_audio(np.asarray(audio, dtype=np.float32).reshape(-1))
        return self._run(final=False)

    def finish(self):
        out = self._run(final=True)
        self.done = True
        return out

    def _add_audio(self, x):
        if not x.size:
            return
        self.peak = max(self.peak, float(np.abs(x).max()))
        if not self.started:
            self.waiting = np.concatenate([self.waiting, x])
            loud = np.flatnonzero(np.abs(self.waiting) > self.e.trim_level)
            if not loud.size:
                return
            cut = max(0, int(loud[0]) - self.e.preroll * FRAME24)
            self.trimmed = cut
            self.tts = self.waiting[cut:].copy()
            self.waiting = np.zeros(0, np.float32)
            self.started = True
            return
        self.tts = np.concatenate([self.tts, x])

    def _decode_more(self, final):
        """Decode the SNAC frames that have enough frames after them. Returns False if there were none."""
        e = self.e
        ready = len(self.codes) if final else len(self.codes) - SNAC_AFTER
        if ready <= self.decoded:
            return False
        t = time.perf_counter()
        pieces = []
        while self.decoded < ready:
            stop = min(ready, self.decoded + SNAC_STEP)
            hi = min(len(self.codes), stop + SNAC_AFTER)
            lo = max(0, self.decoded - SNAC_BEFORE)
            if hi >= SNAC_FIXED:                       # a fixed window (more history is fine): the CUDA graph
                lo = hi - SNAC_FIXED
            audio = e.decode_snac(self.codes, lo, hi)
            pieces.append(audio[(self.decoded - lo) * snac_mod.FRAME:(stop - lo) * snac_mod.FRAME])
            self.decoded = stop
        audio = torch.cat(pieces).float().cpu().numpy() if len(pieces) > 1 else pieces[0].float().cpu().numpy()
        self.stats["snac_ms"] += 1000 * (time.perf_counter() - t)
        self._add_audio(audio)
        return True

    # ---------------------------------------------------------------- the chunk loop
    def _run(self, final):
        e = self.e
        out = []
        with torch.inference_mode():
            while True:
                hop = self.first_hop if self.s == 0 else self.hop
                end = self.s + hop + e.C + e.R              # the window's end frame
                need = end * FRAME24 + FRAME24 // 2
                if not final:
                    if len(self.tts) < need:
                        if self.source == "snac" and self._decode_more(False):
                            continue
                        break
                    out.append(self._chunk(hop, end, None))
                    continue
                if self.source == "snac" and self._decode_more(True):
                    continue
                if not self.started:                        # never got loud: use all of it
                    self.started = True
                    self.tts, self.waiting = self.waiting, np.zeros(0, np.float32)
                if not self.padded:                         # real silence after the end: the voice can decay
                    self.padded = True
                    if e.end_pad and len(self.tts):
                        self.tts = np.concatenate([self.tts, np.zeros(e.end_pad, np.float32)])
                total = len(self.tts) * 2 // 3 // WIN       # frames in the whole message
                if self.s >= total:
                    break
                last = total - self.s <= hop + e.C
                out.append(self._chunk(hop, end, total if last else None))
                if last:
                    break
        audio = np.concatenate(out) if out else np.zeros(0, np.float32)
        self.out_samples += len(audio)
        return audio

    def _window16(self, a, b):
        """16 kHz samples [a, b) of the message, resampled and high-passed like RVC. Before the start: like RVC's
        padding of a whole message, up to 1 s mirrored, silence before that (mirroring the first fraction of a second
        over and over coloured the first sound). After the end (last chunk): mirrored."""
        total = len(self.tts) * 2 // 3
        lo, hi = max(0, a), min(total, b)
        if hi - lo < 2:
            return np.zeros(b - a, np.float32)
        s16 = max(0, lo - 1600)
        s16 -= s16 % 2                                       # so the 24 kHz start is a multiple of 3
        e16 = min(total, hi + 1600)
        seg = signal.resample_poly(self.tts[s16 * 3 // 2:min(len(self.tts), e16 * 3 // 2 + 3)], 2, 3)[:e16 - s16]
        if self.peak > 0.95:
            seg = seg * (0.95 / self.peak)
        if len(seg) > 18:
            seg = signal.filtfilt(pipeline.BH, pipeline.AH, seg)
        valid = np.asarray(seg[lo - s16:hi - s16], dtype=np.float32)
        right = np.pad(valid, (0, b - hi), mode="reflect")
        left = lo - a
        if left <= 0:
            return right
        mirrored = min(left, 16000, len(valid) - 1)
        return np.concatenate([np.zeros(left - mirrored, np.float32), valid[1:mirrored + 1][::-1], right])

    def _chunk(self, hop, end, total):
        e = self.e
        v = e.voice
        T, M, C = e.T, e.M, e.C
        w = end - T                                          # window start frame (negative near the start)
        x = torch.from_numpy(np.ascontiguousarray(self._window16(w * WIN, end * WIN + 80)))
        t0 = time.perf_counter()
        hub_in = x.to(e.hubert_dev, e.dtype if e.hubert_dev == e.dev else torch.float32).view(1, -1)
        feats, coarse_ids = e.hubert_g(hub_in), None
        if isinstance(feats, tuple):
            feats, coarse_ids = feats[0], feats[1:]
        hz = None
        f0_frames = e.T if self.s == 0 else e.F
        if v.f0:
            rmvpe = e.rmvpe_first_g if self.s == 0 else e.rmvpe_g
            sal = rmvpe(x[-(WIN * f0_frames + 80):].to(e.rmvpe_dev, torch.float32).view(1, -1))
        npy = feats[0].float().cpu().numpy()
        if v.f0:
            sal_np = sal[0].float().cpu().numpy()
            f0 = e.rmvpe.to_local_average_cents(sal_np, thred=0.03)
            f0 = 10 * (2 ** (f0 / 1200))
            f0[f0 == 10] = 0
            f0 = f0[:f0_frames] * 2 ** (self.pitch / 12)
        t1 = time.perf_counter()
        blended = npy
        if v.index is not None and self.index_rate > 0:
            mixed = e.search_index(npy, coarse_ids)
            blended = mixed * self.index_rate + (1 - self.index_rate) * npy
        t2 = time.perf_counter()
        graph, head, length = e.synth_g[hop]
        dec_start = self.s - M                               # global frame of the first decoded frame
        phase0 = 0.0
        if v.f0:
            a = w + self.origin                              # history index of the window's first frame
            need = end + self.origin
            if need > len(self.f0):
                self.f0 = np.concatenate([self.f0, np.zeros(need, np.float64)])
            new = need - f0_frames                           # the frames the pitch window covers
            lo = max(self.locked, new, 0)                    # frames already sent keep their pitch
            self.f0[lo:need] = f0[lo - new:]
            coarse, hz = pipeline.coarse_pitch(self.f0[a:need].copy())
            phase0 = (float(self.f0[:dec_start + self.origin].sum()) * e.hop_v / v.tgt_sr) % 1.0
            self.locked = self.s + hop + self.origin
        else:
            coarse = np.ones(T, np.int64)
            hz = np.zeros(T, np.float32)
        z = e._slice_noise(e.z_noise, (w + self.origin) % NOISE_FRAMES, T, 2)
        sine = e._slice_noise(e.sine_noise, (dec_start + self.origin) * e.hop_v, length * e.hop_v, 1)
        feats_in = torch.from_numpy(np.ascontiguousarray(blended, np.float32)).unsqueeze(0).to(e.dev, e.dtype)
        out = graph(feats_in, feats.to(e.dev, e.dtype),
                    torch.from_numpy(coarse).unsqueeze(0).to(e.dev),
                    torch.from_numpy(hz).unsqueeze(0).to(e.dev), z, sine,
                    torch.full((1, 1, 1), phase0, device=e.dev, dtype=torch.float32),
                    torch.tensor(self.protect, device=e.dev, dtype=torch.float32))
        y = out[0, 0, M * e.hop_v:(M + hop + C) * e.hop_v].float().cpu().numpy()
        t3 = time.perf_counter()
        n = C * e.hop_v
        if self.tail is not None:
            fade = (0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)).astype(np.float32)
            y[:n] = self.tail * (1 - fade) + y[:n] * fade
        st = self.stats
        st["chunks"] += 1
        st["analysis_ms"] += 1000 * (t1 - t0)
        st["index_ms"] += 1000 * (t2 - t1)
        st["synth_ms"] += 1000 * (t3 - t2)
        first = self.s == 0
        if total is not None:                                # the last chunk: send all that is left
            out_len = (total - self.s) * e.hop_v
            self.tail = None
            self.s = total
            return self._edges(np.clip(y[:out_len], -1.0, 1.0), first, True)
        self.tail = y[hop * e.hop_v:].copy()
        self.s += hop
        return self._edges(np.clip(y[:hop * e.hop_v], -1.0, 1.0), first, False)

    def _edges(self, out, first, last):
        """Raised-cosine fade-in on the message's first samples and fade-out on its last ones: they are the voice's
        noise floor over the TTS's silence (the lead trim keeps 60-80 ms before the first sound, the end has
        end_pad_ms of silence), so this only removes the step at the edges, never speech."""
        e = self.e
        if first and e.fade_in:
            n = min(e.fade_in, len(out))
            out[:n] *= 0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)
        if last and e.fade_out:
            n = min(e.fade_out, len(out))
            out[len(out) - n:] *= 0.5 + 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)
        return out

    def consumed24(self):
        """How many TTS samples (24 kHz, counting the trimmed start) the audio sent so far covers."""
        return self.trimmed + self.s * FRAME24
