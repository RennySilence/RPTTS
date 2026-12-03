"""Voice conversion: speech audio in, the same speech in the character's voice out.

The steps follow rvc-python's modules/vc/pipeline.py (MIT, from RVC-Project): 16 kHz audio -> high-pass ->
reflect padding -> HuBERT features (blended with the voice's .index by "index strength") -> RMVPE pitch (shifted
by "pitch" semitones) -> synthesizer -> audio at the model's sample rate. Changes for RTTS:
  * audio comes and goes as float32 arrays (no files, no ffmpeg), resampled with scipy (no librosa)
  * the base models and the voice (synthesizer, .index and its vectors) stay loaded between messages; RVC read
    the .index from disk again for every conversion
  * no torch.cuda.empty_cache() after every chunk (it made the next message slower)
  * the index blend ignores faiss's "no result" (-1) slots and guards against a zero distance
"""

import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy import signal

import hubert as hubert_mod
from rmvpe import RMVPE
from safeload import read_index
from synth import Synthesizer

SR = 16000                     # HuBERT / RMVPE input rate
WINDOW = 160                   # samples per pitch frame (10 ms)
F0_MIN, F0_MAX = 50.0, 1100.0
F0_MEL_MIN = 1127 * math.log(1 + F0_MIN / 700)
F0_MEL_MAX = 1127 * math.log(1 + F0_MAX / 700)
BH, AH = signal.butter(N=5, Wn=48, btype="high", fs=SR)
END_PAD_S = 0.15               # silence added after a message before converting it (the voice decays into it)


def resample(audio, sr_from, sr_to):
    if sr_from == sr_to:
        return audio
    g = math.gcd(int(sr_from), int(sr_to))
    return signal.resample_poly(audio, int(sr_to) // g, int(sr_from) // g).astype(np.float32)


def coarse_pitch(f0):
    """f0 in Hz (already shifted) -> (the synthesizer's 1..255 pitch steps, f0 as float32)."""
    f0_mel = 1127 * np.log(1 + f0 / 700)
    f0_mel[f0_mel > 0] = (f0_mel[f0_mel > 0] - F0_MEL_MIN) * 254 / (F0_MEL_MAX - F0_MEL_MIN) + 1
    f0_mel[f0_mel <= 1] = 1
    f0_mel[f0_mel > 255] = 255
    return np.rint(f0_mel).astype(np.int64), f0.astype(np.float32)


def index_neighbours(voice, npy):
    """The .index's closest feature vectors for each frame of npy (frames, dim), mixed by inverse distance."""
    score, ix = voice.index.search(np.ascontiguousarray(npy), k=8)
    return mix_neighbours(voice, npy, score, ix)


def mix_neighbours(voice, npy, score, ix):
    """index_neighbours() for a search that is already done (distances and ids from faiss)."""
    valid = ix >= 0                            # faiss marks missing neighbours with -1 (and distance FLT_MAX)
    weight = np.where(valid, 1.0 / np.square(np.maximum(score.astype(np.float64), 1e-6)), 0.0)
    wsum = weight.sum(axis=1, keepdims=True)
    weight = weight / np.maximum(wsum, 1e-30)
    mixed = np.einsum("tk,tkd->td", weight, voice.big_npy[np.maximum(ix, 0)])
    none = wsum[:, 0] <= 0                     # no neighbour found: keep the frame as it is
    mixed[none] = npy[none]
    return mixed.astype(np.float32)


def _frame_rms(y, frame_length, hop_length):
    """librosa.feature.rms(y, frame_length, hop_length) with center=True, constant padding."""
    y = np.pad(y, frame_length // 2, mode="constant")
    if len(y) < frame_length:
        return np.zeros(1, dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(y, frame_length)[::hop_length]
    return np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=1)).astype(np.float32)


def change_rms(data1, sr1, data2, sr2, rate):
    """Blend the input's loudness envelope into the output (rate 1 = keep the output's own)."""
    rms1 = _frame_rms(data1, sr1 // 2 * 2, sr1 // 2)
    rms2 = _frame_rms(data2, sr2 // 2 * 2, sr2 // 2)
    x = np.linspace(0, 1, num=len(data2))
    rms1 = np.interp(x, np.linspace(0, 1, num=len(rms1)), rms1)
    rms2 = np.maximum(np.interp(x, np.linspace(0, 1, num=len(rms2)), rms2), 1e-6)
    return data2 * (np.power(rms1, 1 - rate) * np.power(rms2, rate - 1))


class Voice:
    """One imported character voice, loaded: synthesizer + index vectors."""

    def __init__(self, folder, device, half):
        from safetensors.torch import load_file
        folder = Path(folder)
        self.folder = folder
        self.meta = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        m = self.meta
        net = Synthesizer(m["config"], version=m["version"], f0=m["f0"], is_half=half)
        net.load_state_dict(load_file(str(folder / "model.safetensors")), strict=True)
        net = net.half() if half else net.float()
        self.net = net.to(device).eval()
        self.version = m["version"]
        self.f0 = bool(m["f0"])
        self.tgt_sr = int(m["sr"])
        self.index = self.big_npy = None
        if m.get("index"):
            self.index = read_index((folder / m["index"]).read_bytes(), 768 if self.version == "v2" else 256)
            self.big_npy = self.index.reconstruct_n(0, self.index.ntotal).astype(np.float32)


class Converter:
    def __init__(self, base_dir, device, half):
        self.device = device
        self.half = half
        self.dtype = torch.float16 if half else torch.float32
        base_dir = Path(base_dir)
        self.base_dir = base_dir
        t = time.perf_counter()
        self.hubert = hubert_mod.load(base_dir / "hubert_base.safetensors", device, half)
        self.rmvpe = RMVPE(base_dir / "rmvpe.safetensors", half, device)
        self.load_seconds = time.perf_counter() - t
        self.voice = None
        # RVC's padding / chunking (seconds). The padding is 1 s on every device: RVC uses 3 s on GPUs, which only
        # matters for joins in very long audio and made each chat message slower.
        self.x_pad, self.x_query, self.x_center, self.x_max = (1, 10, 60, 65) if half else (1, 6, 38, 41)

    def load_voice(self, folder):
        self.voice = None
        if self.device.type == "cuda":
            torch.cuda.empty_cache()
        self.voice = Voice(folder, self.device, self.half)
        return self.voice

    # ---------------------------------------------------------------- pitch
    def get_f0(self, x, p_len, f0_up_key):
        f0 = self.rmvpe.infer_from_audio(x, thred=0.03)
        if len(f0) < p_len:
            f0 = np.pad(f0, (0, p_len - len(f0)))
        return coarse_pitch(f0 * pow(2, f0_up_key / 12))

    # ---------------------------------------------------------------- one chunk
    def _blend_index(self, feats, index_rate):
        mixed = index_neighbours(self.voice, feats[0].float().cpu().numpy())
        mixed = torch.from_numpy(mixed).unsqueeze(0).to(self.device, self.dtype)
        return mixed * index_rate + (1 - index_rate) * feats

    def _vc(self, audio0, pitch, pitchf, index_rate, protect, times):
        v = self.voice
        t0 = time.perf_counter()
        feats = torch.from_numpy(np.ascontiguousarray(audio0, dtype=np.float32)).to(self.device, self.dtype)
        feats = self.hubert.features(feats.view(1, -1), v.version)
        protecting = protect < 0.5 and pitch is not None
        feats0 = feats.clone() if protecting else None
        if v.index is not None and index_rate > 0:
            feats = self._blend_index(feats, index_rate)
        feats = F.interpolate(feats.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        if protecting:
            feats0 = F.interpolate(feats0.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        t1 = time.perf_counter()
        p_len = audio0.shape[0] // WINDOW
        if feats.shape[1] < p_len:
            p_len = feats.shape[1]
            if pitch is not None:
                pitch = pitch[:, :p_len]
                pitchf = pitchf[:, :p_len]
        if protecting:
            pitchff = pitchf.clone()
            pitchff[pitchf > 0] = 1
            pitchff[pitchf < 1] = protect
            pitchff = pitchff.unsqueeze(-1)
            feats = (feats * pitchff + feats0 * (1 - pitchff)).to(feats0.dtype)
        with torch.no_grad():
            p_len_t = torch.tensor([p_len], device=self.device).long()
            sid = torch.tensor([0], device=self.device).long()
            out = v.net.infer(feats, p_len_t, pitch, pitchf, sid)[0, 0].float().cpu().numpy()
        t2 = time.perf_counter()
        times["features"] += t1 - t0
        times["synth"] += t2 - t1
        return out

    # ---------------------------------------------------------------- whole message
    @torch.no_grad()
    def convert(self, audio, sr, f0_up_key=0, index_rate=0.75, protect=0.33, rms_mix_rate=1.0):
        """float32 mono audio at sr -> (float32 audio at the voice's rate, that rate, timings in seconds)."""
        v = self.voice
        if v is None:
            raise RuntimeError("No character voice is loaded.")
        times = {"features": 0.0, "pitch": 0.0, "synth": 0.0}
        t_start = time.perf_counter()
        audio = resample(np.asarray(audio, dtype=np.float32).reshape(-1), sr, SR)
        if audio.size < WINDOW * 4:
            raise ValueError("The audio is too short to convert.")
        # real silence after the end, so the converted voice can decay (RVC mirrors the ends: speech that stops
        # right after its last sound kept sounding to the last sample; same as the streaming path, stream.py)
        audio = np.concatenate([audio, np.zeros(int(SR * END_PAD_S), np.float32)])
        peak = np.abs(audio).max() / 0.95
        if peak > 1:
            audio = audio / peak
        audio = signal.filtfilt(BH, AH, audio)
        t_pad = SR * self.x_pad
        t_pad_tgt = v.tgt_sr * self.x_pad
        t_query, t_center, t_max = SR * self.x_query, SR * self.x_center, SR * self.x_max

        opt_ts = []
        audio_pad = np.pad(audio, (WINDOW // 2, WINDOW // 2), mode="reflect")
        if audio_pad.shape[0] > t_max:          # very long audio: split it where it is quietest
            audio_sum = np.zeros_like(audio)
            for i in range(WINDOW):
                audio_sum += np.abs(audio_pad[i:i - WINDOW])
            for t in range(t_center, audio.shape[0], t_center):
                seg = audio_sum[t - t_query:t + t_query]
                opt_ts.append(t - t_query + int(np.where(seg == seg.min())[0][0]))
        audio_pad = np.pad(audio, (t_pad, t_pad), mode="reflect")
        p_len = audio_pad.shape[0] // WINDOW
        pitch = pitchf = None
        if v.f0:
            t0 = time.perf_counter()
            coarse, hz = self.get_f0(audio_pad, p_len, f0_up_key)
            pitch = torch.from_numpy(coarse[:p_len]).to(self.device).unsqueeze(0)
            pitchf = torch.from_numpy(hz[:p_len]).to(self.device).unsqueeze(0)
            times["pitch"] = time.perf_counter() - t0

        out = []
        s = 0
        t = None
        for t in opt_ts:
            t = t // WINDOW * WINDOW
            chunk = audio_pad[s:t + 2 * t_pad + WINDOW]
            p = pitch[:, s // WINDOW:(t + 2 * t_pad) // WINDOW] if pitch is not None else None
            pf = pitchf[:, s // WINDOW:(t + 2 * t_pad) // WINDOW] if pitchf is not None else None
            out.append(self._vc(chunk, p, pf, index_rate, protect, times)[t_pad_tgt:-t_pad_tgt])
            s = t
        chunk = audio_pad[t:] if t is not None else audio_pad
        p = (pitch[:, t // WINDOW:] if t is not None else pitch) if pitch is not None else None
        pf = (pitchf[:, t // WINDOW:] if t is not None else pitchf) if pitchf is not None else None
        out.append(self._vc(chunk, p, pf, index_rate, protect, times)[t_pad_tgt:-t_pad_tgt])
        audio_opt = np.concatenate(out).astype(np.float32)
        if rms_mix_rate < 1:
            audio_opt = change_rms(audio.astype(np.float32), SR, audio_opt, v.tgt_sr, rms_mix_rate).astype(np.float32)
        peak = float(np.abs(audio_opt).max()) / 0.99 if audio_opt.size else 0.0
        if peak > 1:
            audio_opt /= peak
        # click-proof edges over the voice's noise floor (the start / the silence added above), as stream.py does
        for n, fade_in in ((int(v.tgt_sr * 0.005), True), (int(v.tgt_sr * 0.02), False)):
            n = min(n, audio_opt.size)
            if n:
                ramp = (0.5 - 0.5 * np.cos(np.pi * (np.arange(n) + 0.5) / n)).astype(np.float32)
                if fade_in:
                    audio_opt[:n] *= ramp
                else:
                    audio_opt[audio_opt.size - n:] *= ramp[::-1]
        times["total"] = time.perf_counter() - t_start
        return audio_opt, v.tgt_sr, times
